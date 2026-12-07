"""Train 1.6.1, lane u161-f1 stage B item 2: honest status on the Goggles 2 / Integra path.

Owner 05.12 (A-20261205-0005): the first Start on his Integra - the window acted as if it works, the goggles kept the
DJI Virtual Flight screen. The bridge only knows that it sends: after READY the window says "Sending the picture to
the goggles…", never "The goggles are showing your screen." and never a 'confirmed' step; 5 s later the hint "If
the goggles still show the Virtual Flight screen, press Stop and Start again." Fakes only (Events fed run-log lines,
a fake timer); no launcher, no goggles.
"""
import threading
import time

from gui import stream

from test_gui_bridge_steps import RUN_LOG, Rec

SENDING = 'Sending the picture to the goggles…'
HINT = 'If the goggles still show the Virtual Flight screen, press Stop and Start again.'
PICTURE = 'The goggles are showing your screen.'


class Timers:
    def __init__(self):
        self.armed = []

    def __call__(self, seconds, fn):
        timers = self

        class T:
            daemon = False

            def start(self):
                timers.armed.append((seconds, fn))
        return T()

    def fire(self):
        armed, self.armed = self.armed, []
        for _s, fn in armed:
            fn()


def bridge_run():
    rec, timers = Rec(), Timers()
    ev = stream.Events(rec, 'bridge')
    ev.timer = timers
    ev.status('starting')
    ev.checks_passed()
    for line in RUN_LOG:
        ev.line(line)
    return rec, ev, timers


def test_ready_says_sending_never_showing_and_no_confirmed_step():
    rec, ev, timers = bridge_run()
    st = rec.of('status')
    assert [p['step_id'] for p in st] == ['starting', 'looking', 'answered', 'sending']
    assert st[-1]['state'] == 'picture' and st[-1]['text'] == SENDING        # state 'picture': Stop works
    assert not any(p['text'] == PICTURE or p['step_id'] == 'confirmed' for p in st)
    ev.picture('ddagrab', 'nvenc', 100, {})            # even the Goggles 3 hook cannot confirm on this path
    assert not any(p['step_id'] == 'confirmed' for p in rec.of('status'))
    assert [s for s, _ in timers.armed] == [5.0]


def test_after_5_s_the_stop_start_hint_stays():
    rec, ev, timers = bridge_run()
    timers.fire()
    last = rec.of('status')[-1]
    assert last['step_id'] == 'sending_check' and last['state'] == 'picture'
    assert last['text'] == SENDING and last['hint'] == HINT          # u164 I1: the hint once (Home's #home-pic-hint)
    assert HINT not in last['text']
    ev.line('[bridge] sent 49.1 fps | largest frame 43 KB | oversize 0 | guard 0 | usb send p95 9.52 ms')
    assert rec.of('status')[-1]['step_id'] == 'sending_check'                # numbers do not take it back
    ev.line('The picture is back.')                     # a reconnect: sending again, the hint after 5 s again
    assert rec.of('status')[-1]['text'] == SENDING and len(timers.armed) == 1


def test_the_hint_never_comes_after_stop():
    rec, ev, timers = bridge_run()
    ev.status('request')
    timers.fire()
    assert rec.of('status')[-1]['step_id'] == 'request'
    assert not any(p['step_id'] == 'sending_check' for p in rec.of('status'))


# Review 28 R1 (adversary tests test_a1 / test_a1b, adapted): the 5-s check belongs to the session that armed it and
# to the 'sending' step it was armed for; never after that session ended, never in a later session.
ERROR_TEXT = 'Capture ended. See bridge-x.encoder-1.log'      # any error that ends the run by itself
TO_FIRST_FRAME = [l for l in RUN_LOG if not l.startswith('[bridge] sent')]


class Core:
    """A bridge session: checks pass, the run sends its first frame and ends by itself with an error (lines given),
    or waits for Virtual Flight until released (no lines)."""

    def __init__(self, lines, code=1, text=ERROR_TEXT, wait=None):
        self.lines, self.code, self.text = lines, code, text
        self.wait = not lines if wait is None else wait
        self.go = threading.Event()

    def run(self, options, events):
        events.checks_passed()
        for line in self.lines:
            events.line(line)
        if self.wait:
            self.go.wait(5)
        return self.code, self.text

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


def _statuses(seen):
    return [p for n, p in seen if n == 'status']


def _wait_ended(session, seen, n_end):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if len([p for p in _statuses(seen) if p['state'] in ('ended', 'error')]) >= n_end and session._thread is None:
            return
        time.sleep(0.01)
    raise AssertionError('the fake session did not end')


