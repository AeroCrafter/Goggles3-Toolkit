"""web360 stage L5: the streamed monitor runs 1920x1080 at 60 Hz or more for a 360 session; the owner's mode always
comes back.

Why: at 3840x2160 30 Hz the browser draws with p95 49 ms (32 at 60 Hz) and a 4K picture costs a 33 MB copy per
frame; a 1920x1080 desktop is the stream's own size (no resize, the smallest copy).

Choice (lead chat 20, decisions 1-2): switch only when the refresh is below 60 Hz or the size is larger than
2560x1440. Target: 1920x1080 at the highest refresh of 60 Hz or more; else the smallest size of at least 1920x1080
with 60 Hz or more; else no switch, one line.

Restore paths: `DisplayHold.restore()` (exactly once, whoever calls first): the sender's `web360_stop` (normal end,
exception, Ctrl+C via the `finally` of `run`/`main`, the launcher's `finally`), `atexit`, and a console handler for
the console close, log-off and shutdown events (no `atexit` runs there). A hard kill or a power loss: the mode is
set with CDS_FULLSCREEN (not written to the registry: the documentation calls such a mode temporary, so a restart of
Windows comes back in the registry mode); whether Windows also drops it when the process is killed is NOT promised
by the documentation and must be proven by the lead's live `taskkill /F`. As the belt for that, a state file is
written BEFORE the switch; `restore_stale()` at the next start puts the mode back if the monitor still shows the
mode WE set and our old process is gone; a mode somebody else set meanwhile is left alone and the file dropped.

Everything Windows-specific goes through a `user32` object, so tests use a fake one. The real one refuses to change
a mode inside pytest (`PYTEST_CURRENT_TEST`): no test ever switches the owner's monitor.
"""
import json
import os
import stat
import sys
import threading
import time
from collections import namedtuple

ENUM_CURRENT = -1
DM_BITSPERPEL, DM_PELSWIDTH, DM_PELSHEIGHT, DM_DISPLAYFREQUENCY = 0x40000, 0x80000, 0x100000, 0x400000
DM_INTERLACED = 2
CDS_FULLSCREEN = 0x4          # temporary: not written to the registry
DISP_CHANGE_SUCCESSFUL = 0
CTRL_CLOSE_EVENT, CTRL_LOGOFF_EVENT, CTRL_SHUTDOWN_EVENT = 2, 5, 6

TARGET = (1920, 1080)         # the stream's size
MIN_HZ = 60
# Lane u164-smooth S4 (laptop run 2, 06.12): a monitor larger than 1920x1080 or not 16:9 (`match_wanted`, the same
# test as `--match-display=auto`) is switched too, at its best refresh >= 60 Hz (laptop 2560x1440@165 ->
# 1920x1080@165): ~45 % less cross-adapter copy and no scaling per captured picture. Before: kept up to 2560x1440.
STATE_NAME = 'web360-display.json'
# Console close without a deadman in the process (the sender alone): nothing else is sent, so the restore runs
# inside this handler, bounded (Windows ends a console program about 5 s after a close event). With deadman (the
# launcher, the Mac and deploy entry points) the restore is deadman's before-exit step instead: after the goggles'
# stop request, inside deadman's EXIT_DEADLINE_S (review B r2 N2).
CONSOLE_RESTORE_BUDGET_S = 4.0


def _deadman():
    """The process's deadman.Deadman when the launcher made one (it installs the console handler), else None."""
    current = getattr(sys.modules.get('deadman'), 'current', None)
    try:
        return current() if current else None
    except Exception:  # noqa: BLE001
        return None

Mode = namedtuple('Mode', 'width height hz bpp')


def text(m):
    return '%dx%d at %d Hz' % (m.width, m.height, m.hz)


def state_path():
    base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    return os.path.join(base, 'ShramkoGogglesLink', STATE_NAME)


def hz60(hz):
    """Lead 20 decision 4c: Windows reports 59.94 Hz as 59 (some panels 61): 59..61 count as 60."""
    return 60 if 59 <= hz <= 61 else hz


