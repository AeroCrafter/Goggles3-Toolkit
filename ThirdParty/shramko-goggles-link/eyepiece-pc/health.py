"""Heat/battery pause for the stream (contract 2 of the T1 plan).

The monitor polls ``probe()`` (``deploy_goggles3.read_health`` bound to an adb) every 10 s.
``stop`` pauses the picture: the sender shows one dark still frame and sends no video until the
probe has said ``ok`` for 60 s in a row. ``unknown`` never pauses: one visible log line, a banner,
``health == 'unknown'`` in stats. ``warn`` logs one line.

Wording rule: this only pauses the picture when the goggles report high temperature. It is not
proven to lower the temperature (the decoder and panel keep running) until live gate G8 item 6.
"""
import os
import subprocess
import threading
import time

POLL_S = 10.0
RESUME_OK_S = 60.0
PAUSE_TEXT = 'Paused: goggles too hot / battery low'
UNKNOWN_BANNER = ('No heat or battery pause: the goggles do not report their temperature or battery '
                  'level on this firmware. Take breaks and stop if they feel hot.')
NO_CREATE_WINDOW = 0x08000000 if hasattr(subprocess, 'STARTUPINFO') else 0


class HealthMonitor:
    """State machine over probe results; ``poll(now)`` is one step, ``run`` is the thread loop."""

    def __init__(self, probe, log=print, poll_s=POLL_S, resume_ok_s=RESUME_OK_S, clock=time.monotonic):
        self.probe = probe
        self.log = log
        self.poll_s = poll_s
        self.resume_ok_s = resume_ok_s
        self.clock = clock
        self.state = 'ok'          # last probe state
        self.paused = False
        self.ok_since = None       # start of the current run of 'ok' answers while paused
        self.why = ''
        self._warned = False
        self._unknown_shown = False
        self._stop = threading.Event()

    @property
    def health(self):
        return self.state

    def poll(self, now=None):
        """Read the probe once and update the state. Returns True when the paused flag changed."""
        now = self.clock() if now is None else now
        try:
            r = self.probe() or {}
            state, why = r.get('state', 'unknown'), r.get('why', '')
        except Exception as e:  # fails closed: a broken probe is 'unknown', never 'ok'
            state, why = 'unknown', 'health probe failed: %s' % e
        if state not in ('ok', 'warn', 'stop', 'unknown'):
            state, why = 'unknown', 'health probe returned %r' % (state,)
        self.state, self.why = state, why
        was = self.paused
        if state == 'unknown' and not self._unknown_shown:
            self._unknown_shown = True
            self.log('%s (%s)' % (UNKNOWN_BANNER, why or 'no reason given'))
        if state == 'warn' and not self._warned:
            self._warned = True
            self.log('Goggles health warning: %s' % why)
        if state != 'warn':
            self._warned = False
        if state == 'stop':
            self.ok_since = None
            if not self.paused:
                self.paused = True
                self.log('Pausing the picture: goggles report %s' % (why or 'stop'))
        elif self.paused:
            if state == 'ok':
                if self.ok_since is None:
                    self.ok_since = now
                if now - self.ok_since >= self.resume_ok_s:
                    self.paused = False
                    self.ok_since = None
                    self.log('Goggles health is back to normal, resuming the picture.')
            else:  # warn / unknown while paused: stay paused, restart the 60 s count
                self.ok_since = None
        return self.paused != was

    def run(self):
        while not self._stop.is_set():
            self.poll()
            self._stop.wait(self.poll_s)

    def start(self):
        t = threading.Thread(target=self.run, daemon=True)
        t.start()
        return t

    def close(self):
        self._stop.set()


IDLE_TEXT = 'Paused: still picture - back when the screen changes'
# Idle dim (train-1 D10): the dim protects the goggles' OLED panels from a static picture, so it
# looks at the picture itself, not at keyboard/mouse/head (a pilot flying a simulator with a radio
# and a still head is not idle). Only the keyframes (1 a second) are decoded, to 64x36 gray.
THUMB_W, THUMB_H = 64, 36
# One thumbnail cell differing by this much from the anchor = the picture changed. Measured
# (fix/d10/b-idr-thumbs.txt, 2560x1440 desktop, h264_nvenc): static desktop max 2-3 between
# keyframes (encoder noise), mouse pointer moving max 17-26, test pattern 78-105.
IDLE_CHANGE_LEVEL = 10
THUMB_FRESH_S = 5.0       # no thumbnail for this long (decoder gone, encoder restarting): never dim


