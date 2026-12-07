"""Lane t3-b, review r2: the picture guard as one state machine, every transition one row.

Run state in `_stream_one` (total['picture_state']): NORMAL -> (picture stopped) -> RETRY -> (the retry session
reached the confirmed picture before stop + SHOWN_BACK_S) -> RECOVERED -> (a second stop) -> PictureStopped.
In RETRY any other end of the retry session ends the run with PictureStopped (one new connection, no redeploy);
KeyboardInterrupt, a user quit and the 360 player's quit pass through.

Part A drives `_stream_one` with a scripted fake `session` (exact, fast). Part B runs the real `session` with the
fake receiver/encoder of tests/test_shown_guard.py for the rows that depend on its timing (exactly 30 shown, one
short, a pause in RETRY). No adb, USB or goggles.
"""
import time
from types import SimpleNamespace

import pytest

import deadman
import eyepiece_pc as ep_pc
import test_shown_guard as g

STOPPED, NOT_BACK = ep_pc.PICTURE_STOPPED, ep_pc.PICTURE_NOT_BACK


def R(reason, err='', shown=0, **kw):
    return dict(reason=reason, err=err, shown=shown, sent=200, fps=100, seconds=1.0, goggles_log=[], **kw)


STOP = R('restart', STOPPED, shown=100, stopped_at=123.0)
MORE = R('restart', 'encoder stalled')          # a third session: only reached when the machine allowed it

# name, sessions after the first STOP (dict = result, exception = raised), expected end, sessions run
ROWS = [
    # RETRY: every kind of end before the confirmed picture -> PictureStopped, 2 sessions (one new connection)
    ('retry lost, nothing shown', [R('lost', 'closed'), MORE], 'stopped', 2),
    ('retry lost after 1 shown (G3)', [R('lost', 'closed', 1), MORE], 'stopped', 2),
    ('retry lost after 29 shown', [R('lost', 'closed', 29), MORE], 'stopped', 2),
    ('retry encoder stalled, nothing shown', [R('restart', 'encoder stalled'), MORE], 'stopped', 2),
    ('retry encoder stalled after 5 shown (G2)', [R('restart', 'encoder stalled', 5), MORE], 'stopped', 2),
    ('retry pile-up guard', [R('restart', 'pile-up guard', 3), MORE], 'stopped', 2),
    ('retry idr over cap', [R('restart', 'idr over cap'), MORE], 'stopped', 2),
    ('retry better capture', [R('restart', 'better capture', 10), MORE], 'stopped', 2),
    ('retry no keyframe after drop', [R('restart', 'no keyframe after drop', 2), MORE], 'stopped', 2),
    ('retry blind', [R('blind', '', 10), MORE], 'stopped', 2),
    ('retry ffmpeg ended by itself', [R('ended', 'ffmpeg exited 1'), MORE], 'stopped', 2),
    ('retry 360 player died', [R('ended', ep_pc.PLAYER360_STOPPED + ': crash', 4), MORE], 'stopped', 2),
    ('retry deadline, nothing shown', [R('restart', NOT_BACK), MORE], 'stopped', 2),
    ('retry deadline, one frame short (29)', [R('restart', NOT_BACK, 29), MORE], 'stopped', 2),
    ('retry deadline, 30 counted after it', [R('restart', NOT_BACK, 30), MORE], 'stopped', 2),
    ('stop at a reconnect: retry cannot connect', [ep_pc.GogglesLost('refused'), MORE], 'stopped', 2),
    ('retry encoder error', [ep_pc.StreamError('encoder failed\nmore'), MORE], 'stopped', 2),
    ('retry other exception', [RuntimeError('boom'), MORE], 'stopped', 2),
    # pass through in RETRY
    ('retry KeyboardInterrupt', [KeyboardInterrupt(), MORE], 'kbi', 2),
    ('retry user quit (360 player quit)', [R('player quit', '', 3), MORE], 'done', 2),
    # RETRY -> RECOVERED (exactly the threshold)
    ('success at 30 then lost: normal GogglesLost', [R('lost', 'closed', 30, back=True), MORE], 'lost', 2),
    ('success at 30 then stop in the same session', [R('restart', STOPPED, 30, back=True), MORE], 'stopped', 2),
    ('recovered, restart, then a second stop', [R('restart', 'encoder stalled', 500, back=True), STOP, MORE],
     'stopped', 3),
    # review r3 R1: 30 acked, then the connection closed before the session printed `picture back:` -> no promotion
    ('ack 30 then close, no picture back line', [R('lost', 'closed', 30), MORE], 'stopped', 2),
    ('500 shown, no picture back line', [R('restart', 'encoder stalled', 500), MORE], 'stopped', 2),
]


