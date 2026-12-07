"""Train GUI lane A stage 4 (lead 25, review-25/gui-default.md): the program window is the default start.

Fakes only: no launcher run, no window, no console, no USB, no adb (device rule 2).
1. No options on Windows (a double-click, the start menu) -> gui.launch, before the console, log, guard, dead-man,
   USB or adb; the window's own session (hooks) never opens a window or a console.
2. No options on Linux / macOS -> the console path, as before.
3. Every other command line -> the console path: no `gui` import, cli_console() before the first print.
4. A console this run allocated waits for Enter at the end when its output shows there; a caller's `> log`
   (G7 `--selfcheck > log`) keeps its stream and never waits; a terminal run is unchanged.
5. The spec builds the windowed exe (console=False); usage() names the window and --cli.
"""
import ctypes
import re
import subprocess
import sys
import time
import types
from io import StringIO
from pathlib import Path

import pytest

import gui
import shramko_goggles_link as sl
from test_gui_launcher_hook import Dev, FakeKernel32

import deadman  # noqa: E402,I001 - on sys.path once the launcher is imported

ROOT = Path(__file__).resolve().parent.parent
PRESS = '\nPress Enter to close this window...'


class _Console(Exception):
    """Raised where the console start continues (start_log)."""


def _forbidden(what):
    def f(*a, **k):
        raise AssertionError('reached %s' % what)
    return f


@pytest.fixture
def seen(monkeypatch):
    order = []

    def mark(name, result=None):
        def f(*a, **k):
            order.append(name)
            return result
        return f

    def start_log(*a, **k):
        order.append('start_log')
        raise _Console()

    monkeypatch.setattr(sl, 'CONSOLE', {'state': None, 'stdout': False}, raising=False)
    monkeypatch.setattr(sl, 'cli_console', mark('cli_console', 'had'))
    monkeypatch.setattr(sl, 'print', mark('print'), raising=False)
    monkeypatch.setattr(sl, 'start_log', start_log)
    monkeypatch.setattr(sl, 'take_instance_guard', _forbidden('the instance guard'))
    monkeypatch.setattr(deadman, 'install', _forbidden('deadman.install'))
    monkeypatch.setattr(subprocess, 'Popen', _forbidden('a process (adb, USB tools)'))
    monkeypatch.setattr(sl, 'bind_winusb_elevated', mark('bind_winusb', 0))
    monkeypatch.setattr(gui, 'launch', lambda argv: order.append(('gui', list(argv))) or 0)
    return order


# -- 1. Windows: no options = the window --------------------------------------------------------------------

def test_no_options_on_windows_open_the_window_before_anything_else(seen, monkeypatch):
    monkeypatch.setattr(sl.sys, 'platform', 'win32')
    monkeypatch.setattr(sl.sys, 'argv', ['ShramkoGogglesLink.exe'])     # a double-click / the start menu
    with pytest.raises(SystemExit) as e:
        sl.main()
    assert e.value.code == 0 and seen == [('gui', [])]                  # no console, log, guard, dead-man, adb


def test_gui_flag_still_opens_the_window_and_gui_with_cli_is_refused(seen, monkeypatch):
    monkeypatch.setattr(sl.sys, 'platform', 'win32')
    with pytest.raises(SystemExit):
        sl.main(['--gui', '--preset', 'fps'])
    assert seen == [('gui', ['--preset', 'fps'])]
    with pytest.raises(SystemExit) as e:
        sl.main(['--gui', '--cli'])
    assert 'cannot be combined' in str(e.value.code) and seen[1:] == ['cli_console']


def test_the_windows_own_session_never_opens_a_window_or_a_console(seen, monkeypatch):
    monkeypatch.setattr(sl.sys, 'platform', 'win32')
    with pytest.raises(_Console):
        sl.main([], object())                          # gui.stream: main(options, WindowHooks(...)), options empty
    assert seen == ['start_log']


# -- 2. Linux / macOS: no options = the console, as before ---------------------------------------------------

@pytest.mark.parametrize('platform', ['linux', 'darwin'])
def test_no_options_off_windows_stay_the_console(seen, monkeypatch, platform):
    monkeypatch.setattr(sl.sys, 'platform', platform)
    with pytest.raises(_Console):
        sl.main([])
    assert seen == ['cli_console', 'start_log']


# -- 3. every other command line = the console path -----------------------------------------------------------

CONSOLE_PATH = [
    ['C:/films/dropped video.mp4'],                    # a video dropped on the program (contract 15)
    ['--cli'], ['--selfcheck'], ['--uninstall'], ['--restore-usb'], ['--scan-report'],
    ['--experimental-n3-report'], ['--experimental-bridge'], ['--about'], ['--version'], ['--help'], ['-h'],
    ['--preset', 'fps'], ['--list-monitors'], ['--bogus'],
    # --bind-winusb (the hidden elevated copy) is handled before any console: tests/test_gui_no_child_console.py
    ['--gui', '--cli'], ['--gui', '--help'], ['--gui', '--bogus'],
]