def _fmt_minutes(seconds):
    m = seconds / 60.0
    return '%d min' % round(m) if m >= 1 else '%d s' % round(seconds)


class IdleWatch:
    """Idle dim: the picture has not changed for ``minutes`` -> paused; it changes -> resumed.

    ``thumb(gray)`` gets a THUMB_W x THUMB_H gray thumbnail of every keyframe. It is compared with
    an anchor thumbnail (the last one that counted as a change), not with the previous one, so a
    slow fade still adds up to a change. While paused the encoder keeps running on the real
    screen, so a change ends the pause at the first keyframe that shows it. Fails open (never
    dims) when no fresh thumbnail arrives.
    """

    def __init__(self, minutes, clock=time.monotonic, change_level=IDLE_CHANGE_LEVEL,
                 fresh_s=THUMB_FRESH_S, log=print):
        self.limit_s = (minutes or 0) * 60.0
        self.clock = clock
        self.change_level = change_level
        self.fresh_s = fresh_s
        self.log = log
        self.anchor = None
        self.last_change = None
        self.last_thumb_t = None
        self.paused = False

    def thumb(self, gray, now=None):
        """Feed one keyframe thumbnail (bytes, one gray byte per cell)."""
        now = self.clock() if now is None else now
        self.last_thumb_t = now
        a = self.anchor
        if (a is None or len(a) != len(gray)
                or max(abs(x - y) for x, y in zip(gray, a)) >= self.change_level):
            self.anchor = bytes(gray)
            self.last_change = now

    def poll(self, now=None):
        """Update ``paused``. Returns True when it changed."""
        now = self.clock() if now is None else now
        was = self.paused
        fresh = self.last_thumb_t is not None and now - self.last_thumb_t <= self.fresh_s
        self.paused = bool(self.limit_s > 0 and fresh and self.last_change is not None
                           and now - self.last_change >= self.limit_s)
        if self.paused != was:
            self.log(f'The picture has not changed for {_fmt_minutes(self.limit_s)}, dimming it '
                     f'(protects the goggles\' screens).' if self.paused
                     else 'The picture changed, resuming it.')
        return self.paused != was


# drawtext without a font file asks fontconfig for one. The gyan.dev Windows build of FFmpeg 8.1.1 has
# fontconfig but no fonts.conf, and drawtext then crashes (segfault), so the picture lost its text. On
# Windows drawtext gets a system font file instead, and fontconfig is not used.
WINDOWS_FONTS = ('arial.ttf', 'segoeui.ttf')


def drawtext_font(fonts_dir=None, nt=None):
    """`fontfile='...':` for drawtext, escaped for a filter graph: the first of WINDOWS_FONTS in the Windows
    fonts folder. '' elsewhere, or when none is there: drawtext then asks fontconfig as before."""
    if fonts_dir is None:
        if not (os.name == 'nt' if nt is None else nt):
            return ''
        fonts_dir = os.path.join(os.environ.get('WINDIR') or r'C:\Windows', 'Fonts')
    for name in WINDOWS_FONTS:
        path = os.path.join(fonts_dir, name)
        if os.path.isfile(path):
            return "fontfile='%s':" % path.replace('\\', '/').replace(':', '\\:')
    return ''


def pause_frame_command(ffmpeg, text=PAUSE_TEXT, width=1920, height=1080, with_text=True):
    vf = 'format=yuv420p'
    if with_text:
        vf = ("drawtext=%stext='%s':fontcolor=0x808080:fontsize=56:x=(w-text_w)/2:y=(h-text_h)/2,"
              % (drawtext_font(), text.replace(':', '\\:').replace("'", ''))) + vf
    return [ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i',
            'color=c=black:s=%dx%d:r=1' % (width, height), '-vf', vf, '-frames:v', '1',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '1', '-bsf:v', 'h264_mp4toannexb',
            '-f', 'h264', 'pipe:1']


def make_pause_frame(ffmpeg, width=1920, height=1080, run=subprocess.run, text=PAUSE_TEXT):
    """Encode the dark still frame once (one IDR, Annex B). Falls back to no text when drawtext
    is missing. Returns bytes, or None when ffmpeg cannot make it."""
    for with_text in (True, False):
        try:
            r = run(pause_frame_command(ffmpeg, text=text, width=width, height=height, with_text=with_text),
                    capture_output=True, timeout=20, creationflags=NO_CREATE_WINDOW)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0 and r.stdout:
            return r.stdout
    return None
