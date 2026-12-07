"""Lane D: the Simulator tab (gui/sim.py + gui/ui/screens/sim.html). No browser is opened (a recording opener), no
window, no network, no goggles."""
import re
import urllib.parse

import pytest

from test_gui_ui_rules import SCREENS, STATES, has_icon, parse, scripts, shown_in, symbols

import gui.host as host
import gui.jsapi as js
import gui.sim as sim
import shramko_goggles_link as sl

SIM = SCREENS / 'sim.html'


class FakeSession:
    def __init__(self, busy=False):
        self._busy = busy

    def busy(self):
        return self._busy


class FakeBus:
    def __init__(self, status=None):
        self.last = {'status': status} if status is not None else {}
        self.sinks = []

    def emit(self, name, payload):
        self.last[name] = payload


class NoGoggles3:
    """u163-simpose: the 360 tab's routing finds no Goggles 3 (tests/test_gui_sim_headtrack.py runs the real one)."""

    def _open_head_tracked(self, url, flat):
        return flat()


def api(opened=True, busy=False, status=None):
    calls = []

    def opener(url):
        calls.append(url)
        return opened

    bus = FakeBus(status)
    return sim.SimApi(FakeSession(busy), bus.emit, opener=opener, goggles=NoGoggles3()), calls


# ---- the whitelist ------------------------------------------------------------------------------------------------

def test_links_are_exactly_the_three_pages_of_the_plan():
    a, _ = api()
    r = a.links()
    assert r['ok'] and set(r['links']) == set(js.SIM_LINK_KINDS) == {'fly', 'more', 'sound'}
    paths = {'fly': '/en/fly/', 'more': '/en/', 'sound': '/en/sound/'}
    for kind, path in paths.items():           # lane gui-andrey: every button tagged, per button and version
        u = urllib.parse.urlsplit(r['links'][kind])
        assert (u.scheme, u.netloc, u.path, u.fragment) == ('https', 'gsfpv.flyreelstudio.eu', path, '')
        assert urllib.parse.parse_qs(u.query) == {
            'utm_source': ['shramko_goggles_link'], 'utm_medium': ['app'], 'utm_campaign': ['gsfpv'],
            'utm_content': ['sim_' + kind], 'utm_term': ['v' + sl.__version__]}, kind
        assert r['links'][kind].count('?') == 1
    r['links']['fly'] = 'https://evil.example/'            # the caller's copy, not the whitelist
    assert sim.LINKS['fly'].startswith('https://gsfpv.flyreelstudio.eu/en/fly/?')


@pytest.mark.parametrize('kind', ['fly', 'more', 'sound'])
def test_open_opens_only_the_whitelisted_page(kind):
    a, calls = api()
    r = a.open(kind)
    note = {'note': sim.NO_HEADTRACK_TEXT} if kind == 'fly' else {}    # u163-simpose: no Goggles 3 here
    assert r == js.ok(kind=kind, url=sim.LINKS[kind], **note) and calls == [sim.LINKS[kind]]


@pytest.mark.parametrize('bad', ['https://evil.example/', sim.LINKS['fly'], 'FLY', ' fly', 'file:///C:/x', '',
                                 None, 1, ['fly'], {'kind': 'fly'}, '__class__', 'links'])
def test_anything_but_a_kind_is_refused_and_nothing_opens(bad):
    a, calls = api()
    r = a.open(bad)
    assert r['ok'] is False and r['error']['code'] == 'unknown' and calls == []


def test_a_browser_that_does_not_open_says_so_with_the_address():
    a, calls = api(opened=False)
    r = a.open('fly')
    assert r['ok'] is False and r['error']['code'] == 'no_browser' and sim.LINKS['fly'] in r['error']['text']

    def boom(url):
        raise OSError('no browser')

    r = sim.SimApi(FakeSession(), FakeBus().emit, opener=boom).open('sound')
    assert r['error']['code'] == 'no_browser'


def test_state_says_picture_only_while_a_session_shows_the_picture():
    assert api(busy=True, status={'state': 'picture', 'kind': 'picture'})[0].state() == js.ok(
        picture=True, busy=True, state='picture')
    assert api(busy=True, status={'state': 'waiting'})[0].state()['picture'] is False
    assert api(busy=False, status={'state': 'picture'})[0].state()['picture'] is False   # stale status after an end
    assert api()[0].state() == js.ok(picture=False, busy=False, state=None)


# ---- wiring -------------------------------------------------------------------------------------------------------

