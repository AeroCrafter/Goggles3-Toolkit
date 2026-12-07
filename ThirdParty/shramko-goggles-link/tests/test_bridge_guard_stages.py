"""The whole-packet guard and the frame guard of the Goggles 2 path (lane t4-c, stage S1).

Fakes only: packets are built with the repo's orchestrator/duml.py (crc8, crc16, frame) and a recording inner
transport; no USB device, no goggles-bridge code (except the needs_upstream test, which runs in CI only).

- stage 1 (a new open) sends only the identity template; heartbeat, simulator mode and video are refused
  (adversary tests 1 and 2);
- stage 2 (after open_stage2) sends only whole templates: route, flags and payload count, not set and id
  (adversary test 3);
- a write that mixes video with control is refused, nothing written (adversary test 9);
- response bit, encryption bits, wrong CRC, wrong version, video with 0 or 979 encoded bytes: refused;
- a frame is measured across writes; the first frame over 56 000 bytes raises and nothing more goes out.
"""
import os
import random
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))

import bridge_goggles2 as bridge  # noqa: E402
import duml  # noqa: E402

UPSTREAM = (Path(os.environ.get(bridge.UPSTREAM_ENV) or bridge.UPSTREAM_DIR) / 'goggles_bridge').is_dir()
needs_upstream = pytest.mark.skipif(not UPSTREAM, reason='goggles-bridge not fetched (scripts/fetch_upstreams.ps1)')


class Inner:
    def __init__(self):
        self.writes = []

    def write(self, data):
        self.writes.append(bytes(data))

    def read(self, timeout_ms=100):
        return b''

    def close(self):
        pass


# Literal addresses (not the module's names), so every test runs, and fails on its own, on the old guard.
HOST, G28_0, G28_1, LAST = 0x2A, 0x1C, 0x3C, 2          # 10/1, 28/0, 28/1, byte of the last-fragment flag


def pkt(cmd, receiver, flags, payload, seq=7, sender=HOST):
    body = bytes([sender, receiver, seq & 0xFF, seq >> 8, flags, cmd[0], cmd[1]]) + bytes(payload)
    return duml.frame(body)


IDR_START = b'\x00\x00\x00\x01\x65'                   # an IDR slice NAL: a frame the decoder can start from


def video(encoded, last=True, seq=9, key=False):
    header = bytearray(32)
    header[LAST] = 1 if last else 0
    body = (IDR_START + b'\x00' * (encoded - len(IDR_START))) if key else b'\x00' * encoded
    return pkt(bridge.VIDEO, G28_1, 0x00, bytes(header) + body, seq)


def frame_packets(size, last=True, key=False):
    """`size` encoded bytes as 978-byte video packets; the last one carries the last flag if `last`; with `key`
    the first packet starts with an IDR slice."""
    out, k = b'', 0
    while k < size:
        n = min(bridge.V1_CHUNK, size - k)
        out += video(n, last=last and k + n == size, seq=k, key=key and k == 0)
        k += n
    return out


HEARTBEAT = pkt(bridge.HEARTBEAT, G28_0, 0x40, bytes.fromhex('000020000000'), 1)
IDENTITY = pkt(bridge.IDENTITY, G28_1, 0x40, b'\x00', 2)
SIM_MODE = pkt(bridge.SIM_MODE, G28_0, 0x40, bytes.fromhex('01010000'), 3)


def guard(stage=1):
    inner = Inner()
    g = bridge.GuardedTransport(inner)
    if stage == 2:
        g.open_stage2()
    return g, inner


def refused(g, data, exc=bridge.ForbiddenPacket):
    with pytest.raises(exc):
        g.write(data)


def test_templates_are_the_exact_bytes():
    assert bridge.build_packet('heartbeat', 1) == HEARTBEAT == duml.make_pkt(0x1C, 0, 0, bytes.fromhex('000020000000'),
                                                                             0x40, 1)
    assert bridge.build_packet('identity', 2) == IDENTITY == duml.identity_pkt(2)    # 10/1 -> 28/1, ack 2, payload 00
    assert bridge.build_packet('simulator mode', 3) == SIM_MODE
    assert (bridge.HOST_ADDR, bridge.GOGGLES_0, bridge.GOGGLES_1, bridge.VIDEO_LAST) == (HOST, G28_0, G28_1, LAST)
    with pytest.raises(ValueError):
        bridge.build_packet('video', 1)


