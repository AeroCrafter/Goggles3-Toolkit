"""latprobe clock fit: synthetic PONGs with a goggles clock 123 456 789 us ahead, +2 ppm drift and
queueing noise on the return leg. The lowest-RTT-10 % fit must be within 0.06 ms; a fit over all probes
must fail the same check (so a naive fit is caught).
"""
import os
import random
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_REPO, 'tools', 'latprobe'))
sys.path.insert(0, os.path.join(_REPO, 'eyepiece-pc'))

import clockfit  # noqa: E402
import latency  # noqa: E402
from latency import ClockProbes, fit_clock, fit_clock_naive  # noqa: E402

OFFSET = 123_456_789
DRIFT = 2e-6
T0 = 1_000_000_000
LIMIT_US = 60.0


def true_offset(t_pc):
    return OFFSET + DRIFT * (t_pc - T0)


def synthetic(n=400, seed=7):
    rnd = random.Random(seed)
    probes = []
    for i in range(n):
        t_send = T0 + i * 50_000
        d_fwd = 200 + rnd.random() * 4           # 0.2 ms each way, almost constant
        d_ret = 200 + rnd.random() * 4 + rnd.expovariate(1 / 400.0)    # queueing only on the way back
        t_dev = round(t_send + d_fwd + true_offset(t_send + d_fwd))
        probes.append((t_send, t_dev, round(t_send + d_fwd + d_ret)))
    return probes


def worst_error_us(fit, probes):
    return max(abs(fit.offset(p[0]) - true_offset(p[0])) for p in probes)


def test_lowest_rtt_fit_is_within_60_us():
    probes = synthetic()
    fit = fit_clock(probes)
    assert fit.n_used == 40 and fit.n_all == 400
    assert worst_error_us(fit, probes) <= LIMIT_US
    assert abs(fit.drift_ppm - 2.0) < 0.5
    assert 400 <= fit.rtt_min_us < 500


def test_naive_fit_over_all_probes_is_caught():
    probes = synthetic()
    naive = fit_clock_naive(probes)
    assert naive.n_used == 400
    assert worst_error_us(naive, probes) > LIMIT_US      # the naive fit fails the same check


def test_too_few_probes_gives_no_fit():
    assert fit_clock(synthetic(4)) is None


def test_latprobe_uses_the_product_fit():
    assert clockfit.fit_clock is latency.fit_clock


def test_probes_trusted_from_twenty_and_to_pc_inverts_offset():
    probes = synthetic(40)
    cp = ClockProbes()
    for p in probes[:latency.TRUST_MIN_PROBES - 1]:
        cp.add(*p)
    assert cp.fit() is None
    cp.add(*probes[latency.TRUST_MIN_PROBES - 1])
    fit = cp.fit()
    assert fit is not None and fit.n_used == latency.MIN_BEST
    t_pc = T0 + 5_000_000
    assert abs(fit.to_pc(t_pc + true_offset(t_pc)) - t_pc) <= LIMIT_US
