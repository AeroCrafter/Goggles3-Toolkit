"""Review A r2 "Predictor restart" (lead 21 minors): after a restart of the pose history the lead comes in over
~100 ms of pose time instead of at once. 100 deg/s, 100 Hz, horizon 60 ms: before the fix the first pose ahead
jumped 7.00 deg (raw step 1.0 + the whole 6 deg lead)."""
import pytest

from web360 import predict as wp

DT_US = 10000           # 100 Hz
RATE = 100.0            # deg/s


def _yaw(t_us):
    return RATE * t_us / 1e6


def _largest_step(sent):
    return max(abs(b[0] - a[0]) for a, b in zip(sent, sent[1:]))


def _run(pr, t_from_us, n, t_dev_from_us=None):
    """n poses of a steady turn; t_dev_from_us: the goggles' clock when it differs from the head's time."""
    base = t_from_us if t_dev_from_us is None else t_dev_from_us
    return [pr.pose(_yaw(t_from_us + i * DT_US), 0.0, 5.0, base + i * DT_US, age_ms=1.0) for i in range(n)]


def test_session_start_ramps_the_lead_in():
    pr = wp.Predict(60, say=lambda s: None)
    sent = _run(pr, 0, 40)
    step = _largest_step(sent)
    assert step < 2.0, 'largest step between two sent poses %.2f deg at the session start' % step


@pytest.mark.parametrize('restart', ['gap', 'time back'])
def test_a_restart_of_the_history_ramps_the_lead_in(restart):
    pr = wp.Predict(60, say=lambda s: None)
    _run(pr, 0, 40)
    if restart == 'gap':
        after = _run(pr, 40 * DT_US + 150000, 40)                       # 150 ms hole, the head kept turning
    else:
        after = _run(pr, 40 * DT_US, 40, t_dev_from_us=5 * DT_US)       # goggles restarted: their clock went back
        assert pr.resets == 1
    step = _largest_step(after)
    assert step < 2.0, 'largest step between two sent poses %.2f deg after the restart (%s)' % (step, restart)


def test_after_the_ramp_the_lead_is_todays():
    pr = wp.Predict(60, say=lambda s: None)
    sent = _run(pr, 0, 40)
    for i in range(20, 40):                                              # 200..390 ms: the ramp ended at 130 ms
        assert abs(sent[i][0] - _yaw(i * DT_US) - 6.0) < 1e-6, (i, sent[i][0] - _yaw(i * DT_US))


def test_zero_and_p_off_send_the_raw_pose_and_roll_is_raw():
    zero = wp.Predict(0, say=lambda s: None)
    for i, out in enumerate(_run(zero, 0, 30)):
        assert out == (_yaw(i * DT_US), 0.0, 5.0)
    off = wp.Predict(60, say=lambda s: None)
    off.toggle()
    for i, out in enumerate(_run(off, 0, 30)):
        assert out == (_yaw(i * DT_US), 0.0, 5.0)
    on = wp.Predict(60, say=lambda s: None)
    assert all(out[2] == 5.0 for out in _run(on, 0, 30))
