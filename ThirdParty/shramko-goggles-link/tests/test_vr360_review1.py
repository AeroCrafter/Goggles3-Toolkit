"""t5-a p1 review round 1: audio fallback, start cleanup, frame cap, tiled bounds, Optimus hint, probe failures."""
import os
import subprocess
import sys
import time

import pytest

from vr360 import audio_win as aw
from vr360 import decode as d
from vr360 import gl_view
from vr360 import player as pl

BASE = ('Input #0, mov,mp4, from \'x.mp4\':\n  Duration: 00:00:10.00, start: 0.0, bitrate: 1000 kb/s\n'
        '  Stream #0:0: Video: h264, yuv420p, 3840x1920, 30 fps, 30 tbr\n'
        '      side data:\n        spherical: %s\n')


# 1: no audio device
class _NoSource:
    def read(self, n):
        return b''

    def close(self):
        pass


def _bad_sink():
    raise aw.AudioUnavailable('waveOutOpen failed: no audio output device?')


def test_audio_player_falls_back_to_system_clock_when_sink_cannot_open():
    lines = []
    a = aw.AudioPlayer(_bad_sink, lambda pos: _NoSource(), lines.append)
    a.start(12.0)                       # must not raise
    t = a.now()
    time.sleep(0.2)
    assert a.now() - t >= 0.15 and a.now() >= 12.0
    a.pause()
    p = a.now()
    time.sleep(0.1)
    assert a.now() == p
    a.resume()
    a.start(30.0)                       # a seek: again no sink, still no raise, position follows the seek
    assert 30.0 <= a.now() < 31.0
    a.stop()
    assert len([ln for ln in lines if 'no sound' in ln]) == 2


def test_player_start_leaves_nothing_running_when_it_fails(monkeypatch):
    class Boom:
        def __init__(self, *a, **k):
            raise RuntimeError('decoder boom')
    monkeypatch.setattr(pl.dec, 'VideoDecoder', Boom)
    info = d.parse_probe('x.mp4', BASE % 'equirectangular')

    class FV:
        renderer = 'fake'

        def upload_nv12(self, *a):
            pass

        def render(self, *a, **k):
            pass

        def read_into(self, buf):
            pass

        def new_buffer(self):
            return bytearray(8)

        def release(self):
            pass
    p = pl.Player360('x.mp4', 50, 60.0, 50.0, lambda: (None, None), None, ffmpeg='ffmpeg', audio=False,
                     view_factory=FV, info=info)
    with pytest.raises(RuntimeError):
        p.start(open(os.devnull, 'wb'))
    assert not p.alive


# 2: frame cap
def test_never_more_than_fps_frames_in_any_second(monkeypatch):
    t0 = time.monotonic()

    def pose_fn():                      # a new pose every call (1 kHz bursts): the gate must hold the rate
        t = time.monotonic()
        return {'t_dev_us': int((t - t0) * 1e6), 'yaw': 0.0, 'pitch': 0.0, 'roll': 0.0}, t

    class FV:
        renderer = 'fake'

        def upload_nv12(self, *a):
            pass

        def render(self, *a, **k):
            pass

        def read_into(self, buf):
            pass

        def new_buffer(self):
            return bytearray(8)

        def release(self):
            pass

    stamps = []

    class Sink:
        def write(self, b):
            stamps.append(time.perf_counter())

        def flush(self):
            pass
    info = d.parse_probe('x.mp4', BASE % 'equirectangular')
    p = pl.Player360('x.mp4', 50, 60.0, 50.0, pose_fn, None, ffmpeg='ffmpeg', audio=False, info=info)
    p._decoder = None
    p._stdin = Sink()
    th = __import__('threading').Thread(target=p._loop, args=(FV(), bytearray(8)), daemon=True)
    th.start()
    time.sleep(2.5)
    p._stop.set()
    th.join(2)
    worst = max(sum(1 for s in stamps if a <= s < a + 1.0) for a in stamps[:len(stamps) // 2])
    assert worst <= p.fps + 2, worst


# 3: tiled equirect bounds
def test_tiled_equirect_with_bounds_is_refused():
    with pytest.raises(d.Refused):
        d.parse_probe('x.mp4', BASE % 'tiled equirectangular [1000, 0, 1000, 0]')
    with pytest.raises(d.Refused):
        d.parse_probe('x.mp4', BASE % 'tiled equirectangular')       # bounds unknown: not shown as 360
    info = d.parse_probe('x.mp4', BASE % 'tiled equirectangular [0, 0, 0, 0]')
    assert info.mode == d.MODE_360


# 4: Optimus hint
@pytest.mark.skipif(os.name != 'nt', reason='the hint exists on Windows only')
def test_optimus_hint_is_not_left_in_the_environment(monkeypatch):
    monkeypatch.delenv('SHIM_MCCOMPAT', raising=False)
    monkeypatch.setitem(sys.modules, 'moderngl', None)      # import fails: GLUnavailable after the hint was set
    with pytest.raises(gl_view.GLUnavailable):
        gl_view.GLView(gpu=gl_view.GPU_DISCRETE)
    assert 'SHIM_MCCOMPAT' not in os.environ


# 5: probe failures
def test_probe_failures_are_one_refusal_line(tmp_path):
    f = tmp_path / 'a.mp4'
    f.write_bytes(b'x')
    with pytest.raises(d.Refused):
        d.probe(str(f), str(tmp_path / 'no-such-ffmpeg.exe'))


def test_probe_timeout_is_a_refusal(tmp_path, monkeypatch):
    f = tmp_path / 'a.mp4'
    f.write_bytes(b'x')

    def hang(*a, **k):
        raise subprocess.TimeoutExpired('ffmpeg', 1)
    monkeypatch.setattr(d.subprocess, 'run', hang)
    with pytest.raises(d.Refused):
        d.probe(str(f), 'ffmpeg', timeout=1)
