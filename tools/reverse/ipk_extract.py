#!/usr/bin/env python3
"""ipk_extract.py — safely unpack Debian-format ``.ipk`` packages (opkg/aarch64).

Why this exists
---------------
macOS's ``/usr/bin/ar`` (LLVM) refuses the opkg-produced ``.ipk`` files used by
the Visor / pluginloader runtime: their member names carry a trailing ``/`` and
LLVM ar treats them as directories ("debian-binary/: No such file or
directory"), so ``ar x`` silently extracts nothing.  This script parses the
``!<arch>`` container itself, then unpacks ``control.tar.gz`` and
``data.tar.gz`` with a path-escape guard.

Usage
-----
    python3 tools/reverse/ipk_extract.py ThirdParty/AnalogRX-Plugin/payload/ipk/*.ipk -o /tmp/plugin-ipk
    python3 tools/reverse/ipk_extract.py some.ipk --list        # control + file list only
    python3 tools/reverse/ipk_extract.py some.ipk --meta        # print Package/Version/Depends

Outputs
-------
    <out>/<pkg-name>/control, conffiles, preinst, postinst, prerm
    <out>/<pkg-name>/data...  (the package file tree, e.g. blackbox/system/visor/...)
"""
from __future__ import annotations

import argparse
import io
import os
import sys
import tarfile
import time
from dataclasses import dataclass

AR_MAGIC = b"!<arch>\n"


@dataclass
class Member:
    name: str
    data: bytes


def read_ar(path: str) -> list[Member]:
    blob = open(path, "rb").read()
    if blob[: len(AR_MAGIC)] != AR_MAGIC:
        raise SystemExit(f"{path}: not an ar archive")
    members: list[Member] = []
    pos = len(AR_MAGIC)
    while pos + 60 <= len(blob):
        header = blob[pos:pos + 60]
        name = header[:16].decode("ascii", "replace").strip().rstrip("/")
        try:
            size = int(header[48:58].decode("ascii").strip())
        except ValueError:
            break
        start = pos + 60
        if start + size > len(blob):
            raise SystemExit(f"{path}: truncated member {name}")
        members.append(Member(name, blob[start:start + size]))
        pos = start + size + (size & 1)
    return members


def safe_extract(tar_blob: bytes, destination: str) -> list[str]:
    extracted: list[str] = []
    with tarfile.open(fileobj=io.BytesIO(tar_blob), mode="r:*") as archive:
        for member in archive.getmembers():
            name = member.name
            if name.startswith("/") or ".." in name.split("/"):
                print(f"  ! skipping unsafe path: {name}", file=sys.stderr)
                continue
            target = os.path.normpath(os.path.join(destination, name))
            if not target.startswith(os.path.abspath(destination) + os.sep):
                print(f"  ! skipping path escape: {name}", file=sys.stderr)
                continue
            # extract manually so mtimes/dangling symlinks from the device FS do
            # not need root chown privileges on macOS.
            if member.isdir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                continue
            with open(target, "wb") as handle:
                handle.write(source.read())
            os.utime(target, (member.mtime or time.time(),) * 2)
            if member.mode & 0o111:
                os.chmod(target, 0o755)
            extracted.append(name)
    return extracted


def parse_control(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    last = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith((" ", "\t")) and last:
            fields[last] += " " + line.strip()
            continue
        key, _, value = line.partition(":")
        last = key.strip()
        fields[last] = value.strip()
    return fields


def extract_one(path: str, out: str, list_only: bool, meta_only: bool) -> None:
    name = os.path.basename(path)
    if name.endswith(".ipk"):
        name = name[:-4]
    members = read_ar(path)
    destination = os.path.join(out, name)
    control = ""
    file_count = 0
    for member in members:
        if member.name == "control.tar.gz":
            files = safe_extract(member.data, destination)
            file_count += len(files)
            control_path = os.path.join(destination, "control")
            if os.path.isfile(control_path):
                control = open(control_path, encoding="utf-8", errors="replace").read()
        elif member.name == "data.tar.gz":
            file_count += len(safe_extract(member.data, destination))
        elif member.name == "debian-binary":
            continue
    fields = parse_control(control)
    print(f"=== {name} ===")
    for key in ("Package", "Version", "Architecture", "Depends", "Maintainer", "Description"):
        if key in fields:
            print(f"{key:>12}: {fields[key]}")
    print(f"{'files':>12}: {file_count}  -> {destination}")
    if list_only or meta_only:
        return


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("packages", nargs="+")
    parser.add_argument("-o", "--out", default=".", help="output root directory (default: .)")
    parser.add_argument("--list", action="store_true", help="unpack and print control + file count only")
    parser.add_argument("--meta", action="store_true", help="print control fields only, do not unpack")
    args = parser.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    for package in args.packages:
        extract_one(os.path.expanduser(package), args.out, args.list, args.meta)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
