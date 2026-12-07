#!/usr/bin/env python3
"""g3_analog_flash.py — one-command analog-receive installer for DJI Goggles 3.

Pipeline (all steps were verified live on a retail G3, fw 01.00.1600 build 38460):

  1. If the goggles are not already in ADB mode, send the DUML `0x1b / 07 / 0x60..0x6f`
     ADB-enable scan over the MI04 vendor-bulk pipe (2ca3:0020, EP 0x04 out / 0x85 in).
     A USB disconnect during the scan is the success signal; the goggles then
     re-enumerate as e3t_zv902 with an adb interface.
  2. Push the volatile Sparrow2 SDR payload (Cortex-M7 AP hook + E3T aarch64
     daemon/CLI) and the ODJI LD_PRELOAD UI mods.
  3. Run the volatile Sparrow2 AP bringup: reset the die to LK, stage the stock
     decrypted images, install the hook at ITCM 0x51000, expand L1C Band 4 to
     5470.5-5969.5 MHz, chain the stock AP, re-arm dji.sdrs_agent_service.
  4. Deploy + start s2_sdr_daemon, deploy the UI mods, restart dji_glasses with
     LD_PRELOAD so the goggles get the "ODJI" analog menu / live RF view.

Nothing is written to a partition: the SDR hook lives in volatile ITCM/RAM and a
power cycle restores 100% stock behaviour (stock UI + digital O4 link).

Third-party attribution: the device-side payload and the reversible bringup
procedure are vendored from the MIT-licensed OpenDJI project
(https://github.com/LAP87/OpenDJI) under ThirdParty/OpenDJI.  See
ThirdParty/OpenDJI/LICENSE and docs/ANALOG-FLASH.md.
"""

from __future__ import annotations

import argparse
import os
import re
import struct
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
VENDOR = REPO / "ThirdParty" / "OpenDJI"
PREBUILT = VENDOR / "prebuilt"
SDR_DIR = VENDOR / "sdr"

DEV_ODJI = "/data/local/tmp/odji"
UI_BIN = "/system/bin/dji_glasses"
UI_SVC = "dji_glasses"
LOADER = f"{DEV_ODJI}/libodji_loader.so"
MODS_DIR = f"{DEV_ODJI}/mods"

MOD_IDS = ["analog-menu", "display-hook", "input-guard", "menu-inject", "sdr-view"]

VID_DJI = 0x2CA3
PID_GOGGLES3 = 0x0020
IFACE_CLASS, IFACE_SUBCLASS, IFACE_PROTOCOL = 0xFF, 0x43, 0x01
EP_OUT = 0x04          # MI04 bulk OUT
EP_IN_CANDIDATES = (0x85, 0x05)  # USB3 SuperSpeed / USB2 high-speed IN

HOST_ADDR = 0x2A       # "pc" pack-id in the DUML route table
TARGET = 0x1B          # glasses E3T host that services 07/xx
CMD_SET_ADB = 0x07
CMD_ID_RANGE = range(0x60, 0x70)
ACK = 0x40

