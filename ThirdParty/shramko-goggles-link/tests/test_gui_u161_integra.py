"""Train 1.6.1, lane u161-ux S1 (owner 05.12, report A-20261205-0005 on his Integra): the window's flows by the
detected goggles. No device is opened: the USB list is synthetic, the session is a fake, the browser opener records.

1. Simulator / Home Start on an Integra starts the bridge session (it only printed "open Virtual Flight").
2. The 360 tab while a stream runs: Goggles 3 = the running session stops through clean_stop, then the 360 session
   starts; Integra (no head tracking) = the site opens in the PC browser with the calm note, the stream started first
   when none runs; never the Goggles 3 360 session on an Integra (it ended in "not a Goggles 3").
3. The Integra is supported (no experimental label, no risk box); a Goggles 2 keeps both.
"""
import io
from pathlib import Path

import pytest

import shramko_goggles_link as sl
import winpnp
from gui import home
from gui import goggles as gg
from test_gui_goggles import G3_BUS, INTEGRA_BUS, Bus, FakeSession, integra_nodes, make_api, two_devices

UI = Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'screens'
G2_BUS = 'DJI Goggles 2-6F5E4D'
PICTURE = {'state': 'picture', 'kind': 'picture', 'text': 'Showing your screen'}
BRIDGE_PICTURE = {'state': 'picture', 'kind': 'bridge', 'text': 'Showing your screen'}


class Watch:
    def __init__(self, nodes):
        self.nodes = nodes

    def read(self):
        return home.listing_payload(home.goggles_on_usb())


def _home(monkeypatch, nodes):
    monkeypatch.setattr(winpnp, 'list_goggles', lambda bus_name=None: nodes)
    s = FakeSession()
    api = home.HomeApi(s, Bus())
    api._devices = Watch(nodes)
    return api, s


# -- 1. Home and the Simulator tab start the Integra ---------------------------------------------------------------

def test_home_start_on_an_integra_runs_the_bridge_session(monkeypatch):
    api, s = _home(monkeypatch, integra_nodes())
    r = api.start({'preset': 'fps'})
    assert r['ok'] is True, r
    # the Goggles screen's own session; u161-quality B1 item 3: the chip as the bridge's own fps and Mbit/s
    # u161-quality r1 (review 29 A): the chip only with the Integra's own bus name
    assert s.calls == [('bridge', ['--experimental-bridge', '--goggles', INTEGRA_BUS, '--fps=100',
                                   '--bridge-bitrate-mbps=24'])]


def test_home_start_on_a_goggles2_still_goes_to_the_risk_box(monkeypatch):
    api, s = _home(monkeypatch, integra_nodes(bus=G2_BUS))
    r = api.start({})
    assert s.calls == [] and r['error']['code'] == 'bridge' and r['screen'] == 'goggles'


def test_integra_ready_line_is_a_before_start_step_not_a_refusal(monkeypatch):
    monkeypatch.setattr(winpnp, 'list_goggles', lambda bus_name=None: integra_nodes())
    p = home.listing_payload(home.goggles_on_usb())
    assert p['device'] == 'DJI Goggles Integra' and p['risk'] is False
    assert p['before'].startswith('Before Start:') and 'experimental' not in p['text'] + p['device']


def test_sim_tab_start_follows_home_for_bridge_goggles():
    html = (UI / 'sim.html').read_text(encoding='utf-8')
    assert "r.error.code === 'bridge') { say('sim-startmsg', r.error.text, false); ggl.go(r.screen || 'goggles');" in html
    assert 'Plug the DJI Goggles 3' not in html and 'id="sim-hint"' in html


# -- 2. The 360 tab while streaming, by the detected goggles -------------------------------------------------------

def _g3_api(state, busy=True, clean=True):
    session = FakeSession(busy=busy)
    if not clean:
        session.clean_stop = lambda reason: session.calls.append(('clean_stop', reason)) or {'ok': True, 'clean': False}
    api, session = make_api(two_devices(), session=session, count=lambda v: None)
    session._busy = False            # u161-ux S2 r1 (review 28 A3): the choice is made before Start, while idle
    api.select(G3_BUS)
    session._busy = busy
    api._bus.emit('status', state)
    return api, session


def test_goggles3_picture_switches_to_the_360_session_through_the_stop_path():
    api, s = _g3_api(PICTURE)
    r = api.watch_web360('deovr', None)
    assert r['ok'] is True
    assert s.calls == [('clean_stop', gg.SWITCH_REASON), ('web360', ['--web360=deovr', '--goggles', G3_BUS])]


