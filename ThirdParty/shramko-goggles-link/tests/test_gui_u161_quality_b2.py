"""u161-quality stage B2: manual settings (stage A section 4) and the round-2 minors r2-m2 (review 29).

Fakes only (tests/fake_pnp nodes, a fake session, a temp settings file). No launcher run, no adb, no USB, no goggles.
The page side (headless Edge) is in test_gui_u161_quality_page.py.
"""
import json
import re
import types
from pathlib import Path

import pytest

import shramko_goggles_link as sl
import autotune
import bridge_goggles2 as bridge
import eyepiece_pc
import settings as settings_mod
import winpnp
from gui import home, i18n
from test_autotune_choice import _analysis
from test_gui_goggles import FakeSession, INTEGRA_BUS, integra_nodes, make_api
from test_gui_u161_integra import _home

UI = Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'i18n'
REC_OK = {'fps': 50, 'mbit': 22.5, 'vbv_frames': 1, 'keyframe_s': 2, 'encoder': 'h264_nvenc', 'capture': 'ddagrab'}
BR_OK = {'fps': 100, 'mbit': 40, 'encoder': 'nvenc', 'capture': 'ddagrab'}


@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    real = settings_mod.settings_path()
    before = real.stat().st_mtime_ns if real.exists() else None
    base = tmp_path / 'ggl-settings'
    real_i18n = i18n.settings_path
    monkeypatch.setattr(i18n, 'settings_path', lambda b=None: real_i18n(base if b is None else b))
    monkeypatch.setattr(settings_mod, 'settings_path', lambda: base / i18n.SETTINGS_FILE)
    # an RTX PC (raising=False: a negative control on the code before B2 fails in the tests, not in this fixture)
    monkeypatch.setattr(home, 'pc_encoders', lambda *a, **k: ['h264_nvenc', 'libx264'], raising=False)
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setitem(winpnp.SELECT, 'bus_name', None)
    monkeypatch.setitem(winpnp.SELECT, 'port', None)
    yield base / i18n.SETTINGS_FILE
    after = real.stat().st_mtime_ns if real.exists() else None
    assert after == before, 'the owner settings file was touched by this test'


@pytest.fixture
def logs(monkeypatch):
    got = []
    monkeypatch.setattr(sl, 'log_only', lambda text: got.append(text))
    return got


def _api(busy=False, seen=None):
    api = home.HomeApi(FakeSession(busy=busy), types.SimpleNamespace(last={}, emit=lambda *a: None))
    api._devices = types.SimpleNamespace(seen=seen or {})
    return api


def _file(path):
    return path.read_bytes() if path.exists() else None


# -- r2-m2: a bridge device without a USB name: said, not dropped silently --------------------------------------------

def test_r2m2_goggles_screen_no_bus_name_says_why_in_the_run_log(logs):
    home.save_preset('quality')
    api, s = make_api(integra_nodes(bus=''))
    api.start_bridge(True)
    assert not [a for c in s.calls for a in c[1] if a.startswith(('--fps', '--bridge-bitrate'))], s.calls
    assert logs == [home.UNPINNED_LOG], logs
    logs.clear()
    api, s = make_api(integra_nodes())                     # named: the chip goes, no such line
    api.start_bridge(False)
    assert '--fps=60' in s.calls[-1][1] and logs == [], (s.calls, logs)


def test_r2m2_home_no_bus_name_says_why_in_the_run_log(monkeypatch, logs):
    api, s = _home(monkeypatch, integra_nodes(bus=''))
    api.start({'preset': 'quality'})
    if s.calls:                                            # Home started the bridge: without the chip, and said why
        assert not [a for a in s.calls[-1][1] if a.startswith(('--fps', '--bridge-bitrate'))], s.calls
        assert logs == [home.UNPINNED_LOG], logs
    else:                                                  # Home sent it to the risk box: nothing started, no chip
        assert logs == [], logs
    logs.clear()
    api, s = _home(monkeypatch, integra_nodes())
    api.start({'preset': 'quality'})
    assert '--fps=60' in s.calls[-1][1] and home.UNPINNED_LOG not in logs