# DJI DUML v1 CRC tables (CRC8 seed 0x77 poly 0x8c reflected,
# CRC16 seed 0x3692 poly 0x8408 reflected).  Standard, published protocol.
_T8 = bytes.fromhex(
    "005ebce2613fdd83c29c7e20a3fd1f419dc3217ffca2401e5f01e3bd3e6082dc237d9fc1421cfea0e1bf5d0380de3c62"
    "bee0025cdf81633d7c22c09e1d43a1ff4618faa427799bc584da3866e5bb5907db856739bae406581947a5fb7826c49a"
    "653bd987045ab8e6a7f91b45c6987a24f8a6441a99c7257b3a6486d85b05e7b98cd2306eedb3510f4e10f2ac2f7193cd"
    "114fadf3702ecc92d38d6f31b2ec0e50aff1134dce90722c6d33d18f0c52b0ee326c8ed0530defb1f0ae4c1291cf2d73"
    "ca947628abf517490856b4ea6937d58b5709ebb536688ad495cb2977f4aa4816e9b7550b88d6346a2b7597c94a14f6a8"
    "742ac896154ba9f7b6e80a54d7896b35"
)
_T16 = [
0x0000, 0x1189, 0x2312, 0x329b, 0x4624, 0x57ad, 0x6536, 0x74bf, 0x8c48, 0x9dc1, 0xaf5a, 0xbed3, 0xca6c, 0xdbe5, 0xe97e, 0xf8f7,
0x1081, 0x0108, 0x3393, 0x221a, 0x56a5, 0x472c, 0x75b7, 0x643e, 0x9cc9, 0x8d40, 0xbfdb, 0xae52, 0xdaed, 0xcb64, 0xf9ff, 0xe876,
0x2102, 0x308b, 0x0210, 0x1399, 0x6726, 0x76af, 0x4434, 0x55bd, 0xad4a, 0xbcc3, 0x8e58, 0x9fd1, 0xeb6e, 0xfae7, 0xc87c, 0xd9f5,
0x3183, 0x200a, 0x1291, 0x0318, 0x77a7, 0x662e, 0x54b5, 0x453c, 0xbdcb, 0xac42, 0x9ed9, 0x8f50, 0xfbef, 0xea66, 0xd8fd, 0xc974,
0x4204, 0x538d, 0x6116, 0x709f, 0x0420, 0x15a9, 0x2732, 0x36bb, 0xce4c, 0xdfc5, 0xed5e, 0xfcd7, 0x8868, 0x99e1, 0xab7a, 0xbaf3,
0x5285, 0x430c, 0x7197, 0x601e, 0x14a1, 0x0528, 0x37b3, 0x263a, 0xdecd, 0xcf44, 0xfddf, 0xec56, 0x98e9, 0x8960, 0xbbfb, 0xaa72,
0x6306, 0x728f, 0x4014, 0x519d, 0x2522, 0x34ab, 0x0630, 0x17b9, 0xef4e, 0xfec7, 0xcc5c, 0xddd5, 0xa96a, 0xb8e3, 0x8a78, 0x9bf1,
0x7387, 0x620e, 0x5095, 0x411c, 0x35a3, 0x242a, 0x16b1, 0x0738, 0xffcf, 0xee46, 0xdcdd, 0xcd54, 0xb9eb, 0xa862, 0x9af9, 0x8b70,
0x8408, 0x9581, 0xa71a, 0xb693, 0xc22c, 0xd3a5, 0xe13e, 0xf0b7, 0x0840, 0x19c9, 0x2b52, 0x3adb, 0x4e64, 0x5fed, 0x6d76, 0x7cff,
0x9489, 0x8500, 0xb79b, 0xa612, 0xd2ad, 0xc324, 0xf1bf, 0xe036, 0x18c1, 0x0948, 0x3bd3, 0x2a5a, 0x5ee5, 0x4f6c, 0x7df7, 0x6c7e,
0xa50a, 0xb483, 0x8618, 0x9791, 0xe32e, 0xf2a7, 0xc03c, 0xd1b5, 0x2942, 0x38cb, 0x0a50, 0x1bd9, 0x6f66, 0x7eef, 0x4c74, 0x5dfd,
0xb58b, 0xa402, 0x9699, 0x8710, 0xf3af, 0xe226, 0xd0bd, 0xc134, 0x39c3, 0x284a, 0x1ad1, 0x0b58, 0x7fe7, 0x6e6e, 0x5cf5, 0x4d7c,
0xc60c, 0xd785, 0xe51e, 0xf497, 0x8028, 0x91a1, 0xa33a, 0xb2b3, 0x4a44, 0x5bcd, 0x6956, 0x78df, 0x0c60, 0x1de9, 0x2f72, 0x3efb,
0xd68d, 0xc704, 0xf59f, 0xe416, 0x90a9, 0x8120, 0xb3bb, 0xa232, 0x5ac5, 0x4b4c, 0x79d7, 0x685e, 0x1ce1, 0x0d68, 0x3ff3, 0x2e7a,
0xe70e, 0xf687, 0xc41c, 0xd595, 0xa12a, 0xb0a3, 0x8238, 0x93b1, 0x6b46, 0x7acf, 0x4854, 0x59dd, 0x2d62, 0x3ceb, 0x0e70, 0x1ff9,
0xf78f, 0xe606, 0xd49d, 0xc514, 0xb1ab, 0xa022, 0x92b9, 0x8330, 0x7bc7, 0x6a4e, 0x58d5, 0x495c, 0x3de3, 0x2c6a, 0x1ef1, 0x0f78,
]


