"""Lane t3-a stage L3: the head pose ahead by the measured delay (web360/predict.py, session wiring).

Pure Python, no browser, no goggles. Poses at 100 Hz on the goggles' clock (t_dev_us), noise +-0.05 deg uniform
(the IMU level of the brief). Each quality rule of the plan's section L3 is one test.
"""
import math
import random
import types

import pytest

from web360 import predict as wp
from web360 import session

DT_US = 10000


def _wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def _feed(ha, path, noise=0.05, seed=5, h=80.0):
    """path: [(yaw, pitch)] true poses; -> [(true yaw, true pitch, out yaw, out pitch)] with out = last + lead."""
    rnd = random.Random(seed)
    out = []
    for i, (y, p) in enumerate(path):
        ha.push(i * DT_US, _wrap(y + rnd.uniform(-noise, noise)), p + rnd.uniform(-noise, noise), 0.0)
        r = ha.predict(h)
        out.append((y, p, r[0], r[1], ha._last[0], ha._last[1]))
    return out


def test_rest_noise_is_not_amplified():
    ha = wp.HeadAhead()
    res = _feed(ha, [(10.0, 5.0)] * 1000, h=80.0)
    worst = max(max(abs(_wrap(oy - ly)), abs(op - lp)) for _, _, oy, op, ly, lp in res)
    assert worst <= 0.01, 'prediction added %.4f deg at rest' % worst


@pytest.mark.parametrize('h', [40.0, 60.0, 80.0])
def test_ramp_leads_by_the_horizon(h):
    ha = wp.HeadAhead()
    res = _feed(ha, [(100.0 * i / 100.0, 0.0) for i in range(300)], h=h)
    want = 100.0 * h / 1000.0
    leads = [_wrap(oy - ly) for _, _, oy, _, ly, _ in res[50:]]
    mean = sum(leads) / len(leads)
    inside = sum(1 for x in leads if abs(x - want) <= 0.1 * want) / len(leads)
    # the mean within 10 %; single samples: the IMU noise sometimes reads as a deceleration (98 % inside here)
    assert abs(mean - want) <= 0.1 * want and inside >= 0.95, 'lead mean %.2f, %.0f %% inside, want %.2f' % (
        mean, 100 * inside, want)


@pytest.mark.parametrize('dec_ms', [200.0, 300.0])
def test_stop_overshoots_at_most_2_deg_and_settles(dec_ms):
    """100 deg/s, then a smooth stop (cosine speed profile, peak deceleration 785 deg/s^2 at 200 ms)."""
    for seed in range(5):
        path, x, t_stop = [], 0.0, None
        for i in range(250):
            t = i / 100.0
            if t < 1.0:
                v = 100.0
            elif t < 1.0 + dec_ms / 1000.0:
                v = 50.0 * (1.0 + math.cos(math.pi * (t - 1.0) / (dec_ms / 1000.0)))
            else:
                v = 0.0
                t_stop = t_stop if t_stop is not None else i
            x += v / 100.0
            path.append((x, 0.0))
        res = _feed(wp.HeadAhead(), path, seed=seed, h=80.0)
        over = max(oy - x for _, _, oy, _, _, _ in res)
        assert over <= 2.0, 'seed %d: overshoot %.2f deg' % (seed, over)
        late = [i for i, r in enumerate(res) if i >= t_stop and abs(r[2] - x) > 0.2]
        settle_ms = (late[-1] - t_stop + 1) * 10 if late else 0
        assert settle_ms <= 100, 'seed %d: settled after %d ms' % (seed, settle_ms)


def test_soft_band_has_no_jump_at_the_crossing():
    """Speed rises slowly 0 -> 30 deg/s (30 deg/s^2): the lead changes at most 0.1 deg per sample."""
    path, x = [], 0.0
    for i in range(150):
        x += 30.0 * (i / 100.0) / 100.0
        path.append((x, 0.0))
    res = _feed(wp.HeadAhead(), path, noise=0.0, h=80.0)
    leads = [oy - ly for _, _, oy, _, ly, _ in res]
    step = max(abs(b - a) for a, b in zip(leads, leads[1:]))
    assert step <= 0.1, 'lead moved %.3f deg in one sample' % step
    assert leads[-1] > 1.5        # and it does predict above the band


def test_gap_and_first_poses_go_raw():
    ha = wp.HeadAhead()
    for i in range(30):
        ha.push(i * DT_US, 100.0 * i / 100.0, 0.0, 0.0)
    assert ha.lead(80)[0] > 7.0
    # the goggles were lost for 300 ms, then the head came back somewhere else
    ha.push(29 * DT_US + 300000, 50.0, 0.0, 0.0)
    assert ha.lead(80) == (0.0, 0.0) and ha.predict(80)[0] == 50.0
    ha.push(29 * DT_US + 310000, 50.0, 0.0, 0.0)
    assert ha.lead(80) == (0.0, 0.0)            # first poses after the hole: raw
    ha2 = wp.HeadAhead()
    assert ha2.predict(80) is None
    ha2.push(0, 1.0, 2.0, 3.0)
    assert ha2.predict(80) == (1.0, 2.0, 3.0)


