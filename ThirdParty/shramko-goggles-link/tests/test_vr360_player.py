"""360 player loop end to end without goggles (vr360/player.py, scripts/vr360_run.py).

Colour-cell clip (vr360/clipgen.py: luma = longitude cell, Cb = latitude cell) + a yaw/pitch/roll sweep trace ->
Player360 (real GL view) -> ffmpeg libx264 with the product's `_encoder_args` -> raw .h264 file. The file is
decoded back and the centre of every frame read: its longitude/latitude must follow the trace pose of that frame
within 5 deg, a pixel right of the centre must show the cell the reference math puts there (right turn = cells
to the right, no mirror), `capture_time` strictly increasing, and the file has exactly as many frames as the
player wrote. Built-in negative control: the same run with a `pose_fn` that returns a constant pose must fail
the same check (> 45 deg). No pose for 2 s: the front view and `no head pose from goggles`.
Skips when ffmpeg is missing, the GL test when there is no OpenGL 3.3 (a skip is not a pass).
"""
import importlib.util
import os
import shutil
import subprocess
import time

import pytest

from vr360 import clipgen
from vr360 import player as pl
from vr360 import trace as tr
from vr360 import view_math as vm
from vr360.audio_win import PerfClock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H = 1920, 1080
STRIP_Y0, STRIP_H = 532, 16          # decoded rows 532..547 (centre row 540)
FOV = 60.0
RIGHT_X = 1360
SWEEP_S = 4.0