def needs_switch(cur):
    return cur is not None and (hz60(cur.hz) < MIN_HZ or match_wanted(cur))


def choose(cur, modes):
    """The mode to switch to, or None (no switch needed, or none offered). Decisions 1-2 of lead chat 20.
    `modes` are the ones the monitor itself reports (EnumDisplaySettingsW without EDS_RAWMODE: Windows filters
    the driver's raw list by the monitor's own list), never raw driver modes (decision 4c)."""
    if not needs_switch(cur):
        return None
    ok = [m for m in modes if hz60(m.hz) >= MIN_HZ and m.width >= TARGET[0] and m.height >= TARGET[1]
          and (not cur.bpp or not m.bpp or m.bpp == cur.bpp)]
    if hz60(cur.hz) >= MIN_HZ:
        # u164-smooth S4: switched for its size or shape only: a smaller picture, never just another refresh
        # (a mode list without the current mode) and never a larger desktop on a small panel
        # and (M2) never a lower refresh than min(current, 100): the stream rate follows the refresh
        floor = min(hz60(cur.hz), 100)
        ok = [m for m in ok if m.width * m.height < cur.width * cur.height and hz60(m.hz) >= floor]
    exact = [m for m in ok if (m.width, m.height) == TARGET]
    if exact:
        pick = max(exact, key=lambda m: m.hz)
    elif ok:
        pick = min(ok, key=lambda m: (m.width * m.height, -m.hz))
    else:
        return None
    return None if pick[:3] == cur[:3] else pick


def _devmode_class():
    import ctypes
    from ctypes import wintypes as w

    class DEVMODEW(ctypes.Structure):
        _fields_ = ([('dmDeviceName', w.WCHAR * 32)] + [(n, w.WORD) for n in
                    ('dmSpecVersion', 'dmDriverVersion', 'dmSize', 'dmDriverExtra')] +
                    [('dmFields', w.DWORD), ('dmPositionX', w.LONG), ('dmPositionY', w.LONG),
                     ('dmDisplayOrientation', w.DWORD), ('dmDisplayFixedOutput', w.DWORD)] +
                    [(n, ctypes.c_short) for n in ('dmColor', 'dmDuplex', 'dmYResolution', 'dmTTOption',
                                                   'dmCollate')] +
                    [('dmFormName', w.WCHAR * 32), ('dmLogPixels', w.WORD)] +
                    [(n, w.DWORD) for n in ('dmBitsPerPel', 'dmPelsWidth', 'dmPelsHeight', 'dmDisplayFlags',
                                            'dmDisplayFrequency', 'dmICMMethod', 'dmICMIntent', 'dmMediaType',
                                            'dmDitherType', 'dmReserved1', 'dmReserved2', 'dmPanningWidth',
                                            'dmPanningHeight')])
    return DEVMODEW


def match_wanted(cur):
    """1.6.4 default (`--match-display=auto`, lane u164-res): the Quality screen's condition for the 1920x1080
    switch (gui/home.screen_fit): the monitor is larger than 1920x1080 or not 16:9. None (unread) = no."""
    if cur is None:
        return False
    w, h = TARGET
    return cur.width > w or cur.height > h or cur.width * h != cur.height * w


def choose_match(cur, modes):
    """`--match-display` (train 1.6.2): (pick, why). pick = the 1920x1080 mode of the highest refresh >= 60 Hz the
    monitor offers, or None; why = 'same' (already 1920x1080, nothing to do), 'none' (no such mode), '' (switch)."""
    if cur is None:
        return None, 'none'
    if (cur.width, cur.height) == TARGET:
        return None, 'same'
    ok = [m for m in modes if (m.width, m.height) == TARGET and hz60(m.hz) >= MIN_HZ
          and (not cur.bpp or not m.bpp or m.bpp == cur.bpp)]
    if not ok:
        return None, 'none'
    return max(ok, key=lambda m: m.hz), ''


