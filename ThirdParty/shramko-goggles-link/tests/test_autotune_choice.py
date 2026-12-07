"""Stage 4 of lane t2-b: choice by measurement (contract 8) with fake probe results.

The hybrid laptop (Intel UHD owns the screen, RTX has no output) -> Intel QSV for Simulator fps, NVENC p4
for Quality; a cache hit skips probing; a changed driver version invalidates the cache; the plan's shape
is the one the sender walks (`load_plan`, `apply_plan`, `plan_order`)."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import autotune
import eyepiece_pc
from capture_base import SCALE_GPU, SCALE_OWNER, Pipeline

FIX = Path(__file__).parent / 'fixtures'


class FakeDxgi:
    def __init__(self, raw):
        self.raw = raw

    def adapters(self):
        return self.raw


class NoNvml:
    def nvmlInit_v2(self):
        return 1


def _analysis(name, driver='31.0.101.5186'):
    raw = json.loads((FIX / 'adapters' / (name + '.json')).read_text(encoding='utf-8'))['dxgi']
    for a in raw:
        a['driver'] = driver
    return autotune.analyse(platform='windows', dxgi=FakeDxgi(raw), nvml=NoNvml())


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def fake_probe(table, clock=None, step=1.5, calls=None):
    """probe(pipeline, seconds) -> the table's result for that encoder; advances the fake clock."""
    def probe(p, seconds):
        if calls is not None:
            calls.append(p.encoder)
        if clock is not None:
            clock.t += step
        return dict(table[p.encoder])
    return probe


# hybrid laptop under a game: QSV opens but reaches 76 AU/s, NVENC (owner-side scale) keeps 99
LAPTOP_PROBE = {
    'h264_qsv': {'ok': True, 'au_fps': 76.4, 'cpu_ms_per_frame': 0.5, 'largest_idr': 300000, 'gpu_temp_c': 76},
    'h264_nvenc': {'ok': True, 'au_fps': 99.0, 'cpu_ms_per_frame': 1.2, 'largest_idr': 400000, 'gpu_temp_c': 84},
    'libx264': {'ok': True, 'au_fps': 50.0, 'cpu_ms_per_frame': 9.0, 'largest_idr': 500000},
}


def _plan(analysis, tmp_path, **kw):
    opts = autotune.Options(**{k: kw.pop(k) for k in list(kw) if k in autotune.Options.__dataclass_fields__})
    return autotune.plan(analysis, opts, cache_file=tmp_path / 'cache.json', ffmpeg='', **kw)


def test_hybrid_laptop_static_order(tmp_path):
    a = _analysis('laptop')
    fps = _plan(a, tmp_path)                                  # default preset on a hybrid = Simulator fps
    assert fps.preset == 'fps' and fps.source == 'static'
    assert [(p.scale, p.encoder) for p in fps.pipelines] == [
        (SCALE_GPU, 'h264_qsv'), (SCALE_OWNER + 'intel', 'h264_nvenc'), ('', 'libx264')]
    assert (fps.fps, fps.mbit, fps.vbv_frames, fps.keyframe_s) == (100, 30, 2, 1)
    assert fps.step_down({'send_fps': 40}) is None and fps.step_up({}) is None      # stage 6 policy
    assert any(m.startswith('This laptop draws the screen on Intel(R) UHD Graphics') for m in fps.messages)

    q = _plan(a, tmp_path, preset='quality')
    assert (q.pipelines[0].scale, q.pipelines[0].encoder) == (SCALE_OWNER + 'intel', 'h264_nvenc')
    assert q.encoder_preset['h264_nvenc'] == 'p4' and q.mbit == 50

    lat = _plan(a, tmp_path, preset='latency')               # no cache entry: static order, owner first
    assert (lat.pipelines[0].scale, lat.pipelines[0].encoder) == (SCALE_GPU, 'h264_qsv')
    assert lat.pipelines[-1].encoder == 'libx264'
    assert not (tmp_path / 'cache.json').exists()             # nothing measured, nothing written


def test_hybrid_laptop_by_measurement(tmp_path):
    a = _analysis('laptop')
    fps = _plan(a, tmp_path, probe=fake_probe(LAPTOP_PROBE))
    assert fps.source == 'probe'
    assert fps.pipelines[0].encoder == 'h264_qsv'              # not on the game's GPU, though slower
    assert fps.fps == 50                                       # "100, 50 when short": 76 AU/s < 95
    q = _plan(a, tmp_path, preset='quality', cache={}, probe=fake_probe(LAPTOP_PROBE))
    assert q.pipelines[0].encoder == 'h264_nvenc' and q.fps == 100 and q.encoder_preset == {'h264_nvenc': 'p4'}


