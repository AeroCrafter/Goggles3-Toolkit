"""Idle dim (train-1 D10): the picture itself, not keyboard/mouse/head, decides.

Synthetic keyframe thumbnails on a timeline, plus the real path: ffmpeg encodes a static and a
moving source, the product's KeyframeThumbs decodes the keyframes, IdleWatch decides.
"""
import shutil
import subprocess
import threading
import time

import pytest

import eyepiece_pc
from annexb import AccessUnitSplitter, is_idr, strip_filler
from health import THUMB_H, THUMB_W, IdleWatch, drawtext_font

N = THUMB_W * THUMB_H


def still(level=100, noise=0):
    return bytes([level + (noise if i % 7 == 0 else 0) for i in range(N)])


def moving(t):
    # a bright 4x4 block that moves one cell a second (a flying model, a moving pointer)
    x = int(t) % (THUMB_W - 4)
    g = bytearray(still())
    for r in range(10, 14):
        for c in range(x, x + 4):
            g[r * THUMB_W + c] = 220
    return bytes(g)


def drive(watch, thumbs, end, step=1.0):
    """thumbs: function t -> bytes or None (no keyframe). Returns the times paused changed."""
    changes = []
    t = 0.0
    while t <= end:
        g = thumbs(t)
        if g is not None:
            watch.thumb(g, t)
        if watch.poll(t):
            changes.append((t, watch.paused))
        t += step
    return changes


def test_static_picture_dims_after_the_idle_time():
    w = IdleWatch(10, log=lambda s: None)
    # encoder noise between keyframes of a static desktop is 2-3 levels
    assert drive(w, lambda t: still(noise=int(t) % 4), 700) == [(600.0, True)]


def test_moving_picture_never_dims_without_any_input():
    # the D10 case: radio in hand, head still, no keyboard or mouse - the picture moves
    w = IdleWatch(10, log=lambda s: None)
    assert drive(w, moving, 1300) == []


def test_change_resumes_at_once_and_restarts_the_count():
    w = IdleWatch(10, log=lambda s: None)
    thumbs = lambda t: still() if t < 650 else still(level=140)
    assert drive(w, thumbs, 1300) == [(600.0, True), (650.0, False), (1250.0, True)]


def test_slow_fade_adds_up_against_the_anchor():
    # 1 level a minute: never 10 between neighbours, but 10 against the anchor after 10 minutes
    w = IdleWatch(30, log=lambda s: None)
    assert drive(w, lambda t: still(level=60 + int(t // 60)), 3000) == []


def test_no_keyframes_never_dims_and_ends_a_dim():
    w = IdleWatch(10, log=lambda s: None)
    assert drive(w, lambda t: None, 1300) == []
    w2 = IdleWatch(10, log=lambda s: None)
    assert drive(w2, lambda t: still() if t < 700 else None, 720) == [(600.0, True), (705.0, False)]


def test_zero_minutes_disables():
    w = IdleWatch(0, log=lambda s: None)
    assert drive(w, lambda t: still(), 100) == []


def test_cli_option_and_launcher_passes_it():
    assert eyepiece_pc.parse_args(['--idle-minutes', '0']).idle_minutes == 0
    assert eyepiece_pc.parse_args([]).idle_minutes == 10
    import shramko_goggles_link as L
    assert L.check_argv(['--idle-minutes=0.5']) is None
    assert '--idle-minutes' in L.usage()


def _keyframes(lavfi):
    ff = shutil.which('ffmpeg')
    if ff is None:
        pytest.skip('ffmpeg not on PATH')
    cmd = [ff, '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i', lavfi, '-frames:v', '40',
           '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '5', '-x264-params', 'repeat-headers=1:scenecut=0:aud=1',
           '-bf', '0', '-pix_fmt', 'yuv420p', '-f', 'h264', 'pipe:1']
    out = subprocess.run(cmd, capture_output=True, timeout=60).stdout
    sp = AccessUnitSplitter()
    aus = sp.feed(out) + sp.flush()
    return ff, [strip_filler(a)[0] for a in aus if is_idr(a)]


def _thumbs_of(lavfi):
    ff, keys = _keyframes(lavfi)
    got = []
    done = threading.Event()

    def on_thumb(g):
        got.append(g)
        if len(got) == len(keys):
            done.set()
    kt = eyepiece_pc.KeyframeThumbs(ff, on_thumb, log=lambda s: None).start()
    try:
        for au in keys:
            kt.feed(au)
            time.sleep(0.15)      # one keyframe at a time, as at 1 a second
        done.wait(10)
    finally:
        kt.close()
    assert len(got) >= len(keys) - 1 >= 6, (len(got), len(keys))
    return got


DESKTOP_TEXT = 'drawtext=%stext=Desktop:fontsize=80:x=200:y=200' % drawtext_font()


@pytest.mark.parametrize('lavfi, dims', [
    ('color=c=0x3060a0:s=1920x1080:r=100,' + DESKTOP_TEXT, True),
    ('testsrc2=s=1920x1080:r=10', False),
])
def test_real_decoder_static_dims_moving_does_not(lavfi, dims):
    thumbs = _thumbs_of(lavfi.replace(',' + DESKTOP_TEXT, '')
                        if 'drawtext' in lavfi and not _has_drawtext() else lavfi)
    w = IdleWatch(2 / 60.0, log=lambda s: None)     # 2 s
    changes = []
    for i, g in enumerate(thumbs):
        w.thumb(g, float(i))
        if w.poll(float(i)):
            changes.append((float(i), w.paused))
    assert (changes == [(2.0, True)]) if dims else (changes == []), changes


def _has_drawtext():
    ff = shutil.which('ffmpeg')
    if ff is None:      # no ffmpeg (CI windows runner): _keyframes skips the test
        return False
    r = subprocess.run([ff, '-hide_banner', '-filters'], capture_output=True, text=True, timeout=20)
    return ' drawtext ' in r.stdout
