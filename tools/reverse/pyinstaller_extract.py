#!/usr/bin/env python3
"""pyinstaller_extract.py — unpack a PyInstaller one-file executable (Windows PE / ELF).

Why this exists
---------------
The Analog RX store helper (``FIVAHelper.exe``) is a PyInstaller 6.x one-file bundle.
The official ``pyinstxtractor`` targets older layouts and is awkward on
Python 3.12 archives; this script only needs the on-disk CArchive:

    [... PE/ELF stub ...][ CArchive: entries payload ][ TOC ][ cookie 88B ]

and reconstructs the bundled file tree (``engine/...``, ``payload/...``, ...)
with the original relative paths (PyInstaller stores Windows paths with ``\\``).

Usage
-----
    python3 tools/reverse/pyinstaller_extract.py ~/Downloads/FIVAHelper.exe -o /tmp/plugin-helper
    python3 tools/reverse/pyinstaller_extract.py <exe> -o <dir> --list      # only print TOC
    python3 tools/reverse/pyinstaller_extract.py <exe> -o <dir> --allow-unknown
        # skip the expected-SHA gate (default: refuse unknown bundles)

Outputs
-------
    <out>/<relative paths...>         extracted files
    <out>/_archive.json               {cookie, entries:[{name,size,code,compressed}]}

Safety
------
- Read-only on the input executable; refuses to overwrite an existing output dir
  unless ``--force``.
- Never executes anything from the bundle.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import sys
import zlib
from dataclasses import dataclass, asdict

MAGIC = b"MEI\x0c\x0b\x0a\x0b\x0e"
COOKIE_FMT = "!8sIIII64s"          # magic, pkg_len, toc, toc_len, pyver, pylib
COOKIE_LEN = struct.calcsize(COOKIE_FMT)

# Known-good Analog RX helper (kept explicit so an unexpected download is caught).
KNOWN_SHA256 = {
    "3ccddb00bc987cd8deb921bf6b9e7df60f8da9ce190b68bac5df0288618c6ddd":
        "FIVAHelper.exe (商店（fivasystem.top）, 2026-12-08, 45,367,738 bytes)",
}


@dataclass
class Entry:
    name: str
    offset: int
    compressed_size: int
    size: int
    compressed: bool
    code: str


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_cookie(data: bytes) -> tuple[int, int, int, int, str]:
    index = data.rfind(MAGIC)
    if index < 0:
        raise SystemExit("not a PyInstaller bundle: MEI cookie not found")
    if index + COOKIE_LEN > len(data):
        raise SystemExit("truncated PyInstaller cookie")
    magic, pkg_len, toc, toc_len, pyver, pylib = struct.unpack(
        COOKIE_FMT, data[index:index + COOKIE_LEN]
    )
    if magic != MAGIC:
        raise SystemExit("bad PyInstaller cookie magic")
    return index, pkg_len, toc, toc_len, pyver, pylib.split(b"\x00")[0].decode("utf-8", "replace")


def read_toc(data: bytes, pkg_start: int, toc: int, toc_len: int) -> list[Entry]:
    entries: list[Entry] = []
    pos = pkg_start + toc
    end = pos + toc_len
    while pos + 18 <= end:
        (entry_len,) = struct.unpack("!I", data[pos:pos + 4])
        if entry_len == 0:
            break
        offset, csize, usize = struct.unpack("!III", data[pos + 4:pos + 16])
        compressed = data[pos + 16] != 0
        code = chr(data[pos + 17])
        name = data[pos + 18:pos + entry_len].split(b"\x00")[0].decode("utf-8", "replace")
        entries.append(Entry(name.replace("\\", "/"), offset, csize, usize, compressed, code))
        pos += entry_len
    return entries


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("executable")
    parser.add_argument("-o", "--out", required=True, help="output directory (created)")
    parser.add_argument("--list", action="store_true", help="print the archive table of contents only")
    parser.add_argument("--force", action="store_true", help="allow writing into a non-empty output dir")
    parser.add_argument("--allow-unknown", action="store_true", help="do not require a known SHA256")
    parser.add_argument("--top", type=int, default=25, help="how many largest entries to print (default 25)")
    args = parser.parse_args(argv)

    source = os.path.expanduser(args.executable)
    if not os.path.isfile(source):
        raise SystemExit(f"no such file: {source}")

    digest = sha256_file(source)
    known = KNOWN_SHA256.get(digest)
    print(f"input : {source}")
    print(f"sha256: {digest}")
    if known:
        print(f"known : {known}")
    elif not args.allow_unknown:
        raise SystemExit(
            "unknown bundle (sha256 not in KNOWN_SHA256).\n"
            "Re-run with --allow-unknown if you intentionally want to unpack it."
        )

    data = open(source, "rb").read()
    cookie_at, pkg_len, toc, toc_len, pyver, pylib = read_cookie(data)
    pkg_start = cookie_at + COOKIE_LEN - pkg_len
    entries = read_toc(data, pkg_start, toc, toc_len)
    print(f"cookie: pkg_len={pkg_len} toc_len={toc_len} python={pyver} python_lib={pylib} entries={len(entries)}")

    if args.list:
        for entry in sorted(entries, key=lambda item: -item.size)[:args.top]:
            print(f"{entry.size:>10}  {entry.code}  {entry.name}")
        return 0

    out = os.path.abspath(os.path.expanduser(args.out))
    if os.path.isdir(out) and os.listdir(out) and not args.force:
        raise SystemExit(f"output dir not empty: {out} (use --force)")
    os.makedirs(out, exist_ok=True)

    written = 0
    total = 0
    for entry in entries:
        blob = data[pkg_start + entry.offset:pkg_start + entry.offset + entry.compressed_size]
        if entry.compressed:
            try:
                blob = zlib.decompress(blob)
            except zlib.error as exc:  # pragma: no cover - corrupt archive
                print(f"  ! zlib failed for {entry.name}: {exc}", file=sys.stderr)
                continue
        destination = os.path.normpath(os.path.join(out, entry.name))
        if not destination.startswith(out + os.sep) and destination != out:
            print(f"  ! skipping path escape: {entry.name}", file=sys.stderr)
            continue
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        with open(destination, "wb") as handle:
            handle.write(blob)
        written += 1
        total += len(blob)

    with open(os.path.join(out, "_archive.json"), "w", encoding="utf-8") as handle:
        json.dump(
            {
                "source": source,
                "sha256": digest,
                "python_version": pyver,
                "python_lib": pylib,
                "entries": [asdict(entry) for entry in entries],
            },
            handle,
            ensure_ascii=False,
            indent=1,
        )
    print(f"extracted {written}/{len(entries)} files, {total} bytes -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
