"""Video side of the 360 player: probe a file, detect projection and stereo layout, decode to capped NV12.

No ffprobe is bundled, so probing reads the stderr of `ffmpeg -i <file>` (size, fps, codec, duration, audio,
`spherical:` / `stereo3d:` side data). The file name adds what side data does not say: `_LR`, `_SBS`, `_3dh`
(side by side), `_TB`, `_3dv` (top and bottom), `_180` (180 degree video). Stereo files are cropped to the
left / top eye by ffmpeg, so the renderer always gets a mono equirect. Non-equirect projections are refused with
one line (`Refused`), before anything else starts.

Decoding is one ffmpeg process per position: `-hwaccel auto` (d3d11va on Windows, software when that fails),
crop + scale to the cap, `format=nv12`, raw frames to a pipe. `VideoDecoder.start()` runs a reader thread that
paces frames by a media clock (audio clock of `audio_win.py`, or `PerfClock`) and keeps the newest frame in a
triple buffer; the render thread takes it with `acquire()` / `release()` without a copy.
"""
import os
import re
import subprocess
import sys
import threading
import time
from collections import deque

DEFAULT_CAP_W = 3840            # stage 3 measured whether 5760 fits the pipe: see the lane file "Stage 3 result"
VIDEO_EXTS = ('.mp4', '.mkv', '.mov', '.webm', '.m4v')
REFUSED_EXTS = {'.360': 'GoPro .360 (EAC cubemap)', '.insv': 'Insta360 .insv (dual fisheye, not stitched)',
                '.lrv': 'low resolution preview (.lrv)'}

MODE_360 = '360'
MODE_180 = '180'
STEREO_NONE = 'none'
STEREO_SBS = 'sbs'
STEREO_TB = 'tb'

_TOK = r'(?:^|[_\-. ])(%s)(?=$|[_\-. ])'
_NAME_SBS = re.compile(_TOK % r'lr|sbs|3dh|rl', re.I)
_NAME_TB = re.compile(_TOK % r'tb|ou|3dv|bt', re.I)
_NAME_180 = re.compile(_TOK % r'180|vr180|180x180', re.I)
_NAME_REFUSE = re.compile(_TOK % r'cube|cubemap|eac|fisheye|dualfisheye|fish', re.I)

_RE_DURATION = re.compile(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)')
_RE_VIDEO = re.compile(r'Stream #\d+:\d+.*?: Video: (\w+).*?,\s*(\d{2,5})x(\d{2,5})')
_RE_FPS = re.compile(r'([\d.]+)\s*(?:fps|tbr)\b')
_RE_AUDIO = re.compile(r'Stream #\d+:\d+.*?: Audio: ')
_RE_SPHERICAL = re.compile(r'spherical:\s*([a-z][a-z ]*[a-z]|\S+)', re.I)
_RE_BOUNDS = re.compile(r'\[\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]')
_RE_STEREO = re.compile(r'stereo3d:\s*([a-z0-9][a-z0-9 ]*[a-z0-9]|\S+)', re.I)


class Refused(Exception):
    """The file cannot be played as 360 video; str(e) is the one line for the user."""


def refusal_line(path, reason):
    return ('360: cannot play %s: %s. Only equirectangular 360 or 180 video is supported (mp4, mkv, mov, webm).'
            % (os.path.basename(path), reason))


class ProbeInfo:
    def __init__(self, path, width, height, fps, codec, duration, has_audio, mode, stereo, layout_from):
        self.path = path
        self.width = width
        self.height = height
        self.fps = fps
        self.codec = codec
        self.duration = duration          # seconds or None
        self.has_audio = has_audio
        self.mode = mode                  # MODE_360 | MODE_180
        self.stereo = stereo              # stored layout; the decoder crops it to one eye
        self.layout_from = layout_from    # 'side data' | 'name' | 'default'

    def describe(self):
        d = '%.1f s' % self.duration if self.duration else 'unknown length'
        return '%s %dx%d %.3g fps, %s, %s %s (%s), audio %s' % (
            self.codec, self.width, self.height, self.fps, d, self.mode, self.stereo, self.layout_from,
            'yes' if self.has_audio else 'no')


