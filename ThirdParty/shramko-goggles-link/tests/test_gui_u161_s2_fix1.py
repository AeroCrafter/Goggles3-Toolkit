"""u161-ux S2, fix round 1 (review 28: review M1, m1-m6; adversary A1-A3). The adversary's tests
(review-28/test_u161-ux_adversary_r1.py) adapted to tests/, plus one regression test per finding.
No goggles, no adb, no USB, no launcher: synthetic PnP lists, fake sessions, and the real shell.html in headless Edge
over a fake window.pywebview.api (A1)."""
import http.server
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

import shramko_goggles_link  # noqa: F401 - puts orchestrator/ on sys.path
from fake_pnp import stock_mode
from gui import goggles as gg
from gui import home, host, texts
from test_gui_goggles import FakeSession, integra_nodes, make_api

import device_profiles  # noqa: E402,I001
import winpnp  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / 'gui' / 'ui'
INTEGRA_BUS = 'e3t-5VPDKCA00399NQ'
INTEGRA = [{'mi': None, 'bus_name': INTEGRA_BUS},          # = test_gui_integra_home.INTEGRA (e3t-<serial>)
           {'mi': 0, 'service': 'usb_rndis', 'cls': 'Net', 'name': 'Remote NDIS based Internet Sharing Device'},
           {'mi': 2, 'service': 'USBSTOR', 'cls': 'USB', 'name': 'USB Mass Storage Device'},
           {'mi': 3, 'service': '', 'cls': 'USBDevice', 'name': 'bulk'}]
PICTURE = {'state': 'picture', 'kind': 'picture', 'text': 'Showing your screen'}
REFUSAL = {'kind': 'bridge', 'reason': 'ended', 'clean': False, 'code': texts.CONSENT_CODE, 'text': 'refused'}


def _window(monkeypatch, nodes=None, listing=INTEGRA):
    """GogglesApi + HomeApi on one Bus, as host.build wires them (Home's Start reads a DeviceWatch)."""
    holder = {'nodes': nodes if nodes is not None else integra_nodes(), 'listing': listing}
    monkeypatch.setattr(winpnp, 'list_goggles', lambda bus_name=None: holder['listing'])
    monkeypatch.setattr(gg, '_log', lambda text: None)
    session, bus = FakeSession(), host.Bus()
    gapi = gg.GogglesApi(session, bus.emit, pnp=lambda: winpnp.dji_devices(holder['nodes']), opener=lambda u: True)
    hapi = home.HomeApi(session, bus)
    hapi._devices = home.DeviceWatch(session, bus, lister=home.goggles_on_usb)
    return session, bus, gapi, hapi, holder


def _refuse(bus):
    bus.emit('session_end', REFUSAL)
    bus.emit('status', dict(REFUSAL, state='error', kind=None))


# ---- M1 / A2: after the consent refusal, only the Goggles screen's ticked risk box starts that device -------------
def test_a2_bar_start_after_the_consent_refusal_starts_nothing(monkeypatch):
    """Adversary A2 (adapted): the bar's / Home's Start (HomeApi.start, = shell ggl.start) after the refusal."""
    session, bus, gapi, hapi, _ = _window(monkeypatch)
    _refuse(bus)
    row = gapi.devices()['devices'][0]
    assert row['risk'] is True and row['model'] == gg.ANSWERED_G2_MODEL
    for chosen in (gapi.devices()['selected'], row['bus_name']):           # nothing chosen / the row chosen
        if chosen:
            assert gapi.select(chosen)['ok']
        r = hapi.start({'preset': None, 'goggles': gapi.devices()['selected']})
        assert not [c for c in session.calls if c[0] == 'bridge'], (chosen, session.calls, r)


