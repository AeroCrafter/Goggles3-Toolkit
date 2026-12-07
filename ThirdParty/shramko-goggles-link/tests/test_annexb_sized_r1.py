"""Lane L2b, fixes of review r1 (lead 20): checked ffmpeg builds, any trip waits for a keyframe, slice count.

No goggles, no adb. The real-ffmpeg check runs a test pattern to a pipe (skipped without the builds).
"""
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
import eyepiece_pc as e  # noqa: E402
from annexb import AccessUnitSplitter, PtsClock, SizeLines, nal_types, size_line  # noqa: E402

S4, S3 = b'\x00\x00\x00\x01', b'\x00\x00\x01'
AUD = S4 + b'\x09\xf0'
SPS = S4 + b'\x67\x64\x00\x28\xac\xd9\x40\x78'
PPS = S4 + b'\x68\xeb\xe3\xcb'


def picture(key, n, slices=1):
    t = b'\x65' if key else b'\x41'
    out = AUD + (SPS + PPS if key else b'')
    for s in range(slices):
        out += (S4 if s == 0 else S3) + t + bytes([0x88 + (n + s) % 7]) * 40 + b'\x80'
    return out


class Q:
    def __init__(self):
        self.items, self.need_idr, self.pileup, self.closed = [], False, False, False

    def put(self, item, key, t=None):
        self.items.append((item[0], key, self.need_idr))

    def close(self):
        self.closed = True


def run_reader(aus, sizes):
    sl = SizeLines()
    chunks = list(aus)

    class Out:
        i = 0

        def read(self, _n):
            if self.i < len(sizes):
                sl.line(b'SGLAU %d %d' % (self.i, sizes[self.i]))
            if self.i >= len(chunks):
                return b''
            self.i += 1
            return chunks[self.i - 1]

    q, notes = Q(), []
    e.encoder_reader(Out(), q, e.PileUpGuard(), dict(filler_bytes=0), PtsClock(), clock=lambda: 10.0,
                     sizes=sl, log=notes.append)
    return q, notes


def test_a_trip_in_the_calibration_also_makes_the_queue_wait_for_a_keyframe():
    """Brief item 2: after ANY trip the pictures behind it wait for a keyframe, with one log line."""
    aus = [picture(i in (0, 20), i) for i in range(25)]
    sizes = [len(a) for a in aus]
    sizes[5] += 1                                   # picture 5's size is wrong: calibration trips
    q, notes = run_reader(aus, sizes)
    assert any('back to the next-AUD cut' in n for n in notes)
    assert sum('waiting for the next keyframe' in n for n in notes) == 1
    tripped = [i for i, (_, _, waiting) in enumerate(q.items) if waiting]
    assert tripped and tripped[0] <= 6 and all(w for _, _, w in q.items[tripped[0]:])


def test_no_trip_no_keyframe_wait():
    aus = [picture(i == 0, i) for i in range(40)]
    q, notes = run_reader(aus, [len(a) for a in aus])
    assert notes == [] and not any(w for _, _, w in q.items)
    assert [au for au, _, _ in q.items] == aus


def test_slices_per_picture_that_vary_in_the_calibration_keep_the_aud_cut():
    notes = []
    sp = AccessUnitSplitter(sized=True, note=notes.append)
    aus = [picture(i == 0, i, 1 + i % 2) for i in range(40)]
    out = []
    for i, au in enumerate(aus):
        out += sp.announce(i, len(au))
        out += sp.feed(au)
    out += sp.flush()
    assert out == aus and sp.mode == 'aud' and sp.trips == 1 and 'slices' in notes[0]


def test_a_long_picture_in_small_reads_is_scanned_once():
    """R3: the inner-AUD search starts where the last one stopped; the AUD cut does not rescan."""
    big = AUD + S4 + b'\x41' + bytes([0x55]) * 200000 + b'\x80'
    aus = [picture(i == 0, i) for i in range(31)] + [big, picture(False, 99)]
    sp = AccessUnitSplitter(sized=True)
    out = []
    for i, au in enumerate(aus[:31]):
        out += sp.announce(i, len(au))
        out += sp.feed(au)
    out += sp.announce(31, len(big))
    seen = []
    for k in range(0, len(big), 4096):
        out += sp.feed(big[k:k + 4096])
        seen.append(sp.scan)
    assert out[-1] == big and out[:31] == aus[:31]
    assert all(b >= a for a, b in zip(seen, seen[1:-1]))   # the search mark only moves on