def _load_runner():
    spec = importlib.util.spec_from_file_location('vr360_run', os.path.join(ROOT, 'scripts', 'vr360_run.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope='module')
def ffmpeg():
    ff = os.environ.get('SHRAMKO_FFMPEG') or shutil.which('ffmpeg')
    if not ff:
        pytest.skip('ffmpeg not found (no SHRAMKO_FFMPEG, not on PATH)')
    return ff


@pytest.fixture(scope='module')
def clip(ffmpeg, tmp_path_factory):
    out = str(tmp_path_factory.mktemp('vr360p') / 'cells.mp4')
    return clipgen.make_clip(ffmpeg, out, 1920, 960, 6, 30, 'h264')


# ---- reading the encoded file back --------------------------------------------------------------------------------

def decode_strip(ffmpeg, path):
    """List of NV12 strips (1920 x STRIP_H) of every frame of the raw H.264 file."""
    cmd = [ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error', '-f', 'h264', '-i', path,
           '-vf', 'crop=%d:%d:0:%d' % (W, STRIP_H, STRIP_Y0), '-fps_mode', 'passthrough',
           '-f', 'rawvideo', '-pix_fmt', 'nv12', 'pipe:1']
    data = subprocess.run(cmd, capture_output=True, timeout=120, check=True).stdout
    size = W * STRIP_H * 3 // 2
    assert len(data) % size == 0
    return [data[i:i + size] for i in range(0, len(data), size)]


def _y_avg(s, x0, x1, y0, y1):
    vals = [s[y * W + x] for y in range(y0, y1) for x in range(x0, x1)]
    return sum(vals) / len(vals)


def _u_avg(s, cx0, cx1, cy0, cy1):
    vals = [s[W * STRIP_H + cy * W + cx * 2] for cy in range(cy0, cy1) for cx in range(cx0, cx1)]
    return sum(vals) / len(vals)


def centre_lonlat(s):
    """(lon, lat) in degrees at the frame centre, interpolated over a block that may straddle a cell border."""
    ix = (_y_avg(s, 952, 968, 6, 10) - 16) / 3.0
    iy = (_u_avg(s, 476, 484, 3, 5) - 16) / 6.0
    return (ix + 0.5) * 5.0 - 180.0, 90.0 - (iy + 0.5) * 5.0


def cell_x(s, x):
    return round((_y_avg(s, x - 2, x + 2, 7, 9) - 16) / 3.0)


def follow_errors(strips, frame_log, trace, offset):
    """Max yaw error, max pitch error, number of mirrored / wrong right-pixel frames, frames checked, yaw span.
    offset: the player's recentre yaw (the first pose it saw is "front")."""
    yaw_err = pitch_err = 0.0
    bad_right = checked = 0
    yaws = []
    for s, rec in zip(strips, frame_log):
        if rec[7] < 0 or rec[2] is None:
            continue                    # before the first decoded video frame / before the first pose
        yaw, pitch, roll = trace.pose_at_monotonic(rec[2])
        yaw = vm.wrap180(yaw - (offset or 0.0))
        lon, lat = centre_lonlat(s)
        yaw_err = max(yaw_err, abs(vm.wrap180(lon - yaw)))
        pitch_err = max(pitch_err, abs(lat - pitch))
        u, _ = vm.sample_uv(RIGHT_X + 0.5, 540.5, W, H, FOV, (yaw, pitch, roll))
        exp = int(u * clipgen.CELLS_X) % clipgen.CELLS_X
        got = cell_x(s, RIGHT_X)
        d = (got - exp + 36) % 72 - 36
        right_of_centre = 0 < vm.wrap180((got + 0.5) * 5.0 - 180.0 - lon) < 90
        if abs(d) > 1 or not right_of_centre:
            bad_right += 1
        checked += 1
        yaws.append(yaw)
    span = (min(yaws), max(yaws)) if yaws else (0.0, 0.0)
    return yaw_err, pitch_err, bad_right, checked, span


class ConstPose:
    """NEG: the clock of the trace runs, the pose never changes."""

    def __init__(self, trace):
        self.trace = trace

    def start(self):
        self.trace.start()

    def __call__(self):
        p, t = self.trace()
        return dict(p, yaw=0.0, pitch=0.0, roll=0.0), t


def _run(ffmpeg, clip, out, pose_fn):
    runner = _load_runner()
    from vr360 import gl_view
    try:
        return runner.run_to_file(clip, out, pose_fn, SWEEP_S + 0.3, fps=50, fov=FOV, predict_ms=0.0,
                                  encoder='libx264', mbit=20, ffmpeg=ffmpeg, audio=False, log=lambda s: None)
    except gl_view.GLUnavailable as e:
        pytest.skip(str(e))


def test_player_follows_the_head_end_to_end(ffmpeg, clip, tmp_path):
    trace = tr.TracePose(tr.sweep_points(seconds=SWEEP_S), 100.0)
    out = str(tmp_path / 'follow.h264')
    r = _run(ffmpeg, clip, out, trace)
    assert r['error'] is None, r['error']
    assert r['rc'] == 0, r['stderr'][-400:]
    strips = decode_strip(ffmpeg, out)
    # no frame lost between the player and the file
    assert len(strips) == r['frames'] == len(r['frame_log']), (len(strips), r['frames'])
    caps = r['capture_us']
    assert all(b > a for a, b in zip(caps, caps[1:])), 'capture_time not strictly increasing'
    offset = r['player']._recenter.offset
    assert abs(offset) < 1.0, offset                       # the trace began at rest, front = yaw 0
    yaw_err, pitch_err, bad_right, checked, span = follow_errors(strips, r['frame_log'], trace, offset)
    print('frames %d checked %d yaw err %.2f pitch err %.2f bad right %d span %s render p95 %.2f budget p95 %.2f '
          '%s' % (len(strips), checked, yaw_err, pitch_err, bad_right, span, r['render_p95'], r['budget_p95'],
                  r['renderer']))
    assert checked >= 100, checked
    assert span[0] < -80 and span[1] > 80, span           # the sweep really was rendered
    assert yaw_err <= 5.0, yaw_err
    assert pitch_err <= 5.0, pitch_err
    assert bad_right == 0, bad_right
    assert 'yaw ' in r['status'] and 'pose ' in r['status'] and pl.NO_POSE_TEXT not in r['status']

    # built-in negative control: a pose_fn that ignores the head must fail the same check
    trace2 = tr.TracePose(tr.sweep_points(seconds=SWEEP_S), 100.0)
    out2 = str(tmp_path / 'const.h264')
    r2 = _run(ffmpeg, clip, out2, ConstPose(trace2))
    strips2 = decode_strip(ffmpeg, out2)
    neg_yaw, _, neg_right, neg_checked, _ = follow_errors(strips2, r2['frame_log'], trace2,
                                                          r2['player']._recenter.offset)
    print('NEG: checked %d yaw err %.2f bad right %d' % (neg_checked, neg_yaw, neg_right))
    assert neg_checked >= 100
    assert neg_yaw > 45.0, neg_yaw


# ---- loop behaviour without a GL context --------------------------------------------------------------------------

class FakeView:
    renderer = 'fake'

    def __init__(self):
        self.poses = []

    def upload_nv12(self, frame, w, h):
        pass

    def render(self, pose, fov_deg=60.0, mode=vm.MODE_360, stereo=vm.STEREO_NONE):
        self.poses.append(tuple(pose))

    def read_into(self, buf):
        pass

    def new_buffer(self):
        return bytearray(W * H * 3 // 2)

    def release(self):
        pass


class Sink:
    def __init__(self):
        self.frames = 0

    def write(self, b):
        self.frames += 1

    def flush(self):
        pass


def _fake_player(ffmpeg, clip, pose_fn, predict_ms=50.0):
    views = []

    def factory():
        v = FakeView()
        views.append(v)
        return v
    p = pl.Player360(clip, 50, FOV, predict_ms, pose_fn, None, ffmpeg=ffmpeg, audio=False, view_factory=factory)
    return p, views


def test_no_pose_keeps_the_front_view(ffmpeg, clip):
    p, views = _fake_player(ffmpeg, clip, lambda: (None, None))
    sink = Sink()
    p.start(sink)
    time.sleep(2.2)
    status = p.status_line()
    p.stop()
    assert pl.NO_POSE_TEXT in status, status
    assert sink.frames >= 50, sink.frames            # the picture keeps coming without poses
    assert views[0].poses and set(views[0].poses) == {(0.0, 0.0, 0.0)}


def test_lost_pose_holds_the_last_view(ffmpeg, clip):
    """Poses for 0.3 s (yaw 100 deg/s), then none for 2 s: no runaway prediction, the view stays put."""
    t0 = time.monotonic()
    last = {}

    def pose_fn():
        t = time.monotonic() - t0
        if t < 0.3:
            k = int(t * 100) / 100.0
            last['p'] = ({'t_dev_us': int(k * 1e6), 'yaw': 100.0 * k, 'pitch': 0.0, 'roll': 0.0}, t0 + k)
        return last.get('p', (None, None))
    p, views = _fake_player(ffmpeg, clip, pose_fn)
    p.start(Sink())
    time.sleep(2.4)
    status = p.status_line()
    p.stop()
    assert pl.NO_POSE_TEXT in status, status
    tail = views[0].poses[-20:]
    final = last['p'][0]['yaw'] - p._recenter.offset   # recentre: the first pose seen is "front"
    assert all(abs(y - final) < 0.01 for y, _, _ in tail), (tail[-1], final)


def test_keys_and_controls(ffmpeg, clip):
    names, rest = pl.map_keys(['\xe0', 'M', ' ', 'q', '+', '\x00', 'K', '\xe0'])
    assert names == ['right', 'space', 'q', '+', 'left'] and rest == ['\xe0']

    class FakeDecoder:
        eof = False
        seeks = []

        def seek(self, pos):
            self.seeks.append(pos)

        def decoded_fps(self):
            return 0.0

        def stop(self):
            pass
    p = pl.Player360(clip, 50, FOV, 0, None, None, ffmpeg=ffmpeg, audio=False)
    p._clock = PerfClock()
    p._clock.start(1.0)
    p._decoder = FakeDecoder()
    assert p.handle_key('right')
    assert abs(FakeDecoder.seeks[-1] - 5.0) < 0.05     # 1 + 10 s clamped to duration 6 - 1
    p.handle_key('left')
    assert FakeDecoder.seeks[-1] < 0.1
    p.handle_key('space')
    t = p.media_time()
    time.sleep(0.15)
    assert p.paused and abs(p.media_time() - t) < 0.01
    assert 'paused' in p.status_line()
    p.handle_key('space')
    assert not p.paused
    for _ in range(30):
        p.handle_key('+')
    assert p.fov == pl.FOV_MAX
    for _ in range(30):
        p.handle_key('-')
    assert p.fov == pl.FOV_MIN
    p._recenter.set(40.0)
    p.handle_key('r')
    assert p._recenter.offset is None
    assert not p.handle_key('esc') and p.quit_requested.is_set()
    assert pl.fmt_time(83) == '01:23' and pl.fmt_time(3723) == '1:02:03'


def test_input_args_and_refusal(ffmpeg, clip, tmp_path):
    p = pl.Player360(clip, 100, FOV, 0, None, None, ffmpeg=ffmpeg, audio=False)
    assert p.input_args() == ['-f', 'rawvideo', '-pix_fmt', 'nv12', '-video_size', '1920x1080',
                              '-framerate', '100', '-i', 'pipe:0']
    bad = tmp_path / 'room_cubemap.mp4'
    shutil.copy(clip, bad)
    from vr360 import decode as dec
    with pytest.raises(dec.Refused):
        pl.Player360(str(bad), 100, FOV, 0, None, None, ffmpeg=ffmpeg, audio=False)
