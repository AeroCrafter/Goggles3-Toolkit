"""Offline judge of the web360 head-pose prediction (lane t3-a, stage L3).

Input: a 100 Hz pose log, the `web360-pose.csv` a session writes into the latprobe run dir (stage L1:
`t_dev_us,t_pc_rx_us,t_pc_send_us,yaw,pitch,roll`), or `--synthetic` (turns, stops, rest, IMU-level noise).
For each horizon h: the predicted pose at each sample against the logged pose at t+h (interpolated), for the raw
pose and for the prediction (`web360.predict.HeadAhead`, the code the session runs):

  err p50/p95  angle between output and the pose at t+h (yaw and pitch, deg)
  rest jitter  RMS of output minus the local mean of the log where the head is still (deg)
  overshoot    at each stop, how far the output goes past the pose where the head comes to rest (max, p95, deg)
  settle       time from the stop until the output stays within 0.5 deg of the rest pose (max, ms)

  python -X utf8 tools/latprobe/pose_judge.py --synthetic [--seconds 120] [--horizons 20,40,60,80]
  python -X utf8 tools/latprobe/pose_judge.py <run dir>/web360-pose.csv

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import bisect
import csv
import math
import random
import sys

import _lp_paths  # noqa: F401 - eyepiece-pc/ on the path
from web360.predict import STALE_MS, HeadAhead, SPEED_N

NOISE_DEG = 0.05        # +- uniform, the IMU level named in the L3 brief
REST_SPEED = 2.0        # deg/s: below this (smoothed log) the head is still
STOP_FROM = 30.0        # deg/s: a stop is a fall from above this to rest
SETTLE_DEG = 0.5


def wrap180(a):
    return (a + 180.0) % 360.0 - 180.0


def synthetic(seconds=120.0, hz=100.0, seed=1, noise=NOISE_DEG):
    """[(t_dev_us, yaw, pitch, roll)]: rest 0.5..2.5 s, then a minimum-jerk turn of 15..120 deg yaw (and up to
    +-25 deg pitch) with a peak speed of 40..250 deg/s, at least 0.3 s; yaw crosses +-180 freely; uniform noise of +-noise deg on every axis."""
    rnd = random.Random(seed)
    out, t, yaw, pitch = [], 0.0, 150.0, 0.0
    dt = 1.0 / hz

    def emit(y, p):
        out.append((int(round(t * 1e6)), wrap180(y + rnd.uniform(-noise, noise)),
                    p + rnd.uniform(-noise, noise), rnd.uniform(-noise, noise)))

    while t < seconds:
        for _ in range(int(rnd.uniform(0.5, 2.5) * hz)):
            emit(yaw, pitch)
            t += dt
        dy = rnd.choice((-1, 1)) * rnd.uniform(15.0, 120.0)
        dp = max(-60.0, min(60.0, pitch + rnd.uniform(-25.0, 25.0))) - pitch
        # minimum jerk: peak speed = 1.875 x amplitude / duration; viewing turns peak at 40..250 deg/s
        dur = max(0.3, 1.875 * math.hypot(dy, dp) / rnd.uniform(40.0, 250.0))
        n = int(dur * hz)
        y0, p0 = yaw, pitch
        for k in range(1, n + 1):
            s = k / n
            m = 10 * s ** 3 - 15 * s ** 4 + 6 * s ** 5
            emit(y0 + dy * m, p0 + dp * m)
            t += dt
        yaw, pitch = y0 + dy, p0 + dp
    return out


def read_csv(path):
    rows = []
    with open(path, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            try:
                rows.append((int(float(r['t_dev_us'])), float(r['yaw']), float(r['pitch']), float(r['roll'] or 0)))
            except (KeyError, ValueError):
                continue
    rows.sort()
    return [r for i, r in enumerate(rows) if i == 0 or r[0] > rows[i - 1][0]]


def unwrap(rows):
    ys, prev = [], None
    for _, y, _, _ in rows:
        prev = y if prev is None else prev + wrap180(y - prev)
        ys.append(prev)
    return ys


def outputs(rows, horizon_ms, predict=True):
    """[(yaw unwrapped, pitch)] the session would send at each pose."""
    ys = unwrap(rows)
    ha = HeadAhead()
    out = []
    for (t, y, p, r), yu in zip(rows, ys):
        ha.push(t, y, p, r)
        ly = lp = 0.0
        if predict and len(ha._t) >= SPEED_N:
            ly, lp = ha.lead(horizon_ms)
        out.append((yu + ly, max(-90.0, min(90.0, p + lp))))
    return out


def _interp(ts, vals, t):
    i = bisect.bisect_left(ts, t)
    if i >= len(ts):
        return None
    if ts[i] == t or i == 0:
        return vals[i]
    f = (t - ts[i - 1]) / (ts[i] - ts[i - 1])
    return vals[i - 1] + f * (vals[i] - vals[i - 1])


def _pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, max(0, int(math.ceil(q * len(v))) - 1))] if v else float('nan')


def _smooth(vals, k=4):
    n = len(vals)
    return [sum(vals[max(0, i - k):i + k + 1]) / len(vals[max(0, i - k):i + k + 1]) for i in range(n)]


def judge(rows, horizons=(20, 40, 60, 80)):
    """{(h, 'raw'|'pred'): {err50, err95, jitter, over_max, over95, settle_ms, stops}}."""
    ts = [r[0] for r in rows]
    ys, ps = unwrap(rows), [r[2] for r in rows]
    sy, sp = _smooth(ys), _smooth(ps)
    speed = [0.0] + [math.hypot(sy[i] - sy[i - 1], sp[i] - sp[i - 1]) / ((ts[i] - ts[i - 1]) / 1e6)
                     for i in range(1, len(ts))]
    sspeed = _smooth(speed)
    rest = [s < REST_SPEED for s in sspeed]
    # stops: the first rest sample after a stretch faster than STOP_FROM, resting for >= 300 ms
    stops, fast = [], False
    for i, s in enumerate(sspeed):
        if s > STOP_FROM:
            fast = True
            d = (sy[i - 1] - sy[i - 5], sp[i - 1] - sp[i - 5]) if i >= 5 else (0.0, 0.0)
        elif fast and rest[i]:
            j = i
            while j < len(ts) and rest[j] and ts[j] - ts[i] < 300000:
                j += 1
            if j < len(ts) and ts[j] - ts[i] >= 300000:
                stops.append((i, j, d))
            fast = False
    res = {}
    for h in horizons:
        for kind in ('raw', 'pred'):
            out = outputs(rows, h, kind == 'pred')
            errs = []
            for i, t in enumerate(ts):
                ty, tp = _interp(ts, ys, t + h * 1000), _interp(ts, ps, t + h * 1000)
                if ty is None:
                    break
                if t - ts[max(0, i - 1)] > STALE_MS * 1000:
                    continue
                errs.append(math.hypot(out[i][0] - ty, out[i][1] - tp))
            jit = [(out[i][0] - sy[i]) ** 2 + (out[i][1] - sp[i]) ** 2 for i in range(len(ts))
                   if rest[i] and all(rest[max(0, i - 10):i + 11])]
            overs, settles = [], []
            for i, j, d in stops:
                ry = sum(sy[i:j]) / (j - i)
                rp = sum(sp[i:j]) / (j - i)
                norm = math.hypot(*d) or 1.0
                u = (d[0] / norm, d[1] / norm)
                k0 = max(0, bisect.bisect_left(ts, ts[i] - 300000))
                ov = max(0.0, max((out[k][0] - ry) * u[0] + (out[k][1] - rp) * u[1] for k in range(k0, j)))
                overs.append(ov)
                last_bad = None
                for k in range(k0, j):
                    if math.hypot(out[k][0] - ry, out[k][1] - rp) > SETTLE_DEG:
                        last_bad = k
                settles.append(0.0 if last_bad is None or last_bad < i else (ts[last_bad + 1] - ts[i]) / 1000.0)
            res[(h, kind)] = {
                'err50': _pct(errs, 0.5), 'err95': _pct(errs, 0.95),
                'jitter': math.sqrt(sum(jit) / len(jit)) if jit else float('nan'),
                'over_max': max(overs) if overs else float('nan'), 'over95': _pct(overs, 0.95),
                'settle_ms': max(settles) if settles else float('nan'), 'stops': len(stops)}
    return res


def table(res):
    lines = ['| h ms | pose | err p50 | err p95 | rest jitter RMS | overshoot max / p95 | settle max ms | stops |',
             '|---|---|---|---|---|---|---|---|']
    for (h, kind), r in sorted(res.items(), key=lambda x: (x[0][0], x[0][1] != 'raw')):
        lines.append('| %d | %s | %.2f | %.2f | %.3f | %.2f / %.2f | %.0f | %d |' % (
            h, kind, r['err50'], r['err95'], r['jitter'], r['over_max'], r['over95'], r['settle_ms'], r['stops']))
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('csv', nargs='?')
    ap.add_argument('--synthetic', action='store_true')
    ap.add_argument('--seconds', type=float, default=120.0)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--horizons', default='20,40,60,80')
    a = ap.parse_args(argv)
    if a.synthetic == bool(a.csv):
        ap.error('give a web360-pose.csv or --synthetic')
    rows = synthetic(a.seconds, seed=a.seed) if a.synthetic else read_csv(a.csv)
    if len(rows) < 50:
        print('pose_judge: %d poses, too few to judge' % len(rows))
        return 2
    hs = tuple(int(x) for x in a.horizons.split(','))
    print('pose_judge: %d poses, %.1f s, %s' % (len(rows), (rows[-1][0] - rows[0][0]) / 1e6,
                                                'synthetic seed %d' % a.seed if a.synthetic else a.csv))
    print(table(judge(rows, hs)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
