"""t3-ci (lead 22): train 3 on Linux and macOS. A normal run (no --web360) does no Windows-only work there and
says nothing about it; --web360 is refused with one line before anything starts. Runs on every OS: the other
system is simulated (sys.platform, os.name, a ctypes without WINFUNCTYPE)."""
import ctypes
from types import SimpleNamespace

import pytest

import deadman
import eyepiece_pc as ep


@pytest.mark.parametrize('platform', ['linux', 'darwin'])
def test_web360_elsewhere_is_one_refusal_before_anything(monkeypatch, capsys, platform):
    monkeypatch.setattr(ep, 'WEB360_OS', False)
    monkeypatch.setattr(ep.sys, 'platform', platform)
    import web360.browser as wb
    monkeypatch.setattr(wb, 'find_browser', lambda: pytest.fail('looked for a browser before the refusal'))
    with pytest.raises(SystemExit) as e:
        ep.parse_args(['--source', 'desktop', '--quiet', '--web360'])
    assert e.value.code == 2
    err = capsys.readouterr().err.strip().splitlines()
    assert err[-1].endswith('--web360 (the 360 site mode) runs on Windows only for now: nothing was started'), err


def test_web360_on_windows_is_not_refused_by_the_os_check(monkeypatch):
    monkeypatch.setattr(ep, 'WEB360_OS', True)
    import web360.browser as wb
    monkeypatch.setattr(wb, 'find_browser', lambda: 'chrome')
    assert ep.parse_args(['--source', 'desktop', '--quiet', '--web360']).web360 == 'deovr'


def test_web360_os_is_windows_exactly():
    src = open(ep.__file__, encoding='utf-8').read()
    assert "\nWEB360_OS = sys.platform == 'win32'\n" in src


@pytest.mark.parametrize('platform', ['linux', 'darwin'])
def test_display_check_at_start_is_silent_elsewhere(monkeypatch, platform):
    monkeypatch.setattr(ep.sys, 'platform', platform)
    monkeypatch.setattr(ep, 'DISPLAY_USER32', None)
    import web360.display as d
    monkeypatch.setattr(d, 'restore_stale', lambda *a, **k: pytest.fail('Windows display work on ' + platform))
    said = []
    ep.display_startup(said.append)
    assert said == []


def _install(monkeypatch, name, ctypes_has_winfunctype):
    monkeypatch.setattr(deadman, '_KEEP', [])
    monkeypatch.setattr(deadman, '_INSTALLED', [])
    monkeypatch.setattr(deadman.signal, 'signal', lambda s, h: None)
    monkeypatch.setattr(deadman.os, 'name', name)
    if not ctypes_has_winfunctype:
        monkeypatch.delattr(ctypes, 'WINFUNCTYPE', raising=False)
    monkeypatch.setattr(ctypes, 'windll', SimpleNamespace(kernel32=SimpleNamespace(
        SetConsoleCtrlHandler=lambda cb, add: pytest.fail('a Windows console handler on ' + name))), raising=False)
    said = []
    dm = deadman.install('adb', active=lambda: True, log=said.append, request_stop=lambda adb, timeout: None,
                         keep_alive=lambda adb: None)
    dm.keepalive.stopped.set()
    return dm, said


def test_deadman_elsewhere_installs_no_console_handler_and_says_nothing(monkeypatch):
    dm, said = _install(monkeypatch, 'posix', ctypes_has_winfunctype=False)
    assert said == [] and deadman._KEEP == [] and deadman.current() is dm


def test_deadman_with_a_ctypes_without_winfunctype_does_not_raise(monkeypatch):
    """Simulated: os.name 'nt' but no WINFUNCTYPE (the Linux message of the CI run). One line, the run goes on."""
    dm, said = _install(monkeypatch, 'nt', ctypes_has_winfunctype=False)
    assert len(said) == 1 and 'console close handler not installed' in said[0], said
    assert deadman.current() is None and dm.keepalive is not None


def test_bridge_console_close_elsewhere_is_a_silent_no_op(monkeypatch):
    import bridge_goggles2 as bg
    monkeypatch.setattr(bg.os, 'name', 'posix')
    monkeypatch.delattr(ctypes, 'WINFUNCTYPE', raising=False)
    said = []
    remove = bg.install_console_close(lambda ev: pytest.fail('called'), log_only=said.append)
    remove()
    assert said == []
