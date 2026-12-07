"""Lane gui-andrey item 4: the update notice in the window (gui/update.py, Home banner, About line).

The window reuses orchestrator/update_notice.py as is. No network (a fake opener answers every GET and records it),
no browser (a recording opener), no window, no goggles; the state file lives in tmp_path.
"""
import io
import json
import time
import urllib.parse

import pytest

from test_gui_ui_rules import SCREENS, STATES, has_icon, parse, scripts, shown_in

import gui.host as host
import gui.jsapi as js
import gui.update as gu
import shramko_goggles_link as sl
import update_notice as un

START_UPDATE_CHECK = getattr(host, "start_update_check", None)   # the real one (tests/conftest.py turns it off for window tests)
PAGE = 'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/'
HOME, ABOUT = SCREENS / 'home.html', SCREENS / 'about.html'


def feed(latest='9.9.9', safety=False, rollout=100, serial=7, fixed=('A fix',)):
    return {'schema': 1, 'serial': serial, 'latest': latest, 'safety': safety, 'rollout_percent': rollout,
            'fixed': list(fixed)}


def write_state(path, f=None, bucket=0, last_ok=0.0, raw=False):
    st = un.fresh_state()
    st['bucket'] = bucket
    st['last_ok'] = last_ok
    if f is not None:
        st['feed'] = f if raw else un.validate_feed(f)
        st['serial'] = f.get('serial', 0) if isinstance(f.get('serial'), int) else 0
    path.write_text(json.dumps(st), encoding='utf-8')
    return path


def api(tmp_path, version='1.6.0', opened=None, **kw):
    opened = [] if opened is None else opened
    a = gu.UpdateApi(None, None, version=version, page=PAGE, notice=un, state_path=str(tmp_path / 'update-check.json'),
                     opener=lambda u: opened.append(u) or True, log=lambda line: None, **kw)
    return a, opened


class Resp(io.BytesIO):
    def __init__(self, body, status=200, etag=None):
        super().__init__(body)
        self.status, self.headers = status, {'ETag': etag} if etag else {}


class Opener:
    """A fake urllib opener: records every request, answers with the feed bytes."""

    def __init__(self, body):
        self.body, self.calls = body, []

    def open(self, req, timeout=None):
        self.calls.append((req.full_url, req.get_method(), timeout))
        return Resp(self.body)


# ---- state(): what Home and About show ----------------------------------------------------------------------------

def test_no_feed_yet_shows_nothing(tmp_path):
    a, _ = api(tmp_path)
    r = a.state()
    assert r == js.ok(current='1.6.0', latest='', newer=False, safety=False, text='', page=PAGE, fixed=[])


def test_a_newer_version_in_the_rollout_shows_the_banner(tmp_path):
    a, _ = api(tmp_path)
    write_state(tmp_path / 'update-check.json', feed('1.6.1'))
    r = a.state()
    assert r['ok'] and r['newer'] is True and r['safety'] is False and r['latest'] == '1.6.1'
    assert r['text'] == 'Version 1.6.1 is available.' and r['fixed'] == ['A fix'] and r['page'] == PAGE


@pytest.mark.parametrize('latest', ['1.6.0', '1.5.9', '0.9.0'])
def test_equal_or_older_hides_the_banner_and_about_says_latest(tmp_path, latest):
    a, _ = api(tmp_path)
    write_state(tmp_path / 'update-check.json', feed(latest))
    r = a.state()
    assert r['newer'] is False and r['safety'] is False and r['text'] == 'You have the latest version.'


@pytest.mark.parametrize('bad', [
    feed(fixed=['see https://evil.example']), feed(latest='1.6'), feed(serial=0), feed(rollout=101),
    dict(feed(), schema=2), {'latest': '9.9.9'}, 'not a feed'])
def test_an_invalid_cached_feed_hides_the_banner(tmp_path, bad):
    a, _ = api(tmp_path)
    st = un.fresh_state()
    st['feed'] = bad
    (tmp_path / 'update-check.json').write_text(json.dumps(st), encoding='utf-8')
    r = a.state()
    assert r['newer'] is False and r['text'] == '' and r['latest'] == ''


def test_a_corrupt_state_file_hides_the_banner(tmp_path):
    (tmp_path / 'update-check.json').write_bytes(b'{"feed": {"latest": "9.9.9"')
    a, _ = api(tmp_path)
    assert a.state()['newer'] is False


