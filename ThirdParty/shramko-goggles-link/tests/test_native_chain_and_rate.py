"""Stages L0b + L6 (lead chat 20): the no-resize NVIDIA chain and capture at the desktop's refresh rate.

L0b: when the captured screen already is 1920x1080, ddagrab's D3D11 texture goes straight into h264_nvenc
(no scale filter, no hwdownload); it is probed first and falls back to the scale chain with one log line.
L6: with CAPTURE_AT_REFRESH on, a desktop slower than the requested rate is captured at its own rate, and
the plan's fps follows, so the autotune judges the rate that really runs. Not confirmed on goggles.
"""
import dataclasses
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
import eyepiece_pc as ep_pc  # noqa: E402
from capture_win import WindowsBackend  # noqa: E402

MON = ep_pc.DdaOutput(0, name='\\\\.\\DISPLAY1')


@pytest.fixture(autouse=True)
def _web360_run(monkeypatch):
    """Lead 20: both stages apply only inside a --web360 run (the other way: test_t3a_review_b_r1.py)."""
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [True])


def _graph(cmd):
    return cmd[cmd.index('-filter_complex') + 1]


def _cmd(encoder='h264_nvenc', **kw):
    return ep_pc.encoder_command('ffmpeg', 'desktop', 60, 20, MON, 1, encoder=encoder, capture='ddagrab',
                                 gpu_path=True, **kw)


def _mode(monkeypatch, mode):
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: mode)


# --- L0b: the command ---------------------------------------------------------------------------------

def test_equal_size_command_has_no_scale_and_no_download():
    g = _graph(_cmd(native=True))
    assert g == 'ddagrab=output_idx=0:framerate=60:draw_mouse=1,null[v]', g
    cmd = _cmd(native=True)
    assert cmd[cmd.index('-c:v') + 1] == 'h264_nvenc'


def test_equal_size_flv_keeps_the_capture_stamp_before_the_encoder():
    g = _graph(_cmd(native=True, framing='flv', stamp_epoch=7))
    assert g.startswith('ddagrab=output_idx=0:framerate=60:draw_mouse=1,setpts=(RTCTIME-7000000)'), g
    assert g.endswith(',null[v]') and 'hwdownload' not in g and 'scale' not in g, g


def test_different_size_command_keeps_the_gpu_scale():
    g = _graph(_cmd(native=False))
    assert 'scale_d3d11=width=1920:height=1080:format=nv12' in g, g


def test_amd_and_intel_never_get_the_no_resize_chain():
    assert 'scale_d3d11=' in _graph(_cmd('h264_amf', native=True))
    assert 'vpp_qsv=' in _graph(_cmd('h264_qsv', native=True))


def test_no_resize_only_on_the_gpu_path():
    g = _graph(ep_pc.encoder_command('ffmpeg', 'desktop', 60, 20, MON, 1, encoder='h264_nvenc',
                                     capture='ddagrab', native=True))
    assert 'hwdownload,format=bgra' in g, g


def test_native_fits_needs_the_stream_size_the_encoder_and_the_switch(monkeypatch):
    _mode(monkeypatch, (1920, 1080, 60))
    assert ep_pc.native_fits('h264_nvenc', MON)
    assert not ep_pc.native_fits('h264_amf', MON)
    monkeypatch.setattr(ep_pc, 'NATIVE_GPU_CHAIN', False)
    assert not ep_pc.native_fits('h264_nvenc', MON)
    monkeypatch.setattr(ep_pc, 'NATIVE_GPU_CHAIN', True)
    _mode(monkeypatch, (3840, 2160, 30))
    assert not ep_pc.native_fits('h264_nvenc', MON)
    _mode(monkeypatch, None)
    assert not ep_pc.native_fits('h264_nvenc', MON)


def test_display_mode_without_a_monitor_name_is_unknown():
    assert ep_pc.display_mode(0) is None
    assert ep_pc.display_mode(ep_pc.DdaOutput(0)) is None


# --- L0b: the probe order and the fallback --------------------------------------------------------------

def _fake_probe(monkeypatch, native_ok, scale_ok=True):
    seen = []

    def run(cmd, need_size=None):
        native = _graph(cmd).endswith(',null[v]')
        seen.append('native' if native else 'scale')
        if native:
            assert need_size == (1920, 1080)
            return (True, '') if native_ok else (False, 'Could not create the texture')
        return (True, '') if scale_ok else (False, 'scale_d3d11 failed')
    monkeypatch.setattr(ep_pc, '_probe_gpu_cmd', run)
    ep_pc._NATIVE_OK.clear()
    return seen


def test_equal_size_probes_no_resize_first_and_stops_there(monkeypatch):
    _mode(monkeypatch, (1920, 1080, 60))
    seen = _fake_probe(monkeypatch, native_ok=True)
    ok, note = ep_pc.probe_gpu_path('ff', 'h264_nvenc', 100, MON)
    assert ok and seen == ['native'] and 'no resize' in note
    assert ep_pc.native_fits('h264_nvenc', MON, probed=True)


