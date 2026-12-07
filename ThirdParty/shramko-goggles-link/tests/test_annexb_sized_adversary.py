"""Lead 20, review of L2b (t3-a-web360-l2b, ff7371f): adversary tests. Each one FAILS on ff7371f.

Copied from the review (C:/dev/ggl-wt/review-20/test_l2b_adversary_r1.py), path made repo-relative.
No ffmpeg, no goggles, no adb.
"""
import sys
from pathlib import Path

import pytest

WT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WT / 'eyepiece-pc'))
import eyepiece_pc as e  # noqa: E402
from annexb import AccessUnitSplitter, PtsClock, SizeLines, strip_filler  # noqa: E402

S4, S3 = b'\x00\x00\x00\x01', b'\x00\x00\x01'
AUD = S4 + b'\x09\xf0'
SPS = S4 + b'\x67\x64\x00\x28\xac\xd9\x40\x78'
PPS = S4 + b'\x68\xeb\xe3\xcb'


def picture(key, n):
    """AUD, (SPS PPS), two slices; the second slice starts with a 3-byte start code (multi-slice NVENC/x264)."""
    t = b'\x65' if key else b'\x41'
    return (AUD + (SPS + PPS if key else b'') + S4 + t + bytes([0x88 + n % 7]) * 40 + b'\x80'
            + S3 + t + bytes([0x90 + n % 5]) * 40 + b'\x80')


def stream(n=42, keys=(0, 38)):
    return [picture(i in keys, i) for i in range(n)]


BAD = 33                                  # after the 30 calibration pictures


def second_slice_offset(au):
    return au.rindex(S3 + au[-42:-41])    # start of the second slice's 3-byte start code


class Q:
    """Fake queue (FreshQueue's contract): records each put and whether it then waited for a keyframe."""

    def __init__(self):
        self.items, self.need_idr, self.pileup, self.closed = [], False, False, False

    def put(self, item, key, t=None):
        self.items.append((item[0], key, self.need_idr))

    def close(self):
        self.closed = True


def run_reader(aus, short_by_slice, extra):
    """Size of picture BAD announced as the offset of its second slice (a too-small size); the read
    that ends picture BAD's first part stops `extra` bytes after that offset (inside the start code)."""
    sizes = [len(a) for a in aus]
    cut = second_slice_offset(aus[BAD]) if short_by_slice else sizes[BAD]
    sizes[BAD] = cut
    chunks, said = [], {}
    for i, au in enumerate(aus):
        said.setdefault(len(chunks), []).append(b'SGLAU %d %d' % (i, sizes[i]))
        if i == BAD:
            chunks += [au[:cut + extra], au[cut + extra:]]
        else:
            chunks.append(au)
    sl = SizeLines()

    class Out:
        i = 0

        def read(self, _n):
            for ln in said.get(self.i, []):
                sl.line(ln)
            if self.i >= len(chunks):
                return b''
            self.i += 1
            return chunks[self.i - 1]

    q = Q()
    notes = []
    e.encoder_reader(Out(), q, e.PileUpGuard(), dict(filler_bytes=0), PtsClock(), clock=lambda: 10.0,
                     sizes=sl, log=notes.append)
    return q, notes


@pytest.mark.parametrize('extra', [0, 1, 2, 3])
def test_a_short_size_on_a_slice_boundary_never_sends_a_partial_picture(extra):
    """Path: after calibration ffmpeg's size for picture 33 is too small and ends where the second slice
    starts; the read ends 0..3 bytes later. `_sized_cut`: len(buf) >= size, rest = b'' or a piece of
    `00 00 01` (accepted by `_prefix_of_aud`), the tail ends in 0x80 (not 00) -> the first slice alone is
    handed on as picture 33. The window is not only "exactly at a read boundary": any start code inside
    the picture, the read ending in its 0..4 bytes."""
    aus = stream()
    q, _ = run_reader(aus, True, extra)
    want = [strip_filler(a)[0] for a in aus]
    sent = [au for au, _, _ in q.items]
    partial = [i for i, au in enumerate(sent) if au not in want]
    assert partial == [], 'partial picture handed on at out index %s (%d of %d bytes)' % (
        partial, len(sent[partial[0]]), len(want[BAD]))


def test_damage_found_after_a_size_cut_makes_the_queue_wait_for_a_keyframe():
    """Path: picture 33 went out by a too-small size (test above); the next read starts with its second
    slice, `_sized_cut` -> `_off('does not start with an AUD')`, `_aud_split` drops those bytes
    ('bytes between pictures'). The fallback proves a picture already sent was damaged, yet pictures
    34..37 (P, predicted from the damaged one) are queued with no keyframe demand: the goggles show the
    smear until the next scheduled IDR. RULE: a fallback that shows a sent picture was wrong sets the
    queue's keyframe wait (need_idr) or asks the encoder for an IDR, before the next P picture."""
    aus = stream()
    q, notes = run_reader(aus, True, 0)
    assert notes, 'the fallback note should have fired'
    after = q.items[BAD + 1:]
    leaked = [i for i, (au, key, waiting) in enumerate(after) if not key and not waiting]
    first_key = next((i for i, (_, key, _) in enumerate(after) if key), len(after))
    leaked = [i for i in leaked if i < first_key]
    assert leaked == [], '%d P pictures queued after a damaged one with no keyframe wait' % len(leaked)


def test_flush_does_not_send_a_picture_shorter_than_its_announced_size():
    """Path (killed ffmpeg / encoder restart mid-picture): size of picture 33 known, only half its bytes
    arrived, EOF -> `flush()` returns the half picture as an access unit (as the old cut did; now the
    splitter KNOWS it is short). RULE: in sized mode flush never emits a picture shorter than its size."""
    aus = stream(35)
    sp = AccessUnitSplitter(sized=True)
    out = []
    for i, au in enumerate(aus):
        out += sp.announce(i, len(au))
        out += sp.feed(au if i < BAD else au[:len(au) // 2])
        if i == BAD:
            break
    out += sp.flush()
    assert all(au in aus for au in out), 'flush sent %d bytes of a %d-byte picture' % (
        len(out[-1]), len(aus[BAD]))


def test_a_size_line_after_the_end_of_stream_flush_is_not_a_fallback():
    """Path: EOF; `flush()` hands the last picture on (its size line still in the stderr thread) and
    counts out_n += 1 without recording it in `cuts`. encoder_reader releases its lock between the flush
    and `finally: closed = True`; the stderr thread's `announce(n)` then finds n < out_n ->
    `_off('size line n after its picture')` -> the line 'Picture hand-over: back to the next-AUD cut'
    in the sender log at an ordinary encoder stop. The live-run criterion "no such line" can trip on it.
    RULE: a size line for a picture the flush handed on is checked (or ignored), never a fallback note."""
    aus = stream(35)
    notes = []
    sp = AccessUnitSplitter(sized=True, note=notes.append)
    out = []
    for i, au in enumerate(aus):
        if i < len(aus) - 1:
            out += sp.announce(i, len(au))
        out += sp.feed(au)
    out += sp.flush()
    assert out == aus
    sp.announce(len(aus) - 1, len(aus[-1]))
    assert notes == [], notes