def name_layout(path):
    """(refuse_reason | None, stereo | None, is_180) from the file name alone."""
    base = os.path.basename(path)
    stem, ext = os.path.splitext(base)
    if ext.lower() in REFUSED_EXTS:
        return REFUSED_EXTS[ext.lower()], None, False
    m = _NAME_REFUSE.search(stem)
    if m:
        return 'the name says %r (not equirectangular)' % m.group(1), None, False
    stereo = None
    if _NAME_SBS.search(stem):
        stereo = STEREO_SBS
    elif _NAME_TB.search(stem):
        stereo = STEREO_TB
    return None, stereo, bool(_NAME_180.search(stem))


def parse_probe(path, text):
    """Build ProbeInfo from the stderr of `ffmpeg -i path`; raises Refused."""
    reason, n_stereo, n_180 = name_layout(path)
    if reason:
        raise Refused(refusal_line(path, reason))
    vm = None
    fps = 0.0
    for line in text.splitlines():
        m = _RE_VIDEO.search(line)
        if m and vm is None:
            vm = m
            f = _RE_FPS.search(line[m.end():])
            fps = float(f.group(1)) if f else 0.0
    if vm is None:
        last = [ln.strip() for ln in text.splitlines() if ln.strip()]
        raise Refused(refusal_line(path, 'no video stream (%s)' % (last[-1][:120] if last else 'ffmpeg said nothing')))
    codec, width, height = vm.group(1), int(vm.group(2)), int(vm.group(3))
    dm = _RE_DURATION.search(text)
    duration = (int(dm.group(1)) * 3600 + int(dm.group(2)) * 60 + float(dm.group(3))) if dm else None
    has_audio = bool(_RE_AUDIO.search(text))

    mode, stereo, src = MODE_360, STEREO_NONE, 'default'
    sm = _RE_SPHERICAL.search(text)
    if sm:
        proj = sm.group(1).strip().lower()
        if proj == 'half equirectangular':
            mode = MODE_180
        elif proj == 'tiled equirectangular':
            bm = _RE_BOUNDS.search(text[sm.end():sm.end() + 200])
            if bm is None or any(int(g) for g in bm.groups()):
                raise Refused(refusal_line(path, 'projection %r with cropped bounds' % proj))
        elif proj != 'equirectangular':
            raise Refused(refusal_line(path, 'projection %r' % proj))
        src = 'side data'
    st = _RE_STEREO.search(text)
    if st:
        kind = st.group(1).strip().lower()
        if kind.startswith('side by side'):
            stereo = STEREO_SBS
        elif kind.startswith('top and bottom'):
            stereo = STEREO_TB
        elif kind not in ('2d', 'mono'):
            raise Refused(refusal_line(path, 'stereo layout %r' % kind))
        src = 'side data'
    if stereo == STEREO_NONE and n_stereo:
        stereo = n_stereo
        src = 'name' if src == 'default' else src
    if mode == MODE_360 and n_180:
        mode = MODE_180
        src = 'name' if src == 'default' else src
    if not fps:
        fps = 30.0
    return ProbeInfo(path, width, height, fps, codec, duration, has_audio, mode, stereo, src)


def probe(path, ffmpeg, timeout=20):
    """Probe a file with `ffmpeg -i` (no ffprobe in the build). Raises Refused."""
    reason, _, _ = name_layout(path)
    if reason:
        raise Refused(refusal_line(path, reason))
    if not os.path.isfile(path):
        raise Refused(refusal_line(path, 'file not found'))
    try:
        p = subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-i', path], capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired:
        raise Refused(refusal_line(path, 'probing the file timed out after %d s' % timeout)) from None
    except OSError as e:
        raise Refused(refusal_line(path, 'cannot run ffmpeg (%s)' % str(e)[:120])) from None
    return parse_probe(path, p.stderr.decode('utf-8', 'replace'))


def output_size(info, cap_w=DEFAULT_CAP_W):
    """(crop filter | None, out_w, out_h) after the one-eye crop and the width cap; both even."""
    w, h = info.width, info.height
    crop = None
    if info.stereo == STEREO_SBS:
        crop, w = 'crop=iw/2:ih:0:0', w // 2
    elif info.stereo == STEREO_TB:
        crop, h = 'crop=iw:ih/2:0:0', h // 2
    if cap_w and w > cap_w:
        h = h * cap_w / w
        w = cap_w
    return crop, int(w) // 2 * 2, int(round(h / 2.0)) * 2