def test_goggles3_switch_starts_nothing_when_the_stop_was_not_clean():
    api, s = _g3_api(PICTURE, clean=False)
    r = api.watch_web360('youtube', None)
    assert r['error']['code'] == 'busy' and [c[0] for c in s.calls] == ['clean_stop']


def test_goggles3_never_stops_a_session_that_is_not_a_picture():
    api, s = _g3_api({'state': 'waiting', 'kind': 'uninstall', 'text': ''})
    api.watch_web360('deovr', None)
    assert ('clean_stop', gg.SWITCH_REASON) not in s.calls


def test_integra_picture_opens_the_site_in_the_pc_browser_with_the_note():
    opened = []
    api, s = make_api(integra_nodes(), session=FakeSession(busy=True), opener=lambda u: opened.append(u) or True)
    api._bus.emit('status', BRIDGE_PICTURE)
    r = api.watch_web360('deovr', 90)
    assert r['ok'] is True and r['note'] == gg.FLAT_TEXT
    assert s.calls == [] and len(opened) == 1 and opened[0].startswith('https://deovr.com/')
    api.watch_web360('youtube', None)
    assert opened[1] == 'https://www.youtube.com/'


def test_integra_without_a_stream_starts_it_first_then_opens_the_page():
    opened = []
    api, s = make_api(integra_nodes(), opener=lambda u: opened.append(u) or True, flat_wait_s=5)
    r = api.watch_web360('youtube', None)
    assert r['ok'] is True and r['note'] == gg.FLAT_TEXT
    assert s.calls == [('bridge', ['--experimental-bridge'])]          # never '--web360' on the bridge
    assert opened == []
    api._bus.emit('status', BRIDGE_PICTURE)
    api._flat_thread.join(3)
    assert opened == ['https://www.youtube.com/']


def test_goggles2_without_a_stream_goes_to_its_risk_box():
    api, s = make_api(integra_nodes(bus=G2_BUS))
    r = api.watch_web360('deovr', None)
    assert s.calls == [] and r['error']['code'] == 'bridge' and r['screen'] == 'goggles'


def test_flat_url_takes_only_http_addresses():
    assert gg.flat_url('https://example.com/v') == 'https://example.com/v'
    for bad in ('file:///C:/x', 'javascript:alert(1)', 'example.com', 'https://a b'):
        with pytest.raises(ValueError):
            gg.flat_url(bad)


def test_video360_buttons_work_while_a_picture_runs():
    html = (UI / 'video360.html').read_text(encoding='utf-8')
    assert '<div class="card" data-when="ready ended error picture">' in html
    assert "const web = (idle || ggl.state === 'picture') && !busy;" in html


def test_a_launcher_refusal_is_written_to_the_run_log(monkeypatch):
    buf = io.StringIO()
    monkeypatch.setitem(sl.LOG, 'fh', buf)
    assert sl.logged_refusal('DJI Goggles Integra found on USB.') == 'DJI Goggles Integra found on USB.'
    assert 'Refused: DJI Goggles Integra found on USB.' in buf.getvalue()


# -- 3. The Integra is supported; a Goggles 2 keeps the label and the box ------------------------------------------

def test_integra_row_is_supported_and_goggles2_row_is_experimental():
    (row,) = gg.device_rows(winpnp.dji_devices(integra_nodes()))
    assert (row['model'], row['supported'], row['experimental'], row['risk']) == \
        ('DJI Goggles Integra', True, False, False)
    (row,) = gg.device_rows(winpnp.dji_devices(integra_nodes(bus=G2_BUS)))
    assert (row['supported'], row['experimental'], row['risk']) == (False, True, True)


def test_integra_starts_without_the_risk_box_goggles2_does_not():
    api, s = make_api(integra_nodes())
    assert api.start_bridge(False)['ok'] is True and s.calls == [('bridge', ['--experimental-bridge'])]
    api, s = make_api(integra_nodes(bus=G2_BUS))
    assert api.start_bridge(False)['error']['code'] == 'risk_not_accepted' and s.calls == []


def test_goggles_screen_hides_the_box_only_for_the_integra():
    html = (UI / 'goggles.html').read_text(encoding='utf-8')
    assert "const boxed = !!(cur && cur.path === 'bridge' && cur.risk !== false);" in html
    assert "$('gg-notice').hidden = !boxed; $('gg-risklabel').hidden = !boxed;" in html
    assert 'Goggles 2 / Integra &middot; experimental' not in html
