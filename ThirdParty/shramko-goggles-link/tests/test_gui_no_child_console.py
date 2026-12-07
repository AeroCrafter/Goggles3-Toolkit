"""Lead 25, train GUI: the windowed build has no console, so console programs started from the window process
(adb, ffmpeg, powershell, pnputil) must not open black windows: `gui.no_child_consoles()` gives them
CREATE_NO_WINDOW unless the call chose a console itself. And `--bind-winusb` (the hidden elevated copy) is handled
before any console is allocated, as in 1.5.0."""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import gui  # noqa: E402

NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)


class Spawned(Exception):
    pass


@pytest.fixture
def recorder(monkeypatch):
    """Popen.__init__ replaced by a recorder (no process is started); restored by monkeypatch after the test."""
    seen = []

    def fake_init(self, *args, **kwargs):
        seen.append(kwargs.get('creationflags', None))
        raise Spawned()
    monkeypatch.setattr(subprocess.Popen, '__init__', fake_init)
    return seen


def spawn(**kw):
    with pytest.raises(Spawned):
        subprocess.Popen(['adb', 'version'], **kw)


def test_plain_call_gets_no_window(recorder, monkeypatch):
    monkeypatch.setattr(os, 'name', 'nt')
    assert gui.no_child_consoles() is True
    spawn()
    spawn(stdout=subprocess.PIPE)
    assert recorder == [NO_WINDOW, NO_WINDOW]


def test_existing_flags_are_kept_and_a_chosen_console_is_respected(recorder, monkeypatch):
    monkeypatch.setattr(os, 'name', 'nt')
    gui.no_child_consoles()
    spawn(creationflags=0x200)                          # CREATE_NEW_PROCESS_GROUP stays, NO_WINDOW added
    spawn(creationflags=NO_WINDOW)                      # already there: unchanged
    spawn(creationflags=0x10)                           # CREATE_NEW_CONSOLE: the caller wants a console
    spawn(creationflags=0x8)                            # DETACHED_PROCESS: unchanged
    assert recorder == [0x200 | NO_WINDOW, NO_WINDOW, 0x10, 0x8]


def test_idempotent_one_wrap(recorder, monkeypatch):
    monkeypatch.setattr(os, 'name', 'nt')
    gui.no_child_consoles()
    first = subprocess.Popen.__init__
    gui.no_child_consoles()
    assert subprocess.Popen.__init__ is first
    spawn()
    assert recorder == [NO_WINDOW]


def test_not_windows_untouched(recorder, monkeypatch):
    monkeypatch.setattr(os, 'name', 'posix')
    before = subprocess.Popen.__init__
    assert gui.no_child_consoles() is False
    assert subprocess.Popen.__init__ is before


def test_launch_patches_before_the_window(monkeypatch):
    from gui import host
    seen = {}
    monkeypatch.setattr(subprocess.Popen, '__init__', subprocess.Popen.__init__)   # restored after the test
    monkeypatch.setattr(os, 'name', 'nt')
    monkeypatch.setattr(host, 'main', lambda argv: seen.setdefault('wrapped', getattr(
        subprocess.Popen.__init__, gui._NO_WINDOW_MARK, False)) and 0)
    gui.launch([])
    assert seen['wrapped'] is True


def test_bind_winusb_runs_before_any_console(monkeypatch):
    import shramko_goggles_link as sl
    calls = []
    monkeypatch.setattr(sl, 'cli_console', lambda: calls.append('console'))
    monkeypatch.setattr(sl, 'bind_winusb_elevated', lambda argv: calls.append(('bind', tuple(argv))) or 0)
    with pytest.raises(SystemExit):
        sl.main(['--bind-winusb', 'USB\\X', 'zv902', 'r.txt'])
    assert calls == [('bind', ('USB\\X', 'zv902', 'r.txt'))]
