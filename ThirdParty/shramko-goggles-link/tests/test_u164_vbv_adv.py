"""Adversary of lane u164-vbv (review 34): the 250 ms default buffer against the goggles' 1 MiB a picture (R22).

1. The sender's answer to a picture over 1 MiB is a bitrate step (x STEP_DOWN, autotune x0.9 per step). The step
   only helps when the new encoder's buffer, the bound of its keyframe, is smaller. With the 0.9 MiB cut the buffer
   stays the same from the top bitrate down to ~30.2 Mbit/s: the steps change nothing for the keyframe.
   Fails on the lane head (e71ea93), passes on 7a8552b (2 pictures of the bitrate shrink with it).
2. Real encoders at the cut (50 and 60 Mbit/s: buffer = 943718 bytes) on a static detailed picture (the case where a
   keyframe can take the whole buffer): the largest access unit, as the sender measures it (after strip_filler),
   must stay under 1 MiB. Skips without ffmpeg or the encoder. Never opens USB, adb or goggles.
"""
import os
import subprocess
import tempfile

import pytest

import eyepiece_pc
from annexb import AccessUnitSplitter, is_idr, strip_filler

CAP = eyepiece_pc.IDR_CAP_BYTES


def _bufsize_bits(encoder, fps, mbit, cap_steps=0):
    args = eyepiece_pc._encoder_args(encoder, fps, mbit, 1, cap_steps=cap_steps)
    return int(args[args.index('-bufsize') + 1])


@pytest.mark.parametrize('mbit', [60, 50, 45, 40.5, 36.45, 32.81])
def test_cap_step_shrinks_the_keyframe_bound(mbit):
    after = round(mbit * eyepiece_pc.STEP_DOWN, 2)
    before_bits, after_bits = _bufsize_bits('h264_nvenc', 100, mbit), _bufsize_bits('h264_nvenc', 100, after, cap_steps=1)
    assert after_bits < before_bits, (
        'a step after a keyframe over 1 MiB (%g -> %g Mbit/s) leaves the encoder buffer at %d bytes: the next '
        'keyframe may be as big again' % (mbit, after, after_bits // 8))


def _ffmpeg():
    try:
        return eyepiece_pc.find_ffmpeg()
    except (Exception, SystemExit):  # noqa: BLE001 - find_ffmpeg() ends with SystemExit when there is none
        pytest.skip('ffmpeg not found (no SHRAMKO_FFMPEG, not on PATH)')


def _largest_aus(data):
    sp = AccessUnitSplitter()
    aus = list(sp.feed(data) or [])
    tail = sp.flush()
    if tail:
        aus += list(tail) if isinstance(tail, list) else [tail]
    sizes = [(len(strip_filler(au)[0]), bool(is_idr(au))) for au in aus]
    return sizes


@pytest.mark.parametrize('encoder,fps,mbit', [('h264_nvenc', 100, 50), ('h264_nvenc', 100, 60),
                                              ('libx264', 50, 50), ('libx264', 50, 60)])
def test_real_keyframe_under_1mib_at_the_cut(encoder, fps, mbit):
    ff = _ffmpeg()
    # static detailed picture (fixed noise over testsrc2): P pictures are cheap, the buffer is full when the
    # keyframe comes, and the keyframe wants far more than the buffer
    src = 'testsrc2=s=1920x1080:r=%d,noise=alls=80:allf=u,format=yuv420p' % fps
    frames = fps * 3
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, 'out.h264')
        cmd = ([ff, '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i', src, '-frames:v', str(frames), '-an']
               + eyepiece_pc._encoder_args(encoder, fps, mbit, 1) + ['-f', 'h264', '-y', out])
        r = subprocess.run(cmd, capture_output=True, timeout=240)
        if r.returncode != 0:
            pytest.skip('%s did not run here: %s' % (encoder, r.stderr.decode('utf-8', 'replace')[-200:]))
        with open(out, 'rb') as f:
            sizes = _largest_aus(f.read())
    assert len(sizes) >= frames - 2
    buf = _bufsize_bits(encoder, fps, mbit) // 8
    big, key = max(sizes)
    keys = [s for s, k in sizes if k]
    print('%s %d fps %g Mbit: buffer %d B, largest AU %d B (key=%s, %.3f of buffer), keyframes %s'
          % (encoder, fps, mbit, buf, big, key, big / buf, keys))
    assert big <= CAP, '%s at %g Mbit/s: a picture of %d bytes > 1 MiB is dropped by the sender' % (encoder, mbit, big)
