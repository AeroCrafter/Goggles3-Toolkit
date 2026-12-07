"""The 360 player: a video file around the user, the view follows the goggles' head pose (contract 15).

`Player360` writes raw NV12 1920x1080 frames into the stdin of the sender's ffmpeg encoder (`input_args()` is the
rawvideo input that replaces the screen grabber). Threads:
  - render (owns the OpenGL context): wakes on every new head pose (or after RENDER_TIMEOUT_S without one, so a
    playing video keeps moving), takes the newest decoded video frame, predicts the pose, renders the view on the
    GPU, reads it back and writes it to the encoder. Never more than `fps` frames per second.
  - decode (vr360/decode.py): paced by the media clock, keeps the newest frame.
  - audio (vr360/audio_win.py): plays the sound on the PC; its position is the media clock. No sound: PerfClock.
  - keys (optional, msvcrt): Space, arrows, R, + / -, Esc / Q in the console.

The head pose comes from `pose_fn() -> (pose dict | None, monotonic time)`, the same values `reader_loop` keeps in
`stats['pose']` / `stats['pose_t']`. No pose yet: the front view. No new pose for NO_POSE_S: the status line says
so and the view stays where it was.
"""
import os
import shutil
import threading
import time
from collections import deque

from . import decode as dec
from . import gl_view
from . import view_math as vm
from .audio_win import AudioPlayer, PerfClock
from .pose_predict import PosePredictor

OUT_W, OUT_H = gl_view.OUT_W, gl_view.OUT_H

WARNING_LINE = 'Turn slowly at first; stop if you feel sick.'
# Calm notice of the owner's correction (lane file, 2026-12-02): printed while the measured head-turn delay is
# above the 60 ms line. The live check G8 decides; the lead switches SHOW_DEV_NOTICE off when it is below.
SHOW_DEV_NOTICE = True
DEV_NOTICE = ('The 360 player is still in development: there is a noticeable delay between a head turn and the '
              'picture, so if you are sensitive to motion sickness, better not try it yet. It may get much better '
              'after the next tests or with your help: https://github.com/AndriiShramko/shramko-goggles-link/issues')
NO_POSE_TEXT = 'no head pose from goggles'
NO_POSE_S = 2.0
RENDER_TIMEOUT_S = 0.02      # render without a new pose after this long (stage 2 decision)
STALE_POSE_MS = 100.0        # no prediction from a pose older than this
FOV_MIN, FOV_MAX, FOV_STEP = 30.0, 110.0, 5.0
SEEK_SMALL_S, SEEK_BIG_S = 10.0, 60.0
CAPTURE_RING = 4096
FRAME_LOG_MAX = 30000
START_TIMEOUT_S = 20.0


def find_ffmpeg():
    ff = os.environ.get('SHRAMKO_FFMPEG') or shutil.which('ffmpeg')
    if not ff:
        raise dec.Refused('360: ffmpeg not found')
    return ff


def fmt_time(s):
    s = max(0, int(s))
    h, rest = divmod(s, 3600)
    m, sec = divmod(rest, 60)
    return '%d:%02d:%02d' % (h, m, sec) if h else '%02d:%02d' % (m, sec)


_ARROWS = {'H': 'up', 'P': 'down', 'K': 'left', 'M': 'right'}
_PLAIN = {' ': 'space', '\x1b': 'esc', 'q': 'q', 'Q': 'q', 'r': 'r', 'R': 'r', '+': '+', '=': '+',
          '-': '-', '_': '-'}


def map_keys(chars):
    """msvcrt.getwch() characters -> (key names, leftover prefix). Arrows come as '\\xe0' or '\\x00' + letter."""
    out = []
    i = 0
    while i < len(chars):
        c = chars[i]
        if c in ('\x00', '\xe0'):
            if i + 1 >= len(chars):
                return out, [c]
            name = _ARROWS.get(chars[i + 1])
            if name:
                out.append(name)
            i += 2
            continue
        name = _PLAIN.get(c)
        if name:
            out.append(name)
        i += 1
    return out, []