def test_stale_pose_on_the_pc_goes_raw_and_off_is_raw():
    pr = wp.Predict('auto', say=lambda s: None)
    out = None
    for i in range(20):
        out = pr.pose(i * 1.0, 0.0, 0.0, i * DT_US, age_ms=1.0)
    assert out[0] - 19.0 > 1.0
    assert pr.pose(20.0, 0.0, 0.0, 20 * DT_US, age_ms=wp.STALE_MS + 1) == (20.0, 0.0, 0.0)
    assert pr.pose(21.0, 0.0, 0.0, None) == (21.0, 0.0, 0.0)        # no goggles time: raw
    zero = wp.Predict(0, say=lambda s: None)
    for i in range(20):
        assert zero.pose(i * 1.0, 0.0, 0.0, i * DT_US) == (i * 1.0, 0.0, 0.0)
    lines = []
    pr = wp.Predict('auto', say=lines.append)
    pr.toggle()
    for i in range(20):
        assert pr.pose(i * 1.0, 0.0, 0.0, i * DT_US) == (i * 1.0, 0.0, 0.0)
    assert lines == ['web360 predict: off (P again: on); the raw pose goes to the site']


def test_wrap_and_pitch_limits():
    ha = wp.HeadAhead()
    res = _feed(ha, [(170.0 + i, 0.0) for i in range(30)], noise=0.0, h=80.0)
    for ty, _, oy, _, ly, _ in res[5:]:
        assert -180.0 <= oy < 180.0
        assert abs(_wrap(oy - (ty + 8.0))) < 1.0, (ty, oy)
    ha = wp.HeadAhead()
    res = _feed(ha, [(0.0, min(89.5, 60.0 + i)) for i in range(40)], noise=0.0, h=80.0)
    assert max(r[3] for r in res) <= 90.0


def test_roll_is_left_raw():
    ha = wp.HeadAhead()
    for i in range(30):
        ha.push(i * DT_US, 0.0, 0.0, 100.0 * i / 100.0)
    assert ha.predict(80)[2] == pytest.approx(29.0)


def test_auto_horizon_parts_cap_and_conservative_default():
    h, parts = wp.auto_horizon(20.0, [], 16.7)       # 51.7 ms: below the cap of 60
    assert h == pytest.approx(20.0 + wp.POSE_TRANSPORT_MS + 16.7 + wp.PANEL_MS) and parts['chain'] == 20.0
    assert wp.auto_horizon(95.1, [], 16.7)[0] == wp.AUTO_CAP_MS == 60.0     # lead decision, chat 20
    assert wp.AUTO_CAP_MS <= wp.CAP_MS
    assert wp.auto_horizon(0.0, ['cap->send'], 0.0)[0] == wp.CONSERVATIVE_MS
    assert wp.parse_ms('auto') == 'auto' and wp.parse_ms('0') == 0.0
    for bad in ('81', '-1', 'fast', 'nan'):
        with pytest.raises(ValueError):
            wp.parse_ms(bad)
    lines = []
    pr = wp.Predict('auto', say=lines.append)
    pr.update(0.0, ['draw'], 0.0)
    pr.update(3.0, ['draw'], 0.0)              # 50 -> 50: no line
    pr.update(25.0, [], 16.7)                  # 56.7 (below the auto cap of 60): a line
    pr.update(27.0, [], 16.7)                  # +2: no line
    assert len(lines) == 2 and 'not measured yet: draw' in lines[0] and '57 ms ahead' in lines[1]


def _session(**kw):
    s = session.Web360Session('deovr', {'pose': None}, say=lambda s: None, **kw)
    sent = []
    s.adapter = types.SimpleNamespace(set=lambda y, p, r, extra='': sent.append((y, p, r)))
    return s, sent


def test_session_sends_ahead_and_p_toggles_raw():
    s, sent = _session()
    assert s.predict.mode == wp.PREDICT_DEFAULT == 'auto'
    for i in range(20):
        s._send((float(i), 0.0, 0.0, {'t_dev_us': i * DT_US}), pt=None)
    site = lambda y: s.pose_map.site(y, 0.0, 0.0)[0]     # noqa: E731
    assert abs(sent[-1][0] - site(19.0)) > 2.0     # 100 deg/s x 50 ms (conservative default) ahead
    assert s._head[0] == 19.0                       # recentre and the status use the raw head
    s._key('predict')
    s._send((20.0, 0.0, 0.0, {'t_dev_us': 20 * DT_US}), pt=None)
    assert sent[-1][0] == site(20.0)
    assert s.lines[-1].startswith('web360 predict: off')
    s0, sent0 = _session(predict_ms=0)
    for i in range(20):
        s0._send((float(i), 0.0, 0.0, {'t_dev_us': i * DT_US}))
    assert [y for y, _, _ in sent0] == [s0.pose_map.site(float(i), 0.0, 0.0)[0] for i in range(20)]


def test_honest_line_once_and_horizon_line():
    s, _ = _session()
    s.lat_chain = lambda: (0.0, ['cap->send'])
    for _ in range(3):
        if session.HONEST_NOTICE and not s._honest_said:
            s._honest_said = True
            s.say(session.HONEST_LINE)
        s._predict_update()
    assert s.lines.count(session.HONEST_LINE) == 1
    assert sum(1 for x in s.lines if x.startswith('web360 predict: head pose 50 ms ahead')) == 1
    assert 'noticeable delay' in session.HONEST_LINE and 'ms' not in session.HONEST_LINE.split('issues')[0]
