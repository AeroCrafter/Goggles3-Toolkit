"""Fix 21 item 1 (D2 of live run 21): a dead-man exit of a --web360 session (window close, Ctrl+Break, SIGTERM) ends
the browser the session started, as deadman's LAST step: after the goggles' stop request and the display restore,
inside deadman's deadline. A child process with deadman's real os._exit; fake user32 and console; the browser is
the lane's fake browser (`web360_fixture/fake_browser.py` behind a .cmd, headless, no window). No goggles, no adb,
no real display mode change."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, 'orchestrator'), os.path.join(ROOT, 'eyepiece-pc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import deadman  # noqa: E402
import eyepiece_pc as ep_pc  # noqa: E402
from web360 import browser as wb  # noqa: E402
from web360 import session  # noqa: E402

_FAKE = os.path.join(ROOT, 'tests', 'web360_fixture', 'fake_browser.py')

CHILD = r'''
import os, signal, sys, threading, time
from types import SimpleNamespace
root, state, out, exe, prof, mode, event = sys.argv[1:8]
sys.path[:0] = [os.path.join(root, 'eyepiece-pc'), os.path.join(root, 'orchestrator')]
os.environ['FAKE_BROWSER_MODE'] = 'normal'
import eyepiece_pc as ep_pc
import deadman
from web360 import browser as wb, display as d, session
f = open(out, 'a', buffering=1)


class User32:
    def __init__(self):
        self.cur = self.registry = (3840, 2160, 30)
        self.modes = [(1280, 720, 60), (1920, 1080, 60), (3840, 2160, 30)]

    def EnumDisplaySettingsW(self, name, i, ref):
        m = self.cur if i == d.ENUM_CURRENT else (self.modes[i] if 0 <= i < len(self.modes) else None)
        if m is None:
            return 0
        dm = ref._obj
        dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = m
        dm.dmBitsPerPel = 32
        return 1

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        o = ref._obj if ref is not None else None
        self.cur = self.registry if o is None else (o.dmPelsWidth, o.dmPelsHeight, o.dmDisplayFrequency)
        f.write('mode %dx%d@%d\n' % self.cur)
        return 0


class Console:
    handlers = []

    def SetConsoleCtrlHandler(self, handler, add):
        self.handlers.append(handler)
        return 1


kill = wb.Browser._kill_tree
def logged_kill(pid):
    f.write('browser end\n')
    if mode == 'hang':
        time.sleep(60)          # the step hangs: deadman's deadline must still end the process
    kill(pid)
wb.Browser._kill_tree = staticmethod(logged_kill)
session.Web360Session._connect = lambda self: threading.Event().wait()   # the browser is up; the page never answers

ep_pc.DISPLAY_STATE_PATH = state
ep_pc.DISPLAY_USER32 = User32()
k = Console()
dm = deadman.Deadman(send=lambda t: f.write('stop request\n'), active=lambda: True, log=lambda s: f.write(s + '\n'))
if mode == 'hang':
    dm.deadline_s = 1.0
deadman._CURRENT[:] = [dm]                         # what install() does once its console handler is in place
k.handlers.append(dm.on_ctrl)                      # the launcher's handler, installed first; real os._exit
a = SimpleNamespace(web360='deovr', web360_display='auto', display=ep_pc.DdaOutput(0, name='\\\\.\\DISPLAY1'),
                    display_kernel32=k)
assert ep_pc.web360_display_switch(a, lambda line: None)
s = session.Web360Session('deovr', {}, say=lambda line: None, headless=True, profile_dir=prof, exe=exe)
assert s.start()
end = time.monotonic() + 30
while time.monotonic() < end and len(dm.before_exit) < 2:
    time.sleep(0.05)
f.write('steps %d\n' % len(dm.before_exit))
f.write('browser pid %d\n' % s.browser.proc.pid)
if event == 'SIGTERM':
    dm.on_signal(signal.SIGTERM)
else:
    for h in reversed(k.handlers):                 # Windows: the last registered handler first
        if h(int(event)):
            break
f.write('handlers returned: deadman did not exit\n')
'''


@pytest.fixture
def fake(tmp_path):
    if os.name != 'nt':
        pytest.skip('the fake browser wrapper is a .cmd (Windows)')
    root = 'U:/Temp/goggles-video/web360-tests' if os.path.isdir('U:/Temp') else tempfile.gettempdir()
    os.makedirs(root, exist_ok=True)
    d = tempfile.mkdtemp(prefix='fb21-', dir=root)
    cmd = os.path.join(d, 'fakebrowser.cmd')
    with open(cmd, 'w', encoding='ascii') as f:
        f.write('@"%s" -X utf8 "%s" %%*\r\n' % (sys.executable, _FAKE))
    prof = os.path.join(d, 'web360-profile')
    yield cmd, prof
    for pid in wb.process_ids_with_profile(prof):
        wb.Browser._kill_tree(pid)
    shutil.rmtree(d, ignore_errors=True)


def _run_child(tmp_path, cmd, prof, mode, event):
    script, out, state = tmp_path / 'child.py', tmp_path / 'out.txt', tmp_path / 'web360-display.json'
    script.write_text(CHILD, encoding='utf-8')
    with open(tmp_path / 'child.err', 'wb') as err:     # files, not pipes: the browser must not hold our pipe
        r = subprocess.run([sys.executable, '-X', 'utf8', str(script), ROOT, str(state), str(out), cmd, prof, mode,
                            str(event)], stdout=subprocess.DEVNULL, stderr=err, timeout=90)
    lines = out.read_text(encoding='utf-8').splitlines() if out.exists() else []
    return r.returncode, lines, (tmp_path / 'child.err').read_text(encoding='utf-8', errors='replace')[-600:]


def _gone(prof, wait=5.0):
    end = time.monotonic() + wait
    while time.monotonic() < end and wb.process_ids_with_profile(prof):
        time.sleep(0.2)
    return wb.process_ids_with_profile(prof)


def _exit_after(lines):
    m = [re.fullmatch(r'exit after ([\d.]+) s', ln) for ln in lines]
    m = [x for x in m if x]
    return float(m[-1].group(1)) if m else None


@pytest.mark.parametrize('event', [deadman.CTRL_CLOSE, deadman.CTRL_BREAK, 'SIGTERM'])
def test_dead_man_exit_ends_the_browser_after_the_stop_request_and_the_display(tmp_path, fake, event):
    cmd, prof = fake
    rc, lines, err = _run_child(tmp_path, cmd, prof, 'normal', event)
    assert rc == 130, (rc, lines, err)
    assert 'steps 2' in lines, ('the browser step was not registered next to the display step', lines, err)
    order = [ln for ln in lines if ln in ('stop request', 'mode 3840x2160@30', 'browser end')]
    assert order == ['stop request', 'mode 3840x2160@30', 'browser end'], lines
    took = _exit_after(lines)
    assert took is not None and took <= deadman.EXIT_DEADLINE_S, lines
    left = _gone(prof)
    assert left == [], 'browser processes of the program\'s profile left after the exit: %r' % (left,)


def test_a_hanging_browser_step_does_not_move_the_exit_past_the_deadline_and_the_next_start_ends_it(tmp_path, fake):
    cmd, prof = fake
    rc, lines, err = _run_child(tmp_path, cmd, prof, 'hang', deadman.CTRL_CLOSE)
    assert rc == 130, (rc, lines, err)
    assert lines.index('stop request') < lines.index('mode 3840x2160@30') < lines.index('browser end'), lines
    took = _exit_after(lines)
    assert took is not None and 0.9 <= took <= 1.4, ('deadline 1.0 s', lines)
    assert any('did not finish in time' in ln for ln in lines), lines
    assert wb.process_ids_with_profile(prof), 'the cut step left nothing: the test proves nothing about the next start'
    assert wb.end_left_behind(prof) >= 1          # what the next start does before its own launch
    assert _gone(prof) == []


@pytest.fixture
def current_dm():
    dm = deadman.Deadman(send=lambda t: None, active=lambda: False, log=lambda s: None, exit=lambda c: None)
    deadman._CURRENT[:] = [dm]
    yield dm
    deadman._CURRENT[:] = []


def test_the_step_is_registered_while_the_browser_is_up_and_taken_back_at_the_sessions_own_end(fake, current_dm,
                                                                                                monkeypatch):
    cmd, prof = fake
    monkeypatch.setenv('FAKE_BROWSER_MODE', 'normal')
    up, go = threading.Event(), threading.Event()

    def connect(self):
        up.set()
        go.wait(30)
        raise RuntimeError('page gone')          # the session ends by itself (like a closed browser window)
    monkeypatch.setattr(session.Web360Session, '_connect', connect)
    s = session.Web360Session('deovr', {}, say=lambda line: None, headless=True, profile_dir=prof, exe=cmd)
    assert s.start() and up.wait(30)
    assert current_dm.before_exit == [s._exit_browser], current_dm.before_exit
    go.set()
    s._thread.join(20)
    assert current_dm.before_exit == [] and current_dm._last == [], current_dm.before_exit
    assert _gone(prof) == []


def test_display_step_added_after_the_browser_still_runs_before_it(current_dm):
    def browser():
        pass

    def display():
        pass
    current_dm.add_before_exit(browser, last=True)
    current_dm.add_before_exit(display)
    assert current_dm.before_exit == [display, browser]


def test_without_web360_no_step_is_registered(current_dm):
    """Guard: a run without --web360 has no Web360Session and no display hold: deadman's steps stay empty."""
    a = SimpleNamespace(web360=None, web360_display='auto', display=ep_pc.DdaOutput(0, name='\\\\.\\DISPLAY1'))
    assert ep_pc.web360_prepare(a, lambda line: None) is None
    assert not ep_pc.web360_display_switch(a, lambda line: None)
    ep_pc.web360_stop(a)
    assert current_dm.before_exit == []
