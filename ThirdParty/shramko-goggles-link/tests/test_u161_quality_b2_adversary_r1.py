"""Review 29, lane u161-quality stage B2 (manual settings), round 1: goggles-safety adversary tests.

OPEN-path tests (prefix test_open_) FAIL on the reviewed head 3ba5b90 because of the path they show and pass once it
is closed. GUARD tests (prefix test_guard_) pin paths that are closed on 3ba5b90 (they pass there). One harness
control (test_harness_control_) passes and shows the fakes, the temp settings file and the argv capture work.

Fakes only: synthetic PnP nodes (tests/fake_pnp via test_gui_goggles.integra_nodes), a fake session, a temp settings
file (raw JSON text where a corrupt number is needed: Python's json reads NaN, Infinity and 1e309 = inf), the pure
autotune.limits(). No launcher run, no goggles, no adb, no USB, no headless page.

Run from anywhere:
  set GGL_LANE=<another checkout>   (default: this checkout)
  C:/dev/ggl-wt/venv313/Scripts/python.exe -X utf8 -m pytest -q -p no:cacheprovider \
      C:/dev/ggl-wt/review-29/quality/test_u161_quality_b2_adversary_r1.py --rootdir C:/dev/ggl-wt/u161-quality
"""
import itertools
import json
import math
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get('GGL_LANE') or Path(__file__).resolve().parents[1])   # this checkout (lead 29)
sys.path[:0] = [str(ROOT), str(ROOT / 'orchestrator'), str(ROOT / 'eyepiece-pc'), str(ROOT / 'tests')]

import shramko_goggles_link as sl  # noqa: E402,F401  (import only: puts orchestrator/ and eyepiece-pc/ on sys.path)
import autotune  # noqa: E402
import bridge_goggles2 as bridge  # noqa: E402
import settings as settings_mod  # noqa: E402
import winpnp  # noqa: E402
from gui import home, i18n  # noqa: E402
from test_gui_goggles import INTEGRA_BUS, integra_nodes  # noqa: E402
from test_gui_u161_integra import _home  # noqa: E402

REC_OK = {'fps': 100, 'mbit': 60, 'vbv_frames': 2, 'keyframe_s': 3, 'encoder': 'h264_nvenc', 'capture': 'ddagrab'}
BR_OK = {'fps': 100, 'mbit': 40, 'encoder': 'nvenc', 'capture': 'ddagrab'}
IDR_BITS = 8 * (1 << 20)      # stage A section 4: Mbit/s x buffer / fps <= 1 MiB a picture (50 fps worst case)


# -- isolation: never the owner's settings.json (this file runs outside tests/, so tests/conftest.py is not loaded) --

@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    real = settings_mod.settings_path()
    before = real.stat().st_mtime_ns if real.exists() else None
    base = tmp_path / 'ggl-settings'
    real_i18n = i18n.settings_path
    monkeypatch.setattr(i18n, 'settings_path', lambda b=None: real_i18n(base if b is None else b))
    monkeypatch.setattr(settings_mod, 'settings_path', lambda: base / i18n.SETTINGS_FILE)
    # an RTX PC without AMD (raising=False: on code without pc_encoders the tests fail, not this fixture)
    monkeypatch.setattr(home, 'pc_encoders', lambda *a, **k: ['h264_nvenc', 'libx264'], raising=False)
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setitem(winpnp.SELECT, 'bus_name', None)
    monkeypatch.setitem(winpnp.SELECT, 'port', None)
    yield base / i18n.SETTINGS_FILE
    after = real.stat().st_mtime_ns if real.exists() else None
    assert after == before, 'the owner settings file was touched by this test'


