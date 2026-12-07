"""Video decoder of the 360 player (vr360/decode.py) on a generated colour-cell clip (vr360/clipgen.py).

A 6 s 3840x1920 H.264 clip at 30 fps: the decoder gives 180 +-1 frames at the capped size with increasing
times; a seek to 3 s lands within 0.5 s (time marker in the picture); a `_LR` / `_TB` name crops to the
left / top half (the cell colour at the far edge of the output proves which half); a cubemap name or side data
is refused with the refusal line. Skips when ffmpeg is missing (a skip is not a pass).
"""
import os
import shutil
import time

import pytest

from vr360 import audio_win, clipgen
from vr360 import decode as d

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'vr360')
SRC_W, SRC_H, SECONDS, FPS = 3840, 1920, 6, 30


@pytest.fixture(scope='module')
def ffmpeg():
    import eyepiece_pc
    try:
        return eyepiece_pc.find_ffmpeg()
    except SystemExit:
        pytest.skip('ffmpeg not found (no SHRAMKO_FFMPEG, not on PATH)')


@pytest.fixture(scope='module')
def clip(ffmpeg, tmp_path_factory):
    out = str(tmp_path_factory.mktemp('vr360') / 'cells.mp4')
    return clipgen.make_clip(ffmpeg, out, SRC_W, SRC_H, SECONDS, FPS, 'h264')


def _y(mv, w, x, y):
    return mv[y * w + x]


