#!/usr/bin/env python3
"""odji_selftest.py — host-side self-test for the ANALOG row in the stock UI.

Does the whole loop without asking the user to press anything:
  1. make SELinux permissive (tools/device/selinux_permissive.py),
  2. restart the init-managed stock UI and wait for a stable pid,
  3. inject the ODJI loader with the safe mod set (analog-switch + probe),
  4. drive keys with evdev `sendevent` (the same path the goggles' own buttons
     use — the stock UI reads /dev/input directly) and watch the mod logs to
     find the 状态 -> 切换 -> 选择机型 screen,
  5. report whether the model list asked for the extra row:
        "Size() live_count=10 -> 11"  and  "At(10): templates ...".

Usage:  python3 tools/device/odji_selftest.py [--keep] [--full]
        --keep: leave the injected UI running (no stock restore at the end)
        --full: try more key sequences (slower)
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time

ADB = os.environ.get("ADB", "adb")
DIR = "/data/local/tmp/odji"
G3 = "/data/local/tmp/g3inject"
LOADER = f"{DIR}/libodji_loader.so"
SAFE_MODS = ["mod_analog_switch.so", "mod_probe.so"]

KEYS = {"back": 158, "enter": 28, "up": 103, "down": 108,
        "left": 105, "right": 106, "esc": 1, "menu": 139, "home": 102}


def sh(cmd: str, timeout: float = 120.0) -> str:
    r = subprocess.run([ADB, "shell", cmd], capture_output=True, text=True, timeout=timeout)
    return (r.stdout or "") + (r.stderr or "")


def adb_ok() -> bool:
    out = subprocess.run([ADB, "devices"], capture_output=True, text=True).stdout
    return "e3t_zv902" in out


def pid() -> str | None:
    out = sh("pidof dji_glasses").split()
    return out[0] if out else None


def stable_pid(want: str | None = None, settle: int = 25) -> str | None:
    last = None
    for _ in range(settle * 2):
        p = pid()
        if p and (want is None or p == want):
            if p == last:
                return p
            last = p
        else:
            last = p
        time.sleep(0.5)
    return last


def selinux_permissive() -> bool:
    if sh("cat /sys/fs/selinux/enforce").strip() == "0":
        return True
    root = os.path.join(os.path.dirname(__file__), "..", "..")
    tool = os.path.normpath(os.path.join(root, "tools/device/selinux_permissive.py"))
    r = subprocess.run([sys.executable, tool], capture_output=True, text=True, timeout=300)
    print(r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr.strip()[:200])
    return sh("cat /sys/fs/selinux/enforce").strip() == "0"


def restart_ui() -> str | None:
    p = pid()
    if p:
        sh(f"kill -9 {p}")
    for _ in range(40):
        time.sleep(1)
        p = pid()
        if p and stable_pid(p, 4) == p:
            return p
    return pid()


def prepare_mods(safe: bool) -> None:
    """Keep only the safe mod set in the loader dir (others moved aside)."""
    sh(f"mkdir -p {DIR}/mods-risky {DIR}/mods-off")
    for m in safe:
        sh(f"[ -f {DIR}/mods-off/{m} ] && mv {DIR}/mods-off/{m} {DIR}/mods/ 2>/dev/null; true")
    if safe:
        for line in sh(f"ls {DIR}/mods").split():
            if line.endswith(".so") and line not in safe:
                sh(f"mv {DIR}/mods/{line} {DIR}/mods-risky/ 2>/dev/null")
    sh(f"rm -f {DIR}/DISABLED {DIR}/state")
    sh(f"touch {DIR}/analog-switch-on {DIR}/probe-on")
    sh(f"rm -f {DIR}/analog-switch.log {DIR}/probe.log")


def inject() -> bool:
    p = stable_pid()
    if not p:
        print("no UI pid")
        return False
    sh(f"chmod 755 {G3} 2>/dev/null")
    for attempt in range(6):
        out = sh(f"{G3} {p} {LOADER}", timeout=180)
        if "detached, done" in out and "handle=0" not in out:
            time.sleep(3)
            print("injected:", [l for l in out.splitlines() if "dlopen" in l][-1:])
            return pid() == p
        time.sleep(2)
    print("inject failed:", out[-200:])
    return False


def log_lines(name: str) -> int:
    out = sh(f"wc -l < {DIR}/{name} 2>/dev/null").strip()
    return int(out) if out.isdigit() else 0


def log_tail(name: str, n: int = 8) -> str:
    return sh(f"tail -{n} {DIR}/{name} 2>/dev/null").strip()


def send_key(name: str, evdev: str) -> bool:
    code = KEYS.get(name)
    if code is None:
        return False
    cmd = (f"sendevent {evdev} 1 {code} 1; sendevent {evdev} 0 0 0; "
           f"sendevent {evdev} 1 {code} 0; sendevent {evdev} 0 0 0")
    sh(cmd)
    return True


def run_sequence(seq: list[str], evdev: str) -> tuple[bool, str]:
    before = log_lines("probe.log") + log_lines("analog-switch.log")
    for k in seq:
        if not send_key(k, evdev):
            continue
        time.sleep(0.7)
        p = pid()
        if not p:
            return False, "ui died"
    time.sleep(0.5)
    after = log_lines("probe.log") + log_lines("analog-switch.log")
    return after > before, f"logs {before}->{after}"


def find_list(evdev: str, full: bool) -> tuple[bool, str]:
    """Try key sequences until the model list (ItemMenuDataSource) is queried."""
    seqs = [
        ["back"],
        ["back", "down"],
        ["back", "down", "enter"],
        ["back", "enter"],
        ["enter"],
        ["menu"],
        ["esc"],
    ]
    if full:
        seqs += [
            ["back", "down", "down", "enter"],
            ["back", "down", "down", "down", "enter"],
            ["back", "enter", "down", "enter"],
            ["enter", "down", "enter"],
            ["back", "down", "down", "down", "down", "down", "enter"],
            ["esc", "down", "enter"],
        ]
    for seq in seqs:
        ok, info = run_sequence(seq, evdev)
        joined = " ".join(seq)
        print(f"  [{evdev}] {joined:40s} {info}")
        if ok:
            print("  new log:", log_tail("probe.log", 6).replace("\n", " | "))
            print("  switch log:", log_tail("analog-switch.log", 6).replace("\n", " | "))
            return True, joined
        if "ui died" in info:
            break
    return False, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--full", action="store_true")
    args = ap.parse_args()

    if not adb_ok():
        print("goggles not in ADB mode"); return 2
    if not selinux_permissive():
        print("could not make SELinux permissive"); return 2
    p = restart_ui()
    print("stock ui pid", p)
    if not p:
        return 2
    prepare_mods(True)
    if not inject():
        print("injection failed"); return 2
    print("switch log:", log_tail("analog-switch.log", 6).replace("\n", " | "))
    print("probe log:", log_tail("probe.log", 6).replace("\n", " | "))

    found = False
    for dev in ("/dev/input/event0", "/dev/input/event1", "/dev/input/event3"):
        print(f"trying keys on {dev}")
        found, seq = find_list(dev, args.full)
        if found:
            print(f"menu activity found with {dev}: {seq}")
            break
        if not pid():
            print("ui died, re-injecting")
            p = restart_ui()
            if not p or not inject():
                break
    print("---- analog-switch.log ----")
    print(log_tail("analog-switch.log", 20))
    print("---- probe.log ----")
    print(log_tail("probe.log", 20))
    ok = "Size()" in log_tail("analog-switch.log", 40) or "At(" in log_tail("analog-switch.log", 40)
    print("ANALOG-row hook exercised:", ok)
    if not args.keep:
        print("restoring stock UI")
        sh(f"p=$(pidof dji_glasses); [ -n \"$p\" ] && kill -9 $p; sleep 4; setprop dji.glasses_service 1")
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
