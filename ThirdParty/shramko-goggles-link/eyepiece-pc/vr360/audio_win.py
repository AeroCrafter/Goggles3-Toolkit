"""Sound of the 360 player and the media clock that picks the video frame.

A second ffmpeg decodes the audio of the file to s16le 48 kHz stereo into a pipe; `AudioPlayer` feeds it to a
sink. The real sink is `WaveOutSink`: winmm `waveOut*` through ctypes (no library), the PC's default output.
The clock is the sink's played position (`waveOutGetPosition`), so the picture follows what is heard. A file
without audio, or a PC without an output device, uses `PerfClock` (perf_counter). Both clocks have the same
methods: start(pos_s), now(), pause(), resume(), stop(), `paused`.
The goggles get no sound on our path (the stream is `-an`).
"""
import ctypes
import subprocess
import sys
import threading
import time

RATE = 48000
CHANNELS = 2
BYTES_PER_S = RATE * CHANNELS * 2


def audio_command(ffmpeg, path, pos_s=0.0):
    cmd = [ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error']
    if pos_s > 0:
        cmd += ['-ss', '%.3f' % pos_s]
    return cmd + ['-i', path, '-map', '0:a:0', '-vn', '-sn', '-dn', '-ac', str(CHANNELS), '-ar', str(RATE),
                  '-f', 's16le', 'pipe:1']


class FfmpegAudioSource:
    """read(n) / close() over the ffmpeg audio pipe."""

    def __init__(self, ffmpeg, path, pos_s=0.0):
        self.proc = subprocess.Popen(audio_command(ffmpeg, path, pos_s), stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def read(self, n):
        return self.proc.stdout.read(n)

    def close(self):
        try:
            self.proc.kill()
        except OSError:
            pass
        try:
            self.proc.stdout.close()
            self.proc.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass


class PerfClock:
    """Media clock from perf_counter, for files without audio and after the audio ends."""

    def __init__(self):
        self._pos = 0.0
        self._t0 = None           # perf_counter at the last start/resume, None while paused or stopped
        self.paused = False

    def start(self, pos_s=0.0):
        self._pos = pos_s
        self._t0 = None if self.paused else time.perf_counter()

    def now(self):
        if self._t0 is None:
            return self._pos
        return self._pos + time.perf_counter() - self._t0

    def pause(self):
        if not self.paused:
            self._pos = self.now()
            self._t0 = None
            self.paused = True

    def resume(self):
        if self.paused:
            self.paused = False
            self._t0 = time.perf_counter()

    def stop(self):
        self._pos = self.now()
        self._t0 = None


# ---- winmm waveOut ----

class _WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [('wFormatTag', ctypes.c_ushort), ('nChannels', ctypes.c_ushort),
                ('nSamplesPerSec', ctypes.c_uint), ('nAvgBytesPerSec', ctypes.c_uint),
                ('nBlockAlign', ctypes.c_ushort), ('wBitsPerSample', ctypes.c_ushort), ('cbSize', ctypes.c_ushort)]


class _WAVEHDR(ctypes.Structure):
    _fields_ = [('lpData', ctypes.c_void_p), ('dwBufferLength', ctypes.c_uint), ('dwBytesRecorded', ctypes.c_uint),
                ('dwUser', ctypes.c_size_t), ('dwFlags', ctypes.c_uint), ('dwLoops', ctypes.c_uint),
                ('lpNext', ctypes.c_void_p), ('reserved', ctypes.c_size_t)]


class _MMTIME(ctypes.Structure):
    _fields_ = [('wType', ctypes.c_uint), ('cb', ctypes.c_uint), ('pad', ctypes.c_uint)]


_WAVE_MAPPER = 0xFFFFFFFF
_WHDR_DONE = 0x1
_TIME_BYTES = 0x4


class AudioUnavailable(Exception):
    pass


class WaveOutSink:
    """PCM s16le to the default output device. write() blocks while all buffers are queued."""

    def __init__(self, rate=RATE, channels=CHANNELS, buffers=6, chunk_bytes=BYTES_PER_S // 25):
        if sys.platform != 'win32':
            raise AudioUnavailable('waveOut exists only on Windows')
        w = ctypes.WinDLL('winmm')
        self._w = w
        h = ctypes.c_void_p
        w.waveOutOpen.argtypes = [ctypes.POINTER(h), ctypes.c_uint, ctypes.POINTER(_WAVEFORMATEX), ctypes.c_size_t,
                                  ctypes.c_size_t, ctypes.c_uint]
        for name in ('waveOutPrepareHeader', 'waveOutUnprepareHeader', 'waveOutWrite'):
            getattr(w, name).argtypes = [h, ctypes.POINTER(_WAVEHDR), ctypes.c_uint]
        w.waveOutGetPosition.argtypes = [h, ctypes.POINTER(_MMTIME), ctypes.c_uint]
        for name in ('waveOutPause', 'waveOutRestart', 'waveOutReset', 'waveOutClose'):
            getattr(w, name).argtypes = [h]
        fmt = _WAVEFORMATEX(1, channels, rate, rate * channels * 2, channels * 2, 16, 0)
        self._h = h()
        rc = w.waveOutOpen(ctypes.byref(self._h), _WAVE_MAPPER, ctypes.byref(fmt), 0, 0, 0)
        if rc != 0:
            raise AudioUnavailable('waveOutOpen failed (MMSYSERR %d): no audio output device?' % rc)
        self.bytes_per_s = rate * channels * 2
        self.chunk_bytes = chunk_bytes
        self._data = [ctypes.create_string_buffer(chunk_bytes) for _ in range(buffers)]
        self._hdrs = [_WAVEHDR() for _ in range(buffers)]
        self._queued = [False] * buffers
        self._lock = threading.Lock()
        self._closed = False

    def _free_index(self):
        for i, hdr in enumerate(self._hdrs):
            if not self._queued[i]:
                return i
            if hdr.dwFlags & _WHDR_DONE:
                self._w.waveOutUnprepareHeader(self._h, ctypes.byref(hdr), ctypes.sizeof(_WAVEHDR))
                self._queued[i] = False
                return i
        return None

    def write(self, data, stop=None):
        """Queue up to chunk_bytes of PCM; blocks until a buffer is free (or stop is set)."""
        while True:
            with self._lock:
                if self._closed:
                    return
                i = self._free_index()
                if i is not None:
                    n = min(len(data), self.chunk_bytes)
                    ctypes.memmove(self._data[i], bytes(data[:n]), n)
                    hdr = self._hdrs[i]
                    hdr.lpData = ctypes.cast(self._data[i], ctypes.c_void_p)
                    hdr.dwBufferLength = n
                    hdr.dwFlags = 0
                    self._w.waveOutPrepareHeader(self._h, ctypes.byref(hdr), ctypes.sizeof(_WAVEHDR))
                    self._w.waveOutWrite(self._h, ctypes.byref(hdr), ctypes.sizeof(_WAVEHDR))
                    self._queued[i] = True
                    return
            if stop is not None and stop.is_set():
                return
            time.sleep(0.003)

    def played_bytes(self):
        with self._lock:
            if self._closed:
                return 0
            t = _MMTIME(_TIME_BYTES, 0, 0)
            self._w.waveOutGetPosition(self._h, ctypes.byref(t), ctypes.sizeof(_MMTIME))
            return t.cb

    def pause(self):
        with self._lock:
            self._w.waveOutPause(self._h)

    def resume(self):
        with self._lock:
            self._w.waveOutRestart(self._h)

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._w.waveOutReset(self._h)
            for i, hdr in enumerate(self._hdrs):
                if self._queued[i]:
                    self._w.waveOutUnprepareHeader(self._h, ctypes.byref(hdr), ctypes.sizeof(_WAVEHDR))
            self._w.waveOutClose(self._h)


class AudioPlayer:
    """Feeds a PCM source into a sink in a thread; now() is the media time of what has been played.

    sink_factory() -> object with write(data, stop), played_bytes(), pause(), resume(), close(), chunk_bytes,
    bytes_per_s. source_factory(pos_s) -> object with read(n), close(). When the source ends the clock goes on
    from perf_counter (a video may be longer than its sound).
    """

    def __init__(self, sink_factory, source_factory, log=None):
        self.sink_factory = sink_factory
        self.source_factory = source_factory
        self.log = log or (lambda s: None)
        self.paused = False
        self._pos = 0.0
        self._sink = None
        self._source = None
        self._thread = None
        self._stop = threading.Event()
        self._tail = None             # PerfClock after the source ended and the sink drained
        self._written = 0

    @classmethod
    def for_file(cls, ffmpeg, path, log=None):
        return cls(WaveOutSink, lambda pos: FfmpegAudioSource(ffmpeg, path, pos), log)

    def start(self, pos_s=0.0):
        self.stop()
        # A fresh event per run: a reader of the previous run that outlived stop()'s join still sees "stopping".
        self._stop = threading.Event()
        self._pos = pos_s
        self._tail = None
        self._written = 0
        try:
            self._sink = self.sink_factory()
            if self.paused:
                self._sink.pause()
            self._source = self.source_factory(pos_s)
        except Exception as e:  # noqa: BLE001 - no sound device (AudioUnavailable) or no audio source
            self.log('360: no sound (%s); the picture plays on a system clock' % str(e).splitlines()[0][:160])
            self._fallback(pos_s)
            return
        self._thread = threading.Thread(target=self._run, args=(self._sink, self._source, self._stop), daemon=True,
                                        name='vr360-audio')
        self._thread.start()

    def _fallback(self, pos_s):
        sink, self._sink = self._sink, None
        src, self._source = self._source, None
        for obj in (src, sink):
            if obj is not None:
                try:
                    obj.close()
                except Exception:  # noqa: BLE001
                    pass
        tail = PerfClock()
        if self.paused:
            tail.pause()
        tail.start(pos_s)
        self._tail = tail

    def _run(self, sink, source, stop=None):
        stop = stop if stop is not None else self._stop
        while not stop.is_set():
            try:
                data = source.read(sink.chunk_bytes)
            except (ValueError, OSError):
                # stop() closes the source pipe under this reader: the normal end of a run, not an error.
                # The same error while nobody asked to stop goes up as before.
                if stop.is_set():
                    return
                raise
            if not data:
                break
            sink.write(data, stop)
            self._written += len(data)
        if stop.is_set():
            return
        while not stop.is_set() and sink.played_bytes() < self._written:
            time.sleep(0.005)
        tail = PerfClock()
        if self.paused:
            tail.pause()
        tail.start(self._pos + self._written / sink.bytes_per_s)
        self._tail = tail

    def now(self):
        if self._tail is not None:
            return self._tail.now()
        if self._sink is None:
            return self._pos
        return self._pos + self._sink.played_bytes() / self._sink.bytes_per_s

    def pause(self):
        self.paused = True
        if self._tail is not None:
            self._tail.pause()
        elif self._sink is not None:
            self._sink.pause()

    def resume(self):
        self.paused = False
        if self._tail is not None:
            self._tail.resume()
        elif self._sink is not None:
            self._sink.resume()

    def stop(self):
        self._stop.set()
        if self._sink is not None or self._tail is not None:
            self._pos = self.now()
        src, self._source = self._source, None
        if src is not None:
            src.close()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        sink, self._sink = self._sink, None
        if sink is not None:
            sink.close()