def decode_command(ffmpeg, info, pos_s=0.0, cap_w=DEFAULT_CAP_W, hwaccel='auto'):
    crop, ow, oh = output_size(info, cap_w)
    vf = ([crop] if crop else []) + ['scale=%d:%d:flags=bilinear' % (ow, oh), 'format=nv12']
    cmd = [ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'verbose']
    if hwaccel:
        cmd += ['-hwaccel', hwaccel]
    if pos_s > 0:
        cmd += ['-ss', '%.3f' % pos_s]
    cmd += ['-i', info.path, '-map', '0:v:0', '-an', '-sn', '-dn', '-vf', ','.join(vf),
            '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'nv12', 'pipe:1']
    return cmd


_HWACCEL_PICKED = {}


def pick_hwaccel(ffmpeg):
    """'cuda' when ffmpeg can open a CUDA device (NVIDIA GPU), else 'auto'. On the lane PC `-hwaccel auto`
    chose dxva2 and gave 34 fps for HEVC 5760x2880 to the pipe; `cuda` gave 65 fps, d3d11va 26 fps."""
    if ffmpeg not in _HWACCEL_PICKED:
        choice = 'auto'
        try:
            p = subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error', '-init_hw_device', 'cuda',
                                '-f', 'lavfi', '-i', 'nullsrc=s=64x64:d=0.04', '-f', 'null', '-'],
                               capture_output=True, timeout=15, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if p.returncode == 0:
                choice = 'cuda'
        except (OSError, subprocess.TimeoutExpired):
            pass
        _HWACCEL_PICKED[ffmpeg] = choice
    return _HWACCEL_PICKED[ffmpeg]


PIPE_BYTES = 4 << 20


def popen_big_pipe(cmd, stderr=subprocess.DEVNULL):
    """Popen with stdout on a pipe of PIPE_BYTES (Windows). The default anonymous pipe of Popen gives ~32 KB per
    read and held 692 MB/s (5760x2880 at 27.8 fps) on the lane PC; a 1 MB+ pipe gave 1411 MB/s (56.7 fps)."""
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    if sys.platform == 'win32':
        try:
            import _winapi
            import msvcrt
            r, w = _winapi.CreatePipe(None, PIPE_BYTES)
            rfd = msvcrt.open_osfhandle(r, os.O_RDONLY)
            wfd = msvcrt.open_osfhandle(w, 0)
        except (ImportError, OSError):
            pass
        else:
            try:
                proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=wfd, stderr=stderr,
                                        creationflags=flags)
            except BaseException:
                os.close(rfd)
                raise
            finally:
                os.close(wfd)
            proc.stdout = open(rfd, 'rb', buffering=0)  # noqa: SIM115 (closed by VideoDecoder._close)
            return proc
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=stderr, bufsize=0,
                            creationflags=flags)


def _read_full(f, mv):
    got, n = 0, len(mv)
    while got < n:
        k = f.readinto(mv[got:])
        if not k:
            return got
        got += k
    return got