@pytest.mark.parametrize('banner, ok', [
    (b'ffmpeg version 9.1-essentials_build-www.gyan.dev Copyright (c) 2000-2026', True),
    (b'ffmpeg version N-113238-g1c061bf0d4 Copyright (c) 2000-2024', True),
    (b'ffmpeg version 6.1.1-3ubuntu5 Copyright (c) 2000-2023', False),
    (b'ffmpeg version 9.1-full_build-www.gyan.dev Copyright', False),
])
def test_sized_cut_only_for_builds_whose_sizes_were_checked(monkeypatch, banner, ok):
    """R1: a build that has -stats_enc_post but whose sizes nobody compared keeps the next-AUD cut."""
    monkeypatch.setattr(e, '_SIZE_SUPPORT', {})
    monkeypatch.setattr(e, '_SIZE_WHY', {})
    monkeypatch.setattr(e.subprocess, 'run', lambda *a, **k: SimpleNamespace(
        stdout=b'-stats_enc_post_fmt <string>', stderr=banner + b'\n  built with gcc'))
    assert e.size_lines_supported('ff') is ok
    assert (e.size_lines_why('ff') == '') is ok
    if not ok:
        assert 'not checked for ffmpeg' in e.size_lines_why('ff')


def test_a_build_without_the_option_says_so(monkeypatch):
    monkeypatch.setattr(e, '_SIZE_SUPPORT', {})
    monkeypatch.setattr(e, '_SIZE_WHY', {})
    monkeypatch.setattr(e.subprocess, 'run', lambda *a, **k: SimpleNamespace(
        stdout=b'-stats_enc_pre', stderr=b'ffmpeg version 9.1-essentials_build-www.gyan.dev'))
    assert not e.size_lines_supported('ff') and 'no -stats_enc_post' in e.size_lines_why('ff')


BUILDS = [p for p in (os.environ.get('SHRAMKO_FFMPEG', ''),
                      'C:/dev/shramko-goggles-link/installer-out/dist/ShramkoGogglesLink/_internal/ffmpeg.exe',
                      'C:/Program Files/Shutter Encoder/Library/ffmpeg.exe') if p and os.path.isfile(p)]


@pytest.mark.parametrize('ffmpeg', sorted(set(BUILDS)) or [None])
@pytest.mark.parametrize('encoder', ['libx264', 'h264_nvenc'])
def test_printed_sizes_equal_the_pipe_bytes_of_each_picture(ffmpeg, encoder):
    """R1: the check of the lane's measurement on whichever ffmpeg build is here (test pattern to a pipe)."""
    if ffmpeg is None:
        pytest.skip('no ffmpeg build of the measurement on this machine')
    cmd = e.encoder_command(ffmpeg, 'test', 100, 20, 0, 1, frames=150, encoder=encoder, capture='ddagrab',
                            size_lines=True)
    r = subprocess.run(cmd, capture_output=True, timeout=120, creationflags=e.NO_WINDOW)
    if r.returncode != 0 and encoder != 'libx264':
        pytest.skip('%s does not run here' % encoder)
    assert r.returncode == 0, r.stderr[-500:]
    said = [size_line(ln) for ln in r.stderr.split(b'\n')]
    said = [s for s in said if s]
    old = AccessUnitSplitter()
    pics = old.feed(r.stdout) + old.flush()
    assert len(pics) == 150 and 5 in nal_types(pics[0]) and 7 in nal_types(pics[0])
    assert said == [(i, len(p)) for i, p in enumerate(pics)]
    sp = AccessUnitSplitter(sized=True)
    out, data = [], r.stdout
    for i, p in enumerate(pics):            # sizes first, bytes in 4 KB reads: every size cut must be whole
        out += sp.announce(i, len(p))
    for k in range(0, len(data), 4096):
        out += sp.feed(data[k:k + 4096])
    out += sp.flush()
    assert out == pics and sp.mode == 'sized' and sp.early >= 150 - 30 - 1
