"""Fixed-in-space screen (eyepiece-pc/world_screen.py): geometry, prediction, recenter, mirror,
the frame source between two real ffmpegs, the --world option, and a loopback stream through the
real sender. No goggles needed."""
import io
import math
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

np = pytest.importorskip('numpy')
pytest.importorskip('cv2')
import world_screen as ws_mod  # noqa: E402
from world_screen import GRID_H, GRID_W, LOST_RECENTER_S, WorldScreen, _rot, _wrap  # noqa: E402

FFMPEG = shutil.which('ffmpeg')
need_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason='ffmpeg not on PATH')
POSE0 = dict(yaw=0, pitch=0, roll=0)


def _mid(u):
    return u[GRID_H // 2, GRID_W // 2 - 1:GRID_W // 2 + 1].mean()


def _full_view():
    """A flat screen exactly as wide as the goggles' horizontal field of view."""
    hfov = 2 * math.degrees(math.atan(math.tan(math.radians(22)) * 1920 / math.hypot(1920, 1080)))
    return WorldScreen(mode='world', size=hfov, predict_ms=0, curve=0.0)


def test_straight_ahead_fills_the_view():
    u, w = _full_view()._grid(POSE0, 1920, 1080)
    assert abs(u[0, 0]) < 1 and abs(u[-1, -1] - 1919) < 1 and abs(w[0, 0]) < 1 and abs(w[-1, -1] - 1079) < 1


def test_turning_right_moves_the_view_right_across_the_screen():
    s = _full_view()
    s._grid(POSE0, 1920, 1080)
    assert s._grid(dict(yaw=10, pitch=0, roll=0), 1920, 1080)[0][GRID_H // 2, GRID_W // 2] > 960


def test_curved_screen_keeps_its_centre():
    s = _full_view()
    s.curve = 1.0
    assert abs(_mid(s._grid(POSE0, 1920, 1080)[0]) - 959.5) < 1
    s.curve = 0.7
    assert abs(_mid(s._grid(POSE0, 1920, 1080)[0]) - 959.5) < 1


def test_prediction_follows_the_head_across_180():
    s = WorldScreen(predict_ms=20)
    poses = [dict(t_dev_us=i * 10000, yaw=170 + i * 2.0, pitch=0, roll=0) for i in range(6)]   # 200 deg/s
    assert abs(_wrap(s.predicted(poses)['yaw'] - 184.0)) < 0.01


def test_lost_screen_comes_back_after_the_limit():
    s = _full_view()
    s.center, s._recenter = _rot(180, 0, 0), False       # screen behind you
    s._grid(POSE0, 1920, 1080)
    s._lost_since -= LOST_RECENTER_S + 1                  # ... for longer than the limit
    s._grid(POSE0, 1920, 1080)
    assert abs(_mid(s._grid(POSE0, 1920, 1080)[0]) - 959.5) < 1


def test_position_and_distance():
    s = _full_view()
    flat = s._grid(POSE0, 1920, 1080)[0]
    s.x = math.tan(math.radians(10))                      # moved right by 10 deg worth at distance 1
    assert abs(_mid(s._grid(dict(yaw=10, pitch=0, roll=0), 1920, 1080)[0]) - 959.5) < 2
    s.x, s.z = 0.0, 2.0                                   # twice as far looks half as wide
    far = s._grid(POSE0, 1920, 1080)[0]
    row = GRID_H // 2
    assert abs((far[row, -1] - far[row, 0]) / (flat[row, -1] - flat[row, 0]) - 2) < 0.05


def test_values_are_clamped():
    s = WorldScreen()
    s.set('size', 999)
    assert s.size == 120


def test_mirror_letterboxes_a_tall_screen():
    s = WorldScreen(mode='mirror')
    mu, mv = s._grid(None, 2560, 1656)                    # taller than 16:9: bars left and right
    assert mu[0, 0] < 0 and mu[-1, -1] > 2559 and abs(mv[0, 0] + 0.5) < 1 and abs(mv[-1, -1] - 1655.5) < 1
    assert s.warp(bytes(2560 * 1656 * 3 // 2), 2560, 1656).shape == (1620, 1920)


def test_keys():
    s = WorldScreen()
    assert ws_mod.adjust(s, 'm') and s.mode == 'mirror'
    assert ws_mod.adjust(s, '+') and s.size == 57
    assert not ws_mod.adjust(s, 'x')


def test_world_option_builds_the_screen():
    """Off by default, the refusals and the macOS defaults: tests/test_world_args.py (no numpy needed)."""
    import eyepiece_pc
    if not (eyepiece_pc.IS_MAC or eyepiece_pc.IS_LINUX):
        pytest.skip('--world is refused on Windows')
    a = eyepiece_pc.parse_args(['--world', '--world-size', '70', '--world-curve', '0'])
    assert a.world_screen.size == 70 and a.world_screen.curve == 0 and a.world_screen.mode == 'world'


def test_render_rate_stays_at_fps_even_with_a_fresh_pose_every_check():
    """Rendering on new poses must not outrun --fps: above 105 fps the sender's pile-up guard restarts."""
    import threading
    import time
    src = ws_mod.WorldSource(WorldScreen(), [], 100,
                             lambda: dict(t_dev_us=time.monotonic_ns(), yaw=0.0, pitch=0.0, roll=0.0))
    src.frame = (bytes(64 * 36 * 3 // 2), 64, 36)
    n = [0]

    class Sink:
        def write(self, b):
            n[0] += 1

        def close(self):
            pass

    t = threading.Thread(target=src._render, args=(Sink(),))
    t.start()
    time.sleep(1.0)
    src.stop_ev.set()
    t.join()
    assert 50 <= n[0] <= 102, n[0]


def test_source_keeps_capture_times_and_reports_a_stopped_grab():
    """Contract 15: capture_time(n) for each picture written, error set when the grab ends."""
    import time
    src = ws_mod.WorldSource(WorldScreen(), [], 100, lambda: None)
    src.frame = (bytes(64 * 36 * 3 // 2), 64, 36)
    sink = type('Sink', (), {'write': lambda self, b: src.stop_ev.set() if src._n >= 3 else None,
                             'close': lambda self: None})()
    src._render(sink)
    assert src._n >= 3 and src.capture_time(0) is not None and src.capture_time(src._n + 5) is None
    assert src.capture_time(0) <= src.capture_time(1) <= time.perf_counter() * 1e6
    src.stop_ev.clear()
    src.grab = SimpleNamespace(stdout=io.BytesIO(b''), stderr=io.BytesIO(b'gone'))
    src._drain()
    src._read()
    assert src.error == 'the screen grab stopped: gone' and not src.alive
    assert src.status_line() == 'world: 52 deg, curve 0.10'


@need_ffmpeg
def test_source_feeds_an_encoder_ffmpeg():
    s = WorldScreen()
    src = ws_mod.WorldSource(s, ws_mod.grab_command(FFMPEG, 'test', None, 0, 50), 50, lambda: None, log=lambda *_: None)
    enc = subprocess.Popen([FFMPEG, '-hide_banner', '-loglevel', 'error'] + src.input_args() +
                           ['-frames:v', '20', '-f', 'null', '-'], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    src.start(enc.stdin)
    try:
        assert enc.wait(timeout=30) == 0, enc.stderr.read()
    finally:
        src.stop()


@need_ffmpeg
@pytest.mark.skipif(sys.platform == 'win32', reason='--world is refused on Windows')
@pytest.mark.parametrize('extra', [[], ['--framing', 'flv', '--x264-threads', '6']], ids=['annexb', 'flv-sliced'])
def test_loopback_stream_with_world(tmp_path, monkeypatch, extra):
    """The real sender with --world into selftest's fake receiver: frames arrive and decode as 1080p. The
    second case is the Mac default (FLV, sliced x264, which --world swaps to superfast)."""
    import eyepiece_pc
    import selftest
    commands, real = [], eyepiece_pc.encoder_command
    monkeypatch.setattr(eyepiece_pc, 'encoder_command', lambda *a, **k: commands.append(real(*a, **k)) or commands[-1])
    out = tmp_path / 'world.h264'
    rx = selftest.FakeReceiver(out)
    rx.start()
    args = eyepiece_pc.parse_args(['--world', '--world-curve', '0.3', '--host', '127.0.0.1', '--port', str(rx.port),
                                   '--source', 'test', '--fps', '50', '--mbit', '20', '--frames', '100',
                                   '--encoder', 'libx264', '--opentrack-port', '0', '--quiet'] + extra)
    args.on_stats, args.on_goggles_log, args.on_picture = (lambda *_: None), None, (lambda *_: None)
    stats = eyepiece_pc.run(args)
    assert args.plan is None                      # --world keeps its own numbers, no autotune plan
    sliced = [c for c in commands if 'superfast' in c and 'flv' in c]
    assert bool(sliced) == bool(extra), commands
    rx.join(timeout=10)
    pr = selftest.probe(FFMPEG, out)
    assert rx.result['video'] == stats['sent'] >= 95
    assert rx.result['key_mismatch'] == 0
    assert pr.get('width') == 1920 and pr.get('height') == 1080, pr
    assert int(pr.get('nb_read_frames', 0)) == stats['sent'], pr
