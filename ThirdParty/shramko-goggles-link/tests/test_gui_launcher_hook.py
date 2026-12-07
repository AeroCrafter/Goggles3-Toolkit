"""Train GUI lane A stage 2 (lead decisions 1-4, gui-train-plan section 11 item 5).

1. The window runs the launcher's own path as `main(argv, hooks)`: the real `shramko_goggles_link.main()` with
   every goggles / USB / adb step replaced by a fake, through gui.stream's WindowHooks, with no launcher function
   and no sys.argv swapped; the S1 stop (dead-man request, then the launcher's own stop) still runs once.
2. `--cli` allocates a console (ctypes mocked) before anything is printed; no flag = the console start as before.
3. The spec lists gui.host, gui.stream, gui.home in lane A's marked block.
4. Lanes B and C are constructed as `(session, emit)`.
No stream, no USB, no adb, no goggles.
"""
import ctypes
import inspect
import io
import sys
import time
import types
from pathlib import Path

import pytest

import gui
import gui.jsapi as js
import shramko_goggles_link as sl
from gui import host, stream

import deadman  # noqa: E402,I001 - on sys.path once the launcher is imported
import deploy_goggles3  # noqa: E402
import eyepiece_pc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _functions(mod):
    return {k: v for k, v in vars(mod).items() if inspect.isfunction(v)}


# -- 1. the real launcher through the hooks ---------------------------------------------------------------------

class FakeAdb:
    def find_goggles(self):
        return True


@pytest.fixture
def real_launcher(monkeypatch):
    rec = []
    monkeypatch.setattr(sl, 'FB', dict(sl.FB))
    monkeypatch.setattr(deploy_goggles3, 'SESSION', {})
    session_dict = deploy_goggles3.SESSION
    for name in ('start_log', 'show_start_notice', 'feedback_start', 'sampler_start', 'sampler_stop', 'keys_stop',
                 'console_status', 'quick_edit_off', 'update_check_at_start', 'display_check_at_start',
                 'remember_device', 'monitor_option'):
        monkeypatch.setattr(sl, name, lambda *a, **k: None)
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: rec.append(('say', text)))
    monkeypatch.setattr(sl, 'feedback_end', lambda code, trouble: rec.append(('feedback_end', code)))
    monkeypatch.setattr(sl, 'stop_trouble', lambda: [])
    monkeypatch.setattr(sl, 'sender_args', lambda argv, options: types.SimpleNamespace())
    monkeypatch.setattr(sl, 'play360_option', lambda parsed: None)
    monkeypatch.setattr(sl, 'tune_before_goggles', lambda options: options)
    monkeypatch.setattr(sl, 'environment_report', lambda: 'environment')
    monkeypatch.setattr(sl, 'take_instance_guard', lambda argv: rec.append('console_guard'))
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=True: rec.append('service_mode'))
    monkeypatch.setattr(ctypes, 'windll', types.SimpleNamespace(   # raising=False: no windll on Linux CI
        kernel32=types.SimpleNamespace(SetConsoleTitleW=lambda title: rec.append('title'))), raising=False)
    monkeypatch.setattr(deadman, 'install', lambda *a, **k: rec.append('deadman_install'))
    monkeypatch.setattr(deploy_goggles3, 'find_adb', lambda: 'adb.exe')
    monkeypatch.setattr(deploy_goggles3, 'Adb', lambda path: FakeAdb())
    monkeypatch.setattr(deploy_goggles3, 'read_health', lambda adb: {})

    def deploy(adb, log=None, warn=None, buttons=False):
        rec.append('deploy')
        session_dict['receiver_started'] = True

    def stop_receiver(adb, log=None, warn=None):
        rec.append('stop_receiver')
        session_dict['receiver_started'] = False

    monkeypatch.setattr(deploy_goggles3, 'deploy', deploy)
    monkeypatch.setattr(deploy_goggles3, 'stop_receiver', stop_receiver)
    monkeypatch.setattr(deploy_goggles3, 'request_stop', lambda adb, timeout: rec.append('request_stop'))
    monkeypatch.setattr(eyepiece_pc, 'web360_stop', lambda args: rec.append('web360_stop'))
    snapshot = {}

    def run(args, log=None):
        args.on_picture('ddagrab', 'h264_nvenc', 100, {'shown': 3, 'dropped': 0})
        args.on_stats('send 100.0 fps avg | shown 3 dropped 0')
        now = _functions(sl)
        rec.append(('swapped', sorted(k for k in set(now) | set(snapshot) if now.get(k) is not snapshot.get(k))))
        rec.append(('sys.argv', list(sys.argv)))
        while True:                      # the stream: only the stop's Ctrl+C ends it
            time.sleep(0.005)

    monkeypatch.setattr(eyepiece_pc, 'run', run)
    seen = []
    real_options = sl.stream_options
    monkeypatch.setattr(sl, 'stream_options', lambda argv: (seen.append(list(argv)), real_options(argv))[1])
    snapshot.update(_functions(sl))
    return rec, seen


