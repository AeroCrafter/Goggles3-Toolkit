"""Adversary (intake stage 4, #148): the frame guard on streams split into writes at random packet boundaries.

The PR's own random test writes exactly one whole frame per write. Here a write carries any number of packets:
several frames in one write, one frame over many writes. Every packet has a unique sequence number, so what
went out is mapped back to the frames that came in. Invariants:
  - no frame that went out has more than 56 000 encoded bytes;
  - every frame that went out is a whole input frame, its packets contiguous and in order (no stitching);
  - a partial frame goes out only as the last thing before a stop;
  - after a dropped frame the next frame that goes out starts with a keyframe;
  - a resync never outlives RESYNC_LIMIT_S without a stop at the next frame start.
"""
import random
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))

import bridge_goggles2 as bridge  # noqa: E402
import duml  # noqa: E402

HOST, G28_1, LAST = 0x2A, 0x3C, 2
IDR = b'\x00\x00\x00\x01\x65'
PSLICE = b'\x00\x00\x00\x01\x41'
LIMIT = 56_000


class Inner:
    def __init__(self):
        self.writes = []

    def write(self, data):
        self.writes.append(bytes(data))

    def read(self, timeout_ms=100):
        return b''

    def close(self):
        pass


def packet(seq, encoded, last):
    header = bytearray(32)
    header[LAST] = 1 if last else 0
    body = bytes([HOST, G28_1, seq & 0xFF, seq >> 8, 0x00, bridge.VIDEO[0], bridge.VIDEO[1]]) + bytes(header) + encoded
    return duml.frame(body)


def make_stream(rnd, n_frames, p_key):
    """[(frame id, size, key, [(seq, packet bytes)])]"""
    frames, seq = [], 0
    for f in range(n_frames):
        size = rnd.choices((800, 5_000, 20_000, 45_000, 56_000, 56_001, 70_000),
                           weights=(10, 40, 25, 10, 4, 4, 7))[0]
        key = f == 0 or rnd.random() < p_key
        enc = (IDR if key else PSLICE) + b'\xaa' * (size - 5)
        pkts, k = [], 0
        while k < size:
            n = min(bridge.V1_CHUNK, size - k)
            pkts.append((seq, packet(seq, enc[k:k + n], k + n == size)))
            seq += 1
            k += n
        frames.append((f, size, key, pkts))
    assert seq < 65536
    return frames


def out_seqs(writes):
    seqs = []
    for w in writes:
        k = 0
        while k < len(w):
            n = struct.unpack_from('<H', w, k + 1)[0] & 0x3FF
            seqs.append(struct.unpack_from('<H', w, k + 6)[0])
            k += n
    return seqs


@pytest.mark.parametrize('seed', range(60))
def test_random_write_boundaries(seed):
    rnd = random.Random(1000 + seed)
    frames = make_stream(rnd, 300, (0.0, 0.02, 0.1, 0.4)[seed % 4])
    where = {}                                            # seq -> (frame id, index in frame)
    for f, _size, _key, pkts in frames:
        for i, (s, _b) in enumerate(pkts):
            where[s] = (f, i)
    flat = [(f, s, b) for f, _size, _key, pkts in frames for s, b in pkts]
    t = [0.0]
    events, inner = [], Inner()
    g = bridge.GuardedTransport(inner, on_event=lambda e, **kw: events.append((e, t[0])), stage=2,
                                clock=lambda: t[0])
    k, stopped = 0, False
    max_write = (1, 3, 40, 200)[seed % 4 if seed < 40 else rnd.randrange(4)]
    while k < len(flat):
        n = rnd.randint(1, max_write)
        chunk = flat[k:k + n]
        t[0] = chunk[-1][0] / 60.0                       # 60 fps: clock at the frame of the last packet
        try:
            g.write(b''.join(b for _f, _s, b in chunk))
        except bridge.FrameTooLarge:
            stopped = True
            break
        k += n
    sent = [where[s] for s in out_seqs(inner.writes)]
    # group the sent packets by frame, in order
    groups = []
    for f, i in sent:
        if groups and groups[-1][0] == f:
            groups[-1][1].append(i)
        else:
            groups.append((f, [i]))
    ids = [f for f, _ in groups]
    assert ids == sorted(set(ids)), 'a frame went out twice or out of order'
    by_id = {f: (size, key, pkts) for f, size, key, pkts in frames}
    for n_g, (f, idx) in enumerate(groups):
        size, key, pkts = by_id[f]
        assert idx == list(range(len(idx))), 'frame %d: packets not contiguous from its start' % f
        whole = len(idx) == len(pkts)
        sent_bytes = sum(len(pkts[i][1]) - 13 - 32 for i in idx)
        assert sent_bytes <= LIMIT, 'frame %d: %d encoded bytes went out' % (f, sent_bytes)
        if not whole:
            assert stopped and n_g == len(groups) - 1, 'frame %d went out partially without a stop' % f
    # after any dropped frame (one that did not go out) the next frame that goes out is a keyframe
    sent_ids = set(ids)
    for a, b in zip(ids, ids[1:]):
        if any(x not in sent_ids for x in range(a + 1, b)):
            assert by_id[b][1], 'frame %d went out right after a drop and is not a keyframe' % b
    if ids and ids[0] != 0:
        assert by_id[ids[0]][1]
    # the bound: no frame goes out later than RESYNC_LIMIT_S after a drop that no keyframe answered
    drops = [tt for e, tt in events if e == 'frame_dropped']
    assert all(e in ('frame_dropped', 'frame_guard') for e, _ in events)
    if drops and not stopped:
        assert not g.resync or t[0] - (g.resync_since or t[0]) < g.RESYNC_LIMIT_S + 1 / 60 + 1e-9
