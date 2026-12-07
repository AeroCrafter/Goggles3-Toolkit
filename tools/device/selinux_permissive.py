#!/usr/bin/env python3
"""selinux_permissive.py — temporarily switch the goggles' SELinux to permissive.

Why: a manually launched `dji_glasses` (needed to load our LD_PRELOAD mods) gets
broken by SELinux denials while enforcing (display/DSP init fails); with
permissive the same launch renders normally.  The switch is a write to the
kernel's `selinux_state.enforcing` byte through /dev/mem — it does NOT persist:
a power-cycle restores enforcing.

Discovery (facts from the public natartos/shramko research, implementation ours):
  * the kernel data area lives in /proc/iomem (may be unreadable while enforcing,
    then the low-memory window 0x00080000..0x02000000 is scanned instead);
  * selinux_state starts with   bool disabled, enforcing, checkreqprot,
    initialized=1, then policycap[4..12] bits, then two aligned, distinct kernel
    pointers (avc, ss).  We look for byte0=0, byte1=enforcing(1), byte3=1 and a
    matching pointer pair, requiring a unique hit before writing anything.

Usage (Mac, goggles in ADB mode, root shell):
  tools/device/selinux_permissive.py            # report + switch to permissive
  tools/device/selinux_permissive.py --restore  # switch back to enforcing
  tools/device/selinux_permissive.py --dry-run  # discovery only, no write
"""
from __future__ import annotations

import argparse
import os
import re
import struct
import subprocess
import sys

ADB = os.environ.get("ADB", "adb")


def sh(cmd: str, timeout: float = 120.0) -> str:
    r = subprocess.run([ADB, "shell", cmd], capture_output=True, text=True, timeout=timeout)
    return (r.stdout or "") + (r.stderr or "")


def exec_out(cmd: str, timeout: float = 180.0) -> bytes:
    r = subprocess.run([ADB, "exec-out", cmd], capture_output=True, timeout=timeout)
    return r.stdout or b""


def selinux_state() -> str:
    out = sh("getenforce 2>/dev/null; cat /sys/fs/selinux/enforce 2>/dev/null").lower()
    if "permissive" in out or any(l.strip() == "0" for l in out.splitlines()):
        return "permissive"
    if "enforcing" in out or any(l.strip() == "1" for l in out.splitlines()):
        return "enforcing"
    return "unknown"


def has_busybox() -> bool:
    return "busybox" in sh("which busybox 2>/dev/null; busybox 2>/dev/null | head -1")


def read_mem(start: int, end: int, timeout: float = 180.0) -> bytes:
    start &= ~0xFFF
    end = (end + 0xFFF) & ~0xFFF
    if not (0 < end - start <= (64 << 20)):
        return b""
    if has_busybox():
        return exec_out("busybox dd if=/dev/mem bs=4096 skip=%d count=%d 2>/dev/null"
                        % (start // 4096, (end - start) // 4096), timeout=timeout)
    # toybox fallback: dd with explicit skip/count
    return exec_out("dd if=/dev/mem bs=4096 skip=%d count=%d 2>/dev/null"
                    % (start // 4096, (end - start) // 4096), timeout=timeout)


def kernel_pointer(v: int) -> bool:
    return (v >> 48) == 0xFFFF and (v & 7) == 0 and v < 0xFFFFFFFFFFFFF000


def find_candidates(enforcing: int) -> tuple[int, list[int], int]:
    """Return (window_start, candidate addrs, bytes_read)."""
    m = re.search(r"([0-9a-fA-F]+)-([0-9a-fA-F]+)\s*:\s*Kernel data", sh("cat /proc/iomem 2>/dev/null"))
    if m:
        start = int(m.group(1), 16) & ~0xFFF
        end = (int(m.group(2), 16) + 0x1000) & ~0xFFF
    else:
        start, end = 0x00080000, 0x02000000
    data = read_mem(start, end)
    print(f"  scanned 0x{start:x}..0x{end:x}, read {len(data)} bytes", flush=True)
    if len(data) < (4 << 20):
        return start, [], len(data)
    found: list[int] = []
    for off in range(0, len(data) - 64, 4):
        b = data[off:off + 4]
        if b[0] != 0 or b[1] != enforcing or b[2] not in (0, 1) or b[3] != 1:
            continue
        for ncap in range(4, 13):
            if any(c not in (0, 1) for c in data[off + 4:off + 4 + ncap]):
                break
            p = (off + 4 + ncap + 7) & ~7
            if any(data[off + 4 + ncap:p]):
                continue
            avc, ss = struct.unpack_from("<QQ", data, p)
            if kernel_pointer(avc) and kernel_pointer(ss) and avc != ss:
                found.append(start + off)
                break
    return start, found, len(data)


def devmem_read(addr: int, width: int = 8) -> int | None:
    out = sh(f"busybox devmem 0x{addr:X} {width} 2>/dev/null || dd if=/dev/mem bs=1 skip={addr} count={width // 8} 2>/dev/null | hexdump -e '1/1 \"%02x\"' 2>/dev/null")
    m = re.findall(r"0x([0-9A-Fa-f]+)", out)
    if m:
        return int(m[-1], 16)
    m = re.findall(r"\b([0-9A-Fa-f]{2})\b", out)
    return int(m[-1], 16) if m else None


def devmem_write_byte(addr: int, value: int) -> bool:
    if has_busybox():
        sh(f"busybox devmem 0x{addr:X} 8 0x{value:02X}")
        return True
    # toybox fallback: printf the byte and dd it to /dev/mem at the address
    out = sh(f"printf '\\x{value:02X}' | dd of=/dev/mem bs=1 seek={addr} count=1 2>&1")
    return "error" not in out.lower() and "denied" not in out.lower()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--restore", action="store_true", help="write enforcing back (1)")
    ap.add_argument("--dry-run", action="store_true", help="discover only, never write")
    args = ap.parse_args()

    devs = subprocess.run([ADB, "devices", "-l"], capture_output=True, text=True).stdout
    if "e3t_zv902" not in devs:
        print("goggles not in ADB mode"); return 2
    if "uid=0" not in sh("id"):
        print("no root shell"); return 2

    state = selinux_state()
    print(f"current SELinux: {state}")
    target = 0 if not args.restore else 1
    if (state == "permissive" and target == 0) or (state == "enforcing" and target == 1):
        print("already in requested state"); return 0

    start, cands, nread = find_candidates(enforcing=(1 - target))
    print(f"candidates: {[hex(a) for a in cands]}")
    if len(cands) != 1:
        print("refusing to write: expected exactly one candidate")
        return 1
    addr = cands[0]
    word = devmem_read(addr, 32)
    print(f"selinux_state at 0x{addr:x}, word=0x{word:08X}" if word is not None else "could not read back state word")
    if args.dry_run:
        print("dry run: not writing")
        return 0
    if word is not None:
        expected = 0x01000100 if target == 0 else 0x01000000
        if word != expected:
            print(f"refusing to write: unexpected word 0x{word:08X} (expected 0x{expected:08X})")
            return 1
    if not devmem_write_byte(addr + 1, target):
        print("write failed"); return 1
    back = devmem_read(addr + 1, 8)
    state2 = selinux_state()
    print(f"wrote enforcing={target} -> readback={back} state={state2}")
    return 0 if state2 == ("permissive" if target == 0 else "enforcing") else 1


if __name__ == "__main__":
    sys.exit(main())