def test_window_session_runs_the_real_launcher_main_through_the_hooks(real_launcher):
    rec, seen = real_launcher
    argv_before = list(sys.argv)
    bus = host.Bus()
    core = stream.LauncherCore(guard='held-by-window')
    session = stream.Session(core, emit=bus.emit, join_s=10)
    assert session.run_session('picture', ['--preset', 'fps']) == js.ok(kind='picture')
    deadline = time.monotonic() + 10
    while 'stats' not in bus.last and time.monotonic() < deadline:
        time.sleep(0.01)
    assert bus.last['picture'] == {'capture': 'ddagrab', 'encoder': 'h264_nvenc', 'fps': 100, 'shown': 3}
    assert bus.last['stats']['shown'] == 3
    assert any(t == 'say' and 'READY' in str(x) for t, x in (r for r in rec if isinstance(r, tuple)))  # console's own
    r = session.clean_stop('stop')
    assert r == js.ok(clean=True, text=stream.STOPPED_TEXT)
    assert seen == [['--preset', 'fps']]                  # the options reached the real main() as its argv
    assert 'console_guard' not in rec                     # the window's one-copy guard was reused
    assert ('swapped', []) in rec                         # no launcher function swapped during the run
    assert ('sys.argv', argv_before) in rec and sys.argv == argv_before
    assert rec.index('deadman_install') < rec.index('deploy') < rec.index('request_stop')
    assert rec.count('request_stop') == 1 and rec.count('stop_receiver') == 1
    assert rec.index('request_stop') < rec.index('stop_receiver') < rec.index('web360_stop')
    assert ('feedback_end', 0) in rec and not session.busy() and core.finished
    assert bus.last['session_end']['clean'] is True and session.stops == 1


def test_real_stream_rounds_takes_its_park_points_from_the_hooks(monkeypatch):
    calls = []
    monkeypatch.setattr(sl, 'reach_service_mode', lambda *a, **k: calls.append('service_mode'))
    monkeypatch.setattr(sl, 'set_phase', lambda p: None)

    class Stopping:
        def park(self):
            calls.append('hooks.park')
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        sl.stream_rounds([], FakeAdb(), types.SimpleNamespace(), deploy_goggles3, eyepiece_pc, hooks=Stopping())
    assert calls == ['hooks.park']                        # no service mode, no deploy after the stop began

    class Sentinel(Exception):
        pass

    def console_park():
        calls.append('console_park')
        raise Sentinel

    monkeypatch.setattr(sl, 'park_if_deadman_stopping', console_park)
    with pytest.raises(Sentinel):
        sl.stream_rounds([], FakeAdb(), types.SimpleNamespace(), deploy_goggles3, eyepiece_pc)   # no hooks
    assert calls == ['hooks.park', 'console_park']


