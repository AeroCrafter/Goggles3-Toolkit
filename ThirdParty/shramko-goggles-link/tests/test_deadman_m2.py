"""Review B r3 M2 (lead 21 minors): deadman.current() is the Deadman of install(), set only once its console handler
is in place. Without a web360 hold nothing else of the dead-man path changes: the same stop request, the same
2.7 s join, the same messages, the same exit. Fake console and signals: no real handler is added to pytest's
console, no adb, no goggles."""
import ctypes
import threading
import time
from types import SimpleNamespace

import pytest

import deadman


class Exited(Exception):
    pass


class Kernel32:
    def __init__(self, ok):
        self.ok, self.handlers = ok, []

    def SetConsoleCtrlHandler(self, cb, add):
        self.handlers.append(cb)
        return 1 if self.ok else 0


@pytest.fixture
def rig(monkeypatch):
    monkeypatch.setattr(deadman, '_KEEP', [])
    monkeypatch.setattr(deadman, '_INSTALLED', [])
    monkeypatch.setattr(deadman.signal, 'signal', lambda s, h: None)
    made = []

    def install(ok=True, name='nt', send=None):
        monkeypatch.setattr(deadman.os, 'name', name)
        k = Kernel32(ok)
        monkeypatch.setattr(ctypes, 'windll', SimpleNamespace(kernel32=k), raising=False)
        if not hasattr(ctypes, 'WINFUNCTYPE'):      # t3-ci: Windows simulated elsewhere; the callback is the function
            monkeypatch.setattr(ctypes, 'WINFUNCTYPE', lambda *types: (lambda f: f), raising=False)
        said, out = [], {}

        def exit_(code):
            out['code'], out['t'] = code, time.monotonic()
            raise Exited()
        dm = deadman.install('adb', active=lambda: True, log=said.append,
                             request_stop=send or (lambda adb, timeout: said.append('stop %s %.1f' % (adb, timeout))),
                             keep_alive=lambda adb: None)
        dm.exit = exit_
        made.append(dm)
        return dm, k, said, out
    yield install
    for dm in made:
        dm.keepalive.stopped.set()


def test_a_bare_deadman_is_not_current():
    """Old code: Deadman.__init__ made itself current before any handler existed."""
    deadman.Deadman(send=lambda t: None, active=lambda: True)
    assert deadman.current() is None


def test_install_is_current_after_its_console_handler(rig):
    dm, k, said, out = rig(ok=True)
    assert len(k.handlers) == 1 and deadman._KEEP == k.handlers
    assert deadman.current() is dm


def test_a_failed_console_handler_leaves_no_current(rig):
    """SetConsoleCtrlHandler refused: a display restore handed to this Deadman would never run on a close."""
    dm, k, said, out = rig(ok=False)
    assert deadman._KEEP == []
    assert deadman.current() is None


def test_install_elsewhere_is_current(rig):
    dm, k, said, out = rig(name='posix')
    assert k.handlers == [] and deadman.current() is dm


def test_conftest_reset_still_fits(rig):
    """tests/conftest.py clears _CURRENT before each test; this test starts with none and install() sets it."""
    assert deadman.current() is None
    dm, k, said, out = rig()
    assert deadman.current() is dm
    deadman._CURRENT[:] = []
    assert deadman.current() is None


def test_without_a_hold_the_dead_man_path_is_1_4_0(rig):
    """The stop request, the messages and the immediate exit; no step before the exit."""
    dm, k, said, out = rig()
    t0 = time.monotonic()
    with pytest.raises(Exited):
        dm.on_ctrl(deadman.CTRL_CLOSE)      # the body of the registered callback (ctypes would swallow Exited)
    assert dm.before_exit == []
    assert said[0] == 'stop adb 2.5', said
    assert said[1] == 'the window was closed: asked the goggles to return to their own state now', said
    assert said[2].startswith('exit after ') and len(said) == 3, said
    assert out['code'] == 130 and out['t'] - t0 < 0.5


def test_without_a_hold_a_hanging_request_is_joined_2_7_s(rig):
    release = threading.Event()
    dm, k, said, out = rig(send=lambda adb, timeout: release.wait(10))
    t0 = time.monotonic()
    try:
        with pytest.raises(Exited):
            dm.on_ctrl(deadman.CTRL_BREAK)
    finally:
        release.set()
    took = out['t'] - t0
    assert 2.6 <= took <= 3.2, took
    assert said[0].startswith('Ctrl+Break: the goggles did not take the stop request (no answer in time)'), said
    assert len(said) == 2 and out['code'] == 130
