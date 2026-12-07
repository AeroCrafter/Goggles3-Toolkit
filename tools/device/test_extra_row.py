#!/usr/bin/env python3
"""test_extra_row.py — validate the extra ANALOG row in the stock switch list
WITHOUT heap scanning.

Pipeline (all safe, no active memory scanning):
  1. wait for adb device + the analog-switch mod (extra-row build);
  2. read /data/local/tmp/odji/ds-ptr which the Size(ds) hook writes the first
     time the stock UI queries the list size (i.e. when the user opens the
     "选择机型" screen once);
  3. resolve the live At() address via remote dlsym and call At(ds, 10);
     the mod deep-copies the last row's MxBindableMenuItemData and renames its
     caption to ANALOG;
  4. report the returned data pointer and whether the UI stayed alive.

Usage: python3 tools/device/test_extra_row.py [--pid PID] [--no-call]
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ADB = "adb"
INJ = "/data/local/tmp/g3inject"
ODJI = "/data/local/tmp/odji"


def sh(cmd: str, timeout: float = 60) -> str:
    try:
        r = subprocess.run([ADB, "shell", cmd], capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "") + (r.stderr or "")
    except Exception:
        return ""


def ui_pid() -> str:
    out = sh("pidof dji_glasses").strip().split()
    return out[0] if out else ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", default="")
    ap.add_argument("--no-call", action="store_true")
    args = ap.parse_args()

    pid = args.pid or ui_pid()
    if not pid:
        print("goggles not in ADB mode / UI not running")
        return 2
    print("UI pid:", pid)

    ds = ""
    deadline = time.time() + 300
    while time.time() < deadline:
        ds = sh(f"cat {ODJI}/ds-ptr 2>/dev/null").strip()
        if re.fullmatch(r"[0-9a-f]+", ds or ""):
            break
        print("waiting for you to open 状态 → 切换 → 选择机型 once… (~%d s)" % int(deadline - time.time()))
        time.sleep(5)
    if not re.fullmatch(r"[0-9a-f]+", ds or ""):
        print("no ds-ptr yet (list was not opened)")
        return 3
    print("data source ds =", ds)

    sym = sh(f"{INJ} --sym {pid} DuStatusMenuUavSwitchItemMenuDataSource_At")
    m = re.search(r"dlsym=([0-9a-f]+)", sym or "")
    if not m:
        print("cannot resolve At:", sym)
        return 4
    at = int(m.group(1), 16)
    print(f"At runtime = 0x{at:x}")
    if args.no_call:
        return 0

    out = sh(f"{INJ} --call {pid} 0x{at:x} 0x{int(ds, 16):x} 10")
    print("call:", out.strip())
    time.sleep(1)
    print("ui pid after call:", ui_pid())
    print("--- analog-switch.log tail ---")
    print(sh(f"tail -8 {ODJI}/analog-switch.log"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