def test_stage1_refuses_heartbeat_before_identity():
    """Adversary test 1."""
    g, inner = guard()
    assert g.stage == 1
    for data in (HEARTBEAT, SIM_MODE, video(100), HEARTBEAT + IDENTITY):
        refused(g, data)
    assert inner.writes == []
    g.write(IDENTITY)
    g.write(bridge.build_packet('identity', 0x1234))      # any sequence
    assert len(inner.writes) == 2 and g.stage == 1


def test_identity_template_route_and_payload():
    """Adversary test 2: route, payload and the response bit of the identity request are checked."""
    for stage in (1, 2):
        g, inner = guard(stage)
        for data in (pkt(bridge.IDENTITY, 28 | (2 << 5), 0x40, b'\x00'),     # module 28/2
                     pkt(bridge.IDENTITY, G28_1, 0x40, b'\x01'),  # payload 01
                     pkt(bridge.IDENTITY, G28_1, 0x40, b''),      # no payload
                     pkt(bridge.IDENTITY, G28_1, 0xC0, b'\x00'),  # is_response
                     pkt(bridge.IDENTITY, G28_0,0x40, b'\x00'),  # 28/0
                     pkt(bridge.IDENTITY, G28_1, 0x40, b'\x00', sender=0x2A ^ 0x01)):   # sender 11/1
            refused(g, data)
        assert inner.writes == []


def test_sim_mode_template_after_identity():
    """Adversary test 3: in stage 2 only the whole simulator-mode template goes out."""
    g, inner = guard(2)
    refused(g, pkt(bridge.SIM_MODE, G28_1, 0x40, bytes.fromhex('01010000')))      # to 28/1
    refused(g, pkt(bridge.SIM_MODE, G28_0,0x40, bytes.fromhex('00000000')))      # payload 00000000
    refused(g, pkt(bridge.HEARTBEAT, G28_0,0x40, bytes.fromhex('000020000001')))
    refused(g, pkt(bridge.HEARTBEAT, G28_1, 0x40, bytes.fromhex('000020000000')))
    assert inner.writes == []
    for data in (HEARTBEAT, IDENTITY, SIM_MODE, video(978)):
        g.write(data)
    assert inner.writes == [HEARTBEAT, IDENTITY, SIM_MODE, video(978)]
    assert g.sent == {(0, 0): 1, (0, 255): 1, (11, 26): 1, (11, 83): 1}


def test_each_new_transport_starts_in_stage1():
    g, _ = guard(2)
    assert g.stage == 2
    g2, inner2 = guard()
    refused(g2, HEARTBEAT)
    assert inner2.writes == []
    with pytest.raises(ValueError):
        bridge.GuardedTransport(Inner(), stage=3)


def test_mixed_write_is_refused_and_nothing_written():
    """Adversary test 9."""
    g, inner = guard(2)
    refused(g, SIM_MODE + frame_packets(60_000))          # oversize video behind a control packet
    refused(g, SIM_MODE + video(100))                     # even a small frame
    refused(g, video(100) + HEARTBEAT)
    assert inner.writes == [] and g.frame_bytes == 0


def test_flags_crc_and_version_are_checked():
    g, inner = guard(2)
    for flags in (0xC0, 0x41, 0x47, 0x00, 0x20, 0x60):  # response, encryption bits, other ack types
        refused(g, pkt(bridge.HEARTBEAT, G28_0,flags, bytes.fromhex('000020000000')))
    refused(g, pkt(bridge.VIDEO, G28_1, 0x80, bytes(32 + 10)))      # video as a response
    refused(g, pkt(bridge.VIDEO, G28_1, 0x01, bytes(32 + 10)))      # encrypted video
    refused(g, pkt(bridge.VIDEO, G28_1, 0x40, bytes(32 + 10)))      # video with ack 2
    refused(g, pkt(bridge.VIDEO, G28_0,0x00, bytes(32 + 10)))      # video to 28/0
    bad16 = bytearray(HEARTBEAT)
    bad16[-1] ^= 0x01
    refused(g, bytes(bad16))
    bad8 = bytearray(HEARTBEAT)
    bad8[3] ^= 0x01
    refused(g, bytes(bad8))
    payload = bytearray(HEARTBEAT)
    payload[12] ^= 0x01                                   # payload changed, CRC-16 left as it was
    refused(g, bytes(payload))
    v2 = bytearray(HEARTBEAT)
    v2[2] = (v2[2] & 0x03) | (2 << 2)                     # version 2, header CRC fixed
    v2[3] = duml.crc8(bytes(v2[:3]))
    crc = duml.crc16(bytes(v2[:-2]))
    v2[-2:] = bytes([crc & 0xFF, crc >> 8])
    refused(g, bytes(v2))
    assert inner.writes == []


