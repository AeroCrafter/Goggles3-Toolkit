"""Review r3 of lane t3-a-web360 part B (device-safety adversary), head 3a9e93f; copied by lead 21's minors stage
from `C:/dev/ggl-wt/review-20/test_t3a_B_adversary_r3.py` (ROOT is this worktree; the Deadman is made current as
deadman.install() does after its console handler is in place, review B r3 M2).

M1: the display restore is handed to deadman only for a close / log-off / shutdown event (web360/display.py
on_console). Ctrl+Break (and SIGBREAK / SIGTERM through deadman.on_signal) also end the process through
deadman.request -> os._exit, with an empty before-exit list: the monitor stays at the stream's mode until the
next start reads the state file. The goggles' stop request is not affected (it goes first in every case).
"""
import os
import sys
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _sub in ('orchestrator', 'eyepiece-pc'):
    _p = os.path.join(ROOT, _sub)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import deadman  # noqa: E402
import eyepiece_pc as ep_pc  # noqa: E402
from web360 import display as d  # noqa: E402

OWNER = (3840, 2160, 30)
MODES = [(1280, 720, 60), (1920, 1080, 60), (3840, 2160, 30)]


class User32:
    def __init__(self):
        self.cur = self.registry = OWNER

    def EnumDisplaySettingsW(self, name, i, ref):
        m = self.cur if i == d.ENUM_CURRENT else (MODES[i] if 0 <= i < len(MODES) else None)
        if m is None:
            return 0
        dm = ref._obj
        dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = m
        dm.dmBitsPerPel = 32
        return 1

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        o = ref._obj if ref is not None else None
        self.cur = self.registry if o is None else (o.dmPelsWidth, o.dmPelsHeight, o.dmDisplayFrequency)
        return 0


class Console:
    def __init__(self):
        self.handlers = []

    def SetConsoleCtrlHandler(self, handler, add):
        self.handlers.append(handler)
        return 1

    def fire(self, event):
        for h in reversed(self.handlers):          # Windows: the last registered handler first
            if h(event):
                return


class Exited(Exception):
    pass


@pytest.mark.parametrize('event', [deadman.CTRL_BREAK])
def test_ctrl_break_ends_by_deadman_with_the_owner_mode_back(monkeypatch, tmp_path, event):
    deadman._CURRENT[:] = []
    monkeypatch.setattr(ep_pc, 'DISPLAY_STATE_PATH', str(tmp_path / 'web360-display.json'))
    monkeypatch.setattr(ep_pc, '_DISPLAY_STARTUP', [], raising=False)
    u = User32()
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    order = []

    def exit_(code):
        order.append(('exit', u.cur))
        raise Exited()
    dm = deadman.Deadman(send=lambda t: order.append('stop request'), active=lambda: True,
                         log=lambda s: None, exit=exit_)
    deadman._CURRENT[:] = [dm]                     # what install() does once its console handler is in place
    k = Console()
    k.handlers.append(dm.on_ctrl)                  # the launcher installs deadman first
    a = SimpleNamespace(web360='deovr', web360_display='auto', display=ep_pc.DdaOutput(0, name='\\\\.\\DISPLAY1'),
                        display_kernel32=k)
    assert ep_pc.web360_display_switch(a, lambda line: None)
    assert u.cur[:2] == (1920, 1080)
    with pytest.raises(Exited):
        k.fire(event)
    assert order[0] == 'stop request'
    assert order[-1] == ('exit', OWNER), 'deadman ended the process with the monitor at %s' % (order[-1][1],)
