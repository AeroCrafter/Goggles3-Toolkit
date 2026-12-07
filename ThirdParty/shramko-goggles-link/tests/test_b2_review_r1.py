"""Review 29, lane u161-quality stage B2 (manual settings), round 1: reviewer's failing tests (head 3ba5b90).

Each test here FAILS on 3ba5b90 and names one finding of b2-review-r1.md:
- R1 (minor): Back to defaults does not recover a hand-edited settings file with a non-finite number (`NaN`,
  `1e999`: Python's json reads them) in a whole-number option: `settings.load` raises inside `update`, set_settings
  answers 'invalid' with Python's English text and the file keeps the bad value. The warning promises "Back to
  defaults returns the automatic settings".
- R2 (minor): the bridge encoder is not checked against this PC (the Goggles 3 one is): `amf` on an RTX-only PC is
  saved and reaches the bridge as `--encoder=amf`; the page offers only this PC's ones, the API does not refuse.
- R3 (minor, open point 2): the sender-diff guard accepts one top-level line right after `limits` (and right after
  `MAX_KEYFRAME_S`): `MAX_MBIT = 80` added there passes it, and limits() reads MAX_MBIT at call time.

Fakes only (a temp settings file, a fake session). No launcher run, no adb, no USB, no goggles.

  set GGL_LANE=<another checkout>   (default: this checkout)
  C:/dev/ggl-wt/venv313/Scripts/python.exe -X utf8 -m pytest -q -p no:cacheprovider \
      C:/dev/ggl-wt/review-29/quality/test_b2_review_r1.py --rootdir C:/dev/ggl-wt/u161-quality
"""
import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(os.environ.get('GGL_LANE') or Path(__file__).resolve().parents[1])   # this checkout (lead 29)
sys.path[:0] = [str(ROOT), str(ROOT / 'orchestrator'), str(ROOT / 'eyepiece-pc'), str(ROOT / 'tests')]

import shramko_goggles_link  # noqa: E402,F401  (import only: puts orchestrator/ and eyepiece-pc/ on sys.path)
import settings as settings_mod  # noqa: E402
from gui import home, i18n  # noqa: E402
from test_gui_goggles import FakeSession  # noqa: E402


# -- isolation: never the owner's settings.json (this file runs outside tests/, so tests/conftest.py is not loaded) --
@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    real = settings_mod.settings_path()
    before = real.stat().st_mtime_ns if real.exists() else None
    base = tmp_path / 'ggl-settings'
    real_i18n = i18n.settings_path
    monkeypatch.setattr(i18n, 'settings_path', lambda b=None: real_i18n(base if b is None else b))
    monkeypatch.setattr(settings_mod, 'settings_path', lambda: base / i18n.SETTINGS_FILE)
    monkeypatch.setattr(home, 'pc_encoders', lambda *a, **k: ['h264_nvenc', 'libx264'], raising=False)  # RTX PC
    yield base / i18n.SETTINGS_FILE
    after = real.stat().st_mtime_ns if real.exists() else None
    assert after == before, 'the owner settings file was touched by this test'


def _api():
    api = home.HomeApi(FakeSession(busy=False), types.SimpleNamespace(last={}, emit=lambda *a: None))
    api._devices = types.SimpleNamespace(seen={})
    return api


# -- R1 ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('bad', ['"vbv_frames": NaN', '"keyframe_s": 1e999', '"fps": Infinity'])
def test_r1_back_to_defaults_recovers_a_hand_edited_file_with_a_non_finite_number(own_settings, bad):
    own_settings.parent.mkdir(parents=True, exist_ok=True)
    own_settings.write_text('{"schema": 1, "options": {"mbit": 30, %s}, "window": {"language": "pl"}}' % bad,
                            encoding='utf-8')
    r = _api().set_settings({'manual': None})
    assert r['ok'] is True, r                       # 3ba5b90: 'invalid' "cannot convert float NaN to integer" ...
    data = settings_mod.load(own_settings)
    assert data['options'] == {k: None for k in settings_mod.OPTION_KEYS}
    assert data['window'].get('language') == 'pl'   # the window's own choices kept


# -- R2 ---------------------------------------------------------------------------------------------------------------

def test_r2_a_bridge_encoder_this_pc_does_not_have_is_refused_like_the_goggles3_one(own_settings):
    assert _api().set_settings({'manual': {'receiver': {'encoder': 'h264_amf'}}})['error']['code'] == 'invalid'
    before = own_settings.read_bytes() if own_settings.exists() else None
    r = _api().set_settings({'manual': {'bridge': {'encoder': 'amf'}}})
    assert r['ok'] is False and r['error']['code'] == 'invalid', r      # 3ba5b90: ok, saved
    assert (own_settings.read_bytes() if own_settings.exists() else None) == before
    assert '--encoder=amf' not in home.bridge_flags('latency', home.saved_bridge_manual())


# -- R3 ---------------------------------------------------------------------------------------------------------------

def test_r3_sender_guard_refuses_a_top_level_line_right_after_limits(monkeypatch):
    import test_gui_u161_quality_r2 as r2
    real = r2._git

    def fake(*args):
        if args[0] == 'show' and args[1].endswith(':eyepiece-pc/autotune.py') and not args[1].startswith(r2.OLD):
            # the real B2 file plus one added top-level line (limits reads MAX_MBIT at call time)
            return real(*args) + b'\nMAX_MBIT = 80\n'
        return real(*args)
    monkeypatch.setattr(r2, '_git', fake)
    with pytest.raises(AssertionError):                                  # 3ba5b90: the guard lets it through
        r2.test_r2_m1_sender_diff_touches_only_encoder_words_and_encoder_args()