class Back:
    """A session that printed `picture back:` and then raised `e`."""

    def __init__(self, e):
        self.e = e


def run_rows(monkeypatch, first, script):
    calls, back = [], []
    items = [first] + script

    def fake_session(args, ffmpeg, capture, encoder, fps):
        calls.append(1)
        back.append((args.shown_back_s, args.shown_back_from))
        it = items[len(calls) - 1]
        if isinstance(it, Back):
            args.picture_back, it = True, it.e
        elif isinstance(it, dict) and it.get('back'):
            args.picture_back = True          # what session does next to the `picture back:` line
        if isinstance(it, BaseException):
            raise it
        return dict(it)
    monkeypatch.setattr(ep_pc, 'session', fake_session)
    monkeypatch.setattr(ep_pc.time, 'sleep', lambda s: None)
    args = SimpleNamespace(fps=100, frames=0, gpu_paths=None)
    total, log = dict(sent=0, shown=0, sessions=0), []
    try:
        out = ep_pc._stream_one(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', total, [], log.append)
    except BaseException as e:      # noqa: BLE001 - the row reads it
        out = e
    return out, calls, back, total, log


@pytest.mark.parametrize('name,script,end,sessions', ROWS, ids=[r[0] for r in ROWS])
def test_transition(monkeypatch, name, script, end, sessions):
    out, calls, back, total, log = run_rows(monkeypatch, STOP, script)
    assert len(calls) == sessions, (name, len(calls), log)
    assert back[0] == (None, None) and back[1] == (ep_pc.SHOWN_BACK_S, 123.0), back
    if end == 'stopped':
        assert isinstance(out, ep_pc.PictureStopped) and str(out) == ep_pc.PICTURE_STOPPED_TEXT, (out, log)
    elif end == 'kbi':
        assert isinstance(out, KeyboardInterrupt), out
    elif end == 'done':
        assert out is False and total.get('done'), (out, total)
    elif end == 'lost':
        assert isinstance(out, ep_pc.GogglesLost) and total['picture_state'] == ep_pc.PICTURE_RECOVERED, (out, total)
    if sessions == 3:
        assert back[2] == (None, 123.0), back                   # RECOVERED: no retry window, no second retry
    ex = script[0]
    if end == 'stopped' and isinstance(ex, Exception):
        # the real cause stays in the log: type and first line
        first = str(ex).splitlines()[0]
        assert any(type(ex).__name__ + ': ' + first in ln for ln in log), log
        assert out.__cause__ is ex
    if end == 'stopped' and isinstance(ex, dict) and total['picture_state'] == ep_pc.PICTURE_RETRY:
        assert any('did not come back' in ln and ex['reason'] in ln for ln in log), log
    assert sum('Connecting once more' in ln for ln in log) == 1, log      # one retry line, never another


def test_normal_restart_before_the_stop_does_not_use_up_the_retry(monkeypatch):
    # NORMAL: a generic reconnect, then the stop in the new session -> RETRY -> its end -> PictureStopped
    first = R('restart', 'encoder stalled', 100)
    out, calls, back, total, log = run_rows(monkeypatch, first, [STOP, R('lost', 'closed'), MORE])
    assert isinstance(out, ep_pc.PictureStopped) and len(calls) == 3, (out, log)
    assert [b[0] for b in back] == [None, None, ep_pc.SHOWN_BACK_S], back


def test_exception_after_picture_back_keeps_its_own_cause(monkeypatch):
    # review r3 R2: the retry session printed `picture back:`, then failed: the failure itself, not a failed retry
    boom = RuntimeError('autotune step failed')
    out, calls, back, total, log = run_rows(monkeypatch, STOP, [Back(boom), MORE])
    assert out is boom and len(calls) == 2, (out, log)
    assert total['picture_state'] == ep_pc.PICTURE_RECOVERED, total
    assert not any('did not come back' in ln for ln in log), log


def test_new_run_after_a_run_that_ended_in_retry_starts_clean(monkeypatch):
    # review r3 R1 (b): deadman.run_stream drives one run; the helper never carries RETRY into the next run
    import types
    monkeypatch.setattr(deadman, 'progress', lambda: None)
    seen = []

    def run_ends_in_retry(args):
        args.on_stats(STOPPED + ': the goggles showed no new frame for 5 s while the PC kept sending')
        assert deadman.in_picture_retry()
        raise ep_pc.PictureStopped(ep_pc.PICTURE_STOPPED_TEXT)

    def next_run(args):
        seen.append(deadman.in_picture_retry())
        return {'sent': 0, 'shown': 0}

    def fake(run):
        return types.SimpleNamespace(utf8_line_output=lambda: None, run=run,
                                     parse_args=lambda argv: types.SimpleNamespace(on_stats=lambda *a, **k: None))
    with pytest.raises(ep_pc.PictureStopped):
        deadman.run_stream(fake(run_ends_in_retry), [])
    assert deadman.in_picture_retry()                   # the run ended in RETRY
    deadman.run_stream(fake(next_run), [])
    assert seen == [False], seen


# ---- Part B: the real session (timing) ----

class PauseOnRetry:
    """Health monitor that pauses the stream from the retry connection on (a pause that begins in RETRY)."""

    def __init__(self, rx):
        self.rx, self.health = rx, 'ok'

    @property
    def paused(self):
        return self.rx.conns >= 2


@pytest.mark.parametrize('name,retry_rule,pause,stops,backs', [
    ('success at exactly 30, then a second stop', g.ack_first(30), False, 2, 1),
    ('one frame short (29): deadline', g.ack_first(29), False, 1, 0),
    ('pause begins in RETRY: deadline not extended', g.ack_first(10 ** 9), True, 1, 0),
])
def test_real_session_rows(monkeypatch, name, retry_rule, pause, stops, backs):
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 1.0)
    monkeypatch.setattr(ep_pc, 'SHOWN_BACK_S', 3.0)
    rx = g.AckReceiver([g.ack_first(50), retry_rule], life_s=25)
    args, lines = g.make_args(monkeypatch, rx)
    if pause:
        args.health_monitor = PauseOnRetry(rx)
    t0 = time.monotonic()
    box, log, total, took = g.stream_one(args, rx, 15)
    e = box.get('e')
    assert isinstance(e, ep_pc.PictureStopped), (name, e, log[-3:], lines[-3:])
    assert rx.conns == 2, (name, rx.conns)
    assert len(g.stopped_lines(lines)) == stops, (name, lines)
    assert sum(ln.startswith(ep_pc.PICTURE_BACK + ':') for ln in lines) == backs, (name, lines)
    assert time.monotonic() - t0 < 12, took
    if not backs:
        assert any(NOT_BACK in ln for ln in log), log
    # keep-alive: from the stop to `picture back` (or the end) only real `shown` growth is progress
    sp = deadman.ShownProgress()
    i = next(i for i, ln in enumerate(lines) if ln.startswith(STOPPED + ':'))
    for ln in lines[i:]:
        if ln.startswith(ep_pc.PICTURE_BACK + ':'):
            break
        if sp(ln):
            assert 'dropped' in ln and 'paused False' in ln, ln