def test_r2m2_quality_plan_says_when_a_bridge_device_has_no_name(monkeypatch):
    monkeypatch.setattr(home, 'receiver_plan', lambda base: {'receiver': {}, 'auto': None})
    assert _api(seen={'path': 'bridge', 'bus_name': ''}).quality_plan('')['named'] is False
    assert _api(seen={'path': 'bridge', 'bus_name': INTEGRA_BUS}).quality_plan('')['named'] is True
    assert _api(seen={'path': 'receiver', 'bus_name': 'Goggles3-X'}).quality_plan('')['named'] is None


# -- B2: only the section 4 fields and values ---------------------------------------------------------------------------

def test_b2_ranges_are_section_4_and_never_the_bridge_frame_cap():
    f = home.MANUAL_FIELDS
    assert f == {
        'receiver': {'fps': (50, 100), 'mbit': (20, 22.5, 25, 30, 35, 40, 45, 50, 55, 60), 'vbv_frames': (1, 2),
                     'keyframe_s': (1, 2, 3), 'encoder': ('h264_nvenc', 'h264_amf', 'h264_qsv', 'libx264'),
                     'capture': ('ddagrab', 'gdigrab')},
        'bridge': {'fps': (60, 100), 'mbit': (8, 10, 12, 16, 20, 24, 30, 32, 40), 'encoder': ('nvenc', 'amf'),
                   'capture': ('ddagrab', 'gfxcapture')}}
    # every receiver field is an autotune option the sender reads from the file; every value is one it takes
    assert set(f['receiver']) <= set(settings_mod.OPTION_KEYS)
    assert set(f['receiver']['fps']) <= set(eyepiece_pc.ALLOWED_FPS)
    assert max(f['receiver']['mbit']) == autotune.MAX_MBIT
    assert set(f['receiver']['encoder']) <= set(eyepiece_pc.ALL_ENCODERS)
    assert set(f['receiver']['capture']) <= set(eyepiece_pc.ALL_CAPTURES)
    assert max(f['receiver']['keyframe_s']) == autotune.MAX_KEYFRAME_S
    # the bridge: its own parser's choices; nothing about its frame cap or VBV (the value that can strand the goggles)
    assert set(f['bridge']['fps']) <= set(bridge.FPS_CHOICES)
    assert set(f['bridge']['mbit']) <= set(bridge.BITRATE_CHOICES)
    assert set(f['bridge']['encoder']) <= set(bridge.ENCODERS) and set(f['bridge']['capture']) <= set(bridge.CAPTURES)
    assert set(f['bridge']) == {'fps', 'mbit', 'encoder', 'capture'}
    words = ' '.join(k for g in f.values() for k in g) + ' ' + ' '.join(home.BRIDGE_WINDOW_KEYS.values())
    assert not re.search(r'frame_bytes|vbv_bits|max_frame|threads|bframes|refs|size|framing|profile|idr', words)


@pytest.mark.parametrize('manual', [
    {'receiver': {'mbit': 'abc'}},                     # free text
    {'receiver': {'mbit': 70}}, {'receiver': {'mbit': 10}}, {'receiver': {'fps': 75}}, {'receiver': {'fps': True}},
    {'receiver': {'vbv_frames': 3}}, {'receiver': {'keyframe_s': 5}}, {'receiver': {'capture': 'x11grab'}},
    {'receiver': {'frame_bytes': 56000}}, {'bridge': {'max_frame_bytes': 56000}}, {'other': {}}, 'x', {},
    {'receiver': {'encoder': 'h264_amf'}},             # not on this PC (an RTX PC)
    {'receiver': {'encoder': 'libx264', 'fps': 100}},  # x264 runs at 50
    {'bridge': {'fps': 75}}, {'bridge': {'mbit': 40}},  # 40 Mbit/s needs 100 fps chosen here
    {'bridge': {'mbit': 32, 'fps': 60}}, {'bridge': {'encoder': 'h264_qsv'}}, {'bridge': {'capture': 'gdigrab'}},
])
def test_b2_a_value_outside_the_ranges_is_refused_before_anything_is_written(own_settings, manual):
    home.save_preset('fps')
    before = _file(own_settings)
    r = _api().set_settings({'manual': manual})
    assert r['ok'] is False and r['error']['code'] == 'invalid' and r['error']['text'], r
    assert _file(own_settings) == before


