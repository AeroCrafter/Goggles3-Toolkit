"""Train GUI lane A, S1: every exit of the window process runs the one clean stop, once; one session at a time.

Fakes only: a fake core (no launcher) for the Session contract, and a fake launcher module (no USB, no adb, no
goggles) for LauncherCore, which injects the console's Ctrl+C into the session thread for real.
"""
import signal
import sys
import threading
import time
import types

import pytest

import gui.jsapi as js
from gui import home as home_mod
from gui import host
from gui import stream


class FakeCore:
    """The six core methods; run() streams until interrupted, like the launcher's stream_rounds."""

    def __init__(self, refuse=None):
        self.calls = []
        self.runs = 0
        self.options = None
        self.refuse = refuse
        self._stop = threading.Event()

    def run(self, options, events):
        self.runs += 1
        self.options = list(options)
        if self.refuse:
            return 1, self.refuse
        events.checks_passed()
        events.picture('ddagrab', 'h264_nvenc', 100, {'shown': 7})
        try:
            while not self._stop.wait(0.005):
                pass
            raise KeyboardInterrupt
        finally:
            self.calls.append('launcher_finally')

    def begin_stop(self):
        self.calls.append('begin_stop')

    def request_stop(self):
        self.calls.append('request_stop')
        return 'sent'

    def interrupt(self, th):
        self.calls.append('interrupt')
        self._stop.set()

    def stop_once(self):
        self.calls.append('stop_once')

    def web360_stop(self):
        self.calls.append('web360_stop')


class FakeWindow:
    def __init__(self):
        self.destroyed = 0

    def destroy(self):
        self.destroyed += 1


def make(core=None, join_s=5.0):
    core = core or FakeCore()
    bus = host.Bus()
    session = stream.Session(core, emit=bus.emit, join_s=join_s)
    reasons = []
    real = session.clean_stop

    def spy(reason):
        reasons.append(reason)
        return real(reason)

    session.clean_stop = spy
    home = home_mod.HomeApi(session, bus)
    desktop = js.Desktop(home, js.GogglesApi(), js.ReportApi(), session)
    program = host.Program(session, desktop, bus)
    program.window = FakeWindow()
    return core, session, program, reasons, bus


def _start(session, kind='picture'):
    r = session.run_session(kind, ['--preset', 'fps'])
    assert r == js.ok(kind=kind)
    assert session.busy()


def _window_close(program):
    assert program.on_closing() is False          # the window stays open while the stop runs
    assert program.closed.wait(10)
    assert program.on_closing() is True           # then it may close
    assert program.window.destroyed == 1


EXITS = {
    'button': lambda p: p.desktop.home.stop(),
    'window': _window_close,
    'exception': lambda p: p.on_exception(),
    'signal': lambda p: p.on_signal(signal.SIGTERM),
    'exit': lambda p: p.at_exit(),
}


@pytest.mark.parametrize('reason', sorted(EXITS))
@pytest.mark.parametrize('kind', ['picture', 'web360'])
def test_each_exit_runs_the_one_clean_stop_once(reason, kind):
    core, session, program, reasons, bus = make()
    _start(session, kind)
    EXITS[reason](program)
    assert reasons == [reason]
    assert session.stops == 1
    assert core.calls.count('request_stop') == 1
    assert core.calls.count('stop_once') == 1
    assert core.calls.count('web360_stop') == 1
    # dead-man request first (while the receiver runs), then the console's Ctrl+C, then the launcher's finally
    assert core.calls.index('begin_stop') < core.calls.index('request_stop') < core.calls.index('interrupt') \
        < core.calls.index('launcher_finally') < core.calls.index('stop_once')
    assert not session.busy()
    assert bus.last['session_end']['reason'] == reason and bus.last['session_end']['clean'] is True
    # a later exit (atexit after the button, a second close) finds nothing running: no second stop
    program.at_exit()
    assert session.stops == 1 and core.calls.count('stop_once') == 1


def test_window_close_during_a_session_waits_for_clean_stop():
    core, session, program, reasons, _ = make()
    _start(session)
    order = []
    real = program.desktop.closing

    def closing():
        out = real()
        order.append(('closing returned', list(core.calls)))
        return out

    program.desktop.closing = closing
    _window_close(program)
    assert reasons == ['window']
    assert 'stop_once' in order[0][1]                # closing returned only after the stop ran


def test_second_start_is_refused_and_the_first_session_is_unharmed():
    core, session, program, _, _ = make()
    _start(session)
    for again in (lambda: session.run_session('picture', []), lambda: program.desktop.home.start({}),
                  lambda: session.run_session('web360', ['--web360=deovr']),
                  lambda: program.desktop.home.uninstall()):
        r = again()
        assert r['ok'] is False and r['error']['code'] == 'busy'
    assert core.runs == 1 and core.calls == [] and session.busy()
    assert program.desktop.home.stop()['clean'] is True
    assert core.runs == 1


def test_concurrent_stops_run_the_sequence_once():
    core, session, program, _, _ = make()
    _start(session)
    out = []
    ts = [threading.Thread(target=lambda r=r: out.append(session.clean_stop(r))) for r in ('button', 'window', 'exit')]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    assert session.stops == 1 and core.calls.count('stop_once') == 1 and core.calls.count('request_stop') == 1
    assert len(out) == 3 and all(r['ok'] for r in out)