def test_static_quality_on_hybrid_says_it_is_unmeasured(tmp_path):
    """Review bb r1 #4: the stage 7 table shows NVENC on a hybrid under 100 fps; a static Quality plan says so."""
    q = _plan(_analysis('laptop'), tmp_path, preset='quality')
    assert q.source == 'static' and q.pipelines[0].encoder == 'h264_nvenc'
    assert any('not measured on this PC' in m and 'under 100 fps' in m for m in q.messages), q.messages
    d = _plan(_analysis('desktop'), tmp_path, preset='quality')    # NVENC owns the screen: nothing to warn
    assert not any('not measured on this PC' in m for m in d.messages)


def test_tune_full_once_per_process_with_progress_between_candidates(tmp_path):
    """Review bb r1 M1: a beat between two measurements; a second plan in the same process (redeploy
    round) never measures again; a normal start without an ffmpeg argument finds the tune-full result."""
    a = _analysis('laptop')
    events = []

    def measure(pipeline, seconds=5, target='fake'):
        events.append('m')
        return {'A': {'p95': 20.0}, 'au_fps': 100}
    fake = tmp_path / 'ffmpeg.exe'
    fake.write_bytes(b'x' * 10)
    orig = autotune._find_ffmpeg
    autotune._find_ffmpeg = lambda: str(fake)
    try:
        opts = autotune.Options(preset='latency', tune_full=True)
        f = tmp_path / 'settings.json'
        autotune.plan(a, opts, measure=measure, cache_file=f, progress=lambda line: events.append('b'))
        seq = ''.join(events)
        assert seq.count('m') >= 2 and 'mm' not in seq, seq
        autotune.plan(a, opts, measure=measure, cache_file=f)
        assert ''.join(events).count('m') == seq.count('m')
        later = autotune.plan(a, autotune.Options(preset='latency'), cache_file=f)
        assert later.source == 'cache'
    finally:
        autotune._find_ffmpeg = orig


def test_quality_when_nvenc_does_not_keep_100(tmp_path):
    table = dict(LAPTOP_PROBE, h264_nvenc={'ok': True, 'au_fps': 70.0}, h264_qsv={'ok': True, 'au_fps': 98.0})
    q = _plan(_analysis('laptop'), tmp_path, preset='quality', probe=fake_probe(table))
    assert q.pipelines[0].encoder == 'h264_qsv'                # highest bitrate that keeps 100 fps


def test_failed_open_goes_last_and_x264_runs_at_50(tmp_path):
    table = {'h264_qsv': {'ok': False, 'error': 'Error creating a MFX session: -9.'},
             'h264_nvenc': {'ok': False, 'error': 'OpenEncodeSessionEx failed: unsupported device (2)'},
             'libx264': {'ok': True, 'au_fps': 50.0}}
    p = _plan(_analysis('laptop'), tmp_path, probe=fake_probe(table))
    assert p.pipelines[0].encoder == 'libx264' and p.fps == 50
    assert any('No hardware encoder opened' in m for m in p.messages)


def test_quick_probe_budget(tmp_path):
    clock, calls = Clock(), []
    p = _plan(_analysis('laptop'), tmp_path, probe=fake_probe(LAPTOP_PROBE, clock, step=2.5, calls=calls),
              clock=clock)
    assert calls == ['h264_qsv', 'h264_nvenc']                 # the third would end at 6.5 s > 6 s
    assert clock.t <= autotune.QUICK_BUDGET_S
    assert autotune.QUICK_PROBE_S * len(p.pipelines) <= autotune.QUICK_BUDGET_S


def test_cache_hit_skips_probing_and_driver_change_invalidates(tmp_path):
    a = _analysis('laptop')
    first = _plan(a, tmp_path, probe=fake_probe(LAPTOP_PROBE))
    assert first.source == 'probe' and (tmp_path / 'cache.json').exists()

    def must_not_probe(p, seconds):
        raise AssertionError('probed on a cache hit')
    again = _plan(copy.deepcopy(a), tmp_path, probe=must_not_probe)
    assert again.source == 'cache' and again.cache_key == first.cache_key
    assert again.pipelines == first.pipelines and again.fps == 50

    calls = []
    newer = _plan(_analysis('laptop', driver='32.0.101.6000'), tmp_path,
                  probe=fake_probe(LAPTOP_PROBE, calls=calls))
    assert newer.source == 'probe' and newer.cache_key != first.cache_key and len(calls) == 3


