"""Lane t3-b, review r1 (chat 19): the reviewer's adversary tests F1, F2 moved into the lane, plus the cases the fixes
add. After a picture stop the run makes at most ONE new connection, and that session ending without a shown frame,
for any reason, ends the run with PictureStopped (never GogglesLost: the launcher would redeploy and start a new run).

Harness: tests/test_shown_guard.py (fake receiver, fake encoder). No adb, USB or goggles.
"""
import sys

import deadman
import eyepiece_pc as ep_pc
import test_shown_guard as g

ENC2 = r'''
import sys, time
AU = b'\x00\x00\x00\x01\x09\x10' + b'\x00\x00\x00\x01\x65' + b'\x88' * 200
out = sys.stdout.buffer
if sys.argv[1] == 'silent':
    time.sleep(60)
while True:
    out.write(AU)
    out.flush()
    time.sleep(0.01)
'''


class LostOnRetry(g.AckReceiver):
    """Connection 1 acks its first 50 frames, then none (#76). Connection 2 (the one retry) is closed at once:
    the hung receiver no longer serves (adb forward connects, the far side is gone)."""

    def _serve(self, conn, rule):
        if self.conns >= 2:
            return
        super()._serve(conn, rule)


def after_stop(lines):
    i = next(i for i, ln in enumerate(lines) if ln.startswith('picture stopped:'))
    return lines[i:]


def test_F1_retry_connection_lost_is_PictureStopped_not_GogglesLost(monkeypatch):
    # reviewer r1, major 1: retry session ends 'lost' -> was GogglesLost -> launcher redeploy loop
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 1.0)
    rx = LostOnRetry([g.ack_first(50), g.never], life_s=20)
    args, lines = g.make_args(monkeypatch, rx)
    box, log, total, took = g.stream_one(args, rx, 10)
    e = box.get('e')
    assert g.stopped_lines(lines), (lines[-5:], log[-5:])
    assert isinstance(e, ep_pc.PictureStopped), ('after a picture stop the run must end with PictureStopped, got %r'
                                                 % (e,), log[-5:])
    assert rx.conns == 2, rx.conns


def test_F1b_retry_cannot_connect_is_PictureStopped(monkeypatch):
    # the retry's create_connection fails inside session (GogglesLost raised there): still PictureStopped
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 1.0)
    real, calls = ep_pc.socket.create_connection, {'n': 0}

    def connect(*a, **k):
        calls['n'] += 1
        if calls['n'] >= 2:
            raise ConnectionRefusedError('refused (test)')
        return real(*a, **k)
    monkeypatch.setattr(ep_pc.socket, 'create_connection', connect)
    rx = g.AckReceiver([g.ack_first(50), g.never], life_s=20)
    args, lines = g.make_args(monkeypatch, rx)
    box, log, total, took = g.stream_one(args, rx, 10)
    e = box.get('e')
    assert isinstance(e, ep_pc.PictureStopped), (e, log[-5:])
    assert isinstance(e.__cause__, ep_pc.GogglesLost), e.__cause__
    assert calls['n'] == 2 and took < 10, (calls, took)


def test_F2_retry_sessions_that_restart_before_a_frame_reconnect_without_bound(monkeypatch):
    # reviewer r1, major 2: the retry's encoder delivers nothing -> 'encoder stalled' at STALL_S < SHOWN_BACK_S ->
    # was a generic restart with a fresh window each time. Now: one retry connection, then PictureStopped.
    calls = {'n': 0}

    def enc(*a, **k):
        calls['n'] += 1
        return [sys.executable, '-c', ENC2, 'steady' if calls['n'] == 1 else 'silent']
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 1.0)
    monkeypatch.setattr(ep_pc, 'SHOWN_BACK_S', 3.0)
    monkeypatch.setattr(ep_pc, 'STALL_S', 1.0)
    rx = g.AckReceiver([g.ack_first(50), g.never], life_s=20)
    args, lines = g.make_args(monkeypatch, rx)
    monkeypatch.setattr(ep_pc, 'encoder_command', enc)
    box, log, total, took = g.stream_one(args, rx, 10)
    conns = rx.conns
    assert g.stopped_lines(lines), (lines[-5:], log[-5:])
    assert conns <= 2, 'after a picture stop the run made %d connections (one retry allowed); log %r' % (
        conns, log[-4:])
    assert isinstance(box.get('e'), ep_pc.PictureStopped), (box, log[-4:])
    # keep-alive: the restart lines of the retry have no `shown` counter (stats_progress says True), so the bound
    # comes from the sender: the run ends, the lines that feed the keep-alive after the stop are few and finite
    sp = deadman.ShownProgress()
    fed = [ln for ln in after_stop(lines) if sp(ln)]
    assert len(fed) <= 3 and took < 8, (fed, took)


