"""Lane t3-b stage 1 (#76): the sender notices that the goggles stopped showing frames after the first confirmed
picture, says so, connects once more and then ends the run with `PictureStopped(StreamError)`.

A fake receiver (TCP) acks EP_VIDEO with EP_FRAME by a per-connection rule; a fake encoder (a Python child, see ENC)
writes H.264-shaped access units. session() and _stream_one() are the product's own. No adb, USB or goggles.
"""
import socket
import sys
import threading
import time
from types import SimpleNamespace

import eyepiece_pc as ep_pc

ep = ep_pc.ep

# fake encoder: 100 IDR access units per second; 'gap' = 60 of them, 3 s of silence, 300 at once, then 100/s again
ENC = r'''
import sys, time
AU = b'\x00\x00\x00\x01\x09\x10' + b'\x00\x00\x00\x01\x65' + b'\x88' * 200
out = sys.stdout.buffer
mode = sys.argv[1]
n = 0
while True:
    if mode == 'gap' and n == 60:
        out.flush()
        time.sleep(3.0)
        out.write(AU * 300)
        n += 300
    out.write(AU)
    out.flush()
    n += 1
    time.sleep(0.01)
'''


class AckReceiver:
    """Accepts connections one after another; connection i answers its k-th EP_VIDEO with an EP_FRAME when
    `rules[min(i, last)](k)` is true. Everything closes `life_s` after the start (or at close())."""

    def __init__(self, rules, life_s):
        self.rules = rules
        self.end = time.monotonic() + life_s
        self.conns = 0
        self.stop = threading.Event()
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.srv.settimeout(0.2)
        self.port = self.srv.getsockname()[1]
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _live(self):
        return not self.stop.is_set() and time.monotonic() < self.end

    def _run(self):
        with self.srv:
            while self._live():
                try:
                    conn, _ = self.srv.accept()
                except socket.timeout:
                    continue
                rule = self.rules[min(self.conns, len(self.rules) - 1)]
                self.conns += 1
                with conn:
                    self._serve(conn, rule)

    def _serve(self, conn, rule):
        conn.settimeout(0.2)
        rd, k = ep.Reader(), 0
        while self._live():
            try:
                data = conn.recv(1 << 16)
            except socket.timeout:
                continue
            except OSError:
                return
            if not data:
                return
            for mtype, _flags, payload in rd.feed(data):
                if mtype != ep.EP_VIDEO:
                    continue
                k += 1
                if rule(k):
                    pts = ep._VIDEO.unpack_from(payload, 0)[0]
                    t = int(time.perf_counter() * 1e6)
                    try:
                        conn.sendall(ep.header(ep.EP_FRAME, ep._FRAME.size)
                                     + ep._FRAME.pack(pts, t, t + 1000, 900, 0, 0, 0))
                    except OSError:
                        return

    def close(self):
        self.stop.set()
        self.thread.join(timeout=3)


def ack_first(n):
    return lambda k: k <= n


def never(k):
    return False


def make_args(monkeypatch, rx, mode='steady', **extra):
    monkeypatch.setattr(ep_pc, 'encoder_command', lambda *a, **k: [sys.executable, '-c', ENC, mode])
    lines = []
    args = SimpleNamespace(source='desktop', mbit=40, display=0, keyframe_seconds=1, frames=0, fps=100,
                           host='127.0.0.1', port=rx.port, headtrack=False, opentrack_port=0, gpu_paths=None,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None, quiet=True)
    for k, v in extra.items():
        setattr(args, k, v)
    return args, lines


def stream_one(args, rx, bound_s):
    """_stream_one in a thread; after `bound_s` the receiver closes (old code then ends with GogglesLost)."""
    box, log, total = {}, [], dict(sent=0, shown=0, sessions=0)

    def go():
        try:
            box['r'] = ep_pc._stream_one(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', total, [], log.append)
        except BaseException as e:      # noqa: BLE001 - the test reads it
            box['e'] = e
    th = threading.Thread(target=go, daemon=True)
    t0 = time.monotonic()
    th.start()
    th.join(bound_s)
    took = time.monotonic() - t0
    rx.close()
    th.join(10)
    return box, log, total, took


def stopped_lines(lines):
    return [ln for ln in lines if ln.startswith('picture stopped:')]


def test_a_picture_stops_after_confirmation_one_retry_then_PictureStopped(monkeypatch):
    # sim17 missing check 1, with the shipped numbers: 50 frames shown, then the goggles show nothing more
    assert (ep_pc.SHOWN_STALL_S, ep_pc.SHOWN_BACK_S) == (5.0, 10.0)
    rx = AckReceiver([ack_first(50), never], life_s=60)
    args, lines = make_args(monkeypatch, rx)
    box, log, total, took = stream_one(args, rx, bound_s=5 + 10 + 6)
    e = box.get('e')
    assert isinstance(e, ep_pc.PictureStopped) and isinstance(e, ep_pc.StreamError), (box, lines[-3:], log)
    assert str(e) == ep_pc.PICTURE_STOPPED_TEXT
    assert took < 5 + 10 + 5, took
    assert stopped_lines(lines) == ['picture stopped: the goggles showed no new frame for 5 s while the PC kept '
                                    'sending'], lines
    assert total['sessions'] == 2 and rx.conns == 2, (total, rx.conns)        # one retry, no reconnect loop
    assert any('Connecting once more' in ln for ln in log), log


def test_a2_second_stop_in_the_run_ends_it_without_another_retry(monkeypatch):
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 1.0, raising=False)
    rx = AckReceiver([ack_first(50), ack_first(50), ack_first(10 ** 9)], life_s=30)
    args, lines = make_args(monkeypatch, rx)
    box, log, total, took = stream_one(args, rx, bound_s=12)
    assert isinstance(box.get('e'), ep_pc.PictureStopped), (box, log)
    assert len(stopped_lines(lines)) == 2 and total['sessions'] == 2, (lines, total)


