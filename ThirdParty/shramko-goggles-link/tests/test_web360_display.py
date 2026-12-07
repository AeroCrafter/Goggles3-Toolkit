"""Lane t3-a stage L5: the streamed monitor runs 1920x1080 at 60 Hz or more for a `--web360` session, the owner's
mode always comes back (web360/display.py, eyepiece_pc wiring).

Every Windows call goes to a fake user32 / kernel32: no test changes the real display mode (the real backend also
refuses to change a mode inside pytest). No browser, no adb, no USB, no goggles.
"""
import json
import os
from types import SimpleNamespace

import pytest

import eyepiece_pc as ep_pc
from web360 import display as d

D1, D2 = '\\\\.\\DISPLAY1', '\\\\.\\DISPLAY2'

# this PC (read-only EnumDisplaySettingsW, 2026-12-04): 3840x2160 at 30 Hz; 60 Hz only at 2560x1440 and
# 1920x1080/1200/1440; nothing above 60
THIS_PC = [(1280, 720, 60), (1600, 900, 60), (1920, 1080, 30), (1920, 1080, 50), (1920, 1080, 60),
           (1920, 1200, 60), (1920, 1440, 60), (2560, 1440, 30), (2560, 1440, 60), (3840, 2160, 24),
           (3840, 2160, 30)]
UHD_60 = [(1920, 1080, 60), (1920, 1080, 120), (1920, 1080, 144), (2560, 1440, 144), (3840, 2160, 60)]
QHD_144 = [(1920, 1080, 60), (1920, 1080, 144), (2560, 1440, 60), (2560, 1440, 144)]
FHD_60 = [(1280, 720, 60), (1920, 1080, 50), (1920, 1080, 60)]


class FakeUser32:
    """Monitors: name -> current mode, offered modes, registry mode. `refuse` / `lands_on` model Windows' answer."""

    def __init__(self, **mons):
        self.mon = {n: dict(cur=m[0], modes=list(m[1]), registry=m[0]) for n, m in mons.items()}
        self.calls = []
        self.refuse = None
        self.lands_on = None
        self.on_set = None

    def EnumDisplaySettingsW(self, name, i, ref):
        mon = self.mon.get(name)
        if mon is None:
            return 0
        if i == d.ENUM_CURRENT:
            m = mon['cur']
        elif i < len(mon['modes']):
            m = mon['modes'][i]
        else:
            return 0
        dm = ref._obj
        dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = m
        dm.dmBitsPerPel = 32
        return 1

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        mon = self.mon[name]
        if ref is None:
            self.calls.append((name, 'registry', flags))
            mon['cur'] = mon['registry']
            return 0
        dm = ref._obj
        want = (dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency)
        self.calls.append((name, want, flags))
        if self.on_set:
            self.on_set(want)
        if self.refuse is not None:
            return self.refuse
        mon['cur'] = self.lands_on or want
        return 0


class FakeKernel32:
    def __init__(self):
        self.handlers = []

    def SetConsoleCtrlHandler(self, handler, add):
        self.handlers.append(handler)
        return 1


@pytest.fixture
def state(tmp_path, monkeypatch):
    path = str(tmp_path / 'web360-display.json')
    monkeypatch.setattr(ep_pc, 'DISPLAY_STATE_PATH', path)
    monkeypatch.setattr(ep_pc, '_DISPLAY_STARTUP', [])
    return path


def _modes(user32, name):
    return d.Win32Display(user32).modes(name)


def _pick(cur, modes):
    u = FakeUser32(**{'m': (cur, modes)})
    b = d.Win32Display(u)
    m = d.choose(b.current('m'), b.modes('m'))
    return m and m[:3]


# ---- the choice (lead chat 20, decisions 1-2) --------------------------------------------------------------------

@pytest.mark.parametrize('cur, modes, want', [
    ((3840, 2160, 30), THIS_PC, (1920, 1080, 60)),          # this PC
    ((3840, 2160, 60), UHD_60, (1920, 1080, 144)),          # 4K 60 Hz: larger than 1440p -> 1080p at its best rate
    ((2560, 1440, 144), QHD_144, (1920, 1080, 144)),        # 1440p 144 Hz: 1080p at its best rate (u164-smooth S4)
    ((1920, 1080, 60), FHD_60, None),                       # 1080p 60 Hz: stays
    ((2560, 1440, 30), [(1920, 1080, 30), (1920, 1200, 60), (2560, 1440, 60)], (1920, 1200, 60)),  # no 1080p60
    ((3840, 2160, 30), [(1920, 1080, 30), (3840, 2160, 30)], None),   # nothing at 60 Hz: no switch
], ids=['this-pc', '4k60', '1440p144-to-1080p', '1080p60', 'smallest-at-least-1080p', 'none-offered'])
def test_choice(cur, modes, want):
    assert _pick(cur, modes + [cur]) == want


