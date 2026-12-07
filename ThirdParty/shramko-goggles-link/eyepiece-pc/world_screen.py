"""Fixed-in-space screen: redraw the captured picture from the goggles' head pose.

Opt-in with ``eyepiece_pc.py --world``. The default flat path does not use this module.

Two modes, switchable live with the ``m`` key:
  world   a virtual screen that stays put in space as you turn your head (flat or curved)
  mirror  the captured picture fills the goggles' view (letterboxed)

``WorldScreen.warp`` takes one captured picture plus the recent head poses and returns one
1920x1080 picture to encode. ``WorldSource`` puts it between a screen grab (ffmpeg) and the
sender's encoder ffmpeg, which reads raw frames from its stdin.

Latency: each frame is drawn from the newest head pose pushed ``predict_ms`` ahead along the
head's motion, and head motion is redrawn at the output rate even when the desktop is still.

Geometry: viewer at the origin looking +z, y up. The screen's centre is ``z`` ahead (1 by default).
``size`` is its width in degrees seen from the viewer at distance 1; ``curve`` 0 = flat, 1 = a
cylinder centred on you. ``fov`` is the goggles' diagonal field of view (DJI Goggles 3: 44 deg).

Originally written for the macOS port by Zeyphers (github.com/Zeyphers/shramko-goggles-link-macos).
Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import math
import os
import subprocess
import sys
import threading
import time

import cv2
import numpy as np

GRID_W, GRID_H = 240, 135          # the map is computed on this grid, then smoothly upscaled
BLACK_Y, BLACK_C = 16, 128         # black in limited-range YUV
SIGN_YAW, SIGN_PITCH, SIGN_ROLL = 1.0, 1.0, 1.0   # flip one if the screen moves the wrong way
LOST_RECENTER_S = 3.0              # screen wholly out of view this long (goggles were off your head): bring it back
DEFAULTS = dict(mode='world', size=52.0, curve=0.1, x=0.0, y=0.0, z=1.0, predict_ms=25.0, fov=44.0)
# name: (low, high)
RANGES = dict(size=(10, 120), curve=(0, 1), x=(-2, 2), y=(-1.5, 1.5), z=(0.3, 3), predict_ms=(0, 100), fov=(30, 60))


def _rot(yaw, pitch, roll):
    """Head rotation (degrees) as a matrix taking head directions to world directions."""
    y, p, r = (math.radians(a) for a in (yaw * SIGN_YAW, pitch * SIGN_PITCH, roll * SIGN_ROLL))
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    rx = np.array([[1, 0, 0], [0, math.cos(p), math.sin(p)], [0, -math.sin(p), math.cos(p)]])
    rz = np.array([[math.cos(r), math.sin(r), 0], [-math.sin(r), math.cos(r), 0], [0, 0, 1]])
    return ry @ rx @ rz


def _wrap(a):
    return (a + 180.0) % 360.0 - 180.0


class WorldScreen:
    def __init__(self, out_w=1920, out_h=1080, **settings):
        self.out_w, self.out_h = out_w, out_h
        s = dict(DEFAULTS, **settings)
        self.mode = s['mode']
        for name in RANGES:
            self.set(name, s[name])
        self.center = None               # head rotation the screen is placed in front of
        self._recenter = True            # the first real pose becomes the centre
        self._lost_since = None
        gx, gy = np.meshgrid(np.linspace(0, out_w - 1, GRID_W), np.linspace(0, out_h - 1, GRID_H))
        self._px = np.stack([gx.ravel(), gy.ravel()])

    def set(self, name, value):
        """Set one RANGES value, clamped to its range."""
        lo, hi = RANGES[name]
        setattr(self, name, round(min(max(float(value), lo), hi), 4))

    def recenter(self):
        self._recenter = True

    def describe(self):
        if self.mode == 'mirror':
            return 'mirror'
        return 'fixed in space: %d deg wide, curve %.2f, at x %+.2f y %+.2f z %.2f, prediction %d ms, fov %.1f' % (
            self.size, self.curve, self.x, self.y, self.z, self.predict_ms, self.fov)

    def predicted(self, poses):
        """Newest pose pushed `predict_ms` ahead along the head's motion over the last 40 ms."""
        if not poses:
            return None
        last = poses[-1]
        old = next((p for p in poses if last['t_dev_us'] - p['t_dev_us'] <= 40000), last)
        dt = (last['t_dev_us'] - old['t_dev_us']) / 1e6
        if self.predict_ms <= 0 or dt <= 0.005:
            return last
        k = self.predict_ms / 1000.0 / dt
        return {a: last[a] + _wrap(last[a] - old[a]) * k for a in ('yaw', 'pitch', 'roll')}

    def _grid(self, pose, cw, ch):
        """Picture pixel (u, v) for each grid point of the output, as two GRID_H x GRID_W arrays."""
        if self.mode == 'mirror':
            s = min(self.out_w / cw, self.out_h / ch)
            u = (self._px[0] + 0.5 - (self.out_w - cw * s) / 2) / s - 0.5
            v = (self._px[1] + 0.5 - (self.out_h - ch * s) / 2) / s - 0.5
            return u.reshape(GRID_H, GRID_W).astype(np.float32), v.reshape(GRID_H, GRID_W).astype(np.float32)
        head = _rot(pose['yaw'], pose['pitch'], pose['roll']) if pose else np.eye(3)
        if pose and self._recenter:       # wait for a real pose before placing the screen
            self.center, self._recenter = head, False
        center = head if self.center is None else self.center
        f = math.hypot(self.out_w, self.out_h) / 2 / math.tan(math.radians(self.fov) / 2)
        cam = np.stack([(self._px[0] - (self.out_w - 1) / 2) / f, -(self._px[1] - (self.out_h - 1) / 2) / f,
                        np.ones(self._px.shape[1])])
        dx, dy, dz = (center.T @ head) @ (cam / np.linalg.norm(cam, axis=0))
        width = 2 * math.tan(math.radians(self.size) / 2)    # size = its angular width at distance 1
        height = width * ch / cw
        sx, sy, sz = self.x, self.y, self.z
        far_x, far_y = np.where(dx >= 0, 1e3, -1e3), np.where(dy >= 0, 1e3, -1e3)
        if self.curve < 1e-3:                   # flat, in the plane z = sz
            t = sz / np.maximum(dz, 0.05)
            s, v = t * dx - sx, t * dy - sy
            # behind you: far off-screen with the same signs, so the upscaled map never crosses the screen
            s, v = np.where(dz < 0.05, far_x, s), np.where(dz < 0.05, far_y, v)
        else:                                   # cylinder through the screen centre, vertical axis behind it
            rad = sz / self.curve
            ax, az = sx, sz - rad
            a = dx * dx + dz * dz
            b = dx * ax + dz * az
            disc = b * b - a * (ax * ax + az * az - rad * rad)
            t = (b + np.sqrt(np.maximum(disc, 0))) / np.maximum(a, 1e-9)
            theta = np.arctan2(t * dx - ax, t * dz - az)
            s = rad * theta
            # back half of the cylinder, or a ray that misses it: off-screen
            v = np.where((np.abs(theta) > 2.5) | (disc < 0), far_y, t * dy - sy)
        u = (s / width + 0.5) * cw - 0.5
        w = (0.5 - v / height) * ch - 0.5
        if pose and not ((u > -0.5) & (u < cw - 0.5) & (w > -0.5) & (w < ch - 0.5)).any():
            now = time.monotonic()
            self._lost_since = self._lost_since or now
            if now - self._lost_since > LOST_RECENTER_S:
                self._recenter, self._lost_since = True, None
        else:
            self._lost_since = None
        return u.reshape(GRID_H, GRID_W).astype(np.float32), w.reshape(GRID_H, GRID_W).astype(np.float32)

    def warp(self, frame, tex_w, tex_h, poses=()):
        """yuv420p picture bytes (tex_w x tex_h) -> (out_h*3/2, out_w) yuv420p array to encode."""
        ow, oh = self.out_w, self.out_h
        src = np.frombuffer(frame, np.uint8)
        y = src[:tex_w * tex_h].reshape(tex_h, tex_w)
        cu = src[tex_w * tex_h:tex_w * tex_h * 5 // 4].reshape(tex_h // 2, tex_w // 2)
        cv = src[tex_w * tex_h * 5 // 4:].reshape(tex_h // 2, tex_w // 2)
        u, w = self._grid(self.predicted(poses), tex_w, tex_h)
        # float maps straight into remap: they change every frame, so converting them to fixed point
        # first (convertMaps) cost more than it saved (8.5 -> 5.8 ms a frame on an M1 Max)
        full = cv2.resize(u, (ow, oh)), cv2.resize(w, (ow, oh))
        half = cv2.resize((u + 0.5) / 2 - 0.5, (ow // 2, oh // 2)), cv2.resize((w + 0.5) / 2 - 0.5, (ow // 2, oh // 2))
        out = np.empty((oh * 3 // 2, ow), np.uint8)
        cv2.remap(y, *full, cv2.INTER_LINEAR, dst=out[:oh], borderMode=cv2.BORDER_CONSTANT, borderValue=BLACK_Y)
        q = oh // 4                         # each chroma plane is oh/2 rows of ow/2 = oh/4 rows of ow
        out[oh:oh + q] = cv2.remap(cu, *half, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                                   borderValue=BLACK_C).reshape(q, ow)
        out[oh + q:] = cv2.remap(cv, *half, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                                 borderValue=BLACK_C).reshape(q, ow)
        return out


TEXTURE_MAX_W = 2560                # the desktop is grabbed at its own aspect, at most this wide


def grab_command(ffmpeg, source, capture, display, fps):
    """ffmpeg grabbing the screen at its own aspect (not fitted to 1080p) as yuv4mpeg on stdout."""
    tex = 'scale=w=trunc(min(%d\\,iw)/2)*2:h=-2:flags=bilinear' % TEXTURE_MAX_W
    cmd = [ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error']
    if source == 'test':
        cmd += ['-re', '-f', 'lavfi', '-i', 'testsrc2=size=1920x1080:rate=%d' % fps, '-vf', tex]
    elif capture == 'avfoundation':
        cmd += ['-f', 'avfoundation', '-capture_cursor', '1', '-framerate', str(fps), '-pixel_format', 'nv12',
                '-i', 'Capture screen %d:none' % display, '-vf', tex]
    elif capture == 'x11grab':
        cmd += ['-f', 'x11grab', '-draw_mouse', '1', '-framerate', str(fps), '-i', os.environ.get('DISPLAY', ':0'),
                '-vf', tex]
    else:       # Windows (ddagrab's device per adapter) is not wired yet: parse_args refuses --world there
        raise ValueError('--world cannot grab with %s' % capture)
    return cmd + ['-fps_mode', 'vfr', '-an', '-pix_fmt', 'yuv420p', '-f', 'yuv4mpegpipe', 'pipe:1']


class WorldSource:
    """Frame source: grab (ffmpeg, yuv4mpeg) -> WorldScreen.warp at `fps` -> the encoder's stdin.

    A contract 15 frame source, like vr360.player.Player360: the encoder ffmpeg reads `input_args()` from
    its stdin, `start(stdin)` begins writing, `capture_time(n)` is the render time of frame n (perf_counter
    us, for RenderPts), `alive`/`error` report a stopped grab, `status_line()` heads the stats line,
    `stop()` ends. `pose_fn()` returns the newest pose dict (the sender's stats['pose']); a short history
    of distinct poses is kept here for the prediction. When the grab stops, stdin is closed, so the encoder ends like a capture would.
    """
    KEEP = 256                                # render times kept for capture_time()

    def __init__(self, screen, grab_cmd, fps, pose_fn, log=print, creationflags=0):
        self.screen, self.grab_cmd, self.fps, self.pose_fn, self.log = screen, grab_cmd, fps, pose_fn, log
        self.creationflags = creationflags
        self.frame = None                     # (bytes, w, h) of the newest captured picture
        self.poses = []
        self.stop_ev = threading.Event()
        self.grab = None
        self.quit_requested = threading.Event()   # contract 15; --world has no quit key of its own
        self.error = None
        self.info = None
        self._err_tail = b''                  # the grab's last stderr bytes, drained while it runs
        self._drainer = None
        self._times, self._n = {}, 0

    def input_args(self):
        return ['-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-video_size', '%dx%d' % (self.screen.out_w, self.screen.out_h),
                '-framerate', str(self.fps), '-i', 'pipe:0']

    @property
    def alive(self):
        return not self.stop_ev.is_set()

    def capture_time(self, n):
        return self._times.get(n)

    def media_time(self):
        return 0.0

    def status_line(self):
        s = self.screen
        return 'world: mirror' if s.mode == 'mirror' else 'world: %d deg, curve %.2f' % (s.size, s.curve)

    def start(self, stdin, keys=False, pos_s=0.0):
        self.grab = subprocess.Popen(self.grab_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     creationflags=self.creationflags)
        self._drainer = threading.Thread(target=self._drain, daemon=True)
        self._drainer.start()
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._render, args=(stdin,), daemon=True).start()

    def stop(self):
        self.stop_ev.set()
        if self.grab is not None:
            try:
                self.grab.kill()
                self.grab.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def _drain(self):
        """Read the grab's stderr while it runs (a full pipe would block it), keeping the tail for `error`."""
        for line in iter(self.grab.stderr.readline, b''):
            self._err_tail = (self._err_tail + line)[-300:]

    def _read(self):
        f = self.grab.stdout
        try:
            head = f.readline().split()                 # YUV4MPEG2 W.. H.. F.. ...
            tw = int(next(t[1:] for t in head if t.startswith(b'W')))
            th = int(next(t[1:] for t in head if t.startswith(b'H')))
            n = tw * th * 3 // 2
            while not self.stop_ev.is_set() and f.readline().startswith(b'FRAME'):
                b = f.read(n)                           # buffered: returns n bytes, or fewer only at the end
                if len(b) < n:
                    return
                self.frame = (b, tw, th)
        except (OSError, ValueError, StopIteration):
            pass
        finally:
            if not self.stop_ev.is_set():
                if self._drainer is not None:
                    self._drainer.join(timeout=1)   # the grab's exit ends its stderr: the drain has the last lines
                err = self._err_tail.decode('utf-8', 'replace').strip()
                self.error = 'the screen grab stopped%s' % (': ' + err[-300:] if err else '')
            self.stop_ev.set()

    def _pose_history(self):
        p = self.pose_fn()
        if p is not None and (not self.poses or p['t_dev_us'] != self.poses[-1]['t_dev_us']):
            self.poses.append(p)
            del self.poses[:-16]
        return self.poses

    def _render(self, stdin):
        """One frame per slot of 1/fps. Inside its slot a frame is drawn as soon as a new head pose
        arrives (the pose is then fresh, not up to a frame old), at the latest at the slot's end. The
        schedule moves one slot per frame, so the rate never averages above `fps` (the sender's
        pile-up guard restarts the pipeline above 105 fps)."""
        period = 1.0 / self.fps
        due, used = time.monotonic(), None
        try:
            while not self.stop_ev.is_set():
                got, now = self.frame, time.monotonic()
                p = self.pose_fn()
                fresh = p is not None and p['t_dev_us'] != used
                if got is None:
                    due = now
                if got is None or now < due - 0.9 * period or not (fresh or now >= due):
                    time.sleep(0.0005)
                    continue
                used = p and p['t_dev_us']
                due = max(due + period, now)
                picture = self.screen.warp(*got, self._pose_history())
                self._times[self._n] = time.perf_counter() * 1e6
                self._times.pop(self._n - self.KEEP, None)
                self._n += 1
                stdin.write(picture.data)
        except (OSError, ValueError):
            pass
        finally:
            self.stop()
            try:
                stdin.close()
            except OSError:
                pass


KEYS = '  m mirror / fixed in space   r recenter   + / - bigger / smaller   ] / [ more / less curve'


def adjust(screen, key):
    """Apply one key. Returns True when it did something."""
    if key == 'r':
        screen.recenter()
        return True
    steps = {'+': ('size', 5), '=': ('size', 5), '-': ('size', -5), ']': ('curve', 0.1), '[': ('curve', -0.1)}
    if key == 'm':
        screen.mode = 'world' if screen.mode == 'mirror' else 'mirror'
        screen.recenter()
    elif key in steps:
        name, d = steps[key]
        screen.set(name, getattr(screen, name) + d)
    else:
        return False
    return True


_keys_started = False


def start_keys(screen, log=print):
    """Read single keys from this terminal and adjust `screen` live, once per process.
    No-op without a terminal or on Windows (there the screen recentres by itself when lost)."""
    global _keys_started
    if _keys_started or os.name == 'nt' or not sys.stdin.isatty():
        return
    _keys_started = True
    import atexit
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    tty.setcbreak(fd)
    atexit.register(termios.tcsetattr, fd, termios.TCSADRAIN, old)
    log('Fixed-in-space screen keys (this terminal in front):\n' + KEYS)

    def loop():
        while True:
            k = sys.stdin.read(1)
            if not k:
                return
            if adjust(screen, k):
                log('recentered' if k == 'r' else screen.describe())

    threading.Thread(target=loop, daemon=True).start()