def test_b2_valid_values_land_in_the_autotune_options_and_the_window_block(own_settings):
    i18n.save('pl')
    home.save_preset('quality')
    r = _api().set_settings({'manual': {'receiver': REC_OK, 'bridge': BR_OK}})
    assert r['ok'] is True and r['manual']['on'] is True, r
    data = settings_mod.load(own_settings)
    assert {k: data['options'][k] for k in REC_OK} == REC_OK
    assert {k: data['window'].get('bridge_' + k) for k in BR_OK} == BR_OK
    assert (data['window']['language'], data['window']['preset']) == ('pl', 'quality')     # kept
    # the sender reads them (its command line still first) and keeps them through limits()
    o, _ = autotune.options_from_settings(autotune.Options())
    lim = autotune.limits(o)
    assert (lim.fps, lim.mbit, lim.vbv_frames, lim.keyframe_s, lim.encoder, lim.capture) == (
        50, 22.5, 1, 2, 'h264_nvenc', 'ddagrab')
    # Auto again for one group: only that group changes
    r = _api().set_settings({'manual': {'bridge': {}}})
    assert r['manual']['values']['bridge'] == {k: None for k in BR_OK} and r['manual']['on'] is True
    assert settings_mod.load(own_settings)['options']['mbit'] == 22.5


def test_b2_back_to_defaults_nulls_every_option_and_the_bridge_values(own_settings):
    i18n.save('uk')
    home.save_preset('latency')
    assert settings_mod.save({'options': {'preset': 'fps', 'monitor': '2', 'mbit': 30.0, 'keyframe_s': 3},
                              'tuning_cache': {'k': {'mbit': 30}},
                              'window': dict(settings_mod.load(own_settings)['window'], bridge_fps=60, bridge_mbit=16)},
                             own_settings)
    r = _api().set_settings({'manual': None})
    assert r['ok'] is True and r['manual']['on'] is False, r
    data = settings_mod.load(own_settings)
    assert data['options'] == {k: None for k in settings_mod.OPTION_KEYS}
    assert not [k for k in data['window'] if k.startswith('bridge_')]
    assert (data['window']['language'], data['window']['preset'], data['tuning_cache']) == (
        'uk', 'latency', {'k': {'mbit': 30}})


def test_b2_refused_while_a_session_runs(own_settings):
    r = _api(busy=True).set_settings({'manual': {'receiver': REC_OK}})
    assert (r['ok'], r['error']['code']) == (False, 'busy') and not own_settings.exists()
    assert _api(busy=True).set_settings({'manual': None})['error']['code'] == 'busy'


# -- B2: manual values and the chip never conflict silently: the manual value wins, Auto follows the chip --------------

def test_b2_goggles3_manual_values_win_over_the_chip_in_the_senders_own_plan():
    assert _api().set_settings({'manual': {'receiver': {'mbit': 22.5, 'vbv_frames': 1}}})['ok'] is True
    rows = home.receiver_plan((), analysis=_analysis('desktop'))['receiver']
    assert (rows['quality']['fps'], rows['quality']['mbit'], rows['quality']['vbv_frames']) == (100, 22.5, 1)
    assert (rows['fps']['mbit'], rows['latency']['mbit']) == (22.5, 22.5)          # Auto fields follow the chip
    assert _api().set_settings({'manual': {'receiver': {'fps': 50}}})['ok'] is True
    rows = home.receiver_plan((), analysis=_analysis('desktop'))['receiver']
    assert {r['fps'] for r in rows.values()} == {50} and rows['quality']['mbit'] == 50   # the chip's Mbit/s again