def test_video_payload_size():
    g, inner = guard(2)
    refused(g, video(0))
    refused(g, video(979))
    g.write(video(1))
    g.write(video(978))
    assert len(inner.writes) == 2


def test_frame_split_over_two_writes_is_measured_as_one():
    events = []
    inner = Inner()
    g = bridge.GuardedTransport(inner, on_event=lambda e, **f: events.append((e, f)), stage=2)
    g.write(frame_packets(30_000, last=False))            # first half, no last flag yet
    assert g.frame_bytes == 30_000
    with pytest.raises(bridge.FrameTooLarge):
        g.write(frame_packets(26_001))                    # 56 001 bytes in one frame: refused
    assert len(inner.writes) == 1
    assert events == [('frame_guard', {'wire_bytes': len(frame_packets(26_001)), 'frame_bytes': 56_001,
                                       'limit': 56_000, 'dropped': 1})]
    refused(g, HEARTBEAT, bridge.FrameTooLarge)           # nothing at all after the stop
    assert len(inner.writes) == 1


def test_frame_of_exactly_the_limit_over_writes_passes():
    g, inner = guard(2)
    g.write(frame_packets(30_000, last=False))
    g.write(frame_packets(26_000))                        # 56 000 together, last flag: frame done
    assert g.frame_bytes == 0
    g.write(HEARTBEAT)
    g.write(frame_packets(56_000))                        # a new frame starts from zero
    assert len(inner.writes) == 4


def test_oversize_frame_dropped_whole_then_resumes_at_a_keyframe():
    events = []
    inner = Inner()
    t = [0.0]
    g = bridge.GuardedTransport(inner, on_event=lambda e, **f: events.append((e, f)), stage=2, clock=lambda: t[0])
    g.write(frame_packets(56_001, key=True))              # over the limit, nothing written yet: dropped whole
    assert inner.writes == [] and g.resync
    assert events == [('frame_dropped', {'wire_bytes': len(frame_packets(56_001)), 'frame_bytes': 56_001,
                                         'limit': 56_000, 'dropped': 1})]
    g.write(frame_packets(5_000))                         # refers to the dropped frame: dropped too, no event
    assert inner.writes == [] and len(events) == 1
    g.write(HEARTBEAT)                                    # control packets keep going out
    g.write(frame_packets(30_000, key=True))              # the next keyframe that fits: sent, resync over
    g.write(frame_packets(5_000))
    assert inner.writes[1:] == [frame_packets(30_000, key=True), frame_packets(5_000)] and not g.resync


def test_keyframe_split_over_writes_resumes_and_is_sent_whole():
    g, inner = guard(2)
    g.write(frame_packets(60_000, key=True))              # dropped
    g.write(frame_packets(20_000, last=False, key=True))  # a keyframe in two writes
    g.write(frame_packets(20_000))
    assert len(inner.writes) == 2 and not g.resync


def test_three_drops_within_ten_seconds_stop_the_stream():
    events = []
    inner = Inner()
    t = [0.0]
    g = bridge.GuardedTransport(inner, on_event=lambda e, **f: events.append((e, f)), stage=2, clock=lambda: t[0])
    for when in (0.0, 4.0):
        t[0] = when
        g.write(frame_packets(60_000, key=True))
        t[0] = when + 1.0                                 # a keyframe that fits ends each resync inside its bound
        g.write(frame_packets(1_000, key=True))
    t[0] = 9.0
    with pytest.raises(bridge.FrameTooLarge):
        g.write(frame_packets(60_000, key=True))
    assert [e for e, _ in events] == ['frame_dropped'] * 3 + ['frame_guard']
    refused(g, frame_packets(100, key=True), bridge.FrameTooLarge)
    assert inner.writes == [frame_packets(1_000, key=True)] * 2