def test_interlaced_modes_are_not_offered():
    class Inter(FakeUser32):
        def EnumDisplaySettingsW(self, name, i, ref):
            r = super().EnumDisplaySettingsW(name, i, ref)
            if r and i == 0:
                ref._obj.dmDisplayFlags = d.DM_INTERLACED
            return r
    u = Inter(m=((3840, 2160, 30), [(1920, 1080, 60), (2560, 1440, 60)]))
    assert [m[:3] for m in d.Win32Display(u).modes('m')] == [(2560, 1440, 60)]


# ---- options -----------------------------------------------------------------------------------------------------

def test_option_default_auto_keep_and_refusal(monkeypatch, capsys):
    import web360.browser
    monkeypatch.setattr(web360.browser, 'find_browser', lambda: 'C:/fake/chrome.exe')
    assert ep_pc.parse_args(['--web360']).web360_display == 'auto'
    assert ep_pc.parse_args(['--web360', '--web360-display=keep']).web360_display == 'keep'
    with pytest.raises(SystemExit):
        ep_pc.parse_args(['--web360', '--web360-display=always'])


# ---- the switch inside the sender --------------------------------------------------------------------------------

def _args(name=D1, **k):
    a = SimpleNamespace(web360='deovr', web360_display='auto', display=ep_pc.DdaOutput(0, name=name),
                        display_kernel32=FakeKernel32())
    for key, v in k.items():
        setattr(a, key, v)
    return a


def test_two_monitors_only_the_streamed_one_switches_and_comes_back(monkeypatch, state):
    u = FakeUser32(**{D1: ((2560, 1440, 144), QHD_144), D2: ((3840, 2160, 30), THIS_PC)})
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    a = _args(D2)
    assert ep_pc.web360_display_switch(a, lines.append) is True
    assert u.mon[D2]['cur'] == (1920, 1080, 60) and u.mon[D1]['cur'] == (2560, 1440, 144)
    assert u.calls == [(D2, (1920, 1080, 60), d.CDS_FULLSCREEN)]          # temporary flavour, never the registry
    assert 'goes from 3840x2160 at 30 Hz to 1920x1080 at 60 Hz' in lines[0] and '--web360-display keep' in lines[0]
    ep_pc.web360_stop(a)
    ep_pc.web360_stop(a)
    assert u.mon[D2]['cur'] == (3840, 2160, 30) and u.calls[1:] == [(D2, 'registry', 0)]
    assert len(lines) == 2 and 'back at 3840x2160 at 30 Hz' in lines[1]
    assert not os.path.exists(state)


def test_keep_and_fast_monitors_make_no_call(monkeypatch, state):
    u = FakeUser32(**{D1: ((3840, 2160, 30), THIS_PC), D2: ((1920, 1080, 60), FHD_60)})
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    assert ep_pc.web360_display_switch(_args(D1, web360_display='keep')) is False
    assert ep_pc.web360_display_switch(_args(D1, web360=None)) is False
    lines = []
    assert ep_pc.web360_display_switch(_args(D2), lines.append) is False
    assert u.calls == [] and lines == []


def test_nothing_at_60_hz_one_line_no_call(monkeypatch, state):
    u = FakeUser32(**{D1: ((3840, 2160, 30), [(1920, 1080, 30), (3840, 2160, 30)])})
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    assert ep_pc.web360_display_switch(_args(), lines.append) is False
    assert u.calls == [] and len(lines) == 1 and 'the mode stays' in lines[0]


def test_state_file_is_written_before_the_switch(monkeypatch, state):
    u = FakeUser32(**{D1: ((3840, 2160, 30), THIS_PC)})
    seen = []
    u.on_set = lambda want: seen.append(json.load(open(state, encoding='utf-8')))
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    a = _args()
    ep_pc.web360_display_switch(a, lambda line: None)
    st = seen[0]
    assert (st['monitor'], st['before'][:3], st['set'][:3], st['pid']) == (D1, [3840, 2160, 30], [1920, 1080, 60],
                                                                           os.getpid())
    assert st['time'] > 0
    ep_pc.web360_stop(a)


def test_refused_switch_keeps_the_mode_and_drops_the_note(monkeypatch, state):
    u = FakeUser32(**{D1: ((3840, 2160, 30), THIS_PC)})
    u.refuse = -2
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    a = _args()
    assert ep_pc.web360_display_switch(a, lines.append) is False
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and not os.path.exists(state)
    assert 'did not switch' in lines[-1] and '-2' in lines[-1]
    ep_pc.web360_stop(a)
    assert len(u.calls) == 1


