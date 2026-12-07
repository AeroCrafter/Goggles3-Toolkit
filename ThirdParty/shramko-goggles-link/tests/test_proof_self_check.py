"""u164-fix F1a-product (lead 32, 06.12): `proof.self_check` grabs each pose once the page holds it (two grabs in a
row agree, and the test pose is away from pose 0), at most `SETTLE_MAX_S` per pose, when the first look (each pose
grabbed once, 3 frames after it was set, no fixed 0.2 s) misses. CI 06.12 (hosted Windows, software GPU) found the DeoVR hook and measured the 5 degree test pose outside 15 %.

A stand-in page: its drawn yaw follows the set yaw after `lag` s, over `ramp` s; the stand-in grabber returns the
band of a fixed texture shifted by f*tan(drawn yaw), so `shift_1d` measures what the page drew.
"""
import math
import random
import threading
import time

import pytest

from web360 import proof

W = 1258
HFOV = 90.0
F = proof.focal_px(W, HFOV)
C0 = 1200
random.seed(164)
TEX, _v = [], 0.0
for _ in range(C0 * 2 + W):
    _v = 0.9 * _v + random.gauss(0, 1)
    TEX.append(_v)


class Page:
    """`setter` sets the asked yaw; `drawn()` is what the page shows; `evaluate` (wait_frames) takes 3 frames."""

    def __init__(self, lag=0.0, ramp=0.0, draws=True):
        self.lag, self.ramp, self.draws = lag, ramp, draws
        self.set_at, self.frm, self.to = time.monotonic(), 0.0, 0.0
        self.calls, self.frames = [], 0

    def setter(self, y, p, r):
        self.frm, self.to, self.set_at = self.drawn(), y, time.monotonic()
        self.calls.append((y, p, r))

    def drawn(self):
        if not self.draws:
            return 0.0
        t = time.monotonic() - self.set_at - self.lag
        ramp = self.ramp * abs(self.to - self.frm) / 5.0       # a constant turn speed: `ramp` s per 5 degrees
        if t < 0:
            return self.frm
        if ramp <= 0 or t >= ramp:
            return self.to
        return self.frm + (self.to - self.frm) * t / ramp

    def evaluate(self, *a, **k):
        self.frames += 1
        time.sleep(0.05)


class Grab:
    def __init__(self, page):
        self.page, self.n = page, 0

    def focal(self, hfov_deg):
        return proof.focal_px(W, hfov_deg)

    def grab(self, axes='xy'):
        self.n += 1
        c = C0 - int(round(F * math.tan(math.radians(self.page.drawn()))))
        return {ax: TEX[c:c + W] for ax in axes}


def run(page):
    t0 = time.monotonic()
    m = proof.self_check(page, page.setter, Grab(page), HFOV)
    return m, time.monotonic() - t0


@pytest.mark.parametrize('lag,ramp', [(0.6, 0.0), (0.0, 0.8), (0.3, 0.6)],
                         ids=['draws-late', 'eases-in', 'late-and-eases'])
def test_a_slow_page_is_waited_for(lag, ramp):
    page = Page(lag=lag, ramp=ramp)
    m, took = run(page)
    assert m['ok'], m
    assert abs(m['meas_deg'] - 5.0) < 0.1, m
    assert m['wait']['looks'] == 2 and not abs(m['wait']['first_meas_deg'] - 5.0) < 0.75, m['wait']
    assert m['wait']['pose']['settled'] and m['wait']['pose']['ms'] >= (lag + ramp) * 1000 - 60, m
    assert took < 2 * proof.SETTLE_MAX_S
    assert page.calls[-1] == (0.0, 0.0, 0.0)


def test_a_page_that_draws_at_once_costs_one_grab_per_pose_and_no_fixed_wait(monkeypatch):
    sleeps = []
    real_sleep = time.sleep
    me = threading.current_thread()          # proof.time is the process-wide time module: other tests' threads
    monkeypatch.setattr(proof.time, 'sleep',  # still sleeping under load must not count (gates 52c6b97, 017135e)
                        lambda s: (sleeps.append(s) if threading.current_thread() is me else None, real_sleep(s)))
    page = Page()
    g = Grab(page)
    m = proof.self_check(page, page.setter, g, HFOV)
    assert m['ok'] and abs(m['meas_deg'] - 5.0) < 0.1, m
    assert g.n == 2 and page.frames == 2, (g.n, page.frames)      # one grab per pose, 3 frames before each
    assert sleeps == [0.05] * 2, sleeps                            # only the stand-in's frames: no fixed settle
    assert m['wait'] == {'looks': 1}, m['wait']
    assert page.calls == [(0.0, 0.0, 0.0), (5.0, 0.0, 0.0), (0.0, 0.0, 0.0)]


def test_a_page_that_never_turns_fails_within_the_bound():
    page = Page(draws=False)
    m, took = run(page)
    assert not m['ok'] and abs(m['meas_deg']) < 0.1, m
    assert m['wait']['pose']['settled'] is False and m['wait']['base']['settled'] is True, m['wait']
    assert proof.SETTLE_MAX_S <= took < proof.SETTLE_MAX_S + 1.5, took
    assert page.calls[-1] == (0.0, 0.0, 0.0)


def test_the_bound_is_three_seconds():
    assert proof.SETTLE_MAX_S == 3.0
