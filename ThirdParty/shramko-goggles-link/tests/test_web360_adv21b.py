"""Review B r3 (lead 21) of lane t3-a-web360, fix head 3a9e93f: device-safety adversary on the dead-man change; copied
by lead 21's minors stage from `C:/dev/ggl-wt/review-21/test_t3a_B_adversary_r3.py` (ROOT is this worktree; the
Deadman is made current as deadman.install() does after its console handler is in place, M2; the stand-in records
the order of the stop request and the reset). Tests added by the stage: the hook is gone after the session's own end,
SIGTERM, and the stop request first.

Fake user32 / console, a Deadman whose exit raises instead of ending pytest: no mode change, no adb, no goggles.
"""
import os
import signal
import sys
import threading
import time
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, 'orchestrator'), os.path.join(ROOT, 'eyepiece-pc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import deadman  # noqa: E402
import eyepiece_pc as ep_pc  # noqa: E402
from web360 import display as d  # noqa: E402

THIS_PC = [(1280, 720, 60), (1920, 1080, 60), (3840, 2160, 30)]
OWNER = (3840, 2160, 30)
MON = ep_pc.DdaOutput(0, name='\\\\.\\DISPLAY1')


class User32:
    """Fake user32; the reset to the registry mode (the restore) waits for `block` when it is set."""

    def __init__(self, order):
        self.cur = self.registry = OWNER
        self.modes = list(THIS_PC)
        self.block = None
        self.in_reset = threading.Event()
        self.order = order

    def EnumDisplaySettingsW(self, name, i, ref):
        m = self.cur if i == d.ENUM_CURRENT else (self.modes[i] if 0 <= i < len(self.modes) else None)
        if m is None:
            return 0
        dm = ref._obj
        dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = m
        dm.dmBitsPerPel = 32
        return 1

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        if ref is None:
            self.order.append('reset')
            self.in_reset.set()
            if self.block is not None:
                self.block.wait(10)          # the monitor resync is still in the driver
            self.cur = self.registry
            return 0
        o = ref._obj
        self.cur = (o.dmPelsWidth, o.dmPelsHeight, o.dmDisplayFrequency)
        return 0


class Console:
    def __init__(self):
        self.handlers = []

    def SetConsoleCtrlHandler(self, handler, add):
        self.handlers.append(handler)
        return 1

    def fire(self, event):
        for h in reversed(self.handlers):        # Windows: the last registered handler first
            if h(event):
                return


class Exited(Exception):
    pass


@pytest.fixture
def setup(tmp_path, monkeypatch):
    deadman._CURRENT[:] = []
    order = []
    u = User32(order)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    monkeypatch.setattr(ep_pc, 'DISPLAY_STATE_PATH', str(tmp_path / 'web360-display.json'))
    k, at_exit = Console(), {'order': order}

    def exit_(code):
        at_exit['mode'], at_exit['t'] = u.cur, time.monotonic()
        order.append('exit')
        raise Exited()
    dm = deadman.Deadman(send=lambda t: order.append('stop request'), active=lambda: True, log=lambda s: None,
                         exit=exit_)
    deadman._CURRENT[:] = [dm]                   # what install() does once its console handler is in place
    k.handlers.append(dm.on_ctrl)                # the launcher's deadman, installed at its start
    a = SimpleNamespace(web360='deovr', web360_display='auto', display=MON, display_kernel32=k)
    assert ep_pc.web360_display_switch(a, lambda line: None)
    assert u.cur[:2] == (1920, 1080)
    yield u, k, a, at_exit
    if u.block is not None:
        u.block.set()
    deadman._CURRENT[:] = []


def test_close_while_the_main_thread_restores_waits_for_that_restore(setup):
    """N4: the person closes the window while the program's own end (run -> web360_stop -> hold.restore, after
    the goggles' stop hook) is putting the mode back. restore() marks itself done BEFORE the driver call, so
    deadman's before-exit step returns at once and os._exit comes while the main thread's reset is still in the
    driver: the process ends mid-restore, the state file stays (the next start repeats the reset)."""
    u, k, a, at_exit = setup
    u.block = threading.Event()
    main = threading.Thread(target=a.web360_display_hold.restore, daemon=True)     # the main thread's end
    main.start()
    assert u.in_reset.wait(2)
    threading.Timer(0.5, u.block.set).start()       # the resync finishes 0.5 s later, well inside the 4.5 s
    t0 = time.monotonic()
    with pytest.raises(Exited):
        k.fire(d.CTRL_CLOSE_EVENT)
    assert at_exit['mode'] == OWNER, (
        'os._exit came %.2f s after the close with the monitor still at %s (a restore was in the driver)'
        % (at_exit['t'] - t0, at_exit['mode']))


def test_the_wait_for_a_running_restore_ends_at_deadmans_deadline(setup):
    """A restore stuck in the driver: the stop request first, the exit at deadman's deadline, never later."""
    u, k, a, at_exit = setup
    dm = deadman.current()
    dm.deadline_s = 0.6
    u.block = threading.Event()                     # never set inside the test: the reset hangs
    main = threading.Thread(target=a.web360_display_hold.restore, daemon=True)
    main.start()
    assert u.in_reset.wait(2)
    t0 = time.monotonic()
    with pytest.raises(Exited):
        k.fire(d.CTRL_CLOSE_EVENT)
    took = at_exit['t'] - t0
    assert at_exit['order'][:2] == ['reset', 'stop request'] and at_exit['order'][-1] == 'exit', at_exit['order']
    assert 0.5 <= took <= 1.0, took


def test_ctrl_break_puts_the_monitor_back_before_the_exit(setup):
    """N5: Ctrl+Break (and SIGBREAK/SIGTERM through deadman.on_signal) end the process by deadman's os._exit too,
    but the display handler hands its restore to deadman only for close, log-off and shutdown: the exit comes
    with the monitor still in the session's mode (atexit does not run after os._exit); the next start restores."""
    u, k, a, at_exit = setup
    with pytest.raises(Exited):
        k.fire(deadman.CTRL_BREAK)
    assert at_exit['mode'] == OWNER, 'deadman exited on Ctrl+Break with the monitor at %s' % (at_exit['mode'],)


@pytest.mark.parametrize('event', ['SIGTERM', deadman.CTRL_CLOSE, deadman.CTRL_BREAK])
def test_the_stop_request_goes_first_then_the_reset_then_the_exit(setup, event):
    u, k, a, at_exit = setup
    with pytest.raises(Exited):
        if event == 'SIGTERM':
            deadman.current().on_signal(signal.SIGTERM)
        else:
            k.fire(event)
    assert at_exit['order'] == ['stop request', 'reset', 'exit'], at_exit['order']
    assert at_exit['mode'] == OWNER


def test_after_the_sessions_own_end_a_later_deadman_exit_calls_nothing(setup):
    """The session's own end (web360_stop -> hold.restore) takes the step back: a Ctrl+Break later in the same
    process sends the stop request and exits with no display call, exactly as without a hold."""
    u, k, a, at_exit = setup
    ep_pc.web360_stop(a)
    assert u.cur == OWNER
    dm = deadman.current()
    assert dm.before_exit == [], dm.before_exit
    at_exit['order'][:] = []
    u.cur = (1920, 1080, 60)                     # somebody set a mode later: deadman must not touch it
    with pytest.raises(Exited):
        k.fire(deadman.CTRL_BREAK)
    assert at_exit['order'] == ['stop request', 'exit'], at_exit['order']
    assert at_exit['mode'] == (1920, 1080, 60)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows console control handler (SetConsoleCtrlHandler)')
def test_a_reconnect_keeps_one_step(setup):
    u, k, a, at_exit = setup
    assert not ep_pc.web360_display_switch(a, lambda line: None)      # the launcher's next round: held already
    k.handlers[-1](d.CTRL_CLOSE_EVENT)                                 # the display handler alone, twice
    k.handlers[-1](d.CTRL_CLOSE_EVENT)
    assert deadman.current().before_exit == [a.web360_display_hold._exit_step]
