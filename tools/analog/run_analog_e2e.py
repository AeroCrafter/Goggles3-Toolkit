#!/usr/bin/env python3
"""run_analog_e2e.py — bring up the analog pipeline and prove it end to end.

Runs, in order:
  1. tools/analog/install_analog_display.py  (ADB, permissive, payload, SDR
     bringup, daemon with analog source + scan/lock, ptrace injection of the
     safe mods into the stock UI)
  2. tools/device/verify_analog_display.py --keep  (colour bars -> panel ->
     capture -> PASS/FAIL)
  3. collects the evidence (screenshots, logs, status) into
     docs/evidence/analog-display/<timestamp>/

Options:
  --no-bringup     skip the volatile Sparrow2 bringup (UI/display path only)
  --skip-install   only run verify + evidence collection
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PY = sys.executable


def run(cmd: list[str], timeout: float = 1800) -> tuple[int, str]:
    print("+", " ".join(str(c) for c in cmd))
    try:
        r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    out = (r.stdout or "") + (r.stderr or "")
    print(out.rstrip()[-4000:])
    return r.returncode, out


def adb_ok() -> bool:
    out = subprocess.run(["adb", "devices", "-l"], capture_output=True, text=True).stdout
    return "e3t_zv902" in out


def adb_shell(cmd: str) -> str:
    r = subprocess.run(["adb", "shell", cmd], capture_output=True, text=True, timeout=180)
    return (r.stdout or "") + (r.stderr or "")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-bringup", action="store_true")
    ap.add_argument("--skip-install", action="store_true")
    args = ap.parse_args()

    stamp = time.strftime("%Y%m%d-%H%M%S")
    ev = REPO / "docs" / "evidence" / "analog-display" / stamp
    ev.mkdir(parents=True, exist_ok=True)

    if not adb_ok():
        print("goggles not in ADB mode — power-cycle the goggles, enable ADB, retry")
        return 2

    if not args.skip_install:
        cmd = [PY, REPO / "tools/analog/install_analog_display.py"]
        if args.no_bringup:
            cmd.append("--no-bringup")
        rc, _ = run(cmd)
        (ev / "install.log").write_text(_)
        if rc != 0:
            print("install returned", rc, "(continuing to verification if UI is up)")

    png = ev / "colour-bars.png"
    rc, out = run([PY, REPO / "tools/device/verify_analog_display.py",
                   "--keep", "--png", str(png)])
    (ev / "verify.log").write_text(out)

    # collect evidence
    logs = {
        "analog.status": f"/data/local/tmp/odji/analog.status",
        "analog-overlay.log": "/data/local/tmp/odji/analog-overlay.log",
        "analog-overlay.state": "/data/local/tmp/odji/analog-overlay.state",
        "loader.log": "/data/local/tmp/odji/loader.log",
        "analog-switch.log": "/data/local/tmp/odji/analog-switch.log",
        "sdr-daemon.log": "/data/local/tmp/odji/sdr-daemon.log",
        "screencap.log": "/data/local/tmp/odji/screencap.log",
    }
    for name, remote in logs.items():
        txt = adb_shell(f"cat {remote} 2>/dev/null")
        (ev / name).write_text(txt)
    status = adb_shell("cat /data/local/tmp/odji/analog-overlay.state 2>/dev/null; "
                       "ps -A 2>/dev/null | grep -E '[s]2_sdr_daemon'; "
                       "pidof dji_glasses; cat /sys/fs/selinux/enforce")
    (ev / "status.txt").write_text(status)
    # screen captures for the record
    for tag, remote in (("screen-a", "/data/local/tmp/odji/screencap.bin"),):
        loc = ev / f"{tag}.bin"
        subprocess.run(["adb", "pull", remote, str(loc)], capture_output=True, timeout=120)
    print("evidence ->", ev)
    print("RESULT:", "PASS" if rc == 0 else "FAIL")
    return rc


if __name__ == "__main__":
    sys.exit(main())
