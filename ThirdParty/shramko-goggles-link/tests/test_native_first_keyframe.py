"""Native capture (--capture sck), adversary of #64 minor-2: no picture leaves before the helper's first keyframe,
like the ffmpeg paths whose first access unit is an IDR."""
from pathlib import Path
import io
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'eyepiece-pc'))
import eyepiece_pc as sender  # noqa: E402
from flvdemux import AUD, START  # noqa: E402

KEY = AUD + START + b'\x67sps' + START + b'\x68pps' + START + b'\x65slice'
PFRAME = AUD + START + b'\x41slice'


def record(au, key=False):
    return struct.pack('<4sIBQ', b'SGLF', len(au), key, 123) + au


def run_reader(data, native=True):
    fq, stats = sender.FreshQueue(60, 1), {'filler_bytes': 0}
    sender.encoder_reader(io.BytesIO(data), fq, sender.PileUpGuard(), stats, sender.PtsClock(), native=native)
    return [key for _item, key, _t in fq.items], stats    # what the reader queued for the sender, in order


def test_p_frames_before_the_first_keyframe_never_leave_and_are_counted():
    keys, stats = run_reader(record(PFRAME) + record(PFRAME) + record(KEY, True) + record(PFRAME))
    assert keys[0] is True, keys
    assert keys == [True, False]
    assert stats['before_first_key_dropped'] == 2


def test_a_helper_that_starts_with_a_keyframe_loses_nothing():
    keys, stats = run_reader(record(KEY, True) + record(PFRAME) + record(PFRAME))
    assert keys == [True, False, False]
    assert 'before_first_key_dropped' not in stats


def test_only_p_frames_queue_nothing_so_the_stall_restart_applies():
    keys, stats = run_reader(record(PFRAME) * 3)
    assert keys == []
    assert stats['before_first_key_dropped'] == 3
