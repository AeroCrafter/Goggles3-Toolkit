"""Helper of tests/test_ctrl_c_console.py (t3-d d1.3, lead decision 4, ADV-19 B1). Not a test module.

  child <out> <seconds>   runs the launcher's real KeyReader (imported, the launcher is NOT started: no main(),
                          no goggles, no adb) around a fake stream loop; writes what happened to <out>
  key <pid> <char>        attaches to the console of <pid> and types <char> into its input buffer
  ctrlc <pid>             attaches to the console of <pid> and sends it a real console Ctrl+C event
                          (the way U:/Temp/goggles-video/train-2/tools/run_live.py stops the launcher)
"""
import ctypes
import os
import sys
import time
from pathlib import Path


def child(out, seconds):
    root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root))
    k32 = ctypes.windll.kernel32
    k32.SetConsoleCtrlHandler(None, False)          # Ctrl+C processing on, as for a double-clicked program
    import shramko_goggles_link as sl

    def w(text):
        with open(out, 'a', encoding='utf-8') as f:
            f.write(text + '\n')

    sl.FB['phase'] = 'stream'
    if os.environ.get('GGL_TEST_BLOCKING_GETWCH') == '1':     # control: the design ADV-19 B1 forbids

        def parked(self):
            while not self.stop_event.is_set():
                ch = self.kb.getwch()                         # parks in getwch: no kbhit poll, no '\x03' check
                self.on_key(ch)
        sl.KeyReader.loop = parked
    keys = []
    reader = sl.KeyReader(keys.append)
    w('started %s %.3f' % (reader.start(), time.time()))
    try:
        t0 = time.monotonic()
        while time.monotonic() - t0 < seconds:     # the fake stream: a loop on the main thread, like the sender's
            time.sleep(0.05)
            while keys:
                w('key %r %.3f' % (keys.pop(0), time.time()))
        w('timeout %.3f' % time.time())
    except KeyboardInterrupt:
        w('interrupt %.3f' % time.time())
    finally:
        reader.stop()
        w('thread alive %s' % (reader.thread is not None and reader.thread.is_alive()))


def _attach(pid):
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.FreeConsole()
    if not k32.AttachConsole(int(pid)):
        sys.exit(2)
    k32.SetConsoleCtrlHandler(None, True)           # this helper ignores the event it sends
    return k32


def ctrlc(pid):
    k32 = _attach(pid)
    ok = k32.GenerateConsoleCtrlEvent(0, 0)          # CTRL_C_EVENT to every process on that console
    time.sleep(0.2)
    k32.FreeConsole()
    sys.exit(0 if ok else 3)


def key(pid, char):
    """A typed key as console input records; `^C` = the Ctrl+C keystroke itself (VK 'C', LEFT_CTRL_PRESSED,
    char 0x03): conhost turns it into a Ctrl+C event only while the console has processed input on."""
    from ctypes import wintypes as W
    k32 = _attach(pid)
    ctrl = 0
    if char == '^C':
        char, ctrl = '\x03', 0x0008

    class KEY(ctypes.Structure):
        _fields_ = [('bKeyDown', W.BOOL), ('wRepeatCount', W.WORD), ('wVirtualKeyCode', W.WORD),
                    ('wVirtualScanCode', W.WORD), ('uChar', W.WCHAR), ('dwControlKeyState', W.DWORD)]

    class REC(ctypes.Structure):
        _fields_ = [('EventType', W.WORD), ('Event', KEY)]

    k32.CreateFileW.restype = W.HANDLE
    h = k32.CreateFileW('CONIN$', 0xC0000000, 3, None, 3, 0, None)
    vk = 0x43 if ctrl else ord(char.upper())
    recs = (REC * 2)(REC(1, KEY(True, 1, vk, 0, char, ctrl)), REC(1, KEY(False, 1, vk, 0, char, ctrl)))
    n = W.DWORD()
    ok = k32.WriteConsoleInputW(h, recs, 2, ctypes.byref(n))
    k32.CloseHandle(h)
    k32.FreeConsole()
    sys.exit(0 if ok and n.value == 2 else 4)


if __name__ == '__main__':
    mode = sys.argv[1]
    if mode == 'child':
        child(sys.argv[2], float(sys.argv[3]))
    elif mode == 'ctrlc':
        ctrlc(sys.argv[2])
    elif mode == 'key':
        key(sys.argv[2], sys.argv[3])
