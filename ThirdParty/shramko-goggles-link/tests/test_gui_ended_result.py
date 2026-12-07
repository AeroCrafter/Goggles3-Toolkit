"""G8 part A (lead 26, 04.12): after Stop, Home must show the result ('ended' + "Stopped. ..."), not 'ready'.

Live timeline (17bec4d, real Goggles 3, `--gui`): picture -> stopping -> ready; the 'ended' card never showed. The
clean stop emitted 'idle', and the idle device check (U3) then replaced it with 'ready'. Here: a fake session that
ends cleanly (or with a problem) while the device check runs every 10 ms, as Home runs it.
"""
import threading
import time

import gui.jsapi as js
from gui import home as home_mod
from gui import host
from gui import stream

READY = ('ready', home_mod.READY_TEXT % 'DJI Goggles 3', 'DJI Goggles 3')
FAIL_TEXT = 'The goggles did not confirm the stop.'


class Core:
    """run() streams until interrupted; then returns `code` (0 = the launcher's own stop went fine)."""

    def __init__(self, code=0):
        self.code = code
        self.go = threading.Event()

    def run(self, options, events):
        events.checks_passed()
        events.picture('ddagrab', 'h264_nvenc', 100, {'shown': 7})
        while not self.go.wait(0.005):
            pass
        if self.code:
            return self.code, FAIL_TEXT
        raise KeyboardInterrupt

    def begin_stop(self):
        pass

    def request_stop(self):
        return 'sent'

    def interrupt(self, th):
        self.go.set()

    def stop_once(self):
        pass

    def web360_stop(self):
        pass


class Seen:
    def __init__(self):
        self.statuses = []

    def __call__(self, name, payload):
        if name == 'status':
            self.statuses.append(dict(payload))


def _home(code=0):
    core = Core(code)
    bus = host.Bus()
    seen = Seen()
    bus.sinks.append(seen)
    session = stream.Session(core, emit=bus.emit, join_s=5.0)
    api = home_mod.HomeApi(session, bus)
    watch = home_mod.DeviceWatch(session, bus, every_s=0.01, lister=lambda: READY)
    return core, session, api, watch, bus, seen


def _session_with_stop(code):
    core, session, api, watch, bus, seen = _home(code)
    watch.start()
    try:
        deadline = time.monotonic() + 5
        while (bus.last.get('status') or {}).get('state') != 'ready' and time.monotonic() < deadline:
            time.sleep(0.01)
        assert bus.last['status']['state'] == 'ready'               # before Start: the device check runs
        assert api.start({}) == js.ok(kind='picture')
        result = api.stop()
        reads = watch.reads
        time.sleep(0.3)                                             # ~30 device-check rounds after the stop
        return core, session, api, watch, bus, seen, result, reads
    finally:
        watch.stop()


def _after_stop(seen):
    states = [p['state'] for p in seen.statuses]
    return states[len(states) - states[::-1].index('stopping'):]


def test_clean_stop_leaves_ended_with_the_result_sentence_and_the_device_check_never_replaces_it():
    core, session, api, watch, bus, seen, result, reads = _session_with_stop(0)
    assert result == js.ok(clean=True, text=stream.STOPPED_TEXT)
    assert _after_stop(seen) == ['ended']                           # no 'idle', no 'ready' after the stop
    assert bus.last['status'] == {'state': 'ended', 'kind': None, 'text': stream.STOPPED_TEXT}
    st = api.status()
    assert st['state'] == 'ended' and st['text'] == stream.STOPPED_TEXT
    # review 26 R1: the device is listed again while the result shows (Home's Start must know what is on USB now),
    # but no listing replaces the result sentence (checked above: bus.last is still the 'ended' status)
    assert watch.reads > reads and watch.seen.get('state') in ('ready', 'nogoggles')


def test_failed_stop_leaves_error_and_the_device_check_never_replaces_it():
    core, session, api, watch, bus, seen, result, reads = _session_with_stop(1)
    assert result['ok'] and result['clean'] is False and result['text'] == FAIL_TEXT
    assert _after_stop(seen) == ['error']
    assert bus.last['status'] == {'state': 'error', 'kind': None, 'text': FAIL_TEXT}
    assert api.status()['state'] == 'error'


