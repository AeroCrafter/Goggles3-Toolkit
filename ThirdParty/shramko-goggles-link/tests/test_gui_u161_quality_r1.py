"""u161-quality B1, fix round 1 (review 29): the reviewers' failing tests, moved here with their names, plus the tests
of the other findings. Each finding's test fails on e864289 and passes after the fix.

- review `b1-review-r1.md`: M1 (the words shown for each choice are the sender's own), m1 (Mbit/s after the sender's
  cap step), m4 (chain, the bridge's chip), m5 (the measured plan); M2, m2, m3 are page tests in
  test_gui_u161_quality_page.py.
- adversary `b1-adv-r1.md`: A (the chip's --fps never reaches a device the start did not name by its bus name),
  B (the settings parser never changes what a line does); its guards of closed paths come along.

Fakes only: synthetic PnP nodes, a fake session, a temp settings file, the launcher's PURE argv helper
`stream_options`. No launcher run, no goggles, no adb, no USB.
"""
import dataclasses
import subprocess
import time
import types
from pathlib import Path

import pytest

import shramko_goggles_link as sl
import settings as settings_mod
import winpnp
from gui import home, i18n, stream
from test_gui_goggles import G3_BUS, INTEGRA_BUS, integra_nodes, make_api, two_devices
from test_gui_u161_integra import _home

ROOT = Path(__file__).resolve().parents[1]


# -- isolation: never the owner's settings.json ------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    real = settings_mod.settings_path()
    before = real.stat().st_mtime_ns if real.exists() else None
    base = tmp_path / 'ggl-settings'
    real_i18n = i18n.settings_path
    monkeypatch.setattr(i18n, 'settings_path', lambda b=None: real_i18n(base if b is None else b))
    monkeypatch.setattr(settings_mod, 'settings_path', lambda: base / i18n.SETTINGS_FILE)
    yield base / i18n.SETTINGS_FILE
    after = real.stat().st_mtime_ns if real.exists() else None
    assert after == before, 'the owner settings file was touched by this test'


# -- review M1: the words shown are the words the sender passes ----------------------------------------------------------

def test_r1_M1_shown_encoder_words_are_the_ones_the_sender_uses(tmp_path, monkeypatch):
    import eyepiece_pc
    from test_autotune_choice import _analysis
    monkeypatch.setenv('APPDATA', str(tmp_path))
    rows = home.receiver_plan((), analysis=_analysis('desktop'))['receiver']

    def eff(r):
        a = eyepiece_pc._encoder_args(r['encoder'], r['fps'], r['mbit'], 1, preset=r['encoder_preset'],
                                      vbv_frames=r['vbv_frames'])
        return a[a.index('-preset') + 1], a[a.index('-tune') + 1]
    assert eff(rows['latency']) == eff(rows['fps']) == ('p1', 'ull')     # the sender runs the same NVENC words
    assert rows['latency']['encoder_preset'] == rows['fps']['encoder_preset'], (
        'Lowest latency -> Smooth shows "encoder NVENC p1 ull -> NVENC (standard settings)": no such change', rows)


@pytest.mark.parametrize('encoder', ['h264_nvenc', 'h264_qsv', 'h264_amf', 'libx264'])
@pytest.mark.parametrize('plan_words', ['', 'p1 ull', 'p4', 'p4 hq', 'low_delay_brc', 'medium low_delay_brc', 'x'])
def test_r1_M1_encoder_words_are_what_encoder_args_passes(encoder, plan_words):
    """For every encoder x plan words: the shown words (home.encoder_words) are the encoder's own -preset/-tune
    (AMF: -usage/-quality) of `_encoder_args`, and feeding the shown words back changes nothing the sender passes."""
    import eyepiece_pc
    shown = home.encoder_words(encoder, plan_words)
    a = eyepiece_pc._encoder_args(encoder, 100, 30, 1, preset=plan_words)
    flags = ('-usage', '-quality') if encoder == 'h264_amf' else ('-preset', '-tune')
    real = [a[a.index(f) + 1] for f in flags if f in a]
    if encoder == 'h264_qsv':
        real.append('low_delay_brc')                  # always on: '-low_delay_brc 1'
        assert a[a.index('-low_delay_brc') + 1] == '1'
    assert shown.split() == real, (shown, a)
    assert eyepiece_pc._encoder_args(encoder, 100, 30, 1, preset=shown) == a


def test_r1_M1_lowest_latency_to_smooth_shows_only_the_buffer(tmp_path, monkeypatch):
    from test_autotune_choice import _analysis
    monkeypatch.setenv('APPDATA', str(tmp_path))
    rows = home.receiver_plan((), analysis=_analysis('desktop'))['receiver']
    a, b = rows['latency'], rows['fps']
    changed = [k for k in ('fps', 'mbit', 'vbv_frames', 'encoder', 'encoder_preset') if a[k] != b[k]]
    assert changed == ['vbv_frames'], (a, b)