def test_b_encoder_silence_then_a_burst_is_not_a_stopped_picture(monkeypatch):
    # sim17 missing check 4: 3 s with no picture from the encoder, then 300 at once; the goggles ack every frame.
    # A guard that counted time since `shown` last grew (instead of since an unshown frame was sent) fires here
    # with SHOWN_STALL_S = 2 (control by mutation)
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 2.0, raising=False)
    rx = AckReceiver([ack_first(10 ** 9)], life_s=6.5)
    args, lines = make_args(monkeypatch, rx, mode='gap')
    r = ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)
    assert r['sent'] >= 150 and r['shown'] >= 100, (r['sent'], r['shown'])
    assert r['reason'] == 'lost' and 'picture' not in r['err'], r
    assert stopped_lines(lines) == [], lines


def test_c_health_pause_then_resume_is_silent(monkeypatch):
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 1.0, raising=False)
    monitor = SimpleNamespace(paused=False, health='ok')
    state = {'resumed': False}

    def resume():
        monitor.paused, state['resumed'] = False, True

    def rule(k):
        if k == 80:            # the goggles stopped acking at 51; 0.3 s later the PC pauses (health) for 3 s
            monitor.paused = True
            threading.Timer(3.0, resume).start()
        return k <= 50 or state['resumed']
    rx = AckReceiver([rule], life_s=6.5)
    args, lines = make_args(monkeypatch, rx, health_monitor=monitor)
    r = ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)
    assert state['resumed'] and r['shown'] > 100, (state, r['shown'])
    assert r['reason'] == 'lost' and stopped_lines(lines) == [], (r['reason'], r['err'], lines)


class PausedPlayer:
    """The 360 player's surface for session(); `paused` is its own pause (the space key)."""

    def __init__(self, *a, **k):
        self.info, self.error, self.paused, self.predict_ms = 'known', None, False, 50.0
        self.quit_requested = threading.Event()

    def input_args(self):
        return []

    def start(self, stdin, keys=False, pos_s=0.0):
        pass

    def capture_time(self, n):
        return None

    @property
    def alive(self):
        return True

    def media_time(self):
        return 0.0

    def status_line(self):
        return '360: fake'

    def stop(self):
        pass


def test_c2_360_player_pause_is_silent(monkeypatch):
    # in its own pause the player keeps rendering (the head turns), the encoder keeps sending; no acks then
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 1.0, raising=False)
    players = []

    def factory(*a, **k):
        players.append(PausedPlayer())
        return players[-1]

    def rule(k):
        if k == 51:
            players[0].paused = True
        return k <= 50
    rx = AckReceiver([rule], life_s=4.0)
    args, lines = make_args(monkeypatch, rx, play360='pano.mp4', fov360=70.0, predict360_ms='auto',
                            play360_info='known', player360_factory=factory)
    r = ep_pc.session(args, 'ffmpeg', ep_pc.PIPE360, 'h264_nvenc', 100)
    assert players and players[0].paused and r['sent'] > 200, (players, r['sent'])
    assert r['reason'] == 'lost' and stopped_lines(lines) == [], (r['reason'], r['err'], lines)


def test_d_before_confirmation_only_blind(monkeypatch):
    monkeypatch.setattr(ep_pc, 'SHOWN_STALL_S', 0.5, raising=False)
    rx = AckReceiver([ack_first(10)], life_s=10)
    args, lines = make_args(monkeypatch, rx, blind_seconds=1.5)
    r = ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)
    rx.close()
    assert r['reason'] == 'blind' and r['shown'] == 10, (r['reason'], r['shown'], r['err'])
    assert 'picture' not in r['err'] and stopped_lines(lines) == [], (r['err'], lines)
