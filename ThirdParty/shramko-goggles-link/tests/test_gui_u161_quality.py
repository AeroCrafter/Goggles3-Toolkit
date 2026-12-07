"""Train 1.6.1, lane u161-quality stage B1 (owner 05.12: "I click Auto and it is unclear what changed"). No goggles, no
USB, no adb, no launcher run: the USB list is synthetic, the session is a fake, the settings file is a temp folder.

Item 3: the Quality chips drive the bridge (Goggles 2 / Integra) with values the bridge already runs.
Item 4: the chosen chip is saved in the window's settings block and comes back after a restart.
"""
import json
import types

import pytest
from settings_guard import real_settings_untouched, real_settings_watch  # noqa: F401  (1.6.3 F5: never the real file)

import bridge_goggles2 as bridge
from gui import home
from test_gui_goggles import INTEGRA_BUS, make_api
from test_gui_goggles import integra_nodes
from test_gui_u161_integra import _home


# -- item 3: the chips on the bridge -------------------------------------------------------------------------------

def test_bridge_chip_values_are_values_the_bridge_already_runs():
    assert home.bridge_flags('') == [] and home.bridge_flags(None) == []      # Auto: the bridge's own default
    seen = set()
    for preset, (fps, mbps) in home.BRIDGE_CHIPS.items():
        assert fps in (100, 60) and mbps in (32, 24, 16), preset                # lead: 100/60 fps, 32/24/16 Mbit/s
        assert fps in bridge.FPS_CHOICES and mbps in bridge.BITRATE_CHOICES, preset
        assert mbps <= fps * 8 * home.BRIDGE_FRAME_BYTES / 1e6, preset          # upstream average-frame rule
        flags = home.bridge_flags(preset)
        o = bridge.parse_options(['--experimental-bridge'] + flags)            # the bridge's own check accepts it
        assert (o['fps'], o['bitrate_mbps']) == (fps, mbps)
        seen.add((fps, mbps))
    assert set(home.BRIDGE_CHIPS) == set(home.PRESETS) and len(seen) == 3       # every chip changes something
    assert (home.BRIDGE_FALLBACK_FPS, home.BRIDGE_FALLBACK_MBPS) == (bridge.PREWARM_FALLBACK_FPS,
                                                                     bridge.PREWARM_FALLBACK_MBPS)
    with pytest.raises(ValueError):
        home.bridge_flags('ultra')


def _fake_engine():
    """upstream BridgeSettings' rule: Mbit/s default min(32, cap), above the cap refused (engine.py:43,114-118)."""
    def settings(dll, ffmpeg, fps=100, bitrate_mbps=None, capture='ddagrab', encoder='nvenc'):
        cap = int(fps * 8 * 50_000 / 1e6)
        mbps = min(32, cap) if bitrate_mbps is None else bitrate_mbps
        if mbps > cap:
            raise ValueError('too high')
        return types.SimpleNamespace(fps=fps, bitrate_mbps=mbps, capture=capture, encoder=encoder)
    return types.SimpleNamespace(engine=types.SimpleNamespace(BridgeSettings=settings))


@pytest.mark.parametrize('preset', ['', 'latency', 'fps', 'quality'])
def test_shown_encoder_test_order_is_the_bridges_own(preset):
    flags = home.bridge_flags(preset)
    opts = bridge.parse_options(['--experimental-bridge'] + flags)
    real = [(s.fps, s.bitrate_mbps) for s in bridge.prewarm_candidates(_fake_engine(), opts, 'x.dll', 'ffmpeg.exe')]
    fps, mbps = home.BRIDGE_CHIPS.get(preset, home.BRIDGE_DEFAULT)
    assert home.bridge_tries(fps, mbps) == real


def test_home_start_on_an_integra_passes_the_chip(monkeypatch):
    api, s = _home(monkeypatch, integra_nodes())
    assert api.start({'preset': 'quality'})['ok'] is True
    assert api.start({'preset': ''})['ok'] is True
    # review 29 A: the chip only with the Integra's own bus name (the launcher then takes only that device)
    assert s.calls == [('bridge', ['--experimental-bridge', '--goggles', INTEGRA_BUS, '--fps=60',
                                   '--bridge-bitrate-mbps=24']),
                       ('bridge', ['--experimental-bridge'])]


