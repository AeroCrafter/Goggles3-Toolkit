"""TEST ONLY (latency stage L1): a yaw square wave instead of the head pose, the Caps Lock LED toggled at each edge.

A camera that sees the keyboard, the monitor and the eyepiece measures LED -> monitor and LED -> eyepiece; the LED
is time 0 of each edge, a PC event that does not depend on the monitor. Switched on ONLY by the environment variable
`SHRAMKO_WEB360_POSE_STEP=<degrees>` (no command-line option, no config file), one loud line at start. Absent, empty,
zero or not a number: nothing changes. The step is at most `MAX_DEG` (half the late-shift margin). The keyboard's
Caps Lock state is put back as it was when the session ends, also after an exception (`close()` in a `finally`).

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import ctypes
import os
import sys
import time

ENV = 'SHRAMKO_WEB360_POSE_STEP'
MAX_DEG = 5.0
HALF_S = 0.5            # one edge every 0.5 s: 100 edges in 50 s of a camera run
VK_CAPITAL = 0x14
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1


class CapsLed:
    """Caps Lock through `SendInput` (the LED follows the toggle state). Windows only; elsewhere a no-op."""

    def __init__(self):
        self.ok = sys.platform == 'win32'

    def state(self):
        if not self.ok:
            return None
        return bool(ctypes.windll.user32.GetKeyState(VK_CAPITAL) & 1)

    def toggle(self):
        if not self.ok:
            return False
        from ctypes import wintypes

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [('wVk', wintypes.WORD), ('wScan', wintypes.WORD), ('dwFlags', wintypes.DWORD),
                        ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t)]

        class _U(ctypes.Union):
            _fields_ = [('ki', KEYBDINPUT), ('pad', ctypes.c_byte * 32)]

        class INPUT(ctypes.Structure):
            _fields_ = [('type', wintypes.DWORD), ('u', _U)]

        arr = (INPUT * 2)()
        for i, flags in enumerate((0, KEYEVENTF_KEYUP)):
            arr[i].type = INPUT_KEYBOARD
            arr[i].u.ki = KEYBDINPUT(VK_CAPITAL, 0, flags, 0, 0)
        return ctypes.windll.user32.SendInput(2, arr, ctypes.sizeof(INPUT)) == 2


def from_env(say=print, led=None, environ=None):
    """PoseStep when the variable asks for one (with the loud line), else None. Nothing else switches it on."""
    raw = (os.environ if environ is None else environ).get(ENV)
    if raw is None or not raw.strip():
        return None
    try:
        deg = float(raw)
    except ValueError:
        say('web360: %s=%r is not a number of degrees; ignored, the head pose is used.' % (ENV, raw))
        return None
    if not deg > 0:
        say('web360: %s=%r is not above 0; ignored, the head pose is used.' % (ENV, raw))
        return None
    deg = min(deg, MAX_DEG)
    say('web360: TEST MODE %s=%s: the head pose is REPLACED by a %.1f degree yaw step every %.1f s and Caps Lock '
        'blinks at each step. Unset the variable for normal viewing.' % (ENV, raw.strip(), deg, HALF_S))
    return PoseStep(deg, led if led is not None else CapsLed(), half_s=HALF_S)


class PoseStep:
    """`pose(now)` -> (yaw, pitch, roll, identity) of the square wave and whether this pose starts a new half;
    `edge(t)` after the edge pose went: LED toggled at that moment, the stamp kept; `close()` restores the LED."""

    def __init__(self, deg, led, half_s=HALF_S, clock=time.perf_counter):
        self.deg, self.led, self.half_s, self.clock = float(deg), led, float(half_s), clock
        self.t0 = None
        self.phase = None
        self.edges = []         # (perf_counter at the edge, yaw after it)
        self.toggles = 0
        self.closed = False
        try:
            self.initial = led.state()
        except Exception:       # noqa: BLE001 - parity is then used to restore
            self.initial = None

    def pose(self, now=None):
        now = self.clock() if now is None else now
        if self.t0 is None:
            self.t0 = now
        ph = int((now - self.t0) / self.half_s) % 2
        new = self.phase is not None and ph != self.phase     # the first pose starts the wave, it is no edge
        self.phase = ph
        yaw = self.deg if ph else 0.0
        return (yaw, 0.0, 0.0, {'yaw': yaw, 'step': True}), new

    def edge(self, t=None):
        """The edge pose was just sent: Caps Lock toggled now. Returns the edge's perf_counter stamp."""
        t = self.clock() if t is None else t
        if self.closed:
            return t
        try:
            if self.led.toggle() is not False:
                self.toggles += 1
        except Exception:       # noqa: BLE001 - the stamp still counts
            pass
        self.edges.append((t, self.deg if self.phase else 0.0))
        return t

    def close(self):
        """Caps Lock as it was before the first edge. Safe to call twice."""
        if self.closed:
            return
        self.closed = True
        try:
            now = self.led.state()
        except Exception:       # noqa: BLE001
            now = None
        try:
            if (self.initial is not None and now is not None and now != self.initial) or \
                    ((self.initial is None or now is None) and self.toggles % 2):
                self.led.toggle()
                self.toggles += 1
        except Exception:       # noqa: BLE001 - the exit path must go on
            pass
