"""Stage 1 (filler strip) and stage 2 (unique pts) of lane t1-b."""
import annexb

SC = b'\x00\x00\x00\x01'
AUD = SC + b'\x09\xf0'
SPS = SC + b'\x67\x42\x00\x1f'
FILL = SC + b'\x0c\xff\xff\xff\xff\xff'
FILL3 = b'\x00\x00\x01\x0c\xff\xff'
SLICE = SC + b'\x65\x88\x84\x00\x10'


def test_strip_filler_removes_only_type_12():
    au = AUD + SPS + FILL + SLICE + FILL3
    out, cut = annexb.strip_filler(au)
    assert 12 not in annexb.nal_types(out)
    assert out == AUD + SPS + SLICE
    assert cut == len(FILL) + len(FILL3)
    assert annexb.is_idr(out)


def test_strip_filler_noop_without_filler():
    au = AUD + SPS + SLICE
    out, cut = annexb.strip_filler(au)
    assert out == au and cut == 0


def test_pts_strictly_increasing_in_tight_loop():
    clock = annexb.PtsClock()
    values = [clock.next() for _ in range(200)]
    assert all(b > a for a, b in zip(values, values[1:], strict=False))
