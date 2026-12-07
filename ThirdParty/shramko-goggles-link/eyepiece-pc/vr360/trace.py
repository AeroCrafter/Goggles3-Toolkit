"""Head pose traces for running the 360 player without goggles (tests and scripts/vr360_run.py).

A trace is a list of points (t_s, yaw, pitch, roll) in degrees, linearly interpolated. `TracePose` turns it into
the player's `pose_fn`: it is sampled at `rate_hz` like the goggles' pose stream (100 Hz per docs/ARCHITECTURE.md)
and returns `(pose dict, monotonic time of the sample)`, the same shape as `stats['pose']` / `stats['pose_t']`
that `reader_loop` sets in the sender.

JSON file format: {"rate_hz": 100, "points": [[t_s, yaw, pitch, roll], ...]} or just the list of points.
"""
import json
import math
import time


def sweep_points(seconds=4.0, rest_s=0.3, yaw_amp=90.0, pitch_amp=25.0, roll_amp=8.0, step_s=0.01):
    """A head sweep: still for rest_s (yaw 0 = front), then yaw right to +yaw_amp, left to -yaw_amp and back,
    pitch up and down, a little roll."""
    pts = []
    n = int(round(seconds / step_s))
    span = max(1e-6, seconds - rest_s)
    for i in range(n + 1):
        t = i * step_s
        if t <= rest_s:
            pts.append((t, 0.0, 0.0, 0.0))
            continue
        ph = 2.0 * math.pi * (t - rest_s) / span
        pts.append((t, yaw_amp * math.sin(ph), pitch_amp * math.sin(2.0 * ph), roll_amp * math.sin(3.0 * ph)))
    return pts


def load_trace(path):
    """(points, rate_hz) from a JSON file."""
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    rate = 100.0
    if isinstance(data, dict):
        rate = float(data.get('rate_hz', rate))
        data = data['points']
    pts = [tuple(float(v) for v in p[:4]) for p in data]
    if len(pts) < 1:
        raise ValueError('empty pose trace: %s' % path)
    return pts, rate


class TracePose:
    """pose_fn() -> (pose dict, monotonic time) from a trace; the clock starts at the first call (or start())."""

    def __init__(self, points, rate_hz=100.0, clock=time.monotonic):
        self.points = sorted(points)
        self.rate_hz = float(rate_hz)
        self.clock = clock
        self.t0 = None

    def start(self):
        self.t0 = self.clock()

    @property
    def duration(self):
        return self.points[-1][0]

    def pose_at(self, t):
        """(yaw, pitch, roll) at trace time t (clamped to the ends)."""
        pts = self.points
        if t <= pts[0][0]:
            return pts[0][1:4]
        if t >= pts[-1][0]:
            return pts[-1][1:4]
        lo, hi = 0, len(pts) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if pts[mid][0] <= t:
                lo = mid
            else:
                hi = mid
        a, b = pts[lo], pts[hi]
        f = (t - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 0.0
        return tuple(a[i] + f * (b[i] - a[i]) for i in (1, 2, 3))

    def pose_at_monotonic(self, pose_t):
        """Trace pose of the sample the player saw at monotonic time pose_t (for checks)."""
        return self.pose_at(pose_t - self.t0)

    def __call__(self):
        if self.t0 is None:
            self.start()
        k = int((self.clock() - self.t0) * self.rate_hz)
        t = k / self.rate_hz
        yaw, pitch, roll = self.pose_at(t)
        return ({'t_dev_us': int(round(t * 1e6)), 'yaw': yaw, 'pitch': pitch, 'roll': roll, 'active': 1,
                 'source': 0}, self.t0 + t)