def _p95(values):
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(0.95 * len(s)))]


class Player360:
    def __init__(self, path, fps=100, fov=60.0, predict_ms=50.0, pose_fn=None, log=None, *, ffmpeg=None,
                 gpu=gl_view.GPU_DISCRETE, cap_w=dec.DEFAULT_CAP_W, audio=True, hwaccel='pick', info=None,
                 frame_log_path=None, view_factory=None):
        """Probes the file at once: a non-equirect or broken file raises decode.Refused (one line) before any
        goggles step."""
        self.path = path
        self.fps = int(fps)
        self.fov = max(FOV_MIN, min(FOV_MAX, float(fov)))
        self.predict_ms = max(0.0, float(predict_ms or 0.0))
        self.pose_fn = pose_fn or (lambda: (None, None))
        self.log = log or (lambda s: None)
        self.ffmpeg = ffmpeg or find_ffmpeg()
        self.gpu = gpu
        self.cap_w = cap_w
        self.audio = audio
        self.hwaccel = hwaccel
        self.info = info or dec.probe(path, self.ffmpeg)
        self.frame_log_path = frame_log_path
        self._view_factory = view_factory or (lambda: gl_view.GLView(OUT_W, OUT_H, gpu=self.gpu))
        self.renderer = None
        self.error = None
        self.frames_written = 0
        # (n, t_us, pose_t, yaw, pitch, roll, media_t, src_n); src_n = decoded source frame, -1 before the first
        self.frame_log = deque(maxlen=FRAME_LOG_MAX)
        self.paused = False
        self.quit_requested = threading.Event()
        self._capture = [0] * CAPTURE_RING
        self._render_ms = deque(maxlen=300)
        self.budget_ms = deque(maxlen=3000)   # pose arrival -> frame written to the encoder, new poses only
        self._pose_rx = deque(maxlen=400)
        self._predictor = PosePredictor()
        self._recenter = vm.Recenter()
        self._last_pose = None        # (yaw, pitch, roll) raw from the goggles
        self._last_pose_t = None      # monotonic time of that pose
        self._view = (0.0, 0.0, 0.0)  # pose of the last rendered view
        self._media_t = 0.0
        self._gen = 0
        self._ctl = threading.Lock()
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._thread = None
        self._key_thread = None
        self._clock = None
        self._decoder = None
        self._stdin = None
        self._flog = None

    # ---- contract 15 -------------------------------------------------------------------------------------------

    def input_args(self):
        """ffmpeg input replacing the grabber: raw NV12 1920x1080 frames on stdin."""
        return ['-f', 'rawvideo', '-pix_fmt', 'nv12', '-video_size', '%dx%d' % (OUT_W, OUT_H),
                '-framerate', str(self.fps), '-i', 'pipe:0']

    def start(self, stdin, keys=False, pos_s=0.0):
        """Start rendering into stdin (the encoder's) from `pos_s` seconds of the video (the sender passes the
        position of the previous encoder after a restart). Raises gl_view.GLUnavailable (one line) when there is
        no OpenGL 3.3; nothing is left running then."""
        dur = self.info.duration or 0.0
        pos_s = max(0.0, min(float(pos_s or 0.0), max(0.0, dur - 1.0)) if dur else float(pos_s or 0.0))
        self._stdin = stdin
        self._stop.clear()
        self._ready.clear()
        self.quit_requested.clear()
        if self.frame_log_path:
            self._flog = open(self.frame_log_path, 'w', encoding='utf-8')  # noqa: SIM115 (closed in stop)
            self._flog.write('frame,t_us,pose_t,yaw,pitch,roll,media_t,src_n\n')
        self._thread = threading.Thread(target=self._render_loop, daemon=True, name='vr360-render')
        self._thread.start()
        if not self._ready.wait(START_TIMEOUT_S) and self.error is None:
            self.error = gl_view.GLUnavailable('360 player: the OpenGL view did not start in %d s'
                                               % START_TIMEOUT_S)
        if self.error is not None:
            err = self.error
            self.stop()
            raise err
        try:
            if self.audio and self.info.has_audio and os.name == 'nt':
                self._clock = AudioPlayer.for_file(self.ffmpeg, self.path, self.log)
            else:
                self._clock = PerfClock()
            self._decoder = dec.VideoDecoder(self.info, self.ffmpeg, self.cap_w, clock=self._clock.now,
                                             hwaccel=self.hwaccel, log=self.log)
            self._clock.start(pos_s)
            self._decoder.start(pos_s)
            self.log('360: ' + WARNING_LINE)
            if SHOW_DEV_NOTICE:
                self.log('360: ' + DEV_NOTICE)
            if keys:
                self._key_thread = threading.Thread(target=self._key_loop, daemon=True, name='vr360-keys')
                self._key_thread.start()
        except BaseException:
            self.stop()
            raise

    def capture_time(self, n):
        """perf_counter microseconds at which frame n was rendered (strictly increasing); None if too old."""
        if n < 0 or n >= self.frames_written or n < self.frames_written - CAPTURE_RING:
            return None
        return self._capture[n % CAPTURE_RING]

    def stop(self):
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=5)
        self._thread = None
        if self._key_thread is not None and self._key_thread is not threading.current_thread():
            self._key_thread.join(timeout=1)
        self._key_thread = None
        if self._decoder is not None:
            self._decoder.stop()
        if self._clock is not None:
            self._clock.stop()
        if self._flog is not None:
            self._flog.close()
            self._flog = None

    @property
    def alive(self):
        return self._thread is not None and self._thread.is_alive()

    def media_time(self):
        t = self._clock.now() if self._clock is not None else self._media_t
        return max(0.0, min(t, self.info.duration or t))

    def pose_rate_hz(self):
        now = time.monotonic()
        return float(sum(1 for t in self._pose_rx if now - t <= 1.0))

    def no_pose(self):
        return self._last_pose_t is None or time.monotonic() - self._last_pose_t > NO_POSE_S

    def status_line(self):
        name = os.path.basename(self.path)
        head = '360: %s %s/%s' % (name, fmt_time(self.media_time()), fmt_time(self.info.duration or 0))
        if self.paused:
            head += ' paused'
        if self._decoder is not None and self._decoder.eof:
            head += ' end'
        yaw, pitch, _ = self._view
        parts = [head, 'yaw %d pitch %d' % (round(yaw), round(pitch)), 'fov %d' % round(self.fov)]
        if self.no_pose():
            parts.append(NO_POSE_TEXT)
        else:
            parts.append('pose %d Hz age %d ms' % (self.pose_rate_hz(),
                                                    (time.monotonic() - self._last_pose_t) * 1000.0))
        parts.append('render p95 %.1f ms' % _p95(self._render_ms))
        if self._decoder is not None:
            parts.append('video %.0f fps' % self._decoder.decoded_fps())
        return ' | '.join(parts)

    # ---- controls ----------------------------------------------------------------------------------------------

    def handle_key(self, name):
        """Apply one key; False when the player should stop (Esc / Q)."""
        if name in ('esc', 'q'):
            self.quit_requested.set()
            return False
        if name == 'space':
            self.toggle_pause()
        elif name == 'left':
            self.seek_by(-SEEK_SMALL_S)
        elif name == 'right':
            self.seek_by(SEEK_SMALL_S)
        elif name == 'up':
            self.seek_by(SEEK_BIG_S)
        elif name == 'down':
            self.seek_by(-SEEK_BIG_S)
        elif name == 'r':
            self.recenter()
        elif name == '+':
            self.fov = min(FOV_MAX, self.fov + FOV_STEP)
        elif name == '-':
            self.fov = max(FOV_MIN, self.fov - FOV_STEP)
        return True

    def toggle_pause(self):
        with self._ctl:
            if self.paused:
                self._clock.resume()
                self.paused = False
            else:
                self._clock.pause()
                self.paused = True

    def seek_by(self, delta_s):
        with self._ctl:
            dur = self.info.duration or 0.0
            pos = self._clock.now() + delta_s
            pos = max(0.0, min(pos, max(0.0, dur - 1.0)) if dur else max(0.0, pos))
            self._clock.stop()
            self._decoder.seek(pos)        # resets the decoder's newest frame under its lock
            self._gen += 1                 # after the reset: the render thread takes frame numbers from 0 again
            self._clock.start(pos)
            if self.paused:
                self._clock.pause()

    def recenter(self):
        """The current head direction becomes "front" (PC-side yaw offset)."""
        self._recenter.reset()

    def _key_loop(self):
        try:
            import msvcrt
        except ImportError:
            return
        pending = []
        while not self._stop.is_set() and not self.quit_requested.is_set():
            chars = pending
            while msvcrt.kbhit():
                chars.append(msvcrt.getwch())
            names, pending = map_keys(chars)
            for k in names:
                if not self.handle_key(k):
                    break
            time.sleep(0.03)

    # ---- render thread -----------------------------------------------------------------------------------------

    def _view_pose(self, mono):
        if self._last_pose is None:
            return (0.0, 0.0, 0.0)
        p = self._last_pose
        age_ms = (mono - self._last_pose_t) * 1000.0
        if self.predict_ms > 0 and age_ms <= STALE_POSE_MS:
            # a stale pose is not extrapolated: the view stays where the head was last seen
            p = self._predictor.predict(self.predict_ms + age_ms) or p
        return self._recenter.apply(*p)

    def _take_pose(self, pose, pose_t, mono):
        yaw, pitch, roll = float(pose['yaw']), float(pose['pitch']), float(pose['roll'])
        self._predictor.push(int(pose.get('t_dev_us', mono * 1e6)), yaw, pitch, roll)
        self._last_pose = (yaw, pitch, roll)
        self._last_pose_t = pose_t
        self._pose_rx.append(time.monotonic())

    def _render_loop(self):
        try:
            view = self._view_factory()
        except Exception as e:  # noqa: BLE001 - GLUnavailable or a driver error: refuse 360 with one line
            self.error = e if isinstance(e, gl_view.GLUnavailable) else gl_view.GLUnavailable(
                '360 player: OpenGL view failed (%s)' % str(e).splitlines()[0][:160] if str(e) else repr(e))
            self._ready.set()
            return
        try:
            self.renderer = view.renderer
            self.log('360: GL_RENDERER %s' % self.renderer)
            view.upload_nv12(bytes([gl_view.BLACK_Y] * 8 + [gl_view.BLACK_UV] * 4), 4, 2)
            buf = view.new_buffer()
            self._ready.set()
            self._loop(view, buf)
        except Exception as e:  # noqa: BLE001 - the session sees .error and .alive
            self.error = e
            self.log('360: render stopped: %s' % e)
        finally:
            self._ready.set()
            view.release()

    def _loop(self, view, buf):
        period = 1.0 / self.fps
        next_ok = 0.0          # earliest time of the next frame: at most fps frames per second (plus one)
        max_dt = max(1.0 / self.fps, RENDER_TIMEOUT_S)
        last_frame = 0.0
        last_pt = None
        last_n = -1
        shown_n = -1
        gen = self._gen
        prev_us = 0
        while not self._stop.is_set():
            if self._gen != gen:
                gen = self._gen
                last_n = -1
            pose, pose_t = self.pose_fn()
            now = time.perf_counter()
            new = pose is not None and pose_t is not None and pose_t != last_pt
            since = now - last_frame
            if not ((new and now >= next_ok) or since >= max_dt):
                time.sleep(0.0005)
                continue
            mono = time.monotonic()
            if new:
                last_pt = pose_t
                self._take_pose(pose, pose_t, mono)
            last_frame = now
            next_ok = max(next_ok + period, now - 0.5 * period)
            dcd = self._decoder
            if dcd is not None:
                fr = dcd.acquire(last_n)
                if fr is not None:
                    try:
                        view.upload_nv12(fr[2], dcd.out_w, dcd.out_h)
                    finally:
                        dcd.release()
                    last_n, self._media_t = fr[0], fr[1]
                    shown_n = last_n
            vp = self._view_pose(mono)
            t0 = time.perf_counter()
            view.render(vp, self.fov, self.info.mode, vm.STEREO_NONE)
            view.read_into(buf)
            self._render_ms.append((time.perf_counter() - t0) * 1000.0)
            us = max(prev_us + 1, int(t0 * 1e6))
            prev_us = us
            try:
                self._stdin.write(buf)
                flush = getattr(self._stdin, 'flush', None)
                if flush:
                    flush()
            except (OSError, ValueError) as e:
                if not self._stop.is_set():
                    self.error = e
                    self.log('360: encoder input closed: %s' % e)
                return
            n = self.frames_written
            self._capture[n % CAPTURE_RING] = us
            self.frames_written = n + 1
            self._view = vp
            if new:
                self.budget_ms.append((time.monotonic() - pose_t) * 1000.0)
            rec = (n, us, self._last_pose_t, vp[0], vp[1], vp[2], self._media_t, shown_n)
            self.frame_log.append(rec)
            if self._flog is not None:
                self._flog.write('%d,%d,%s,%.2f,%.2f,%.2f,%.3f,%d\n' % (
                    n, us, '%.6f' % rec[2] if rec[2] is not None else '', vp[0], vp[1], vp[2], rec[6], shown_n))


