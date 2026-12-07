#!/usr/bin/env python3
"""install_analog_display.py — one command: analog FPV picture in the G3.

Pipeline (no partition writes; every step reversible):
  1. ADB: if missing, send the DUML ADB-enable scan (goggles must be in stock
     USB composition), wait for e3t_zv902.
  2. SELinux permissive (temporary; power-cycle restores enforcing).
  3. Deploy the payload: Sparrow2 die tools, s2_sdr_daemon, g3inject, ODJI
     loader and the safe UI mods (analog-switch, analog-overlay, screencap).
  4. Bring the Sparrow2 AP up (volatile) and start the SDR daemon with the
     analog source (scan + lock = one-key channel search).
  5. Restart the stock UI to a stable pid, inject the loader with ptrace
     (stock UI keeps working: display + input), ready for the ANALOG row.
  6. Load the analog picture now (--show), or leave the UI in stock mode and
     let the user pick 状态 -> 切换 -> 选择机型 -> ANALOG.

Usage:
  python3 tools/analog/install_analog_display.py            # install only
  python3 tools/analog/install_analog_display.py --show     # install + show
  python3 tools/analog/install_analog_display.py --off      # back to stock UI
  python3 tools/analog/install_analog_display.py --status
  python3 tools/analog/install_analog_display.py --no-bringup   # UI only
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PREBUILT = REPO / "ThirdParty" / "OpenDJI" / "prebuilt"
SDR_DIR = REPO / "ThirdParty" / "OpenDJI" / "sdr"
DEV = "/data/local/tmp"
ODJI = f"{DEV}/odji"
MODS_DIR = f"{ODJI}/mods"
LOADER = f"{ODJI}/libodji_loader.so"
INJECTOR = f"{DEV}/g3inject"
ADB = os.environ.get("ADB", "adb")
VENV_PY = REPO / "recon" / "venv" / "bin" / "python"
PYTHON = str(VENV_PY) if VENV_PY.is_file() else sys.executable
SAFE_MODS = ["mod_analog_overlay.so", "mod_mute.so", "mod_screencap.so", "mod_probe.so"]  # analog-switch row hook disabled until crash-safe


def sh(cmd: str, timeout: float = 180.0) -> str:
    r = subprocess.run([ADB, "shell", cmd], capture_output=True, text=True, timeout=timeout)
    return (r.stdout or "") + (r.stderr or "")


def devices() -> list[str]:
    return subprocess.run([ADB, "devices", "-l"], capture_output=True, text=True).stdout.splitlines()


def have_device() -> bool:
    return any("e3t_zv902" in l for l in devices())


def push(local: Path, remote: str) -> bool:
    if not local.is_file():
        print(f"  missing payload {local}")
        return False
    r = subprocess.run([ADB, "push", str(local), remote], capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        print(f"  push {local.name} failed: {r.stderr.strip()[:120]}")
        return False
    return True


def wait_adb(timeout: float = 60.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if have_device():
            return True
        time.sleep(2)
    return False


def enable_adb() -> bool:
    tool = REPO / "tools" / "analog" / "g3_analog_flash.py"
    venv = REPO / "recon" / "venv" / "bin" / "python"
    py = str(venv) if venv.is_file() else sys.executable
    print("  sending DUML ADB-enable scan…")
    subprocess.run([py, str(tool), "--duml-only"], capture_output=True, text=True, timeout=240)
    return wait_adb(90)


def permissive() -> bool:
    if sh("cat /sys/fs/selinux/enforce").strip() == "0":
        return True
    tool = REPO / "tools" / "device" / "selinux_permissive.py"
    print("  switching SELinux to permissive (temporary)…")
    r = subprocess.run([sys.executable, str(tool)], capture_output=True, text=True, timeout=420)
    out = (r.stdout + r.stderr).strip().splitlines()
    if out:
        print("  " + out[-1][:160])
    return sh("cat /sys/fs/selinux/enforce").strip() == "0"


def deploy() -> bool:
    ok = True
    sh(f"mkdir -p {MODS_DIR} {ODJI}/mods-risky {ODJI}/mods-off")
    for name in ("die_probe", "s2_usb3_ctl", "s2_sdr_daemon"):
        ok &= push(PREBUILT / name, f"{DEV}/{name}")
    injector_src = PREBUILT / "g3inject"
    if not injector_src.is_file():
        injector_src = REPO / "tools" / "device" / "g3inject.bin"
    ok &= push(injector_src, INJECTOR)
    ok &= push(PREBUILT / "libodji_loader.so", LOADER)
    for mod in SAFE_MODS:
        ok &= push(PREBUILT / mod, f"{MODS_DIR}/{mod}")
    for name in ("s2_ap_hook_g3.bin", "s2_ap_hook.bin"):
        src = PREBUILT / name
        if src.is_file():
            (SDR_DIR / name).write_bytes(src.read_bytes())
    sh(f"chmod 755 {DEV}/die_probe {DEV}/s2_usb3_ctl {DEV}/s2_sdr_daemon {INJECTOR}; "
       f"chmod 644 {MODS_DIR}/*.so; rm -f {ODJI}/DISABLED {ODJI}/state")
    # Only the safe set may be loaded into the live stock UI.
    for line in sh(f"ls {MODS_DIR}").split():
        if line.endswith(".so") and line not in SAFE_MODS:
            sh(f"mv {MODS_DIR}/{line} {ODJI}/mods-risky/ 2>/dev/null")
    return ok


def die_ping() -> bool:
    out = sh(f"{DEV}/s2_usb3_ctl ping 2>/dev/null")
    return "PONG" in out


def stop_daemon_gracefully() -> None:
    watcher = REPO / "tools" / "device" / "odji_rf_stop.sh"
    if watcher.is_file():
        push(watcher, f"{DEV}/odji_rf_stop.sh")
        sh(f"chmod 755 {DEV}/odji_rf_stop.sh; sh {DEV}/odji_rf_stop.sh")
    else:
        sh("pkill -f analog_autoshow.sh 2>/dev/null; pkill -x s2_sdr_daemon 2>/dev/null; sleep 1")


def bringup() -> bool:
    script = SDR_DIR / "s2_ap_bringup.py"
    if not script.is_file():
        print("  bringup script missing")
        return False
    print("  Sparrow2 AP bringup (volatile; power-cycle restores stock)…")
    stop_daemon_gracefully()
    r = subprocess.run([PYTHON, str(script)], cwd=str(SDR_DIR),
                       capture_output=True, text=True, timeout=900)
    log = r.stdout + r.stderr
    (REPO / ".build").mkdir(exist_ok=True)
    (REPO / ".build" / "analog-bringup.log").write_text(log, errors="replace")
    interesting = [l for l in log.splitlines() if any(k in l for k in
                   ("[+]", "[+++]", "PING OK", "[!]", "FAIL", "fail"))]
    for line in interesting[-8:]:
        print("  " + line[-170:])
    if r.returncode == 0 and die_ping():
        return True
    print("  bringup did not leave a live AP hook; retrying once…")
    r = subprocess.run([PYTHON, str(script)], cwd=str(SDR_DIR),
                       capture_output=True, text=True, timeout=900)
    (REPO / ".build" / "analog-bringup.log").write_text(r.stdout + r.stderr, errors="replace")
    return r.returncode == 0 and die_ping()


def start_daemon() -> bool:
    for attempt in range(4):
        if sh("pidof s2_sdr_daemon").strip():
            return True
        sh(f"rm -f {ODJI}/sdr-daemon.log; "
           f"setsid {DEV}/s2_sdr_daemon --daemon >{ODJI}/sdr-daemon.log 2>&1 </dev/null & sleep 3")
        if sh("pidof s2_sdr_daemon").strip():
            print("  daemon: running")
            return True
        log = sh(f"tail -1 {ODJI}/sdr-daemon.log 2>/dev/null").strip()
        print(f"  daemon start attempt {attempt + 1} failed: {log or 'no output'}")
        if "ping failed" in log and attempt == 0:
            print("  re-running bringup after a failed hook ping…")
            bringup()
            continue
        time.sleep(3)
    return False


def daemon_cmd(cmd: str) -> None:
    sh(f"printf '{cmd}\\n' >> {ODJI}/analog.cmd")


def ui_pid() -> str | None:
    out = sh("pidof dji_glasses").split()
    return out[0] if out else None


def stable_ui(restart: bool) -> str | None:
    p = ui_pid()
    if restart and p:
        print("  restarting stock UI…")
        sh(f"setprop dji.glasses_service 0 2>/dev/null; sleep 1; kill -9 {p} 2>/dev/null")
        p = None
    if not p:
        sh("setprop dji.glasses_service 1")
    last = None
    for _ in range(80):
        p = ui_pid()
        if p and p == last:
            return p
        last = p
        time.sleep(0.5)
    return last


def inject() -> str | None:
    p = stable_ui(restart=False)
    if not p:
        print("  stock UI not running")
        return None
    out = ""
    for attempt in range(8):
        if sh("cat /sys/fs/selinux/enforce").strip() != "0":
            print("  SELinux flipped back to enforcing, re-applying permissive…")
            permissive()
        out = sh(f"{INJECTOR} {p} {LOADER}", timeout=240)
        if "detached, done" in out and "handle=0" not in out:
            time.sleep(2)
            print("  injected:", [l for l in out.splitlines() if "dlopen" in l][-1:])
            return p if ui_pid() == p else ui_pid()
        p = ui_pid() or stable_ui(restart=False)
        if not p:
            break
        time.sleep(2)
    print("  ptrace injection failed:", out[-200:])
    # Fallback used by earlier sessions: respawn the UI with LD_PRELOAD.  It
    # renders and shows the overlay, but the stock UI's input handling is less
    # reliable, so it is only a fallback.
    script = REPO / "tools" / "device" / "odji_inject.sh"
    if script.is_file():
        push(script, f"{DEV}/odji_inject.sh")
        sh(f"chmod 755 {DEV}/odji_inject.sh; "
           f"setsid sh {DEV}/odji_inject.sh </dev/null >/dev/null 2>&1 & sleep 6")
        log = sh(f"tail -12 {ODJI}/loader.log 2>/dev/null")
        if "mod loaded" in log:
            print("  fallback: mods loaded via LD_PRELOAD respawn")
            return ui_pid()
    return None


def show() -> None:
    sh(f"touch {ODJI}/analog-on; printf 'source analog\\nlock\\n' >> {ODJI}/analog.cmd")
    print("  analog picture ON")


def off() -> None:
    sh(f"rm -f {ODJI}/analog-on; printf 'source digital\\n' >> {ODJI}/analog.cmd")
    print("  analog picture OFF (stock UI is still injected; restart dji_glasses for a clean stock UI)")


def status() -> int:
    print("adb device:", "present" if have_device() else "absent")
    print("selinux enforce:", sh("cat /sys/fs/selinux/enforce").strip() or "?")
    print("ui pid:", ui_pid() or "-")
    print("daemon:", sh("ps -A 2>/dev/null | grep '[s]2_sdr_daemon' | head -1").strip() or "-")
    print("analog.status:", sh(f"cat {ODJI}/analog.status 2>/dev/null").strip() or "-")
    print("overlay state:", sh(f"cat {ODJI}/analog-overlay.state 2>/dev/null").strip() or "-")
    print("analog-on:", "yes" if sh(f"ls {ODJI}/analog-on 2>/dev/null").strip() else "no")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true", help="switch the panel to the analog picture now")
    ap.add_argument("--off", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--no-bringup", action="store_true", help="skip the volatile Sparrow2 bringup")
    ap.add_argument("--no-daemon", action="store_true", help="do not (re)start the SDR daemon")
    args = ap.parse_args()

    if args.status:
        return status()
    if args.off:
        if not have_device():
            print("goggles not in ADB mode")
            return 2
        off()
        return 0
    if not have_device():
        print("[1/6] ADB: not present, trying DUML enable…")
        if not enable_adb():
            print("  goggles not in ADB mode. Connect USB, quit DJI Assistant 2, retry.")
            return 2
    print("[1/6] ADB: ok")
    print("[2/6] SELinux: permissive" if permissive() else "[2/6] SELinux: could not switch!")
    print("[3/6] deploy payload")
    if not deploy():
        print("  payload deployment incomplete")
    bringup_ok = True
    if not args.no_bringup:
        print("[4/6] SDR bringup")
        bringup_ok = bringup()
    else:
        print("[4/6] SDR bringup: skipped")
    if not args.no_daemon:
        print("[5/6] SDR daemon")
        watcher = REPO / "tools" / "device" / "analog_autoshow.sh"
        if watcher.is_file():
            push(watcher, f"{DEV}/analog_autoshow.sh")
        if start_daemon():
            sh(f"chmod 755 {DEV}/analog_autoshow.sh; pkill -f analog_autoshow.sh 2>/dev/null; "
               f"setsid sh {DEV}/analog_autoshow.sh >/dev/null 2>&1 </dev/null &")
            daemon_cmd("source analog")
            daemon_cmd("scan")
            time.sleep(2)
            print("  ", sh(f"cat {ODJI}/analog.status 2>/dev/null").strip().replace("\n", " ") or "(no status)")
    print("[6/6] inject safe mods into the stock UI")
    p = inject()
    if p:
        print(f"  ui pid {p}; mods: {sh(f'tail -5 {ODJI}/loader.log').strip().splitlines()[-1] if sh(f'tail -5 {ODJI}/loader.log').strip() else ''}")
        print("  open 状态 -> 切换 -> 选择机型 -> ANALOG for the analog picture,")
        print("  or long-press BACK (>1.2s) while the picture is shown to leave it.")
    if args.show:
        show()
    if not bringup_ok:
        print("  note: bringup reported failure; UI/display path is installed but no RF video.")
        return 1
    return 0 if p else 1


if __name__ == "__main__":
    sys.exit(main())