def test_b2_bridge_manual_values_win_over_the_chip_and_the_bridge_takes_every_combination():
    for preset in ('',) + home.PRESETS:
        for fps in (None,) + home.MANUAL_FIELDS['bridge']['fps']:
            for mbit in (None,) + home.MANUAL_FIELDS['bridge']['mbit']:
                man = {'fps': fps, 'mbit': mbit, 'encoder': 'amf', 'capture': 'gfxcapture'}
                try:
                    home.validate_manual({'bridge': man})
                except ValueError:
                    continue
                flags = home.bridge_flags(preset, man)
                opts = bridge.parse_options(flags)                    # the bridge's own parser takes them all
                assert opts['encoder'] == 'amf' and opts['capture'] == 'gfxcapture'
                if not (preset or fps or mbit):                            # Auto, nothing by hand: the bridge's own
                    assert (opts['fps'], opts['bitrate_mbps']) == (None, None)
                    continue
                assert opts['fps'] in bridge.FPS_CHOICES and opts['bitrate_mbps'] <= opts['fps'] * 8 * 50_000 / 1e6
                if fps:
                    assert opts['fps'] == fps                              # manual wins
                if mbit:
                    assert opts['bitrate_mbps'] == mbit
                if not fps and preset:
                    assert opts['fps'] == home.BRIDGE_CHIPS[preset][0]     # Auto follows the chip
    # Lowest latency (100 fps 32) with 60 fps by hand: 32 does not fit 60 fps, the bridge's own 24 comes instead
    assert home.bridge_flags('latency', {'fps': 60}) == ['--fps=60', '--bridge-bitrate-mbps=24']
    assert home.bridge_flags('', {}) == [] and home.bridge_flags('quality', {}) == ['--fps=60', '--bridge-bitrate-mbps=24']
    assert home.bridge_plan({'fps': 60})['latency'] == {'fps': 60, 'mbit': 24, 'tries': [[60, 24], [60, 16]]}


def test_b2_bridge_manual_values_reach_a_named_bridge_start_only(monkeypatch, logs):
    home.save_preset('latency')
    assert _api().set_settings({'manual': {'bridge': {'fps': 60, 'mbit': 16, 'capture': 'gfxcapture'}}})['ok'] is True
    want = ['--fps=60', '--bridge-bitrate-mbps=16', '--capture=gfxcapture']
    api, s = make_api(integra_nodes())
    api.start_bridge(False)
    assert s.calls[-1][1] == ['--experimental-bridge', '--goggles', INTEGRA_BUS] + want, s.calls
    api, s = _home(monkeypatch, integra_nodes())
    api.start({'preset': 'latency'})
    assert s.calls[-1][1] == ['--experimental-bridge', '--goggles', INTEGRA_BUS] + want, s.calls
    api, s = make_api(integra_nodes(bus=''))                # no USB name: nothing by hand either, and said why
    api.start_bridge(True)
    assert not [a for a in s.calls[-1][1] if a.startswith(('--fps', '--bridge', '--capture', '--encoder'))]
    assert logs == [home.UNPINNED_LOG]