def test_drops_far_apart_do_not_stop():
    t = [0.0]
    inner = Inner()
    g = bridge.GuardedTransport(inner, stage=2, clock=lambda: t[0])
    for when in (0.0, 11.0, 22.0, 33.0):
        t[0] = when
        g.write(frame_packets(60_000, key=True))
        g.write(frame_packets(1_000, key=True))
    assert len(inner.writes) == 4 and g.stopped is None


def test_only_the_oversize_frame_of_a_write_is_left_out():
    g, inner = guard(2)
    small, big = frame_packets(1_000, key=True), frame_packets(57_000, key=True)
    g.write(small + big)                                  # two frames in one write: the fitting one goes out
    assert inner.writes == [small]


# Bounded resync (intake, lead 27): no keyframe within RESYNC_LIMIT_S of a drop -> the stop main had at the first
# oversize frame (same message, same event), never a silent frozen stream.

MAIN_STOP = ('A frame larger than the goggles accept (over 56000 bytes) reached the guard; it was not sent. The '
             'stream stopped; lower the bitrate (--bridge-bitrate-mbps=16)')


def timed_guard():
    events, inner, t = [], Inner(), [0.0]
    g = bridge.GuardedTransport(inner, on_event=lambda e, **f: events.append((e, f)), stage=2, clock=lambda: t[0])
    return g, inner, events, t


def test_resync_bound_is_three_seconds():
    assert bridge.GuardedTransport.RESYNC_LIMIT_S == 3.0
    assert bridge.GuardedTransport.RESYNC_LIMIT_S < bridge.GuardedTransport.DROP_WINDOW_S


def test_no_keyframe_within_the_bound_stops_like_the_first_oversize_frame():
    g, inner, events, t = timed_guard()
    big = frame_packets(56_001, key=True)
    g.write(big)                                          # dropped, resync starts at t=0
    for when in (1.0, 2.0, 2.99):                         # P-frames only: dropped, no stop yet
        t[0] = when
        g.write(frame_packets(5_000))
    assert inner.writes == [] and g.stopped is None
    t[0] = 3.0                                            # still no keyframe 3 s after the drop
    with pytest.raises(bridge.FrameTooLarge) as stop:
        g.write(frame_packets(5_000))
    assert str(stop.value) == MAIN_STOP and g.stopped == MAIN_STOP
    assert events == [('frame_dropped', {'wire_bytes': len(big), 'frame_bytes': 56_001, 'limit': 56_000,
                                         'dropped': 1}),
                      ('frame_guard', {'wire_bytes': len(big), 'frame_bytes': 56_001, 'limit': 56_000,
                                       'dropped': 1})]
    refused(g, HEARTBEAT, bridge.FrameTooLarge)           # nothing at all after the stop, as before resync
    refused(g, frame_packets(1_000, key=True), bridge.FrameTooLarge)
    assert inner.writes == []


def test_late_keyframe_does_not_restart_the_stream():
    g, inner, events, t = timed_guard()
    g.write(frame_packets(60_000, key=True))
    t[0] = 3.5                                            # the first keyframe after the drop comes too late
    with pytest.raises(bridge.FrameTooLarge):
        g.write(frame_packets(1_000, key=True))
    assert inner.writes == [] and [e for e, _ in events] == ['frame_dropped', 'frame_guard']


def test_resync_bound_counts_from_the_first_drop():
    g, inner, events, t = timed_guard()
    g.write(frame_packets(60_000, key=True))              # t=0: first drop
    t[0] = 2.0
    g.write(frame_packets(60_000, key=True))              # a keyframe, also too large: second drop, same resync
    t[0] = 3.0
    with pytest.raises(bridge.FrameTooLarge):
        g.write(frame_packets(1_000))
    assert inner.writes == [] and [e for e, _ in events] == ['frame_dropped'] * 2 + ['frame_guard']