@pytest.mark.parametrize('argv', CONSOLE_PATH, ids=[' '.join(a)[:30] for a in CONSOLE_PATH])
def test_every_other_command_line_takes_the_console_path_first(seen, monkeypatch, argv):
    monkeypatch.setattr(sl.sys, 'platform', 'win32')
    monkeypatch.setitem(sys.modules, 'gui', None)     # any `import gui` now fails
    try:
        sl.main(list(argv))
    except (_Console, SystemExit):
        pass
    assert seen[:1] == ['cli_console'] and seen.count('cli_console') == 1
    assert not [s for s in seen if isinstance(s, tuple)]                # gui.launch never called


# -- 4. the console's end ---------------------------------------------------------------------------------------

@pytest.fixture
def end(monkeypatch):
    asked, slept = [], []
    monkeypatch.setattr(sl, 'CONSOLE', {'state': None, 'stdout': False}, raising=False)
    for name in ('keys_stop', 'set_phase', 'feedback_end', '_stop_bundled_adb'):
        monkeypatch.setattr(sl, name, lambda *a, **k: None)
    monkeypatch.setattr(sl, 'stop_trouble', lambda *a, **k: [])
    monkeypatch.setitem(sl.LOG, 'path', None)
    monkeypatch.setattr(sl, 'input', lambda prompt='': asked.append(prompt) or '', raising=False)
    monkeypatch.setattr(sl, 'time', types.SimpleNamespace(sleep=slept.append, monotonic=time.monotonic,
                                                          time=time.time))
    monkeypatch.setattr(sl, '_owns_console', lambda: True)   # windowed build: our process alone on the console
    monkeypatch.setattr(sl.os, 'name', 'nt')
    monkeypatch.setattr(sl, 'open', lambda dev, mode, **kw: Dev(dev, mode, kw), raising=False)

    def run(code, window=0, streams=(None, None, None), argv=('--selfcheck',)):
        monkeypatch.setattr(ctypes, 'windll', types.SimpleNamespace(kernel32=FakeKernel32(window, 1)), raising=False)
        for name, value in zip(('stdin', 'stdout', 'stderr'), streams):
            monkeypatch.setattr(sys, name, value)
        monkeypatch.setattr(sys, 'argv', ['ShramkoGogglesLink.exe', *argv])

        def main():
            sl.cli_console()
            if code:
                raise SystemExit(code)
        monkeypatch.setattr(sl, 'main', main)
        asked.clear()
        slept.clear()
        assert sl.run() == code
        return asked, slept
    run.asked = asked
    return run


@pytest.mark.parametrize('code', [0, 1])
def test_an_allocated_console_waits_for_enter_at_the_end(end, code):
    asked, slept = end(code)
    assert asked == [PRESS] and slept == []                             # once, whatever the end


@pytest.mark.parametrize('code', [0, 1])
def test_a_redirected_stdout_stays_and_never_waits(end, code):
    log = StringIO()
    asked, _ = end(code, streams=(None, log, None))                     # G7: `exe --selfcheck ... > log`
    assert sys.stdout is log and sys.stderr.dev == 'CONOUT$'            # no CONOUT$ rebinding of the redirect
    assert asked == []


def test_a_terminal_console_is_unchanged(end, monkeypatch):
    monkeypatch.setattr(sl, '_owns_console', lambda: False)
    out = StringIO()
    asked, _ = end(0, window=0x1234, streams=(out, out, out))
    assert sl.CONSOLE['state'] == 'had' and asked == []


def test_second_copy_and_the_elevated_copy_do_not_wait(end):
    asked, slept = end(sl.SECOND_COPY_RC)
    assert asked == [] and slept == [10]                                # contract 5: closes by itself
    for code in (0, 1):
        asked, _ = end(code, argv=('--bind-winusb', 'id', 'Goggles3', 'r.txt'))
        assert asked == []


def test_a_double_click_run_opens_no_console_and_waits_for_nothing(end, seen, monkeypatch):
    monkeypatch.setattr(sl.sys, 'platform', 'win32')
    monkeypatch.setattr(sys, 'argv', ['ShramkoGogglesLink.exe'])
    assert sl.run() == 0                                                # the real main(): the window path
    assert seen == [('gui', [])] and sl.CONSOLE['state'] is None and end.asked == []


# -- 5. spec and usage -----------------------------------------------------------------------------------------

def test_spec_builds_the_windowed_exe():
    spec = (ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    assert re.findall(r'^\s*console=(\w+),', spec, re.M) == ['False']


def test_usage_names_the_window_and_the_console_version():
    text = sl.usage()
    assert '(no options)              the program window' in text
    assert '--cli                     the console version' in text