def test_m1_home_start_answers_the_bridge_code_and_names_the_button(monkeypatch):
    """Review M1: the refused device leads to the Goggles screen with one sentence naming its button; Home's ready card
    shows the way to the risk box (risk true) instead of Start; only start_bridge(True) starts it, with the consent."""
    session, bus, gapi, hapi, _ = _window(monkeypatch)
    assert hapi._devices.read()['risk'] is False                          # before: an Integra, Start on Home
    _refuse(bus)
    r = hapi.start({})
    assert r['ok'] is False and r['error']['code'] == 'bridge' and r['screen'] == 'goggles'
    assert r['error']['text'] == texts.BOX_START_TEXT and '"Start Goggles 2"' in r['error']['text']
    assert not session.calls
    card = hapi._devices.read()
    assert card['risk'] is True and card['device'] == gg.ANSWERED_G2_MODEL and 'before' not in card
    assert gapi.start_bridge(False)['error']['code'] == 'risk_not_accepted' and not session.calls
    assert gapi.start_bridge(True)['ok']
    assert session.calls == [('bridge', [device_profiles.BRIDGE_FLAG, gg.CONSENT_FLAG])]


def test_m1_a_goggles_2_named_on_usb_is_never_started_by_home_even_with_the_box_ticked(monkeypatch):
    """Review M1, the USB-named Goggles 2: Home's Start (the bar) cannot carry the tick, so it starts nothing."""
    session, bus, gapi, hapi, _ = _window(monkeypatch, listing=[{'mi': None, 'bus_name': 'DJI Goggles 2-6F5E4D'}])
    r = hapi.start({})
    assert r['error']['code'] == 'bridge' and r['error']['text'] == texts.BOX_START_TEXT and not session.calls


def test_m4_the_mark_belongs_to_the_refused_device_not_to_the_run(monkeypatch):
    """Review m4: an Integra plugged in after the refused Goggles 2 is not marked; the mark goes when its device
    leaves the USB list."""
    other = 'e3t-OTHERINTEGRA01'
    session, bus, gapi, hapi, holder = _window(monkeypatch)
    _refuse(bus)                                                            # nothing chosen: the only bridge device
    assert gapi._marks.names() == {INTEGRA_BUS.lower()}
    holder['nodes'] = integra_nodes() + integra_nodes(inst_tail='6&9F9F9F9&0&4', bus=other, tag='c3')
    rows = {r['bus_name']: r for r in gapi.devices()['devices']}
    assert rows[INTEGRA_BUS]['risk'] is True and rows[other]['risk'] is False
    assert rows[other]['model'] != gg.ANSWERED_G2_MODEL
    holder['listing'] = [dict(INTEGRA[0], bus_name=other)] + INTEGRA[1:]
    assert hapi._devices.read()['risk'] is False                           # Home: the other Integra starts there
    assert hapi.start({})['ok'] and session.calls == [('bridge', [device_profiles.BRIDGE_FLAG])]
    holder['nodes'] = integra_nodes(inst_tail='6&9F9F9F9&0&4', bus=other, tag='c3')    # the Goggles 2 left
    gapi.devices()
    assert gapi._marks.names() == frozenset()
    holder['nodes'] = integra_nodes()                                      # it comes back: a fresh start, no mark
    assert gapi.devices()['devices'][0]['risk'] is False


def test_m4_the_session_device_is_marked_even_when_the_choice_differs(monkeypatch):
    session, bus, gapi, hapi, _ = _window(monkeypatch)
    session.last_options = ['--experimental-bridge', '--goggles', INTEGRA_BUS]
    _refuse(bus)
    assert gapi._marks.covers(INTEGRA_BUS) and not gapi._marks.covers('e3t-OTHERINTEGRA01')


# ---- A1: the bar's Stop never turns into a Start a press was not aimed at ------------------------------------------
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
FAKE = (Path(__file__).resolve().parent / 'u161_fix1_fake_api.js')


@pytest.fixture(scope='module')
def shell_server():
    if not os.path.exists(EDGE):
        pytest.skip('Edge not on this PC')
    tmp = Path(tempfile.mkdtemp(prefix='ggl-fix1-'))
    ui = tmp / 'ui'
    shutil.copytree(UI, ui)
    shutil.copy(FAKE, ui / 'fake.js')
    shell = (ui / 'shell.html').read_text(encoding='utf-8')
    assert '<script>\n(function(){' in shell
    (ui / 'shell.html').write_text(shell.replace('<script>\n(function(){', '<script src="fake.js"></script>\n<script>\n'
                                                 '(function(){', 1), encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield tmp, srv.server_address[1]
    srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)


