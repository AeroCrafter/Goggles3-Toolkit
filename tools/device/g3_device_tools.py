#!/usr/bin/env python3
"""One-click Goggles 3 device toggles that compose with the analog SDR install.

Currently implemented:
  * GPS receiver off/on via the Unisoc GNSS driver's sysfs unbind/bind.
    This is firmware-version independent and does not touch the SDR hook.
  * FCC/HAM support file status and creation on a mounted SD card.

The analog SDR payload itself is volatile (power-cycle restores stock); this
tool only changes independent, recoverable device state.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import time
import sys
from pathlib import Path

GNSS = "/sys/devices/virtual/misc/gnss_common_ctl"
GNSS_DRV = "/sys/bus/platform/drivers/gnss_common_ctl"
GNSS_DEV = "gnss_common_ctl"
FCC_FILE = "ham_cfg_support"
STATE_DIR = "/data/local/tmp/odji"
KEEPER = STATE_DIR + "/gps_keeper.sh"
KEEPER_PID = STATE_DIR + "/gps_keeper.pid"
KEEPER_SRC = """#!/system/bin/sh
# Keep the Unisoc GNSS power gate closed.  dji_sys re-opens it every second;
# this loop wins the race, so the receiver cannot obtain a fix.  Reversible:
# kill this process and write 1 to gnss_power_enable.
S=/sys/devices/virtual/misc/gnss_common_ctl
while [ -e "$S/gnss_power_enable" ]; do
  echo 0 > "$S/gnss_power_enable" 2>/dev/null
  sleep 0.2