class VideoDecoder:
    """One file, decoded to NV12 out_w x out_h. Frame n has media time pos + n / fps."""

    def __init__(self, info, ffmpeg, cap_w=DEFAULT_CAP_W, clock=None, hwaccel='pick', log=None):
        """hwaccel: 'pick' (pick_hwaccel), an ffmpeg -hwaccel name, or None / 'none' (software)."""
        if hwaccel == 'pick':
            hwaccel = pick_hwaccel(ffmpeg)
        elif hwaccel == 'none':
            hwaccel = None
        self.info = info
        self.ffmpeg = ffmpeg
        self.cap_w = cap_w
        self.clock = clock                # callable -> media seconds, or None (as fast as the pipe goes)
        self.hwaccel = hwaccel
        self.log = log or (lambda s: None)
        _, self.out_w, self.out_h = output_size(info, cap_w)
        self.frame_bytes = self.out_w * self.out_h * 3 // 2
        self.hwaccel_used = None
        self.stderr_tail = deque(maxlen=20)
        self._proc = None
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._bufs = None
        self._ready = None                # (index, n, t) newest published frame
        self._in_use = None
        self._taken_n = -1
        self.decoded = 0
        self.dropped = 0
        self.eof = False
        self._rate_t = deque(maxlen=60)

    # ---- process ----
    def command(self, pos_s=0.0):
        return decode_command(self.ffmpeg, self.info, pos_s, self.cap_w, self.hwaccel)

    def _drain_stderr(self, proc):
        for raw in iter(proc.stderr.readline, b''):
            line = raw.decode('utf-8', 'replace').rstrip()
            if not line:
                continue
            low = line.lower()
            if self.hwaccel_used is None and ('hwaccel' in low or 'd3d11va' in low or 'dxva2' in low
                                              or 'cuda' in low or 'qsv' in low):
                self.hwaccel_used = line.strip()[:160]
            if 'error' in low or 'failed' in low or 'invalid' in low:
                self.stderr_tail.append(line)

    def _open(self, pos_s):
        proc = popen_big_pipe(self.command(pos_s), stderr=subprocess.PIPE)
        threading.Thread(target=self._drain_stderr, args=(proc,), daemon=True, name='vr360-dec-err').start()
        return proc

    @staticmethod
    def _close(proc):
        if proc is None:
            return
        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.stdout.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass

    def frames(self, pos_s=0.0, buf=None):
        """Unpaced generator of (n, t, memoryview) reading straight into one reused buffer (tests, bench)."""
        buf = buf if buf is not None else bytearray(self.frame_bytes)
        mv = memoryview(buf)
        proc = self._open(pos_s)
        try:
            n = 0
            while _read_full(proc.stdout, mv) == self.frame_bytes:
                yield n, pos_s + n / self.info.fps, mv
                n += 1
        finally:
            self._close(proc)

    # ---- paced reader thread with a triple buffer ----
    def start(self, pos_s=0.0):
        self.stop()
        # A fresh event per run: a reader of the previous run that outlived stop()'s join still sees "stopping".
        self._stop = threading.Event()
        if self._bufs is None:
            self._bufs = [bytearray(self.frame_bytes) for _ in range(3)]
        with self._lock:
            self._ready = None
            self._taken_n = -1
        self.eof = False
        self._proc = self._open(pos_s)
        self._thread = threading.Thread(target=self._run, args=(self._proc, pos_s, self._stop), daemon=True,
                                        name='vr360-decode')
        self._thread.start()
        self.log('decode: %s -> %dx%d nv12, hwaccel %s, from %.1f s'
                 % (self.info.describe(), self.out_w, self.out_h, self.hwaccel or 'off', pos_s))

    def _run(self, proc, pos_s, stop=None):
        stop = stop if stop is not None else self._stop
        fps = self.info.fps
        n = 0
        while not stop.is_set():
            with self._lock:
                busy = {self._ready[0] if self._ready else None, self._in_use}
            w = next(i for i in range(3) if i not in busy)
            try:
                got = _read_full(proc.stdout, memoryview(self._bufs[w]))
            except (ValueError, OSError):
                # stop() kills ffmpeg and closes this pipe under the reader: that is the normal end of a run.
                # The same error while nobody asked to stop is a real failure and goes up as before.
                if stop.is_set():
                    return
                raise
            if got != self.frame_bytes:
                self.eof = not stop.is_set()
                return
            t = pos_s + n / fps
            n += 1
            self.decoded += 1
            self._rate_t.append(time.perf_counter())
            if self.clock is not None:
                while not stop.is_set():
                    ahead = t - self.clock()
                    if ahead <= 0.001:
                        break
                    time.sleep(min(ahead, 0.005))
            with self._lock:
                if self._ready is not None and self._ready[1] > self._taken_n:
                    self.dropped += 1
                self._ready = (w, n - 1, t)

    def acquire(self, newer_than=-1):
        """Newest frame (n, t, memoryview) if its n > newer_than, else None. Call release() after use."""
        with self._lock:
            r = self._ready
            if r is None or r[1] <= newer_than:
                return None
            self._in_use = r[0]
            self._taken_n = r[1]
        return r[1], r[2], memoryview(self._bufs[r[0]])

    def release(self):
        with self._lock:
            self._in_use = None

    def decoded_fps(self):
        ts = self._rate_t
        if len(ts) < 2 or ts[-1] == ts[0]:
            return 0.0
        return (len(ts) - 1) / (ts[-1] - ts[0])

    def seek(self, pos_s):
        self.start(max(0.0, pos_s))

    def stop(self):
        self._stop.set()
        proc, self._proc = self._proc, None
        self._close(proc)
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
