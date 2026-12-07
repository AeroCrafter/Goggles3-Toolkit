#!/usr/bin/env python3
"""prepare_row_test.py — one-shot setup for validating the ANALOG row in the
stock "选择机型" list (safe path: no heap scanning, no object cloning).

Steps: ADB check → permissive check → push overlay/screencap/analog-switch/
actprobe into /data/local/tmp/odji/mods → restart stock UI (init respawns it)
→ wait for watchdog/manual injection → print next actions.

After this, open 状态 → 上 → 切换 → 选择机型 once; then run
    python3 tools/device/test_extra_row.py
to exercise At(ds,10) and inspect the logs.
"""
from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PRE = REPO / "ThirdParty" / "OpenDJI" / "prebuilt"
ODJI = "/data/local/tmp/odji"
ADB = "adb"
INJ = "/data/local/tmp/g3inject"
LOADER = f"{ODJI}/libodji_loader.so"
MODS = ["mod_analog_overlay.so", "mod_screencap.so", "mod_analog_switch.so", "mod_actprobe.so"]


def sh(cmd: str, timeout: float = 120) -> str:
    try:
        r = subprocess.run([ADB, "shell", cmd], capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return f"ERR {e}"


def push(local: Path, remote: str) -> bool:
    r = subprocess.run([ADB, "push", str(local), remote], capture_output=True, text=True)
    return r.returncode == 0


def have_device() -> bool:
    out = subprocess.run([ADB, "devices"], capture_output=True, text=True).stdout
    return any(("device" in line and "offline" not in line) for line in out.splitlines() if "\t" in line)


def ui_pid() -> str:
    return (sh("pidof dji_glasses").strip().split() or [""])[0]


def wait_ui(stop: str = "") -> str:
    for _ in range(60):
        pid = ui_pid()
        if pid and pid != stop:
            return pid
        time.sleep(1)
    return ""


def main() -> int:
    if not have_device():
        print("goggles not in ADB mode — power cycle them, then run the one-click installer first")
        return 2

    enforce = sh("cat /sys/fs/selinux/enforce").strip()
    print("selinux enforce =", enforce)
    if enforce != "0":
        print("!! SELinux is enforcing; run tools/device/selinux_permissive.py first")
        return 3

    print("pushing payloads…")
    sh(f"mkdir -p {ODJI}/mods {ODJI}/mods-risky")
    for m in MODS:
        if not push(PRE / m, f"{ODJI}/mods/{m}"):
            print("push failed:", m)
            return 4
    sh(f"chmod 644 {ODJI}/mods/*.so")
    sh(f"rm -f {ODJI}/analog-switch.log {ODJI}/actprobe.log {ODJI}/ds-ptr {ODJI}/capset-on {ODJI}/sniff-on")

    # restart the stock UI; init respawns it and the watchdog re-injects mods
    old = ui_pid()
    print("restarting stock UI (old pid %s)…" % old)
    sh("kill -9 $(pidof dji_glasses)")
    pid = wait_ui(stop=old)
    if not pid:
        print("UI did not come back")
        return 5
    time.sleep(20)
    pid = ui_pid()
    print("new UI pid:", pid)

    # inject with a unique loader copy (mods dir now holds our set)
    sh(f"cp -f {LOADER} {ODJI}/libodji_loader_rowtest.so; chmod 644 {ODJI}/libodji_loader_rowtest.so")
    out = sh(f"timeout 60 {INJ} {pid} {ODJI}/libodji_loader_rowtest.so", timeout=90)
    print("inject:", "OK" if "dlopen handle=" in out and "handle=0" not in out else out.strip()[-120:])
    time.sleep(3)
    print(sh(f"tail -6 {ODJI}/loader.log"))
    print()
    print("NOW: on the goggles open 状态 → 上 → 切换 → 选择机型 and stay 10 s,")
    print("then run:  python3 tools/device/test_extra_row.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