# -- review m1: Mbit/s after the sender's own cap step ---------------------------------------------------------------------

def test_r1_m1_settings_mbit_is_the_encoders_after_a_cap_restart(tmp_path, monkeypatch):
    import autotune
    from test_autotune_choice import _analysis
    monkeypatch.setenv('APPDATA', str(tmp_path))
    plan = autotune.plan(_analysis('desktop'), autotune.Options(preset='latency'))
    got = []
    ev = stream.Events(types.SimpleNamespace(_emit=lambda n, p: got.append((n, p))), 'picture')
    args = types.SimpleNamespace(on_stats=lambda line: None, on_picture=lambda *a: None, plan=plan, mbit=plan.mbit)
    stream.LauncherCore()._chain(args, ev)
    args.on_picture('ddagrab', 'h264_nvenc', 100, {'shown': 30})
    cap = ("picture of 1200000 bytes over the goggles' 1 MiB limit dropped (not sent, nor the pictures after it up to "
           "the next keyframe that fits)")
    args.mbit = 27.0     # eyepiece_pc session(): the sender's own step (plan.step_down gave none: the IDR floor)
    ev.line(cap + '; bitrate 30 -> 27.0 Mbit/s, restarting the pipeline')
    args.on_picture('ddagrab', 'h264_nvenc', 100, {'shown': 30})   # the restarted session's first picture
    s = [p for n, p in got if n == 'settings'][-1]
    assert s['mbit'] == 27.0, s


# -- review m4: the chain line and the bridge's chip -----------------------------------------------------------------------

def _events(kind):
    got = []
    return stream.Events(types.SimpleNamespace(_emit=lambda n, p: got.append((n, p))), kind), got


def test_r1_m4_the_senders_chain_line_gives_capture_and_chain():
    src = (ROOT / 'eyepiece-pc' / 'eyepiece_pc.py').read_text(encoding='utf-8')
    assert "log('Streaming with %s (%s%s), %d frames per second.'" in src
    assert "gpu = \", on the screen's GPU, no copy\" if on_gpu else ''" in src
    ev, got = _events('picture')
    ev.line("Streaming with NVIDIA NVENC (ddagrab, on the screen's GPU, no copy), 100 frames per second.")
    s = [p for n, p in got if n == 'settings'][-1]
    assert (s['capture'], s['chain']) == ('ddagrab', 'gpu'), s
    ev.line('Streaming with Intel Quick Sync (gdigrab), 50 frames per second.')
    s = [p for n, p in got if n == 'settings'][-1]
    assert (s['capture'], s['chain']) == ('gdigrab', 'copy'), s


@pytest.mark.parametrize('preset', ['', 'latency', 'fps', 'quality'])
def test_r1_m4_the_bridge_settings_name_the_chip_its_start_passed(preset):
    ev, got = _events('bridge')
    ev.bridge_chip(['--experimental-bridge', '--goggles', INTEGRA_BUS] + home.bridge_flags(preset))
    fps, mbps = home.BRIDGE_CHIPS.get(preset, home.BRIDGE_DEFAULT)
    ev.line('DJI Goggles Integra: picture at %d fps, %d Mbps, ddagrab + nvenc. Reads the identity first.' % (fps, mbps))
    s = [p for n, p in got if n == 'settings'][-1]
    assert (s['path'], s['preset'], s['fps'], s['mbit']) == ('bridge', preset, fps, float(mbps)), s
    src = (ROOT / 'gui' / 'stream.py').read_text(encoding='utf-8')
    assert "if kind == 'bridge':\n                events.bridge_chip(opts)" in src     # every bridge start says it


# -- review m5: the plan the sender reads, measured or not -----------------------------------------------------------------

def test_r1_m5_receiver_plan_reads_the_senders_ffmpeg_and_says_measured(tmp_path, monkeypatch):
    import autotune
    import eyepiece_pc
    from test_autotune_choice import _analysis
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setenv('PATH', '')
    bundled = str(tmp_path / 'bundled' / 'ffmpeg.exe')
    monkeypatch.setattr(eyepiece_pc, 'find_ffmpeg', lambda explicit=None: bundled)
    seen, real = [], autotune.plan

    def plan(analysis, options, **kw):
        seen.append(kw.get('ffmpeg'))
        p = real(analysis, options, **kw)
        return dataclasses.replace(p, source='cache') if options.preset == 'fps' else p
    monkeypatch.setattr(autotune, 'plan', plan)
    rows = home.receiver_plan((), analysis=_analysis('desktop'))['receiver']
    assert seen and set(seen) == {bundled}, seen      # the cache key names the sender's own ffmpeg
    assert rows['fps']['measured'] is True and rows['latency']['measured'] is False


