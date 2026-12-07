"""u161-ux, review 27 of S1: contract C1 (the Goggles 2 risk-box consent from the window to the bridge), M2's refusal
text in the run log, m4's answer, and m5 (the bridge session's first line does not call the Integra experimental).

No goggles, no launcher run: check_argv and main's refusal before the log, bridge_path with every outside call faked
(test_bridge_launcher.path_rig), the window's GogglesApi with a fake session.
"""
import types

import pytest

import bridge_goggles2 as bridge
import shramko_goggles_link as sl
from gui import goggles, home
from test_bridge_launcher import path_rig  # noqa: F401 - the fixture
from test_gui_goggles import G3_BUS, FakeSession, integra_nodes, make_api, two_devices

FLAG, CONSENT = sl.BRIDGE_FLAG, '--goggles2-consent'
G2_BUS = 'DJI Goggles 2-6F5E4D'


# ---- the launcher: the option exists only next to the bridge flag ----------------------------------------------

def test_consent_is_accepted_only_with_the_bridge_flag():
    assert sl.GOGGLES2_CONSENT_FLAG == CONSENT == goggles.CONSENT_FLAG == home.GOGGLES2_CONSENT
    assert sl.check_argv([FLAG, CONSENT]) is None
    assert sl.check_argv([FLAG, '--goggles', 'e3t-AAAA', CONSENT]) is None
    assert sl.check_argv([CONSENT]) == CONSENT
    assert sl.check_argv(['--goggles', G3_BUS, CONSENT]) == CONSENT
    assert CONSENT in sl.usage()


def test_the_console_refuses_the_consent_without_the_bridge_flag(monkeypatch):
    said = []
    monkeypatch.setattr(sl, 'say', lambda text='': said.append(text))

    def no_run(*a, **k):
        raise AssertionError('the run went on past the option check')
    monkeypatch.setattr(sl, 'start_log', no_run)     # never further than the refusal, whatever the code does
    with pytest.raises(SystemExit) as e:
        sl.main([CONSENT], hooks=types.SimpleNamespace())
    assert str(e.value.code) == "unknown option '--goggles2-consent': nothing was started"


def test_bridge_path_hands_the_consent_to_the_bridge(path_rig, monkeypatch):  # noqa: F811
    got = []

    def run_bridge(dev, argv, say, log_only, *, status=None, ffmpeg=None, log_dir=None, pnp=None,
                   remember_device=None, goggles2_consent=False):
        got.append((list(argv), goggles2_consent))
        return {}
    monkeypatch.setattr(bridge, 'run_bridge', run_bridge)
    assert sl.bridge_path([FLAG, CONSENT]) is True
    assert sl.bridge_path([FLAG]) is True
    assert got == [([FLAG, CONSENT], True), ([FLAG], False)]


def test_todays_bridge_still_runs_and_gets_the_consent_in_argv(path_rig, monkeypatch):  # noqa: F811
    got = []

    def run_bridge(dev, argv, say, log_only, *, status=None, ffmpeg=None, log_dir=None, pnp=None,
                   remember_device=None):
        got.append(list(argv))
        return {}
    monkeypatch.setattr(bridge, 'run_bridge', run_bridge)
    assert sl.bridge_path([FLAG, CONSENT]) is True and got == [[FLAG, CONSENT]]
    assert bridge.parse_options([FLAG, CONSENT])['probe'] is False      # a bare flag the bridge skips


# ---- the window: only the ticked Goggles screen start adds it --------------------------------------------------

def test_only_the_ticked_start_on_a_goggles2_or_unnamed_goggles_adds_the_consent():
    g2, s2 = make_api(integra_nodes(bus=G2_BUS))
    assert g2.start_bridge(False)['error']['code'] == 'risk_not_accepted' and s2.calls == []
    g2.start_bridge(True)
    assert s2.calls == [('bridge', [FLAG, CONSENT])]
    it, si = make_api(integra_nodes())
    it.start_bridge(True)                  # the box is hidden for an Integra: a stale tick is not a consent
    it.start_bridge(False)
    it.watch_web360('deovr', None)          # the 360 flat start
    assert si.calls == [('bridge', [FLAG])] * 3
    unknown, su = make_api(None)
    unknown._pnp = lambda: (_ for _ in ()).throw(OSError('SetupDi failed'))
    unknown.start_bridge(True)              # the box was shown (the list cannot say which goggles): consent
    assert su.calls == [('bridge', [FLAG, CONSENT])]
    for opts in (s2.calls[0][1], si.calls[0][1], su.calls[0][1]):
        assert sl.check_argv(opts) is None


