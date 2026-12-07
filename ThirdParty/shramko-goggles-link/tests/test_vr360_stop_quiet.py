"""A stop of the 360 player ends its reader threads quietly (vr360/decode.py, vr360/audio_win.py).

Live check of 1.4.0: Esc stopped the player, but `vr360-decode` printed "ValueError: I/O operation on closed
file" because stop() closes the ffmpeg pipe while the thread still reads it. Fakes stand in for ffmpeg: a pipe
whose read blocks until close() and then raises like a closed file. A stop must raise nothing in the thread;
the same error while nobody asked to stop must still reach threading.excepthook. No ffmpeg, GPU or goggles.
"""
import threading

from vr360 import audio_win as aw
from vr360 import decode as d


class _ClosingPipe:
    """read / readinto block until close(), then raise like a closed file; or fail at once with `fail`."""

    def __init__(self, fail=None):
        self.fail = fail
        self.closed = threading.Event()
        self.reading = threading.Event()

    def _wait(self):
        self.reading.set()
        if self.fail is not None:
            raise self.fail
        self.closed.wait(5)
        raise ValueError('I/O operation on closed file')

    def readinto(self, mv):
        self._wait()

    def read(self, n):
        self._wait()

    def close(self):
        self.closed.set()


class _FakeProc:
    def __init__(self, pipe):
        self.stdout = pipe

    def kill(self):
        pass

    def wait(self, timeout=None):
        return 0


class _Sink:
    bytes_per_s = aw.BYTES_PER_S
    chunk_bytes = aw.BYTES_PER_S // 25

    def write(self, data, stop=None):
        pass

    def played_bytes(self):
        return 0

    def pause(self):
        pass

    def resume(self):
        pass

    def close(self):
        pass


class _Source:
    def __init__(self, pipe):
        self.pipe = pipe

    def read(self, n):
        return self.pipe.read(n)

    def close(self):
        self.pipe.close()


def _hook(monkeypatch):
    seen = []
    monkeypatch.setattr(threading, 'excepthook', lambda a: seen.append((a.thread.name, a.exc_type.__name__)))
    return seen


def _decoder(pipe):
    info = d.ProbeInfo('x.mp4', 64, 32, 30.0, 'h264', 2.0, False, d.MODE_360, d.STEREO_NONE, 'default')
    dec = d.VideoDecoder(info, 'ffmpeg', cap_w=64, hwaccel=None)
    dec._open = lambda pos_s: _FakeProc(pipe)
    return dec


def test_decoder_stop_ends_the_reader_quietly(monkeypatch):
    seen = _hook(monkeypatch)
    pipe = _ClosingPipe()
    dec = _decoder(pipe)
    dec.start(0.0)
    assert pipe.reading.wait(2)
    th = dec._thread
    dec.stop()                              # Esc / Ctrl+C / end: kill ffmpeg, close the pipe, join
    th.join(2)
    assert not th.is_alive()
    assert seen == [], seen
    assert not dec.eof


def test_decoder_broken_pipe_without_stop_is_still_reported(monkeypatch):
    seen = _hook(monkeypatch)
    dec = _decoder(_ClosingPipe(fail=OSError(22, 'pipe broke')))
    dec.start(0.0)
    th = dec._thread
    th.join(2)
    try:
        assert seen == [('vr360-decode', 'OSError')], seen
    finally:
        dec.stop()


def test_decoder_seek_restart_is_quiet(monkeypatch):
    seen = _hook(monkeypatch)
    pipes = []

    def opener(pos_s):
        pipes.append((pos_s, _ClosingPipe()))
        return _FakeProc(pipes[-1][1])

    dec = _decoder(_ClosingPipe())
    dec._open = opener
    dec.start(10.0)
    assert pipes[0][1].reading.wait(2)
    old = dec._thread
    dec.seek(25.0)                          # start() stops the running reader, then opens at the new time
    old.join(2)
    try:
        assert seen == [], seen
        assert [p for p, _ in pipes] == [10.0, 25.0]
    finally:
        dec.stop()
    assert seen == [], seen


def test_encoder_restart_path_is_quiet_and_continuous(monkeypatch):
    """The sender's in-session encoder restart (autotune step-down / step-up, eyepiece_pc.stop_player and
    start_pipeline): pos = player.media_time(); player.stop(); a new player starts its decoder from pos.
    Live 1.4.0: the old player's vr360-decode thread printed the closed-file traceback right after the
    step-down line."""
    from vr360 import player as pl
    seen = _hook(monkeypatch)
    info = d.ProbeInfo('x.mp4', 64, 32, 30.0, 'h264', 200.0, False, d.MODE_360, d.STEREO_NONE, 'default')
    opened = []

    def run_player(pos_s):
        p = pl.Player360('x.mp4', 50, 60.0, 50.0, lambda: None, None, ffmpeg='ffmpeg', audio=False, info=info)
        p._clock = aw.PerfClock()
        p._decoder = d.VideoDecoder(info, 'ffmpeg', cap_w=64, clock=p._clock.now, hwaccel=None)
        pipe = _ClosingPipe()
        p._decoder._open = lambda pos: (opened.append(pos), _FakeProc(pipe))[1]
        p._clock.start(pos_s)
        p._decoder.start(pos_s)
        assert pipe.reading.wait(2)
        return p

    first = run_player(69.7)
    th = first._decoder._thread
    pos = first.media_time()                # what stop_player() hands to the next encoder
    first.stop()
    th.join(2)
    second = run_player(pos)
    try:
        assert seen == [], seen
        assert not th.is_alive()
        assert 69.7 <= pos < 70.5 and opened == [69.7, pos], (pos, opened)
    finally:
        second.stop()
    assert seen == [], seen


def test_audio_stop_ends_the_reader_quietly(monkeypatch):
    seen = _hook(monkeypatch)
    pipe = _ClosingPipe()
    p = aw.AudioPlayer(_Sink, lambda pos: _Source(pipe))
    p.start(0.0)
    assert pipe.reading.wait(2)
    th = p._thread
    p.stop()
    th.join(2)
    assert not th.is_alive()
    assert seen == [], seen


def test_audio_broken_pipe_without_stop_is_still_reported(monkeypatch):
    seen = _hook(monkeypatch)
    p = aw.AudioPlayer(_Sink, lambda pos: _Source(_ClosingPipe(fail=OSError(22, 'pipe broke'))))
    p.start(0.0)
    th = p._thread
    th.join(2)
    try:
        assert seen == [('vr360-audio', 'OSError')], seen
    finally:
        p.stop()
