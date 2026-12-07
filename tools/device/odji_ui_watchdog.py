#!/usr/bin/env python3
"""odji_ui_watchdog.py — keep the ODJI mods loaded across dji_glasses restarts.

The stock UI service can be restarted by init (or crash) which drops every
injected mod (analog picture, mute, ANALOG row...).  This host-side watchdog
polls adb, and whenever the UI pid changes it waits for the fresh process to
mature and injects a uniquely-named loader copy, which loads every
mod_*.so in /data/local/tmp/odji/mods.

Usage: python3 tools/device/odji_ui_watchdog.py [--stop-file /tmp/x]
Log:   /data/local/tmp/odji/watchdog.log
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ADB = "adb"
ODJI = "/data/local/tmp/odji"
LOADER = f"{ODJI}/libodji_loader.so"
INJECTOR = "/data/local/tmp/g3inject"
STOP = Path("/tmp/odji_watchdog.stop")


def sh(cmd: str, timeout: float = 60) -> str:
    try:
        r = subprocess.run([ADB, "shell", cmd], capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "") + (r.stderr or "")
    except Exception:
        return ""


def have_device() -> bool:
    try:
        out = subprocess.run([ADB, "devices"], capture_output=True, text=True, timeout=15).stdout
        return any("device" == line.split()[-1] or "device " in line for line in out.splitlines() if line.strip() and not line.startswith("List"))
    except Exception:
        return False


def ui_pid() -> str:
    out = sh("pidof dji_glasses").strip().split()
    return out[0] if out else ""


def log(msg: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    sh(f'e' + f'cho "{line}" >> {ODJI}/watchdog.log')


def already_loaded(pid: str) -> bool:
    try:
        out = sh(f"grep -c 'loader start, pid {pid}$' {ODJI}/loader.log")
        return out.strip() not in ("", "0")
    except Exception:
        return False


def inject() -> bool:
    pid = ui_pid()
    if not pid:
        return False
    name = f"{ODJI}/libodji_loader_wd_{int(time.time())}.so"
    sh(f"cp -f {LOADER} {name}; chmod 644 {name}")
    out = sh(f"timeout 60 {INJECTOR} {pid} {name}", timeout=90)
    return "dlopen handle=" in out and "handle=0" not in out


def main() -> int:
    last_pid = ""
    recent: list[float] = []
    log("watchdog start")
    while not STOP.exists():
        if not have_device():
            last_pid = ""
            time.sleep(3)
            continue
        pid = ui_pid()
        if pid and pid != last_pid and not already_loaded(pid):
            now = time.time()
            recent = [t for t in recent if now - t < 180] + [now]
            if len(recent) >= 4:
                log("UI is restarting repeatedly; cooling down 120s (not injecting)")
                time.sleep(120)
                recent = []
                continue
            log(f"new UI pid {pid}; waiting for it to settle")
            time.sleep(18)
            pid2 = ui_pid()
            if pid2 == pid:
                ok = inject()
                log(f"inject pid {pid} -> {'OK' if ok else 'FAILED'}")
                if ok:
                    last_pid = pid
                else:
                    time.sleep(10)
            continue
        time.sleep(3)
    log("watchdog stop")
    return 0


if __name__ == "__main__":
    sys.exit(main())
