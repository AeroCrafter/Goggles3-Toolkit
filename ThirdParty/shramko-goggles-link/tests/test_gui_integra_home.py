"""U5 (lead 26, G8 B on 34af1f2 with a real DJI Goggles Integra only): Home names a Goggles 2 / Integra, says what to
do on the goggles and leads to the Goggles screen; its own Start never runs the Goggles 3 session for it.

F1: Home showed "e3t connected." and one Start; F2: that Start ran the Goggles 3 session ("Switching the goggles to
service mode") and ended on the console's refusal. Read-only PnP data only (the listing is faked here).
"""
from pathlib import Path

import gui.jsapi as js
import shramko_goggles_link  # noqa: F401 - puts orchestrator/ on sys.path
from gui import home, host, stream, texts

import device_profiles  # noqa: E402,I001
import winpnp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HOME_HTML = ROOT / 'gui' / 'ui' / 'screens' / 'home.html'
HINT = ('On the goggles open More > DJI Virtual Flight and keep that screen, then start them on the Goggles '
        'screen.')

# the real Integra (docs/wip/goggles2-live.md, G8 B): bus name e3t-<serial>, RNDIS + mass storage + bulk, no adb
INTEGRA = [{'mi': None, 'bus_name': 'e3t-5VPDKCA00399NQ'},
           {'mi': 0, 'service': 'usb_rndis', 'cls': 'Net', 'name': 'Remote NDIS based Internet Sharing Device'},
           {'mi': 2, 'service': 'USBSTOR', 'cls': 'USB', 'name': 'USB Mass Storage Device'},
           {'mi': 3, 'service': '', 'cls': 'USBDevice', 'name': 'bulk'}]
G3 = [{'mi': None, 'bus_name': 'Goggles3-1234'}, {'mi': 3, 'service': '', 'cls': 'USBDevice', 'name': 'bulk'}]


def test_texts_are_the_u5_texts():
    assert home.BRIDGE_DEVICE == 'DJI Goggles 2 (experimental)'          # u161-ux S1: the Integra is supported
    assert home.INTEGRA_DEVICE == 'DJI Goggles Integra'
    assert home.BRIDGE_HINT == HINT
    assert 'Switch the goggles on' not in HINT and 'service mode' not in HINT


def test_integra_on_usb_is_named_and_told_what_to_do(monkeypatch):
    monkeypatch.setattr(winpnp, 'list_goggles', lambda: INTEGRA)
    # u161-ux S1: the Integra (e3t-<serial>, the bridge layout) is supported: its name, Start here, a before-Start line
    # u161-ux S2 r1 (review 28 M1): the bridge result also carries the device's full USB name (Goggles 2 marks)
    assert home.goggles_on_usb() == ('ready', 'DJI Goggles Integra connected.', home.INTEGRA_DEVICE, 'bridge',
                                     {'risk': False, 'bus_name': 'e3t-5VPDKCA00399NQ', 'before': home.BEFORE_START_VF})
    monkeypatch.setattr(winpnp, 'list_goggles', lambda: [{'mi': None, 'bus_name': 'DJI Goggles Integra-1A2B3C'}])
    assert home.goggles_on_usb()[3:] == ('bridge', {'risk': False, 'bus_name': 'DJI Goggles Integra-1A2B3C',
                                                    'before': home.BEFORE_START_VF})
    monkeypatch.setattr(winpnp, 'list_goggles', lambda: [{'mi': None, 'bus_name': 'DJI Goggles 2-6F5E4D'}])
    assert home.goggles_on_usb() == ('ready', HINT, home.BRIDGE_DEVICE, 'bridge',
                                     {'risk': True, 'bus_name': 'DJI Goggles 2-6F5E4D'})


def test_goggles3_and_n3_are_unchanged(monkeypatch):
    monkeypatch.setattr(winpnp, 'list_goggles', lambda: G3)
    name = device_profiles.lookup('zv902').name
    assert home.goggles_on_usb() == ('ready', home.READY_TEXT % name, name)
    monkeypatch.setattr(winpnp, 'list_goggles', lambda: [{'mi': None, 'bus_name': 'GogglesN3-FAKE01'}] + INTEGRA[1:])
    assert len(home.goggles_on_usb()) == 3                                      # N3: refused path, not the bridge