class Win32Display:
    """Read and set the mode of one GDI monitor (`\\\\.\\DISPLAY1`). `user32` None = the real one (Windows)."""

    def __init__(self, user32=None):
        import ctypes
        self.real = user32 is None
        self.user32 = ctypes.windll.user32 if user32 is None else user32
        self.DEVMODEW = _devmode_class()

    def _dm(self):
        import ctypes
        dm = self.DEVMODEW()
        dm.dmSize = ctypes.sizeof(self.DEVMODEW)
        return dm

    def _read(self, name, i):
        import ctypes
        dm = self._dm()
        if not self.user32.EnumDisplaySettingsW(str(name), i, ctypes.byref(dm)):
            return None
        if dm.dmDisplayFlags & DM_INTERLACED:
            return False
        hz = int(dm.dmDisplayFrequency)
        return Mode(int(dm.dmPelsWidth), int(dm.dmPelsHeight), hz if hz > 1 else 0, int(dm.dmBitsPerPel))

    def current(self, name):
        m = self._read(name, ENUM_CURRENT)
        return m or None

    def modes(self, name):
        out, i = [], 0
        while i < 4096:
            m = self._read(name, i)
            if m is None:
                break
            if m and m not in out:
                out.append(m)
            i += 1
        return out

    def _guard(self):
        if self.real and os.environ.get('PYTEST_CURRENT_TEST'):
            raise RuntimeError('tests never change the real display mode')

    def set(self, name, mode):
        import ctypes
        self._guard()
        dm = self._dm()
        dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = mode.width, mode.height, mode.hz
        dm.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT | DM_DISPLAYFREQUENCY
        if mode.bpp:
            dm.dmBitsPerPel = mode.bpp
            dm.dmFields |= DM_BITSPERPEL
        return int(self.user32.ChangeDisplaySettingsExW(str(name), ctypes.byref(dm), None, CDS_FULLSCREEN, None))

    def reset(self, name):
        """Back to the registry mode of this monitor (what Windows itself would come back to)."""
        self._guard()
        return int(self.user32.ChangeDisplaySettingsExW(str(name), None, None, 0, None))


def pid_alive(pid, kernel32=None):
    """True when process `pid` still runs (Windows: OpenProcess + GetExitCodeProcess; else os.kill 0)."""
    if not pid:
        return False
    if sys.platform != 'win32' and kernel32 is None:
        try:
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False
    import ctypes
    k = kernel32 or ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = ctypes.c_ulong(0)
        return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
    finally:
        k.CloseHandle(h)


def process_started(pid, kernel32=None):
    """Start time of process `pid` as an int (Windows: creation FILETIME; Linux: /proc start ticks), None when it
    cannot be read. With the pid it names one process: a pid Windows gave to a new process has another start."""
    try:
        if sys.platform != 'win32' and kernel32 is None:
            with open('/proc/%d/stat' % int(pid), encoding='utf-8') as f:
                return int(f.read().rsplit(')', 1)[1].split()[19])
        import ctypes
        k = kernel32 or ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            t = [ctypes.c_ulonglong(0) for _ in range(4)]
            if not k.GetProcessTimes(h, *[ctypes.byref(x) for x in t]):
                return None
            return int(t[0].value) or None
        finally:
            k.CloseHandle(h)
    except Exception:  # noqa: BLE001 - unknown start: the caller takes the safe side
        return None


def switcher_alive(st, alive=None, started=None):
    """True while the process that wrote the note (and so switched the mode) still runs: pid alive AND, when the
    note carries its start time, the same start time (else the pid was reused by another process). A start time
    that cannot be read now counts as alive (no restore: the safe side)."""
    pid = int(st.get('pid') or 0)
    if not pid or not (alive or pid_alive)(pid):
        return False
    want = st.get('started')
    if want is None:
        return True
    now = (started or process_started)(pid)
    return now is None or int(now) == int(want)


