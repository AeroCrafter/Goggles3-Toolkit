"""Review 27, lane u161-ux S1: goggles-safety adversary (C:/dev/ggl-wt/review-27/ux/s1-adv/test_s1_adversary.py,
copied by u161-ux; only the root path is now this repository). Each test failed on u161-ux 2667416 and names one
finding of the S1 review (M1, M2, m3, m4). No device is opened: synthetic USB list, fake session or the real
gui/stream.Session with a fake core, a recording browser opener.
"""
import os
import sys
import threading

LANE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for sub in ('', 'tests', 'orchestrator', 'eyepiece-pc'):
    p = os.path.join(LANE, sub) if sub else LANE
    if p not in sys.path:
        sys.path.insert(0, p)

import winpnp  # noqa: E402
from gui import stream  # noqa: E402
from gui.goggles import GogglesApi  # noqa: E402
from test_gui_goggles import G3_BUS, Bus, FakeSession, integra_nodes, make_api, two_devices  # noqa: E402

G2_BUS = 'DJI Goggles 2-6F5E4D'
PICTURE = {'state': 'picture', 'kind': 'picture', 'text': 'Showing your screen'}
BRIDGE_PICTURE = {'state': 'picture', 'kind': 'bridge', 'text': 'Showing your screen'}


# -- M1: the risk-box consent never reaches the bridge -------------------------------------------------------------
def test_m1_goggles2_consent_is_passed_to_the_bridge():
    """A Goggles 2 that enumerates as e3t-<serial> is taken for an Integra (no box). The lead's answer (a1a1221) is the
    bridge refusing ZV900 unless the session carries the risk-box consent; a ticked Goggles 2 start and an unticked
    Integra start must hand the launcher different options, so the bridge can tell them apart."""
    g2, s2 = make_api(integra_nodes(bus=G2_BUS))
    assert g2.start_bridge(True)['ok']
    it, si = make_api(integra_nodes())
    assert it.start_bridge(False)['ok']
    assert s2.calls[0][1] != si.calls[0][1], (s2.calls, si.calls)


# -- M2: the own-video button still takes an Integra to the Goggles 3 360 session -----------------------------------
def test_m2_play360_on_an_integra_never_runs_the_goggles3_360_session():
    api, s = make_api(integra_nodes())
    api.play360('C:/v.mp4')
    assert not [c for c in s.calls if c[0] == 'play360'], s.calls


# -- m3: an Integra stream with a Goggles 3 also on USB (nothing chosen): the 360 click is refused ------------------
def test_m3_integra_stream_with_a_goggles3_on_usb_opens_the_site():
    opened = []
    api, s = make_api(two_devices(), session=FakeSession(busy=True), count=lambda v: None,
                      opener=lambda u: opened.append(u) or True)
    api._bus.emit('status', BRIDGE_PICTURE)        # the Goggles screen started the only bridge row without a choice
    r = api.watch_web360('deovr', None)
    assert not [c for c in s.calls if c[0] == 'web360'], (s.calls, r)     # the real Session answers 'busy' here
    assert opened, r


# -- m4: a Stop pressed while the 360 click reads the USB list is overridden by the 360 start -----------------------
class Core:
    def __init__(self):
        self.runs, self.cur = [], None

    def run(self, options, events):
        self.runs.append(list(options))
        ev = self.cur = threading.Event()
        events.checks_passed()
        ev.wait(10)
        return 0, ''

    def begin_stop(self):
        pass

    def request_stop(self):
        if self.cur is not None:
            self.cur.set()

    def interrupt(self, th):
        self.request_stop()

    def stop_once(self):
        pass

    def web360_stop(self):
        pass


def test_m4_a_stop_pressed_during_the_360_click_wins():
    core, bus = Core(), Bus()
    session = stream.Session(core, emit=bus.emit, join_s=2.0, start_wait_s=1.0)
    nodes, armed = two_devices(), []

    def pnp():
        if armed:
            armed.clear()
            session.clean_stop('button')           # the person pressed Stop while the click's USB read ran
        return winpnp.dji_devices(nodes)

    api = GogglesApi(session, bus.emit, pnp=pnp, count=lambda v: None, opener=lambda u: True, flat_wait_s=0.3)
    api.select(G3_BUS)
    assert session.run_session('picture', ['--goggles', G3_BUS])['ok']
    bus.emit('status', PICTURE)
    armed.append(1)
    try:
        api.watch_web360('deovr', None)
        assert len(core.runs) == 1, core.runs      # the last press was Stop: nothing starts after it
    finally:
        session.clean_stop('test')
        session.wait_ended()
