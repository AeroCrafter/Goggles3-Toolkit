"""DJI DUML protocol for Goggles 3 (pure, no I/O).

Ported from grom-labs/toolya core/src/lib.rs + contract.rs (AGPL-3.0).

Frame: 0x55 | len | ver/flags | crc8(hdr) | HOST dst seq ack cmd_set cmd_id payload | crc16(LE)
Device: VID 0x2CA3 / PID 0x0020, bulk EP_OUT 0x04 / EP_IN 0x85.
WMS target 0x1B, cmd_set 0x07; ADB enable cmd_id 0x64 (the 0x60-0x6F scan is developer-only).
A node not known as zv902 gets only the identity request 00/ff (device-safety rule 2).

The DUML CRC8 (reflected poly 0x8C, init 0x77) and CRC16 (reflected poly 0x8408,
init 0x3692) tables are derived from these polynomials and checked against the
known enable packet 550e04662a1b112740076401349d at import.
"""
import device_profiles

HOST = 0x2A
WMS = 0x1B
CMDSET_WMS = 0x07
VID = 0x2CA3
PID = 0x0020

EXPECT = b'</dji>'


def _refl_table8(poly):
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ poly if (c & 1) else (c >> 1)
        t.append(c & 0xFF)
    return t


def _refl_table16(poly):
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ poly if (c & 1) else (c >> 1)
        t.append(c & 0xFFFF)
    return t


_T8 = _refl_table8(0x8C)
_T16 = _refl_table16(0x8408)


def crc8(data):
    c = 0x77
    for b in data:
        c = _T8[(c ^ b) & 0xFF]
    return c & 0xFF


def crc16(data):
    c = 0x3692
    for b in data:
        c = _T16[(c ^ b) & 0xFF] ^ (c >> 8)
    return c & 0xFFFF


def frame(body):
    n = len(body) + 6
    hdr = bytes([0x55, n & 0xFF, ((n >> 8) & 3) | 4])
    hdr = hdr + bytes([crc8(hdr)])
    f = bytearray(hdr)
    f.extend(body)
    crc = crc16(f)
    f.append(crc & 0xFF)
    f.append((crc >> 8) & 0xFF)
    return bytes(f)


def make_pkt(dst, cmd_set, cmd_id, payload, ack, seq):
    body = bytes([HOST, dst, seq & 0xFF, (seq >> 8) & 0xFF, ack, cmd_set, cmd_id]) + bytes(payload)
    return frame(body)


def adb_enable_pkt(seq=0x2711):
    return make_pkt(WMS, CMDSET_WMS, 0x64, [0x01], 0x40, seq)


class DumlPort:
    def __init__(self, iface, ep_out, ep_in):
        self.iface = iface
        self.ep_out = ep_out
        self.ep_in = ep_in          # low nibble; OR 0x80 for the IN address


IDENTITY_DST = 28 | (1 << 5)    # receiver type 28, index 1 (0x3C), as goggles-bridge addresses ZV900/ZV901
IDENTITY_KIND = (0x00, 0xFF)    # general / identity request
HANDSHAKE_KINDS = {(0x00, 0x01), (0x00, 0x51), (0x00, 0x32), (0x00, 0x4F)}
DEV_SCAN_ENV = 'SHRAMKO_DEV_ENABLE_SCAN'


def identity_pkt(seq=0x2700):
    """The only packet a node not yet known as zv902 may receive (device-safety rule 2)."""
    return make_pkt(IDENTITY_DST, IDENTITY_KIND[0], IDENTITY_KIND[1], [0x00], 0x40, seq)


def pkt_kind(pkt):
    """(cmd_set, cmd_id) of a framed DUML packet, or None for something too short."""
    return (pkt[9], pkt[10]) if len(pkt) >= 11 else None


