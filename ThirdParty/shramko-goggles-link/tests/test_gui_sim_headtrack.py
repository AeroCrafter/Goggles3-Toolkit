"""u163-simpose stage B: the Simulator tab's 'fly' goes through the 360 tab's routing (gui/goggles.py
`_open_head_tracked`). Goggles 3 streaming or ready: the head-tracking session with the simulator page; Integra /
Goggles 2 / no goggles: the default browser as before plus one line. Synthetic USB lists and a recording session:
no browser, no session, no device."""
import pytest

from fake_pnp import stock_mode
from test_gui_goggles import G3_BUS, INTEGRA_BUS, Bus, FakeSession, integra_nodes, make_api, read_only  # noqa: F401
from test_gui_sim import SIM

import gui.sim as sim
from gui import i18n
from gui.goggles import SWITCH_REASON, GogglesApi

pytestmark = pytest.mark.usefixtures('read_only')     # every device step raises (test_gui_goggles.read_only)

FLY = sim.LINKS['fly']
WEB360_FLY = ('web360', ['--web360=' + FLY])


@pytest.fixture(autouse=True)
def chrome_here(monkeypatch):
    """Chrome or Edge on this PC (the head-tracking session's browser) unless a test takes it away."""
    import web360.browser
    monkeypatch.setattr(web360.browser, 'find_browser', lambda: 'C:/fake/chrome.exe')


def g3_nodes():
    return stock_mode('753XN9N702FSPF', G3_BUS, 'a1')


def no_flat_360(url):
    raise AssertionError('the 360 tab\'s own flat opener (Chrome full screen) is not the Simulator tab\'s')


def sim_for(gapi, opened=True):
    calls = []

    def opener(url):
        calls.append(url)
        return opened
    return sim.SimApi(gapi._session, gapi._bus.emit, opener=opener, goggles=gapi), calls


def routed(nodes, busy=False, status=None, select=None, **kw):
    gapi, sess = make_api(nodes, FakeSession(busy=busy), opener=no_flat_360, **kw)
    if select:
        assert gapi.select(select)['ok']
    if status is not None:
        gapi._bus.last['status'] = status
    s, opened = sim_for(gapi)
    return s.open('fly'), sess.calls, opened


# ---- Goggles 3: the head-tracking session ----------------------------------------------------------------------

def test_a_ready_goggles3_starts_the_simulator_in_the_head_tracking_session():
    r, calls, opened = routed(g3_nodes())
    assert calls == [WEB360_FLY] and opened == [] and 'note' not in r and r['ok']


def test_a_goggles3_picture_is_switched_through_the_stop_path_as_the_360_tab_does():
    r, calls, opened = routed(g3_nodes(), busy=True, status={'state': 'picture', 'kind': 'picture'})
    assert calls == [('clean_stop', SWITCH_REASON), WEB360_FLY] and opened == [] and 'note' not in r


def test_the_chosen_goggles3_among_two_gets_the_session_on_its_name():
    r, calls, opened = routed(g3_nodes() + integra_nodes(), select=G3_BUS)
    assert calls == [('web360', ['--web360=' + FLY, '--goggles', G3_BUS])] and opened == []


def test_several_goggles_with_a_bridge_and_none_chosen_get_the_360_tabs_refusal():
    r, calls, opened = routed(g3_nodes() + integra_nodes())
    assert r['ok'] is False and r['error']['code'] == 'choose' and calls == [] and opened == []


# ---- Integra / Goggles 2 / no goggles: the browser as before + one line ------------------------------------------