def test_switch_that_lands_elsewhere_is_put_back_at_once(monkeypatch, state):
    u = FakeUser32(**{D1: ((3840, 2160, 30), THIS_PC)})
    u.lands_on = (1920, 1080, 50)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    a = _args()
    assert ep_pc.web360_display_switch(a, lines.append) is False
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and u.calls[-1] == (D1, 'registry', 0)
    assert 'put back' in lines[-1] and not os.path.exists(state)
    n = len(u.calls)
    ep_pc.web360_stop(a)
    assert len(u.calls) == n


@pytest.mark.skipif(os.name != 'nt', reason='Windows console control handler (SetConsoleCtrlHandler)')
def test_restore_exactly_once_from_every_belt(monkeypatch, state):
    u = FakeUser32(**{D1: ((3840, 2160, 30), THIS_PC)})
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    a = _args()
    ep_pc.web360_display_switch(a, lambda line: None)
    hold = a.web360_display_hold
    k = a.display_kernel32
    assert len(k.handlers) == 1
    assert k.handlers[0](0) == 0 and u.mon[D1]['cur'] == (1920, 1080, 60)   # Ctrl+C: Python's KeyboardInterrupt
    assert k.handlers[0](d.CTRL_CLOSE_EVENT) == 0                           # console closed: restored here
    hold.console_thread.join(5)                                             # on its own thread (review B r1 S1)
    hold.restore()                                                          # atexit
    ep_pc.web360_stop(a)                                                    # the finally
    assert [c for c in u.calls if c[1] == 'registry'] == [(D1, 'registry', 0)]
    assert hold.restores == 1 and u.mon[D1]['cur'] == (3840, 2160, 30)


def test_mode_set_by_somebody_else_is_left_alone(monkeypatch, state):
    u = FakeUser32(**{D1: ((3840, 2160, 30), THIS_PC)})
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    a = _args()
    lines = []
    ep_pc.web360_display_switch(a, lines.append)
    u.mon[D1]['cur'] = (2560, 1440, 60)                  # a game or the owner
    ep_pc.web360_stop(a)
    assert u.mon[D1]['cur'] == (2560, 1440, 60) and len(u.calls) == 1
    assert 'left as it is' in lines[-1] and not os.path.exists(state)


def test_registry_mode_other_than_before_gets_the_mode_before(monkeypatch, state):
    u = FakeUser32(**{D1: ((3840, 2160, 30), THIS_PC)})
    u.mon[D1]['registry'] = (2560, 1440, 60)             # the owner's mode was itself a temporary one
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    a = _args()
    ep_pc.web360_display_switch(a, lambda line: None)
    ep_pc.web360_stop(a)
    assert u.mon[D1]['cur'] == (3840, 2160, 30)


# ---- order in the sender's start and every exit of run() --------------------------------------------------------

def _wire(monkeypatch, u, end):
    """Real `run`/`_run` up to the probes; `working_pipelines` records the mode it sees, then ends with `end`."""
    seen = dict(resolve=0, probe_mode=None)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    monkeypatch.setattr(ep_pc, 'find_ffmpeg', lambda f: 'ffmpeg')
    monkeypatch.setattr(ep_pc, '_analysis', lambda log=print: {'monitors': [], 'n': u.mon[D1]['cur']})

    def resolve(args, log=print, analysis=None):
        seen['resolve'] += 1
        seen.setdefault('analyses', []).append(analysis['n'])
        return ep_pc.DdaOutput(0, name=D1)
    monkeypatch.setattr(ep_pc, 'resolve_monitor', resolve)
    monkeypatch.setattr(ep_pc, 'web360_monitor_rect', lambda args, analysis: analysis['n'])

    def probes(*a, **k):
        seen['probe_mode'] = u.mon[D1]['cur']
        if end is not None:
            raise end
        return []
    monkeypatch.setattr(ep_pc, 'working_pipelines', probes)
    return seen


@pytest.mark.parametrize('end', [ep_pc.StreamError('x'), KeyboardInterrupt(), RuntimeError('bug'), SystemExit(2)],
                         ids=['stream-error', 'ctrl-c', 'exception', 'system-exit'])