def _u(mv, w, h, x, y):
    return mv[w * h + (y // 2) * w + (x // 2) * 2]


def _first_frame(dec, pos=0.0):
    for _n, t, mv in dec.frames(pos):
        return t, bytes(mv)
    raise AssertionError('no frame decoded')


def _cell_x(orig_x):
    return int(orig_x * clipgen.CELLS_X / SRC_W)


def _cell_y(orig_y):
    return int(orig_y * clipgen.CELLS_Y / SRC_H)


def test_probe_reads_the_clip(ffmpeg, clip):
    info = d.probe(clip, ffmpeg)
    assert (info.width, info.height, info.codec) == (SRC_W, SRC_H, 'h264')
    assert info.fps == FPS and info.has_audio
    assert abs(info.duration - SECONDS) < 0.1
    assert (info.mode, info.stereo, info.layout_from) == (d.MODE_360, d.STEREO_NONE, 'default')


def test_frame_count_cap_and_monotone_times(ffmpeg, clip):
    info = d.probe(clip, ffmpeg)
    assert d.output_size(info, d.DEFAULT_CAP_W)[1:] == (3840, 1920)
    dec = d.VideoDecoder(info, ffmpeg, cap_w=1920)
    assert (dec.out_w, dec.out_h, dec.frame_bytes) == (1920, 960, 1920 * 960 * 3 // 2)
    times = [t for _n, t, _mv in dec.frames()]
    assert abs(len(times) - SECONDS * FPS) <= 1, len(times)
    assert all(b > a for a, b in zip(times, times[1:]))
    # the picture is the cell clip, scaled by 1/2: a cell centre has the cell's luma
    t, frame = _first_frame(dec)
    ox, oy = (40 + 0.5) * SRC_W / clipgen.CELLS_X, (20 + 0.5) * SRC_H / clipgen.CELLS_Y
    assert abs(_y(frame, 1920, int(ox / 2), int(oy / 2)) - clipgen.cell_y(40)) <= 4
    assert abs(_u(frame, 1920, 960, int(ox / 2), int(oy / 2)) - clipgen.cell_u(20)) <= 4


def test_seek_lands_within_half_a_second(ffmpeg, clip):
    info = d.probe(clip, ffmpeg)
    dec = d.VideoDecoder(info, ffmpeg, cap_w=1920)
    t, frame = _first_frame(dec, 3.0)
    assert t == 3.0
    shown = clipgen.marker_time(_y(frame, 1920, 6, 6))
    assert abs(shown - 3.0) <= 0.5, shown
    t0, frame0 = _first_frame(dec, 0.0)
    assert clipgen.marker_time(_y(frame0, 1920, 6, 6)) == 0.0


def test_lr_name_shows_the_left_half(ffmpeg, clip, tmp_path):
    p = str(tmp_path / 'trip_LR.mp4')
    shutil.copyfile(clip, p)
    info = d.probe(p, ffmpeg)
    assert (info.stereo, info.layout_from) == (d.STEREO_SBS, 'name')
    dec = d.VideoDecoder(info, ffmpeg, cap_w=1920)
    assert (dec.out_w, dec.out_h) == (1920, 1920)          # left half, not scaled
    _t, frame = _first_frame(dec)
    x, y = 1920 - 20, 1000                                 # far right edge of the output = middle of the source
    assert abs(_y(frame, 1920, x, y) - clipgen.cell_y(_cell_x(x))) <= 4     # cell 35, the right half has 36-71
    assert _y(frame, 1920, x, y) < clipgen.cell_y(36) - 1


def test_tb_name_shows_the_top_half(ffmpeg, clip, tmp_path):
    p = str(tmp_path / 'trip_TB.mp4')
    shutil.copyfile(clip, p)
    info = d.probe(p, ffmpeg)
    assert info.stereo == d.STEREO_TB
    dec = d.VideoDecoder(info, ffmpeg, cap_w=1920)
    assert (dec.out_w, dec.out_h) == (1920, 480)           # top half 3840x960, capped to 1920
    _t, frame = _first_frame(dec)
    x, y = 1000, 480 - 12                                  # bottom edge of the output = middle of the source
    assert abs(_u(frame, 1920, 480, x, y) - clipgen.cell_u(_cell_y(y * 2))) <= 4    # cell 17, bottom has 18-35
    assert _u(frame, 1920, 480, x, y) < clipgen.cell_u(18) - 2


@pytest.mark.parametrize('name', ['room_cubemap.mp4', 'room_EAC.mp4', 'GS010001.360', 'x_fisheye.mov'])
def test_non_equirect_names_are_refused(name, tmp_path):
    with pytest.raises(d.Refused) as e:
        d.probe(str(tmp_path / name), 'ffmpeg-not-called')
    line = str(e.value)
    assert line.startswith('360: cannot play %s: ' % name) and 'equirectangular' in line
    assert '\n' not in line


def test_side_data_parsing():
    with open(os.path.join(FIX, 'probe_cubemap.txt'), encoding='utf-8') as f:
        text = f.read()
    with pytest.raises(d.Refused) as e:
        d.parse_probe('room.mp4', text)
    assert "projection 'cubemap'" in str(e.value)
    with open(os.path.join(FIX, 'probe_sbs.txt'), encoding='utf-8') as f:
        info = d.parse_probe('concert.mkv', f.read())
    assert (info.width, info.height, info.codec, info.fps) == (8192, 4096, 'hevc', 59.94)
    assert (info.stereo, info.mode, info.layout_from, info.has_audio) == (d.STEREO_SBS, d.MODE_360, 'side data', False)
    assert abs(info.duration - 600.5) < 1e-6
    assert d.output_size(info, 3840) == ('crop=iw/2:ih:0:0', 3840, 3840)


@pytest.mark.parametrize('name, stereo, is180', [
    ('a.mp4', None, False), ('a_LR.mp4', 'sbs', False), ('a_SBS_180.mkv', 'sbs', True), ('a_3dv.mov', 'tb', False),
    ('a-tb.webm', 'tb', False), ('a_3dh.mp4', 'sbs', False), ('table.mp4', None, False), ('lr2.mp4', None, False),
    ('VR180_a.mp4', None, True)])
def test_name_layout(name, stereo, is180):
    assert d.name_layout(name) == (None, stereo, is180)


def test_big_pipe_carries_bytes_intact():
    import sys
    code = 'import sys; sys.stdout.buffer.write(bytes(range(256)) * 20000)'
    proc = d.popen_big_pipe([sys.executable, '-c', code])
    buf = bytearray(256 * 20000)
    try:
        assert d._read_full(proc.stdout, memoryview(buf)) == len(buf)
        assert proc.stdout.read(1) == b''
    finally:
        proc.stdout.close()
        proc.wait(timeout=10)
    assert buf == bytes(range(256)) * 20000


def test_decoder_thread_follows_the_clock(ffmpeg, clip):
    info = d.probe(clip, ffmpeg)
    clock = audio_win.PerfClock()
    dec = d.VideoDecoder(info, ffmpeg, cap_w=1920, clock=clock.now)
    clock.start(1.0)
    dec.start(1.0)
    try:
        last, lags = -1, []
        t_end = time.perf_counter() + 1.5
        while time.perf_counter() < t_end:
            got = dec.acquire(last)
            if got:
                n, t, mv = got
                assert len(mv) == dec.frame_bytes
                dec.release()
                last = n
                if clock.now() > 1.5:
                    lags.append(clock.now() - t)
            time.sleep(0.01)
        assert lags and max(lags) < 0.15 and min(lags) > -0.01, (min(lags), max(lags))
    finally:
        dec.stop()