def crc8(data: bytes) -> int:
    c = 0x77
    for b in data:
        c = _T8[(c ^ b) & 0xFF]
    return c


def crc16(data: bytes) -> int:
    c = 0x3692
    for b in data:
        c = _T16[(c ^ b) & 0xFF] ^ (c >> 8)
    return c & 0xFFFF


def duml_frame(body: bytes) -> bytes:
    """Wrap a DUML v1 body (sender..payload) into a wire frame."""
    n = len(body) + 6
    hdr = bytes([0x55, n & 0xFF, ((n >> 8) & 0x03) | 0x04])
    hdr += bytes([crc8(hdr)])
    f = hdr + body
    c = crc16(f)
    return f + bytes([c & 0xFF, (c >> 8) & 0xFF])


def duml_packet(dst: int, cmd_set: int, cmd_id: int, payload: bytes, seq: int) -> bytes:
    body = bytes([HOST_ADDR, dst, seq & 0xFF, (seq >> 8) & 0xFF, ACK, cmd_set, cmd_id]) + payload
    return duml_frame(body)


# --------------------------------------------------------------------------- #
# stage 1: DUML ADB enable
# --------------------------------------------------------------------------- #

def _pyusb_backend():
    try:
        import usb.backend.libusb1 as libusb1
    except Exception as exc:  # pragma: no cover
        raise SystemExit("pyusb is required for the DUML step: pip install pyusb") from exc
    # libusb-package ships a dylib on macOS; fall back to the system libusb.
    find = None
    try:
        import libusb_package
        candidate = libusb_package.find_library("usb-1.0")
        if candidate:
            find = lambda name, _c=candidate: _c
    except Exception:
        pass
    backend = libusb1.get_backend(find_library=find)
    if backend is None:
        raise SystemExit("libusb backend not found (brew install libusb)")
    return backend


def find_duml_interface(backend):
    import usb.core
    devs = list(usb.core.find(find_all=True, idVendor=VID_DJI, idProduct=PID_GOGGLES3,
                              backend=backend) or [])
    for dev in devs:
        try:
            cfg = dev.get_active_configuration()
        except Exception:
            continue
        for itf in cfg:
            if (itf.bInterfaceClass, itf.bInterfaceSubClass, itf.bInterfaceProtocol) == (
                    IFACE_CLASS, IFACE_SUBCLASS, IFACE_PROTOCOL):
                eps = {ep.bEndpointAddress for ep in itf}
                for ep_in in EP_IN_CANDIDATES:
                    if EP_OUT in eps and ep_in in eps:
                        return dev, itf.bInterfaceNumber, ep_in
    return None


def enable_adb(timeout: float = 30.0) -> bool:
    """Send the 07/60..6f scan; return True when the ADB device shows up."""
    try:
        import usb.core
        import usb.util
    except Exception as exc:
        raise SystemExit("pyusb is required for the DUML step: pip install pyusb") from exc

    backend = _pyusb_backend()
    found = find_duml_interface(backend)
    if not found:
        print("  DUML interface not found (already in ADB mode, or DJI Assistant holds MI04)")
        print("  hint: quit DJI Assistant 2 so it releases the vendor interface")
        return wait_for_adb(timeout=8.0)
    dev, iface_no, ep_in = found
    print(f"  DUML pipe: iface MI{iface_no}  OUT 0x{EP_OUT:02x}  IN 0x{ep_in:02x}")
    usb.util.claim_interface(dev, iface_no)
    try:
        for n, cmd_id in enumerate(CMD_ID_RANGE):
            pkt = duml_packet(TARGET, CMD_SET_ADB, cmd_id, b"\x01", 0x2711 + n)
            try:
                dev.write(EP_OUT, pkt, 1000)
            except Exception as exc:
                print(f"  device detached after cmd_id 0x{cmd_id:02x} ({type(exc).__name__}) — expected")
                break
            print(f"  sent 07/{cmd_id:02x}")
            time.sleep(0.2)
            try:
                dev.read(ep_in, 512, 200)
            except Exception:
                pass
    finally:
        try:
            usb.util.dispose_resources(dev)
        except Exception:
            pass
    return wait_for_adb(timeout=timeout)


