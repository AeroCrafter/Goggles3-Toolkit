"""u164-fix F4 (owner 06.12: "why does Chrome open some new page where I am not logged in? ... otherwise cookies are
lost and next time he is logged out again"). The head-tracking session's browser runs on the program's own profile
folder (Chrome 136+ refuses a debugging port on the person's default profile). These tests show that folder and a
login cookie in it survive a session end (clean quit), a restart, and a forced end (the dead-man kill) followed by a
start; and the window's one line "sign in here once" is offered only while that browser has never run.

The browser tests start a real Chrome / Edge headless on a temporary profile folder (skipped without one).
"""
import os
import tempfile
import time

import pytest

from gui import goggles
from test_gui_goggles import G3_BUS, FakeSession, make_api, two_devices
from web360 import browser as wb
from web360 import session

EXE = wb.find_browser()
URL = 'https://ggl-profile.example/'
ROOT = 'U:/Temp/goggles-video/web360-tests'


def _profile():
    return tempfile.mkdtemp(prefix='ggl-prof-', dir=ROOT if os.path.isdir(ROOT) else None)


def _cookies(b):
    c = b.connect_page()
    try:
        return {k['name']: k['value'] for k in c.send('Network.getCookies', {'urls': [URL]})['cookies']}
    finally:
        c.close()


@pytest.mark.skipif(not EXE, reason='no Chrome or Edge on this machine')
def test_a_login_cookie_survives_session_end_restart_and_a_forced_end():
    prof = _profile()
    assert not wb.profile_used(prof)
    b = wb.Browser.launch(prof, headless=True, exe=EXE)
    try:
        c = b.connect_page()
        try:
            r = c.send('Network.setCookie', {'name': 'ggl_login', 'value': 'kept', 'url': URL,
                                             'expires': time.time() + 86400})
            assert r.get('success', True)
        finally:
            c.close()
    finally:
        b.close()                                   # the session's end: CDP Browser.close, a clean quit
    assert wb.profile_used(prof)
    b = wb.Browser.launch(prof, headless=True, exe=EXE)     # the next session (a restart of the program)
    try:
        assert _cookies(b) == {'ggl_login': 'kept'}
    finally:
        b.end_now()                                 # the dead-man step: our process tree ended by force
    b = wb.Browser.launch(prof, headless=True, exe=EXE)     # the start after it (end_left_behind, clean-exit mark)
    try:
        assert _cookies(b) == {'ggl_login': 'kept'}
    finally:
        b.close()
    assert os.path.isfile(os.path.join(prof, 'Default', 'Preferences'))


def test_profile_used_means_the_browser_wrote_its_preferences(tmp_path):
    assert wb.profile_used(str(tmp_path)) is False
    (tmp_path / 'Default').mkdir()
    assert wb.profile_used(str(tmp_path)) is False
    (tmp_path / 'Default' / 'Preferences').write_text('{}', encoding='utf-8')
    assert wb.profile_used(str(tmp_path)) is True


def test_the_default_folder_is_the_sessions_folder(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    want = os.path.join(str(tmp_path), 'ShramkoGogglesLink', 'web360-profile')
    assert wb.default_profile_dir() == want
    assert session.Web360Session('deovr', {}, say=lambda line: None).profile_dir == want
    assert wb.profile_used() is False


def _g3_api(result=None):
    api, s = make_api(two_devices(), session=FakeSession(result=result), count=lambda v: None)
    api.select(G3_BUS)
    return api, s


@pytest.mark.parametrize('used', [False, True], ids=['never-ran', 'ran-once'])
def test_the_line_is_offered_until_the_browser_has_run_once(monkeypatch, used):
    monkeypatch.setattr(wb, 'profile_used', lambda profile_dir=None: used)
    api, s = _g3_api()
    r = api.watch_web360('deovr', None)
    assert r['ok'] and [c[0] for c in s.calls] == ['web360']
    assert r.get('hint') == (None if used else goggles.OWN_BROWSER_TEXT)
    r = api._open_head_tracked('https://sim.example/', lambda: {'ok': True, 'flat': True})   # the Simulator tab
    assert r.get('hint') == (None if used else goggles.OWN_BROWSER_TEXT)


def test_no_line_when_the_session_did_not_start_or_the_page_opened_flat(monkeypatch):
    monkeypatch.setattr(wb, 'profile_used', lambda profile_dir=None: False)
    api, _s = _g3_api(result={'ok': False, 'error': {'code': 'busy', 'text': 'x'}})
    assert 'hint' not in api.watch_web360('youtube', None)
    flat, _s = make_api(two_devices(), count=lambda v: None)          # no goggles chosen: the Integra row decides
    flat.select('e3t-5VPDKCA00399NQ')
    r = flat.watch_web360('youtube', None)
    assert 'hint' not in r and 'web360' not in [c[0] for c in _s.calls]     # flat: the person's own browser
