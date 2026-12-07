"""Adversary tests, review r1 of lane t3-a-web360 part B (stream pipeline, display mode), head 4aa553b.

Each test FAILS on 4aa553b because of the path in its docstring and passes once that path is closed.
Fake user32 / kernel32 and a fake probe only: no real mode change, no ffmpeg start, no adb, no goggles.
Run: venv313 python -X utf8 -m pytest -q C:/dev/ggl-wt/review-20/test_t3a_B_adversary_r1.py
(worktree from env GGL_WT, default C:/dev/ggl-wt/t3-a).
"""
import os
import sys
import threading
from types import SimpleNamespace

import pytest

ROOT = os.environ.get('GGL_WT', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for sub in ('eyepiece-pc', 'orchestrator'):
    p = os.path.join(ROOT, sub)
    if p not in sys.path:
        sys.path.insert(0, p)

import eyepiece_pc as ep_pc  # noqa: E402
from web360 import display as d  # noqa: E402

D1 = '\\\\.\\DISPLAY1'
MON = ep_pc.DdaOutput(0, name=D1)
THIS_PC = [(1280, 720, 60), (1920, 1080, 30), (1920, 1080, 60), (2560, 1440, 60), (3840, 2160, 30)]


class FakeUser32:
    def __init__(self, cur, modes):
        self.cur, self.registry, self.modes = cur, cur, list(modes)
        self.calls = []
        self.block = None          # threading.Event: a registry reset waits on it (a slow monitor resync)
        self.raise_after_set = None

    def EnumDisplaySettingsW(self, name, i, ref):
        if name != D1:
            return 0
        if i == d.ENUM_CURRENT:
            m = self.cur
        elif i < len(self.modes):
            m = self.modes[i]
        else:
            return 0
        dm = ref._obj
        dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = m
        dm.dmBitsPerPel = 32
        return 1

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        if ref is None:
            self.calls.append('registry')
            if self.block is not None:
                self.block.wait(10)
            self.cur = self.registry
            return 0
        dm = ref._obj
        self.cur = (dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency)
        self.calls.append(self.cur)
        if self.raise_after_set is not None:
            e, self.raise_after_set = self.raise_after_set, None
            raise e
        return 0


class FakeKernel32:
    def __init__(self):
        self.handlers = []

    def SetConsoleCtrlHandler(self, handler, add):
        self.handlers.append(handler)
        return 1


@pytest.fixture
def state(tmp_path, monkeypatch):
    path = str(tmp_path / 'web360-display.json')
    monkeypatch.setattr(ep_pc, 'DISPLAY_STATE_PATH', path)
    monkeypatch.setattr(ep_pc, '_DISPLAY_STARTUP', [])
    return path


def _args():
    return SimpleNamespace(web360='deovr', web360_display='auto', display=ep_pc.DdaOutput(0, name=D1),
                           display_kernel32=FakeKernel32())


# ---- Review / chain ladder -----------------------------------------------------------------------------------

def test_after_the_no_resize_probe_a_mode_change_never_runs_an_unprobed_scale_chain(monkeypatch):
    """Path: desktop 1920x1080 on NVIDIA -> probe_gpu_path probes ONLY the no-resize chain (ok, returns early,
    scale chain never probed) -> the ladder puts h264_nvenc into args.gpu_paths -> the mode changes (a game,
    the owner, ModeWatch under --web360, a reconnect at another size) -> session.command() builds
    gpu_path=True, native=native_fits(...)=False -> the scale_d3d11 chain, which L0 measured FAILING on this
    RTX 4090 ("Could not create the texture (80070057)"). No in-session fallback to the copy path:
    3 quick fails, then the next encoder (1.4.0 used the NVENC copy path here)."""
    mode = {'m': (1920, 1080, 60)}
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: mode['m'])
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [True])   # fix B2: the no-resize chain exists only in --web360
    probed = []

    def fake_probe(cmd, need_size=None):
        g = cmd[cmd.index('-filter_complex') + 1]
        probed.append('scale' if 'scale_d3d11' in g else 'native')
        return True, ''
    monkeypatch.setattr(ep_pc, '_probe_gpu_cmd', fake_probe)
    ep_pc._NATIVE_OK.clear()
    ok, _note = ep_pc.probe_gpu_path('ff', 'h264_nvenc', 100, MON)
    assert ok                                   # -> gpu_paths.add('h264_nvenc') in the ladder
    mode['m'] = (3840, 2160, 30)                # the mode changes during the program
    gpu_path, native = ep_pc.session_gpu_chain('h264_nvenc', MON, {'h264_nvenc'})   # what session.command() asks
    cmd = ep_pc.encoder_command('ff', 'desktop', 100, 20, MON, 1, encoder='h264_nvenc', capture='ddagrab',
                                gpu_path=gpu_path, native=native)
    g = cmd[cmd.index('-filter_complex') + 1]
    assert 'scale_d3d11' not in g or 'scale' in probed, (
        'session runs the scale_d3d11 chain that was never probed (probed: %s)' % probed)