def dev_scan_candidates():
    """Developer-only 0x60-0x6F enable scan: never on the product path (env SHRAMKO_DEV_ENABLE_SCAN=1, zv902 only)."""
    cand_ids = [0x65, 0x66, 0x63, 0x67, 0x60, 0x61, 0x62,
                0x68, 0x69, 0x6A, 0x6B, 0x6C, 0x6D, 0x6E, 0x6F]
    return [make_pkt(WMS, CMDSET_WMS, cid, [0x01], 0x40, 0x2712 + i) for i, cid in enumerate(cand_ids)]


def parse_identity(blob):
    """Model code (e.g. 'zv901') named in an identity / version reply (an 'E3T ZV90x' string), or None."""
    for src in (reassemble(blob), bytes(blob)):
        code = device_profiles.code_of(_printable(src))
        if code:
            return code
    return None


def enable_plan():
    """Handshake packets, the documented enable (0x64), expected reply, ports. No candidate scan."""
    init = [
        [0x2A, 0x1F, 0x10, 0x27, 0x40, 0x00, 0x01],
        [0x2A, 0x5C, 0x11, 0x27, 0x40, 0x00, 0x51, 0x04],
        [0x2A, 0x9C, 0x12, 0x27, 0x42, 0x00, 0x32, 0x00],
        [0x2A, 0x9C, 0x13, 0x27, 0x42, 0x00, 0x32, 0x31, 0x31, 0x00, 0x00, 0x00],
    ]
    handshake = [frame(b) for b in init]
    for i in range(24):
        body = [0x2A, 0xBC, (0x14 + i) & 0xFF, 0x27, 0x40, 0x00, 0x4F, 0x01, 0x00, i,
                0x00, 0x00, 0xE8, 0x03, 0x00, 0x00]
        handshake.append(frame(body))
    return dict(
        handshake=handshake,
        init_count=4,
        enable=adb_enable_pkt(0x2711),
        expect=EXPECT,
        ports=[DumlPort(4, 0x04, 0x05), DumlPort(1, 0x01, 0x01)],
    )


def reassemble(blob):
    """Concatenate DUML frame payloads, dropping 0x55 header + crc16."""
    out = bytearray()
    i = 0
    while i + 4 <= len(blob):
        if blob[i] != 0x55:
            i += 1
            continue
        length = blob[i + 1] | ((blob[i + 2] & 0x03) << 8)
        if length < 6 or i + length > len(blob):
            i += 1
            continue
        out.extend(blob[i + 4:i + length - 2])
        i += length
    return bytes(out)


def _printable(b):
    return ''.join(chr(c) if 0x20 <= c < 0x7F else ' ' for c in b)


def _attr(s, key):
    i = s.find(key)
    if i < 0:
        return None
    i += len(key)
    end = s.find('"', i)
    if end < 0:
        return None
    v = s[i:end].strip()
    return v or None


def parse_version(blob):
    """Return (device_id, firmware) from a </dji> handshake reply, or (None, None)."""
    for src in (reassemble(blob), bytes(blob)):
        text = _printable(src)
        dev = _attr(text, 'id="')
        fw = _attr(text, 'formal="') or _attr(text, 'version="')
        if dev or fw:
            return dev, fw
    return None, None


# model code -> name, from the </dji> id attribute / product_type.
# The registry in device_profiles is the only model table (contract 5).
MODELS = device_profiles.model_names()


def model_name(device_id):
    code = device_profiles.code_of(device_id)
    return MODELS[code] if code else None


if __name__ == '__main__':
    ref = adb_enable_pkt(0x2711).hex()
    assert ref == '550e04662a1b112740076401349d', ref
    p = enable_plan()
    assert len(p['handshake']) == 28
    assert 'candidates' not in p
    assert {pkt_kind(x) for x in p['handshake']} == HANDSHAKE_KINDS
    assert pkt_kind(identity_pkt()) == IDENTITY_KIND and identity_pkt()[5] == 0x3C
    assert len(dev_scan_candidates()) == 15 and all(pkt_kind(x)[0] == CMDSET_WMS for x in dev_scan_candidates())
    print('duml self-check OK; enable packet', ref)
