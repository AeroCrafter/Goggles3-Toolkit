"""Train GUI adversary r2 (lead 25): console events in a console the windowed build allocated.

Stage 4 made the build windowed (console=False); every console-path run (`--cli`, a dropped video, any option)
gets its console from cli_console() -> AllocConsole after Python started, then deadman.install(). These tests start
pythonw.exe (a GUI start like the windowed build) on a short child script with the REAL cli_console() and the REAL
deadman.install(), the stop request a fake: no launcher run, no window (the console is hidden), no USB, no adb.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import shramko_goggles_link as sl
from test_gui_launcher_hook import console  # noqa: F401 - the fixture

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = pytest.mark.skipif(sys.platform != 'win32', reason='Windows console events')

CHILD = r'''
import ctypes, json, os, sys, threading, time
threading.Timer(20, os._exit, (99,)).start()
res, event, out = sys.argv[1], int(sys.argv[2]), {}
def dump():
    with open(res, 'w', encoding='utf-8') as f:
        json.dump(out, f)
import shramko_goggles_link as sl
import deadman
out['console'] = sl.cli_console()
def request_stop(adb, timeout):
    out['deadman'] = 'request'
    dump()
    return True
deadman.install(object(), active=lambda: True, log=lambda *a, **k: None, request_stop=request_stop,
                keep_alive=lambda adb: None)
dump()
try:
    ctypes.windll.kernel32.GenerateConsoleCtrlEvent(event, 0)   # the person presses Ctrl+C / Ctrl+Break there
    time.sleep(8)
    out['event'] = 'nothing'
except KeyboardInterrupt:
    out['event'] = 'KeyboardInterrupt'
dump()
os._exit(0)
'''


def windowed_start(tmp_path, event):
    """pythonw.exe with a hidden console and no stdio (as the onefile bootloader passes a GUI parent's).
    Returns (exit code, what the child wrote)."""
    pyw = Path(getattr(sys, '_base_executable', sys.executable)).with_name('pythonw.exe')
    if not pyw.exists():
        pytest.skip('no pythonw.exe next to %s' % pyw.parent)
    script, res = tmp_path / 'child.py', tmp_path / 'res.json'
    script.write_text(CHILD, encoding='utf-8')
    si = subprocess.STARTUPINFO()
    si.dwFlags = subprocess.STARTF_USESTDHANDLES | subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    path = [str(ROOT), str(ROOT / 'orchestrator')] + [p for p in sys.path if p]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(path))
    rc = subprocess.Popen([str(pyw), '-X', 'utf8', str(script), str(res), str(event)], startupinfo=si, env=env,
                          cwd=str(tmp_path)).wait(timeout=60)
    out = json.loads(res.read_text(encoding='utf-8')) if res.exists() else {}
    assert out.get('console') == 'allocated', out
    return rc, out


@WINDOWS
def test_ctrl_break_in_the_console_of_a_windowed_start_reaches_the_dead_man(tmp_path):
    rc, out = windowed_start(tmp_path, 1)                               # CTRL_BREAK_EVENT
    assert (rc, out.get('deadman')) == (130, 'request'), (hex(rc & 0xFFFFFFFF), out)   # deadman.EXIT_CODE


@WINDOWS
def test_ctrl_c_in_the_console_of_a_windowed_start_is_a_keyboardinterrupt(tmp_path):
    """r2 fix-1. Before it, measured 04.12: the process ended at once with 0xC000013A (STATUS_CONTROL_C_EXIT), no
    KeyboardInterrupt, so no checked stop, while READY_STOP says 'close it or press Ctrl+C to stop'."""
    rc, out = windowed_start(tmp_path, 0)                               # CTRL_C_EVENT
    assert (rc, out.get('event')) == (0, 'KeyboardInterrupt'), (hex(rc & 0xFFFFFFFF), out)
    assert 'deadman' not in out             # Ctrl+C stays the checked-stop path, not the dead man's request


@WINDOWS
def test_cli_console_hands_ctrl_c_to_pythons_handler_and_nothing_else(console, monkeypatch):  # noqa: F811
    import signal
    k = console()
    raised = []
    monkeypatch.setattr(signal, 'raise_signal', raised.append)
    assert sl.cli_console() == 'allocated'
    assert k.calls[:3] == ['GetConsoleWindow', 'AllocConsole', ('SetConsoleCtrlHandler', None, False)]
    added = [c[1] for c in k.calls[3:] if c[0] == 'SetConsoleCtrlHandler' and c[2] is True]
    assert len(added) == 1
    on_ctrl = added[0]
    assert on_ctrl(0) and raised == [signal.SIGINT]                     # Ctrl+C: Python's KeyboardInterrupt
    for event in (1, 2, 5, 6):                                          # Break, close, log-off, shutdown
        assert not on_ctrl(event)                                       # -> the dead man's handler, as before
    assert raised == [signal.SIGINT]
    monkeypatch.setattr(signal, 'getsignal', lambda s: signal.SIG_IGN)
    assert on_ctrl(0) and raised == [signal.SIGINT]                     # ignored stays ignored, process lives


def test_a_console_that_was_there_gets_no_extra_handler(console):  # noqa: F811
    k = console(window=0x1234, streams=(sys.stdin, sys.stdout, sys.stderr))
    assert sl.cli_console() == 'had' and k.calls == ['GetConsoleWindow']
