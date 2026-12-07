"""Pose prediction of the 360 player (pure Python, no goggles)."""
import random

from vr360.pose_predict import PosePredictor
from vr360.view_math import wrap180


def test_constant_rate_predicted_ahead():
    p = PosePredictor()
    for i in range(30):
        p.push(i * 10000, 120.0 * i * 0.01, 0.0, 0.0)
    yaw, pitch, roll = p.predict(50)
    last = 120.0 * 29 * 0.01
    assert abs(yaw - (last + 6.0)) < 1.0
    assert abs(pitch) < 0.01


def test_wrap_has_no_jump():
    p = PosePredictor()
    yaw = 170.0
    for i in range(20):
        p.push(i * 10000, wrap180(yaw), 0.0, 0.0)
        yaw += 1.0  # 100 deg/s through +-180
        out = p.predict(50)
        assert -180.0 <= out[0] < 180.0
        assert abs(wrap180(out[0] - wrap180(yaw - 1.0))) < 8.0, (i, out)
    p2 = PosePredictor()
    for i, y in enumerate([177.0, 179.0, -179.0, -177.0]):
        p2.push(i * 10000, y, 0.0, 0.0)
    assert abs(wrap180(p2.predict(0)[0] - (-177.0))) < 1e-6
    assert abs(wrap180(p2.predict(50)[0] - (-177.0))) < 20.0  # no 358 deg jump


def test_noise_at_rest_does_not_drift():
    rnd = random.Random(7)
    p = PosePredictor()
    worst = 0.0
    for i in range(1000):
        p.push(i * 10000, rnd.uniform(-0.2, 0.2), rnd.uniform(-0.2, 0.2), rnd.uniform(-0.2, 0.2))
        out = p.predict(50)
        last = p._last
        worst = max(worst, max(abs(out[k] - last[k]) for k in range(3)))
    assert worst < 0.5, worst


def test_clamps():
    p = PosePredictor()
    for i in range(10):
        p.push(i * 10000, i * 20.0, 0.0, 0.0)  # 2000 deg/s
    assert max(abs(r) for r in p.rate()) <= 300.0
    out = p.predict(10000)  # horizon clamped to 120 ms
    assert abs(wrap180(out[0] - p._last[0])) <= 300.0 * 0.12 + 1e-6
    q = PosePredictor()
    assert q.predict(50) is None
    for i in range(6):
        q.push(i * 10000, 0.0, 80.0 + i * 3.0, 0.0)
    assert q.predict(120)[1] <= 90.0


def test_gap_restarts_history():
    p = PosePredictor()
    for i in range(10):
        p.push(i * 10000, i * 2.0, 0.0, 0.0)
    p.push(10 * 10000 + 500000, 50.0, 0.0, 0.0)
    assert p.rate() == (0.0, 0.0, 0.0)
    assert p.predict(50)[0] == 50.0