done
"""


def adb_path() -> str:
    env = os.environ.get("G3_ADB")
    if env and Path(env).exists():
        return env
    found = shutil.which("adb")
    if found:
        return found
    for p in ("/opt/homebrew/bin/adb", "/usr/local/bin/adb"):
        if Path(p).exists():
            return p
    raise SystemExit("adb not found (set G3_ADB or install android-platform-tools)")


ADB = adb_path()


def run(args: list[str], timeout: int = 25) -> subprocess.CompletedProcess:
    return subprocess.run([ADB, *args], text=True, capture_output=True, timeout=timeout)


def sh(cmd: str, timeout: int = 25) -> subprocess.CompletedProcess:
    return run(["shell", cmd], timeout=timeout)


def out(cmd: str, timeout: int = 25) -> str:
    r = sh(cmd, timeout=timeout)
    return (r.stdout + r.stderr).strip()


def require_device() -> str:
    devices = run(["devices", "-l"]).stdout.splitlines()
    for line in devices:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device" and "product:e3t_zv902" in line:
            return line.strip()
    raise SystemExit("No Goggles 3 (e3t_zv902) in ADB mode. Run the analog installer / DUML helper first.")


def _ensure_keeper() -> None:
    sh(f"mkdir -p {STATE_DIR}")
    cur = out(f"cat {KEEPER} 2>/dev/null")
    if cur.strip() != KEEPER_SRC.strip():
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as f:
            f.write(KEEPER_SRC)
            tmp = f.name
        try:
            run(["push", tmp, KEEPER])
        finally:
            os.unlink(tmp)
        sh(f"chmod 755 {KEEPER}")


def gps_keeper_pid() -> int:
    text = out(f"cat {KEEPER_PID} 2>/dev/null")
    try:
        pid = int(text.split()[0])
    except (ValueError, IndexError):
        return 0
    if pid > 0 and sh(f"kill -0 {pid} 2>/dev/null").returncode == 0:
        return pid
    return 0


def gps_status() -> tuple[bool, bool, str]:
    """Return (driver_bound, powered, gnss_status)."""
    bound = GNSS_DEV in out(f"ls {GNSS_DRV}/{GNSS_DEV} 2>/dev/null")
    powered = gps_keeper_pid() != 0
    status = out(f"cat {GNSS}/gnss_status 2>/dev/null")
    return bound, powered, status.strip()


def gps_set(on: bool) -> int:
    require_device()
    if on:
        pid = gps_keeper_pid()
        if pid:
            sh(f"kill {pid}")
        sh(f"rm -f {KEEPER_PID}")
        sh(f"echo 1 > {GNSS}/gnss_power_enable")
        time.sleep(1)
        bound, powered, status = gps_status()
        print(f"GPS on: driver_bound={bound} keeper={powered} status={status}")
        return 0 if status == "1" else 1
    _ensure_keeper()
    pid = gps_keeper_pid()
    if not pid:
        sh(f"nohup {KEEPER} >/dev/null 2>&1 & echo $! > {KEEPER_PID}")
        time.sleep(1.5)
        pid = gps_keeper_pid()
    bound, powered, status = gps_status()
    print(f"GPS off: driver_bound={bound} keeper_pid={pid} status={status}")
    return 0 if pid and status == "0" else 1


def sd_roots() -> list[str]:
    """Mounted external SD roots visible to adbd."""
    roots: list[str] = []
    text = out("mount 2>/dev/null")
    for line in text.splitlines():
        if "sdcard" not in line and "media_rw" not in line:
            continue
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "on":
            roots.append(parts[2])
    roots = [r for r in roots if "emulated" not in r]
    return sorted(set(roots))


def fcc_status() -> tuple[list[str], list[str]]:
    roots = sd_roots()
    present = [r for r in roots if out(f"ls {r}/{FCC_FILE} 2>/dev/null").strip()]
    return roots, present


def fcc_set(on: bool) -> int:
    require_device()
    roots = sd_roots()
    if not roots:
        print("No SD card mounted. Insert a microSD card, power-cycle the goggles, then retry.")
        print("The FCC/HAM unlock is read from the SD card root at boot.")
        return 2
    rc = 0
    for root in roots:
        target = f"{root}/{FCC_FILE}"
        if on:
            r = run(["push", "/dev/null", target])
            if r.returncode != 0:
                r = sh(f": > {target}")
            if r.returncode != 0:
                print(f"failed to create {target}: {r.stderr.strip() or r.stdout.strip()}")
                rc = 1
            else:
                print(f"created {target} (empty, no extension)")
        else:
            r = sh(f"rm -f {target}")
            if r.returncode != 0:
                print(f"failed to remove {target}: {r.stderr.strip()}")
                rc = 1
            else:
                print(f"removed {target}")
    if on:
        print("Power-cycle the goggles (or reboot) so the stock service reads it.")
    return rc


def modem_status() -> dict[str, str]:
    require_device()
    return {
        "build": out("getprop ro.build.version.incremental"),
        "device": out("getprop ro.product.device"),
        "root": "yes" if "uid=0" in out("id") else "no",
        "gnss_bound": str(gps_status()[0]),
        "gps_keeper": str(gps_keeper_pid()),
        "gnss_status": out(f"cat {GNSS}/gnss_status 2>/dev/null"),
        "country": out("getprop persist.sys.country_code"),
        "sd_roots": ", ".join(sd_roots()) or "-",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--status", action="store_true", help="show device/FCC/GPS status")
    g.add_argument("--gps", choices=["on", "off"], help="disable/enable the goggles GNSS receiver")
    g.add_argument("--fcc", choices=["on", "off", "status"], help="create/remove/check ham_cfg_support")
    args = ap.parse_args()
    if args.gps:
        return gps_set(args.gps == "on")
    if args.fcc:
        if args.fcc == "status":
            roots, present = fcc_status()
            print("SD roots:", ", ".join(roots) or "-")
            print("ham_cfg_support:", ", ".join(present) or "not found")
            return 0 if present else 2
        return fcc_set(args.fcc == "on")
    st = modem_status()
    for k, v in st.items():
        print(f"{k}: {v}")
    roots, present = fcc_status()
    print("sd_roots:", ", ".join(roots) or "-")
    print("ham_cfg_support:", ", ".join(present) or "not found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