def test_console_hooks_are_the_console_steps(monkeypatch):
    calls = []
    monkeypatch.setattr(sl, 'take_instance_guard', lambda argv: calls.append(('guard', argv)) or 'g')
    monkeypatch.setattr(sl, 'park_if_deadman_stopping', lambda: calls.append('park'))
    monkeypatch.setattr(sl, 'stream_rounds', lambda *a, **k: calls.append(('rounds', len(a), k['hooks'] is h)))
    h = sl.Hooks()
    assert h.instance_guard(['--x']) == 'g'
    h.park()
    h.stream(['--x'], 'adb', 'args', 'deploy', 'ep')
    assert calls == [('guard', ['--x']), 'park', ('rounds', 5, True)]


def test_window_hooks_park_after_stop_raises_ctrl_c_else_the_console_park(monkeypatch):
    calls = []
    fake = types.SimpleNamespace(park_if_deadman_stopping=lambda: calls.append('park'))
    core = stream.LauncherCore(guard='g', launcher=fake)
    hooks = stream.WindowHooks(core, fake, None)
    core.phase = 'stream'
    hooks.park()
    core.begin_stop()
    core.request_stop()                  # Session._stop's next step (no adb here: nothing sent)
    with pytest.raises(KeyboardInterrupt):
        hooks.park()
    assert calls == ['park']


# -- 2. --cli: AllocConsole in a windowed build; no flag = the console start ---------------------------------------

class FakeKernel32:
    def __init__(self, window=0, alloc=1):
        self.window, self.alloc, self.calls = window, alloc, []

    def GetConsoleWindow(self):
        self.calls.append('GetConsoleWindow')
        return self.window

    def AllocConsole(self):
        self.calls.append('AllocConsole')
        return self.alloc

    def SetConsoleCtrlHandler(self, handler, add):
        self.calls.append(('SetConsoleCtrlHandler', handler, add))
        return 1


class Dev(io.StringIO):
    def __init__(self, dev, mode, kw):
        super().__init__()
        self.dev, self.mode, self.kw = dev, mode, kw


@pytest.fixture
def console(monkeypatch):
    def make(window=0, alloc=1, streams=(None, None, None)):
        k = FakeKernel32(window, alloc)
        monkeypatch.setattr(sl, 'CONSOLE', {'state': None, 'stdout': False})   # stage 4: no state left to other tests
        monkeypatch.setattr(sl.os, 'name', 'nt')
        monkeypatch.setattr(ctypes, 'windll', types.SimpleNamespace(kernel32=k), raising=False)
        monkeypatch.setattr(sl, 'open', lambda dev, mode, **kw: Dev(dev, mode, kw), raising=False)
        for name, value in zip(('stdin', 'stdout', 'stderr'), streams):
            monkeypatch.setattr(sys, name, value)
        return k
    return make


def test_cli_without_a_console_allocates_one_and_binds_the_streams(console):
    k = console()
    assert sl.cli_console() == 'allocated'
    assert k.calls[:3] == ['GetConsoleWindow', 'AllocConsole', ('SetConsoleCtrlHandler', None, False)]
    got =[(s.dev, s.mode) for s in (sys.stdin, sys.stdout, sys.stderr)]
    assert got == [('CONIN$', 'r'), ('CONOUT$', 'w'), ('CONOUT$', 'w')]
    assert sys.stdout.kw == {'encoding': 'utf-8', 'errors': 'replace', 'buffering': 1}


def test_cli_with_a_console_uses_it_as_is(console):
    out = io.StringIO()
    k = console(window=0x1234, streams=(out, out, out))
    assert sl.cli_console() == 'had'
    assert k.calls == ['GetConsoleWindow'] and sys.stdout is out and sys.stdin is out


def test_cli_alloc_failure_goes_on_and_keeps_redirected_streams(console):
    k = console(alloc=0)
    assert sl.cli_console() == 'failed' and sys.stdout is None
    assert 'SetConsoleCtrlHandler' not in str(k.calls)
    redirected = io.StringIO()
    console(streams=(None, redirected, None))
    assert sl.cli_console() == 'allocated'
    assert sys.stdout is redirected and sys.stderr.dev == 'CONOUT$'   # a redirected stream stays


