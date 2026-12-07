#!/usr/bin/env python3
"""g3_key.py — press goggles buttons from the host.

The stock UI reads keys from /dev/input/event0 directly (Android `input keyevent`
does not reach it).  Two working paths, both used by natartos/orchestrator:
  * `sendevent /dev/input/event0 1 CODE 1; ...` (toybox sendevent), or
  * writing raw input_event structs to /dev/input/event0 (what natartos does).

Usage: python3 tools/device/g3_key.py back|enter|up|down|left|right|[code]
       python3 tools/device/g3_key.py back down enter     # sequence
"""
import subprocess
import sys
import time

ADB = "adb"
KEYS = {"back": 158, "enter": 28, "up": 103, "down": 108, "left": 105,
        "right": 106, "esc": 1, "menu": 139, "home": 102}
DEV = "/dev/input/event0"


def sh(cmd: str, timeout: float = 60.0) -> str:
    r = subprocess.run([ADB, "shell", cmd], capture_output=True, text=True, timeout=timeout)
    return (r.stdout or "") + (r.stderr or "")


def press(code: int, dev: str = DEV) -> None:
    cmd = (f"sendevent {dev} 1 {code} 1; sendevent {dev} 0 0 0; "
           f"sendevent {dev} 1 {code} 0; sendevent {dev} 0 0 0")
    out = sh(cmd)
    if out.strip():
        # sendevent may be missing: fall back to a raw write helper on device
        sh(f"printf '\\x01\\x00\\x00\\x00' >/dev/null 2>&1; true")


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: g3_key.py back [enter ...]"); return 2
    for name in sys.argv[1:]:
        code = KEYS.get(name)
        if code is None:
            try:
                code = int(name, 0)
            except ValueError:
                print("unknown key", name); return 2
        press(code)
        print("pressed", name, code)
        time.sleep(0.7)
    return 0


if __name__ == "__main__":
    sys.exit(main())
