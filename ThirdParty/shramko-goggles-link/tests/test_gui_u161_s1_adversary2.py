"""Review 27 round 2, lane u161-ux S1 fix (4e718cd..4ae64cc). Run from the lane:
python -X utf8 -m pytest -q -p no:cacheprovider C:/dev/ggl-wt/review-27/ux/s1-adv2
No device is opened: synthetic USB lists, FakeSession or the real gui/stream.Session with a fake core.
"""
import os
import sys
import threading
import time

# this worktree unless GGL_LANE says otherwise (a fixed other worktree here put its modules ahead of ours)
LANE = os.environ.get('GGL_LANE') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for sub in ('', 'tests', 'orchestrator', 'eyepiece-pc'):
    p = os.path.join(LANE, sub) if sub else LANE
    if p not in sys.path:
        sys.path.insert(0, p)

import winpnp  # noqa: E402
from gui import home, stream  # noqa: E402
from gui.goggles import GogglesApi  # noqa: E402
from test_gui_goggles import (G3_BUS, INTEGRA_BUS, Bus, FakeSession, integra_nodes, make_api,  # noqa: E402
                              stock_mode)

CONSENT = '--goggles2-consent'
G2_BUS = 'DJI Goggles 2-6F5E4D'
INT = integra_nodes()
G2 = integra_nodes('6&CC&0&5', G2_BUS, 'c3')
G3 = stock_mode('753XN9N702FSPF', G3_BUS, 'a1')
SETS = {'int': INT, 'g2': G2, 'g3': G3, 'int+g3': G3 + INT, 'g2+g3': G3 + G2, 'int+g2': INT + G2, 'none': [],
        'unreadable': None}
BRIDGE_BUSES = (INTEGRA_BUS, G2_BUS)
PICTURE = {'state': 'picture', 'kind': 'picture', 'text': 'Showing your screen'}
BRIDGE_PICTURE = {'state': 'picture', 'kind': 'bridge', 'text': 'Showing your screen'}


def _target(opts):
    return opts[opts.index('--goggles') + 1] if '--goggles' in opts else None


def _goggles_calls(name, sel, busy_status, entry):
    nodes = SETS[name]
    api, s = make_api(nodes if nodes is not None else [], session=FakeSession(busy=busy_status is not None),
                      count=lambda v: None)
    if nodes is None:
        def broken():
            raise OSError('SetupAPI failed')
        api._pnp = broken
    if sel:
        api.select(sel)
    if busy_status:
        api._bus.emit('status', busy_status)
    entry(api)
    return s.calls


def test_sweep_consent_only_from_a_ticked_goggles2_or_unknown_and_never_360_on_a_bridge_device(monkeypatch):
    """M1 + M2 as a property over every USB set x choice x session state x window entry (Goggles screen and Home)."""
    bad = []
    entries = {'bridge(True)': lambda a: a.start_bridge(True), 'bridge(False)': lambda a: a.start_bridge(False),
               'web360': lambda a: a.watch_web360('deovr', None), 'play360': lambda a: a.play360('C:/v.mp4')}
    for name, nodes in SETS.items():
        buses = [b for b, n in ((INTEGRA_BUS, INT), (G2_BUS, G2), (G3_BUS, G3)) if nodes and n[0] in nodes]
        for sel in [None] + buses:
            for busy in (None, BRIDGE_PICTURE, PICTURE):
                for ename, entry in entries.items():
                    for kind, opts in _goggles_calls(name, sel, busy, entry):
                        t = _target(opts)
                        where = (name, sel, busy and busy['kind'], ename, kind, opts)
                        if CONSENT in opts and (ename != 'bridge(True)' or t == INTEGRA_BUS
                                                or (t is None and name in ('int', 'int+g3'))):
                            bad.append(('M1',) + where)
                        if kind in ('web360', 'play360') and (busy is BRIDGE_PICTURE or t in BRIDGE_BUSES or (
                                t is None and nodes is not None and G3_BUS not in buses and buses)):
                            bad.append(('M2',) + where)
                monkeypatch.setattr(winpnp, 'list_goggles', lambda bus_name=None, n=nodes or []: n)
                s = FakeSession()
                api = home.HomeApi(s, Bus())
                api.start({'preset': 'fps', 'goggles': sel or ''})
                bad += [('M1 home', name, sel, c) for c in s.calls if CONSENT in c[1]]
    assert not bad, bad[:6]


def test_consent_flag_alone_starts_nothing():
    import shramko_goggles_link as sl
    for argv in (['--goggles2-consent'], ['--gui', '--goggles2-consent'], ['--cli', '--goggles2-consent'],
                 ['--experimental-bridge', '--goggles2-consent=1']):
        assert sl.check_argv(argv) is not None and not sl.window_start(argv), argv


class SlowStopCore:
    """The person's Stop takes a while (the real stop runs request, receiver and selinux steps)."""

    def __init__(self):
        self.runs, self.cur = [], None

    def run(self, options, events):
        self.runs.append(list(options))
        ev = self.cur = threading.Event()
        events.checks_passed()
        ev.wait(10)
        return 0, ''

    def begin_stop(self):
        time.sleep(0.6)

    def request_stop(self):
        if self.cur is not None:
            self.cur.set()

    def interrupt(self, th):
        self.request_stop()

    def stop_once(self):
        pass

    def web360_stop(self):
        pass


def test_r2_a_stop_still_running_when_the_switch_asks_is_followed_by_no_start():
    """The person presses Stop during the click's USB read; the stop is still running when _switch_to_360 calls
    clean_stop. The fix's `st` was read before that Stop (state 'picture'), so the switch joins the person's stop
    as a waiter, gets its clean result (not NOTHING_RUNS) and starts the web360 session after the person's Stop."""
    core, bus = SlowStopCore(), Bus()
    session = stream.Session(core, emit=bus.emit, join_s=2.0, start_wait_s=1.0)
    nodes, armed = G3 + INT, []

    def pnp():
        if armed:
            armed.clear()
            threading.Thread(target=session.clean_stop, args=('button',), daemon=True).start()
            for _ in range(100):
                if session._stop_evt is not None:
                    break
                time.sleep(0.01)
        return winpnp.dji_devices(nodes)

    api = GogglesApi(session, bus.emit, pnp=pnp, count=lambda v: None, opener=lambda u: True, flat_wait_s=0.3)
    api.select(G3_BUS)
    assert session.run_session('picture', ['--goggles', G3_BUS])['ok']
    bus.emit('status', PICTURE)
    armed.append(1)
    try:
        r = api.watch_web360('deovr', None)
        assert len(core.runs) == 1, (core.runs, r)     # the last press was Stop: nothing starts after it
    finally:
        session.clean_stop('test')
        session.wait_ended()
