"""Media clock of the 360 player (vr360/audio_win.py).

AudioPlayer with a fake sink that consumes PCM at real time: the clock advances 1.0 s +-2 % per second, stops
while paused, starts at the seek position, and goes on from perf_counter after the sound ends. PerfClock (files
without audio) obeys the same rules. One smoke test opens the real waveOut device and plays 0.4 s of silence;
it skips without Windows or without an output device (a skip is not a pass).
"""
import sys
import threading
import time

import pytest

from vr360 import audio_win as aw


class FakeSink:
    """Consumes PCM at real time from the moment of creation, like a sound card; keeps 0.2 s queued at most."""

    def __init__(self, bytes_per_s=aw.BYTES_PER_S):
        self.bytes_per_s = bytes_per_s
        self.chunk_bytes = bytes_per_s // 25
        self.written = 0
        self._played_before = 0.0
        self._t0 = time.perf_counter()
        self._paused = False
        self._lock = threading.Lock()
        self.closed = False

    def _played(self):
        run = 0.0 if self._paused else time.perf_counter() - self._t0
        return min(self.written, int(self._played_before + run * self.bytes_per_s))

    def write(self, data, stop=None):
        while self.written - self.played_bytes() > self.bytes_per_s // 5:
            if stop is not None and stop.is_set():
                return
            time.sleep(0.002)
        with self._lock:
            self.written += len(data)

    def played_bytes(self):
        with self._lock:
            return self._played()

    def pause(self):
        with self._lock:
            if not self._paused:
                self._played_before = self._played()
                self._paused = True

    def resume(self):
        with self._lock:
            if self._paused:
                self._paused = False
                self._t0 = time.perf_counter()

    def close(self):
        self.closed = True


class SilenceSource:
    def __init__(self, total_bytes=None):
        self.left = total_bytes
        self.closed = False

    def read(self, n):
        if self.closed:
            return b''
        if self.left is not None:
            n = min(n, self.left)
            self.left -= n
        return bytes(n)

    def close(self):
        self.closed = True


def _rate(clock, seconds=1.0):
    c0, t0 = clock.now(), time.perf_counter()
    time.sleep(seconds)
    return (clock.now() - c0) / (time.perf_counter() - t0)


def _check_clock(clock, start_pos):
    clock.start(start_pos)
    assert abs(clock.now() - start_pos) < 0.05
    for _ in range(2):
        rate = _rate(clock)
        assert 0.98 <= rate <= 1.02, rate
    clock.pause()
    time.sleep(0.05)
    p0 = clock.now()
    time.sleep(0.4)
    assert abs(clock.now() - p0) < 0.005, 'clock moved while paused'
    clock.resume()
    rate = _rate(clock, 0.5)
    assert 0.98 <= rate <= 1.02, rate


def test_audio_player_clock_real_time_and_pause():
    sinks = []

    def sink_factory():
        sinks.append(FakeSink())
        return sinks[-1]

    p = aw.AudioPlayer(sink_factory, lambda pos: SilenceSource())
    try:
        _check_clock(p, 10.0)
        p.start(42.0)                      # seek: a new sink and source at the new position
        assert abs(p.now() - 42.0) < 0.05
        assert sinks[0].closed
    finally:
        p.stop()


def test_audio_player_goes_on_after_the_sound_ends():
    p = aw.AudioPlayer(FakeSink, lambda pos: SilenceSource(aw.BYTES_PER_S // 5))   # 0.2 s of sound
    try:
        p.start(5.0)
        time.sleep(0.6)
        assert p.now() > 5.5, p.now()
        p.pause()
        time.sleep(0.02)
        c = p.now()
        time.sleep(0.2)
        assert abs(p.now() - c) < 0.005
    finally:
        p.stop()


def test_perf_clock_same_rules():
    _check_clock(aw.PerfClock(), 3.0)


def test_audio_command_is_pcm_48k_stereo():
    cmd = aw.audio_command('ffmpeg', 'a.mp4', 3.0)
    s = ' '.join(cmd)
    assert '-ss 3.000 -i a.mp4' in s
    assert '-f s16le' in s and '-ar 48000' in s and '-ac 2' in s and cmd[-1] == 'pipe:1'
    assert '-nostdin' in cmd


@pytest.mark.skipif(sys.platform != 'win32', reason='waveOut exists only on Windows')
def test_waveout_plays_silence_and_position_moves():
    try:
        sink = aw.WaveOutSink()
    except aw.AudioUnavailable as e:
        pytest.skip(str(e))
    try:
        silence = bytes(sink.chunk_bytes)
        for _ in range(10):                # 0.4 s
            sink.write(silence)
        t0 = time.perf_counter()
        while sink.played_bytes() == 0 and time.perf_counter() - t0 < 1.0:
            time.sleep(0.01)
        b0, t0 = sink.played_bytes(), time.perf_counter()
        time.sleep(0.15)
        rate = (sink.played_bytes() - b0) / (time.perf_counter() - t0) / sink.bytes_per_s
        assert b0 > 0 and 0.7 < rate < 1.3, (b0, rate)
    finally:
        sink.close()