def test_goggles_screen_start_takes_the_saved_chip():
    home.save_preset('fps')
    api, s = make_api(integra_nodes())
    assert api.start_bridge(False)['ok'] is True
    assert s.calls == [('bridge', ['--experimental-bridge', '--goggles', INTEGRA_BUS, '--fps=100',
                                   '--bridge-bitrate-mbps=24'])]
    home.save_preset('')
    api, s = make_api(integra_nodes())
    assert api.start_bridge(False)['ok'] is True and s.calls == [('bridge', ['--experimental-bridge'])]


# -- item 4: the chip is saved ---------------------------------------------------------------------------------------

class _Idle:
    def __init__(self, busy=False):
        self._busy = busy

    def busy(self):
        return self._busy


def test_chip_is_saved_in_the_window_block_and_read_back(program_settings_file):
    from gui import host
    api = home.HomeApi(_Idle(), host.Bus())
    assert api.get_settings()['settings']['preset'] == ''
    api.set_settings({'language': 'en'})
    r = api.set_settings({'preset': 'quality'})
    assert r['ok'] and r['settings'] == {'language': 'en', 'preset': 'quality', 'match_display': True}, r
    saved = json.loads(program_settings_file.read_text(encoding='utf-8'))
    assert saved['window'] == {'language': 'en', 'preset': 'quality'}
    assert (saved.get('options') or {}).get('preset') is None   # the autotune's own block is not touched
    assert home.HomeApi(_Idle(), host.Bus()).get_settings()['settings']['preset'] == 'quality'   # "a restart"
    assert api.set_settings({'preset': None})['settings']['preset'] == ''                     # Auto
    assert api.set_settings({'preset': 'ultra'})['error']['code'] == 'invalid'
    busy = home.HomeApi(_Idle(busy=True), host.Bus())
    assert busy.set_settings({'preset': 'fps'})['error']['code'] == 'busy'
    assert home.saved_preset() == ''


# -- item 1: what every chip sets (the sender's own plan) ---------------------------------------------------------------

def _row(plan):
    import eyepiece_pc
    enc = plan.pipelines[0].encoder
    return (plan.preset, plan.fps, plan.mbit, plan.vbv_frames, enc,
            eyepiece_pc.encoder_words(enc, plan.encoder_preset.get(enc, '')))   # review 29 M1: the sender's words


def _shown(row):
    return (row['preset'], row['fps'], row['mbit'], row['vbv_frames'], row['encoder'], row['encoder_preset'])


def test_quality_plan_rows_are_the_senders_own_plan(program_settings_file):
    import autotune
    from test_autotune_choice import _analysis
    # the autotune's settings.json: empty (program_settings_file: in tmp_path on every OS, conftest)
    a = _analysis('desktop')                            # one RTX 4080, 5120x1440 primary
    out = home.receiver_plan((), analysis=a)
    for preset in home.PRESETS:
        assert _shown(out['receiver'][preset]) == _row(autotune.plan(a, autotune.Options(preset=preset))), preset
    assert _shown(out['receiver']['latency']) == ('latency', 100, 30, 1, 'h264_nvenc', 'p1 ull')
    assert _shown(out['receiver']['fps']) == ('fps', 100, 30, 2, 'h264_nvenc', 'p1 ull')
    assert _shown(out['receiver']['quality']) == ('quality', 100, 50, 2, 'h264_nvenc', 'p4 ull')
    assert _shown(out['receiver']['']) == _shown(out['receiver']['latency'])
    assert out['auto'] == {'preset': 'latency', 'why': 'one_gpu'}
    assert out['step'] == {'fps': autotune.STEP_LOW_FPS, 'hot_c': autotune.STEP_HOT_C} == {'fps': 50, 'hot_c': 87}
    assert out['screen'] == {'width': 5120, 'height': 1440, 'refresh_hz': 120, 'fit': ['shrink', 'bars']}
    assert not any(r['may_step'] for r in out['receiver'].values())

    lap = home.receiver_plan((), analysis=_analysis('laptop'))   # Intel draws the screen, the RTX has no output
    assert lap['auto'] == {'preset': 'fps', 'why': 'hybrid'}
    assert lap['receiver']['quality']['may_step'] is True and lap['receiver']['fps']['may_step'] is False
    assert lap['screen']['fit'] == ['shrink']                    # 2560x1440 is 16:9 (2560 x 9 = 1440 x 16)
    # a preset in the settings file's options, or one the program was started with, is what Auto starts with
    program_settings_file.parent.mkdir(parents=True)
    program_settings_file.write_text('{"schema": 1, "options": {"preset": "quality"}}', encoding='utf-8')
    assert home.receiver_plan((), analysis=a)['auto'] == {'preset': 'quality', 'why': 'settings'}
    assert home.receiver_plan(('--preset', 'fps'), analysis=a)['auto'] == {'preset': 'fps', 'why': 'option'}


