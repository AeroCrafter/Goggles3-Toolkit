"""Latency library (T2 contract 10): ClockProbes + FrameJoin joined over the product's wire protocol.

1. The latprobe fake receiver (loopback, goggles clock 123 456 789 us ahead, display push 12 ms after
   receive) answers our EP_PINGs (ep_protocol.ping_msg, parse_pong) and every EP_VIDEO with EP_FRAME:
   lat_c_p95_ms must be 12 +-0.2, B small and non-negative, total = B + C + capture->send.
2. Synthetic frames with known B, C and capture->send give exact p95 values; before 20 probes the
   log line says "measuring clock".
"""
import os
import socket
import sys
import time

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_REPO, 'tools', 'latprobe'))
sys.path.insert(0, os.path.join(_REPO, 'eyepiece-pc'))

import ep_protocol as ep  # noqa: E402
import latency  # noqa: E402
from fake_receiver import FakeBridge  # noqa: E402

OFFSET = 123_456_789


def qpc_us():
    return time.perf_counter_ns() // 1000


def _read_one(sock, reader, want):
    while True:
        for t, _f, p in reader.feed(sock.recv(1 << 16)):
            if t == want:
                return p


def test_fake_receiver_c_is_12_ms_and_b_is_small():
    fb = FakeBridge(offset_us=OFFSET, shown_delay_us=12_000)
    fb.start()
    s = socket.create_connection(('127.0.0.1', fb.port), timeout=5)
    try:
        rd = ep.Reader()
        join = latency.FrameJoin()
        for _ in range(60):
            t0 = qpc_us()
            s.sendall(ep.ping_msg(t0))
            pong = ep.parse_pong(_read_one(s, rd, ep.EP_PONG))
            join.pong(pong['t_pc_us'], pong['t_dev_us'], qpc_us())
        assert join.clock.fit() is not None
        au = b'\x00\x00\x00\x01\x09\x10' + b'\x00' * 200
        for i in range(120):
            t_cap = qpc_us()
            pts = t_cap * 1000 + i            # unique pts, capture time known to the sender
            join.sent(pts, qpc_us() + 0, t_capture_us=t_cap)
            s.sendall(ep.video_msg(au, pts, keyframe=(i == 0)))
            assert join.frame(ep.parse_frame(_read_one(s, rd, ep.EP_FRAME)))
        st = join.stats()
    finally:
        s.close()
        fb.close()
    assert abs(st['lat_c_p95_ms'] - 12.0) <= 0.2
    assert -0.5 <= st['lat_b_p95_ms'] <= 20
    assert st['lat_total_p95_ms'] >= st['lat_c_p95_ms'] - 0.5
    assert 0 <= st['clock_rtt_min_ms'] < 20
    assert join.line().startswith('capture->push p95 ')
    assert '30 ms panel, not measured' in join.line()


def test_synthetic_known_delays_and_measuring_line():
    join = latency.FrameJoin()
    t0 = 5_000_000_000
    for i in range(latency.TRUST_MIN_PROBES - 1):
        t = t0 + i * 1_000_000
        join.pong(t, t + 150 + OFFSET, t + 300)        # 0.15 ms each way
    assert join.line() == 'measuring clock (19/20)'
    for i in range(100):
        cap = t0 + 30_000_000 + i * 10_000
        send = cap + 5_000                              # capture -> send 5 ms
        recv_dev = send + 3_000 + OFFSET                # B 3 ms
        join.sent(i, send, t_capture_us=cap)
        join.frame({'pts': i, 't_recv': recv_dev, 't_shown': recv_dev + 12_000})
    st = join.stats()
    assert st['lat_c_p95_ms'] == 12.0
    assert st['lat_b_p95_ms'] is None and st['lat_total_p95_ms'] is None
    join.pong(t0 + 25_000_000, t0 + 25_000_150 + OFFSET, t0 + 25_000_300)
    st = join.stats()
    assert abs(st['lat_b_p95_ms'] - 3.0) <= 0.01
    assert abs(st['lat_total_p95_ms'] - 20.0) <= 0.01
    assert st['clock_rtt_min_ms'] == 0.3
    assert join.line() == 'capture->push p95 20 ms (+ up to ~30 ms panel, not measured)'


def test_burst_probes_do_not_fit_a_bogus_drift():
    """Rule: a fit over probes from a few ms (a ping burst under load) must not turn RTT noise into a
    percent-sized drift that shrinks C-through-the-fit (G4 2026-12-03: total p95 10.99 < C 12.0)."""
    join = latency.FrameJoin()
    t0 = 7_000_000_000
    for i in range(60):                                  # 60 probes in 6 ms, RTT 300 us, asymmetry drifts
        t = t0 + i * 100
        join.pong(t, t + 150 + 2 * i + OFFSET, t + 300)
    fit = join.clock.fit()
    assert fit is not None and abs(fit.drift_ppm) <= latency.MAX_DRIFT * 1e6
    for i in range(100):
        cap = t0 + 50_000 + i * 10_000
        recv_dev = cap + 3_000 + OFFSET                  # B 3 ms, capture == send
        join.sent(i, cap, t_capture_us=cap)
        join.frame({'pts': i, 't_recv': recv_dev, 't_shown': recv_dev + 12_000})
    st = join.stats()
    assert st['lat_c_p95_ms'] == 12.0
    assert st['lat_total_p95_ms'] >= st['lat_c_p95_ms'] - 0.5
    assert abs(st['lat_total_p95_ms'] - 15.0) <= 0.2


def test_unknown_pts_is_counted_not_joined():
    join = latency.FrameJoin()
    assert not join.frame({'pts': 7, 't_recv': 1, 't_shown': 2})
    assert join.unmatched == 1 and join.stats()['lat_c_p95_ms'] is None