def test_home_base_never_carries_the_consent():
    assert home.home_base([FLAG, CONSENT, '--preset', 'fps']) == ['--preset', 'fps']


# ---- M2: the refusal is written to the run log; m4: the answer after a Stop --------------------------------------

def test_m2_refusal_is_calm_and_in_the_run_log(monkeypatch):
    logged = []
    monkeypatch.setattr(sl, 'log_only', lambda text: logged.append(text))
    api, s = make_api(integra_nodes())
    r = api.play360('C:/v.mp4')
    assert r['error']['code'] == 'no_head_tracking' and r['error']['text'] == goggles.PLAY360_FLAT_TEXT
    assert logged == ['360 tab: ' + goggles.PLAY360_FLAT_TEXT] and s.calls == []
    g3, s3 = make_api(two_devices())
    g3.select(G3_BUS)
    g3.play360('C:/v.mp4')
    assert s3.calls == [('play360', ['--play360=C:/v.mp4', '--goggles', G3_BUS])]   # a Goggles 3 still plays


def test_m4_a_session_that_ended_before_the_switch_starts_nothing():
    class Ended(FakeSession):
        def clean_stop(self, reason):
            self.calls.append(('clean_stop', reason))
            return {'ok': True, 'clean': True, 'code': 'nothing_runs', 'text': 'Nothing is running.'}  # = stream's
    api, s = make_api(two_devices(), session=Ended(busy=False), count=lambda v: None)
    api.select(G3_BUS)               # u161-ux S2 r1 (review 28 A3): the choice is made before Start, while idle
    s._busy = True
    api._bus.emit('status', {'state': 'picture', 'kind': 'picture', 'text': ''})
    r = api.watch_web360('deovr', None)
    assert r['ok'] and r['stopped'] is True and r['note'] == goggles.STOPPED_TEXT
    assert [c[0] for c in s.calls] == ['clean_stop']


def test_m4_in_polish_a_360_click_after_the_persons_stop_starts_nothing(monkeypatch):
    """Review 28 R1-1: the real clean_stop answers in the window's language (pl.json); the switch decides by the
    answer's code, so a session the person already stopped is not followed by a web360 start on the goggles."""
    from gui import i18n, stream
    monkeypatch.setattr(stream, '_language', lambda: 'pl')
    real = stream.Session(object(), emit=lambda *a: None)          # no session runs
    said = real.clean_stop('button')
    assert said['text'] == i18n.table('pl')['py.stream.nothing_runs'] != stream.NOTHING_RUNS, said
    assert said['code'] == stream.NOTHING_RUNS_CODE

    class Ended(FakeSession):
        def clean_stop(self, reason):
            self.calls.append(('clean_stop', reason))
            return real.clean_stop(reason)
    api, s = make_api(two_devices(), session=Ended(busy=False), count=lambda v: None)
    api.select(G3_BUS)
    s._busy = True
    api._bus.emit('status', {'state': 'picture', 'kind': 'picture', 'text': ''})
    r = api.watch_web360('deovr', None)
    assert [c[0] for c in s.calls] == ['clean_stop'], s.calls     # a 'web360' here = a start after the Stop
    assert r['ok'] and r['stopped'] is True, r


# ---- m5: the bridge session's first line ---------------------------------------------------------------------

def test_m5_bridge_session_does_not_call_the_integra_experimental(path_rig):  # noqa: F811
    assert sl.bridge_path([FLAG]) is True
    first = path_rig['said'][0]
    assert first == sl.BRIDGE_START_TEXT and 'Integra' in first
    assert not first.lower().startswith('experimental') and '(Goggles 2: experimental)' in first


def test_u164_i3_refusal_with_no_session_reaches_the_last_run_log(monkeypatch, tmp_path):
    """No session runs (LOG['fh'] is None): log_only writes nothing, so the line goes to the end of the last run log
    (sl.LOG['path']), the file a report of the window reads."""
    log = tmp_path / 'run.log'
    log.write_text('Starting\n', encoding='utf-8')
    monkeypatch.setitem(sl.LOG, 'fh', None)
    monkeypatch.setitem(sl.LOG, 'path', log)
    api, s = make_api(integra_nodes())
    r = api.play360('C:/v.mp4')
    assert r['error']['code'] == 'no_head_tracking' and s.calls == []
    assert log.read_text(encoding='utf-8').splitlines()[-1] == '360 tab: ' + goggles.PLAY360_FLAT_TEXT
