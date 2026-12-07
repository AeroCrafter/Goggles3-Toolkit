"""train-1 D6: coming back from a pause (idle or health) continues the same session.

G8 run B: the idle dim ended, the sender waited for a keyframe that never came, logged
"no keyframe after drop", the session ended as 'lost' and the whole receiver was deployed again.
Here a fake ffmpeg (1 IDR a second, P slices between, a noisy stderr as with ddagrab) and a fake
receiver that records every video message with its time; session() is the product's own.
"""
import socket
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import ep_protocol as ep
import eyepiece_pc as ep_pc

FAKE = str(Path(__file__).resolve().parent / 'fake_ffmpeg_d1.py')
DARK = b'\x00\x00\x00\x01\x65DARKFRAME'


class Receiver:
    def __init__(self, life_s):
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.life_s = life_s
        self.msgs = []           # (t, kind) kind = 'dark' / 'key' / 'p'
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        conn, _ = self.srv.accept()
        conn.settimeout(0.2)
        rd = ep.Reader()
        end = time.perf_counter() + self.life_s
        while time.perf_counter() < end:
            try:
                b = conn.recv(1 << 16)
            except socket.timeout:
                continue
            except OSError:
                break
            if not b:
                break
            now = time.perf_counter()
            for mtype, flags, payload in rd.feed(b):
                if mtype == ep.EP_VIDEO:
                    kind = 'dark' if b'DARKFRAME' in payload else ('key' if flags & ep.EP_FLAG_KEY else 'p')
                    self.msgs.append((now, kind))
        conn.shutdown(socket.SHUT_RDWR)
        conn.close()
        self.srv.close()


class Pause:
    """Stands in for IdleWatch / HealthMonitor: paused between two times after the start."""

    def __init__(self, start_s, end_s):
        self.t0 = time.perf_counter()
        self.start_s, self.end_s = start_s, end_s
        self.health = 'ok'
        self.ended_at = None

    @property
    def paused(self):
        dt = time.perf_counter() - self.t0
        on = self.start_s <= dt < self.end_s
        if not on and dt >= self.end_s and self.ended_at is None:
            self.ended_at = time.perf_counter()
        return on

    def poll(self, now=None):
        return False

    def pose(self, *a):
        pass

    def thumb(self, *a):
        pass


def run(monkeypatch, which):
    monkeypatch.setattr(ep_pc, 'encoder_command', lambda *a, **k: [sys.executable, FAKE, 'gop'])
    rx = Receiver(7.0)
    lines = []
    pause = Pause(1.5, 3.5)
    args = SimpleNamespace(source='desktop', mbit=40, display=0, keyframe_seconds=1, frames=0,
                           host='127.0.0.1', port=rx.port, headtrack=False, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None)
    if which == 'idle':
        args.idle_watch, args.idle_frame = pause, DARK
    else:
        args.health_monitor, args.pause_frame = pause, DARK
    r = ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)
    return r, lines, rx, pause


def check(r, lines, rx, pause):
    assert not any('no keyframe after' in ln for ln in lines), lines[-4:]
    assert pause.ended_at is not None
    darks = [t for t, k in rx.msgs if k == 'dark']
    assert len(darks) >= 1, rx.msgs[:5]
    after = [(t, k) for t, k in rx.msgs if t > pause.ended_at]
    assert after, 'no video after the pause'
    assert after[0][1] == 'key', after[:3]                 # resumes on a keyframe ...
    assert after[0][0] - pause.ended_at <= 1.2, after[0][0] - pause.ended_at   # ... within ~1 s
    ps = [t for t, k in after if k == 'p']
    assert len(ps) >= 150, len(ps)                          # and the P slices flow on, same session
    # the session ran until the receiver closed (7 s), not ended by a restart at the resume
    assert r['seconds'] >= 6.5 and r['reason'] != 'restart', r


def test_idle_dim_resume_continues_the_session(monkeypatch):
    check(*run(monkeypatch, 'idle'))


def test_health_pause_resume_continues_the_session(monkeypatch):
    check(*run(monkeypatch, 'health'))
