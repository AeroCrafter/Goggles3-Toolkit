#!/usr/bin/env python3
"""g3_analog_display.py — put the live analog (FM CVBS) picture on the G3 panel.

Pipeline (all reversible, no partition writes):
  1. SELinux permissive (temporary; power-cycle restores enforcing).
  2. make sure the SDR daemon runs with the analog source and a canvas file
     (/data/local/tmp/odji/sdr-canvas.bin, 640x360 ARGB, written by the daemon).
  3. inject the ODJI loader into the *running* stock dji_glasses with the
     analog-overlay mod (paints the canvas 3x into the UI process' scanout
     dmabufs at 30 fps) plus analog-switch (the stock-list row).
  4. touch /data/local/tmp/odji/analog-on  -> panel shows the analog picture.
     remove it (or pass --off) -> stock UI comes back.

Usage:
  python3 tools/device/g3_analog_display.py [--off] [--test-pattern]
    --off           leave analog mode (remove flag, restore stock picture)
    --test-pattern  write a colour-bar canvas instead of relying on the daemon
                    (useful to verify the display path without a VTX)
"""
from __future__ import annotations

import argparse
import os
import re
import struct
import subprocess
import sys
import time

ADB = os.environ.get("ADB", "adb")
DIR = "/data/local/tmp/odji"
G3 = "/data/local/tmp/g3inject"
LOADER = f"{DIR}/libodji_loader.so"
SAFE_MODS = ["mod_analog_overlay.so", "mod_analog_switch.so", "mod_screencap.so", "mod_probe.so"]


def sh(cmd: str, timeout: float = 120.0) -> str:
    r = subprocess.run([ADB, "shell", cmd], capture_output=True, text=True, timeout=timeout)
    return (r.stdout or "") + (r.stderr or "")


def adb_ok() -> bool:
    out = subprocess.run([ADB, "devices", "-l"], capture_output=True, text=True).stdout
    return "e3t_zv902" in out


def ui_pid() -> str | None:
    out = sh("pidof dji_glasses").split()
    return out[0] if out else None


def permissive() -> bool:
    if sh("cat /sys/fs/selinux/enforce").strip() == "0":
        return True
    tool = os.path.normpath(os.path.join(os.path.dirname(__file__), "selinux_permissive.py"))
    subprocess.run([sys.executable, tool], capture_output=True, text=True, timeout=300)
    return sh("cat /sys/fs/selinux/enforce").strip() == "0"


def prepare_mods() -> None:
    for m in SAFE_MODS:
        sh(f"[ -f {DIR}/mods-off/{m} ] && mv {DIR}/mods-off/{m} {DIR}/mods/ 2>/dev/null; "
           f"[ -f {DIR}/mods-risky/{m} ] && mv {DIR}/mods-risky/{m} {DIR}/mods/ 2>/dev/null; true")
    for line in sh(f"ls {DIR}/mods").split():
        if line.endswith(".so") and line not in SAFE_MODS:
            sh(f"mv {DIR}/mods/{line} {DIR}/mods-risky/ 2>/dev/null")
    sh(f"rm -f {DIR}/DISABLED {DIR}/state {DIR}/analog-overlay.log")


def inject() -> str | None:
    p = ui_pid()
    if not p:
        return None
    sh(f"chmod 755 {G3} 2>/dev/null")
    for _ in range(6):
        out = sh(f"{G3} {p} {LOADER}", timeout=180)
        if "detached, done" in out and "handle=0" not in out:
            time.sleep(2)
            return ui_pid()
        time.sleep(2)
    return None


def write_canvas(cmd: str) -> None:
    """Feed the SDR daemon with a command (it re-renders the canvas)."""
    sh(f"printf '{cmd}\\n' >> {DIR}/analog.cmd")


def test_pattern() -> None:
    """Colour bars in the canvas format the overlay reads."""
    w, h = 640, 360
    hdr = struct.pack("<IIIIIIiII", 0x5244534F, w, h, 1, 1, 5805, -40, 1, 60) + b"\x00" * 28
    row = b""
    for x in range(w):
        c = ((x * 8) % 256, (255 - x % 256), (x * 3) % 256)
        row += bytes((c[2], c[1], c[0], 255))
    open("/tmp/g3_canvas.bin", "wb").write(hdr + row * h + b"")
    subprocess.run([ADB, "push", "/tmp/g3_canvas.bin", f"{DIR}/sdr-canvas.bin"],
                   capture_output=True, timeout=120)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--off", action="store_true")
    ap.add_argument("--test-pattern", action="store_true")
    args = ap.parse_args()

    if not adb_ok():
        print("goggles not in ADB mode"); return 2

    if args.off:
        sh(f"rm -f {DIR}/analog-on")
        print("analog mode OFF (stock UI should repaint on next input)")
        return 0

    if not permissive():
        print("could not switch SELinux to permissive"); return 2
    p = ui_pid()
    if not p:
        sh("setprop dji.glasses_service 1")
        for _ in range(30):
            time.sleep(1)
            p = ui_pid()
            if p:
                break
    if not p:
        print("stock UI not running"); return 2
    prepare_mods()
    q = inject()
    print("ui pid", q)
    if not q:
        print("injection failed"); return 2
    log = sh(f"tail -5 {DIR}/analog-overlay.log")
    print(log.strip() if log.strip() else "analog-overlay log empty")
    if args.test_pattern:
        test_pattern()
    sh(f"touch {DIR}/analog-on")
    time.sleep(1.5)
    state = sh(f"cat {DIR}/analog-overlay.state 2>/dev/null").strip()
    print("state:", state or "(none)")
    print("analog mode ON — panel should now show the 640x360 canvas upscaled 3x")
    return 0


if __name__ == "__main__":
    sys.exit(main())