# -- adversary A: the chip's --fps reaches the Goggles 3 path through an unpinned bridge start ---------------------------

def _goggles3_continues_with(argv):
    """What the launcher hands the Goggles 3 sender when `bridge_path` returns False, unless the start pinned the
    device by a bridge bus name (`--goggles <name>` -> SHRAMKO_GOGGLES -> winpnp.pick_device takes only that)."""
    pinned = '--goggles' in argv and argv[argv.index('--goggles') + 1:][:1] == [INTEGRA_BUS]
    fps = [a for a in sl.stream_options(list(argv)) if a.startswith('--fps')]
    return pinned, fps


def _leak_message(argv, fps):
    import eyepiece_pc
    n = int(fps[0].partition('=')[2])
    return ('bridge argv %r is not pinned to the Integra by bus name, and the 1.3.1 path would get %s: a Goggles 3 '
            'found at launch streams at an explicit %d fps (eyepiece_pc.normalize_fps) instead of its own preset'
            % (argv, fps, eyepiece_pc.normalize_fps(n)[0]))


def test_harness_control_pinned_two_device_start_keeps_the_chip_on_the_named_integra():
    home.save_preset('quality')
    api, s = make_api(two_devices())
    assert api.start_bridge(False)['ok'] is True
    argv = s.calls[-1][1]
    assert argv[:3] == ['--experimental-bridge', '--goggles', INTEGRA_BUS]
    pinned, fps = _goggles3_continues_with(argv)
    assert pinned and fps == ['--fps=60']


def test_open_a1_goggles_screen_unpinned_bridge_start_never_hands_chip_fps_to_goggles3_path():
    home.save_preset('quality')                       # Sharpest saved on the Quality screen
    api, s = make_api(integra_nodes())                # one Integra row, nothing selected
    assert api.start_bridge(False)['ok'] is True
    argv = s.calls[-1][1]
    pinned, fps = _goggles3_continues_with(argv)
    assert pinned or not fps, _leak_message(argv, fps)


def test_open_a2_home_unpinned_integra_start_never_hands_chip_fps_to_goggles3_path(monkeypatch):
    api, s = _home(monkeypatch, integra_nodes())      # Home's Start on an Integra (risk False), no table choice
    assert api.start({'preset': 'quality'})['ok'] is True
    argv = s.calls[-1][1]
    pinned, fps = _goggles3_continues_with(argv)
    assert pinned or not fps, _leak_message(argv, fps)


def test_r1_a_a_goggles3_row_or_no_bus_name_gets_no_chip_flag():
    """Lead's ruling A: a Goggles 3 chosen in the table, or a bridge row without a bus name: no chip flag at all."""
    home.save_preset('quality')
    api, s = make_api(two_devices())
    api.select(G3_BUS)
    api.start_bridge(True)
    assert not [a for c in s.calls for a in c[1] if a.startswith(('--fps', '--bridge-bitrate'))], s.calls
    api, s = make_api(integra_nodes(bus=''))
    api.start_bridge(True)
    assert not [a for c in s.calls for a in c[1] if a.startswith(('--fps', '--bridge-bitrate'))], s.calls


# -- adversary B: the settings parser never changes what a line does ----------------------------------------------------

BAD_NUMBER = 'Automatic tuning: latency preset, 100 fps 1..2 Mbit/s, first try h264_nvenc ('


def _non_settings(kind, line, neutral=False):
    got = []
    ev = stream.Events(types.SimpleNamespace(_emit=lambda n, p: got.append((n, p))), kind)
    if neutral:
        ev.settings_line = lambda s: False
    ev.line(line)
    clock = ('since', 'now')                          # wall-clock fields differ between two Events by design
    return [(n, {k: v for k, v in p.items() if k not in clock} if isinstance(p, dict) else p)
            for n, p in got if n != 'settings']


def test_open_b_settings_parser_never_changes_what_a_line_does():
    line = 'The goggles are connected but not answering yet. ' + BAD_NUMBER   # an AT_THE_MOMENT part + a bad number
    with_parser = _non_settings('picture', line)
    without = _non_settings('picture', line, neutral=True)
    assert without, 'control: the AT_THE_MOMENT hint must be emitted without the parser'
    assert with_parser == without, 'settings_line raised inside Events.line and dropped the hint: %r' % (with_parser,)