def test_screen_fit_codes():
    assert home.screen_fit(1920, 1080) == []
    assert home.screen_fit(3840, 2160) == ['shrink']
    assert home.screen_fit(1680, 1050) == ['bars']
    assert home.screen_fit(3440, 1440) == ['shrink', 'bars']


def test_quality_plan_answer(monkeypatch):
    from gui import host
    api = home.HomeApi(_Idle(), host.Bus())
    api._devices = types.SimpleNamespace(seen={'path': 'bridge', 'state': 'ready'})
    monkeypatch.setattr(home, 'receiver_plan', lambda base: 1 / 0)
    r = api.quality_plan('quality')
    assert r['ok'] and r['chosen'] == 'quality' and r['path'] == 'bridge' and r['receiver'] is None
    assert r['problem'] == 'The settings of this PC could not be read: division by zero'
    assert r['bridge'][''] == {'fps': 100, 'mbit': 32, 'tries': [[100, 32], [60, 24], [60, 16]]}
    assert r['bridge']['quality'] == {'fps': 60, 'mbit': 24, 'tries': [[60, 24], [60, 16]]}
    assert api.quality_plan('ultra')['error']['code'] == 'invalid'
    api._devices = None
    monkeypatch.setattr(home, 'receiver_plan', lambda base: {'receiver': {}, 'auto': {'preset': 'latency', 'why': 'x'}})
    r = api.quality_plan(None)
    assert r['path'] == 'receiver' and r['chosen'] == '' and r['auto']['preset'] == 'latency' and r['problem'] == ''


# -- item 2: the 'settings' event from the session's own lines ----------------------------------------------------------

def _events(kind='picture'):
    from gui import stream
    got = []
    ev = stream.Events(types.SimpleNamespace(_emit=lambda n, p: got.append((n, p))), kind)
    return ev, got


def _settings(got):
    return [p for n, p in got if n == 'settings']