def test_clean_stop_with_no_session_does_nothing():
    core, session, program, reasons, _ = make()
    assert session.clean_stop('window') == js.ok(clean=True, code=stream.NOTHING_RUNS_CODE, text=stream.NOTHING_RUNS)
    assert core.calls == [] and session.stops == 0


def test_start_refused_by_the_launchers_own_checks():
    core, session, _, _, _ = make(FakeCore(refuse="unknown --monitor '9'"))
    r = session.run_session('picture', ['--monitor', '9'])
    assert r == js.fail('refused', "unknown --monitor '9'")
    assert not session.busy() and core.calls == []


def test_start_after_a_stop_works_again():
    core, session, program, _, _ = make()
    _start(session)
    program.desktop.home.stop()
    core._stop.clear()
    _start(session)
    assert core.runs == 2
    program.desktop.home.stop()


# -- LauncherCore over a fake launcher module: the real Ctrl+C injection and the real wrapping -------------------

def fake_launcher(record, guard_ok=True):
    deploy = types.SimpleNamespace(SESSION={'receiver_started': False, 'selinux_wrote': False},
                                   request_stop=lambda adb, timeout: record.append('request_stop'))
    ep = types.SimpleNamespace(web360_stop=lambda args: record.append('web360_stop'))
    ns = types.SimpleNamespace()

    class Fatal(Exception):
        pass

    def take_instance_guard(argv):
        record.append('real_guard')
        return 'guard'

    def park_if_deadman_stopping():
        pass

    def stream_rounds(argv, adb, args, deploy_, eyepiece_pc, hooks=None):
        park = ns.park_if_deadman_stopping if hooks is None else hooks.park
        deploy_.SESSION['receiver_started'] = True
        args.on_picture('ddagrab', 'h264_nvenc', 100, {'shown': 3, 'dropped': 0})
        args.on_stats('send 100.0 fps avg | shown 3 dropped 0')
        record.append(('swapped', sorted(k for k, v in vars(ns).items() if callable(v) and v is not orig.get(k))))
        record.append(('sys.argv', list(sys.argv)))
        while True:                      # the stream loop: only Ctrl+C ends it
            park()
            time.sleep(0.005)

    def main(argv=None, hooks=None):     # the launcher's signature: main(argv, hooks) (lead decision 1)
        argv = sys.argv[1:] if argv is None else list(argv)
        record.append(('argv', argv))
        ns.take_instance_guard(argv) if hooks is None else hooks.instance_guard(argv)
        args = types.SimpleNamespace(on_stats=lambda line: record.append('console_stats'),
                                     on_picture=lambda *a: record.append('console_picture'),
                                     on_goggles_log=lambda line: None)

        def stop_once():
            record.append('stop_once')
            deploy.SESSION['receiver_started'] = False

        args.on_stop = stop_once
        try:
            if hooks is None:
                ns.stream_rounds(argv, 'adb', args, deploy, ep)
            else:
                hooks.stream(argv, 'adb', args, deploy, ep)
        finally:
            stop_once()
            ep.web360_stop(args)

    ns.__dict__.update(Fatal=Fatal, take_instance_guard=take_instance_guard, stream_rounds=stream_rounds,
                       park_if_deadman_stopping=park_if_deadman_stopping, main=main,
                       keys_stop=lambda: None, set_phase=lambda p: None, feedback_end=lambda c, t: None,
                       stop_trouble=lambda: [], log_only=lambda text: None)
    orig = dict(vars(ns))
    return ns


@pytest.mark.parametrize('reason', sorted(EXITS))
def test_launcher_core_stops_like_ctrl_c(reason):
    record = []
    sl = fake_launcher(record)
    core = stream.LauncherCore(guard='held-by-window', launcher=sl)
    _, session, program, reasons, bus = make(core, join_s=10)
    argv_before = list(sys.argv)
    _start(session, 'web360')
    deadline = time.monotonic() + 5
    while 'stats' not in bus.last and time.monotonic() < deadline:
        time.sleep(0.01)
    assert bus.last['picture'] == {'capture': 'ddagrab', 'encoder': 'h264_nvenc', 'fps': 100, 'shown': 3}
    assert bus.last['stats']['shown'] == 3 and 'console_stats' in record and 'console_picture' in record
    EXITS[reason](program)
    assert reasons == [reason]
    assert record.count('request_stop') == 1          # the dead-man request, while the receiver ran
    assert record.count('stop_once') == 1             # the launcher's own finally, once
    assert record.index('request_stop') < record.index('stop_once')
    assert 'web360_stop' in record
    assert 'real_guard' not in record                 # the window's one-copy guard is reused, never taken twice
    assert ('argv', ['--preset', 'fps']) in record
    assert ('swapped', []) in record                  # lead decision 1: the hook object, no launcher function swapped
    assert ('sys.argv', argv_before) in record and sys.argv == argv_before   # nor sys.argv, during the run
    assert not session.busy() and bus.last['session_end']['clean'] is True


def test_launcher_core_refusal_before_the_guard_is_refused():
    record = []
    sl = fake_launcher(record)

    def main(argv=None, hooks=None):
        raise SystemExit("unknown option '--nope': nothing was started")

    sl.main = main
    core = stream.LauncherCore(guard='g', launcher=sl)
    _, session, _, _, _ = make(core)
    r = session.run_session('picture', ['--nope'])
    assert r == js.fail('refused', "unknown option '--nope': nothing was started")
    assert not session.busy() and record == []
