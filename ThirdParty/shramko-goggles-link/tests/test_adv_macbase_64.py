"""Adversary (intake stage 4) for PR #64 on current main: the tests of its two findings (minor-1, minor-2)."""
from pathlib import Path
import io
import struct
import sys
import time
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'eyepiece-pc'))
import eyepiece_pc as sender  # noqa: E402
from flvdemux import AUD, START  # noqa: E402

KEY = AUD + START + b'\x67sps' + START + b'\x68pps' + START + b'\x65slice'
PFRAME = AUD + START + b'\x41slice'


def record(au, key=False):
    return struct.pack('<4sIBQ', b'SGLF', len(au), key, 123) + au


class Parked(Exception):
    pass


def test_no_frame_log_line_after_deadman(monkeypatch):
    """Fix D6: after dead-man no line and no byte. send_video logs 'video_tx state=attempt' before
    goggles_send parks, so --log-frames prints a send attempt for a frame that never leaves."""
    def park():
        raise Parked()
    monkeypatch.setattr(sender, 'park_if_stopping', park)
    lines, sock = [], mock.Mock()
    with pytest.raises(Parked):
        sender.send_video(sock, KEY, 0, True, lines.append)
    sock.sendall.assert_not_called()
    assert lines == []


def test_native_reader_never_hands_a_p_frame_out_before_the_first_keyframe():
    """The native helper is a separate process; a first record that is not a keyframe reaches the goggles
    first, because FreshQueue starts with need_idr=False (the ffmpeg path relies on ffmpeg's first IDR too)."""
    fq = sender.FreshQueue(60, 1)
    sender.encoder_reader(io.BytesIO(record(PFRAME, False) + record(KEY, True)), fq, sender.PileUpGuard(),
                          {'filler_bytes': 0}, sender.PtsClock(), native=True)
    first = fq.pick(time.monotonic())
    assert first is not None
    assert first[1] is True, 'first picture handed to the sender is not a keyframe'
