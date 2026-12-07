"""Head pose prediction by angular rate (pure Python).

Rate per axis = least-squares slope over the last 5 poses (device time t_dev_us), low-passed, a dead band
removes sensor noise at rest; horizon is clamped to 120 ms and the rate to 300 deg/s; yaw is unwrapped
for the rate and wrapped to +-180 in the result.
"""
from .view_math import wrap180

HISTORY = 5
MAX_HORIZON_MS = 120.0
MAX_RATE = 300.0       # deg/s
DEAD_BAND = 10.0       # deg/s, below this the head is taken as still
SMOOTH = 0.2           # weight of the new rate estimate in the low-pass
MAX_GAP_US = 100000    # a longer hole in the poses restarts the history


class PosePredictor:
    def __init__(self, history=HISTORY, smooth=SMOOTH, dead_band=DEAD_BAND):
        self.history = history
        self.smooth = smooth
        self.dead_band = dead_band
        self.reset()

    def reset(self):
        self._t = []      # seconds
        self._a = [[], [], []]  # unwrapped yaw, pitch, roll
        self._rate = None
        self._last = None

    def push(self, t_dev_us, yaw, pitch, roll):
        t = t_dev_us / 1e6
        if self._t:
            gap = t_dev_us - self._t[-1] * 1e6
            if gap <= 0:
                return  # duplicate or out of order
            if gap > MAX_GAP_US:
                self.reset()
        vals = [yaw, pitch, roll]
        if self._t:
            prev = self._a[0][-1]
            vals[0] = prev + wrap180(yaw - prev)  # unwrap yaw
        self._t.append(t)
        for i in range(3):
            self._a[i].append(vals[i])
        if len(self._t) > self.history:
            self._t.pop(0)
            for i in range(3):
                self._a[i].pop(0)
        self._last = (wrap180(yaw), pitch, roll)
        if len(self._t) >= self.history:
            est = [self._slope(self._a[i]) for i in range(3)]
            if self._rate is None:
                self._rate = [e if abs(e) >= self.dead_band else 0.0 for e in est]
            else:
                s = self.smooth
                self._rate = [s * e + (1.0 - s) * r for e, r in zip(est, self._rate)]

    def _slope(self, vals):
        n = len(self._t)
        mt = sum(self._t) / n
        mv = sum(vals) / n
        sxx = sum((t - mt) ** 2 for t in self._t)
        if sxx <= 0:
            return 0.0
        return sum((t - mt) * (v - mv) for t, v in zip(self._t, vals)) / sxx

    def rate(self):
        """Current (yaw, pitch, roll) rate in deg/s after dead band and clamp."""
        if self._rate is None:
            return (0.0, 0.0, 0.0)
        out = []
        for r in self._rate:
            if abs(r) < self.dead_band:
                r = 0.0
            out.append(max(-MAX_RATE, min(MAX_RATE, r)))
        return tuple(out)

    def predict(self, horizon_ms):
        """Pose (yaw, pitch, roll) expected horizon_ms after the last pushed pose; None before any pose."""
        if self._last is None:
            return None
        h = max(0.0, min(MAX_HORIZON_MS, float(horizon_ms))) / 1000.0
        ry, rp, rr = self.rate()
        yaw, pitch, roll = self._last
        return (wrap180(yaw + ry * h), max(-90.0, min(90.0, pitch + rp * h)), roll + rr * h)
