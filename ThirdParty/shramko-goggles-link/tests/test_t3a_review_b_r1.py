"""Review B r1 of lane t3-a-web360 (stream pipeline, display mode) and lead 20 after live run 2.

Each test fails on 4aa553b for the reason in its name. Fake user32 / kernel32 / probe only: no mode change, no
ffmpeg, no adb, no goggles. Not confirmed on goggles.
"""
import dataclasses
import os
import sys
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
import eyepiece_pc as ep_pc  # noqa: E402
from web360 import display as d  # noqa: E402

D1 = '\\\\.\\DISPLAY1'
MON = ep_pc.DdaOutput(0, name=D1)
THIS_PC = [(1280, 720, 60), (1920, 1080, 30), (1920, 1080, 60), (2560, 1440, 60), (3840, 2160, 30)]


class FakeUser32:
    def __init__(self, cur, modes, log=None):
        self.cur, self.registry, self.modes, self.log = cur, cur, list(modes), log if log is not None else []

    def EnumDisplaySettingsW(self, name, i, ref):
        m = self.cur if i == d.ENUM_CURRENT else (self.modes[i] if 0 <= i < len(self.modes) else None)
        if m is None:
            return 0
        dm = ref._obj
        dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = m
        dm.dmBitsPerPel = 32
        return 1

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        if ref is None:
            self.log.append('display reset')
            self.cur = self.registry
            return 0
        dm = ref._obj
        self.cur = (dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency)
        return 0


class WindowsConsole:
    """SetConsoleCtrlHandler as Windows runs it: the LAST registered handler is called first."""

    def __init__(self):
        self.handlers = []

    def SetConsoleCtrlHandler(self, handler, add):
        self.handlers.append(handler)
        return 1

    def fire(self, event):
        for h in reversed(self.handlers):
            if h(event):
                return


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(ep_pc, 'DISPLAY_STATE_PATH', str(tmp_path / 'web360-display.json'))
    monkeypatch.setattr(ep_pc, '_DISPLAY_STARTUP', [])


def _args(k):
    return SimpleNamespace(web360='deovr', web360_display='auto', display=MON, display_kernel32=k)


def test_console_close_the_goggles_stop_request_goes_before_the_display_restore(monkeypatch, state):
    log = []
    u = FakeUser32((3840, 2160, 30), THIS_PC, log)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    k = WindowsConsole()
    import deadman      # review B r2 N2: the real deadman; its exit stand-in records instead of ending pytest
    dm = deadman.Deadman(send=lambda t: log.append('goggles stop request'), active=lambda: True,
                         log=lambda s: None, exit=lambda code: log.append('exit'))
    deadman._CURRENT[:] = [dm]          # what install() does once its console handler is in place (B r3 M2)
    k.handlers.append(dm.on_ctrl)                                           # installed by the launcher at its start
    a = _args(k)
    assert ep_pc.web360_display_switch(a, lambda line: None)
    k.fire(d.CTRL_CLOSE_EVENT)
    assert log == ['goggles stop request', 'display reset', 'exit'], log
    assert u.cur == (3840, 2160, 30)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows console control handler (SetConsoleCtrlHandler)')
def test_restore_is_armed_before_the_mode_is_set(monkeypatch, state):
    seen = {}
    u = FakeUser32((3840, 2160, 30), THIS_PC)
    real_set = u.ChangeDisplaySettingsExW

    def watch(name, ref, *rest):
        if ref is not None:
            hold = a.web360_display_hold
            seen['armed'] = hold.active and len(a.display_kernel32.handlers) == 1
        return real_set(name, ref, *rest)
    u.ChangeDisplaySettingsExW = watch
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    a = _args(WindowsConsole())
    assert ep_pc.web360_display_switch(a, lambda line: None)
    assert seen == {'armed': True}


def test_switch_line_says_how_to_get_the_mode_back(monkeypatch, state):
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', FakeUser32((3840, 2160, 30), THIS_PC))
    lines = []
    assert ep_pc.web360_display_switch(_args(WindowsConsole()), lines.append)
    assert 'close the program' in lines[0], lines


def test_59_and_61_hz_count_as_60_in_the_choice():
    m = d.Mode
    assert not d.needs_switch(m(1920, 1080, 59, 32)) and not d.needs_switch(m(1920, 1080, 61, 32))
    assert d.choose(m(3840, 2160, 30, 32), [m(1920, 1080, 59, 32)]) == m(1920, 1080, 59, 32)


# ---- R1 + lead item 1: the chain ladder ----------------------------------------------------------------------

