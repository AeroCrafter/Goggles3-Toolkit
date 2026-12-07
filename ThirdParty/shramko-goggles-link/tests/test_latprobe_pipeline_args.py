"""t2-c stage 2w: latprobe measures the pipeline as the product builds it.

The command for each key set equals eyepiece_pc.encoder_command with the same arguments (G9 needs no
scratch wrapper), the CLI keys --gpu-path/--owner-scale/--framing reach it, and a run dir written by the
sender (RunDirWriter, an flv run: wire pts = capture time, not the send time) is analysed.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'latprobe'))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))

import capture_base  # noqa: E402
import eyepiece_pc  # noqa: E402
import latprobe  # noqa: E402
from analyze import analyze_run  # noqa: E402

KEYS = [
    dict(),
    dict(gpu_path=True),
    dict(owner_scale='intel'),
    dict(owner_scale='nvidia', encoder='h264_nvenc'),
    dict(framing='flv', stamp_epoch=1700000000),
    dict(gpu_path=True, framing='flv', stamp_epoch=1700000000),
    dict(encoder='libx264', owner_scale='intel', framing='flv', stamp_epoch=5),
]


def reference(**kw):
    kw = dict(kw)
    encoder = kw.pop('encoder', 'h264_nvenc')
    return eyepiece_pc.encoder_command('ff', 'desktop', 100, 40.0, 0, 1.0, encoder=encoder, capture='ddagrab', **kw)


@pytest.mark.parametrize('kw', KEYS)
def test_arguments_equal_encoder_command(kw):
    got = latprobe.product_pipeline('ff', **kw)
    assert got == reference(**kw)


def test_keys_change_the_command():
    base = latprobe.product_pipeline('ff')
    assert latprobe.product_pipeline('ff', gpu_path=True) != base
    assert latprobe.product_pipeline('ff', framing='flv', stamp_epoch=1) != base
    assert 'flv' in latprobe.product_pipeline('ff', framing='flv', stamp_epoch=1)


@pytest.mark.parametrize('scale,enc,framing', [
    (capture_base.SCALE_CPU, 'h264_nvenc', 'annexb'),
    (capture_base.SCALE_GPU, 'h264_nvenc', 'flv'),
    (capture_base.SCALE_OWNER + 'intel', 'h264_nvenc', 'annexb'),
])
def test_contract6_pipeline_object(scale, enc, framing):
    pl = capture_base.Pipeline(capture='ddagrab', scale=scale, encoder=enc, monitor=2, framing=framing)
    got = latprobe.product_pipeline('ff', stamp_epoch=7, pipeline=pl)
    want = eyepiece_pc.encoder_command('ff', 'desktop', 100, 40.0, 2, 1.0, encoder=enc, capture='ddagrab',
                                       gpu_path=pl.gpu_path, owner_scale=pl.owner_scale, framing=framing,
                                       stamp_epoch=7)
    assert got == want


@pytest.mark.parametrize('argv,kw', [
    ([], dict()),
    (['--gpu-path'], dict(gpu_path=True)),
    (['--owner-scale', 'intel'], dict(owner_scale='intel')),
    (['--framing', 'flv'], dict(framing='flv')),
    (['--gpu-path', '--framing', 'flv'], dict(gpu_path=True, framing='flv')),
])
def test_cli_keys_reach_the_command(monkeypatch, argv, kw):
    seen = {}

    def fake_measure(pipe, seconds, target, **k):
        seen.update(cmd=pipe, **k)
        return {'A': {'p50': 1.0, 'p95': 2.0, 'p99': 3.0}, 'send_fps': 100.0, 'repeats': 0, 'skips': 0}

    monkeypatch.setattr(latprobe, 'measure', fake_measure)
    monkeypatch.setattr(eyepiece_pc, 'find_ffmpeg', lambda x: 'ff')
    assert latprobe.main(argv) == 0
    epoch = seen['stamp_epoch']
    assert (epoch != 0) == (kw.get('framing') == 'flv')
    assert seen['framing'] == kw.get('framing', 'annexb')
    assert seen['cmd'] == reference(stamp_epoch=epoch, **kw)


def test_flv_sender_run_dir_is_analysed(tmp_path):
    """The sender writes sends/pongs/frames only; an flv run has wire pts (capture time) != send time."""
    off = 123_456_789
    w = eyepiece_pc.RunDirWriter(tmp_path, dict(latprobe=1))
    for k in range(40):
        t_pc = 1_000_000 + k * 50_000
        w.pong(t_pc, t_pc + 500 + off, t_pc + 1000)
    for k in range(100):
        t_send = 2_000_000 + k * 10_000
        wire = t_send - 30_000                         # capture time, 30 ms before the send
        w.sent(wire, t_send, 5000, k == 0)
        w.frame(dict(pts=wire, t_recv=t_send + off + 400, t_shown=t_send + off + 3400, decode_us=2500,
                     convert_us=0, queue_depth=1, dropped=0), t_send + 1000)
    w.close()
    res, text = analyze_run(tmp_path)
    assert res['sent'] == 100 and res['reported'] == 100 and res['A']['n'] == 0
    assert abs(res['C']['p95'] - 3.0) <= 0.1
    assert abs(res['B']['p95'] - 0.4) <= 0.2
    assert 'send fps' in text
