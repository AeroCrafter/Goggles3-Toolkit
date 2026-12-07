"""Shramko Goggles Link window (train GUI). Lead contract file: lanes do not edit it.

`launch(argv)` is what the launcher calls for `--gui` (opt-in in the contract commit; the default start stays the
console until lane A lands). It imports lane A's host lazily: until `gui/host.py` exists it says so and returns 2,
having touched nothing (no instance guard, no USB, no adb, no goggles).
"""

WINDOW_MISSING = ('The program window is not in this build yet. Nothing was started.\n'
                  '  Use the console version of the program instead.')   # review 28 m5: no command-line key


_NO_WINDOW_MARK = '_ggl_no_child_console'


def no_child_consoles():
    """The windowed build (console=False) has no console, so every console program the window process starts (adb,
    ffmpeg, powershell, pnputil) would open its own black window. In the window process only, a new process gets
    CREATE_NO_WINDOW unless the call chose a console itself (CREATE_NEW_CONSOLE, DETACHED_PROCESS) or passed
    creationflags positionally. Pipes and exit codes are unchanged. Idempotent; True on Windows, False elsewhere."""
    import os
    if os.name != 'nt':
        return False
    import subprocess
    init = subprocess.Popen.__init__
    if getattr(init, _NO_WINDOW_MARK, False):
        return True
    no_window = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
    chosen = no_window | getattr(subprocess, 'CREATE_NEW_CONSOLE', 0x10) | getattr(subprocess, 'DETACHED_PROCESS', 0x8)

    def __init__(self, *args, **kwargs):
        if len(args) < 14:                                   # creationflags is Popen's 14th parameter
            flags = kwargs.get('creationflags') or 0
            if not flags & chosen:
                kwargs['creationflags'] = flags | no_window
        init(self, *args, **kwargs)
    setattr(__init__, _NO_WINDOW_MARK, True)
    subprocess.Popen.__init__ = __init__
    return True


def launch(argv):
    """Run the window with the launcher's remaining arguments (without --gui). Returns the exit code."""
    try:
        from gui import host
    except ImportError:
        print(WINDOW_MISSING)
        return 2
    no_child_consoles()      # lead 25: no black console windows from adb/ffmpeg/powershell in the windowed build
    try:
        code = host.main(list(argv))
    except Exception as e:   # noqa: BLE001 - the windowed build has no console: say it in a box, then as before
        message(START_ERROR % (str(e)[:300] or type(e).__name__))
        raise
    if code == _second_copy_rc():
        message(ALREADY_RUNNING, timeout_s=SECOND_COPY_BOX_S)   # FA2-1: "closes by itself", so it does
    return code


SECOND_COPY_BOX_S = 10    # FA2-1 (G8 A2, lead 26): the second copy's box closes by itself (a modal box lived > 5 min)


ALREADY_RUNNING = ('Shramko Goggles Link is already running on this PC. Look for its window or its icon in the '
                   'taskbar. Only one copy can drive the goggles at a time.')
START_ERROR = ('The program window could not start: %s\n\nThe goggles were not touched. The log folder is '
               '%%LOCALAPPDATA%%\\ShramkoGogglesLink\\logs. The console version of the program still works.')


def _second_copy_rc():
    import sys
    return getattr(sys.modules.get('shramko_goggles_link'), 'SECOND_COPY_RC', 3)


def message(text, title='Shramko Goggles Link', timeout_s=None):
    """Windowed build (lead 25, adversary r2 minor): when no window opens (a second copy, a start error) the user
    sees a message box instead of nothing. Not shown when a console is there (it shows the printed text) or off
    Windows. Returns True when shown. `timeout_s` (FA2-1): the box closes by itself after that many seconds
    (user32 MessageBoxTimeoutW); without that export the box runs on a daemon thread and this returns after
    `timeout_s`, so the process ends and the box with it. None: modal until OK (a start error must be read)."""
    import os
    if os.name != 'nt':
        return False
    try:
        import ctypes
        if ctypes.windll.kernel32.GetConsoleWindow():
            return False
        user32 = ctypes.windll.user32
        if not timeout_s:
            user32.MessageBoxW(None, text, title, 0x40)   # MB_ICONINFORMATION, modal, the user clicks OK
            return True
        timed = getattr(user32, 'MessageBoxTimeoutW', None)
        if timed is not None:
            timed(None, text, title, 0x40, 0, int(timeout_s * 1000))
            return True
        import threading
        th = threading.Thread(target=user32.MessageBoxW, args=(None, text, title, 0x40), daemon=True)
        th.start()
        th.join(timeout_s)
        return True
    except Exception:  # noqa: BLE001
        return False
