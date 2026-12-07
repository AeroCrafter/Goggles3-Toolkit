"""Test setup: make orchestrator/ and eyepiece-pc/ importable as flat modules.

Tests use plain asserts; pytest is only the runner (gate G4).
Tests never open USB devices and never call adb against a real device.
"""
import os
import sys
import threading

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _sub in ('orchestrator', 'eyepiece-pc'):
    _p = os.path.join(_ROOT, _sub)
    if _p not in sys.path:
        sys.path.insert(0, _p)


# Lead 22 (CI run 47334490316): a background thread of the program must end inside the test that started it and
# never use the owner's own folders. update-check GETs the feed after 0-30 s of jitter; started by a launcher test
# with the real %LOCALAPPDATA% it outlived that test and its GETs reached the next test's recorded transport.
_NET_THREADS = ('update-check', 'feedback-queue', 'feedback-post')
_STARTED = []                  # (thread, folder it uses or None)
_REAL_START = threading.Thread.start


def _thread_folder(t):
    """The folder the thread reads and writes: update-check's state file, the queue flush's base."""
    if t.name == 'update-check':
        args = getattr(t, '_args', ())
        return os.path.dirname(str(args[1])) if len(args) > 1 else None
    if t.name == 'feedback-queue':
        base = (getattr(t, '_kwargs', None) or {}).get('base')
        return str(base) if base else os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    return None


def _recording_start(self):
    if self.name in _NET_THREADS:
        _STARTED.append((self, _thread_folder(self)))
    return _REAL_START(self)


threading.Thread.start = _recording_start


@pytest.fixture(autouse=True)
def _program_threads_end_in_their_test(tmp_path_factory):
    """Every update-check / report thread a test starts is joined at its end (bounded) and used only pytest's own
    temporary folders: a thread left alive or one on the owner's folder fails the test that started it."""
    _STARTED[:] = []
    yield
    started, _STARTED[:] = list(_STARTED), []
    base = os.path.normcase(os.path.abspath(str(tmp_path_factory.getbasetemp())))
    bad = []
    for t, folder in started:
        if folder is not None and not os.path.normcase(os.path.abspath(folder)).startswith(base):
            bad.append('%s used %s (not a test folder)' % (t.name, folder))
        t.join(35)
        if t.is_alive():
            bad.append('%s still running after the test' % t.name)
    assert not bad, bad


@pytest.fixture(autouse=True)
def _no_window_update_check(monkeypatch):
    """Lane gui-andrey: gui/host.main() starts the update check of the window (the console's check_once on the
    owner's %LOCALAPPDATA% state file and the real feed URLs). Window tests that run main() must not: it is off
    here; tests/test_gui_update.py tests it with a temporary state file and a fake opener."""
    host = sys.modules.get('gui.host')
    if host is not None and hasattr(host, 'start_update_check'):
        monkeypatch.setattr(host, 'start_update_check', lambda program, argv: None)
    yield


@pytest.fixture(autouse=True)
def _no_deadman_left_from_another_test():
    """deadman.current() is the last Deadman made in the process; a test sees only the one it makes itself."""
    dm = sys.modules.get('deadman')
    if dm is not None and hasattr(dm, '_CURRENT'):
        dm._CURRENT[:] = []
    if dm is not None and hasattr(dm, 'STOPPING'):
        dm.STOPPING.clear()          # fix D6: a test that fired a Deadman (fake exit) must not park the next one
    yield
    dm = sys.modules.get('deadman')
    if dm is not None and hasattr(dm, 'STOPPING'):
        dm.STOPPING.clear()


@pytest.fixture(autouse=True)
def _display_note_in_tmp(tmp_path):
    """web360 L5 (chat 21): the launcher calls eyepiece_pc.display_startup at its start; in tests it reads a note
    under tmp_path (never the owner's %LOCALAPPDATA% note) and runs again in every test."""
    try:
        import eyepiece_pc as ep
    except Exception:  # noqa: BLE001 - a test without the sender's imports
        ep = None
    if ep is None or not hasattr(ep, 'DISPLAY_STATE_PATH'):
        yield
        return
    old = ep.DISPLAY_STATE_PATH, list(ep._DISPLAY_STARTUP), getattr(ep, 'WEB360_OS', None)
    ep.DISPLAY_STATE_PATH = str(tmp_path / 'web360-display-none.json')
    ep._DISPLAY_STARTUP[:] = []
    if old[2] is not None:
        ep.WEB360_OS = True     # t3-ci: the logic of --web360 is tested on every OS; its refusal elsewhere has its own test
    yield
    ep.DISPLAY_STATE_PATH = old[0]
    ep._DISPLAY_STARTUP[:] = old[1]
    if old[2] is not None:
        ep.WEB360_OS = old[2]


REAL_BUS_TEXT = 'REAL-USB-BUS-READ: this test read the PC\'s real USB bus (winpnp.usb_nodes); fake it in the test'