def test_settings_event_follows_the_plan_and_its_steps(program_settings_file):   # F5: autotune's file in tmp, every OS
    import autotune
    from pathlib import Path
    from gui import stream
    from test_autotune_choice import _analysis
    plan = autotune.plan(_analysis('desktop'), autotune.Options(preset='quality'))
    tuning = [m for m in plan.messages if m.startswith('Automatic tuning:')]
    assert len(tuning) == 1
    ev, got = _events()
    ev.line(tuning[0])                                   # the sender logs it at its start (eyepiece_pc.load_plan)
    s = _settings(got)[-1]
    assert (s['path'], s['preset'], s['fps'], s['mbit'], s['encoder'], s['change']) == (
        'receiver', 'quality', 100, 50.0, 'h264_nvenc', None)
    # the first picture: the encoder that opened and the plan's buffer and encoder preset for it
    core = stream.LauncherCore()
    args = types.SimpleNamespace(on_stats=lambda line: None, on_picture=lambda *a: None, plan=plan)
    core._chain(args, ev)
    args.on_picture('ddagrab', 'h264_nvenc', 100, {'shown': 1})
    s = _settings(got)[-1]
    assert (s['vbv_frames'], s['encoder_preset'], s['capture'], s['fps'], s['mbit']) == (2, 'p4 ull', 'ddagrab', 100,
                                                                                          50.0)
    # the sender's step lines (formats: eyepiece_pc.py session(), checked against its source below)
    src = (Path(home.__file__).resolve().parents[1] / 'eyepiece-pc' / 'eyepiece_pc.py').read_text(encoding='utf-8')
    assert "'%s: %d fps %s Mbit/s -> %d fps %s Mbit/s, restarting the encoder in the same '" in src
    assert "'%s; bitrate %s -> %s Mbit/s, restarting the pipeline'" in src
    assert "'picture of %d bytes over the goggles\\' 1 MiB limit dropped (not sent, nor the pictures '" in src
    cap = ("picture of 1200000 bytes over the goggles' 1 MiB limit dropped (not sent, nor the pictures after it up to "
           "the next keyframe that fits)")
    ev.line('autotune step-down: 100 fps 50 Mbit/s -> 50 fps 50 Mbit/s, restarting the encoder in the same connection')
    s = _settings(got)[-1]
    assert (s['fps'], s['mbit'], s['vbv_frames']) == (50, 50.0, 2)
    assert s['change'] == {'why': 'step_down', 'from': {'fps': 100, 'mbit': 50.0}, 'to': {'fps': 50, 'mbit': 50.0}}
    ev.line(cap + ': 50 fps 50 Mbit/s -> 50 fps 45.0 Mbit/s, restarting the encoder in the same connection')
    assert _settings(got)[-1]['change']['why'] == 'idr_cap' and _settings(got)[-1]['mbit'] == 45.0
    ev.line('autotune step-up: 50 fps 45.0 Mbit/s -> 100 fps 45.0 Mbit/s, restarting the encoder in the same connection')
    assert _settings(got)[-1]['change']['why'] == 'step_up' and _settings(got)[-1]['fps'] == 100
    ev.line(cap + '; bitrate 45.0 -> 40.5 Mbit/s, restarting the pipeline')
    s = _settings(got)[-1]
    assert s['change'] == {'why': 'idr_cap', 'from': {'fps': 100, 'mbit': 45.0}, 'to': {'fps': 100, 'mbit': 40.5}}
    n = len(got)
    ev.line('fps avg | 99 sent | 98 shown')               # an ordinary line: nothing
    ev.line(tuning[0])                                   # a new round starts from the plan: no change shown
    assert len(_settings(got[n:])) == 1 and _settings(got)[-1]['change'] is None and _settings(got)[-1]['fps'] == 100


def test_settings_event_on_the_bridge():
    import bridge_goggles2 as bridge
    from pathlib import Path
    from gui import stream
    assert stream.PREWARM_TEXTS == {'bridge_fallback': bridge.PREWARM_FALLBACK_TEXT,
                                    'bridge_slow': bridge.PREWARM_SLOW_TEXT}
    src = Path(bridge.__file__).read_text(encoding='utf-8')
    assert "say('%s: %s at %d fps, %d Mbps, %s + %s. %s'" in src
    ev, got = _events('bridge')
    ev.line(bridge.PREWARM_FALLBACK_TEXT % (100, 32, 60, 24))
    ev.line('%s: %s at %d fps, %d Mbps, %s + %s. %s' % ('DJI Goggles Integra', 'picture', 60, 24, 'ddagrab', 'nvenc',
                                                        'Reads the identity first.'))
    s = _settings(got)[-1]
    assert (s['path'], s['fps'], s['mbit'], s['capture'], s['encoder'], s['preset']) == (
        'bridge', 60, 24.0, 'ddagrab', 'nvenc', None)
    assert s['change'] == {'why': 'bridge_fallback', 'from': {'fps': 100, 'mbit': 32.0}, 'to': {'fps': 60, 'mbit': 24.0}}
    assert [p['step_id'] for n, p in got if n == 'status'] == ['looking']   # the plan line's step, as before
    ev.line(bridge.PREWARM_SLOW_TEXT % (100, 24, 60, 16))
    assert _settings(got)[-1]['change']['why'] == 'bridge_slow'
