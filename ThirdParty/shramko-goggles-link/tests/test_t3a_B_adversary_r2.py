"""Adversary tests, review B r2 of lane t3-a-web360 (fix diff 4aa553b..89e6d2e). Run from the worktree's tests/.

Fakes only: no ffmpeg, no mode change, no adb, no goggles. Both fail on 89e6d2e by the path in the docstring.
"""
import os
import sys
from types import SimpleNamespace

import pytest

ROOT = os.environ.get('GGL_WT', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
sys.path.insert(0, os.path.join(ROOT, 'orchestrator'))
import eyepiece_pc as ep_pc  # noqa: E402
import deadman  # noqa: E402
from web360 import display as d  # noqa: E402

D1 = '\\\\.\\DISPLAY1'
MON = ep_pc.DdaOutput(0, name=D1)
THIS_PC = [(1280, 720, 60), (1920, 1080, 60), (3840, 2160, 30)]


class FakeUser32:
    def __init__(self, cur, modes):
        self.cur, self.registry, self.modes = cur, cur, list(modes)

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
            self.cur = self.registry
            return 0
        dm = ref._obj
        self.cur = (dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency)
        return 0


class WindowsConsole:
    """Windows calls the LAST registered handler first; a handler returning nonzero ends the chain."""

    def __init__(self):
        self.handlers = []

    def SetConsoleCtrlHandler(self, handler, add):
        self.handlers.append(handler)
        return 1

    def fire(self, event):
        for h in reversed(self.handlers):
            if h(event):
                return


class Exited(Exception):
    pass


def test_console_close_the_owner_mode_is_back_before_deadman_ends_the_process(monkeypatch, tmp_path):
    """New major N2: on_console starts a daemon thread that sleeps 0.1 s, then restores. The real deadman
    (orchestrator/deadman.py Deadman.request) sends the stop request and then calls os._exit at once
    (immediately when nothing of ours runs on the goggles, else after the adb command): ExitProcess kills
    the restore thread before or during the restore, so the monitor stays at 1920x1080 after a title-bar close."""
    monkeypatch.setattr(ep_pc, 'DISPLAY_STATE_PATH', str(tmp_path / 'web360-display.json'))
    monkeypatch.setattr(ep_pc, '_DISPLAY_STARTUP', [])
    u = FakeUser32((3840, 2160, 30), THIS_PC)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    k = WindowsConsole()
    at_exit = {}

    def exit_(code):
        at_exit['mode'] = u.cur
        raise Exited()

    dm = deadman.Deadman(send=lambda t: None, active=lambda: True, log=lambda s: None, exit=exit_)
    deadman._CURRENT[:] = [dm]          # what install() does once its console handler is in place (B r3 M2)
    k.handlers.append(dm.on_ctrl)                              # installed by the launcher at its start
    a = SimpleNamespace(web360='deovr', web360_display='auto', display=MON, display_kernel32=k)
    assert ep_pc.web360_display_switch(a, lambda line: None)
    assert u.cur[:2] == (1920, 1080)
    with pytest.raises(Exited):
        k.fire(d.CTRL_CLOSE_EVENT)
    assert at_exit['mode'] == (3840, 2160, 30), 'process ended with the monitor at %s' % (at_exit['mode'],)


def test_outside_web360_nvenc_and_amf_never_get_the_unproven_scale_d3d11_chain(monkeypatch):
    """New major N1: the option-name fix (w= -> width=) makes the scale_d3d11 GPU chain startable for NVIDIA and
    AMD. In 1.4.0 its probe always failed ("Option not found") and every NVIDIA/AMD user streamed by the copy
    path. Now any card where the probe opens (rc 0 on 6 frames, no picture check) streams through a chain that
    never ran on goggles (the only measurement: RTX 4090, it fails). A run without --web360 must keep 1.4.0's
    copy path."""
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [False])
    monkeypatch.setattr(ep_pc, '_adapter_names', lambda: [])

    def probe(ffmpeg, source, capture, encoder, fps, display, gpu_path=False):
        return True, ''
    probe.gpu_path_capable = True
    monkeypatch.setattr(ep_pc, 'probe', probe)
    for enc in ('h264_nvenc', 'h264_amf'):
        gpu_paths = set()
        got = next(ep_pc._legacy_pipelines('ffmpeg', 'desktop', MON, want_encoder=enc, want_capture='ddagrab',
                                           log=lambda s: None, gpu_paths=gpu_paths))
        assert got == ('ddagrab', enc)
        assert enc not in gpu_paths, '%s outside --web360 runs the scale_d3d11 chain 1.4.0 never ran' % enc