@pytest.fixture(autouse=True)
def _no_real_usb_bus_read():
    """Review 26 round 2 (R2-1): no test reads this PC's real USB bus. With a real DJI Goggles Integra plugged in,
    Home's Start check (gui/home.py _start_path -> goggles_on_usb -> winpnp.list_goggles -> usb_nodes) refused every
    start of the adversary sweep, so the sweep checked nothing. winpnp.usb_nodes (the one SetupAPI enumeration the
    device listing, the Goggles table and the window's device watch go through) fails the test unless the test fakes
    it (monkeypatch.setattr(winpnp, 'usb_nodes', ...) or a fake listing above it). A call from a thread or one the
    program swallows still fails the test at teardown."""
    try:
        import winpnp
    except Exception:  # noqa: BLE001 - a test without orchestrator/ imports
        yield
        return
    real, calls = winpnp.usb_nodes, []

    def guard(*a, **k):
        import traceback
        calls.append(''.join(traceback.format_stack(limit=6)[:-1]))
        pytest.fail(REAL_BUS_TEXT, pytrace=False)

    winpnp.usb_nodes = guard
    try:
        yield calls
    finally:
        winpnp.usb_nodes = real
    if calls:
        pytest.fail('%s (%d call(s)); first from:\n%s' % (REAL_BUS_TEXT, len(calls), calls[0]), pytrace=False)


@pytest.fixture(autouse=True)
def _window_language_is_english(monkeypatch, tmp_path):
    """u161-i18n (review 28 R1-8, lead): the window's language in tests is English, whatever this PC's Windows UI
    language is and whatever the owner picked in his installed window. The loader's two sources are pinned: the
    Windows UI language reads as unknown and the saved choice comes from a temp folder (a test that sets
    %APPDATA% itself keeps its own folder). A test that wants another language sets it itself (monkeypatch of
    `i18n.current`, `i18n._system`, `stream._language`, or a `lang=` argument)."""
    try:
        from gui import i18n
    except Exception:  # noqa: BLE001 - a test run without the window's package
        yield
        return
    monkeypatch.setattr(i18n, '_system', '')                       # = no Windows language known: English
    real_path, real_env = i18n.settings_path, os.environ.get('APPDATA')

    def settings_path(base=None):
        if base is None and os.environ.get('APPDATA') == real_env:
            base = tmp_path / 'ggl-settings'                        # never the owner's settings.json
        return real_path(base)
    monkeypatch.setattr(i18n, 'settings_path', settings_path)
    stream = sys.modules.get('gui.stream')
    if stream is not None and hasattr(stream, '_LANG'):
        monkeypatch.setattr(stream, '_LANG', [0.0, 'en'])           # no language cached from another test
    yield


@pytest.fixture
def program_settings_file(tmp_path, monkeypatch):
    """The program's settings file (eyepiece-pc/settings.py) inside tmp_path on every OS; returns where it must be:
    Windows %APPDATA%\\ShramkoGogglesLink, macOS ~/Library/Application Support/ShramkoGogglesLink, Linux
    $XDG_CONFIG_HOME/shramko-goggles-link. A test that set only %APPDATA% wrote and read the hosted Ubuntu runner's
    own ~/.config and looked for the file in tmp_path (CI 05.12, run 47547834254). %APPDATA% is set on every OS:
    the window-language fixture above keeps a test's own %APPDATA% folder."""
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    if sys.platform == 'win32':
        folder = tmp_path / 'ShramkoGogglesLink'
    elif sys.platform == 'darwin':
        monkeypatch.setenv('HOME', str(tmp_path))
        folder = tmp_path / 'Library' / 'Application Support' / 'ShramkoGogglesLink'
    else:
        folder = tmp_path / 'shramko-goggles-link'
    return folder / 'settings.json'


@pytest.fixture(autouse=True)
def _no_tinkerglass_goggles_by_default(monkeypatch):
    """The tinkerglass guard (orchestrator/tinkerglass_guard.py) runs at the top of every reach_service_mode round and
    would read this PC's real USB state (SetupAPI / PyUSB). As for the bus above, no test reads it: by default it says
    "no goggles in tinkerglass' USB mode", so every test of the install path runs as before; the guard's own tests
    set it."""
    try:
        import tinkerglass_guard
    except Exception:  # noqa: BLE001 - a test without orchestrator/ imports
        yield
        return
    monkeypatch.setattr(tinkerglass_guard, 'present', lambda *a, **k: False)
    # its driver-independent Windows check reads winpnp.usb_nodes (the real bus): none by default either
    monkeypatch.setattr(tinkerglass_guard, '_hardware_ids', lambda: [], raising=False)
    yield


@pytest.fixture(autouse=True)
def _one_copy_guard_freed_after_each_test():
    """The launcher keeps its one-copy guard (orchestrator/instance_guard.py) for the life of the process; the
    kernel frees it when the process ends. Tests start the launcher many times inside one pytest process. On
    Windows that works by itself: a named mutex can be taken again by the thread that owns it. On Linux and macOS
    a second flock() on the lock file is refused even inside the same process, so the next launcher test would
    get "already running" (exit code 3). Free what a test left behind; the program itself is not changed."""
    yield
    for name, mod in list(sys.modules.items()):
        if name.split('.')[-1] == 'instance_guard':
            for guard in list(getattr(mod, '_HELD', ())):
                guard.release()
