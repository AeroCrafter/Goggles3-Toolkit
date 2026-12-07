"""Stage L3 (lane t3-a): the head pose ahead by the measured delay, for the 360 sites (DeoVR, YouTube).

The site's player gets the pose the head WILL have when the picture reaches the eye. On a steady turn this removes
the felt delay up to the horizon; the opposite sickness is guarded by these rules (each one a test in
`tests/test_web360_predict.py`, judged offline by `tools/latprobe/pose_judge.py`):

- at rest the IMU noise is not amplified: a soft dead band on the angular speed (no prediction below BAND_LO, full
  above BAND_HI, smoothstep between: no jump at the crossing, which a hard 10 deg/s band x 80 ms would make, 0.8 deg);
- a stop does not overshoot much: while the head slows down, the lead follows the constant-deceleration path and
  never goes past the point where the head will stand (v^2 / 2a);
- no prediction from stale data: a hole in the poses (lost goggles, a stuck page) restarts the history, the first
  poses after it go raw, a pose older than STALE_MS on the PC goes raw;
- yaw is unwrapped for the rate and wrapped to +-180 in the result; pitch stays within +-90;
- roll is left raw: a predicted roll that overshoots tilts the horizon, the artefact that makes people sick
  soonest, and roll is small and slow in viewing; DeoVR's fallback path ignores roll anyway.

Reuses `vr360.pose_predict.PosePredictor` for the history (device time stamps, yaw unwrap, gap reset, slope).
Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import math
import os
import sys

try:
    from vr360.pose_predict import PosePredictor
    from vr360.view_math import wrap180
except ImportError:     # flat import path (tools/latprobe adds eyepiece-pc/)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from vr360.pose_predict import PosePredictor
    from vr360.view_math import wrap180

# The one place of the default (lead's decision, chat 20): 'auto'. If the live judgement finds the prediction worse
# than the raw pose, set this to '0' (the launcher's and the sender's default follow it).
PREDICT_DEFAULT = 'auto'
CAP_MS = 80.0               # the horizon never exceeds this (plan, section L3)
# Lead decision, chat 20 (2026-12-04): `auto` stops at 60 ms until a person has judged the prediction on a real head
# recording. The offline judge (tools/latprobe/pose_judge.py, synthetic 120 s) gives a stop overshoot of 1.86 deg
# max / 0.91 deg p95 at 60 ms, but 5.93 / 3.46 deg at 80 ms: past the stage's own 2 deg rule. A number typed by the
# user may still go up to CAP_MS.
AUTO_CAP_MS = 60.0

# Hops the session's chain (Web360Session.lat_chain) cannot see; values from the budget table of the plan
# `docs/wip/train-plan/t3-a-web360-lat.md`, section 1. The low end of each range: a horizon too short only leaves
# some delay, a horizon too long overshoots.
POSE_TRANSPORT_MS = 5.0     # #1 IMU sample -> bridge: unknown; the only analogue is the reverse USB hop B p95 4.88 (G8)
COMPOSE_PERIODS = 1.0       # #7 rAF -> present -> DWM compose: 1..2 page frame periods (estimate in the budget)
COMPOSE_DEFAULT_MS = 16.7   # #7 at 60 Hz when the page's frame interval is not known yet
PANEL_MS = 10.0             # #12 panel push -> light: 0..30, "~10 ms" beyond the periods (t2-c estimate)
# While a hop of the chain is still `?`: the plan's estimate of the whole delay is 109..155 ms at 60 Hz; half of its
# low end, so that an unmeasured chain never leads by more than the head will turn.
CONSERVATIVE_MS = 50.0
SAY_STEP_MS = 5.0           # a new horizon line only when it moves by more than this

HISTORY = 7                 # poses kept: 4 for the speed, 3 more for the deceleration
SPEED_N = 4                 # speed = slope of the last 4 poses (30 ms at 100 Hz)
BAND_LO = 5.0               # deg/s: below this no prediction (IMU noise at rest stays out)
BAND_HI = 20.0              # deg/s: full prediction from here
ACC_GAP = 3                 # deceleration = change of the speed against the speed 3 poses earlier
DECEL_GAIN = 1.5            # the measured deceleration lags (window middle) and grows in a natural stop
DECEL_MIN = 100.0           # deg/s^2: below it the turn counts as steady (noise of the estimate ~60 at 100 Hz)
MAX_RATE = 300.0            # deg/s
STALE_MS = 100.0            # a pose older than this on the PC is sent raw
OFF_LINE = 'web360 predict: off by --web360-predict-ms 0; the raw pose goes to the site'
MAX_GAP_US = 100000         # PosePredictor: a longer hole in the goggles' time restarts the history
RAMP_US = 100000            # after a restart the lead comes in linearly over this much pose time (review A r2)


def parse_ms(value):
    """'auto' | number 0..80 -> 'auto' or float. ValueError otherwise (argparse type)."""
    v = str(value).strip().lower()
    if v == 'auto':
        return 'auto'
    try:
        f = float(v)
    except ValueError:
        raise ValueError('--web360-predict-ms must be auto or 0..%g, not %r' % (CAP_MS, value)) from None
    if not 0.0 <= f <= CAP_MS or math.isnan(f):
        raise ValueError('--web360-predict-ms must be auto or 0..%g, not %r' % (CAP_MS, value))
    return f


def auto_horizon(chain_ms, missing, frame_ms=0.0):
    """(horizon ms, {part: ms}) from the session's measured chain and the constants above. `missing`: hops of the
    chain still `?` -> the conservative default, or the partial sum + constants when that is larger (still a lower
    bound of the true delay). Capped at AUTO_CAP_MS."""
    compose = COMPOSE_PERIODS * frame_ms if frame_ms and frame_ms > 0 else COMPOSE_DEFAULT_MS
    parts = {'chain': float(chain_ms or 0.0), '#1': POSE_TRANSPORT_MS, '#7': round(compose, 1), '#12': PANEL_MS}
    total = sum(parts.values())
    if missing:
        parts['missing'] = ','.join(missing)
        total = max(CONSERVATIVE_MS, total)
    return round(min(AUTO_CAP_MS, total), 1), parts


def horizon_line(h, parts, missing=False):
    # only `chain` is measured in this run; the hop constants are budget estimates and are marked so
    s = ' + '.join(('%s %.1f' if k == 'chain' else '%s ~%.1f est') % (k, v) for k, v in parts.items()
                   if k != 'missing')
    tail = ('; not measured yet: %s, so at least %g' % (parts['missing'], CONSERVATIVE_MS)) if missing else ''
    return 'web360 predict: head pose %.0f ms ahead (%s, cap %g%s); P in the browser: raw pose' % (
        h, s, AUTO_CAP_MS, tail)


def _smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


class HeadAhead(PosePredictor):
    """`push(t_dev_us, yaw, pitch, roll)` each pose, `predict(h_ms)` -> (yaw, pitch, roll) h_ms after the last
    pose; the raw last pose while there is not enough fresh history."""

    def __init__(self):
        super().__init__(history=HISTORY, smooth=1.0, dead_band=0.0)

    def _fit(self, idx):
        ts = [self._t[i] for i in idx]
        n = len(ts)
        mt = sum(ts) / n
        sxx = sum((t - mt) ** 2 for t in ts)
        out = []
        for ax in (0, 1):
            vs = [self._a[ax][i] for i in idx]
            mv = sum(vs) / n
            out.append(sum((t - mt) * (v - mv) for t, v in zip(ts, vs)) / sxx if sxx > 0 else 0.0)
        return out, mt

    def lead(self, horizon_ms):
        """(yaw lead, pitch lead) in degrees; (0, 0) without fresh history."""
        n = len(self._t)
        if n < SPEED_N:
            return 0.0, 0.0
        h = max(0.0, min(CAP_MS, float(horizon_ms))) / 1000.0
        v, tv = self._fit(range(n - SPEED_N, n))
        acc = [0.0, 0.0]
        if n >= SPEED_N + ACC_GAP:
            v0, t0 = self._fit(range(n - SPEED_N - ACC_GAP, n - ACC_GAP))
            if tv > t0:
                acc = [(a - b) / (tv - t0) for a, b in zip(v, v0)]
        speed = math.hypot(v[0], v[1])
        gain = _smoothstep((speed - BAND_LO) / (BAND_HI - BAND_LO))
        if gain <= 0.0:
            return 0.0, 0.0
        back = self._t[-1] - tv          # the slope is the speed at the window's middle
        out = []
        for vi, ai in zip(v, acc):
            vi = max(-MAX_RATE, min(MAX_RATE, vi))
            d = vi * h
            # slowing down: the constant-deceleration path, never past the stop; soft in |a| (DECEL_MIN..2x) so
            # that the noise of the deceleration estimate on a steady turn neither jumps nor shortens the lead
            w = _smoothstep((abs(ai) - DECEL_MIN) / DECEL_MIN) if vi * ai < 0 else 0.0
            if w > 0.0:
                ai *= DECEL_GAIN
                vn = vi + ai * back
                if vn * vi <= 0:
                    dd = 0.0                             # stopped already
                else:
                    t_stop = -vn / ai
                    dd = vn * h + 0.5 * ai * h * h if h < t_stop else 0.5 * vn * t_stop
                d = w * dd + (1.0 - w) * d
            out.append(gain * d)
        return out[0], out[1]

    def predict(self, horizon_ms):
        if self._last is None:
            return None
        yaw, pitch, roll = self._last
        ly, lp = self.lead(horizon_ms)
        return wrap180(yaw + ly), max(-90.0, min(90.0, pitch + lp)), roll


class Predict:
    """The session's side: mode (`auto` or fixed ms), P toggle, horizon lines, staleness. Not thread-bound: the
    pump calls `pose()`, the control thread `update()` and `toggle()` (plain attribute writes)."""

    def __init__(self, mode=PREDICT_DEFAULT, say=print):
        self.mode = parse_ms(mode)
        self.on = self.mode == 'auto' or self.mode > 0
        self.horizon = CONSERVATIVE_MS if self.mode == 'auto' else float(self.mode)
        self.parts = None
        self._said_h = None
        self._say = say
        self.ahead = HeadAhead()
        self.used = 0           # poses sent ahead
        self.raw = 0            # poses sent raw (off, first poses, stale)
        self.resets = 0         # history restarted because the goggles time went back
        self._ramp_t0 = None    # goggles time (us) of the first pose sent ahead since the last raw one
        if not self.on:         # fix 21 item 3: `--web360-predict-ms 0` says so once at the session's start
            self._say(OFF_LINE)

    def update(self, chain_ms, missing, frame_ms=0.0, force=False):
        """New measured chain (control thread, each status tick). Says the horizon at the first call and whenever
        it moves by more than SAY_STEP_MS."""
        if self.mode != 'auto':
            if self._said_h is None and self.on:
                self._said_h = self.horizon
                self._say('web360 predict: head pose %.0f ms ahead (fixed); P in the browser: raw pose' % self.horizon)
            return self.horizon
        h, parts = auto_horizon(chain_ms, missing, frame_ms)
        self.horizon, self.parts = h, parts
        if force or self._said_h is None or abs(h - self._said_h) > SAY_STEP_MS:
            self._said_h = h
            self._say(horizon_line(h, parts, bool(missing)))
        return h

    def toggle(self):
        if self.mode != 'auto' and self.mode <= 0:
            self._say(OFF_LINE)
            return False
        self.on = not self.on
        self._say('web360 predict: %s' % ('on, %.0f ms ahead' % self.horizon if self.on
                                         else 'off (P again: on); the raw pose goes to the site'))
        return self.on

    def reset(self):
        self.ahead.reset()

    def pose(self, yaw, pitch, roll, t_dev_us=None, age_ms=None):
        """The pose to send: ahead by the horizon, or raw (off, no goggles time, stale, first poses)."""
        if t_dev_us is None:
            self.raw += 1
            return yaw, pitch, roll
        t = int(t_dev_us)
        if self.ahead._t and t / 1e6 < self.ahead._t[-1]:
            # goggles time went back (goggles restarted, reconnect): the history belongs to the old run; the
            # push below would drop every new pose and the old lead would ride on each new raw pose
            self.ahead.reset()
            self.resets += 1
        self.ahead.push(t, yaw, pitch, roll)
        if not self.on or (age_ms is not None and age_ms > STALE_MS) or len(self.ahead._t) < SPEED_N:
            self.raw += 1
            self._ramp_t0 = None
            return yaw, pitch, roll
        self.used += 1
        ly, lp = self.ahead.lead(self.horizon)
        # review A r2 "Predictor restart": after a restart of the history (session start, a hole over MAX_GAP_US, the
        # goggles' time going back) the first pose ahead jumped by the whole lead (7 deg at 100 deg/s, 60 ms). The
        # lead now comes in linearly over RAMP_US of pose time from the first pose ahead; after it, as before.
        if self._ramp_t0 is None:
            self._ramp_t0 = t
        k = min(1.0, max(0.0, (t - self._ramp_t0) / RAMP_US))
        return yaw + k * ly, max(-90.0, min(90.0, pitch + k * lp)), roll