def test_a_safety_release_shows_the_safety_line(tmp_path):
    a, _ = api(tmp_path)
    write_state(tmp_path / 'update-check.json', feed('1.6.1', safety=True))
    r = a.state()
    assert r['newer'] is True and r['safety'] is True and r['text'] == gu.SAFETY_TEXT.format(latest='1.6.1')
    assert 'goggles-safety' in r['text']


def test_the_staged_rollout_is_the_consoles(tmp_path):
    a, _ = api(tmp_path)
    write_state(tmp_path / 'update-check.json', feed('1.6.1', rollout=50), bucket=60)
    assert a.state()['newer'] is False
    write_state(tmp_path / 'update-check.json', feed('1.6.1', rollout=50), bucket=10)
    assert a.state()['newer'] is True


def test_an_unknown_running_version_shows_nothing(tmp_path):
    a, _ = api(tmp_path, version='')
    write_state(tmp_path / 'update-check.json', feed('1.6.1'))
    assert a.state()['newer'] is False and a.state()['text'] == ''


def test_the_version_is_the_programs_own_by_default():
    a = gu.UpdateApi(None, None)
    assert a._version == sl.__version__ and a._page == sl.PAGE
    assert not [n for n in vars(a) if not n.startswith('_')]        # nothing public for pywebview to walk


# ---- the background check: the console's check_once, no extra request ---------------------------------------------

def run_begin(a, argv, opener):
    results = []

    def check(urls, path, log):
        results.append(un.check_once(urls, path, log, sleep=lambda s: None, jitter=0, opener=opener))
    th = a._begin(argv, check=check)
    if th is not None:
        th.join(10)
        assert not th.is_alive()
    return th, results


def test_a_due_check_fetches_the_feed_once_and_the_banner_appears(tmp_path):
    a, _ = api(tmp_path)
    opener = Opener(json.dumps(feed('1.7.0')).encode())
    assert a.state()['newer'] is False
    th, results = run_begin(a, [], opener)
    assert th.name == 'update-check' and th.daemon and results == ['ok']
    assert opener.calls == [(un.FEED_URLS[0], 'GET', un.TIMEOUT_S)]       # GitHub Pages first, one GET
    assert a.state()['newer'] is True and a.state()['latest'] == '1.7.0'
    assert a._begin([]) is th                                            # once per window process


def test_not_due_makes_no_request(tmp_path):
    write_state(tmp_path / 'update-check.json', feed('1.6.1'), last_ok=time.time() - 3600)
    a, _ = api(tmp_path)
    opener = Opener(b'{}')
    th, results = run_begin(a, [], opener)
    assert results == ['not-due'] and opener.calls == []
    assert a.state()['newer'] is True                                    # the cached feed still answers


@pytest.mark.parametrize('how', ['flag', 'env'])
def test_no_update_check_means_no_thread_no_request_no_banner(tmp_path, monkeypatch, how):
    write_state(tmp_path / 'update-check.json', feed('1.6.1'))
    a, _ = api(tmp_path)
    monkeypatch.delenv(un.OFF_ENV, raising=False)
    argv = ['--no-update-check']
    if how == 'env':
        monkeypatch.setenv(un.OFF_ENV, '1')
        argv = []
    opener = Opener(b'{}')
    th, results = run_begin(a, argv, opener)
    assert th is None and results == [] and opener.calls == []
    r = a.state()
    assert r['newer'] is False and r['text'] == ''


def test_begin_never_raises(tmp_path):
    a, _ = api(tmp_path)
    a._notice = None                                                     # the console's module missing from a build
    assert a._begin([]) is None and a.state()['newer'] is False

    class Broken:
        def switched_off(self, argv):
            raise RuntimeError('boom')
    lines = []
    b = gu.UpdateApi(None, None, version='1.6.0', page=PAGE, notice=Broken(), log=lines.append)
    assert b._begin([]) is None and lines == ['update check: window start failed: RuntimeError']
    assert b.state()['newer'] is False


