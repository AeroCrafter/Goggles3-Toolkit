"""eyepiece-pc/selftest.py probe(): without ffprobe next to ffmpeg (the macOS package carries ffmpeg alone) the
size check must read ffmpeg's own stream line instead of failing "decodes as 1920x1080" on a good stream
(seen in the first macOS package run, 2026-12-04)."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'eyepiece-pc'))
import selftest  # noqa: E402

GOOD = ("Input #0, h264, from 'rx.h264':\n  Duration: N/A, bitrate: N/A\n"
        "  Stream #0:0: Video: h264 (High), yuv420p(progressive), 1920x1080, 100 fps, 100 tbr, 1200k tbn\n"
        "At least one output file must be specified\n")


def test_stream_line_reads_codec_and_size():
    assert selftest.stream_line(GOOD) == {'codec_name': 'h264', 'width': 1920, 'height': 1080}
    assert selftest.stream_line("Stream #0:0: Video: h264 (Main), yuv420p, 1280x720 [SAR 1:1 DAR 16:9], 60 fps") == {
        'codec_name': 'h264', 'width': 1280, 'height': 720}


def test_stream_line_without_a_video_stream_is_empty():
    assert selftest.stream_line('rx.h264: Invalid data found when processing input\n') == {}
    assert selftest.stream_line('') == {}
    assert selftest.stream_line("Stream #0:0: Audio: aac (LC), 48000 Hz, stereo, fltp, 128 kb/s") == {}


def _fake_run(decode_rc, info):
    def run(cmd, **kw):
        if '-f' in cmd:                                   # the decode pass
            return subprocess.CompletedProcess(cmd, decode_rc, '', '' if decode_rc == 0 else 'error while decoding')
        return subprocess.CompletedProcess(cmd, 1, '', info)   # the info pass: ffmpeg exits 1 without an output
    return run


def test_probe_without_ffprobe_gives_the_size(tmp_path, monkeypatch):
    ffmpeg = tmp_path / 'ffmpeg'
    ffmpeg.write_bytes(b'')
    monkeypatch.setattr(selftest.subprocess, 'run', _fake_run(0, GOOD))
    import shutil
    monkeypatch.setattr(shutil, 'which', lambda name: None)
    pr = selftest.probe(str(ffmpeg), tmp_path / 'rx.h264')
    assert (pr['width'], pr['height'], pr['decode_returncode']) == (1920, 1080, 0)


def test_a_failed_decode_does_not_pass_the_size_check(tmp_path, monkeypatch):
    ffmpeg = tmp_path / 'ffmpeg'
    ffmpeg.write_bytes(b'')
    monkeypatch.setattr(selftest.subprocess, 'run', _fake_run(1, GOOD))
    import shutil
    monkeypatch.setattr(shutil, 'which', lambda name: None)
    pr = selftest.probe(str(ffmpeg), tmp_path / 'rx.h264')
    r = {'first_type': selftest.ep.EP_STREAM, 'stream': {'w': 1920, 'h': 1080, 'codec': 0, 'fps': 100},
         'video': 300, 'keys': 3, 'key_mismatch': 0, 'malformed': 0, 'bytes': 1}
    out = selftest.checks(r, pr, {'fps': 100, 'sent': 300}, 300)
    assert out['decodes as 1920x1080'] is False
