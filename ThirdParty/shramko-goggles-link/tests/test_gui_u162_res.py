"""Train 1.6.2 lane u162-res stage B: the Quality screen's 1920x1080 line and toggle, the saved setting, Start passing
`--match-display`, home.monitors() from autotune's list, the strings in en, ru, uk, pl.

The page part runs the real gui/ui/shell.html in headless Edge over the fake api of the u161 quality page test (scenarios
matchon, matchclick, matchfail). No goggles, no adb, no USB, no launcher, no display change.
"""
import json
import os
from pathlib import Path
from unittest import mock

import pytest
from settings_guard import REAL, SETTINGS, real_settings_untouched, real_settings_watch  # noqa: F401  (the guard)
from test_gui_u161_quality_page import run, shell  # noqa: F401  (the Edge fixture and runner)

from gui import home, i18n
from gui import jsapi as js

I18N = Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'i18n'
KEYS = ('picture.match_line', 'picture.match_toggle', 'picture.match_note', 'py.home.match_not_saved',
        'py.home.match_invalid', 'py.home.monitors_failed')


@pytest.fixture
def appdata(tmp_path, monkeypatch):
    """Every settings path of the product goes to tmp_path on every OS (1.6.3 F1: redirecting only APPDATA left
    Linux writing the real ~/.config/shramko-goggles-link/settings.json, so a second run failed 4 tests)."""
    monkeypatch.setattr(SETTINGS, 'settings_dir', lambda: tmp_path)
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    yield tmp_path


def test_guard_catches_a_test_that_uses_the_real_settings(real_settings_untouched, tmp_path, monkeypatch):  # noqa: F811
    """Review minor 2 (lead 31): the guard is shown a decoy as "the real file", so a broken guard writes the decoy,
    never the owner's settings.json."""
    import settings_guard
    decoy = tmp_path / 'decoy' / REAL.name
    decoy.parent.mkdir()
    monkeypatch.setattr(settings_guard, 'REAL', decoy)
    home.saved_match_display(base=decoy.parent)     # what a leaking test does: the product on "the real file"
    with pytest.raises(OSError):
        home.save_match_display(True, base=decoy.parent)    # the guard refuses the write
    assert not decoy.exists()
    assert {k for k, _ in real_settings_untouched} == {'load', 'save'}, real_settings_untouched
    real_settings_untouched.clear()                 # caught on purpose: this test itself passes


def test_guard_catches_a_redirect_of_appdata_alone(real_settings_untouched, tmp_path):  # noqa: F811
    """The 1.6.2 leak on this PC whatever its OS: APPDATA alone keeps Windows in tmp, not Linux."""
    with mock.patch.dict(os.environ, {'APPDATA': str(tmp_path)}):
        i18n.settings_path()
    assert [k for k, _ in real_settings_untouched] == ['default path, real on linux'], real_settings_untouched
    real_settings_untouched.clear()


class _Session:
    def __init__(self):
        self.runs = []

    def busy(self):
        return False

    def run_session(self, kind, options):
        self.runs.append((kind, list(options)))
        return js.ok(kind=kind)


def _api(session=None):
    return home.HomeApi(session or _Session(), bus=mock.MagicMock(), base_options=())


def test_on_by_default_and_saved_on_off(appdata):
    # u164-res: on by default since 1.6.4 (was off in 1.6.2); a saved choice wins
    assert home.saved_match_display() is True and home.match_display_choice() is None
    api = _api()
    r = api.set_settings({'match_display': True})
    assert r['ok'] and r['settings']['match_display'] is True and home.saved_match_display() is True
    assert api.get_settings()['settings']['match_display'] is True
    assert api.set_settings({'match_display': False})['settings']['match_display'] is False


def test_only_a_real_boolean_is_saved(appdata):
    r = _api().set_settings({'match_display': 'yes'})
    assert r['ok'] is False and r['error']['code'] == 'invalid' and home.match_display_choice() is None


def test_the_toggle_is_locked_while_a_session_runs(appdata):
    s = _Session()
    s.busy = lambda: True
    r = _api(s).set_settings({'match_display': True})
    assert r['ok'] is False and r['error']['code'] == 'busy' and home.match_display_choice() is None