def test_b2_quality_plan_carries_the_manual_block_and_the_bridge_rows(monkeypatch):
    monkeypatch.setattr(home, 'receiver_plan', lambda base: {'receiver': {}, 'auto': None,
                                                             'encoders': ['h264_nvenc', 'libx264']})
    r = _api(seen={'path': 'bridge', 'bus_name': INTEGRA_BUS}).quality_plan('')
    assert r['manual']['on'] is False and 'encoders' not in r
    assert r['manual']['ranges']['receiver']['encoder'] == ['h264_nvenc', 'libx264']
    assert r['manual']['ranges']['bridge']['encoder'] == ['nvenc']
    assert _api().set_settings({'manual': {'bridge': {'fps': 60}}})['ok'] is True
    r = _api(seen={'path': 'bridge', 'bus_name': INTEGRA_BUS}).quality_plan('latency')
    assert r['manual']['on'] is True and r['manual']['values']['bridge']['fps'] == 60
    assert (r['bridge']['latency']['fps'], r['bridge']['latency']['mbit']) == (60, 24)


# -- B2: the sender cuts a hand-edited file's unsafe buffer / keyframe period (stage A section 4: nothing did) --------

def test_b2_sender_limits_cut_a_hand_edited_buffer_and_keyframe_period():
    lim = autotune.limits(autotune.Options(preset='quality', mbit=60, vbv_frames=40, keyframe_s=10))
    assert (lim.vbv_frames, lim.keyframe_s) == (6, 3), lim          # 60 Mbit/s x 6 / 50 fps = 7.2 Mbit <= 1 MiB
    assert any('picture buffer of 40' in n for n in lim.notes) and any('every 10 s' in n for n in lim.notes)
    ok = autotune.limits(autotune.Options(preset='quality', mbit=60, vbv_frames=2, keyframe_s=3))
    assert (ok.vbv_frames, ok.keyframe_s, ok.notes) == (2, 3, [])
    for name in autotune.PRESETS:                                     # the presets themselves are untouched
        d = autotune.limits(autotune.Options(preset=name))
        assert (d.vbv_frames, d.keyframe_s, d.notes) == (autotune.PRESETS[name]['vbv_frames'], 1, [])


# -- texts ------------------------------------------------------------------------------------------------------------

B2_KEYS = ['py.home.manual_shape', 'py.home.manual_value', 'py.home.manual_no_encoder', 'py.home.manual_x264_fps',
           'py.home.manual_vbv', 'py.home.manual_bridge_mbit', 'py.home.manual_not_saved', 'picture.manual_on_note',
           'picture.bridge_no_name', 'picture.manual', 'picture.manual_warning', 'picture.manual_wins',
           'picture.manual_kept', 'picture.manual_save', 'picture.manual_reset', 'picture.man_fps', 'picture.man_mbit',
           'picture.man_buffer', 'picture.man_keyframe', 'picture.man_encoder', 'picture.man_capture',
           'picture.man_hint_mbit', 'picture.man_hint_buffer', 'picture.man_hint_keyframe', 'picture.man_hint_x264',
           'picture.man_hint_gdigrab', 'picture.man_hint_bridge_mbit', 'picture.man_hint_gfxcapture',
           'picture.man_by_hand', 'picture.man_saved', 'picture.man_reset_done', 'picture.man_not_saved',
           'home.manual_on', 'home.manual_where', 'picture.manual_g3', 'picture.manual_bridge']


def test_b2_texts_in_four_languages_same_placeholders():
    tables = {c: json.loads((UI / (c + '.json')).read_text(encoding='utf-8')) for c in ('en', 'ru', 'uk', 'pl')}
    assert tables['en']['picture.manual_warning'] == ('If a value is wrong the goggles may show nothing. Back to '
                                                      'defaults returns the automatic settings.')
    for k in B2_KEYS:
        ph = set(re.findall(r'\{\w+\}', tables['en'][k]))
        for c in ('ru', 'uk', 'pl'):
            assert set(re.findall(r'\{\w+\}', tables[c][k])) == ph, (c, k)
            if not k.startswith('picture.manual_') or k in ('picture.manual_warning', 'picture.manual_wins',
                                                            'picture.manual_kept', 'picture.manual_on_note'):
                if 'DJI' not in tables['en'][k] or len(tables['en'][k]) > 30:
                    assert tables[c][k] != tables['en'][k], (c, k)