# ---- Device safety: stop paths -------------------------------------------------------------------------------

@pytest.mark.skipif(sys.platform != 'win32', reason='Windows console control handler (SetConsoleCtrlHandler)')
def test_console_close_display_handler_does_not_hold_the_goggles_stop_request(monkeypatch, state):
    """Path: the launcher installs deadman's console handler first (shramko_goggles_link.py:1271); the switch
    registers DisplayHold's handler later (display.py _belts). Windows calls console handlers last-registered
    first, so on a console close the display restore (registry reset + reads, maybe a second set) runs BEFORE
    deadman.request_stop, inside the same ~5 s Windows allows; deadman's own 3 s budget starts only when its
    handler is called. A slow monitor resync (HDMI TV: seconds) eats the window in which the goggles are told
    to stop; they then stop only by the watchdog's no-client timeout. Here the reset blocks; the handler must
    return at once (restore on its own thread, or after the goggles' request)."""
    u = FakeUser32((3840, 2160, 30), THIS_PC)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    a = _args()
    import deadman      # fix B2: the launcher's deadman exists in the process (the restore is its step)
    deadman._CURRENT[:] = [deadman.Deadman(send=lambda t: None, active=lambda: True, log=lambda s: None,
                                           exit=lambda code: None)]     # as install() makes it current (B r3 M2)
    assert ep_pc.web360_display_switch(a, lambda line: None)
    handler = a.display_kernel32.handlers[0]
    u.block = threading.Event()
    done = threading.Event()
    t = threading.Thread(target=lambda: (handler(d.CTRL_CLOSE_EVENT), done.set()), daemon=True)
    t.start()
    returned = done.wait(0.5)
    u.block.set()
    t.join(5)
    assert returned, 'the console-close handler held the next handler (deadman) for the whole display restore'


def test_ctrl_c_during_the_switch_still_puts_the_mode_back(monkeypatch, state):
    """Path: DisplayHold.apply: state file written, backend.set() switches the monitor (ChangeDisplaySettingsExW
    takes the monitor's resync time; a user who sees the screen go black presses Ctrl+C) -> KeyboardInterrupt
    is raised right after set() returns, before `self.active = True` -> run()'s finally -> web360_stop ->
    hold.restore() returns at once (`not self.active`), atexit the same: the monitor stays at 1920x1080 60 Hz
    until the next stream start (state file). Same path for any exception from current() after set()."""
    u = FakeUser32((3840, 2160, 30), THIS_PC)
    u.raise_after_set = KeyboardInterrupt()
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    a = _args()
    with pytest.raises(KeyboardInterrupt):
        ep_pc.web360_display_switch(a, lambda line: None)
    assert u.cur == (1920, 1080, 60)            # the switch happened
    ep_pc.web360_stop(a)                        # the finally of run()/main()/the launcher
    assert u.cur == (3840, 2160, 30), 'Ctrl+C during the switch leaves the monitor at %r' % (u.cur,)


# ---- Owner's PC: the choice ----------------------------------------------------------------------------------

def test_a_59_hz_desktop_is_not_switched_to_60(monkeypatch, state):
    """Path: Windows reports 59.94 Hz modes as 59 (TVs, many laptop panels). needs_switch() compares hz < 60,
    so a 1920x1080 59 Hz desktop counts as 'slow' and is switched to 1920x1080 60 Hz: a resync (black screen)
    for no gain at the start and again at the end; with only 59/50 Hz offered the user gets the line 'offers
    no ... mode at 60 Hz' every session. RULE: 59 Hz counts as 60."""
    u = FakeUser32((1920, 1080, 59), [(1920, 1080, 50), (1920, 1080, 59), (1920, 1080, 60)])
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    assert not ep_pc.web360_display_switch(_args(), lines.append)
    assert u.calls == [] and not lines, (u.calls, lines)