@pytest.mark.parametrize('case', ['integra_ready', 'bridge_stream', 'integra_chosen', 'no_goggles', 'usb_unreadable'])
def test_without_goggles3_the_page_opens_as_before_with_the_line(case):
    if case == 'usb_unreadable':
        def boom():
            raise OSError('pnp')
        gapi = GogglesApi(FakeSession(), Bus().emit, pnp=boom, opener=no_flat_360, flat_wait_s=0.3)
        s, opened = sim_for(gapi)
        r, calls = s.open('fly'), gapi._session.calls
    else:
        nodes = {'integra_ready': integra_nodes(), 'bridge_stream': integra_nodes(),
                 'integra_chosen': g3_nodes() + integra_nodes(), 'no_goggles': []}[case]
        r, calls, opened = routed(nodes, busy=case == 'bridge_stream',
                                  status={'state': 'picture', 'kind': 'bridge'} if case == 'bridge_stream' else None,
                                  select=INTEGRA_BUS if case == 'integra_chosen' else None)
    assert r == {'ok': True, 'kind': 'fly', 'url': FLY, 'note': sim.NO_HEADTRACK_TEXT}, r
    assert opened == [FLY] and calls == []


@pytest.mark.parametrize('busy', [False, True])
def test_a_goggles3_pc_without_chrome_or_edge_opens_the_page_with_the_line(monkeypatch, busy):
    """Review 31 m5: the launcher refuses the web360 session without Chrome or Edge (`web360_check`), so the click
    would show nothing on this tab: the page opens in the default browser, as before this lane, with the line."""
    import web360.browser
    monkeypatch.setattr(web360.browser, 'find_browser', lambda: None)
    r, calls, opened = routed(g3_nodes(), busy=busy, status={'state': 'picture', 'kind': 'picture'} if busy else None)
    assert r == {'ok': True, 'kind': 'fly', 'url': FLY, 'note': sim.NO_HEADTRACK_TEXT}, r
    assert opened == [FLY] and calls == []          # no session started, a running one not stopped


def test_the_routing_failing_still_opens_the_page_with_the_line():
    class Broken:
        def _open_head_tracked(self, url, flat):
            raise RuntimeError('x')
    s = sim.SimApi(FakeSession(), Bus().emit, opener=lambda url: True, goggles=Broken())
    assert s.open('fly')['note'] == sim.NO_HEADTRACK_TEXT


@pytest.mark.parametrize('kind', ['more', 'sound'])
def test_the_about_page_and_fly_by_sound_open_as_before_and_never_route(kind):
    class Never:
        def _open_head_tracked(self, url, flat):
            raise AssertionError('routed')
    opened = []
    s = sim.SimApi(FakeSession(), Bus().emit, opener=lambda url: opened.append(url) or True, goggles=Never())
    assert s.open(kind) == {'ok': True, 'kind': kind, 'url': sim.LINKS[kind]} and opened == [sim.LINKS[kind]]


def test_the_sim_tab_uses_the_windows_goggles_api_so_the_table_choice_counts():
    class SinkBus(Bus):
        def __init__(self):
            super().__init__()
            self.sinks = []
    bus = SinkBus()
    gapi = GogglesApi(FakeSession(), bus.emit, pnp=lambda: [], opener=no_flat_360)
    assert sim.SimApi(FakeSession(), bus.emit)._goggles() is gapi


# ---- the line and the screen ------------------------------------------------------------------------------------

def test_the_line_in_english_russian_ukrainian_polish_and_turkish_falls_back():
    assert sim.NO_HEADTRACK_TEXT == ('Head turning in the simulator needs DJI Goggles 3. The simulator has its own '
                                     'Goggles gyro switch.')
    for lang in ('ru', 'uk', 'pl'):
        t = i18n.tr('py.sim.no_headtrack', sim.NO_HEADTRACK_TEXT, lang=lang)
        assert t != sim.NO_HEADTRACK_TEXT and 'DJI Goggles 3' in t, lang
    assert i18n.tr('py.sim.no_headtrack', sim.NO_HEADTRACK_TEXT, lang='tr') == sim.NO_HEADTRACK_TEXT


def test_the_screen_shows_the_line_and_a_ready_goggles3_start_opens_the_simulator():
    src = SIM.read_text(encoding='utf-8')
    assert "else if (r && r.note) say(msg, r.note, false, IC.info);" in src
    assert "g3ready = !!(ev && ev.state === 'ready' && p.device && !p.path);" in src
    assert "if (g3ready) { open(btn, 'fly', 'sim-startmsg'); return; }" in src
    assert src.index('if (g3ready)') < src.index('api.home.start(')
