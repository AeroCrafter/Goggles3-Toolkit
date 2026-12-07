"""t2-a stage 6: capture backend interface (contract 6). working_pipelines and BetterCapture walk
CaptureBackend.candidates; the Windows backend keeps the 1.3 order and builds the stage 2-4 commands."""
import json

import pytest

import capture_base as cb
import eyepiece_pc as ep_pc
from capture_win import WindowsBackend


class FakeBackend(cb.CaptureBackend):
    name = 'fake'

    def __init__(self):
        self.asked = []

    def candidates(self, analysis):
        for capture in ('first', 'second'):
            ok, err = analysis.probe(capture, 'h264_nvenc', 100, False)
            self.asked.append(capture)
            if not ok:
                analysis.failed.setdefault(capture, err)
                continue
            yield cb.Pipeline(capture, encoder='h264_nvenc')
            return


def test_pipeline_is_frozen_and_json_round_trips():
    p = cb.Pipeline('ddagrab', cb.SCALE_GPU, 'h264_qsv', adapter_luid='0x1', monitor=1, framing='flv')
    assert cb.Pipeline.from_json(p.to_json()) == p
    assert set(json.loads(p.to_json())) == {'capture', 'scale', 'encoder', 'adapter_luid', 'monitor', 'framing'}
    assert p.gpu_path and cb.Pipeline('ddagrab', 'owner:intel').owner_scale == 'intel'
    with pytest.raises(Exception):
        p.capture = 'gdigrab'


def test_first_candidate_failing_its_probe_the_second_streams(monkeypatch):
    err = 'Error opening input: Operation not permitted'

    def probe(ffmpeg, source, capture, encoder, fps, display, gpu_path=False):
        return (capture == 'second'), ('' if capture == 'second' else err)
    monkeypatch.setattr(ep_pc, 'probe', probe)
    monkeypatch.setattr(ep_pc, 'CAPTURES', ['first', 'second'])
    failed = {}
    backend = FakeBackend()
    got = list(ep_pc.working_pipelines('ffmpeg', 'desktop', 0, log=lambda m: None, failed=failed, backend=backend))
    assert got == [('second', 'h264_nvenc')]
    assert backend.asked == ['first', 'second']
    note = ep_pc.fallback_note('second', 'h264_nvenc', failed)
    assert note is None or 'Operation not permitted' in note      # first grabber is CAPTURES[0] here
    assert failed == {'first': err}


def test_fallback_note_names_the_first_error_line_through_the_windows_backend(monkeypatch):
    monkeypatch.setattr(ep_pc, 'CAPTURES', ['ddagrab', 'gdigrab'])
    monkeypatch.setattr(ep_pc, '_adapter_names', lambda: [])
    monkeypatch.setattr(ep_pc, 'ENCODERS', ['h264_nvenc'])

    def probe(ffmpeg, source, capture, encoder, fps, display, gpu_path=False):
        return capture == 'gdigrab', ('' if capture == 'gdigrab' else 'ddagrab dies here | second line')
    monkeypatch.setattr(ep_pc, 'probe', probe)
    failed = {}
    got = list(ep_pc.working_pipelines('ffmpeg', 'desktop', 0, log=lambda m: None, failed=failed,
                                       backend=WindowsBackend()))
    assert got == [('gdigrab', 'h264_nvenc')]
    assert 'ddagrab dies here' in ep_pc.fallback_note('gdigrab', 'h264_nvenc', failed)


def test_better_capture_walks_the_backend(monkeypatch):
    monkeypatch.setattr(ep_pc, 'CAPTURES', ['ddagrab', 'gdigrab'])
    asked = []

    def probe_fn(ffmpeg, source, capture, encoder, fps, display):
        asked.append((capture, encoder))
        return encoder == 'h264_qsv', ''
    bc = ep_pc.BetterCapture('ffmpeg', 'desktop', 0, ['h264_nvenc', 'h264_qsv'], probe_fn=probe_fn,
                             every_s=0.01, backend=WindowsBackend()).start()
    assert bc.ready.wait(5)
    bc.close()
    assert bc.found == ('ddagrab', 'h264_qsv')
    assert asked[:2] == [('ddagrab', 'h264_nvenc'), ('ddagrab', 'h264_qsv')]


def test_windows_command_is_the_stage_2_to_4_command():
    b = WindowsBackend()
    opts = dict(ffmpeg='ffmpeg', source='desktop', fps=100, mbit=30, keyframe_s=1)
    for pipe, kw in ((cb.Pipeline('ddagrab', cb.SCALE_CPU, 'h264_nvenc'), {}),
                     (cb.Pipeline('ddagrab', cb.SCALE_GPU, 'h264_qsv'), dict(gpu_path=True)),
                     (cb.Pipeline('ddagrab', 'owner:intel', 'h264_nvenc', framing='flv'),
                      dict(owner_scale='intel', framing='flv')),
                     (cb.Pipeline('gdigrab', cb.SCALE_CPU, 'libx264'), {})):
        want = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 1, encoder=pipe.encoder,
                                     capture=pipe.capture, **kw)
        assert b.command(pipe, opts) == want
    gpu = b.command(cb.Pipeline('ddagrab', cb.SCALE_GPU, 'h264_qsv'), opts)
    assert '-low_power' in gpu and not any('hwdownload' in a for a in gpu)


def test_darwin_and_linux_keep_their_own_walk(monkeypatch):
    monkeypatch.setattr(ep_pc, 'IS_LINUX', True)
    assert ep_pc._default_backend() is None
    monkeypatch.setattr(ep_pc, 'IS_LINUX', False)
    monkeypatch.setattr(ep_pc, 'IS_MAC', True)
    assert ep_pc._default_backend() is None
    monkeypatch.setattr(ep_pc, 'IS_MAC', False)
    assert isinstance(ep_pc._default_backend(), WindowsBackend)