# --------------------------------------------------------------------------- #
# adb helpers
# --------------------------------------------------------------------------- #

def adb(*args: str, timeout: float = 120.0, check: bool = False) -> subprocess.CompletedProcess:
    cmd = ["adb", *args]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode != 0:
        raise RuntimeError(f"adb {' '.join(args)} failed:\n{r.stdout}{r.stderr}")
    return r


def adb_shell(cmd: str, timeout: float = 120.0) -> str:
    return adb("shell", cmd, timeout=timeout).stdout


def adb_devices() -> list[str]:
    out = adb("devices", "-l").stdout
    devs = []
    for ln in out.splitlines()[1:]:
        parts = ln.split()
        if len(parts) >= 2 and parts[1] == "device":
            devs.append(ln)
    return devs


def wait_for_adb(timeout: float = 30.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        devs = adb_devices()
        if any("e3t_zv902" in d for d in devs):
            return True
        time.sleep(0.5)
    return False


def device_serial() -> str | None:
    for line in adb_devices():
        if "e3t_zv902" in line:
            return line.split()[0]
    return None


def push(local: Path, remote: str) -> None:
    if not local.is_file():
        raise SystemExit(f"missing payload: {local} (run --build or restore prebuilt/)")
    r = adb("push", str(local), remote, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"push {local} -> {remote} failed: {r.stderr}")


# --------------------------------------------------------------------------- #
# stage 2-4: payload deployment
# --------------------------------------------------------------------------- #

def check_root() -> bool:
    out = adb_shell("id")
    return "uid=0" in out


def deploy_payload() -> None:
    adb_shell(f"mkdir -p {DEV_ODJI}/mods {DEV_ODJI}/themes")
    push(PREBUILT / "die_probe", "/data/local/tmp/die_probe")
    adb_shell("chmod 755 /data/local/tmp/die_probe")
    push(PREBUILT / "s2_usb3_ctl", "/data/local/tmp/s2_usb3_ctl")
    push(PREBUILT / "s2_sdr_daemon", "/data/local/tmp/s2_sdr_daemon")
    adb_shell("chmod 755 /data/local/tmp/s2_usb3_ctl /data/local/tmp/s2_sdr_daemon")
    push(PREBUILT / "libodji_loader.so", LOADER)
    for mod in MOD_IDS:
        so = PREBUILT / f"mod_{mod.replace('-', '_')}.so"
        push(so, f"{MODS_DIR}/{so.name}")
    adb_shell(f"chmod 644 {LOADER} {MODS_DIR}/*.so")
    # Themes live as one directory per theme (theme.json + bg.ppm).
    themes_src = VENDOR / "mods" / "mods" / "analog-menu" / "themes"
    if themes_src.is_dir():
        for theme in sorted(p for p in themes_src.iterdir() if p.is_dir()):
            adb("push", str(theme), f"{DEV_ODJI}/themes/", timeout=60)
    # Clear stale UI state so the goggles come up in stock/digital mode; the
    # analog menu is opened on demand (long-press BACK > 1.2 s on fw 1600).
    adb_shell(f"rm -f {DEV_ODJI}/analog-on {DEV_ODJI}/overlay-on {DEV_ODJI}/analog.cmd")
    # The loader only filters by enabled markers when the gate directory exists.
    adb_shell(f"rmdir {DEV_ODJI}/enabled 2>/dev/null; rm -f {DEV_ODJI}/menu-inject-on  # opt-in until fw1600 sidebar is verified")


def run_bringup() -> bool:
    script = SDR_DIR / "s2_ap_bringup.py"
    hooks = {"s2_ap_hook_g3.bin": PREBUILT / "s2_ap_hook_g3.bin",
             "s2_ap_hook.bin": PREBUILT / "s2_ap_hook.bin",
             "s2_usb3_ctl": PREBUILT / "s2_usb3_ctl"}
    for name, src in hooks.items():
        dst = SDR_DIR / name
        if not dst.exists() and src.exists():
            dst.write_bytes(src.read_bytes())
    r = subprocess.run([sys.executable, str(script)], cwd=str(SDR_DIR),
                       capture_output=True, text=True, timeout=600)
    log = r.stdout + r.stderr
    (REPO / ".build").mkdir(exist_ok=True)
    (REPO / ".build" / "analog-bringup.log").write_text(log, errors="replace")
    for line in log.splitlines():
        if any(k in line for k in ("[+]", "[+++]", "[*] L1C", "[*] Hook", "[!]", "PING OK")):
            print("  " + line[-180:])
    return r.returncode == 0


def start_daemon() -> None:
    adb_shell("pkill -x s2_sdr_daemon 2>/dev/null; sleep 0.3; "
              f"setsid /data/local/tmp/s2_sdr_daemon --daemon >{DEV_ODJI}/sdr-daemon.log 2>&1 </dev/null & "
              "sleep 2; ps -A | grep '[s]2_sdr_daemon'")


def inject_ui() -> bool:
    """Session injection: stop init's dji_glasses, relaunch it with the loader."""
    preload = f"{LOADER} {MODS_DIR}/mod_display_hook.so"
    adb_shell(f"setprop dji.glasses_service 0 2>/dev/null; setprop ctl.stop {UI_SVC} 2>/dev/null; sleep 1; "
              f"p=$(pidof {UI_SVC}); [ -n \"$p\" ] && kill $p; sleep 2; "
              f"ODJI_MODS_DIR={MODS_DIR} LD_PRELOAD='{preload}' "
              f"setsid {UI_BIN} -g -f >{DEV_ODJI}/ui.log 2>&1 </dev/null & "
              "sleep 4; ps -A | grep -i glasses")
    log = adb_shell(f"tail -12 {DEV_ODJI}/loader.log 2>/dev/null")
    loaded = len(re.findall(r"mod loaded:", log))
    print(f"  mods loaded in dji_glasses: {loaded}/{len(MOD_IDS)}")
    return loaded >= len(MOD_IDS)


def install_and_start(scan: bool = True) -> bool:
    print("[1/6] devices")
    serial = device_serial()
    if not serial:
        print("  goggles not in ADB mode — sending DUML ADB-enable scan")
        if not enable_adb():
            print("  ADB did not appear. Quit DJI Assistant 2 and retry.")
            return False
        serial = device_serial()
    print(f"  adb: {serial}")
    print("[2/6] root check")
    if not check_root():
        print("  adb shell is not root — rerun the DUML enable step")
        return False
    print("  uid=0(root) ok")
    print("[3/6] deploy volatile SDR payload + UI mods")
    deploy_payload()
    print("[4/6] Sparrow2 AP bringup (volatile; power-cycle restores stock)")
    # Free the internal die's bulk interface so the bringup's own ping can claim it.
    adb_shell("pkill -x s2_sdr_daemon 2>/dev/null; sleep 0.5")
    if not run_bringup():
        print("  bringup FAILED; see .build/analog-bringup.log")
        return False
    print("[5/6] start SDR daemon + UI injection")
    start_daemon()
    ui_ok = inject_ui()
    if scan:
        adb_shell(f"echo 'search common' >> {DEV_ODJI}/analog.cmd")
        time.sleep(8)
        print("[6/6] status")
        print(adb_shell(f"grep -E '^(die|air_|signal_db|link|frames)' {DEV_ODJI}/analog.status 2>/dev/null"))
        print(adb_shell(f"head -3 {DEV_ODJI}/scan-results.txt 2>/dev/null"))
    print("\nReady." + (" UI mods active." if ui_ok else
                        " UI injection did not fully load — check loader.log."))
    print("On the goggles: long-press BACK (>1.2 s) or the ODJI sidebar row opens the analog menu;")
    print("switch DIGITAL -> ANALOG and pick your VTX channel (Raceband/bands A/B/E/F).")
    print("Restore stock UI without power cycle: adb shell setprop ctl.start dji_glasses")
    return True


def status() -> int:
    print(adb_shell("getprop ro.build.version.incremental; getprop ro.product.device"))
    print(adb_shell("ps -A 2>/dev/null | grep -E 'dji_glasses|s2_sdr_daemon' || true"))
    print(adb_shell(f"cat {DEV_ODJI}/analog.status 2>/dev/null || echo '(no daemon status)'"))
    print(adb_shell(f"tail -6 {DEV_ODJI}/loader.log 2>/dev/null || true"))
    return 0


def restore() -> bool:
    """Stop the SDR daemon, hand the RF front end back to stock, restart stock UI."""
    print("[restore] stopping s2_sdr_daemon and clearing UI flags…")
    adb_shell("pkill -x s2_sdr_daemon 2>/dev/null; sleep 0.5; "
              f"rm -f {DEV_ODJI}/analog-on {DEV_ODJI}/overlay-on {DEV_ODJI}/analog.cmd")
    r = adb("shell", "/data/local/tmp/s2_usb3_ctl restore 2>&1")
    if r.stdout.strip():
        print("  " + r.stdout.strip())
    if r.returncode != 0:
        print("[restore] CMD_RESTORE_DIGITAL unavailable; resetting Sparrow2 via gpio0…")
        adb_shell("setprop dji.sdrs_agent_service 0; sleep 0.4; "
                  "echo 0 > /sys/class/gpio/gpio0/value 2>/dev/null; sleep 0.3; "
                  "echo 1 > /sys/class/gpio/gpio0/value 2>/dev/null; sleep 1; "
                  "setprop dji.sdrs_agent_service 1")
    print("[restore] restarting stock dji_glasses…")
    # Upstream-proven trigger is the init property; ctl.start alone does not
    # revive the stopped service on this build.
    adb_shell("setprop dji.glasses_service 1; sleep 3")
    out = adb_shell("pidof dji_glasses")
    if not out.strip():
        adb_shell("setprop ctl.start dji_glasses; sleep 2")
        out = adb_shell("pidof dji_glasses")
    if not out.strip():
        print("  failed; power-cycle the goggles to fully restore stock state")
        return False
    print("  stock UI running (pid " + out.strip().split()[0] + ")")
    print("  SDR hook still lives in volatile RAM; power-cycle for 100% stock.")
    return True


def build_payload() -> int:
    """Rebuild prebuilt artifacts from the vendored MIT sources (optional)."""
    script = REPO / "scripts" / "build-analog-payload.sh"
    return subprocess.call(["bash", str(script)])


def parse_status(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def switch_source(kind: str) -> int:
    """Drive the daemon's source switch (same command the stock-UI hook will use)."""
    devs = adb_devices()
    if not any("e3t_zv902" in d for d in devs):
        print("DJI Goggles 3 not in ADB mode — connect/power it and run the installer first.")
        return 1
    adb_shell(f"echo 'source {kind}' >> {DEV_ODJI}/analog.cmd")
    want = "1" if kind == "analog" else "0"
    for _ in range(25):
        time.sleep(0.7)
        st = parse_status(adb_shell(f"cat {DEV_ODJI}/analog.status 2>/dev/null"))
        if st.get("mode") == want:
            print(f"source {kind}: mode={st.get('mode')} freq={st.get('freq_mhz')}MHz "
                  f"signal={st.get('signal_db')}dBm cvbs={st.get('cvbs')}")
            return 0
    print(f"source {kind}: daemon did not switch in time (is s2_sdr_daemon running?)")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="One-command analog SDR installer for DJI Goggles 3")
    ap.add_argument("--duml-only", action="store_true", help="only enable ADB via DUML")
    ap.add_argument("--no-scan", action="store_true", help="skip the 47-channel scan")
    ap.add_argument("--status", action="store_true", help="print live device/daemon status")
    ap.add_argument("--restore", action="store_true", help="stop SDR daemon and restore stock UI")
    ap.add_argument("--build", action="store_true", help="rebuild device payload from vendored sources")
    ap.add_argument("--source", choices=["analog", "digital"], default=None,
                    help="switch the goggles video source (analog: scan+lock best channel and demodulate; "
                         "digital: hand RF back to the stock link)")
    args = ap.parse_args(argv)

    if args.source:
        return switch_source(args.source)
    if args.status:
        return status()
    if args.restore:
        return 0 if restore() else 1
    if args.build:
        rc = build_payload()
        if rc != 0:
            return rc
    if args.duml_only:
        ok = enable_adb()
        print("ADB enabled" if ok else "ADB enable failed")
        return 0 if ok else 1
    if adb_devices() and not any("e3t_zv902" in d for d in adb_devices()):
        print("warning: other adb devices present; using the zv902 entry only")
    return 0 if install_and_start(scan=not args.no_scan) else 1


if __name__ == "__main__":
    sys.exit(main())
