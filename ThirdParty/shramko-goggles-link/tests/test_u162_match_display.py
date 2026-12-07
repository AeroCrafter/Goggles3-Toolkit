"""Train 1.6.2 lane u162-res stage A: `--match-display` puts the captured monitor at 1920x1080 for a normal stream
(DisplayHold of the 360 mode), the mode comes back on every end, the Goggles 3 sender takes the no-resize chain.

Every Windows call goes to the fake user32 / kernel32 of test_web360_display: no test changes the real display mode.
No adb, no USB, no goggles, no launcher run.
"""
import os
from types import SimpleNamespace

import pytest

import eyepiece_pc as ep_pc
import shramko_goggles_link as sgl
from test_web360_display import D1, D2, FHD_60, THIS_PC, UHD_60, FakeKernel32, FakeUser32, state  # noqa: F401
from web360 import display as d


@pytest.fixture(autouse=True)
def _flags(monkeypatch):
    monkeypatch.setattr(ep_pc, '_MATCH_RUN', [False])
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [False])


def _args(name=D1, **k):
    a = SimpleNamespace(match_display=True, web360=None, display=ep_pc.DdaOutput(0, name=name),
                        display_kernel32=FakeKernel32())
    for key, v in k.items():
        setattr(a, key, v)
    return a


def _fake(monkeypatch, **mons):
    u = FakeUser32(**mons)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    return u


# ---- the choice --------------------------------------------------------------------------------------------------

def _match(cur, modes):
    b = d.Win32Display(FakeUser32(m=(cur, modes + [cur])))
    pick, why = d.choose_match(b.current('m'), b.modes('m'))
    return pick and pick[:3], why


def test_choice_best_1080_refresh_at_60_or_more():
    assert _match((3840, 2160, 30), THIS_PC) == ((1920, 1080, 60), '')
    assert _match((3840, 2160, 60), UHD_60) == ((1920, 1080, 144), '')
    assert _match((2560, 1440, 60), [(2560, 1440, 60), (1920, 1080, 30), (1920, 1200, 60)]) == (None, 'none')
    assert _match((1920, 1080, 60), FHD_60) == (None, 'same')


# ---- the switch and the restores ---------------------------------------------------------------------------------

def test_switch_then_stop_restores_once(monkeypatch, state):  # noqa: F811
    u = _fake(monkeypatch, **{D1: ((3840, 2160, 30), THIS_PC)})
    lines, a = [], _args()
    assert ep_pc.match_display_switch(a, lines.append) is True
    assert a.match_display_ok is True
    assert u.mon[D1]['cur'] == (1920, 1080, 60)
    assert u.calls == [(D1, (1920, 1080, 60), d.CDS_FULLSCREEN)]          # temporary flavour, never the registry
    assert os.path.exists(state) and 'while streaming' in lines[0]
    ep_pc.web360_stop(a)                                                  # Stop
    ep_pc.web360_stop(a)
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and u.calls[1:] == [(D1, 'registry', 0)]
    assert not os.path.exists(state)


def test_exception_in_the_run_restores(monkeypatch, state):  # noqa: F811
    u = _fake(monkeypatch, **{D1: ((3840, 2160, 30), THIS_PC)})
    a = _args(quiet=True)

    def boom(args, log=print):
        ep_pc.match_display_switch(args, log)
        assert u.mon[D1]['cur'] == (1920, 1080, 60)
        raise RuntimeError('capture died')
    monkeypatch.setattr(ep_pc, '_run', boom)
    monkeypatch.setattr(ep_pc, 'web360_prepare', lambda *x, **k: None)
    with pytest.raises(RuntimeError):
        ep_pc.run(a, log=lambda *x: None)
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and not os.path.exists(state)


@pytest.mark.parametrize('exc', [KeyboardInterrupt, SystemExit])
def test_window_close_and_ctrl_c_restore(monkeypatch, state, exc):  # noqa: F811
    u = _fake(monkeypatch, **{D1: ((3840, 2160, 30), THIS_PC)})
    a = _args(quiet=True)

    def stop(args, log=print):
        ep_pc.match_display_switch(args, log)
        raise exc()
    monkeypatch.setattr(ep_pc, '_run', stop)
    monkeypatch.setattr(ep_pc, 'web360_prepare', lambda *x, **k: None)
    with pytest.raises(exc):
        ep_pc.run(a, log=lambda *x: None)
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and not os.path.exists(state)