def test_no_resize_failing_falls_back_to_the_scale_chain_with_a_note(monkeypatch):
    monkeypatch.setattr(ep_pc, 'D3D11_SCALE_CHAIN', True)   # the switch's code path (off in the product, N1)
    _mode(monkeypatch, (1920, 1080, 60))
    seen = _fake_probe(monkeypatch, native_ok=False)
    ok, note = ep_pc.probe_gpu_path('ff', 'h264_nvenc', 100, MON)
    assert ok and seen == ['native', 'scale']
    assert 'no-resize chain failed (Could not create the texture)' in note
    assert not ep_pc.native_fits('h264_nvenc', MON, probed=True)


def test_both_failing_names_both_and_the_copy_path_follows(monkeypatch):
    monkeypatch.setattr(ep_pc, 'D3D11_SCALE_CHAIN', True)   # the switch's code path (off in the product, N1)
    _mode(monkeypatch, (1920, 1080, 60))
    _fake_probe(monkeypatch, native_ok=False, scale_ok=False)
    ok, why = ep_pc.probe_gpu_path('ff', 'h264_nvenc', 100, MON)
    assert not ok and 'no-resize chain failed' in why and 'scale_d3d11 failed' in why


def test_different_size_never_probes_no_resize(monkeypatch):
    monkeypatch.setattr(ep_pc, 'D3D11_SCALE_CHAIN', True)   # the switch's code path (off in the product, N1)
    _mode(monkeypatch, (3840, 2160, 30))
    seen = _fake_probe(monkeypatch, native_ok=True)
    ok, note = ep_pc.probe_gpu_path('ff', 'h264_nvenc', 100, MON)
    assert ok and seen == ['scale'] and note == ''


def test_ladder_logs_the_no_resize_note_in_one_line(monkeypatch):
    class A:
        want_encoder, want_capture, source, check_adapters = None, None, 'desktop', False
        encoders, captures, gpu_encoders, gpu_capable, try_gpu = ['h264_nvenc'], ['ddagrab'], ('h264_nvenc',), True, True
        software_fps, display, failed = 50, MON, None
        lines = []

        def log(self, m):
            self.lines.append(m)

        def probe(self, capture, encoder, fps, gpu):
            return (True, 'no-resize chain failed (x); scaling on the GPU instead') if gpu else (True, '')
    a = A()
    p = next(iter(WindowsBackend().candidates(a)))
    assert p.gpu_path and len(a.lines) == 1
    assert a.lines[0].endswith("(no copy): ok (no-resize chain failed (x); scaling on the GPU instead)"), a.lines


# --- L6: the capture rate --------------------------------------------------------------------------------

@dataclasses.dataclass
class Plan:
    fps: int
    mbit: float = 20.0
    policy: object = None


class Args:
    source = 'desktop'
    web360 = 'deovr'

    def __init__(self, plan=None):
        self.plan = plan


def test_rate_switch_off_keeps_100(monkeypatch):
    monkeypatch.setattr(ep_pc, 'CAPTURE_AT_REFRESH', False)
    _mode(monkeypatch, (1920, 1080, 60))
    assert ep_pc.capture_rate(Args(Plan(100)), 'ddagrab', MON, 100, log=lambda m: None) == 100


def test_rate_switch_on_follows_the_display_mode(monkeypatch):
    monkeypatch.setattr(ep_pc, 'CAPTURE_AT_REFRESH', True)
    lines = []
    for mode, want in (((1920, 1080, 60), 60), ((3840, 2160, 30), 30), ((2560, 1440, 144), 100),
                       ((1920, 1080, 100), 100), ((1920, 1080, 0), 100), (None, 100)):
        _mode(monkeypatch, mode)
        args = Args(Plan(100))
        assert ep_pc.capture_rate(args, 'ddagrab', MON, 100, log=lines.append) == want, mode
        assert args.plan.fps == want, 'the plan (and its step policy) must judge the rate that runs'
    assert lines == ["capture at the desktop's 60 Hz instead of 100 fps (fewer repeated pictures)",
                     "capture at the desktop's 30 Hz instead of 100 fps (fewer repeated pictures)"]


def test_rate_only_for_ddagrab_and_never_raised(monkeypatch):
    monkeypatch.setattr(ep_pc, 'CAPTURE_AT_REFRESH', True)
    _mode(monkeypatch, (1920, 1080, 60))
    assert ep_pc.capture_rate(Args(), 'gdigrab', MON, 100, log=lambda m: None) == 100
    assert ep_pc.capture_rate(Args(), 'ddagrab', MON, 50, log=lambda m: None) == 50
    test = Args()
    test.source = 'test'
    assert ep_pc.capture_rate(test, 'ddagrab', MON, 100, log=lambda m: None) == 100


def test_step_up_above_the_refresh_comes_back_down(monkeypatch):
    monkeypatch.setattr(ep_pc, 'CAPTURE_AT_REFRESH', True)
    _mode(monkeypatch, (1920, 1080, 60))
    args = Args(Plan(50))
    args.mbit, args.keyframe_seconds = 20.0, 1
    fps = ep_pc.apply_plan(args, Plan(100), 50)
    assert ep_pc.capture_rate(args, 'ddagrab', MON, fps, log=lambda m: None) == 60
    assert args.plan.fps == 60


def test_fresh_queue_and_gop_follow_the_new_rate():
    q = ep_pc.FreshQueue(60, 1)
    assert abs(q.period - 1 / 60) < 1e-9
    cmd = ep_pc.encoder_command('ffmpeg', 'desktop', 60, 20, MON, 1, encoder='h264_nvenc', capture='ddagrab')
    assert cmd[cmd.index('-g') + 1] == '60'
