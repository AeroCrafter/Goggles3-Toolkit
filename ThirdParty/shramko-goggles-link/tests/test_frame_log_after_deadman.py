"""Fix D6 with --log-frames (adversary of #64, minor-1): after the dead-man stop the frame log gets one summary
line, not an 'attempt' line per frame, and no byte leaves."""
from pathlib import Path
import sys
import threading
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'eyepiece-pc'))
import eyepiece_pc as sender  # noqa: E402
from flvdemux import AUD, START  # noqa: E402

KEY = AUD + START + b'\x67sps' + START + b'\x68pps' + START + b'\x65slice'


class Parked(Exception):
    pass


def _park():
    raise Parked()


def test_after_deadman_three_frames_give_one_summary_line_and_no_byte(monkeypatch):
    monkeypatch.setattr(sender, '_PARK_LINE', threading.Lock(), raising=False)
    monkeypatch.setattr(sender, 'deadman_stopping', lambda: True)
    monkeypatch.setattr(sender, 'park_if_stopping', _park)
    lines, sock = [], mock.Mock()
    for n in range(3):
        with pytest.raises(Parked):
            sender.send_video(sock, KEY, n * 16666, True, lines.append)
    sock.sendall.assert_not_called()
    assert len(lines) == 1, lines
    assert 'state=parked' in lines[0] and 'reason=deadman' in lines[0]
    assert not any('state=attempt' in line for line in lines)


def test_after_deadman_without_frame_log_nothing_is_printed(monkeypatch, capsys):
    monkeypatch.setattr(sender, '_PARK_LINE', threading.Lock(), raising=False)
    monkeypatch.setattr(sender, 'deadman_stopping', lambda: True)
    monkeypatch.setattr(sender, 'park_if_stopping', _park)
    sock = mock.Mock()
    with pytest.raises(Parked):
        sender.send_video(sock, KEY, 0, True)
    sock.sendall.assert_not_called()
    assert capsys.readouterr().out == ''


def test_before_deadman_one_attempt_line_per_frame_and_the_frame_is_sent(monkeypatch):
    monkeypatch.setattr(sender, '_PARK_LINE', threading.Lock(), raising=False)
    monkeypatch.setattr(sender, 'deadman_stopping', lambda: False)
    lines, sock = [], mock.Mock()
    sender.send_video(sock, KEY, 0, True, lines.append)
    sender.send_video(sock, KEY, 16666, True, lines.append)
    assert sock.sendall.call_count == 2
    assert len(lines) == 2 and all('state=attempt' in line for line in lines)
