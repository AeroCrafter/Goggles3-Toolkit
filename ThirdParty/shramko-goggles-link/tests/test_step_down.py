"""t2-a stage 7 (contract 8): `_run` asks `autotune.plan`, and the plan's step-down restarts only the
encoder inside the same session: one receiver connection, EP_STREAM sent again with the new fps,
never `lost`.

A fake autotune module (plan with a step-down after 2 s), a fake ffmpeg (Annex-B access units at the
asked rate) and a fake receiver stand in for t2-b, the encoder and the goggles; `run` is the product's.
"""
import socket
import struct
import sys
import threading
import time
import types
from types import SimpleNamespace

import eyepiece_pc as e
from capture_base import Pipeline

# writes one IDR access unit per frame period at argv[1] fps for argv[2] seconds, then exits
FAKE = ('import sys,time\n'
        'fps=int(sys.argv[1]);end=time.monotonic()+float(sys.argv[2])\n'
        'au=bytes([0,0,0,1,9,16,0,0,0,1,0x65])+bytes([0x88])*200\n'
        'while time.monotonic()<end:\n'
        ' sys.stdout.buffer.write(au);sys.stdout.buffer.flush();time.sleep(1.0/fps)\n')
HDR = struct.Struct('<BBBBI')


class Receiver:
    """Accepts any number of connections and keeps each one's bytes."""

    def __init__(self):
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(4)
        self.srv.settimeout(0.2)
        self.port = self.srv.getsockname()[1]
        self.conns = []
        self.stop = threading.Event()
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self.stop.is_set():
            try:
                conn, _ = self.srv.accept()
            except (socket.timeout, OSError):
                continue
            buf = bytearray()
            self.conns.append(buf)
            threading.Thread(target=self._read, args=(conn, buf), daemon=True).start()
        self.srv.close()

    @staticmethod
    def _read(conn, buf):
        while True:
            try:
                b = conn.recv(1 << 16)
            except OSError:
                break
            if not b:
                break
            buf += b
        conn.close()


def stream_fps(data):
    """fps of every EP_STREAM message in the byte stream, in order."""
    out, i = [], 0
    while i + HDR.size <= len(data):
        m0, m1, mtype, _flags, length = HDR.unpack_from(data, i)
        assert (m0, m1) == (ord('E'), ord('P')), i
        if mtype == 0x04:
            out.append(data[i + HDR.size + 5])          # width, height, codec, fps
        i += HDR.size + length
    return out


class FakePlan:
    def __init__(self, fps, mbit, after_s=None, calls=None):
        self.pipelines = [Pipeline('gdigrab', encoder='libx264'), Pipeline('ddagrab', encoder='h264_nvenc')]
        self.fps, self.mbit, self.vbv_frames, self.keyframe_s = fps, mbit, 1, 1
        self.messages = ['plan: %d fps %s Mbit/s' % (fps, mbit)]
        self.after_s = after_s
        self.calls = calls if calls is not None else []
        self.t0 = None

    def step_down(self, stats):
        self.calls.append(stats.get('sent'))
        if self.after_s is None:
            return None
        self.t0 = self.t0 or time.monotonic()
        if time.monotonic() - self.t0 < self.after_s:
            return None
        return FakePlan(50, 20, None, self.calls)


def fake_autotune(plan):
    mod = types.ModuleType('autotune')
    mod.Options = lambda **k: SimpleNamespace(**k)
    mod.analyse = lambda: 'analysis'
    mod.plan = lambda analysis, options, **kw: plan
    return mod


def run_with(monkeypatch, plan, pairs):
    monkeypatch.setitem(sys.modules, 'autotune', fake_autotune(plan))
    monkeypatch.setattr(e, 'find_ffmpeg', lambda *a: 'ffmpeg')
    monkeypatch.setattr(e, 'working_pipelines', lambda *a, **k: iter(pairs))
    # 100 fps lives long (the step-down must cut it); the stepped-down encoder ends after 1.5 s
    monkeypatch.setattr(e, 'encoder_command',
                        lambda *a, **k: [sys.executable, '-c', FAKE, str(a[2]), '1.5' if a[2] == 50 else '12'])
    rx = Receiver()
    lines, stops = [], []
    args = SimpleNamespace(source='test', mbit=40, display=0, keyframe_seconds=1, frames=1, fps=0,
                           encoder=None, capture=None, ffmpeg=None, framing='annexb',
                           host='127.0.0.1', port=rx.port, headtrack=False, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None, quiet=True, on_stop=lambda: stops.append(1))
    log = []
    t0 = time.monotonic()
    total = e.run(args, log=log.append)
    took = time.monotonic() - t0
    time.sleep(0.3)
    rx.stop.set()
    return total, rx, args, lines, log, stops, took


def test_step_down_restarts_inside_the_same_connection(monkeypatch):
    plan = FakePlan(100, 30, after_s=2.0)
    total, rx, args, lines, log, stops, took = run_with(monkeypatch, plan, [('ddagrab', 'h264_nvenc')])
    assert len(rx.conns) == 1, len(rx.conns)                      # socket kept: one receiver connection
    assert stream_fps(bytes(rx.conns[0])) == [100, 50]            # EP_STREAM again with the new fps
    assert total['sessions'] == 1 and total['sent'] > 150, total   # never `lost`, no new session
    assert args.mbit == 20 and args.plan is not plan
    assert sum('autotune step-down' in ln and '100 fps 30 Mbit/s -> 50 fps 20 Mbit/s' in ln
               for ln in lines) == 1, lines
    assert 'plan: 100 fps 30 Mbit/s' in log
    assert stops == [1]
    assert took < 8, took                                         # the 12 s encoder was cut at the step


def test_plan_orders_the_working_pipelines(monkeypatch):
    pairs = [('ddagrab', 'h264_qsv'), ('ddagrab', 'h264_nvenc'), ('gdigrab', 'libx264')]
    plan = FakePlan(100, 30)
    assert list(e.plan_order(iter(pairs), plan)) == [('gdigrab', 'libx264'), ('ddagrab', 'h264_nvenc'),
                                                      ('ddagrab', 'h264_qsv')]
    assert list(e.plan_order(iter(pairs), None)) == pairs
    # lazy: the first plan pair that works is yielded without probing past it
    probed = []

    def gen():
        for p in pairs[:2] + [('ddagrab', 'h264_amf')]:
            probed.append(p)
            yield p
    it = e.plan_order(gen(), SimpleNamespace(pipelines=[Pipeline('ddagrab', encoder='h264_nvenc')]))
    assert next(it) == ('ddagrab', 'h264_nvenc') and len(probed) == 2


def test_missing_or_failing_autotune_keeps_the_default(monkeypatch):
    log = []
    monkeypatch.setitem(sys.modules, 'autotune', types.ModuleType('autotune'))    # no plan()
    assert e.load_plan(SimpleNamespace(), log.append) is None and log == []
    bad = fake_autotune(None)

    def boom(analysis, options):
        raise RuntimeError('no GPU list')
    bad.plan = boom
    monkeypatch.setitem(sys.modules, 'autotune', bad)
    assert e.load_plan(SimpleNamespace(), log.append) is None
    assert len(log) == 1 and 'default order' in log[0], log
