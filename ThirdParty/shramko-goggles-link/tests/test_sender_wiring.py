"""Lane t2-w-wiring stage W1: the sender calls the autotune of t2-b (requests 1-4 of
review-t2/wave-bb-cb-result.md) and the self-test checks the fps the sender chose (gate G2).

Monitors come from the fake DXGI fixtures (tests/fixtures/adapters); no real screen, ffmpeg or goggles."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import autotune
import eyepiece_pc as e
import selftest

FIX = Path(__file__).parent / 'fixtures' / 'adapters'


class FakeDxgi:
    def __init__(self, raw):
        self.raw = raw

    def adapters(self):
        return self.raw


class NoNvml:
    def nvmlInit_v2(self):
        return 1


def _raw(name='issue4'):
    return json.loads((FIX / (name + '.json')).read_text(encoding='utf-8'))['dxgi']


def _analysis(raw=None, name='issue4'):
    return autotune.analyse(platform='windows', dxgi=FakeDxgi(raw if raw is not None else _raw(name)),
                            nvml=NoNvml())


def _second_adapter_raw():
    """issue4 with the 5120x1440 moved to an Intel adapter listed first: monitor 1 = adapter 1, output 0."""
    raw = _raw()
    second = raw[0]['outputs'].pop(1)
    raw.insert(0, {'name': 'Intel(R) UHD Graphics', 'vendor_id': 0x8086, 'luid': [0, 1], 'dedicated_bytes': 0,
                   'flags': 0, 'outputs': [dict(second, primary=True)]})
    raw[1]['outputs'][0]['primary'] = False
    return raw


def _args(**k):
    base = dict(monitor=None, display=0, source='desktop')
    base.update(k)
    return SimpleNamespace(**base)


# ---- request 1: --monitor through autotune.resolve_monitor ----------------------------------------------

def test_unknown_monitor_lists_the_monitors_and_exits_2():
    a = _analysis()
    logs = []
    with pytest.raises(SystemExit) as ex:
        e.resolve_monitor(_args(monitor='HDMI-9'), logs.append, analyse=lambda: a)
    assert ex.value.code == 2
    text = '\n'.join(logs)
    assert 'HDMI-9' in text and 'Monitors:' in text and '1920x1080' in text, logs


def test_unknown_monitor_starts_nothing(monkeypatch):
    a = _analysis()
    started = []
    monkeypatch.setattr(autotune, 'analyse', lambda **k: a)
    monkeypatch.setattr(e, 'find_ffmpeg', lambda *x: 'ffmpeg')
    monkeypatch.setattr(e, 'working_pipelines', lambda *x, **k: started.append('probe') or iter(()))
    monkeypatch.setattr(e, '_stream', lambda *x, **k: started.append('stream'))
    args = e.parse_args(['--monitor', 'HDMI-9', '--idle-minutes', '0', '--quiet'])
    with pytest.raises(SystemExit) as ex:
        e.run(args, log=lambda s: None)
    assert ex.value.code == 2 and started == []


def test_labels_and_short_names_resolve():
    a = _analysis()
    for text in ('DISPLAY2', '\\\\.\\DISPLAY2', 'dell p2422h 24', '1'):
        assert e.resolve_monitor(_args(monitor=text), lambda s: None, analyse=lambda: a) == 1, text


def test_without_monitor_the_primary_is_captured_not_output_0():
    raw = _raw()
    outs = raw[0]['outputs']
    outs[0]['primary'], outs[1]['primary'] = False, True
    a = _analysis(raw)
    assert e.resolve_monitor(_args(), lambda s: None, analyse=lambda: a) == 1


# ---- request 2: ddagrab output_idx of the adapter and its D3D11 device -----------------------------------

def test_monitor_on_the_second_adapter_gets_its_device_before_the_graph():
    a = _analysis(_second_adapter_raw())
    d = e.resolve_monitor(_args(monitor='1'), lambda s: None, analyse=lambda: a)
    assert d == 0 and d.device_args == ['-init_hw_device', 'd3d11va=dda:1', '-filter_hw_device', 'dda']
    for kw in ({}, {'gpu_path': True}, {'owner_scale': 'intel'}):
        cmd = e.encoder_command('ffmpeg', 'desktop', 100, 20, d, 1, encoder='h264_nvenc', capture='ddagrab', **kw)
        i = cmd.index('-filter_complex')
        assert cmd[i - 4:i] == d.device_args, (kw, cmd)
        assert 'ddagrab=output_idx=0:' in cmd[i + 1], kw
    # the plan's pipeline monitor does not drop the device
    plan = SimpleNamespace(pipelines=[SimpleNamespace(capture='ddagrab', encoder='h264_nvenc', monitor=0)])
    got = e.plan_display(SimpleNamespace(monitor='1', display=d, plan=plan), 'ddagrab', 'h264_nvenc')
    assert got.device_args == d.device_args


def test_monitor_on_adapter_0_has_no_device_args():
    a = _analysis()
    d = e.resolve_monitor(_args(monitor='DISPLAY2'), lambda s: None, analyse=lambda: a)
    cmd = e.encoder_command('ffmpeg', 'desktop', 100, 20, d, 1, encoder='h264_nvenc', capture='ddagrab')
    assert '-init_hw_device' not in cmd and '-filter_hw_device' not in cmd


# ---- request 3: --list-monitors without autotune.plan, with monitor_lines and explain -------------------

def test_list_monitors_needs_no_plan_and_prints_monitor_lines(monkeypatch):
    a = _analysis()
    monkeypatch.setattr(autotune, 'analyse', lambda **k: a)
    monkeypatch.delattr(autotune, 'plan')
    out = []
    assert e.tuning_report(e.parse_args(['--list-monitors']), out.append) == 0
    assert out[:len(autotune.monitor_lines(a))] == autotune.monitor_lines(a)


def test_list_monitors_prints_explain_notes(monkeypatch):
    a = _analysis(name='laptop')
    monkeypatch.setattr(autotune, 'analyse', lambda **k: a)
    out = []
    assert e.tuning_report(e.parse_args(['--list-monitors']), out.append) == 0
    notes = out[len(autotune.monitor_lines(a)):]
    assert notes and notes == autotune.explain(a, {}, {'encoder': autotune.candidates(a)[0].encoder,
                                                       'monitor': autotune.resolve_monitor(a)['index']}), out


# ---- request 4: the sender's ffmpeg to the plan; fps None without --fps; --fps wins ---------------------

def test_run_passes_its_ffmpeg_and_no_fps_to_the_plan(monkeypatch):
    seen = []

    def plan(analysis, options, **kw):
        seen.append((options.fps, kw.get('ffmpeg')))
        raise RuntimeError('stop here')
    a = _analysis()
    monkeypatch.setattr(autotune, 'analyse', lambda **k: a)
    monkeypatch.setattr(autotune, 'plan', plan)
    monkeypatch.setattr(e, 'find_ffmpeg', lambda *x: 'C:/own/ffmpeg.exe')
    monkeypatch.setattr(e, 'working_pipelines', lambda *x, **k: iter(()))
    monkeypatch.setattr(e, '_stream', lambda *x, **k: {'sent': 0, 'shown': 0})
    e.run(e.parse_args(['--idle-minutes', '0', '--quiet']), log=lambda s: None)
    assert seen == [(None, 'C:/own/ffmpeg.exe')]


def test_explicit_fps_wins_over_the_plan():
    plan = SimpleNamespace(fps=50, mbit=30, keyframe_s=1)
    args = SimpleNamespace(mbit=40, keyframe_seconds=2)
    assert e.apply_plan(args, plan, 100, user_fps=100) == 100 and args.mbit == 30
    assert e.apply_plan(args, plan, 0) == 50
    assert e.apply_plan(args, plan, 100) == 50          # a step-down (no user fps) lowers it


def test_run_streams_the_given_fps_when_the_plan_says_50(monkeypatch):
    plan = SimpleNamespace(fps=50, mbit=30, keyframe_s=1, pipelines=[], messages=[])
    seen = []
    a = _analysis()
    monkeypatch.setattr(autotune, 'analyse', lambda **k: a)
    monkeypatch.setattr(autotune, 'plan', lambda *x, **k: plan)
    monkeypatch.setattr(e, 'find_ffmpeg', lambda *x: 'ffmpeg')
    monkeypatch.setattr(e, 'working_pipelines', lambda *x, **k: iter(()))
    monkeypatch.setattr(e, '_stream', lambda args, *x: seen.append(args.fps) or {'sent': 0, 'shown': 0})
    e.run(e.parse_args(['--idle-minutes', '0', '--quiet', '--fps', '100']), log=lambda s: None)
    e.run(e.parse_args(['--idle-minutes', '0', '--quiet']), log=lambda s: None)
    assert seen == [100, 50]


# ---- G2: the self-test checks the fps the sender chose ------------------------------------------------

def _rx(fps):
    return dict(first_type=selftest.ep.EP_STREAM, stream=dict(w=1920, h=1080, codec=0, fps=fps), video=300,
                keys=6, key_mismatch=0, malformed=0, bytes=1)


PROBE = {'width': 1920, 'height': 1080, 'refs': 1, 'has_b_frames': 0}


def test_selftest_checks_header_fps_against_the_reported_fps():
    assert all(selftest.checks(_rx(50), PROBE, {'sent': 300, 'fps': 50}, 300).values())
    bad = selftest.checks(_rx(50), PROBE, {'sent': 300, 'fps': 100}, 300)
    assert not bad['STREAM fps is the fps the sender chose']
    odd = selftest.checks(_rx(75), PROBE, {'sent': 300, 'fps': 75}, 300)     # not a panel rate
    assert not odd['STREAM fps is the fps the sender chose']
    # u164-hz A3: 60 is a proven rate (a 60 Hz desktop captures at 60; the panel took it in live runs)
    assert selftest.checks(_rx(60), PROBE, {'sent': 300, 'fps': 60}, 300)['STREAM fps is the fps the sender chose']
    none = selftest.checks(_rx(50), PROBE, {'sent': 300}, 300)                # sender reported nothing
    assert not none['STREAM fps is the fps the sender chose']


def test_selftest_with_fps_checks_the_given_rate():
    ok = selftest.checks(_rx(100), PROBE, {'sent': 300, 'fps': 100}, 300, want_fps=100)
    assert all(ok.values()) and 'STREAM fps equals --fps' in ok
    assert not selftest.checks(_rx(50), PROBE, {'sent': 300, 'fps': 50}, 300, want_fps=100)['STREAM fps equals --fps']
    assert selftest.checks(_rx(50), PROBE, {'sent': 300, 'fps': 50}, 300, want_fps=60)['STREAM fps equals --fps']


# ---- #12 (JF-Belanger): AUD/SPS per picture and one reference frame -----------------------------------

_AUD, _SPS, _PPS = b'\x00\x00\x00\x01\x09\xf0', b'\x00\x00\x00\x01\x67\x64', b'\x00\x00\x00\x01\x68\xee'
_IDR, _P = b'\x00\x00\x00\x01\x65\x88', b'\x00\x00\x00\x01\x41\x9a'


def test_selftest_malformed_access_units():
    assert not selftest.malformed(_AUD + _SPS + _PPS + _IDR, True)
    assert not selftest.malformed(_AUD + _P, False)
    assert selftest.malformed(_SPS + _PPS + _IDR, True)          # no AUD first
    assert selftest.malformed(_AUD + _IDR, True)                 # keyframe without SPS
    assert selftest.malformed(b'', False)


def test_selftest_checks_aud_and_one_reference_frame(monkeypatch):
    monkeypatch.setattr(selftest, 'REFS_CHECK', True)
    bad_au = dict(_rx(50), malformed=2)
    assert not selftest.checks(bad_au, PROBE, {'sent': 300, 'fps': 50}, 300)[
        'every picture starts with an AUD, keyframes carry SPS']
    two_refs = dict(PROBE, refs=2)
    assert not selftest.checks(_rx(50), two_refs, {'sent': 300, 'fps': 50}, 300)['one reference frame']


def test_stream_reports_the_fps_it_sent(monkeypatch):
    monkeypatch.setattr(e, 'session', lambda *a: dict(reason='ended', sent=5, shown=5, fps=50, err=''))
    total = dict(sent=0, shown=0, sessions=0)
    args = SimpleNamespace(fps=0, frames=10, gpu_paths=set())
    e._stream_one(args, 'ffmpeg', 'test', 'libx264', total, [], lambda s: None)
    assert total['fps'] == 50


if __name__ == '__main__':
    sys.exit(pytest.main([__file__, '-q']))


def test_selftest_reference_frame_check_is_macos_only(monkeypatch):
    """NVENC on Windows writes refs > 1 and works on the goggles: the #12 check must not fail it there."""
    monkeypatch.setattr(selftest, 'REFS_CHECK', False)
    out = selftest.checks(_rx(50), dict(PROBE, refs=3), {'sent': 300, 'fps': 50}, 300)
    assert 'one reference frame' not in out and all(out.values())

def test_selftest_reference_frame_check_skipped_when_probe_has_no_refs(monkeypatch):
    """The macOS package has ffmpeg without ffprobe: the fallback probe has no refs, so the check is not run."""
    monkeypatch.setattr(selftest, 'REFS_CHECK', True)
    probe = {k: v for k, v in PROBE.items() if k != 'refs'}
    out = selftest.checks(_rx(50), probe, {'sent': 300, 'fps': 50}, 300)
    assert 'one reference frame' not in out and all(out.values())
