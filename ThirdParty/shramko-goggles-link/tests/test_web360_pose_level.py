"""u164-pose (lead 32, 06.12): a level head = a level view. R and Shift+R re-zero yaw AND pitch to the current head
(the view's straight ahead); roll stays from level; the session start re-zeros yaw only (the goggles may still lie on
the desk). Real pose samples: G8 of 06.12, goggles lying still, as the goggles reported them and the simulator got
them unchanged (`headLook()` probes in U:/Temp/goggles-video/train-163/*/probes; P2 of
docs/wip/train-164/u164-pose.md)."""
import threading

import pytest

from web360 import session, sites
from test_web360_simpose import _engaged, _event, _send

DESK = (0.0206, -4.5136, -9.9013)       # g8-release/probes/R3-R-before.json (yaw, pitch, roll)
MOVED = (3.63, -3.96, -11.08)           # g8-simpose: the goggles moved by themselves at 02:49:14-02:49:24
WORN = (12.0, -14.0, 1.5)               # a head looking straight ahead through goggles that read 14 deg down


def test_pose_map_r_zeroes_pitch_and_keeps_roll_from_level():
    pm = sites.PoseMap()
    assert pm.site(*DESK)[1] == pytest.approx(-4.5136)                     # before R: pitch from level
    pm.recentre(DESK[0], DESK[1])
    y, p, r = pm.site(*DESK)
    assert y == pytest.approx(0.0) and p == pytest.approx(0.0) and r == pytest.approx(-9.9013)
    assert pm.site(*MOVED) == (pytest.approx(-3.6094), pytest.approx(0.5536), pytest.approx(-11.08))
    assert pm.site(0.0, DESK[1] + 10.0, 0.0)[1] == pytest.approx(10.0)    # head 10 up from there: view 10 up
    assert pm.site(0.0, 90.0, 0.0)[1] == 90.0                              # straight up stays within +-90
    assert pm.site(0.0, -90.0, 0.0)[1] == pytest.approx(-85.4864)
    pm.recentre(50.0)                                                      # start / a new page: yaw only
    assert pm.yaw0 == 50.0 and pm.pitch0 == pytest.approx(-4.5136)
    pm.recentre(0.0, float('nan'))                                         # never a NaN zero
    assert pm.pitch0 == pytest.approx(-4.5136)
    pm.recentre(0.0, -120.0)
    assert pm.pitch0 == -90.0


def test_simulator_r_and_shift_r_make_the_current_head_straight_ahead(monkeypatch):
    assert {session.SIM_KEYS['KeyR'].lstrip('+'), session.SIM_KEYS['Shift+KeyR']} == {'recentre'}
    s, cdp, lines = _engaged(monkeypatch, head=DESK)
    # the start re-zeros yaw only: the desk pose's pitch and roll reach the simulator from level
    assert _event(_send(s, *DESK)) == {'yaw': 0.0, 'pitch': -4.5136, 'roll': -9.9013}
    assert _event(_send(s, *WORN))['pitch'] == -14.0
    s._key('recentre')
    assert _event(_send(s, *WORN)) == {'yaw': 0.0, 'pitch': 0.0, 'roll': 1.5}
    assert _event(_send(s, 22.0, -4.0, 1.5)) == {'yaw': 10.0, 'pitch': 10.0, 'roll': 1.5}   # 10 right, 10 up
    assert 'web360: centre reset (yaw and pitch; head pitch from level -14.0 deg)' in lines


class _Rec:
    """A 360 site's adapter (YouTube, DeoVR direct, DeoVR gyroscope all take `set(site yaw, site pitch, roll)`)."""

    def __init__(self):
        self.got = []

    def set(self, yaw, pitch, roll=0.0, extra=''):
        self.got.append((yaw, pitch, roll))


def test_the_360_sites_get_the_same_recentred_pitch():
    stats = {'pose_event': threading.Event(), 'pose': dict(zip(('yaw', 'pitch', 'roll'), WORN), t_dev_us=1)}
    lines = []
    s = session.Web360Session('https://deovr.com/00ypyv', stats, say=lines.append, status_every=1e9)
    s.predict.pose = lambda y, p, r, *a: (y, p, r)        # raw pose: exact numbers below
    a = _Rec()

    def send(yaw, pitch, roll):
        assert s._send((yaw, pitch, roll, {'t_dev_us': 2}), adapter=a)
        return a.got[-1]

    assert send(*WORN) == (pytest.approx(-12.0), pytest.approx(-14.0), pytest.approx(1.5))     # before R
    s._key('recentre')
    assert send(*WORN) == (pytest.approx(0.0), pytest.approx(0.0), pytest.approx(1.5))
    # head 10 right and 10 up: site yaw -10 (the view turns right), site pitch +10 (the view turns up)
    assert send(22.0, -4.0, 1.5) == (pytest.approx(-10.0), pytest.approx(10.0), pytest.approx(1.5))
    assert lines == ['web360: centre reset (yaw and pitch; head pitch from level -14.0 deg)']