def test_start_again_from_the_result_works_and_the_result_stays_until_then():
    core, session, api, watch, bus, seen, result, reads = _session_with_stop(0)
    assert not session.busy() and bus.last['status']['state'] == 'ended'
    core.go.clear()
    assert api.start({}) == js.ok(kind='picture')                   # U2/U3: Start again right from the result
    assert seen.statuses[len(seen.statuses) - [p['state'] for p in seen.statuses][::-1].index('ended')]['state'] \
        == 'starting'                                               # the next status after 'ended' is the Start's
    assert api.stop()['clean'] is True and bus.last['status']['state'] == 'ended'


# -- a stop that gave up (STOP_LATE): the session thread outlived the join budget --------------------------------

LATE_FAIL = 'The receiver did not stop in time.'


class LateCore(Core):
    """The worker ignores the Ctrl+C and ends only when `release` is set (after clean_stop gave up)."""

    def __init__(self, code=0):
        super().__init__(code)
        self.release = threading.Event()

    def run(self, options, events):
        events.checks_passed()
        self.release.wait(5)
        if self.code:
            return self.code, LATE_FAIL
        raise KeyboardInterrupt


def _late_home(code=0):
    core = LateCore(code)
    bus = host.Bus()
    seen = Seen()
    bus.sinks.append(seen)
    session = stream.Session(core, emit=bus.emit, join_s=0.2)
    api = home_mod.HomeApi(session, bus)
    assert api.start({}) == js.ok(kind='picture')
    return core, session, api, bus, seen, session._thread


def _wait_not_busy(session, s=2.0):
    deadline = time.monotonic() + s
    while session.busy() and time.monotonic() < deadline:
        time.sleep(0.01)
    return not session.busy()


def _late_stop_then_release(code):
    core, session, api, bus, seen, th = _late_home(code)
    assert api.stop() == js.ok(clean=False, text=stream.STOP_LATE_TEXT)
    assert session.busy() and bus.last['status']['state'] == 'error'   # the stop gave up; the thread still runs
    core.release.set()
    th.join(2)
    assert not th.is_alive()
    return core, session, api, bus, seen


def test_thread_ending_after_a_stop_gave_up_frees_the_window_and_reports_ended():
    core, session, api, bus, seen = _late_stop_then_release(0)
    assert not session.busy()                                      # Start works again without restarting the window
    assert bus.last['session_end'] == {'kind': 'picture', 'reason': 'ended', 'clean': True,
                                       'text': stream.STOPPED_TEXT}
    assert bus.last['status'] == {'state': 'ended', 'kind': None, 'text': stream.STOPPED_TEXT}
    assert api.start({}) == js.ok(kind='picture')
    assert _wait_not_busy(session)


def test_thread_ending_with_a_problem_after_a_stop_gave_up_reports_error_and_frees_the_window():
    core, session, api, bus, seen = _late_stop_then_release(1)
    assert not session.busy()
    assert bus.last['session_end']['clean'] is False and bus.last['session_end']['text'] == LATE_FAIL
    assert bus.last['status'] == {'state': 'error', 'kind': None, 'text': LATE_FAIL}
    assert api.start({}) == js.ok(kind='picture')
    assert _wait_not_busy(session)


def test_thread_ending_inside_the_stop_after_its_join_gave_up_is_cleared_by_the_stop_and_reported_once():
    core, session, api, bus, seen, th = _late_home(0)

    def sink(name, payload):           # the thread ends inside _stop: after the join gave up, before evt.set()
        if name == 'session_end' and payload.get('text') == stream.STOP_LATE_TEXT:
            core.release.set()
            th.join(2)

    bus.sinks.append(sink)
    assert api.stop() == js.ok(clean=False, text=stream.STOP_LATE_TEXT)
    assert not th.is_alive() and not session.busy()                # clean_stop's finally cleared it, as before
    assert _after_stop(seen) == ['error']                          # no second report from the thread
    assert bus.last['status'] == {'state': 'error', 'kind': None, 'text': stream.STOP_LATE_TEXT}