def _probe(monkeypatch, mode):
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: mode['m'])
    seen = []

    def run(cmd, need_size=None):
        seen.append('scale' if 'scale_d3d11' in cmd[cmd.index('-filter_complex') + 1] else 'native')
        return True, ''
    monkeypatch.setattr(ep_pc, '_probe_gpu_cmd', run)
    ep_pc._NATIVE_OK.clear()
    return seen


def test_no_resize_chain_only_inside_a_web360_run(monkeypatch):
    mode = {'m': (1920, 1080, 60)}
    seen = _probe(monkeypatch, mode)
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [False])
    assert not ep_pc.native_chain_on()
    ep_pc.probe_gpu_path('ff', 'h264_nvenc', 100, MON)
    assert seen == []                              # every other user: the 1.4.0 copy path (review B r2 N1)
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [True])
    assert ep_pc.native_chain_on()
    ep_pc.probe_gpu_path('ff', 'h264_nvenc', 100, MON)
    assert seen == ['native']


def test_a_size_change_after_the_no_resize_probe_runs_the_copy_path(monkeypatch):
    mode = {'m': (1920, 1080, 60)}
    seen = _probe(monkeypatch, mode)
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [True])
    assert ep_pc.probe_gpu_path('ff', 'h264_nvenc', 100, MON)[0] and seen == ['native']
    gpu = {'h264_nvenc'}
    assert ep_pc.session_gpu_chain('h264_nvenc', MON, gpu) == (True, True)
    mode['m'] = (3840, 2160, 30)
    gpu_path, native = ep_pc.session_gpu_chain('h264_nvenc', MON, gpu)
    cmd = ep_pc.encoder_command('ff', 'desktop', 60, 20, MON, 1, encoder='h264_nvenc', capture='ddagrab',
                                gpu_path=gpu_path, native=native)
    assert 'scale_d3d11' not in ' '.join(cmd) and 'hwdownload' in ' '.join(cmd)


# ---- R3: the keyframe wait across threads --------------------------------------------------------------------

def test_keyframe_wait_is_set_in_one_step_and_never_reads_none():
    q = ep_pc.FreshQueue(60, 1)
    q.need_idr = True                  # the other thread's first store landed, the time not yet
    assert q.need_restart(10.0) is False
    q.wait_for_key(5.0)
    assert q.need_idr and q.idr_wait_since == 5.0 and q.need_restart(10.0)


# ---- lead decision 4b + item 4 + item 6: rates and the sized cut ----------------------------------------------

@dataclasses.dataclass
class Plan:
    fps: int


def _rate(monkeypatch, hz, web360=True, fps=100, args=None):
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: (1920, 1080, hz))
    args = args or SimpleNamespace(source='desktop', web360='deovr' if web360 else None, plan=Plan(fps))
    lines = []
    return ep_pc.capture_rate(args, 'ddagrab', MON, fps, log=lines.append), args, lines


def test_refresh_capture_only_at_proven_rates(monkeypatch):
    # lane u164-hz: the desktop (no --web360) follows the same rule now (tests/test_u164_hz.py)
    assert _rate(monkeypatch, 60, web360=False)[0] == 60
    for hz, want in ((30, 30), (50, 50), (59, 60), (60, 60), (75, 100), (24, 100), (144, 100)):
        assert _rate(monkeypatch, hz)[0] == want, hz
        # review 34 M2 (lead): the plain desktop lowers only to 50/60; a 30 Hz desktop keeps the requested rate
        assert _rate(monkeypatch, hz, web360=False)[0] == (100 if hz == 30 else want), hz


def test_refresh_line_does_not_promise_no_repeats(monkeypatch):
    lines = _rate(monkeypatch, 60)[2]
    assert lines and 'no repeated' not in lines[0] and 'fewer repeated' in lines[0]


def test_a_lowered_rate_comes_back_when_the_desktop_gets_faster(monkeypatch):
    fps, args, _ = _rate(monkeypatch, 60)
    assert fps == 60 and args.plan.fps == 60
    fps, args, _ = _rate(monkeypatch, 100, fps=fps, args=args)
    assert fps == 100 and args.plan.fps == 100


def test_sized_cut_only_in_web360_at_the_desktop_rate(monkeypatch):
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: (1920, 1080, 60))
    web = SimpleNamespace(web360='deovr')
    assert ep_pc.sized_cut_applies(web, 'ddagrab', MON, 60)
    assert not ep_pc.sized_cut_applies(web, 'ddagrab', MON, 100)       # run R1: capture 100 on 60 Hz
    assert not ep_pc.sized_cut_applies(SimpleNamespace(web360=None), 'ddagrab', MON, 60)
    assert not ep_pc.sized_cut_applies(web, 'gdigrab', MON, 60)