# ---- Windows "Open file" dialog (comdlg32 through ctypes) --------------------------------------------------------

OFN_NOCHANGEDIR = 0x8
OFN_PATHMUSTEXIST = 0x800
OFN_FILEMUSTEXIST = 0x1000
OFN_EXPLORER = 0x80000


def _ofn_struct():
    import ctypes
    from ctypes import wintypes

    class OPENFILENAMEW(ctypes.Structure):
        _fields_ = [('lStructSize', wintypes.DWORD), ('hwndOwner', wintypes.HWND),
                    ('hInstance', wintypes.HINSTANCE), ('lpstrFilter', ctypes.c_void_p),
                    ('lpstrCustomFilter', wintypes.LPWSTR), ('nMaxCustFilter', wintypes.DWORD),
                    ('nFilterIndex', wintypes.DWORD), ('lpstrFile', ctypes.c_void_p), ('nMaxFile', wintypes.DWORD),
                    ('lpstrFileTitle', wintypes.LPWSTR), ('nMaxFileTitle', wintypes.DWORD),
                    ('lpstrInitialDir', wintypes.LPCWSTR), ('lpstrTitle', wintypes.LPCWSTR),
                    ('Flags', wintypes.DWORD), ('nFileOffset', wintypes.WORD), ('nFileExtension', wintypes.WORD),
                    ('lpstrDefExt', wintypes.LPCWSTR), ('lCustData', wintypes.LPARAM),
                    ('lpfnHook', ctypes.c_void_p), ('lpTemplateName', wintypes.LPCWSTR),
                    ('pvReserved', ctypes.c_void_p), ('dwReserved', wintypes.DWORD), ('FlagsEx', wintypes.DWORD)]
    return OPENFILENAMEW


def pick_file(title='Choose a 360 video'):
    """Windows "Open file" dialog for a video; the chosen path, or None (cancelled, or not Windows)."""
    if os.name != 'nt':
        return None
    import ctypes
    exts = ';'.join('*' + e for e in dec.VIDEO_EXTS)
    text = 'Video files (%s)\0%s\0All files (*.*)\0*.*\0\0' % (exts, exts)
    filt = (ctypes.c_wchar * len(text))(*text)       # embedded NULs kept (create_unicode_buffer may cut them)
    out = ctypes.create_unicode_buffer(32768)
    ofn = _ofn_struct()()
    ofn.lStructSize = ctypes.sizeof(ofn)
    ofn.lpstrFilter = ctypes.addressof(filt)
    ofn.lpstrFile = ctypes.addressof(out)
    ofn.nMaxFile = len(out)
    ofn.lpstrTitle = title
    ofn.Flags = OFN_EXPLORER | OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR
    if not ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
        return None
    return out.value or None