def _write_state(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    os.replace(tmp, path)


def _drop_state(path):
    """True when the note is gone. Review fix21b m1: a read-only note is made writable once and removed, so a
    damaged note is reported once and not at every start; one that still cannot go is not reported again."""
    for attempt in range(2):
        try:
            os.remove(path)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            if attempt:
                return False
            try:
                os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
            except OSError:
                return False
    return False


def _put_back(backend, name, before):
    """Registry mode first; if that is not the mode before the session, the mode before itself."""
    backend.reset(name)
    now = backend.current(name)
    if before is not None and (now is None or now[:3] != before[:3]):
        backend.set(name, before)
        now = backend.current(name)
    return now


DAMAGED_LINE = ('The note of an earlier 360 session about the monitor mode was damaged (%s); it is dropped and the '
                'monitor mode is left as it is.')


def _int_in(v, lo, hi):
    return type(v) is int and lo <= v <= hi        # bool is not a number here


def _note_mode(v):
    """A mode from the state note: four ints in range, else ValueError."""
    if not isinstance(v, list) or len(v) != 4 or not (_int_in(v[0], 1, 65535) and _int_in(v[1], 1, 65535)
                                                      and _int_in(v[2], 0, 1000) and _int_in(v[3], 0, 64)):
        raise ValueError('mode')
    return Mode(*v)


def restore_stale(backend, path=None, say=print, alive=None, pid=None, started=None):
    """At any start: a state file left by a killed session. True when the mode was put back. The note names its
    writer by pid and process start time: while that process runs (a second copy, `--scan-report`, `--version`
    started during a 360 session) nothing is restored and nothing is said."""
    path = path or state_path()
    if not os.path.exists(path):
        return False
    try:
        with open(path, encoding='utf-8') as f:
            st = json.load(f)
        name, ours, before = st['monitor'], _note_mode(st['set']), _note_mode(st['before'])
        old_pid = st.get('pid') or 0
        # fix 21 item 4 (review int n1): every value is checked here, before any use
        if not isinstance(name, str) or not name:
            raise ValueError('monitor')
        if not _int_in(old_pid, 0, 0xFFFFFFFF):
            raise ValueError('pid')
        if st.get('started') is not None and not _int_in(st['started'], 0, 2 ** 64 - 1):
            raise ValueError('started')
    except Exception as e:  # noqa: BLE001 - a broken file is dropped, nothing is changed
        if _drop_state(path):
            say(DAMAGED_LINE % (e.__class__.__name__,))
        return False
    if old_pid and old_pid != (pid or os.getpid()) and switcher_alive(st, alive, started):
        return False            # that session still runs and restores by itself
    try:
        cur = backend.current(name)
        if cur is None or cur[:3] != ours[:3]:
            return False        # somebody else set a mode meanwhile: left alone
        if tuple(before[:3]) not in {tuple(m[:3]) for m in backend.modes(name)}:
            if _drop_state(path):           # m1: said once, also for a read-only note
                say(DAMAGED_LINE % ('a mode the monitor does not offer',))
            return False        # never a mode the monitor does not list; the note goes (finally)
        now = _put_back(backend, name, before)
        say('The monitor %s was left at %s by an earlier session that did not end normally; it is back at %s '
            'now.' % (name, text(ours), text(now) if now else text(before)))
        return True
    except Exception as e:  # noqa: BLE001 - the start must go on
        say('The monitor %s may still be at %s from an earlier session (%s).' % (name, text(ours), e))
        return False
    finally:
        _drop_state(path)


class DisplayHold:
    """One switch per program and exactly one restore, from whichever exit path comes first."""

    def __init__(self, name, backend, say=print, path=None, kernel32=None, clock=time.time):
        self.name, self.backend, self.say = name, backend, say
        self.path = path or state_path()
        self.kernel32 = kernel32
        self.clock = clock
        self.before = self.target = None
        self.active = False
        self.restores = 0
        self._lock = threading.Lock()
        self._handler = None
        self._dm = None              # the deadman that holds self._exit_step (review B r3 N5)
        self._done = threading.Event()   # set when the one restore has finished (review B r3 N4)
        self.console_thread = None
        self.console_budget_s = CONSOLE_RESTORE_BUDGET_S

    def apply(self, policy='auto'):
        """Switch when the choice says so; True = switched and verified. Never raises.
        policy 'match' (`--match-display`): any monitor not at 1920x1080 goes to its best 1920x1080 mode."""
        if policy not in ('auto', 'match'):
            return False
        match = policy == 'match'
        tag = 'display' if match else 'web360'
        try:
            cur = self.backend.current(self.name)
            modes = self.backend.modes(self.name)
            pick, why = choose_match(cur, modes) if match else (choose(cur, modes), '')
        except Exception as e:  # noqa: BLE001 - the picture goes on in the current mode
            self.say('%s: the monitor mode could not be read (%s); the mode stays.' % (tag, e))
            return False
        if pick is None:
            if match and why == 'same':
                self.say('display: the monitor %s already runs %s; the mode stays.' % (self.name, text(cur)))
            elif match:
                self.say('display: the monitor %s offers no 1920x1080 mode at %d Hz or more; the mode stays at %s.'
                         % (self.name, MIN_HZ, text(cur) if cur else 'an unknown mode'))
            elif needs_switch(cur) and hz60(cur.hz) < MIN_HZ:
                self.say('web360: the monitor %s runs %s and offers no 1920x1080 or larger mode at %d Hz or more; '
                         'the mode stays.' % (self.name, text(cur), MIN_HZ))
            elif needs_switch(cur) and (cur.width > TARGET[0] or cur.height > TARGET[1]):
                self.say('web360: the monitor %s runs %s and offers no 1920x1080 mode at %d Hz or more; the mode '
                         'stays.' % (self.name, text(cur), MIN_HZ))
            return False
        self.before, self.target = cur, pick
        if match:
            self.say('display: the monitor %s goes from %s to %s while streaming (the PC then does not shrink the '
                     'picture); your mode comes back when the stream ends; to get it back at once, close the '
                     'program. To keep your mode: turn off "Switch to 1920x1080 while streaming" on the Quality '
                     'screen, or start with --no-match-display.' % (self.name, text(cur), text(pick)))
        else:
            self.say('web360: the monitor %s goes from %s to %s for the 360 session (a smoother, quicker picture); '
                     'your mode comes back when the session ends; to get it back at once, close the program. To '
                     'keep your mode: --web360-display keep.' % (self.name, text(cur), text(pick)))
        try:
            _write_state(self.path, dict(monitor=self.name, before=list(cur), set=list(pick), time=self.clock(),
                                         pid=os.getpid(), started=process_started(os.getpid())))
        except OSError as e:
            self.say('%s: no switch: the note that brings your mode back could not be written (%s).' % (tag, e))
            return False
        # review B r1 P1: armed BEFORE the switch, so Ctrl+C or an exception at any point of it still restores
        self.active = True
        self._belts()
        try:
            code = self.backend.set(self.name, pick)
        except Exception as e:  # noqa: BLE001
            code = str(e)
        if code != DISP_CHANGE_SUCCESSFUL:
            with self._lock:
                self.active = False      # nothing changed: nothing to put back (the belts find it inactive)
            self._release_deadman()
            _drop_state(self.path)
            self.say('%s: Windows did not switch the monitor (%s); the mode stays at %s.' % (tag, code, text(cur)))
            return False
        try:
            now = self.backend.current(self.name)
        except Exception:  # noqa: BLE001 - "never raises": an unreadable mode is put back like a wrong one
            now = None
        if now is None or now[:3] != pick[:3]:
            self.say('%s: the monitor did not take %s (it shows %s); your mode is put back.'
                     % (tag, text(pick), text(now) if now else 'nothing'))
            self.restore(quiet=True, force=True)
            return False
        # review B r3 N5: every deadman exit (close, log-off, shutdown, Ctrl+Break, SIGBREAK, SIGTERM) puts the mode
        # back as its step after the goggles' stop request; the session's own end takes the step back
        self._hand_to_deadman()
        return True

    def _hand_to_deadman(self):
        """deadman (if the process has one) runs the restore after its stop request. True = a deadman has it."""
        dm = _deadman()
        if dm is None:
            return False
        with self._lock:
            if self._dm is dm:
                return True
            self._dm = dm
        dm.add_before_exit(self._exit_step)
        return True

    def _release_deadman(self):
        with self._lock:
            dm, self._dm = self._dm, None
        if dm is not None:
            dm.remove_before_exit(self._exit_step)

    def _exit_step(self):
        """deadman's step before the exit (after the stop request, bounded by its deadline). Review B r3 N4: when
        the program's own end is restoring the mode already, wait for that restore; deadman's join bounds the wait
        by its deadline (the exit is never later than without the wait's end)."""
        self.restore()
        if self.restores:
            self._done.wait(CONSOLE_RESTORE_BUDGET_S + 1.0)

    def _belts(self):
        import atexit
        atexit.register(self.restore)
        k = self.kernel32
        if k is None and sys.platform == 'win32':
            import ctypes
            k = ctypes.windll.kernel32
        if k is None:
            return
        try:
            import ctypes
            proto = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_ulong)

            def on_console(event):
                # Windows calls the last-registered handler first, so this one runs BEFORE the launcher's deadman.
                # Review B r1 S1: the goggles' stop request is never delayed by the display. Review B r2 N2:
                # deadman ends the process right after the request, which killed a restore thread; so the restore
                # is handed to deadman as its step before the exit (after the request, bounded by its deadline).
                # What does not finish there is put back by the state file at the next start.
                if event in (CTRL_CLOSE_EVENT, CTRL_LOGOFF_EVENT, CTRL_SHUTDOWN_EVENT) and self.active:
                    if not self._hand_to_deadman():
                        self._console_restore()
                return 0        # the next handler (deadman, Python's Ctrl+C, Windows' end) goes on
            self._handler = proto(on_console)
            k.SetConsoleCtrlHandler(self._handler, True)
        except Exception:  # noqa: BLE001 - atexit and the state file stay
            self._handler = None

    def _console_restore(self):
        """No deadman: restore inside the handler, at most console_budget_s (then Windows ends the process)."""
        self.console_thread = threading.Thread(target=self.restore, daemon=True)
        self.console_thread.start()
        self.console_thread.join(self.console_budget_s)

    def restore(self, quiet=False, force=False):
        """Put the owner's mode back, once. A mode somebody else set meanwhile is left alone."""
        with self._lock:
            if not self.active:
                return False
            self.active = False
            self.restores += 1
        try:
            cur = self.backend.current(self.name)
            if not force and cur is not None and cur[:3] != self.target[:3]:
                self.say('web360: the monitor mode was changed by something else during the session (now %s); it is '
                         'left as it is.' % text(cur))
                return False
            now = _put_back(self.backend, self.name, self.before)
            if not quiet:
                self.say('web360: the monitor %s is back at %s. If some windows stayed smaller, move or maximise '
                         'them once.' % (self.name, text(now) if now else text(self.before)))
            return True
        except Exception as e:  # noqa: BLE001 - exit path: say it, the state file stays for the next start
            self.say('web360: the monitor mode could not be put back (%s); the next start tries again.' % e)
            return False
        finally:
            if self.restores == 1:
                _drop_state_if_done(self)
            self._done.set()
            self._release_deadman()     # a later deadman exit of this process has nothing to put back


def _drop_state_if_done(hold):
    """The note is dropped unless the put-back failed with an error (then the next start tries again)."""
    try:
        cur = hold.backend.current(hold.name)
    except Exception:  # noqa: BLE001
        return
    if cur is None or hold.target is None or cur[:3] != hold.target[:3]:
        _drop_state(hold.path)


class ModeWatch:
    """A mode change under a running capture (by anybody): `changed()` is True once; the new session starts a
    new watch with the new mode, so one change restarts the capture exactly once."""

    def __init__(self, read, period=1.0, clock=time.monotonic):
        self.read, self.period, self.clock = read, period, clock
        self.base = read()
        self.next = clock() + period

    def changed(self):
        if self.base is None or self.clock() < self.next:
            return False
        self.next = self.clock() + self.period
        now = self.read()
        if now is None or now == self.base:
            return False
        self.base = now
        return True