def test_start_passes_the_flag_only_when_saved(appdata):
    s = _Session()
    api = _api(s)
    with mock.patch.object(home.HomeApi, '_start_payload', return_value={}):
        api.start({})
        assert '--match-display' not in s.runs[-1][1]
        home.save_match_display(True)
        api.start({'preset': 'fps'})
        assert s.runs[-1] == ('picture', ['--preset', 'fps', '--match-display'])


def test_monitors_from_the_autotune_list():
    analysis = {'monitors': [
        {'index': 0, 'name': '\\\\.\\DISPLAY1', 'label': 'LG', 'width': 3840, 'height': 2160, 'refresh_hz': 30,
         'adapter': 'RTX', 'primary': True},
        {'index': 1, 'name': '\\\\.\\DISPLAY2', 'width': 1920, 'height': 1080, 'refresh_hz': 60, 'adapter': 'RTX'}]}
    fake = mock.MagicMock(analyse=lambda: analysis)
    with mock.patch.dict('sys.modules', {'autotune': fake}):
        r = _api().monitors()
    assert r['ok'] and r['monitors'] == [
        {'id': '0', 'name': 'LG', 'width': 3840, 'height': 2160, 'refresh': 30, 'adapter': 'RTX', 'primary': True},
        {'id': '1', 'name': '\\\\.\\DISPLAY2', 'width': 1920, 'height': 1080, 'refresh': 60, 'adapter': 'RTX',
         'primary': False}]


def test_monitors_failure_is_an_answer():
    fake = mock.MagicMock(analyse=mock.MagicMock(side_effect=OSError('no dxgi')))
    with mock.patch.dict('sys.modules', {'autotune': fake}):
        r = _api().monitors()
    assert r['ok'] is False and r['error']['code'] == 'failed' and 'no dxgi' in r['error']['text']


@pytest.mark.parametrize('lang', ['en', 'ru', 'uk', 'pl', 'tr'])
def test_strings_in_five_languages(lang):
    table = json.loads((I18N / ('%s.json' % lang)).read_text(encoding='utf-8'))
    for k in KEYS:
        assert table.get(k), (lang, k)
    assert '{w}' in table['picture.match_line'] and '{hz}' in table['picture.match_line']
    assert '1920x1080' in table['picture.match_toggle'] or '1920×1080' in table['picture.match_toggle']
    assert '1.6.4' in table['picture.match_note'], lang       # u164-res: "on by default since 1.6.4"


# ---- the page ----------------------------------------------------------------------------------------------------

def test_page_line_and_unchecked_toggle(shell):  # noqa: F811
    out = run(shell, 'matchon')
    line = out['match_line']
    assert line.startswith('Your screen is 5120x1440 at ') and ' Hz; the goggles show 1920x1080. At 1920x1080 the PC '         'does not shrink the picture and does less work.' in line, out
    assert out['match_on'] is True, out          # the saved choice comes back


def test_page_click_saves_the_toggle(shell):  # noqa: F811
    out = run(shell, 'matchclick')
    assert ['set_settings', {'match_display': True}] in out['calls'], out['calls']
    assert out['match_on'] is True and out['match_err'] is None, out


def test_page_refused_save_puts_the_toggle_back(shell):  # noqa: F811
    out = run(shell, 'matchfail')
    assert ['set_settings', {'match_display': True}] in out['calls'], out['calls']
    assert out['match_on'] is False and out['match_err'] == 'The choice could not be saved: the file is locked', out


def test_page_bridge_device_does_not_offer_the_toggle(shell):  # noqa: F811
    out = run(shell, 'bridge')
    assert out['match_line'] is None, out


def test_home_bridge_start_never_passes_the_flag(appdata):
    home.save_match_display(True)
    s = _Session()
    api = _api(s)
    with mock.patch.object(home.HomeApi, '_start_payload', return_value={'path': 'bridge', 'risk': False,
                                                                       'bus_name': 'Integra-1'}):
        api.start({})
    assert s.runs and s.runs[-1][0] == 'bridge' and '--match-display' not in s.runs[-1][1], s.runs
