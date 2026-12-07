"""Latency inside the goggles, measured by the product itself (T2 contract 10).

Two parts, both pure (no sockets, no threads, no clock of their own):

* ClockFit / ClockProbes: the goggles clock against the PC clock from EP_PING / EP_PONG probes.
  A probe is (t_pc, t_dev, t_pc_recv): PC time at send, goggles time in the PONG, PC time at arrival.
  Queueing delay only ever adds to the round trip, so the probes with the lowest RTT carry the least
  asymmetric delay. The fit uses only the lowest-RTT 10 % (at least MIN_BEST) and is linear in time
  (offset + drift). Error of one probe is at most RTT/2; with the best probes about RTT_min/2.
  A fit over all probes is biased by the queueing delay and is wrong by design.
* FrameJoin: joins each EP_FRAME (pts, t_recv, t_shown on the goggles clock) with what the sender
  recorded for that pts (send time, capture time on the PC clock) and gives
  B = send -> goggles receive, C = goggles receive -> display push, total = capture -> display push.

All times are microseconds. The PC times given to ClockProbes.add and FrameJoin.sent must come from the
same PC clock (the one whose value goes into EP_PING). C needs no clock fit (both ends are goggles
times); B and total need a trusted fit.

Decision (stage 2): a fit is trusted from TRUST_MIN_PROBES = 20 probes on (best 5 of them used, error
<= RTT_min/2); before that the log line says "measuring clock (k/20)". At one ping a second that is
20 s; a sender that wants the number earlier pings faster for the first seconds. The prototype's
"10 % of >= 50" is kept for the fit itself once more probes exist (best = max(5, 10 %)).

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
from collections import OrderedDict, deque

BEST_FRACTION = 0.10
MIN_BEST = 5
TRUST_MIN_PROBES = 20
MAX_PROBES = 600            # ten minutes at 1 Hz; older probes are dropped (drift stays linear)
MAX_PENDING = 4096          # sent frames waiting for their EP_FRAME
WINDOW = 300                # joined frames kept for the percentiles (3 s at 100 fps)
MIN_DRIFT_SPAN_US = 10_000_000   # best probes spread over < 10 s: offset-only fit (slope 0)
MAX_DRIFT = 500e-6               # |drift| above 500 ppm is noise, not a clock: offset-only fit
PANEL_NOTE ='(+ up to ~30 ms panel, not measured)'


class ClockFit:
    """offset(t_pc) = t_dev - t_pc (microseconds) at PC time t_pc, linear in t_pc."""

    def __init__(self, mean_x, mean_y, slope, n_used, n_all, rtt_min_us, resid_max_us):
        self.mean_x, self.mean_y, self.slope = mean_x, mean_y, slope
        self.n_used, self.n_all = n_used, n_all
        self.rtt_min_us, self.resid_max_us = rtt_min_us, resid_max_us

    def offset(self, t_pc):
        return self.mean_y + self.slope * (t_pc - self.mean_x)

    def to_pc(self, t_dev):
        """Goggles time -> PC time (one fixed-point step; the slope is a few ppm)."""
        t_pc = t_dev - self.mean_y
        return t_dev - self.offset(t_pc)

    @property
    def drift_ppm(self):
        return self.slope * 1e6


def _linear(points):
    n = len(points)
    mx = sum(x for x, _ in points) / n
    my = sum(y for _, y in points) / n
    sxx = sum((x - mx) ** 2 for x, _ in points)
    slope = sum((x - mx) * (y - my) for x, y in points) / sxx if sxx > 0 else 0.0
    return mx, my, slope


def fit_clock(probes, best_fraction=BEST_FRACTION, min_best=MIN_BEST):
    """Fit from probes; None when fewer than min_best probes exist."""
    probes = list(probes)
    if len(probes) < min_best:
        return None
    ranked = sorted(probes, key=lambda p: p[2] - p[0])
    best = ranked[:max(min_best, int(len(ranked) * best_fraction))]
    pts = [((p[0] + p[2]) / 2, p[1] - (p[0] + p[2]) / 2) for p in best]
    mx, my, slope = _linear(pts)
    span = max(x for x, _ in pts) - min(x for x, _ in pts)
    if span < MIN_DRIFT_SPAN_US or abs(slope) > MAX_DRIFT:
        # Drift is not resolvable over a short span (RTT noise / span can be percent, not ppm) and a
        # crystal never drifts by more than MAX_DRIFT: fit the offset only.
        slope = 0.0
    resid = max(abs(y - (my + slope * (x - mx))) for x, y in pts)
    rtt_min = ranked[0][2] - ranked[0][0]
    return ClockFit(mx, my, slope, len(best), len(probes), rtt_min, resid)


def fit_clock_naive(probes):
    """The wrong fit (all probes). Kept only so a test can prove the difference."""
    return fit_clock(probes, best_fraction=1.0)


class ClockProbes:
    """Collects PONG probes; fit() is None until TRUST_MIN_PROBES probes exist."""

    def __init__(self, trust_min=TRUST_MIN_PROBES, max_probes=MAX_PROBES):
        self.trust_min = trust_min
        self.probes = deque(maxlen=max_probes)
        self._fit = None
        self._dirty = False

    def add(self, t_pc, t_dev, t_pc_recv):
        if t_pc_recv < t_pc:            # not a probe of ours (clock mix-up or wrap): ignore
            return
        self.probes.append((t_pc, t_dev, t_pc_recv))
        self._dirty = True

    def __len__(self):
        return len(self.probes)

    def fit(self):
        if len(self.probes) < self.trust_min:
            return None
        if self._dirty or self._fit is None:
            self._fit = fit_clock(self.probes)
            self._dirty = False
        return self._fit


def pct(values, p):
    """Nearest-rank percentile (p in 0..100); None for no values."""
    if not values:
        return None
    v = sorted(values)
    k = min(len(v) - 1, max(0, int(round(p / 100.0 * (len(v) - 1)))))
    return v[k]


def _ms(x):
    return None if x is None else round(x / 1000.0, 2)


class FrameJoin:
    """pts -> (send time, capture time) on the sender side, joined with EP_FRAME from the goggles.

    sent(pts, t_send_us, t_capture_us=None) when the access unit goes onto the socket;
    frame(parsed_frame) for every EP_FRAME (ep_protocol.parse_frame dict). Raw times are kept and
    converted with the newest clock fit when stats() is asked, so early frames gain B and total as
    soon as the fit is trusted.
    """

    def __init__(self, clock=None, window=WINDOW, max_pending=MAX_PENDING):
        self.clock = clock if clock is not None else ClockProbes()
        self.pending = OrderedDict()
        self.max_pending = max_pending
        self.joined = deque(maxlen=window)  # (t_send, t_capture or None, t_recv_dev, t_shown_dev)
        self.unmatched = 0

    def pong(self, t_pc, t_dev, t_pc_recv):
        self.clock.add(t_pc, t_dev, t_pc_recv)

    def sent(self, pts, t_send_us, t_capture_us=None):
        self.pending[pts] = (t_send_us, t_capture_us)
        self.pending.move_to_end(pts)
        while len(self.pending) > self.max_pending:
            self.pending.popitem(last=False)

    def frame(self, f):
        rec = self.pending.pop(f['pts'], None)
        if rec is None:
            self.unmatched += 1
            return False
        self.joined.append((rec[0], rec[1], f['t_recv'], f['t_shown']))
        return True

    def stats(self):
        fit = self.clock.fit()
        c = [sh - rv for _s, _c, rv, sh in self.joined]
        b, tot = [], []
        if fit is not None:
            for ts, tc, rv, sh in self.joined:
                b.append(fit.to_pc(rv) - ts)
                if tc is not None:
                    tot.append(fit.to_pc(sh) - tc)
        self._send_push = [fit.to_pc(sh) - ts for ts, _c, _r, sh in self.joined] if fit is not None else []
        a = [ts - tc for ts, tc, _r, _s in self.joined if tc is not None]     # one PC clock: no fit needed
        return {
            'lat_a_p95_ms': _ms(pct(a, 95)),                    # capture -> send (web360 status `cap->send`)
            'lat_send_push_p95_ms': _ms(pct(self._send_push, 95)),
            'lat_b_p95_ms': _ms(pct(b, 95)),
            'lat_c_p95_ms': _ms(pct(c, 95)),
            'lat_total_p95_ms': _ms(pct(tot, 95)),
            'clock_rtt_min_ms': _ms(fit.rtt_min_us) if fit is not None else None,
        }

    def line(self, stats=None):
        """Text for the 3 s log line."""
        s = stats if stats is not None else self.stats()
        if self.clock.fit() is None:
            return 'measuring clock (%d/%d)' % (len(self.clock), self.clock.trust_min)
        if s['lat_total_p95_ms'] is not None:
            return 'capture->push p95 %.0f ms %s' % (s['lat_total_p95_ms'], PANEL_NOTE)
        sp = _ms(pct(getattr(self, '_send_push', []), 95))
        if sp is not None:
            return 'send->push p95 %.0f ms %s' % (sp, PANEL_NOTE)
        return 'capture->push: no frames reported yet'