def test_cache_key_ignores_luid_but_not_monitor_or_ffmpeg():
    a = _analysis('laptop')
    b = copy.deepcopy(a)
    for ad in b['adapters']:
        ad['luid'] = '00000000:0000ffff'                       # LUIDs change at every boot
    k = autotune.cache_key(a, None, 'ffmpeg.exe:1:2')
    assert autotune.cache_key(b, None, 'ffmpeg.exe:1:2') == k
    assert autotune.cache_key(a, None, 'ffmpeg.exe:1:3') != k
    d = _analysis('desktop')
    assert autotune.cache_key(d, '0', 'x') != autotune.cache_key(d, '1', 'x')


def test_tune_full_latency_through_measure(tmp_path):
    a = _analysis('laptop')
    seen = []

    def measure(pipeline, seconds=5, target='fake'):          # latprobe.measure's shape (res['A']['p95'])
        seen.append((pipeline.encoder, seconds, target))
        return {'A': {'p95': {'h264_qsv': 56.3, 'h264_nvenc': 53.3, 'libx264': 80.0}[pipeline.encoder]}}
    lat = _plan(a, tmp_path, preset='latency', tune_full=True, measure=measure)
    assert seen == [('h264_qsv', 5, 'fake'), ('h264_nvenc', 5, 'fake'), ('libx264', 5, 'fake')]
    assert lat.pipelines[0].encoder == 'h264_nvenc' and lat.source == 'probe'
    later = _plan(a, tmp_path, preset='latency')               # normal start: the cached latency decides
    assert later.source == 'cache' and later.pipelines[0].encoder == 'h264_nvenc'


def test_idr_over_cap_lowers_the_start_bitrate(tmp_path):
    table = dict(LAPTOP_PROBE, h264_nvenc={'ok': True, 'au_fps': 99.0, 'largest_idr': 1_400_000})
    q = _plan(_analysis('laptop'), tmp_path, preset='quality', probe=fake_probe(table))
    assert q.pipelines[0].encoder == 'h264_nvenc'
    assert q.mbit < 50 and 1_400_000 * q.mbit / 50 <= autotune.MAX_IDR_BYTES


def test_desktop_owner_nvenc_first_and_manual_encoder(tmp_path):
    d = _analysis('desktop')
    p = _plan(d, tmp_path)
    assert p.preset == 'latency'                               # not a hybrid
    assert (p.pipelines[0].scale, p.pipelines[0].encoder) == (SCALE_GPU, 'h264_nvenc')
    m = _plan(d, tmp_path, encoder='libx264')
    assert [x.encoder for x in m.pipelines] == ['libx264'] and m.fps == 50
    g = _plan(d, tmp_path, capture='gdigrab')
    assert {x.capture for x in g.pipelines} == {'gdigrab'} and all(x.scale == '' for x in g.pipelines)


def test_sender_walks_the_real_plan(tmp_path, monkeypatch):
    """The sender's `load_plan`/`apply_plan`/`plan_order` take this plan as it is."""
    laptop = _analysis('laptop')
    monkeypatch.setattr(autotune, 'analyse', lambda **k: copy.deepcopy(laptop))
    monkeypatch.setattr(autotune, 'cache_path', lambda: tmp_path / 'cache.json')
    log = []
    args = SimpleNamespace(preset='quality', monitor=None, fps=None, encoder=None, capture=None, tune_full=False,
                           mbit=40, keyframe_seconds=2)
    plan = eyepiece_pc.load_plan(args, log.append)
    assert isinstance(plan, autotune.Plan) and plan.messages and log == plan.messages
    assert eyepiece_pc.apply_plan(args, plan, 100) == 100 and (args.mbit, args.keyframe_seconds) == (50, 1)
    pairs = [('ddagrab', 'h264_qsv'), ('ddagrab', 'h264_nvenc'), ('ddagrab', 'libx264')]
    assert list(eyepiece_pc.plan_order(iter(pairs), plan))[0] == ('ddagrab', 'h264_nvenc')
    json.dumps(plan.to_dict())                                 # plain data for --tuning-json


def test_corrupt_cache_is_empty(tmp_path):
    f = tmp_path / 'cache.json'
    f.write_text('{not json', encoding='utf-8')
    assert autotune.load_cache(f) == {'schema': 1, 'entries': {}}
    assert autotune.save_cache({'schema': 1, 'entries': {'k': {}}}, f) and autotune.load_cache(f)['entries'] == {'k': {}}


@pytest.mark.parametrize('name', ['laptop', 'desktop'])
def test_pipelines_are_contract_6(name, tmp_path):
    p = _plan(_analysis(name), tmp_path)
    assert p.pipelines and all(isinstance(x, Pipeline) for x in p.pipelines)