class _Console(Exception):
    """Raised where the console start continues (start_log)."""


@pytest.fixture
def dispatch(monkeypatch):
    seen = []

    def start_log(*a, **k):
        seen.append('start_log')
        raise _Console()

    def forbidden(*a, **k):
        raise AssertionError('reached the instance guard / goggles')

    monkeypatch.setattr(sl, 'cli_console', lambda: seen.append('cli_console'))
    monkeypatch.setattr(sl, 'start_log', start_log)
    monkeypatch.setattr(sl, 'take_instance_guard', forbidden)
    monkeypatch.setattr(gui, 'launch', lambda argv: seen.append(('gui', list(argv))) or 0)
    return seen


@pytest.mark.parametrize('cmdline, expected', [
    ([], ['cli_console', 'start_log']),                   # no flag off Windows: the console start (stage 4)
    (['--cli'], ['cli_console', 'start_log']),            # --cli: console first, then the same start
    (['--preset', 'fps'], ['cli_console', 'start_log']),  # stage 4: every console-path run gets its console
])
def test_command_line_start_is_the_console_start(dispatch, monkeypatch, cmdline, expected):
    monkeypatch.setattr(sl, 'window_default', lambda: False)   # lead 25: no flag = the window on Windows
    monkeypatch.setattr(sl.sys, 'argv', ['shramko_goggles_link.py', *cmdline])
    with pytest.raises(_Console):
        sl.main()                                         # argv None = the command line, as run() calls it
    assert dispatch == expected


def test_explicit_argv_wins_over_the_command_line(dispatch, monkeypatch):
    monkeypatch.setattr(sl, 'window_default', lambda: False)   # lead 25: no flag = the window on Windows
    monkeypatch.setattr(sl.sys, 'argv', ['shramko_goggles_link.py', '--gui'])
    with pytest.raises(_Console):
        sl.main([])
    assert dispatch == ['cli_console', 'start_log']
    with pytest.raises(SystemExit):
        sl.main(['--gui', '--preset', 'fps'])
    assert dispatch[-1] == ('gui', ['--preset', 'fps']) and dispatch.count('cli_console') == 1


# -- 3. the spec ---------------------------------------------------------------------------------------------

def test_spec_lists_lane_a_gui_modules_in_its_marked_block(tmp_path):
    from test_spec_hiddenimports import _spec_hiddenimports
    listed = set(_spec_hiddenimports(tmp_path))
    assert {'gui', 'gui.jsapi', 'gui.host', 'gui.stream', 'gui.home'} <= listed
    spec = (ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    block = spec.split('# --- lane A: gui modules ---\n', 1)[1].split('# --- end lane A ---', 1)[0]
    assert block == "hiddenimports += ['gui.host', 'gui.stream', 'gui.home']\n"


# -- 4. lanes B and C: (session, emit) ------------------------------------------------------------------------

def test_lane_screens_are_built_as_session_emit(monkeypatch):
    class Screen:
        def __init__(self, sess, push):              # positional: (session, emit)
            self.sess, self.push = sess, push

    class Broken:
        def __init__(self):
            pass

    monkeypatch.setitem(sys.modules, 'gui.lane_x', types.SimpleNamespace(GogglesApi=Screen, ReportApi=Broken))
    bus = host.Bus()
    session = stream.Session(core=None, emit=bus.emit)
    got = host.lane_handler('lane_x', 'GogglesApi', session, bus)
    assert isinstance(got, Screen) and got.sess is session
    got.push('status', {'state': 'idle'})
    session.emit('pose', {'yaw': 1})
    assert bus.last == {'status': {'state': 'idle'}, 'pose': {'yaw': 1}}
    assert type(host.lane_handler('lane_x', 'ReportApi', session, bus)) is js.ReportApi   # wrong constructor
