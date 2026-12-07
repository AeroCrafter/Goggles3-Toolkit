"""Lane L2b: a raw Annex-B picture leaves the reader when its last byte is in, never partial or merged.

ffmpeg prints each encoded packet's size (`-stats_enc_post pipe:2`, annexb.SIZE_FORMAT). The sized
splitter cuts the first pictures at the next AUD and checks them against the sizes, then cuts by size.
Fake receiver side: a Tap records every queued picture and how many bytes had been read by then.
Cases: chunks split at every byte position (sizes before and after the bytes); many slices per
picture; SPS/PPS travel with the IDR; first picture out is a keyframe; encoder restart resets the
state; filler; the last picture at end of stream; a picture over the limit still refused; the
queue's drop counters and the IDR cap the same as with the old cut; every wrong size falls back
to the next-AUD cut without a partial or merged picture.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
import eyepiece_pc as e  # noqa: E402
from annexb import SIZE_CALIBRATE, AccessUnitSplitter, PtsClock, SizeLines, nal_types, strip_filler  # noqa: E402

S4, S3 = b'\x00\x00\x00\x01', b'\x00\x00\x01'
AUD = S4 + b'\x09\xf0'
SPS = S4 + b'\x67\x64\x00\x28\xac\xd9\x40\x78'
PPS = S4 + b'\x68\xeb\xe3\xcb'
SEI = S4 + b'\x06\x05\x02\x11\x22\x80'
FILLER = S4 + b'\x0c' + b'\xff' * 9 + b'\x80'


def slice_(key, n, size=12):
    return (S4 if n == 0 else S3) + (b'\x65' if key else b'\x41') + bytes([0x88 + n]) * size + b'\x80'


def picture(key, slices=1, filler=False, size=12):
    au = AUD + (SPS + PPS + SEI if key else b'')
    au += b''.join(slice_(key, k, size) for k in range(slices))
    return au + (FILLER if filler else b'')


def stream(n=6, slices=3):
    """IDR + P pictures, several slices each, filler in some, as the encoder writes them."""
    return [picture(i == 0, slices=slices, filler=i % 2 == 1) for i in range(n)]


def run_splitter(aus, cuts, sizes_first, calibrate=2):
    """Feed `aus` cut at the byte offsets `cuts`; sizes before (or after) the bytes of each picture.
    Returns [(au, bytes_fed_when_out)]."""
    data = b''.join(aus)
    ends = []
    off = 0
    for au in aus:
        off += len(au)
        ends.append(off)
    sp = AccessUnitSplitter(sized=True, calibrate=calibrate)
    out, fed, said = [], 0, 0

    def say(upto):
        nonlocal said
        while said < len(aus) and upto(said):
            out.extend((au, fed) for au in sp.announce(said, len(aus[said])))
            said += 1

    bounds = sorted(set([0] + list(cuts) + [len(data)]))
    for a, b in zip(bounds, bounds[1:]):
        if sizes_first:
            say(lambda i: ends[i] - len(aus[i]) < b)       # the size line of a picture whose bytes start now
        fed = b
        out.extend((au, fed) for au in sp.feed(data[a:b]))
        if not sizes_first:
            say(lambda i: ends[i] <= fed)                  # the size line after the picture's last byte
    out.extend((au, fed) for au in sp.flush())
    return out, ends, sp


@pytest.mark.parametrize('sizes_first', [True, False])
def test_every_split_position_gives_the_same_pictures_and_the_last_byte_releases_them(sizes_first):
    aus = stream()
    total = sum(map(len, aus))
    for k in range(1, total):
        out, ends, sp = run_splitter(aus, [k], sizes_first)
        assert [a for a, _ in out] == aus, k                  # byte order exactly as written, nothing merged
        assert sp.mode == 'sized', (k, sp.why)
    # byte by byte: after calibration each picture is out with its own last byte (size known first)
    out, ends, sp = run_splitter(aus, range(1, total), True)
    assert [a for a, _ in out] == aus and sp.early == len(aus) - 2
    for i in range(2, len(aus)):
        assert out[i][1] == ends[i], i                        # not one byte later, not at the next picture


def test_old_cut_waits_for_the_next_picture_sized_cut_does_not():
    aus = stream(4, slices=1)
    data = b''.join(aus)
    sp = AccessUnitSplitter(sized=True, calibrate=1)
    sp.announce(0, len(aus[0]))
    assert sp.feed(data[:len(aus[0])]) == []                 # calibration: the first picture waits as before
    sp.announce(1, len(aus[1]))
    got = sp.feed(data[len(aus[0]):len(aus[0]) + len(aus[1])])
    assert got == [aus[0], aus[1]]                            # picture 1 leaves with its last byte


def test_idr_with_sps_pps_is_first_and_the_first_out_is_a_keyframe():
    aus = [b'\x00\x00\x00junk'] + stream(4)                   # bytes before the first AUD are dropped as before
    data = b''.join(aus)
    sp = AccessUnitSplitter(sized=True, calibrate=2)
    out = sp.feed(data)
    for i, au in enumerate(aus[1:]):
        out += sp.announce(i, len(au))
    out += sp.flush()
    assert nal_types(out[0])[:5] == [9, 7, 8, 6, 5]
    assert out == aus[1:]


def run_reader(chunks, sizes_said, stats=None, old=False):
    """encoder_reader over `chunks`; `sizes_said[i]` = size lines said before chunk i is read."""
    sl = None if old else SizeLines()
    tap = Tap()

    class Out:
        i = 0

        def read(self, _n):
            if self.i >= len(chunks):
                for ln in sizes_said.get('end', []):
                    sl and sl.line(ln)
                return b''
            for ln in sizes_said.get(self.i, []):
                sl and sl.line(ln)
            c = chunks[self.i]
            self.i += 1
            tap.read += len(c)
            return c

    stats = stats if stats is not None else dict(filler_bytes=0)
    e.encoder_reader(Out(), tap, e.PileUpGuard(), stats, PtsClock(), clock=lambda: 10.0, sizes=sl)
    return tap, stats


class Tap:
    def __init__(self):
        self.items, self.pileup, self.read = [], False, 0

    def put(self, item, key, t=None):
        self.items.append((item[0], key, self.read))

    def close(self):
        pass


def lines(aus, first=0):
    return [b'SGLAU %d %d' % (first + i, len(au)) for i, au in enumerate(aus)]


def test_reader_with_filler_hands_each_picture_on_its_own_read_and_strips_filler():
    aus = stream(40, slices=2)
    said = {i: [ln] for i, ln in enumerate(lines(aus))}       # size line just before the picture's bytes
    tap, stats = run_reader(aus, said)
    want = [strip_filler(a)[0] for a in aus]
    assert [au for au, _, _ in tap.items] == want
    ends = [sum(map(len, aus[:i + 1])) for i in range(len(aus))]
    late = [i for i, (_, _, read) in enumerate(tap.items) if read != ends[i]]
    assert late == list(range(SIZE_CALIBRATE))                # only the calibration pictures wait
    old_tap, old_stats = run_reader(aus, {}, old=True)
    assert stats['filler_bytes'] == old_stats['filler_bytes'] > 0
    assert [au for au, _, _ in old_tap.items] == want


def test_last_picture_at_end_of_stream_with_and_without_its_size():
    aus = stream(35, slices=1)
    said = {i: [ln] for i, ln in enumerate(lines(aus))}
    tap, _ = run_reader(aus, said)
    assert [au for au, _, _ in tap.items] == [strip_filler(a)[0] for a in aus]
    assert tap.items[-1][2] == sum(map(len, aus))              # out with its last byte, not at the flush
    said = {i: [ln] for i, ln in enumerate(lines(aus[:-1]))}   # the last size line never comes
    tap, _ = run_reader(aus, said)
    assert [au for au, _, _ in tap.items] == [strip_filler(a)[0] for a in aus]


def test_encoder_restart_starts_a_new_count():
    aus = stream(34, slices=1)
    said = {i: [ln] for i, ln in enumerate(lines(aus))}
    first, _ = run_reader(aus, said)
    second, stats = run_reader(aus, said)                      # a new ffmpeg: index 0 again, new splitter
    assert [x[0] for x in first.items] == [x[0] for x in second.items]
    assert stats['au_sized'].mode == 'sized' and stats['au_sized'].early == len(aus) - 30


def test_picture_over_the_limit_is_still_refused():
    big = AUD + S4 + b'\x65' + b'\x88' * 200 + b'\x80'
    sp = AccessUnitSplitter(max_au_bytes=100, sized=True, calibrate=0)
    sp.announce(0, len(big))
    with pytest.raises(ValueError, match='exceeds'):
        sp.feed(big)
    old = AccessUnitSplitter(max_au_bytes=100)
    with pytest.raises(ValueError, match='exceeds'):
        old.feed(big + AUD)


def test_idr_cap_and_queue_counters_same_as_the_old_cut():
    over = AUD + SPS + PPS + S4 + b'\x65' + b'\x88' * (e.IDR_CAP_BYTES + 10) + b'\x80'
    aus = stream(32, slices=1) + [over] + [picture(False) for _ in range(3)] + [picture(True)] * 2
    said = {i: [ln] for i, ln in enumerate(lines(aus))}
    new_tap, new = run_reader(aus, said)
    old_tap, old = run_reader(aus, {}, old=True)
    assert [x[:2] for x in new_tap.items] == [x[:2] for x in old_tap.items]
    for k in ('idr_over_cap', 'cap_dropped', 'filler_bytes', 'step_down', 'idr_over_cap_bytes'):
        assert new.get(k) == old.get(k), k
    assert new['idr_over_cap'] == 1 and new['cap_dropped'] == 3


def test_fresh_queue_drops_and_pileup_guard_see_the_same_pictures():
    aus = stream(60, slices=1)
    said = {i: [ln] for i, ln in enumerate(lines(aus))}
    counts = []
    for old in (False, True):
        fq = e.FreshQueue(100, 1, clock=lambda: 10.0)
        stats = dict(filler_bytes=0)
        sl = None if old else SizeLines()
        chunks = iter(aus)

        class Out:
            i = 0

            def read(self, _n):
                for ln in said.get(self.i, []):
                    sl and sl.line(ln)
                self.i += 1
                return next(chunks, b'')

        e.encoder_reader(Out(), fq, e.PileUpGuard(), stats, PtsClock(), clock=lambda: 10.0, sizes=sl)
        sent = []
        while True:
            got = fq.get(timeout=0)
            if got is None or got is fq.END:
                break
            sent.append(got[0][0])
        counts.append((len(sent), fq.dropped, fq.pileup, sent))
    assert counts[0] == counts[1]


@pytest.mark.parametrize('lie', ['one_short', 'one_long', 'skip_index', 'late_long', 'late_short_same_read'])
def test_a_wrong_size_never_releases_a_partial_or_merged_picture(lie):
    """A size that disagrees with the bytes switches back to the AUD cut before any wrong cut.
    Not covered (stated in the lane file): after calibration, a size too SMALL whose picture ends exactly
    at a read boundary cannot be told from a right one; the guard there is the proof that the size is
    the encoder's own packet length (30 calibrated pictures, consecutive indices, whole-line match)."""
    aus = stream(40, slices=2)
    sizes = [len(a) for a in aus]
    idx = list(range(len(aus)))
    if lie == 'one_short':
        sizes[1] -= 1                    # caught by calibration
    elif lie == 'one_long':
        sizes[1] += 1
    elif lie == 'skip_index':
        idx[33] = 34
    elif lie == 'late_long':
        sizes[33] += 3                   # after calibration: the next AUD inside its size
    else:
        sizes[33] -= 3                   # after calibration: the bytes after it are no AUD
    notes = []
    sp = AccessUnitSplitter(sized=True, calibrate=30, note=notes.append)
    out = []
    for i, au in enumerate(aus):
        out += sp.announce(idx[i], sizes[i])
        if lie == 'late_short_same_read':
            out += sp.feed(au)
            continue
        for k in range(len(au)):         # byte by byte: the hardest case for a size cut
            out += sp.feed(au[k:k + 1])
    out += sp.flush()
    assert out == aus
    assert sp.mode == 'aud' and len(notes) == 1


