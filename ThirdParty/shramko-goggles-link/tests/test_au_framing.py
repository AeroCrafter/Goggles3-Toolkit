"""t2-a stage 5 (framing): ffmpeg writes FLV, one tag = one access unit, capture time = pts and age.

(a) each AU leaves the reader with the read that holds the last byte of its tag (1-byte, 7-byte and
whole chunks); (b) one IDR split over two reads with a pause is one AU; (c) a picture whose capture
time is 3 periods old is dropped by FreshQueue with an empty queue; (d) a first AU that arrives
300 ms after its capture time is 300 ms old and dropped (a first-AU anchor would say 0 ms). Also:
the spawn fallback over-states, never under-states; pts stays unique at 1 ms steps; --framing annexb
still gives the raw H.264 command.
"""
import struct
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
import eyepiece_pc as e  # noqa: E402
from annexb import PtsClock, is_idr  # noqa: E402

FPS = 100
PERIOD = 1.0 / FPS
SPS = b'\x67\x64\x00\x28\xac\xd9\x40\x78'
PPS = b'\x68\xeb\xe3\xcb'
UNIX0 = 1_800_000_000.0             # the fake wall clock reads UNIX0 + perf
EPOCH = int(UNIX0) - 100000


class Clock:
    def __init__(self, t=50.0):
        self.t = t

    def perf(self):
        return self.t

    def wall(self):
        return UNIX0 + self.t


def stamp(capture_perf):
    """FLV tag time (ms) the stamped command writes for a picture grabbed at `capture_perf`."""
    return int(round((UNIX0 + capture_perf - EPOCH) * 1000))


def tag(ttype, ts, body):
    head = bytes([ttype]) + len(body).to_bytes(3, 'big') + (ts & 0xFFFFFF).to_bytes(3, 'big') + \
        bytes([(ts >> 24) & 0xFF]) + b'\x00\x00\x00'
    return head + body + struct.pack('>I', 11 + len(body))


def header():
    rec = bytes([1, 0x64, 0, 0x28, 0xFF, 0xE1]) + struct.pack('>H', len(SPS)) + SPS + \
        b'\x01' + struct.pack('>H', len(PPS)) + PPS
    return b'FLV\x01\x01' + struct.pack('>I', 9) + b'\x00\x00\x00\x00' + tag(9, 0, b'\x17\x00\x00\x00\x00' + rec)


def picture(ts, key, size=600):
    nal = (b'\x65' if key else b'\x41') + bytes([0x88]) * size
    return tag(9, ts, (b'\x17' if key else b'\x27') + b'\x01\x00\x00\x00' + struct.pack('>I', len(nal)) + nal)


class Stdout:
    """ffmpeg's stdout: hands out the given chunks, runs `before(i)` ahead of chunk i."""

    def __init__(self, chunks, before=None):
        self.chunks, self.before, self.i, self.done = list(chunks), before, 0, 0

    def read(self, _n):
        if self.i >= len(self.chunks):
            return b''
        if self.before:
            self.before(self.i)
        c = self.chunks[self.i]
        self.i += 1
        self.done += len(c)
        return c


class Tap:
    """FreshQueue stand-in that records what the reader queued and when; optionally forwards."""

    def __init__(self, stdout=None, fq=None, stats=None):
        self.stdout, self.fq, self.stats = stdout, fq, stats
        self.items, self.pileup, self.closed = [], False, False

    def put(self, item, key, t=None):
        self.items.append(dict(au=item[0], pts=item[1], key=key, t=t,
                               read=self.stdout.done if self.stdout else None,
                               age_ms=(self.stats or {}).get('au_age_ms')))
        if self.fq is not None:
            self.fq.put(item, key, t)

    def close(self):
        self.closed = True


def run_reader(stdout, fq, clock=None, cc=None, stats=None):
    stats = stats if stats is not None else dict(filler_bytes=0)
    kw = {}
    if clock is not None:
        kw['clock'] = clock.perf
    if cc is not None:
        kw['capture_clock'] = cc
    e.encoder_reader(stdout, fq, e.PileUpGuard(), stats, PtsClock(), **kw)
    return stats


def capture_clock(clock, epoch=EPOCH, spawn=None):
    from eyepiece_pc import CaptureClock
    return CaptureClock(spawn_perf=spawn, perf=clock.perf, wall=clock.wall, epoch=epoch)