def test_keyframe_within_the_bound_resumes_and_clears_it():
    g, inner, events, t = timed_guard()
    g.write(frame_packets(60_000, key=True))              # t=0: drop
    t[0] = 1.0
    g.write(frame_packets(5_000))                         # P-frame: dropped
    t[0] = 2.9
    key = frame_packets(30_000, key=True)
    g.write(key)                                          # keyframe inside the bound: sent, resync over
    for when in (3.0, 6.0, 9.0):                          # long after the drop: P-frames go out, no stop
        t[0] = when
        g.write(frame_packets(5_000))
    assert inner.writes == [key] + [frame_packets(5_000)] * 3 and not g.resync and g.stopped is None
    t[0] = 20.0
    g.write(frame_packets(60_000, key=True))              # a new drop starts a new bound
    t[0] = 22.9
    g.write(frame_packets(1_000, key=True))
    assert inner.writes[-1] == frame_packets(1_000, key=True) and g.stopped is None


BODY = 11 + 32                                            # DUML V1 header + video header: encoded bytes start here


def written_frames(writes):
    """Encoded-byte size and keyframe flag of every frame that went out, measured from the written bytes."""
    frames, size, key = [], 0, None
    for w in writes:
        k = 0
        while k < len(w):
            n = struct.unpack_from('<H', w, k + 1)[0] & 0x3FF
            if key is None:
                key = w[k + BODY:k + BODY + len(IDR_START)] == IDR_START
            size += n - BODY - 2
            if w[k + 11 + LAST] == 1:
                frames.append((size, key))
                size, key = 0, None
            k += n
    return frames


@pytest.mark.parametrize('seed', range(16))
def test_random_streams_never_send_oversize_resume_only_at_keyframes_and_stop_within_the_bound(seed):
    rnd = random.Random(seed)
    p_key = (0.0, 0.01, 0.05, 0.3)[seed % 4]
    sizes = (1_000, 20_000, 40_000, 56_000, 56_001, 65_000)   # frame_packets: seq fits 16 bits
    g, inner, events, t = timed_guard()
    marks = []                                            # (writes so far, event) when an event happens
    g.on_event = lambda e, **f: (events.append((e, f)), marks.append((len(inner.writes), e)))
    first_drop = None
    for n in range(900):                                  # 15 s at 60 fps
        t[0] = n / 60
        size = rnd.choices(sizes, weights=(50, 30, 10, 4, 3, 3))[0]
        try:
            g.write(frame_packets(size, key=rnd.random() < p_key))
        except bridge.FrameTooLarge:
            break
        if g.resync and first_drop is None:
            first_drop = t[0]
        if not g.resync:
            first_drop = None
        assert first_drop is None or t[0] - first_drop < 3.0   # never a resync past the bound
    frames = written_frames(inner.writes)
    assert all(size <= 56_000 for size, _ in frames)
    for at, e in marks:
        if e == 'frame_dropped' and at < len(frames):
            assert frames[at][1], 'the first frame sent after a drop is not a keyframe'


def test_frame_without_last_flag_cannot_grow_past_the_limit():
    g, inner = guard(2)
    for _ in range(57):
        g.write(video(978, last=False))                   # 55 746 bytes, frame still open
    with pytest.raises(bridge.FrameTooLarge):
        g.write(video(978, last=False))
    assert len(inner.writes) == 57


@needs_upstream
def test_upstream_packets_match_the_templates():
    """CI only (D18): what goggles-bridge at the pin builds passes stage 2 as whole templates."""
    up = bridge.load_upstream()
    from dataclasses import replace
    from goggles_bridge.pc_video import PcVideoPacketizer
    session = up.session.ControlSession(models=bridge.MODELS)
    sent = list(session.poll(0.0))

    def reply(req, payload):
        return replace(req, sender_type=req.receiver_type, sender_id=req.receiver_id, receiver_type=req.sender_type,
                       receiver_id=req.sender_id, is_response=1, ack=2, payload=payload)
    nxt = session.receive(reply(sent[0], b'\0'), 0.1)
    sent += nxt
    sent += session.receive(reply(nxt[0], b'\0E3T ZV900 AC'), 0.2)
    names = [bridge.template_of(bridge.parse_packets(p.serialize())[0]) for p in sent]
    assert names == ['heartbeat', 'identity', 'simulator mode']
    seq = iter(range(1 << 16))
    g, inner = guard(2)
    for size in (1, 977, 978, 979, 56_000):
        g.write(b''.join(PcVideoPacketizer().packetize(b'\x00' * size, lambda: next(seq))))
        assert g.frame_bytes == 0, size                   # the last flag closed the frame
    assert len(inner.writes) == 5
