"""t2-a stage 5c (contract 10 wiring): the session pings, joins PONGs and EP_FRAMEs, fills the stats keys.

A fake goggles receiver answers every EP_PING with a PONG on a clock that is the PC clock plus a known
offset, and reports every EP_VIDEO as an EP_FRAME shown 12 ms after it was received. The session must
send the pings, feed both into latency.FrameJoin in reader_loop, give lat_c_p95_ms = 12 +-0.2, the
other three keys, and print the 3 s line. h264_qsv runs the capture clock in 'spawn' mode (untrusted), so
the line is "send->push p95 N ms (+ up to ~30 ms panel, not measured)" and lat_total_p95_ms stays None.
"""
import socket
import struct
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
import ep_protocol as ep  # noqa: E402
import eyepiece_pc as e  # noqa: E402
import latency  # noqa: E402

FPS = 100
OFFSET_US = 7_000_000_000          # goggles clock = PC perf_counter + 7000 s
PUSH_US = 12_000                   # receive -> display push on the goggles
SPS = b'\x67\x64\x00\x28\xac\xd9\x40\x78'
PPS = b'\x68\xeb\xe3\xcb'


def tag(ttype, ts, body):
    head = bytes([ttype]) + len(body).to_bytes(3, 'big') + (ts & 0xFFFFFF).to_bytes(3, 'big') + \
        bytes([(ts >> 24) & 0xFF]) + b'\x00\x00\x00'
    return head + body + struct.pack('>I', 11 + len(body))


def flv_header():
    rec = bytes([1, 0x64, 0, 0x28, 0xFF, 0xE1]) + struct.pack('>H', len(SPS)) + SPS + \
        b'\x01' + struct.pack('>H', len(PPS)) + PPS
    return b'FLV\x01\x01' + struct.pack('>I', 9) + b'\x00\x00\x00\x00' + tag(9, 0, b'\x17\x00\x00\x00\x00' + rec)


def picture(ts, key, size=600):
    nal = (b'\x65' if key else b'\x41') + bytes([0x88]) * size
    return tag(9, ts, (b'\x17' if key else b'\x27') + b'\x01\x00\x00\x00' + struct.pack('>I', len(nal)) + nal)


FAKE_FFMPEG = '''import sys, time
data = open(sys.argv[1], 'rb').read()
head, size = int(sys.argv[2]), int(sys.argv[3])
out = sys.stdout.buffer
out.write(data[:head]); out.flush()
t0 = time.perf_counter()
for k, i in enumerate(range(head, len(data), size)):
    while time.perf_counter() < t0 + k * 0.01:
        time.sleep(0.001)
    out.write(data[i:i + size]); out.flush()
'''


class Goggles:
    """Fake receiver: PONG on the offset clock, EP_FRAME 12 ms after receive for every picture."""

    def __init__(self):
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.pings = 0
        self.frames = 0
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    @staticmethod
    def dev_us():
        return time.perf_counter_ns() // 1000 + OFFSET_US

    def _run(self):
        conn, _ = self.srv.accept()
        rd = ep.Reader()
        while True:
            try:
                b = conn.recv(1 << 16)
            except OSError:
                break
            if not b:
                break
            out = b''
            for mtype, _flags, payload in rd.feed(b):
                if mtype == ep.EP_PING:
                    (t_pc,) = struct.unpack_from('<Q', payload, 0)
                    out += ep.header(ep.EP_PONG, 16) + struct.pack('<QQ', t_pc, self.dev_us())
                    self.pings += 1
                elif mtype == ep.EP_VIDEO:
                    (pts,) = struct.unpack_from('<Q', payload, 0)
                    t_recv = self.dev_us()
                    body = struct.pack('<QQQIIII', pts, t_recv, t_recv + PUSH_US, 900, 100, 1, 0)
                    out += ep.header(ep.EP_FRAME, len(body)) + body
                    self.frames += 1
            if out:
                try:
                    conn.sendall(out)
                except OSError:
                    break
        conn.close()
        self.srv.close()


def test_session_fills_latency_stats_and_prints_the_3s_line(monkeypatch, tmp_path):
    pics = [picture(10 * k, k % 100 == 0) for k in range(450)]      # 4.5 s at 100 fps
    head = flv_header()
    src = tmp_path / 'ffmpeg-out.flv'
    src.write_bytes(head + b''.join(pics))
    script = tmp_path / 'fake_ffmpeg.py'
    script.write_text(FAKE_FFMPEG)
    sizes = {len(p) for p in pics}
    assert len(sizes) == 1
    monkeypatch.setattr(e, 'encoder_command', lambda *a, **k: [sys.executable, str(script), str(src),
                                                                 str(len(head)), str(sizes.pop())])
    monkeypatch.setattr(e, 'FRESH_PERIODS', 1000)     # judge the latency join, not the drop rule
    monkeypatch.setattr(e, 'PING_S', 0.05, raising=False)           # 20 probes (trusted fit) within the first second
    rx = Goggles()
    lines = []
    args = SimpleNamespace(source='desktop', mbit=40, display=0, keyframe_seconds=1, frames=0,
                           host='127.0.0.1', port=rx.port, headtrack=False, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None, quiet=True)
    r = e.session(args, 'ffmpeg', 'ddagrab', 'h264_qsv', FPS)
    rx.thread.join(3)
    assert rx.pings >= 20, rx.pings
    assert r['sent'] > 300 and rx.frames > 300, (r['sent'], rx.frames)
    for k in ('lat_b_p95_ms', 'lat_c_p95_ms', 'lat_total_p95_ms', 'clock_rtt_min_ms'):
        assert k in r, (k, r)
    assert abs(r['lat_c_p95_ms'] - 12.0) <= 0.2, r['lat_c_p95_ms']
    assert r['clock_rtt_min_ms'] is not None and 0 <= r['clock_rtt_min_ms'] < 50, r
    assert r['lat_b_p95_ms'] is not None and -5 < r['lat_b_p95_ms'] < 100, r      # offset removed by the fit
    # h264_qsv has no wall-clock stamp: the capture clock runs in 'spawn' mode, whose pts counts the
    # ffmpeg startup. No capture->push figure may come from it (review a3-r1 finding 2): send->push only.
    assert r['lat_total_p95_ms'] is None, r
    stat_lines = [ln for ln in lines if 'fps avg' in ln]
    assert stat_lines, lines
    assert not any('capture->push p95' in ln for ln in stat_lines), stat_lines
    assert any('send->push p95 ' in ln and 'ms (+ up to ~30 ms panel, not measured)' in ln
               for ln in stat_lines), stat_lines


def test_reader_loop_feeds_pongs_and_frames_into_the_join():
    a, b = socket.socketpair()
    join = latency.FrameJoin()
    stats = dict(window=e.FrameWindow(), shown=0, dropped=0, decode_us=0, goggles_log=[], lost=False,
                 latency=join, lat_lock=threading.Lock())
    join.sent(1000, 2000, 1000)
    msg = ep.header(ep.EP_PONG, 16) + struct.pack('<QQ', 5, 5 + OFFSET_US)
    body = struct.pack('<QQQIIII', 1000, 50_000, 62_000, 0, 0, 0, 0)
    msg += ep.header(ep.EP_FRAME, len(body)) + body
    b.sendall(msg)
    b.close()
    stop = threading.Event()
    e.reader_loop(a, stats, SimpleNamespace(send=lambda p: None), stop, None)
    a.close()
    assert len(join.clock) == 1
    assert join.stats()['lat_c_p95_ms'] == 12.0
