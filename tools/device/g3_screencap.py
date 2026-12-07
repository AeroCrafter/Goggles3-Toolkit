#!/usr/bin/env python3
"""g3_screencap.py — capture what the goggles' UI process is scanning out.

The stock UI maps its scanout DMA-buffers into its own address space as
"dmabuf"/"ion" VMAs.  On fw 1600 these are split into many small (~40 KB)
contiguous VMAs, and the real frame may also be the stride-8192 variant
(0x870000 bytes, 2048 px * 1080 * 4).  This tool coalesces contiguous
dmabuf/ion VMAs per process, finds a run big enough for one frame, reads it
with the g3inject memory reader (process_vm_readv) and writes a PNG.

Usage:
  python3 tools/device/g3_screencap.py [--pid PID] [-o out.png] [--stride 8192|7680]
                                     [--frame 0x7e9000|0x870000] [--raw out.bgra]
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys

ADB = os.environ.get("ADB", "adb")
G3 = "/data/local/tmp/g3inject"


def sh(cmd: str, timeout: float = 120.0) -> str:
    r = subprocess.run([ADB, "shell", cmd], capture_output=True, text=True, timeout=timeout)
    return (r.stdout or "") + (r.stderr or "")


def shb(cmd: str, timeout: float = 300.0) -> bytes:
    r = subprocess.run([ADB, "exec-out", cmd], capture_output=True, timeout=timeout)
    return r.stdout or b""


def find_pid(explicit: str | None = None) -> str | None:
    if explicit:
        return explicit
    out = sh("pidof dji_glasses").split()
    return out[0] if out else None


def maps(pid: str) -> list[tuple[int, int, str, str]]:
    out = sh(f"cat /proc/{pid}/maps")
    rows = []
    for line in out.splitlines():
        m = re.match(r"([0-9a-f]+)-([0-9a-f]+)\s+(\S+)\s+(\S+)\s+\S+\s+\S+\s*(.*)", line)
        if not m:
            continue
        rows.append((int(m.group(1), 16), int(m.group(2), 16), m.group(3), m.group(5).strip()))
    return rows


def runs(rows: list[tuple[int, int, str, str]]) -> list[tuple[int, int]]:
    """Contiguous runs of dmabuf/ion mappings."""
    out: list[tuple[int, int]] = []
    cur_s = cur_e = None
    for s, e, perms, path in rows:
        mark = path if path else ""
        is_dm = ("dmabuf" in mark) or ("ion" in mark) or ("gralloc" in mark)
        if is_dm:
            if cur_e == s:
                cur_e = e
            else:
                if cur_s is not None:
                    out.append((cur_s, cur_e))
                cur_s, cur_e = s, e
    if cur_s is not None:
        out.append((cur_s, cur_e))
    return out


def read_mem(pid: str, addr: int, length: int) -> bytes:
    """Read target memory: dd from /proc/<pid>/mem on the device (page aligned),
    then pull the file.  Falls back to g3inject's process_vm_readv reader."""
    start = addr & ~0xFFF
    skip_pages = start // 4096
    count_pages = (addr - start + length + 0xFFF) // 4096
    tmp = "/data/local/tmp/odji/cap.bin"
    out = sh(f"dd if=/proc/{pid}/mem of={tmp} bs=4096 skip={skip_pages} "
             f"count={count_pages} 2>&1; ls -l {tmp} 2>/dev/null", timeout=120)
    if "No such" in out or "Permission denied" in out or "cannot" in out.lower():
        return shb(f"{G3} --read {pid} {hex(addr)} {hex(length)}")
    pull = subprocess.run([ADB, "pull", tmp, "/tmp/g3_cap_raw.bin"],
                          capture_output=True, text=True, timeout=180)
    if pull.returncode != 0 or not os.path.exists("/tmp/g3_cap_raw.bin"):
        return b""
    data = open("/tmp/g3_cap_raw.bin", "rb").read()
    off = addr - start
    return data[off:off + length]


def to_png(raw: bytes, stride: int, out_path: str) -> str:
    w, h = 1920, 1080
    need = stride * h
    if len(raw) < need:
        h = len(raw) // stride
        if h <= 0:
            raise SystemExit("captured bytes too small")
    try:
        from PIL import Image
    except Exception:
        SystemExit("PIL not available")
    px = bytearray()
    for y in range(h):
        row = raw[y * stride:y * stride + w * 4]
        if len(row) < w * 4:
            row = row + b"\x00" * (w * 4 - len(row))
        px += row
    img = Image.frombytes("RGBA", (w, h), bytes(px), "raw", "BGRA")
    img.convert("RGB").save(out_path)
    return out_path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid")
    ap.add_argument("-o", "--out", default="/tmp/g3_screen.png")
    ap.add_argument("--raw", default="")
    ap.add_argument("--stride", type=int, default=0, help="8192 (0x870000 frame) or 7680 (0x7e9000)")
    ap.add_argument("--frame", default="", help="0x7e9000 or 0x870000")
    ap.add_argument("--list", action="store_true", help="only list candidate runs")
    args = ap.parse_args()

    pid = find_pid(args.pid)
    if not pid:
        print("goggles UI not running (adb ok?)")
        return 2
    rs = runs(maps(pid))
    print(f"pid {pid}: {len(rs)} dmabuf/ion run(s)")
    for s, e in rs:
        print(f"  0x{s:x}-0x{e:x}  size=0x{e - s:x} ({e - s})")
    if args.list:
        return 0
    if not rs:
        print("no dmabuf/ion VMAs found")
        return 1

    frames = []
    if args.frame:
        frames.append(int(args.frame, 0))
    frames += [0x870000, 0x7E9000]
    cand = []
    for s, e in rs:
        for fsz in frames:
            if e - s >= fsz:
                cand.append((s, e, fsz))
                break
    if not cand:
        # fall back to the biggest run
        cand = [(s, e, 0x7E9000 if e - s >= 0x7E9000 else 0x870000) for s, e in rs]
        cand.sort(key=lambda c: c[1] - c[0], reverse=True)
        if not cand:
            print("no run large enough")
            return 1
        print("warning: falling back to biggest run")
    cand.sort(key=lambda c: c[1] - c[0], reverse=True)

    chosen = None
    raw = b""
    for s, e, fsz in cand[:4]:
        raw = read_mem(pid, s, fsz)
        if len(raw) < 0x100000:
            continue
        # crude non-blank test: count non-zero bytes in first 256 KB
        nz = sum(1 for b in raw[:1 << 18] if b)
        print(f"candidate 0x{s:x} size=0x{e - s:x} read={len(raw)} non-zero(first 256KB)={nz}")
        if nz > 1000:
            chosen = (s, e, fsz)
            break
    if chosen is None:
        print("all candidates blank")
        return 1
    s, e, fsz = chosen
    stride = args.stride or (8192 if fsz == 0x870000 else 7680)
    if len(raw) > fsz:
        raw = raw[:fsz]
    if args.raw:
        open(args.raw, "wb").write(raw)
        print("raw ->", args.raw)
    try:
        to_png(raw, stride, args.out)
        print("png ->", args.out, "(stride", stride, ")")
    except SystemExit as ex:
        print("png failed:", ex)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