@pytest.mark.parametrize('size', [1, 7, 0])
def test_a_au_leaves_with_the_last_byte_of_its_tag(size):
    tags = [picture(1000 + 10 * k, k % 4 == 0, size=300 + 37 * k) for k in range(6)]
    data = header() + b''.join(tags)
    ends, off = [], len(header())
    for t in tags:
        off += len(t)
        ends.append(off)
    chunks = [data] if size == 0 else [data[i:i + size] for i in range(0, len(data), size)]
    out = Stdout(chunks)
    tap = Tap(out)
    run_reader(out, tap)
    assert len(tap.items) == len(tags)
    for item, end in zip(tap.items, ends):
        read = item['read']
        last = size if size else len(data)
        # queued by the read that held the tag's last byte: not earlier, and not one read later
        assert end <= read < end + last, (end, read)
    assert [is_idr(i['au']) for i in tap.items] == [k % 4 == 0 for k in range(6)]
    assert all(i['au'].startswith(b'\x00\x00\x00\x01\x09') for i in tap.items)


def test_b_idr_split_over_two_reads_with_a_pause_is_one_au():
    idr = picture(2000, True, size=40000)
    data = header() + idr
    cut = len(header()) + len(idr) // 2
    out = Stdout([data[:cut], data[cut:]], before=lambda i: time.sleep(0.05) if i == 1 else None)
    tap = Tap(out)
    run_reader(out, tap)
    assert len(tap.items) == 1
    assert tap.items[0]['key'] and is_idr(tap.items[0]['au'])
    assert tap.items[0]['read'] == len(data)


def test_c_capture_three_periods_old_is_dropped_with_an_empty_queue():
    clock = Clock()
    fq = e.FreshQueue(FPS, 1, clock=clock.perf)
    sent = []
    n_fresh = 40
    chunks = [header()]
    for k in range(n_fresh):
        chunks.append(picture(stamp(clock.t + k * PERIOD), k == 0))
    old = clock.t + n_fresh * PERIOD
    chunks.append(picture(stamp(old), False))       # grabbed at `old`, read 3 periods later

    def before(i):
        if i >= 2:          # what the previous read queued goes out before the next read
            sent.append(fq.pick(clock.t))
        clock.t = 50.0 + (i - 1) * PERIOD if i <= n_fresh else old + 3 * PERIOD

    stats = run_reader(Stdout(chunks, before), fq, clock, capture_clock(clock))
    assert stats['capture_clock'] == 'wall'
    assert len(sent) == n_fresh and all(s is not None for s in sent)
    assert abs(stats['au_age_ms'] - 30.0) <= 1.0
    assert len(fq.items) == 1                        # the old picture is alone: nothing newer queued
    assert fq.pick(clock.t) is None
    assert fq.dropped == 1


def test_d_first_au_300_ms_after_its_capture_is_300_ms_old_and_dropped():
    clock = Clock()
    t0 = clock.t
    data = header() + picture(stamp(t0), True) + picture(stamp(t0 + PERIOD), False)
    stats = dict(filler_bytes=0)
    fq = e.FreshQueue(FPS, 1, clock=clock.perf)

    def before(_i):
        clock.t = t0 + 0.300                       # ffmpeg hands the first picture over 300 ms late

    out = Stdout([data], before)
    tap = Tap(out, fq, stats)
    run_reader(out, tap, clock, capture_clock(clock), stats)
    assert abs(tap.items[0]['age_ms'] - 300.0) <= 2.0
    assert abs(tap.items[0]['pts'] - t0 * 1e6) <= 2000          # pts = capture time, not read time
    assert fq.pick(clock.t) is None
    assert fq.dropped == 2


def test_spawn_fallback_over_states_and_does_not_drop():
    clock = Clock()
    cc = capture_clock(clock, epoch=None, spawn=clock.t)        # no stamp: tag time starts at 0
    data = header() + picture(0, True) + picture(10, False)
    stats = dict(filler_bytes=0)
    fq = e.FreshQueue(FPS, 1, clock=clock.perf)

    def before(_i):
        clock.t += 0.200                                         # ffmpeg startup

    out = Stdout([data], before)
    tap = Tap(out, fq, stats)
    run_reader(out, tap, clock, cc, stats)
    assert stats['capture_clock'] == 'spawn'
    assert tap.items[0]['age_ms'] >= 200.0 - 0.5                # startup counted: never under-stated
    assert all(i['t'] == clock.t for i in tap.items)            # stale judged by read time, as in 1.3
    assert fq.pick(clock.t) is not None


def test_pts_unique_at_one_ms_steps():
    clock = Clock()
    data = header() + picture(stamp(clock.t), True) + picture(stamp(clock.t), False) + \
        picture(stamp(clock.t), False)
    out = Stdout([data])
    tap = Tap(out)
    run_reader(out, tap, clock, capture_clock(clock))
    pts = [i['pts'] for i in tap.items]
    assert pts == sorted(set(pts)) and len(pts) == 3


