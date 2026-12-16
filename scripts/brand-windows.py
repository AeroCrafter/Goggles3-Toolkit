"""Update the two Tk labels in the unsigned Analog RX 1.1.0 Windows build.

The release checkout has the frozen application, not a Python source tree.
This migration accepts only that exact input. It never runs the program.
Run with CPython 3.12 (the runtime in the bundle).
"""
import hashlib
import marshal
from pathlib import Path
import struct
import sys
import types
import zlib

LEGACY = "3ccddb00bc987cd8deb921bf6b9e7df60f8da9ce190b68bac5df0288618c6ddd"
COOKIE = struct.Struct("!8sIIII64s")
ENTRY = struct.Struct("!IIIIBc")


def strings(code):
    for item in code.co_consts:
        if isinstance(item, types.CodeType):
            yield from strings(item)
        elif isinstance(item, str):
            yield item


def relabel(code):
    constants = []
    for value in code.co_consts:
        if isinstance(value, types.CodeType):
            value = relabel(value)
        elif value in ("FIVA G3 助手", "FIVA G3 助手 v"):
            value = value.replace("FIVA G3 助手", "Analog RX")
        constants.append(value)
    return code.replace(co_consts=tuple(constants))


def migrate(data):
    if hashlib.sha256(data).hexdigest() != LEGACY:
        raise ValueError("Expected the original v1.1.0 Windows release")
    if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12):
        raise ValueError("Use CPython 3.12 to read the bundled Tk application")
    signature = struct.unpack_from("<I", data, 60)[0] + 24 + 112 + 4 * 8
    if any(data[signature:signature + 8]):
        raise ValueError("Signed inputs must be rebuilt and signed at source")

    magic, size, toc, length, version, dll = COOKIE.unpack(data[-COOKIE.size:])
    start = len(data) - size
    table = bytearray(data[start + toc:-COOKIE.size])
    if version != 312 or len(table) != length:
        raise ValueError("Unexpected bundle layout")

    pos, delta = 0, 0
    payload = None
    while pos < length:
        width, offset, packed, raw, compressed, kind = ENTRY.unpack_from(table, pos)
        name = table[pos + ENTRY.size:pos + width].split(b"\0", 1)[0]
        if name == b"alpha_helper" and kind == b"s" and compressed:
            begin = start + offset
            original = zlib.decompress(data[begin:begin + packed])
            updated = relabel(marshal.loads(original))
            labels = list(strings(updated))
            encoded = marshal.dumps(updated)
            if "Analog RX v" not in labels or "Analog RX" not in labels:
                raise ValueError("Unexpected application labels")
            chunk = zlib.compress(encoded, 9)
            delta = len(chunk) - packed
            payload = data[:begin] + chunk + data[begin + packed:start + toc]
            ENTRY.pack_into(table, pos, width, offset, len(chunk), len(encoded), compressed, kind)
        elif delta:
            struct.pack_into("!I", table, pos + 4, offset + delta)
        pos += width
    if payload is None:
        raise ValueError("Application entry not found")
    return payload + table + COOKIE.pack(magic, size + delta, toc + delta, length, version, dll)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: python3.12 scripts/brand-windows.py INPUT.exe OUTPUT.exe")
    src, out = map(Path, sys.argv[1:])
    if src.resolve() == out.resolve():
        sys.exit("Keep the original release as a separate file")
    out.write_bytes(migrate(src.read_bytes()))
    print(hashlib.sha256(out.read_bytes()).hexdigest(), out)
