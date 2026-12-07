"""Train 1.6.1, lane u161-f1 fix round 1: the two requests of lane u161-ux to gui/stream.py.

(a) the "at the moment" log lines of gui.texts.AT_THE_MOMENT begin a status step whose hint is texts.SWITCH_ON_HINT
    (the window then says "Switch the goggles on"); (b) the Goggles 2 consent refusal carries
    `code: 'goggles2_needs_consent'` on `session_end` and the end `status`. gui/texts.py is u161-ux's file: on this
branch alone stream.py stands in with the same names. Fakes only; no launcher, no goggles.
"""
import importlib.util
import threading
import time

from gui import stream

from test_gui_bridge_steps import Rec

G3_LINE = '  The goggles are connected but not answering yet (they may still be starting up). Waiting...'
BRIDGE_ROW = "[bridge] {'event': 'session_lost', 'message': 'Control handshake timed out'}"
BRIDGE_SAY = 'The USB link ended (Control handshake timed out). Waiting for the goggles...'
CONSENT_ROW = "[bridge] {'event': 'refused', 'code': 'goggles2_needs_consent', 'identity': 'E3T ZV900 AC SIM'}"
CONSENT_TEXT = ('These are DJI Goggles 2 (experimental): open the Goggles screen and confirm the risk box '
                'first.')                                       # bridge_goggles2.GOGGLES2_CONSENT_TEXT


def _events(kind):
    rec = Rec()
    ev = stream.Events(rec, kind)
    ev.timer = lambda s, fn: type('T', (), {'daemon': False, 'start': lambda self: None})()
    ev.status('starting')
    ev.checks_passed()
    return rec, ev


def test_a_at_the_moment_lines_say_switch_the_goggles_on():
    if importlib.util.find_spec('gui.texts') is not None:       # after the u161-ux merge: its very objects
        from gui import texts
        assert stream.texts is texts
    hint = stream.texts.SWITCH_ON_HINT
    assert hint.startswith('Switch the goggles on')
    assert [h for _p, h in stream.texts.AT_THE_MOMENT] == [hint, hint]
    rec, ev = _events('picture')                                 # Goggles 3
    ev.line(G3_LINE)
    last = rec.of('status')[-1]
    assert (last['state'], last['step_id'], last['hint'], last['usual_s']) == ('waiting', 'switch_on', hint, 1)
    ev.line('Goggles found on USB. Switching to service mode...')
    assert rec.of('status')[-1]['step_id'] == 'service'          # the next milestone takes over as before
    rec, ev = _events('bridge')                                  # Integra / Goggles 2
    ev.line(BRIDGE_ROW)
    n = len(rec.of('status'))
    ev.line(BRIDGE_SAY)                                          # the same moment, said once more: no new step
    last = rec.of('status')[-1]
    assert len(rec.of('status')) == n
    assert (last['state'], last['step_id'], last['hint'], last['usual_s']) == ('waiting', 'switch_on', hint, 1)
    ev.line('On the goggles, open More > DJI Virtual Flight')
    assert rec.of('status')[-1]['step_id'] == 'looking'


class Core:
    def __init__(self, lines, text):
        self.lines, self.text = lines, text

    def run(self, options, events):
        events.checks_passed()
        for line in self.lines:
            events.line(line)
        return 1, self.text

    def begin_stop(self):
        pass

    def request_stop(self):
        return 'sent'

    def interrupt(self, th):
        pass

    def stop_once(self):
        pass

    def web360_stop(self):
        pass


def _run(lines, text):
    seen = []
    session = stream.Session(Core(lines, text), emit=lambda n, p: seen.append((n, dict(p))), join_s=2.0)
    session.run_session('bridge', [])
    deadline = time.monotonic() + 5
    while (session._thread is not None or not any(n == 'session_end' for n, _p in seen)) \
            and time.monotonic() < deadline:
        time.sleep(0.01)
    end = [p for n, p in seen if n == 'session_end']
    status = [p for n, p in seen if n == 'status']
    assert end, 'the fake session did not end'
    return end[-1], status[-1]


def test_b_consent_refusal_carries_its_code_on_session_end_and_status():
    for lines, text in (([CONSENT_ROW], CONSENT_TEXT),            # the run-log row of the refusal
                        ([], CONSENT_TEXT)):                       # only the refusal sentence reached the end
        end, status = _run(lines, text)
        assert end['code'] == status['code'] == 'goggles2_needs_consent'
        assert status['state'] == 'error' and end['text'] == text
    end, status = _run(['READY: the first frame was sent to the goggles'], 'Capture ended.')
    assert 'code' not in end and 'code' not in status            # any other end: no code


def test_b_consent_code_is_also_given_by_a_stop_that_ends_the_refused_run():
    seen, release = [], threading.Event()

    class Waiting(Core):
        def run(self, options, events):
            events.checks_passed()
            events.line(CONSENT_ROW)
            release.wait(5)
            return 1, CONSENT_TEXT

        def interrupt(self, th):
            release.set()
    session = stream.Session(Waiting([], CONSENT_TEXT), emit=lambda n, p: seen.append((n, dict(p))), join_s=2.0)
    session.run_session('bridge', [])
    session.clean_stop('stop')
    end = [p for n, p in seen if n == 'session_end'][-1]
    assert end['code'] == 'goggles2_needs_consent'
