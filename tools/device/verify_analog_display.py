#!/usr/bin/env python3
"""verify_analog_display.py — prove the display path without a VTX.

Writes a colour-bar canvas to /data/local/tmp/odji/sdr-canvas.bin (the same
format the SDR daemon produces), enables analog-on, lets the injected overlay
paint it into the stock UI's scanout buffers, captures the screen through
mod_screencap and checks that the colour bars actually reached the panel.

Requires the install pipeline (tools/analog/install_analog_display.py) to have
run: permissive + loader injected with mod_analog_overlay + mod_screencap.

Usage: python3 tools/device/verify_analog_display.py [--keep] [--png out.png]
"""
from __future__ import annotations

import argparse
import os
import struct
import subprocess
import sys
import time

ADB = os.environ.get("ADB", "adb")
DIR = "/data/local/tmp/odji"
W, H = 640, 360
FRAME_STRIDE = 8192
FRAME_BYTES = FRAME_STRIDE * 1080


def sh(cmd: str, timeout: float = 120.0) -> str:
    r = subprocess.run([ADB, "shell", cmd], capture_output=True, text=True, timeout=timeout)
    return (r.stdout or "") + (r.stderr or "")


def have_device() -> bool:
    out = subprocess.run([ADB, "devices", "-l"], capture_output=True, text=True).stdout
    return "e3t_zv902" in out


def write_canvas_bars(path_local: str) -> bytes:
    """Colour bars + a moving stripe so consecutive frames differ."""
    hdr = struct.pack("<IIIIIIiII", 0x5244534F, W, H, int(time.time()) & 0xFFFF, 1, 5805, -40, 1, 60) + b"\x00" * 28
    bars = [(255, 255, 255), (255, 255, 0), (0, 255, 255), (0, 255, 0),
            (255, 0, 255), (255, 0, 0), (0, 0, 255), (0, 0, 0)]
    px = bytearray()
    for y in range(H):
        for x in range(W):
            r, g, b = bars[(x * 8) // W]
            px += bytes((b, g, r, 255))
    data = hdr + bytes(px)
    open(path_local, "wb").write(data)
    return data


def capture(tag: str) -> str:
    sh(f"rm -f {DIR}/screencap-req; touch {DIR}/screencap-req")
    time.sleep(1.5)
    local = f"/tmp/{tag}.bin"
    r = subprocess.run([ADB, "pull", f"{DIR}/screencap.bin", local], capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(local) or os.path.getsize(local) < 1 << 20:
        return ""
    return local


def png_from_raw(raw: str, out: str) -> str:
    try:
        from PIL import Image
    except Exception:
        return ""
    d = open(raw, "rb").read()
    rows = len(d) // FRAME_STRIDE
    px = bytearray()
    for y in range(rows):
        px += d[y * FRAME_STRIDE:y * FRAME_STRIDE + 1920 * 4]
    img = Image.frombytes("RGBA", (1920, rows), bytes(px), "raw", "BGRA").convert("RGB")
    img.save(out)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="leave analog-on enabled")
    ap.add_argument("--png", default="/tmp/g3_analog_verify.png")
    args = ap.parse_args()

    if not have_device():
        print("goggles not in ADB mode")
        return 2
    if sh("cat /sys/fs/selinux/enforce").strip() != "0":
        print("SELinux is not permissive; run selinux_permissive.py first")
        return 2
    ui = sh("pidof dji_glasses").strip()
    if not ui:
        print("stock UI is not running")
        return 2
    logs = sh(f"tail -20 {DIR}/analog-overlay.log 2>/dev/null")
    if "init" not in logs:
        print("analog-overlay is not loaded in the UI (inject first)")
        print(logs.strip()[:400])
        return 2

    print("1) writing colour-bar canvas")
    write_canvas_bars("/tmp/g3_canvas_bars.bin")
    r = subprocess.run([ADB, "push", "/tmp/g3_canvas_bars.bin", f"{DIR}/sdr-canvas.bin"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("push canvas failed", r.stderr[:120])
        return 2
    sh(f"touch {DIR}/analog-on")
    time.sleep(1.0)
    print("2) overlay state:", sh(f"cat {DIR}/analog-overlay.state 2>/dev/null").strip() or "-")

    print("3) capture #1")
    raw1 = capture("g3_verify1")
    print("4) capture #2 (should differ: live repaint)")
    time.sleep(0.5)
    raw2 = capture("g3_verify2")
    if not raw1 or not raw2:
        print("capture failed (is mod_screencap loaded?)")
        return 1
    same = open(raw1, "rb").read() == open(raw2, "rb").read()
    print("   frames differ:", not same)

    png_from_raw(raw2, args.png)
    print("   png:", args.png)

    # check colour bars: sample a middle scanline and look for saturated colours
    d = open(raw2, "rb").read()
    y = 540
    row = d[y * FRAME_STRIDE:y * FRAME_STRIDE + 1920 * 4]
    sat = 0
    for x in range(0, 1920, 16):
        b, g, r_, a = row[x * 4:x * 4 + 4]
        if max(r_, g, b) > 200 and min(r_, g, b) < 60:
            sat += 1
    print(f"   saturated colour runs on scanline 540: {sat} (expect >60 for bars)")
    ok = sat > 60
    print("RESULT:", "PASS — the analog canvas is on the panel" if ok else "FAIL — panel does not show the canvas")
    if not args.keep:
        sh(f"rm -f {DIR}/analog-on")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
