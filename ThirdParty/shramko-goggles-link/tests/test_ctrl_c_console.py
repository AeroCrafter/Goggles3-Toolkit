"""t3-d d1.3, lead decision 4 (ADV-19 B1): Ctrl+C still ends a "stream" while the launcher's key thread runs,
proven on a real Windows console: a child Python in its own new console (window hidden) runs the launcher's
KeyReader around a fake stream loop. A helper attached to that console stops it two ways:
  event      GenerateConsoleCtrlEvent (as the live tool run_live.py stops the launcher)
  keystroke  the Ctrl+C keystroke written into the console input (VK 'C' + LEFT_CTRL, char 0x03): the path of a
             person pressing Ctrl+C, the one B1 is about
with and without a key typed first. The child's KeyboardInterrupt path must run within 2 s. The launcher is
imported by the child, never started (RULE 2).

Control (measured 2026-12-04, Windows 10 19045, Python 3.13.3): a thread parked in `msvcrt.getwch` (the design B1
forbids) still gets the `event` through (it bypasses the input buffer), but it swallows the `keystroke` as the
character 0x03 and the main thread never sees Ctrl+C: so only the keystroke form tells the designs apart."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows console only')

HELPER = Path(__file__).resolve().parent / 'console_ctrl_c_helper.py'
CREATE_NEW_CONSOLE, DETACHED_PROCESS = 0x10, 0x8


def _wait_for(path, word, timeout):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if path.is_file():
            for line in path.read_text(encoding='utf-8').splitlines():
                if line.startswith(word):
                    return line
        time.sleep(0.05)
    return None


def _helper(*args):
    return subprocess.run([sys.executable, str(HELPER), *args], creationflags=DETACHED_PROCESS,
                          timeout=20).returncode


def _start_child(out, seconds, env=None):
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0                                   # SW_HIDE: no window on the owner's screen
    return subprocess.Popen([sys.executable, '-X', 'utf8', str(HELPER), 'child', str(out), str(seconds)],
                            creationflags=CREATE_NEW_CONSOLE, startupinfo=si, env=env)


def _stop(child, how):
    sent = time.time()
    rc = _helper('ctrlc', str(child.pid)) if how == 'event' else _helper('key', str(child.pid), '^C')
    assert rc == 0
    return sent


def test_control_a_thread_parked_in_getwch_swallows_the_ctrl_c_keystroke(tmp_path):
    out = tmp_path / 'child.txt'
    child = _start_child(out, 6, dict(os.environ, GGL_TEST_BLOCKING_GETWCH='1'))
    try:
        assert _wait_for(out, 'started', 20)
        time.sleep(0.5)
        sent = _stop(child, 'keystroke')
        line = _wait_for(out, 'interrupt', 3)
        assert line is None or float(line.split()[1]) - sent >= 2.0, line
        assert _wait_for(out, "key '\\x03'", 2)            # it arrived as a character and stopped nothing
    finally:
        child.kill()


@pytest.mark.parametrize('how', ['keystroke', 'event'])
@pytest.mark.parametrize('type_key_first', [False, True])
def test_real_console_ctrl_c_ends_the_stream_with_the_key_thread(tmp_path, type_key_first, how):
    out = tmp_path / 'child.txt'
    child = _start_child(out, 20)
    try:
        started = _wait_for(out, 'started', 20)
        assert started and started.split()[1] == 'True', started      # a console stdin: the key thread runs
        time.sleep(0.3)
        if type_key_first:
            assert _helper('key', str(child.pid), 'x') == 0
            assert _wait_for(out, 'key', 5), out.read_text(encoding='utf-8')
        sent = _stop(child, how)
        line = _wait_for(out, 'interrupt', 5)
        assert line, out.read_text(encoding='utf-8')
        delay = float(line.split()[1]) - sent
        print('ctrl+c %s -> KeyboardInterrupt in %.3f s (key first: %s)' % (how, delay, type_key_first))
        assert delay < 2.0
        child.wait(10)
        text = out.read_text(encoding='utf-8')
        assert 'timeout' not in text and 'thread alive False' in text
    finally:
        if child.poll() is None:
            child.kill()