def test_the_host_starts_it_once_at_window_start_with_the_argv(tmp_path):
    calls = []

    class Upd:
        def _begin(self, argv):
            calls.append(argv)
            return 'thread'

    class P:
        desktop = js.Desktop(js.HomeApi(), js.GogglesApi(), js.ReportApi(), js.Session(), update=Upd())
    assert START_UPDATE_CHECK(P(), ('--no-update-check',)) == 'thread' and calls == [['--no-update-check']]

    class Q:
        desktop = js.Desktop(js.HomeApi(), js.GogglesApi(), js.ReportApi(), js.Session())
    assert START_UPDATE_CHECK(Q(), []) is None                           # the contract class: nothing to start
    src = host.Path(host.__file__).read_text(encoding='utf-8')
    assert "lane_handler('update', 'UpdateApi', session, bus)" in src and 'update=update' in src
    main = src[src.index('def main(argv):'):]
    assert main.index('start_update_check(program, argv)') < main.index('run_window if use_window')
    assert isinstance(host.lane_handler('update', 'UpdateApi', js.Session(), host.Bus()), gu.UpdateApi)
    assert host.api_methods()['update'] == ['open', 'state']


# ---- the Download button ------------------------------------------------------------------------------------------

@pytest.mark.parametrize('where', js.UPDATE_WHERE)
def test_download_opens_the_page_with_utm_campaign_update(tmp_path, where):
    a, opened = api(tmp_path)
    r = a.open(where)
    assert r == js.ok(url=opened[-1])
    u = urllib.parse.urlsplit(opened[-1])
    assert opened[-1].startswith(PAGE + '?') and u.fragment == ''
    assert urllib.parse.parse_qs(u.query) == {
        'utm_source': ['shramko_goggles_link'], 'utm_medium': ['app'], 'utm_campaign': ['update'],
        'utm_content': [where], 'utm_term': ['v1.6.0']}


@pytest.mark.parametrize('bad', ['', 'BANNER', 'https://evil.example/', None, ['banner']])
def test_download_takes_only_a_known_button(tmp_path, bad):
    a, opened = api(tmp_path)
    assert a.open(bad)['error']['code'] == 'unknown' and opened == []


def test_a_browser_that_does_not_open_says_so(tmp_path):
    a = gu.UpdateApi(None, None, version='1.6.0', page=PAGE, notice=un, state_path=str(tmp_path / 's.json'),
                     opener=lambda u: False)
    r = a.open('banner')
    assert r['error']['code'] == 'no_browser' and PAGE in r['error']['text']


# ---- the screens ----------------------------------------------------------------------------------------------------

def test_home_banner_is_hidden_until_newer_and_only_in_idle_states():
    root = parse(HOME)
    box = next(n for n in root.iter() if n.attrs.get('id') == 'home-update')
    assert 'hidden' in box.attrs
    for s in STATES:
        assert shown_in(box, s) == (s in ('checking', 'nogoggles', 'ready', 'ended', 'error')), s
    btns = [n for n in box.iter() if n.tag == 'button']
    assert [b.attrs.get('id') for b in btns] == ['home-update-get'] and has_icon(btns[0])
    assert btns[0].text().strip() == 'Download'
    icons = {n.attrs.get('id'): next(u for u in n.iter() if u.tag == 'use').attrs['href']
             for n in box.iter() if n.tag == 'svg' and n.attrs.get('id')}
    assert icons == {'home-update-new': 'icons.svg#refresh', 'home-update-safety': 'icons.svg#error'}
    code = scripts(HOME)
    assert 'api.update.state()' in code and "api.update.open('banner')" in code
    assert "$('home-update').hidden = !on;" in code and 'r && r.ok && r.newer' in code


def test_about_shows_the_same_line_or_latest():
    root = parse(ABOUT)
    box = next(n for n in root.iter() if n.attrs.get('id') == 'ab-update')
    assert 'hidden' in box.attrs
    btn = next(n for n in box.iter() if n.tag == 'button')
    assert btn.attrs.get('id') == 'ab-update-get' and has_icon(btn) and btn.text().strip() == 'Download'
    code = scripts(ABOUT)
    assert 'api.update.state()' in code and "api.update.open('about')" in code
    assert gu.LATEST_TEXT == 'You have the latest version.' and gu.AVAILABLE_TEXT == 'Version {latest} is available.'


def test_the_window_check_is_the_consoles_module_and_adds_no_url():
    src = (host.Path(gu.__file__)).read_text(encoding='utf-8')
    assert 'un.check_once' in src and 'un.FEED_URLS' in src and 'un.switched_off(argv)' in src
    assert '://' not in src and 'urlopen' not in src and 'urllib' not in src     # no address, no request of its own