def test_F2b_picture_not_back_counts_from_the_stop(monkeypatch):
    # the retry window starts at the picture stop, not at the retry session's own start
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 1.0)
    monkeypatch.setattr(ep_pc, 'SHOWN_BACK_S', 2.0)
    rx = g.AckReceiver([g.ack_first(50), g.never], life_s=20)
    args, lines = g.make_args(monkeypatch, rx)
    box, log, total, took = g.stream_one(args, rx, 12)
    assert isinstance(box.get('e'), ep_pc.PictureStopped), (box, log[-4:])
    assert args.shown_back_from == total['picture_stop_at'] and args.shown_back_from is not None
    assert rx.conns == 2 and total['sessions'] == 2, (rx.conns, total)


def test_e_drop_just_before_an_encoder_gap_is_not_a_stopped_picture(monkeypatch):
    # reviewer r1, minor: frames 51-60 not acked (dropped), then 3 s of encoder silence, then frames that are acked.
    # The window started at frame 51; the guard fired at the first frame after the gap, before its ack could arrive
    # (SHOWN_STALL_S 2.5 < gap 3 s). r2: no gap restart any more (SHOWN_GAP_S removed, it hid G1); the evidence
    # must be an unshown frame sent between SHOWN_ACK_S and SHOWN_STALL_S ago, and frames 51-60 are older.
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 2.5)
    rx = g.AckReceiver([lambda k: k <= 50 or k > 60], life_s=6.5)
    args, lines = g.make_args(monkeypatch, rx, mode='gap')
    r = ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)
    assert r['sent'] >= 150 and r['shown'] >= 100, (r['sent'], r['shown'])
    assert g.stopped_lines(lines) == [] and r['reason'] == 'lost', (r['reason'], r['err'], lines[-3:])


# ---- review r2 (C:/dev/ggl-wt/review-19/test_t3b_adversary_r2.py), copied as is: G1, G2, G3 ----

# bursts: 50 frames at 100/s, then 2.1 s without a frame (> SHOWN_GAP_S 2.0, < STALL_S 5.0), for ever
ENC_BURSTY = r'''
import sys, time
AU = b'\x00\x00\x00\x01\x09\x10' + b'\x00\x00\x00\x01\x65' + b'\x88' * 200
out = sys.stdout.buffer
n = 0
while True:
    out.write(AU)
    out.flush()
    n += 1
    time.sleep(2.1 if n % 50 == 0 else 0.01)
'''

# invocation 1: steady 100/s; every later invocation: 5 frames, then silent (encoder stall, the #76 setting)
ENC_COUNTED = r'''
import os, sys, time
AU = b'\x00\x00\x00\x01\x09\x10' + b'\x00\x00\x00\x01\x65' + b'\x88' * 200
out = sys.stdout.buffer
path = sys.argv[1]
n = int(open(path).read()) if os.path.exists(path) else 0
open(path, 'w').write(str(n + 1))
k = 0
while True:
    if n >= 1 and k >= 5:
        time.sleep(60)
    out.write(AU)
    out.flush()
    k += 1
    time.sleep(0.01)
'''