def test_switch_before_the_probes_and_restore_on_every_end(monkeypatch, state, end):
    import web360.browser
    monkeypatch.setattr(web360.browser, 'find_browser', lambda: 'C:/fake/chrome.exe')
    u = FakeUser32(**{D1: ((3840, 2160, 30), THIS_PC)})
    seen = _wire(monkeypatch, u, end)
    args = ep_pc.parse_args(['--web360', '--quiet'])
    args.display_kernel32 = FakeKernel32()
    with pytest.raises(type(end)):
        ep_pc.run(args, log=lambda line: None)
    assert seen['probe_mode'] == (1920, 1080, 60)
    assert seen['resolve'] == 2 and seen['analyses'] == [(3840, 2160, 30), (1920, 1080, 60)]
    assert args.web360_monitor == (1920, 1080, 60)       # the browser's rectangle read after the switch
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and args.web360_display_hold.restores == 1


def test_lost_connection_keeps_the_mode_reconnect_switches_no_second_time(monkeypatch, state):
    import web360.browser
    monkeypatch.setattr(web360.browser, 'find_browser', lambda: 'C:/fake/chrome.exe')
    u = FakeUser32(**{D1: ((3840, 2160, 30), THIS_PC)})
    _wire(monkeypatch, u, ep_pc.GogglesLost('closed'))
    args = ep_pc.parse_args(['--web360', '--quiet'])
    args.display_kernel32 = FakeKernel32()
    for _ in range(2):
        with pytest.raises(ep_pc.GogglesLost):
            ep_pc.run(args, log=lambda line: None)
        assert u.mon[D1]['cur'] == (1920, 1080, 60)
    assert len(u.calls) == 1
    ep_pc.web360_stop(args)                               # the launcher's finally
    assert u.mon[D1]['cur'] == (3840, 2160, 30)


# ---- the note left by a killed session ---------------------------------------------------------------------------

def _note(path, cur_set=(1920, 1080, 60), pid=999999):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(dict(monitor=D1, before=[3840, 2160, 30, 32], set=list(cur_set) + [32], time=1.0, pid=pid), f)


def test_any_start_puts_a_killed_sessions_mode_back(monkeypatch, state):
    u = FakeUser32(**{D1: ((1920, 1080, 60), THIS_PC)})
    u.mon[D1]['registry'] = (3840, 2160, 30)
    _note(state)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    monkeypatch.setattr(d, 'pid_alive', lambda pid, kernel32=None: False)
    monkeypatch.setattr(ep_pc, '_run', lambda args, log=print: dict(sent=0, shown=0, sessions=0))
    lines = []
    ep_pc.run(ep_pc.parse_args(['--quiet']), log=lines.append)     # not a web360 run
    ep_pc.run(ep_pc.parse_args(['--quiet']), log=lines.append)     # once per process
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and u.calls == [(D1, 'registry', 0)]
    assert len(lines) == 1 and 'did not end normally' in lines[0] and not os.path.exists(state)


def test_note_with_a_foreign_mode_is_dropped_untouched(state):
    u = FakeUser32(**{D1: ((2560, 1440, 60), THIS_PC)})
    _note(state)
    lines = []
    assert d.restore_stale(d.Win32Display(u), state, say=lines.append, alive=lambda pid: False) is False
    assert u.calls == [] and lines == [] and not os.path.exists(state)


def test_note_of_a_running_session_is_kept(state):
    u = FakeUser32(**{D1: ((1920, 1080, 60), THIS_PC)})
    _note(state)
    assert d.restore_stale(d.Win32Display(u), state, say=print, alive=lambda pid: True) is False
    assert u.calls == [] and os.path.exists(state)


def test_broken_note_is_dropped(state):
    with open(state, 'w', encoding='utf-8') as f:
        f.write('{not json')
    u = FakeUser32(**{D1: ((1920, 1080, 60), THIS_PC)})
    assert d.restore_stale(d.Win32Display(u), state, say=print, alive=lambda pid: False) is False
    assert u.calls == [] and not os.path.exists(state)


# ---- a later mode change restarts the capture exactly once ------------------------------------------------------

def test_mode_watch_fires_once_per_change():
    t = [0.0]
    mode = [(1920, 1080, 60)]
    w = d.ModeWatch(lambda: mode[0], period=1.0, clock=lambda: t[0])
    fired = []
    for step in range(10):
        t[0] = step * 0.5
        if step == 4:
            mode[0] = (3840, 2160, 30)
        fired.append(w.changed())
    assert fired.count(True) == 1
    assert d.ModeWatch(lambda: mode[0], clock=lambda: 99.0).changed() is False   # the next session's watch


def test_real_backend_refuses_to_switch_inside_tests():
    if os.name != 'nt':
        pytest.skip('Windows only')
    with pytest.raises(RuntimeError):
        d.Win32Display().set(D1, d.Mode(1920, 1080, 60, 32))