def test_device_watch_carries_the_bridge_path():
    bus = host.Bus()
    session = stream.Session(core=None, emit=bus.emit)
    seq = iter([('ready', HINT, home.BRIDGE_DEVICE, 'bridge'), ('ready', home.READY_TEXT % 'G3', 'G3')])
    w = home.DeviceWatch(session, bus, lister=lambda: next(seq))
    p = w.check()
    assert p == {'state': 'ready', 'kind': None, 'text': HINT, 'device': home.BRIDGE_DEVICE, 'path': 'bridge'}
    assert w.seen['path'] == 'bridge' and bus.last['status']['path'] == 'bridge'
    api = home.HomeApi(session, bus)
    assert api.status()['path'] == 'bridge'
    assert 'path' not in w.check() and 'path' not in w.seen                      # a Goggles 3 again: no path


class FakeSession:
    def __init__(self):
        self.runs = []

    def run_session(self, kind, options):
        self.runs.append((kind, options))
        return js.ok()

    def busy(self):
        return False


class Watch:
    def __init__(self, seen):
        self.seen = seen


def test_home_start_does_not_run_the_goggles3_session_for_a_bridge_device():
    s = FakeSession()
    api = home.HomeApi(s, host.Bus())
    api._devices = Watch({'state': 'ready', 'path': 'bridge'})
    r = api.start({})
    assert s.runs == []                                                         # nothing started, no service mode
    # u161-ux S2 r1 (review 28 M1): the answer names the button to press on the Goggles screen
    assert r['ok'] is False and r['error'] == {'code': 'bridge', 'text': texts.BOX_START_TEXT} and r['screen'] == 'goggles'
    api._devices = Watch({'state': 'ready', 'device': 'DJI Goggles 3'})
    assert api.start({})['ok'] and s.runs == [('picture', [])]                  # Goggles 3: unchanged
    api._devices = None
    assert api.start({})['ok'] and len(s.runs) == 2


def test_a1_home_start_drops_the_bridge_flags_of_the_window_start():
    import bridge_goggles2
    assert home.BRIDGE_ONLY[0] == device_profiles.BRIDGE_FLAG
    assert set(home.BRIDGE_ONLY[1:]) == set(shramko_goggles_link.BRIDGE_ONLY_FLAGS)
    assert set(home.BRIDGE_ONLY_VALUES) <= set(bridge_goggles2.VALUE_OPTIONS)
    s = FakeSession()
    base = ['--experimental-bridge', '--preset', 'fps', '--bridge-probe', '--bridge-seconds', '5',
            '--experimental-bridge=1', '--bridge-bitrate-mbps=20', '--monitor', '2']
    api = home.HomeApi(s, host.Bus(), base_options=base)
    assert api.start({})['ok'] and s.runs == [('picture', ['--preset', 'fps', '--monitor', '2'])]


def test_build_gives_home_the_device_watch():
    program = host.build([], core=object())
    assert program.desktop.home._devices() is program.devices


def test_console_refusal_of_a_bridge_device_says_virtual_flight():
    vf = '  Before that, on the goggles open More > DJI Virtual Flight and keep that screen.\n'
    for bus in ('e3t-5VPDKCA00399NQ', 'DJI Goggles Integra-1A2B3C', 'DJI Goggles 2-6F5E4D'):
        code = device_profiles.classify_usb(bus, {0: 'rndis', 2: 'storage'})[0]
        text = shramko_goggles_link.not_goggles3_text(bus, code)
        assert vf in text, bus
        assert text.index(device_profiles.BRIDGE_FLAG) < text.index(vf)        # right after the experimental path
    assert 'Virtual Flight' not in shramko_goggles_link.not_goggles3_text('GogglesN3-FAKE01', 'zv300')


def test_home_html_shows_the_hint_and_the_goggles_button_for_a_bridge_device():
    html = HOME_HTML.read_text(encoding='utf-8')
    assert 'id="home-goggles" type="button" data-nav="goggles" hidden' in html
    assert '<span data-i18n="home.open_the_goggles_screen">Open the Goggles screen</span>' in html   # u161-i18n
    assert 'id="home-hint" hidden' in html
    assert "const bridge = p.path === 'bridge', boxed = bridge && p.risk !== false;" in html
    assert "$('home-hint').hidden = !hint; $('home-goggles').hidden = !boxed; $('home-start').hidden = boxed;" in html
    # u161-ux S2 item 8: Home's Start is the shell's ggl.start (the bar's too): it opens the Goggles screen, Home says why
    shell = (ROOT / 'gui' / 'ui' / 'shell.html').read_text(encoding='utf-8')
    assert "if (r && !r.ok && r.error && r.error.code === 'bridge') ggl.go(r.screen || 'goggles');" in shell
    assert ("ggl.start(btn).then(r => { if (r && !r.ok) say((r.error && r.error.text) || ggl.t('home.could_not_start')); },"
            in html)   # u161-i18n: keyed