def test_stale_note_is_restored_at_the_next_start(monkeypatch, state):  # noqa: F811
    u = _fake(monkeypatch, **{D1: ((3840, 2160, 30), THIS_PC)})
    a = _args()
    assert ep_pc.match_display_switch(a, lambda *x: None) is True
    a.web360_display_hold.active = False          # the process was killed hard: nobody restores it
    a.web360_display_hold._release_deadman()
    assert u.mon[D1]['cur'] == (1920, 1080, 60) and os.path.exists(state)
    monkeypatch.setattr(d, 'pid_alive', lambda pid, kernel32=None: False)
    monkeypatch.setattr(ep_pc, '_DISPLAY_STARTUP', [])
    lines = []
    ep_pc.display_startup(lines.append)
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and not os.path.exists(state)
    assert 'did not end normally' in lines[0]


# ---- no switch ---------------------------------------------------------------------------------------------------

def test_flag_off_makes_no_call(monkeypatch, state):  # noqa: F811
    u = _fake(monkeypatch, **{D1: ((3840, 2160, 30), THIS_PC)})
    a = _args(match_display=False)
    assert ep_pc.match_display_switch(a, lambda *x: None) is False
    assert u.calls == [] and not os.path.exists(state) and not hasattr(a, 'web360_display_hold')
    assert ep_pc.parse_args([]).match_display is False
    assert ep_pc.parse_args(['--match-display']).match_display is True


def test_a_1080_monitor_makes_no_call_and_takes_the_native_chain(monkeypatch, state):  # noqa: F811
    u = _fake(monkeypatch, **{D1: ((1920, 1080, 60), FHD_60)})
    lines, a = [], _args()
    assert ep_pc.match_display_switch(a, lines.append) is False
    assert u.calls == [] and a.match_display_ok is True and 'already runs 1920x1080' in lines[0]
    ep_pc.web360_stop(a)
    assert u.calls == []


def test_no_1080_mode_means_no_switch_and_the_old_chain(monkeypatch, state):  # noqa: F811
    u = _fake(monkeypatch, **{D1: ((2560, 1600, 60), [(2560, 1600, 60), (1920, 1200, 60)])})
    lines, a = [], _args()
    assert ep_pc.match_display_switch(a, lines.append) is False
    assert u.calls == [] and a.match_display_ok is False and 'offers no 1920x1080 mode' in lines[0]


def test_with_web360_the_360_rules_win(monkeypatch, state):  # noqa: F811
    u = _fake(monkeypatch, **{D1: ((3840, 2160, 30), THIS_PC)})
    a = _args(web360='deovr')
    assert ep_pc.match_display_switch(a, lambda *x: None) is False
    assert u.calls == []


def test_native_chain_only_when_the_monitor_is_1080(monkeypatch):
    assert ep_pc.native_chain_on() is False
    ep_pc._MATCH_RUN[0] = True
    assert ep_pc.native_chain_on() is True
    monkeypatch.setattr(ep_pc, 'NATIVE_GPU_CHAIN', False)
    assert ep_pc.native_chain_on() is False


# ---- the launcher ------------------------------------------------------------------------------------------------

def test_launcher_passes_the_flag_on():
    assert sgl.check_argv(['--match-display']) is None
    assert sgl.check_argv(['--experimental-bridge', '--match-display']) is None
    assert '--match-display' in sgl.stream_options(['--match-display'])
    assert '--match-display' not in sgl.stream_options([])


def test_the_bridge_path_switches_no_monitor(monkeypatch, state):  # noqa: F811
    import inspect
    u = _fake(monkeypatch, **{D2: ((3840, 2160, 30), THIS_PC)})
    assert not hasattr(sgl, 'bridge_match_display')
    src = inspect.getsource(sgl.bridge_path)
    assert 'match' not in src.lower() and 'DisplayHold' not in src and '.restore(' not in src
    assert u.calls == []