def test_r1_run_that_ended_by_itself_keeps_its_error_after_the_5_s_check(monkeypatch):
    timers = Timers()
    monkeypatch.setattr(stream.Events, 'timer', timers)
    seen = []
    session = stream.Session(Core(TO_FIRST_FRAME), emit=lambda n, p: seen.append((n, dict(p))), join_s=2.0)
    session.run_session('bridge', [])
    _wait_ended(session, seen, 1)
    assert _statuses(seen)[-1]['state'] == 'error' and len(timers.armed) == 1
    timers.fire()                                       # BRIDGE_CHECK_S after the first frame
    last = _statuses(seen)[-1]
    assert (last['state'], last['text']) == ('error', ERROR_TEXT)
    assert not any(p.get('step_id') == 'sending_check' for p in _statuses(seen))


def test_r1_check_of_an_ended_session_never_lands_in_the_next_session(monkeypatch):
    timers = Timers()
    monkeypatch.setattr(stream.Events, 'timer', timers)
    seen = []
    first = stream.Session(Core(TO_FIRST_FRAME), emit=lambda n, p: seen.append((n, dict(p))), join_s=2.0)
    first.run_session('bridge', [])
    _wait_ended(first, seen, 1)
    waiting = Core(['Goggles 2 / Integra (by USB layout): picture at 100 fps, 32 Mbps, ddagrab + nvenc.'],
                   wait=True)                           # review 28 R3: the plan line begins the Virtual Flight wait
    first._core = waiting                              # Start again in the same window (one Session per window)
    first.run_session('bridge', [])
    try:
        assert _statuses(seen)[-1]['step_id'] == 'looking'
        timers.fire()                                   # session 1's check, 5 s after its first frame
        last = _statuses(seen)[-1]
        assert (last['state'], last['step_id']) == ('waiting', 'looking')
    finally:
        waiting.go.set()
        _wait_ended(first, seen, 2)


def test_r1_check_after_a_stop_emits_nothing(monkeypatch):
    timers = Timers()
    monkeypatch.setattr(stream.Events, 'timer', timers)
    seen = []
    waiting = Core(TO_FIRST_FRAME, code=0, text='', wait=True)     # sends its first frame, then runs until Stop
    session = stream.Session(waiting, emit=lambda n, p: seen.append((n, dict(p))), join_s=2.0)
    session.run_session('bridge', [])
    deadline = time.monotonic() + 5
    while not timers.armed and time.monotonic() < deadline:
        time.sleep(0.01)
    session.clean_stop('stop')
    n = len(_statuses(seen))
    timers.fire()
    assert len(_statuses(seen)) == n and _statuses(seen)[-1]['state'] == 'ended'


def test_r1_check_belongs_to_the_sending_step_it_was_armed_for():
    rec, ev, timers = bridge_run()                      # 'sending' #1, check #1 armed
    ev.line('The USB link ended (Session lost). Waiting for the goggles...')     # -> 'looking'
    ev.line('The picture is back.')                     # 'sending' #2, check #2 armed
    first, second = [fn for _s, fn in timers.armed]
    first()                                             # check #1 fires < 5 s into 'sending' #2: nothing
    assert rec.of('status')[-1]['step_id'] == 'sending'
    second()
    assert rec.of('status')[-1]['step_id'] == 'sending_check'


# u164 I2: after an Integra Stop no text claims the goggles went back; the Goggles 3 path keeps its texts.
BACK = 'back to their own state'


def _stop_texts(kind, monkeypatch):
    monkeypatch.setattr(stream.Events, 'timer', Timers())
    seen = []
    waiting = Core(TO_FIRST_FRAME, code=0, text='', wait=True)
    session = stream.Session(waiting, emit=lambda n, p: seen.append((n, dict(p))), join_s=2.0)
    session.run_session(kind, [])
    time.sleep(0.1)
    result = session.clean_stop('stop')
    texts = [p.get('text', '') for _n, p in seen] + [result.get('text', '') if isinstance(result, dict) else '']
    return seen, result, texts


def test_i2_bridge_stop_never_says_the_goggles_went_back(monkeypatch):
    seen, result, texts = _stop_texts('bridge', monkeypatch)
    assert _statuses(seen)[-1]['state'] == 'ended' and _statuses(seen)[-1]['text'] == 'Stopped.'
    assert not any(BACK in t for t in texts), texts
    assert stream.stop_texts('bridge') == ('Stopping...', 'Stopped.')


def test_i2_goggles3_stop_keeps_its_texts():
    assert stream.stop_texts('goggles3') == (stream.STOPPING_TEXT, stream.STOPPED_TEXT)
    assert BACK in stream.STOPPING_TEXT and BACK in stream.STOPPED_TEXT