class OneFrameThenClose(g.AckReceiver):
    """Connection 1: acks 50 frames, then none (#76). Connection 2 (the retry): decodes the first IDR of the new
    stream (one EP_FRAME), then the hung receiver closes the connection."""

    def _serve(self, conn, rule):
        if self.conns >= 2:
            rule = g.ack_first(1)
            rd, k = g.ep.Reader(), 0
            conn.settimeout(0.2)
            while self._live():
                try:
                    data = conn.recv(1 << 16)
                except OSError:
                    continue
                for mtype, _f, payload in rd.feed(data):
                    if mtype == g.ep.EP_VIDEO:
                        k += 1
                        if rule(k):
                            pts = g.ep._VIDEO.unpack_from(payload, 0)[0]
                            conn.sendall(g.ep.header(g.ep.EP_FRAME, g.ep._FRAME.size)
                                         + g.ep._FRAME.pack(pts, 1, 1001, 900, 0, 0, 0))
                        elif k >= 3:
                            return          # close: the far side is gone
            return
        super()._serve(conn, rule)


def test_G1_gaps_over_SHOWN_GAP_S_postpone_the_alarm_for_ever(monkeypatch):
    # r2 major B: after the confirmed picture the goggles show nothing more; the PC sends bursts with 2.1 s gaps
    # (GPU-starved encoder, the #76 setting). Every gap restarted the 5 s window: no 'picture stopped' line.
    rx = g.AckReceiver([g.ack_first(50)], life_s=14)
    args, lines = g.make_args(monkeypatch, rx)
    monkeypatch.setattr(ep_pc, 'encoder_command', lambda *a, **k: [sys.executable, '-c', ENC_BURSTY])
    r = ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)
    rx.close()
    # adapted from the reviewer's `sent >= 200`: that held only while the guard never fired; now it ends the
    # session at the third burst (about 101 frames sent)
    assert r['shown'] == 50 and r['sent'] > 50 + 40, (r['shown'], r['sent'])
    assert g.stopped_lines(lines), ('sent %d frames over %.1f s after the last shown one, guard never fired (%s)'
                                    % (r['sent'] - 50, r['seconds'], r['reason']))


def test_G2_one_shown_frame_in_the_retry_reopens_the_restart_loop(monkeypatch, tmp_path):
    # r2 major A: the retry shows ONE frame, then the encoder stalls -> was a generic restart, connection after
    # connection. Rule: at most one new connection after a picture stop unless the retry reached the confirmed picture.
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 1.0)
    monkeypatch.setattr(ep_pc, 'SHOWN_BACK_S', 3.0)
    monkeypatch.setattr(ep_pc, 'STALL_S', 1.0)
    rx = g.AckReceiver([g.ack_first(50), g.ack_first(1)], life_s=30)
    args, lines = g.make_args(monkeypatch, rx)
    cnt = str(tmp_path / 'n.txt')
    monkeypatch.setattr(ep_pc, 'encoder_command', lambda *a, **k: [sys.executable, '-c', ENC_COUNTED, cnt])
    box, log, total, took = g.stream_one(args, rx, 10)
    assert g.stopped_lines(lines), lines[-4:]
    assert rx.conns <= 2, ('%d new connections in 10 s after one picture stop; end: %r' % (rx.conns, box.get('e')),
                           log[-3:])


def test_G3_retry_shows_one_frame_then_lost_is_a_redeploy(monkeypatch):
    # r2 major A, second door: picture stop -> retry shows one frame -> the receiver closes -> was GogglesLost ->
    # the launcher redeploys (reach_service_mode + deploy) and starts a new run with a fresh `total`.
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 1.0)
    rx = OneFrameThenClose([g.ack_first(50), g.never], life_s=20)
    args, lines = g.make_args(monkeypatch, rx)
    box, log, total, took = g.stream_one(args, rx, 10)
    assert g.stopped_lines(lines), lines[-4:]
    e = box.get('e')
    assert not isinstance(e, ep_pc.GogglesLost), ('after a picture stop the run ended with %r: the launcher '
                                                  'redeploys' % (e,), total)
    assert isinstance(e, ep_pc.PictureStopped), e