def test_the_host_builds_the_lane_handlers_and_the_fallback_exposes_them():
    bus = host.Bus()
    assert isinstance(host.lane_handler('sim', 'SimApi', FakeSession(), bus), sim.SimApi)
    methods = host.api_methods()
    assert methods['sim'] == ['links', 'open', 'state'] and methods['community'] == ['build_with_us', 'feed', 'open']   # u161-ux S2 item 9
    d = js.Desktop(js.HomeApi(), js.GogglesApi(), js.ReportApi(), FakeSession())
    assert type(d.sim) is js.SimApi and type(d.community) is js.CommunityApi          # missing lane = contract class
    src = (host.Path(host.__file__)).read_text(encoding='utf-8')
    assert "lane_handler('sim', 'SimApi', session, bus)" in src
    assert "lane_handler('community', 'CommunityApi', session, bus)" in src
    assert 'sim=sim, community=community' in src


# ---- the screen (U2, U3, U4; nothing external) --------------------------------------------------------------------

def _buttons(root, state):
    return sorted(n.attrs.get('id') for n in root.iter() if n.tag == 'button' and shown_in(n, state))


def test_the_screen_offers_start_first_and_the_fly_button_only_with_a_picture():
    root = parse(SIM)
    links = ['sim-more', 'sim-sound']
    for s in ('checking', 'nogoggles', 'starting', 'waiting', 'stopping'):
        assert _buttons(root, s) == links, s
    for s in ('ready', 'ended', 'error'):
        assert _buttons(root, s) == sorted(['sim-start'] + links), s
    assert _buttons(root, 'picture') == sorted(['sim-fly'] + links)
    start = next(n for n in root.iter() if n.attrs.get('id') == 'sim-start')
    card = start.parent
    assert 'Start the picture first so the browser shows in your goggles' in card.text()
    fly = next(n for n in root.iter() if n.attrs.get('id') == 'sim-fly')
    assert 'Fly now in your browser' in fly.text() and 'big' in fly.cls()
    for s in ('starting', 'waiting', 'stopping'):
        assert any(n.attrs.get('data-progress') == 'status' and shown_in(n, s) for n in root.iter()), s
    for n in root.iter():
        if 'data-when' in n.attrs:
            assert set(n.attrs['data-when'].split()) <= set(STATES), n.attrs


def test_the_screen_names_the_benefits_of_the_plan_and_no_banned_claim():
    root = parse(SIM)
    text = ' '.join(root.text().split())
    for words in ('no install', 'no account', 'your own scan', 'phone, a 360 camera or any scanner', 'SuperSplat',
                  '1,300+', 'gates and obstacles', 'Fly by Sound', 'wired headphones', 'eyes closed', 'MIT'):
        assert words in text, words
    for banned in ('works on a phone', 'on your phone', 'alpha', 'VR', 'thousands', 'download'):
        assert banned.lower() not in text.lower(), banned


def test_every_button_has_an_icon_and_a_label_and_every_icon_exists():
    syms = symbols()
    root = parse(SIM)
    for n in root.iter():
        if n.tag in ('button', 'summary') or 'data-nav' in n.attrs:
            assert has_icon(n) and n.text().strip(), n.attrs
        if n.tag == 'use':
            assert re.fullmatch(r'icons\.svg#([a-z0-9]+)', n.attrs['href']).group(1) in syms
    js_src = scripts(SIM)
    ic = re.search(r'const IC = \{(.*?)\};', js_src).group(1)
    assert set(re.findall(r"'([a-z0-9]+)'", ic)) <= set(syms)
    assert {'sim', 'people', 'star'} <= set(syms)


def test_the_page_passes_kinds_never_addresses():
    src = SIM.read_text(encoding='utf-8')
    assert not re.search(r'https?:|//[a-z]', re.sub(r'<!--.*?-->', '', src, flags=re.S).replace('icons.svg', ''))
    js_src = scripts(SIM)
    assert js_src.count('api.sim.open(') == 1 and 'api.sim.open(kind)' in js_src
    kinds = re.findall(r"open\(e\.currentTarget, '([a-z]+)'", js_src)
    assert sorted(kinds) == sorted(js.SIM_LINK_KINDS)
    for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'window.open', 'location'):
        assert word not in src, word
    # U4: every call goes through ggl.act (pressed at once, spinner after 0.5 s)
    assert js_src.count('ggl.act(') >= 2 and 'api.home.start(' in js_src
    assert js_src.count('api.') - js_src.count('api.goggles.devices()') <= js_src.count('ggl.act(') + 1