def run_shell(server, scen, delay):
    tmp, port = server
    url = 'http://127.0.0.1:%d/shell.html?scen=%s&delay=%d' % (port, scen, delay)
    r = subprocess.run([EDGE, '--headless=new', '--disable-gpu', '--user-data-dir=' + str(tmp / ('edge-' + scen)),
                        '--virtual-time-budget=%d' % (6000 + delay), '--dump-dom', url],
                       capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    m = re.search(r'<pre id="adv-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-500:] + r.stderr[-500:]
    return json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&'))


def test_a1_control_the_harness_drives_the_bar(shell_server):
    """Control: 3 s after a session ended by itself, a press on the bar is a real Start (the harness works)."""
    out = run_shell(shell_server, 'self_end', 3000)
    assert out['seen'][0] == 'stop:Stop:false', out           # streaming: the bar shows an enabled red Stop
    assert out['calls'] == ['start'], out


def test_a1_a_press_aimed_at_stop_never_starts_after_the_session_ended_by_itself(shell_server):
    """Adversary A1: the session ended by itself; 300 ms later the press aimed at Stop lands on the same button."""
    out = run_shell(shell_server, 'self_end', 300)
    assert out['seen'][0] == 'stop:Stop:false', out
    assert 'start' not in out['calls'], out


def test_a1_a_double_click_on_stop_never_starts_a_new_stream(shell_server):
    """Adversary A1: a double-click on Stop while the stop is quick never yields stop + start."""
    out = run_shell(shell_server, 'double', 250)
    assert out['calls'][:1] == ['stop'], out
    assert 'start' not in out['calls'], out


def test_m2_the_bars_stop_and_play_icons_show(shell_server):
    """Review m2: the bar's <svg> icon was never shown (`.hidden` is not an SVG property)."""
    out = run_shell(shell_server, 'icon', 2000)
    assert out['seen'][1:] == ['icon:stop:shown', 'icon:start:shown'], out
    src = (UI / 'shell.html').read_text(encoding='utf-8')
    assert not re.search(r"\$\('(bar-run-icon|pill-icon)'\)\.hidden\s*=", src)


def test_m3_build_it_with_us_from_an_error_carries_the_error(shell_server):
    """Review m3: the bar's Build it with us while the window shows an error passes that error as the problem line."""
    out = run_shell(shell_server, 'build', 300)
    assert 'build:Could not start: see me@example.com' in out['calls'], out


def test_a1_the_guard_is_at_least_600_ms_and_only_delays_a_start():
    """Brief rule 2 as corrected in round 2 (B1): the guard restarts on each change to a non-running state and only
    delays a Start (a shown Stop is never disabled by it); monotonic clock; a click is handled by the action the
    button showed."""
    src = (UI / 'shell.html').read_text(encoding='utf-8')
    ms = int(re.search(r'const GUARD_MS = (\d+);', src).group(1))
    assert ms >= 600
    fn = src.split('function runButton(s){', 1)[1].split('\n  }\n', 1)[0]
    assert 'if (shownState !== null && s !== shownState && !running) {' in fn and 'guardUntil = now() + GUARD_MS;' in fn
    assert '(!running && now() < guardUntil)' in fn and 'Date.now()' not in fn
    assert 'if (stop !== (RUNNING.indexOf(ggl.state) >= 0)) { runButton(ggl.state); return; }' in src


# ---- A3: what the window shows locked is refused by the API while a session runs -----------------------------------
G3A, G3B = 'Goggles3-AAAAAAAAAA01', 'Goggles3-BBBBBBBBBB02'


def _two_g3(busy):
    return make_api(stock_mode('AAAAAAAAAA01', G3A, 'a1') + stock_mode('BBBBBBBBBB02', G3B, 'b1'),
                    session=FakeSession(busy=busy), count=lambda v: None)


def test_a3_the_choice_is_refused_by_the_api_while_a_session_runs():
    """Adversary A3 (adapted)."""
    api, s = _two_g3(busy=True)
    api._selected = G3A
    api._bus.emit('status', PICTURE)
    r = api.select(G3B)
    assert r['ok'] is False and r['error']['code'] == 'busy', r
    assert api.select('')['ok'] is False and api._selected == G3A
    s._busy = False
    assert api.select(G3B)['ok'] and api._selected == G3B                 # idle: the choice works as before


def test_a3_the_360_switch_starts_on_the_streaming_goggles_not_a_choice_made_mid_stream():
    """Adversary A3 (adapted): even with a newer choice in the api, the switch takes the stopped session's goggles."""
    api, s = _two_g3(busy=True)
    api._selected = G3B                                                     # a choice that is not the streaming one
    s.last_options = ['--goggles', G3A]
    api._bus.emit('status', PICTURE)
    api.watch_web360('deovr', None)
    web = [c for c in s.calls if c[0] == 'web360']
    assert web and web[0][1][-2:] == ['--goggles', G3A], s.calls


def test_m1_the_model_comes_from_the_answer_never_from_a_refusal_that_lists_the_codes():
    """Review m1: the bridge's refusal for another device names the supported codes; the report gives the answer."""
    import feedback as fb
    refusal = ('Problem: The device answered the identity request as "WM170 V01", not as DJI Goggles 2 (E3T ZV900) '
               'or Goggles Integra (E3T ZV901)')
    start = 'DJI Goggles Integra / Goggles 2 path (Goggles 2: experimental). The goggles keep their firmware;'
    model = fb.detected_model([start, refusal])
    assert 'Goggles 2' not in model and 'Integra' not in model and 'WM170 V01' in model, model
    assert fb.detected_model([start, 'The device answered the identity request as "E3T ZV901 X"']) == \
        'DJI Goggles Integra'
    assert fb.detected_model([start, 'Supported: DJI Goggles 2 (E3T ZV900)']) == fb.BRIDGE_UNIDENTIFIED
    assert fb.detected_model([start, "[bridge] {'event': 'ready', 'identity': 'E3T ZV900 AC'}"]) == 'DJI Goggles 2'


def test_m5_no_bare_colon_and_no_key_in_the_window_programs_own_texts():
    """Review m5: dropping a sentence with a key leaves no dangling head; the message box and the printed text of the
    window program name no command-line key."""
    import gui
    assert texts.window_text('Could not start: run it with --cli') == 'Could not start.'
    assert texts.window_text('Fatal: x\n  Hint: start with --capture=gdigrab') == 'Fatal: x'
    for probe in ('Could not start: run it with --cli', 'Fatal: x\n  Hint: start with --capture=gdigrab',
                  'Problem: the goggles stopped. Try: --restore-usb', 'Hint: --cli'):
        out = texts.window_text(probe)
        assert not texts.KEY.search(out) and not re.search(r':\s*$', out, re.M), (probe, out)
    for text in (gui.START_ERROR, gui.WINDOW_MISSING):
        assert not texts.KEY.search(text.replace('%%', '%')), text


def test_m6_good_first_issues_opens_the_good_first_issue_label():
    """Review m6: the door "Good first issues" lists the `good first issue` label (it listed `level: 20$-chat`)."""
    import urllib.parse
    from gui import community
    url = community.LINKS['good_first']
    assert url.startswith('https://github.com/AndriiShramko/shramko-goggles-link/issues?')
    assert urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)['q'] == ['is:open label:"good first issue"']
    assert 'Good first issues' in (UI / 'shell.html').read_text(encoding='utf-8')


def test_a3_settings_are_refused_while_a_session_runs():
    session = FakeSession(busy=True)
    r = home.HomeApi(session, host.Bus()).set_settings({'preset': 'sharp'})
    assert r['ok'] is False and r['error']['code'] == 'busy'
