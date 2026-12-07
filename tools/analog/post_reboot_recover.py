#!/usr/bin/env python3
"""post_reboot_recover.py — one shot recovery after the goggles were power-cycled.

Waits for the goggles on USB, brings ADB back if needed (stock USB composition),
then runs the full analog-display install + colour-bar verification.

States handled:
  * stock USB composition (8 interfaces), no adb  -> DUML ADB enable
  * adb device present                            -> proceed
  * USB present but adb `offline` for >90 s       -> report "power-cycle needed"
  * no USB                                        -> keep waiting (timeout)

Usage: python3 tools/analog/post_reboot_recover.py [--no-verify] [--timeout 600]
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PY = sys.executable
ADB = os.environ.get("ADB", "adb")


def sh(cmd: str, timeout: float = 120.0) -> str:
    r = subprocess.run([ADB, "shell", cmd], capture_output=True, text=True, timeout=timeout)
    return (r.stdout or "") + (r.stderr or "")


def adb_devices() -> str:
    return subprocess.run([ADB, "devices", "-l"], capture_output=True, text=True).stdout


def have_adb() -> bool:
    return "e3t_zv902" in adb_devices() and " offline " not in adb_devices()


def adb_offline() -> bool:
    return "offline" in adb_devices()


def usb_present() -> bool:
    try:
        import usb.core
        return usb.core.find(idVendor=0x2CA3, idProduct=0x0020) is not None
    except Exception:
        out = subprocess.run(["ioreg", "-p", "IOUSB", "-w0"], capture_output=True, text=True).stdout
        return "goggles3" in out.lower()


def usb_interfaces() -> int:
    probe = subprocess.run(["ioreg", "-p", "IOUSB", "-w0"], capture_output=True, text=True).stdout
    return 0  # interface count comes from the Swift probe, not needed here


def enable_adb() -> bool:
    print("→ ADB missing while USB is present: sending DUML ADB-enable scan")
    venv = REPO / "recon" / "venv" / "bin" / "python"
    py = str(venv) if venv.is_file() else sys.executable
    subprocess.run([py, str(REPO / "tools/analog/g3_analog_flash.py"), "--duml-only"],
                   capture_output=True, text=True, timeout=300)
    end = time.time() + 90
    while time.time() < end:
        if have_adb():
            return True
        time.sleep(2)
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--timeout", type=int, default=900)
    args = ap.parse_args()

    print("waiting for the goggles on USB…")
    end = time.time() + args.timeout
    while time.time() < end:
        if have_adb():
            break
        if not usb_present():
            time.sleep(2)
            continue
        # USB present: try to get ADB
        if enable_adb():
            break
        # distinguish "offline" (needs power-cycle) from stock (retry)
        deadline = time.time() + 90
        while time.time() < deadline:
            if have_adb():
                break
            time.sleep(3)
        if have_adb():
            break
        if adb_offline():
            print("ADB is OFFLINE — the goggles need one physical power-cycle (power button).")
            return 3
        print("USB present but no ADB yet; retrying…")
        time.sleep(5)
    if not have_adb():
        print("timed out waiting for ADB")
        return 2
    print("ADB ok:", adb_devices().splitlines()[1][:80])
    subprocess.run([sys.executable, str(REPO / "tools/analog/install_analog_display.py")])
    if not args.no_verify:
        subprocess.run([sys.executable, str(REPO / "tools/device/verify_analog_display.py"),
                        "--png", "/tmp/g3_verify_after_reboot.png"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
