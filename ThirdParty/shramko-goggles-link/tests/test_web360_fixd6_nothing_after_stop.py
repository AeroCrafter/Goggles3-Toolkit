"""Fix D6 (live run 21b, B5): from the moment dead-man fires, the process sends the goggles the stop request and
NOTHING after it. In B5 the display step put the owner's mode back, the stream loop saw the mode change, restarted
the capture, connected to the goggles again and asked for head tracking before the exit.

A child process runs the sender's own `_stream_one` -> `session` with deadman's real os._exit, a fake goggles
socket (records every connection and byte with its time), a fake ffmpeg (tests/fake_ffmpeg_d1.py) and the fake
display backend (fake user32; the mode the stream loop reads is the fake's). The browser step is a stand-in that
takes 3 s (B5's exit came 3.0 s after the event), registered `last=True` as Web360Session does. No goggles, no adb,
no window, no real display mode change."""
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, 'orchestrator'), os.path.join(ROOT, 'eyepiece-pc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import deadman  # noqa: E402

FAKE_FFMPEG = os.path.join(ROOT, 'tests', 'fake_ffmpeg_d1.py')

CHILD = r'''
import os, socket, sys, threading, time
from types import SimpleNamespace
root, state, out, event, web360, fake_ffmpeg = sys.argv[1:7]
sys.path[:0] = [os.path.join(root, 'eyepiece-pc'), os.path.join(root, 'orchestrator')]
import eyepiece_pc as ep_pc
import deadman
from web360 import display as d
f = open(out, 'a', buffering=1)
lock = threading.Lock()


def w(text):
    with lock:
        f.write('%.4f %s\n' % (time.monotonic(), str(text).replace('\n', ' / ')))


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
        w('mode %dx%d@%d' % self.cur)
        return 0


class Console:
    handlers = []

    def SetConsoleCtrlHandler(self, handler, add):
        self.handlers.append(handler)
        return 1


got = {'bytes': 0}
first_frames = threading.Event()


def receive(conn, n):
    with conn:
        while True:
            try:
                b = conn.recv(1 << 16)
            except OSError:
                return
            if not b:
                return
            w('rx bytes %d %d' % (n, len(b)))
            got['bytes'] += len(b)
            if got['bytes'] > 20000:
                first_frames.set()


srv = socket.socket()
srv.bind(('127.0.0.1', 0))
srv.listen(8)


def accept():
    n = 0
    while True:
        conn, _ = srv.accept()
        n += 1
        w('rx conn %d' % n)
        threading.Thread(target=receive, args=(conn, n), daemon=True).start()


threading.Thread(target=accept, daemon=True).start()

user32 = User32()
ep_pc.DISPLAY_STATE_PATH = state
ep_pc.DISPLAY_USER32 = user32
ep_pc.display_mode = lambda display: user32.cur        # the stream loop's ModeWatch reads the fake monitor


def encoder_command(*a, **k):
    w('ffmpeg start')
    return [sys.executable, fake_ffmpeg, 'noisy']


ep_pc.encoder_command = encoder_command


def send(timeout):
    time.sleep(0.3)                                    # the one adb command takes a moment
    w('stop request')


k = Console()
dm = deadman.Deadman(send=send, active=lambda: True, log=w)
deadman._CURRENT[:] = [dm]                         # what install() does once its console handler is in place
k.handlers.append(dm.on_ctrl)                      # the launcher's handler, installed first; real os._exit
display = ep_pc.DdaOutput(0, name='\\\\.\\DISPLAY1')
if web360 == 'web360':
    a = SimpleNamespace(web360='deovr', web360_display='auto', display=display, display_kernel32=k)
    assert ep_pc.web360_display_switch(a, lambda line: None)

    def browser_step():
        time.sleep(3.0)                            # B5: the browser step made the window 3.0 s long
        w('browser end')
    dm.add_before_exit(browser_step, last=True)    # what Web360Session._hand_browser_to_deadman does


def fire():
    first_frames.wait(30)
    time.sleep(0.5)
    w('fire')
    if event == 'SIGTERM':
        dm.on_signal(15)
    else:
        for h in reversed(k.handlers):             # Windows: the last registered handler first, on its own thread
            if h(int(event)):
                break
    w('handlers returned: deadman did not exit')


threading.Thread(target=fire, daemon=True).start()
args = SimpleNamespace(source='desktop', mbit=40, display=display, keyframe_seconds=1, frames=0, fps=100,
                       host='127.0.0.1', port=srv.getsockname()[1], headtrack=True, opentrack_port=0,
                       blind_seconds=1e9, on_stats=w, on_goggles_log=lambda s: None, on_picture=lambda *a: None,
                       web360='deovr' if web360 == 'web360' else None, gpu_paths=set())
ep_pc._stream_one(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', dict(sent=0, shown=0, sessions=0), [], w)
w('stream returned')
'''


def _run_child(tmp_path, event, web360):
    script, out = tmp_path / 'child.py', tmp_path / 'out.txt'
    script.write_text(CHILD, encoding='utf-8')
    with open(tmp_path / 'child.err', 'wb') as err:
        r = subprocess.run([sys.executable, '-X', 'utf8', str(script), ROOT, str(tmp_path / 'web360-display.json'),
                            str(out), str(event), web360, FAKE_FFMPEG], stdout=subprocess.DEVNULL, stderr=err,
                           timeout=90)
    rows = []
    for ln in (out.read_text(encoding='utf-8').splitlines() if out.exists() else []):
        t, _, text = ln.partition(' ')
        rows.append((float(t), text))
    return r.returncode, rows, (tmp_path / 'child.err').read_text(encoding='utf-8', errors='replace')[-800:]


def _at(rows, text):
    return next((t for t, x in rows if x == text), None)


@pytest.mark.skipif(os.name != 'nt', reason='the fake display backend is user32 (Windows)')
@pytest.mark.parametrize('event', [deadman.CTRL_CLOSE, deadman.CTRL_BREAK])
def test_after_the_stop_request_the_goggles_see_no_connection_and_no_byte(tmp_path, event):
    rc, rows, err = _run_child(tmp_path, event, 'web360')
    texts = [x for _, x in rows]
    assert rc == 130, (rc, texts[-12:], err)
    t_fire, t_stop = _at(rows, 'fire'), _at(rows, 'stop request')
    assert t_fire is not None and t_stop is not None, (texts[-12:], err)
    conns = [(t, x) for t, x in rows if x.startswith('rx conn')]
    late_conn = [x for t, x in conns if t >= t_fire]
    assert late_conn == [], 'new connection to the goggles after dead-man fired: %r' % (late_conn,)
    # after = later in the file (rows written in order under one lock): a byte row with the same %.4f stamp as the
    # request is after it too (1.6.3 F5; `t > t_stop` let such a row pass)
    late_bytes = [x for x in texts[texts.index('stop request') + 1:] if x.startswith('rx bytes')]
    assert late_bytes == [], '%d stream writes reached the goggles after the stop request (first %r)' % (
        len(late_bytes), late_bytes[:2])
    starts = [t for t, x in rows if x == 'ffmpeg start']
    assert len(starts) == 1 and len(conns) == 1, ('the capture was restarted', len(starts), len(conns))
    restart = [x for t, x in rows if t >= t_fire and re.search(r'(?i)restarting the screen capture', x)]
    assert restart == [], restart
    order = [x for _, x in rows if x in ('stop request', 'mode 3840x2160@30', 'browser end')
             or x.startswith('exit after')]
    assert order[:3] == ['stop request', 'mode 3840x2160@30', 'browser end'] and order[3].startswith('exit after'), \
        order
    took = float(re.fullmatch(r'exit after ([\d.]+) s', order[3]).group(1))
    assert took <= deadman.EXIT_DEADLINE_S, order


def test_no_keep_alive_and_no_deploy_step_after_dead_man_fired(monkeypatch):
    touched = []
    ka = deadman.KeepAlive(lambda: touched.append(1), active=lambda: True)
    ka.progress()
    assert ka.tick() and touched == [1]
    dm = deadman.Deadman(send=lambda t: None, active=lambda: True, log=lambda s: None, exit=lambda c: None)
    dm.add_before_exit(lambda: None)               # D6b: a --web360 session (display hold / browser step)
    dm.request('test')                           # the conftest clears the process-wide flag after the test
    assert not ka.tick() and touched == [1], 'a keep-alive went to the goggles after the stop request'

    import deploy_goggles3

    class Exited(Exception):
        pass

    def exit_(code):
        raise Exited(code)
    steps = []
    monkeypatch.setattr(deadman, 'PARK_S', 0.05)
    monkeypatch.setattr(deadman.os, '_exit', exit_)
    monkeypatch.setattr(deploy_goggles3, 'verify_dist', lambda *a, **k: steps.append('verify'))
    with pytest.raises(Exited):
        deploy_goggles3.deploy('adb-never-called')
    assert steps == [], 'a deploy step ran after dead-man fired'


@pytest.mark.skipif(os.name != 'nt', reason='the fake console handler path is the Windows one')
def test_without_web360_the_exit_comes_right_after_the_stop_request(tmp_path):
    """Guard: a run without --web360 keeps the 1.4.0 path: no display or browser step, the exit right after the
    request; stream bytes may go on until the exit as in 1.4.0 (lead 21, D6b), nothing else after the request."""
    rc, rows, err = _run_child(tmp_path, deadman.CTRL_CLOSE, 'plain')
    texts = [x for _, x in rows]
    assert rc == 130, (rc, texts[-12:], err)
    # After = later in the file, not a later stamp: the child writes its rows in order under one lock, and the exit
    # comes within 0.1 ms of the request on a fast PC, so both rows carry the same %.4f stamp (1.6.3 F2, 06.12).
    i_stop = texts.index('stop request')
    after = [x for x in texts[i_stop + 1:] if 'asked the goggles to return' not in x and not x.startswith('rx bytes')]
    assert len(after) == 1 and re.fullmatch(r'exit after 0\.[0-5] s', after[0]), after
    assert not any(x.startswith('mode ') for x in texts), texts