def _raw(path, text):
    """A hand-edited / corrupt settings file, written as text (json.dump cannot write 1e309)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


# -- harness control: passes on 3ba5b90 ------------------------------------------------------------------------------

def test_harness_control_valid_manual_values_saved_limited_unchanged_pinned_and_reset(own_settings, monkeypatch):
    """The window saves the top of every section 4 range, the sender's limits() keeps them, the Integra start carries
    the manual bridge flags only with --goggles <its bus name>, and Back to defaults clears everything."""
    api, s = _home(monkeypatch, integra_nodes())
    r = api.set_settings({'manual': {'receiver': REC_OK, 'bridge': BR_OK}})
    assert r.get('ok') is True and r['manual']['on'] is True, r
    opts = settings_mod.load(own_settings)['options']
    lim = autotune.limits(autotune.Options(**{k: opts[k] for k in ('fps', 'mbit', 'vbv_frames', 'keyframe_s')}))
    assert (lim.fps, lim.mbit, lim.vbv_frames, lim.keyframe_s) == (100, 60, 2, 3), lim
    assert api.start({'preset': 'fps'}).get('ok') is True
    argv = s.calls[-1][1]
    assert argv[:3] == ['--experimental-bridge', '--goggles', INTEGRA_BUS], argv
    assert {'--fps=100', '--bridge-bitrate-mbps=40', '--encoder=nvenc', '--capture=ddagrab'} <= set(argv), argv
    r = api.set_settings({'manual': None})
    assert r.get('ok') is True and r['manual']['on'] is False, r
    data = json.loads(own_settings.read_text(encoding='utf-8'))
    assert all(v is None for v in data['options'].values()), data
    assert not any(k.startswith('bridge_') for k in data.get('window', {})), data


# -- OPEN A1: a corrupt number in the autotune options makes Back to defaults fail and leave it behind --------------

@pytest.mark.parametrize('token', ['NaN', '1e309'])
@pytest.mark.parametrize('field', ['keyframe_s', 'vbv_frames', 'fps'])
def test_open_a1_back_to_defaults_clears_a_corrupt_number_in_the_file(own_settings, monkeypatch, field, token):
    """settings._clean_option: `value <= 0` is False for NaN and int(NaN) / int(inf) raise, so settings.load ("never
    raises") raises; reset_manual = settings.update = load -> change -> save never gets to write. The window promises
    "Back to defaults returns the automatic settings"; on 3ba5b90 it answers invalid / not_saved and the value stays."""
    _raw(own_settings, '{"schema": 1, "options": {"%s": %s, "mbit": 30}, "window": {"language": "en"}}'
         % (field, token))
    api, _s = _home(monkeypatch, integra_nodes())
    r = api.set_settings({'manual': None})
    assert r.get('ok') is True, r
    data = json.loads(own_settings.read_text(encoding='utf-8'))
    assert all(v is None for v in data['options'].values()), data['options']
    autotune.options_from_settings(autotune.Options(), own_settings)     # the sender reads the file again


# -- OPEN A2: NaN / Infinity in the quality_plan answer: the page cannot parse it (no plan, no Home mark) -----------

@pytest.mark.parametrize('token', ['NaN', '1e309'])
def test_open_a2_quality_plan_and_save_answers_stay_json_with_a_corrupt_mbit(own_settings, monkeypatch, token):
    """settings._clean_option keeps mbit NaN / inf (float() of it); manual_values hands the raw value to quality_plan;
    gui/host.py:479 json.dumps(out) writes NaN / Infinity, which the page's fetch(..).then(r => r.json()) (host.py:166)
    rejects; picture.html load() swallows it (.catch(() => {})): no rows, no manual form, no Home mark although the
    sender runs a hand-edited value. The answers must be strict JSON."""
    _raw(own_settings, '{"schema": 1, "options": {"mbit": %s}}' % token)
    monkeypatch.setattr(home, 'receiver_plan', lambda *a, **k: {'encoders': None})     # no PC read: data only
    api, _s = _home(monkeypatch, integra_nodes())
    r = api.quality_plan('')
    assert r.get('ok') is True, r
    json.dumps(r, allow_nan=False)
    r = api.set_settings({'manual': {'bridge': BR_OK}})          # the save answer carries manual_state() too
    assert r.get('ok') is True, r
    json.dumps(r, allow_nan=False)


# -- OPEN A3: the server takes a bridge encoder this PC does not have (the page offers only this PC's) ------------

def test_open_a3_bridge_encoder_this_pc_lacks_is_refused_like_the_receiver_one(own_settings, monkeypatch):
    """validate_manual checks rec['encoder'] against pc_encoders() but not the bridge's; manual_ranges cuts the bridge
    list to this PC ('h264_' + e in encoders). A stale page or any caller of set_settings stores amf on an RTX PC and
    every Integra start then gets --encoder=amf (the bridge's choose_settings refuses it before the engine: a start
    that fails, nothing reaches the goggles)."""
    api, _s = _home(monkeypatch, integra_nodes())
    assert api.set_settings({'manual': {'receiver': dict(REC_OK, encoder='h264_amf')}}).get('ok') is False   # as is
    r = api.set_settings({'manual': {'bridge': {'encoder': 'amf'}}})
    assert r.get('ok') is False, r
    assert home.saved_bridge_manual().get('encoder') is None


# -- GUARDS: closed on 3ba5b90 -----------------------------------------------------------------------------------------

def test_guard_bridge_flags_never_carry_the_frame_cap_or_vbv_and_stay_in_the_bridge_choices(own_settings):
    B = home.MANUAL_FIELDS['bridge']
    assert set(B) == {'fps', 'mbit', 'encoder', 'capture'}
    for preset in ('',) + home.PRESETS:
        for fps, mbit, enc, cap in itertools.product((None,) + B['fps'], (None,) + B['mbit'], (None,) + B['encoder'],
                                                     (None,) + B['capture']):
            out = home.bridge_flags(preset, {'fps': fps, 'mbit': mbit, 'encoder': enc, 'capture': cap})
            assert {a.split('=')[0] for a in out} <= {'--fps', '--bridge-bitrate-mbps', '--encoder', '--capture'}
            f = [int(a.split('=')[1]) for a in out if a.startswith('--fps=')]
            m = [int(a.split('=')[1]) for a in out if a.startswith('--bridge-bitrate-mbps=')]
            if f:
                assert f[0] in bridge.FPS_CHOICES and f[0] in (60, 100), out
                assert m[0] in bridge.BITRATE_CHOICES and m[0] <= home.bridge_cap(f[0]), out
    # a hand-edited window block: off-range values and keys the window never writes are not passed
    _raw(own_settings, '{"schema": 1, "window": {"bridge_fps": 75, "bridge_mbit": 1000, "bridge_encoder": "x",'
         ' "bridge_capture": "gdigrab", "bridge_frame_bytes": 65000, "bridge_vbv_bits": 900000}}')
    assert home.bridge_flags('', home.saved_bridge_manual()) == []
    _raw(own_settings, '{"schema": 1, "window": {"bridge_fps": 60, "bridge_mbit": 40}}')
    assert home.bridge_flags('', home.saved_bridge_manual()) == ['--fps=60', '--bridge-bitrate-mbps=24']


def test_guard_limits_keeps_every_offered_value_and_cuts_a_hand_edited_buffer_and_keyframe():
    R = home.MANUAL_FIELDS['receiver']
    for fps, mbit, vbv, kf in itertools.product(R['fps'], R['mbit'], R['vbv_frames'], R['keyframe_s']):
        lim = autotune.limits(autotune.Options(fps=fps, mbit=mbit, vbv_frames=vbv, keyframe_s=kf))
        assert (lim.fps, lim.mbit, lim.vbv_frames, lim.keyframe_s) == (fps, mbit, vbv, kf)
    for preset in (None,) + tuple(autotune.PRESETS):                   # the presets' own numbers stay too
        p = autotune.PRESETS.get(preset or 'latency')
        lim = autotune.limits(autotune.Options(preset=preset))
        assert (lim.vbv_frames, lim.keyframe_s) == (p['vbv_frames'], p['keyframe_s'])
    for mbit in (60, 20, 1.5):
        lim = autotune.limits(autotune.Options(mbit=mbit, vbv_frames=500, keyframe_s=10 ** 6))
        assert lim.mbit * 1e6 * lim.vbv_frames / 50 <= IDR_BITS and lim.keyframe_s == 3, lim
    lim = autotune.limits(autotune.Options(mbit=float('inf'), vbv_frames=9))      # inf survives load: capped to 60
    assert lim.mbit == 60 and math.isfinite(lim.mbit) and lim.mbit * 1e6 * lim.vbv_frames / 50 <= IDR_BITS


def test_guard_manual_save_refused_while_a_session_runs_file_unchanged(own_settings, monkeypatch):
    api, s = _home(monkeypatch, integra_nodes())
    assert api.set_settings({'manual': {'receiver': REC_OK}}).get('ok') is True
    before = own_settings.read_bytes()
    s._busy = True
    for v in ({'receiver': dict(REC_OK, mbit=20)}, {'bridge': BR_OK}, None):
        r = api.set_settings({'manual': v})
        assert r.get('ok') is False and r['error']['code'] == 'busy', r
    assert own_settings.read_bytes() == before
    assert not [c for c in s.calls if c[0] != 'clean_stop'], s.calls       # a save starts nothing