class Receiver:
    """Fake goggles receiver: accepts one connection and keeps every byte it is sent."""

    def __init__(self):
        import socket
        import threading
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.data = bytearray()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        conn, _ = self.srv.accept()
        while True:
            try:
                b = conn.recv(1 << 16)
            except OSError:
                break
            if not b:
                break
            self.data += b
        conn.close()
        self.srv.close()


BIG = 0x5A                       # filler byte of the oversized IDR (small pictures use 0x88)


def big_idr(ts, size):
    nal = b'\x65' + bytes([BIG]) * size
    return tag(9, ts, b'\x17\x01\x00\x00\x00' + struct.pack('>I', len(nal)) + nal)


def test_e_idr_over_1_mib_is_never_sent_and_steps_the_bitrate_down(monkeypatch, tmp_path):
    from types import SimpleNamespace
    stream = header() + picture(0, True) + big_idr(10, int(1.2 * (1 << 20))) + \
        b''.join(picture(20 + 10 * k, False) for k in range(3)) + picture(60, True) + picture(70, False)
    src = tmp_path / 'ffmpeg-out.flv'
    src.write_bytes(stream)
    fake = ('import shutil,sys,time;shutil.copyfileobj(open(sys.argv[1],"rb"),sys.stdout.buffer);'
            'sys.stdout.flush();time.sleep(3)')
    monkeypatch.setattr(e, 'encoder_command', lambda *a, **k: [sys.executable, '-c', fake, str(src)])
    monkeypatch.setattr(e, 'FRESH_PERIODS', 1000)     # all pictures arrive at once: judge only the cap
    rx = Receiver()
    lines = []
    args = SimpleNamespace(source='desktop', mbit=40, display=0, keyframe_seconds=1, frames=0,
                           host='127.0.0.1', port=rx.port, headtrack=False, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None, quiet=True)
    r = e.session(args, 'ffmpeg', 'ddagrab', 'h264_qsv', FPS)
    rx.thread.join(3)
    assert bytes([BIG]) * 64 not in rx.data                        # zero bytes of the big IDR reached it
    assert len(rx.data) < 1 << 20
    assert r['idr_over_cap'] == 1
    assert r['reason'] == 'restart' and r['err'].startswith('idr over cap'), r
    assert args.mbit == 36.0                                        # 10 % step-down requested
    assert sum('1 MiB limit' in ln for ln in lines) == 1, lines


def test_e_reader_drops_up_to_the_next_idr_that_fits():
    data = header() + picture(1000, True) + big_idr(1010, (1 << 20) + 1) + \
        b''.join(picture(1020 + 10 * k, False) for k in range(3)) + picture(1050, True) + picture(1060, False)
    out = Stdout([data])
    tap = Tap(out)
    stats = run_reader(out, tap)
    assert [i['key'] for i in tap.items] == [True, True, False]
    assert stats['idr_over_cap'] == 1 and stats['cap_dropped'] == 3 and stats['step_down']
    assert all(len(i['au']) <= e.IDR_CAP_BYTES for i in tap.items)


def test_framing_option_and_commands():
    # stage 5d: FLV measured A p95 ~133 ms vs Annex-B ~50 ms under G9 fake, so the default is annexb
    assert e.parse_args([]).framing == 'annexb'
    assert e.DEFAULT_FRAMING == 'annexb'
    assert e.parse_args(['--framing', 'flv']).framing == 'flv'
    assert e.parse_args(['--framing', 'annexb']).framing == 'annexb'
    raw = e.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, encoder='h264_nvenc', framing='annexb')
    assert raw[-3:] == ['-f', 'h264', 'pipe:1'] and '-copyts' not in raw
    assert not any('RTCTIME' in a for a in raw)
    flv = e.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, encoder='h264_nvenc', framing='flv',
                            stamp_epoch=EPOCH)
    assert flv[-5:] == ['-f', 'flv', '-flvflags', 'no_duration_filesize', 'pipe:1'] and '-copyts' in flv
    graph = flv[flv.index('-filter_complex') + 1]
    assert graph.index('setpts=(RTCTIME-%d000000)' % EPOCH) < graph.index('hwdownload')
    qsv = e.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, encoder='h264_qsv', framing='flv',
                            gpu_path=True)
    assert qsv[-5:-1] == ['-f', 'flv', '-flvflags', 'no_duration_filesize']
    assert not any('RTCTIME' in a for a in qsv)                   # h264_qsv refuses the stamped link