def test_size_lines_wait_for_attach_and_stay_out_of_the_error_tail():
    sl = SizeLines()
    assert sl.line(b'SGLAU 0 120') and sl.line(b'SGLAU 1 80\r')
    assert not sl.line(b'[h264_nvenc @ 0x1] some error')
    got = []
    sl.attach(lambda n, s: got.append((n, s)))
    sl.line(b'SGLAU 2 99')
    assert got == [(0, 120), (1, 80), (2, 99)]

    class Err:
        data = [b'SGLAU 0 10\nreal error line\nSGLAU 1 20\n', b'']

        def read(self, _n):
            return self.data.pop(0)

    tail = e.StderrTail(Err(), sizes=SizeLines())
    tail._read()
    assert tail.text() == 'real error line'


def test_command_asks_for_sizes_only_for_checked_encoders_and_raw_output():
    def cmd(enc, **kw):
        return e.encoder_command('ffmpeg', 'test', 60, 20, 0, 1, encoder=enc, **kw)
    for enc in ('h264_nvenc', 'libx264'):
        c = cmd(enc, size_lines=True)
        i = c.index('-stats_enc_post')
        assert c[i + 1:i + 4] == ['pipe:2', '-stats_enc_post_fmt', 'SGLAU {n} {size}']
        assert c[-3:] == ['-f', 'h264', 'pipe:1']
        assert '-stats_enc_post' not in cmd(enc)
        assert '-stats_enc_post' not in cmd(enc, size_lines=True, framing='flv')
        assert '-stats_enc_post' not in cmd(enc, size_lines=True, out='null')
    for enc in ('h264_qsv', 'h264_amf', 'h264_vaapi', 'h264_videotoolbox'):
        assert '-stats_enc_post' not in cmd(enc, size_lines=True)
