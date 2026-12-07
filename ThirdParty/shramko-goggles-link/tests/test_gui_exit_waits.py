"""Lane gui-a2-fix FA2-2a (G8 A2, lead 26): the fallback host ended the process rc 0 while a session had printed
`[1/6] SELinux permissive...` and nothing after. Every exit of the window process (window close, the fallback's tab
close / no page, a signal, an exception in the window loop, interpreter exit) runs the clean stop AND waits until the
session thread ended, also when the session is still starting and its step does not take the stop's Ctrl+C at once;
no session starts once the exit began. Fake core only: no launcher, no window, no goggles."""
import signal
import threading
import time

import pytest

import gui.jsapi as js
from gui import stream
from test_gui_clean_stop import make


class StuckCore:
    """A start step the stop cannot interrupt at once (an adb call inside the SELinux step): run() stays inside the
    step until `release`, whatever the window's interrupt does, then leaves through its own finally."""

    def __init__(self, record, before_checks=False):
        self.record = record
        self.before_checks = before_checks
        self.inside = threading.Event()
        self.release = threading.Event()
        self.runs = 0

    def run(self, options, events):
        self.runs += 1
        if not self.before_checks:
            events.checks_passed()
            events.status('install')
        self.inside.set()
        try:
            self.release.wait(30)
            return 0, ''
        finally:
            self.record.append('launcher_safe_point')

    def begin_stop(self):
        self.record.append('begin_stop')

    def request_stop(self):
        self.record.append('request_stop')

    def interrupt(self, th):
        self.record.append('interrupt')        # the Ctrl+C lands only when the step returns (as for an adb call)

    def stop_once(self):
        self.record.append('stop_once')

    def web360_stop(self):
        self.record.append('web360_stop')


class RecWindow:
    def __init__(self, record):
        self.record = record

    def destroy(self):
        self.record.append('window_destroyed')


def _in_thread(fn, *a):
    th = threading.Thread(target=fn, args=a, daemon=True)
    th.start()
    return th


EXITS = {      # name: starts the exit, returns a callable "the exit has finished"
    'window': lambda p: (p.on_closing(), p.closed.is_set)[1],
    'tab_closed': lambda p: (p.on_gone('the page was closed'), p.closed.is_set)[1],
    'signal': lambda p: (lambda th: (lambda: not th.is_alive()))(_in_thread(p.on_signal, signal.SIGTERM)),
    'exception': lambda p: (lambda th: (lambda: not th.is_alive()))(_in_thread(p.on_exception)),
    'exit': lambda p: (lambda th: (lambda: not th.is_alive()))(_in_thread(p.at_exit)),
}


def _wait(cond, s):
    end = time.monotonic() + s
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


@pytest.mark.parametrize('before_checks', [False, True], ids=['deploy_step', 'before_checks'])
@pytest.mark.parametrize('name', sorted(EXITS))
def test_exit_waits_for_the_session_thread_to_reach_its_safe_point(name, before_checks):
    record = []
    core = StuckCore(record, before_checks=before_checks)
    _, session, program, reasons, bus = make(core, join_s=0.2)     # the stop's own join gives up after 0.2 s
    session._start_wait_s = 0.1
    program.window = RecWindow(record)
    assert session.run_session('picture', ['--preset', 'fps'])['ok'] is True
    assert core.inside.wait(5) and session.busy()
    done = EXITS[name](program)
    time.sleep(0.8)                                       # well past the stop's join: the step is still running
    assert reasons and reasons[0] in ('window', 'signal', 'exception', 'exit')
    assert 'interrupt' in record                          # the clean stop ran
    assert 'launcher_safe_point' not in record
    assert not done(), 'the exit finished while the session thread was still inside its step'
    assert 'window_destroyed' not in record
    assert bus.last['status']['state'] == 'stopping'      # visible: Stopping..., not a closed window
    r = session.run_session('picture', [])                # no start once the exit began
    assert r['ok'] is False and core.runs == 1
    core.release.set()
    assert _wait(done, 5)
    assert 'launcher_safe_point' in record
    if 'window_destroyed' in record:
        assert record.index('launcher_safe_point') < record.index('window_destroyed')
    assert not session.busy()


def test_a_start_after_the_exit_began_starts_nothing():
    record = []
    core = StuckCore(record)
    _, session, program, _, _ = make(core, join_s=0.2)
    program.window = RecWindow(record)
    assert program.on_closing() is False                  # no session: the close goes through at once
    assert program.closed.wait(5)
    r = session.run_session('picture', ['--preset', 'fps'])   # e.g. a start POST that arrives during the close
    assert r == js.fail('closing', stream.CLOSING_TEXT)
    assert core.runs == 0 and not session.busy()


def test_exit_with_a_session_that_stops_at_once_does_not_wait_or_say_more():
    from test_gui_clean_stop import FakeCore
    core, session, program, reasons, bus = make(FakeCore(), join_s=5)
    assert session.run_session('picture', [])['ok'] is True
    t0 = time.monotonic()
    program.at_exit()
    assert time.monotonic() - t0 < 3 and reasons == ['exit'] and not session.busy()
    assert bus.last['status']['state'] == 'ended'          # no 'stopping' after the result