@pytest.mark.parametrize('kind', ['picture', 'bridge'])
def test_guard_settings_parser_consumes_no_milestone_line(kind):
    import bridge_goggles2 as bridge
    lines = [p for p, _ in (stream.BRIDGE_LINE_STEPS if kind == 'bridge' else stream.LINE_STEPS)]
    lines += [part for part, _ in stream.texts.AT_THE_MOMENT]
    lines += ['Goggles 2 / Integra (by USB layout): picture at 100 fps, 32 Mbps, ddagrab + nvenc. Reads the identity.',
              bridge.PREWARM_FALLBACK_TEXT % (100, 32, 60, 24),
              'Automatic tuning: latency preset, 100 fps 30 Mbit/s, first try h264_nvenc (static order)',
              'autotune step-down: 100 fps 30 Mbit/s -> 50 fps 30 Mbit/s, restarting',
              "Streaming with NVIDIA NVENC (ddagrab, on the screen's GPU, no copy), 100 frames per second."]
    for line in lines:
        assert _non_settings(kind, line) == _non_settings(kind, line, neutral=True), line


@pytest.mark.parametrize('raw', [
    '{"schema": 1, "window": {"preset": "ultra"}}',
    '{"schema": 1, "window": {"preset": 123}}',
    '{"schema": 1, "window": {"preset": true}}',
    '{"schema": 1, "window": {"preset": ["latency"]}}',
    '{"schema": 1, "window": {"preset": "--fps=999"}}',
    '{"schema": 1, "window": {"preset": "latency "}}',
    '{"schema": 1, "window": "quality"}',
    '{"schema": 2, "window": {"preset": "quality"}}',
    '{"schema": 1, "window": {"preset": "quality"',          # broken JSON
    '',
])
def test_guard_edited_or_corrupt_saved_chip_gives_only_tested_bridge_values(raw, own_settings):
    own_settings.parent.mkdir(parents=True, exist_ok=True)
    own_settings.write_text(raw, encoding='utf-8')
    from gui import goggles
    flags = goggles.chip_flags()
    allowed = [[]] + [home.bridge_flags(p) for p in home.BRIDGE_CHIPS]
    assert flags in allowed, flags
    assert flags == []                                # none of these is a valid saved chip: the bridge default


def test_guard_chip_flags_never_raises_into_start_bridge(monkeypatch):
    monkeypatch.setattr(home, 'saved_preset', lambda base=None: 1 / 0)
    from gui import goggles
    assert goggles.chip_flags() == []


class _Session:
    def __init__(self, busy):
        self._busy, self.calls = busy, []

    def busy(self):
        return self._busy

    def run_session(self, *a):
        self.calls.append(('run_session', a))
        return {'ok': True}

    def clean_stop(self, *a):
        self.calls.append(('clean_stop', a))
        return {'ok': True}


@pytest.mark.parametrize('busy', [True, False])
def test_guard_chip_save_starts_and_stops_nothing_and_is_refused_while_busy(busy, own_settings):
    from gui import host
    s = _Session(busy)
    api = home.HomeApi(s, host.Bus())
    before = own_settings.read_bytes() if own_settings.exists() else None
    for v in ('quality', ['latency'], {'x': 1}, '--fps=999', None):
        api.set_settings({'preset': v})
    assert s.calls == []
    if busy:                                          # a stream or a stop in progress: the file is not written
        r = api.set_settings({'preset': 'quality'})
        assert r['error']['code'] == 'busy'
        assert (own_settings.read_bytes() if own_settings.exists() else None) == before
    else:
        assert home.saved_preset() == ''              # the last valid value written was None -> Auto


class _Recorder(subprocess.Popen):
    seen = []

    def __init__(self, args, *a, **kw):
        _Recorder.seen.append(args)
        super().__init__(args, *a, **kw)


def test_guard_quality_plan_touches_no_device_launcher_or_listing_and_answers_fast(monkeypatch):
    """The REAL autotune.analyse() of this PC (read-only GPU/monitor enumeration), with every device route armed."""
    from gui import host

    def boom(*a, **k):
        raise AssertionError('device route touched')
    for name in ('list_goggles', 'dji_devices', 'pick_device'):
        if hasattr(winpnp, name):
            monkeypatch.setattr(winpnp, name, boom)
    monkeypatch.setattr(sl, 'main', boom)
    _Recorder.seen = []
    monkeypatch.setattr(subprocess, 'Popen', _Recorder)
    s = _Session(False)
    api = home.HomeApi(s, host.Bus())
    api._devices = lambda: types.SimpleNamespace(seen={'path': 'receiver'}, read=boom)
    t0 = time.monotonic()
    r = api.quality_plan('quality')
    dt = time.monotonic() - t0
    assert r['ok'] is True and s.calls == []
    bad = [c for c in _Recorder.seen if any(w in str(c).lower() for w in ('adb', 'shramko', 'pnputil', 'usb', 'devcon'))]
    assert bad == []
    assert dt < 8.0
