"""Train GUI lane B, stage B1: the Goggles table (gui/goggles.py devices / select).

Two DJI devices with the same USB id 2CA3:0020 on synthetic PnP nodes: our Goggles 3 in stock mode and our Integra as
it really shows (bus name e3t-<serial>, RNDIS + mass storage + bulk), plus a named N3. Rows are told apart by the bus
name; the path column is the launcher's own `device_profiles.dispatch` with the flag; the N3 is refused. Read only:
the table and the selection never open a device, bind a driver, run adb or start a session.
"""
import pytest

import device_profiles
import winpnp
from fake_pnp import PREFIX, node, stock_mode
from gui import jsapi as js

G3_BUS = 'Goggles3-753XN9N702FSPF'
INTEGRA_BUS = 'e3t-5VPDKCA00399NQ'          # what our Integra reports on USB (live 2026-12-04, lane-b.md B0)
N3_BUS = 'GogglesN3-FAKE01'


def integra_nodes(inst_tail='6&2B1C3D4&0&3', bus=INTEGRA_BUS, tag='b2'):
    """The Goggles 2 / Integra layout: MI_00 RNDIS, MI_02 mass storage, bulk MI_03..07. Windows handed the serial id
    to the device that enumerated first, so this one has a '&' id: only the bus name tells it apart (D9)."""
    parent = f'{PREFIX}\\{inst_tail}'
    return [node(parent, 'USB Composite Device', bus),
            node(f'{PREFIX}&MI_00\\7&{tag}&0&0000', 'Remote NDIS based Internet Sharing Device', service='rndis',
                 parent=parent, cls='Net'),
            node(f'{PREFIX}&MI_02\\7&{tag}&0&0002', 'USB Mass Storage Device', service='USBSTOR', parent=parent,
                 cls='DiskDrive')] + [
        node(f'{PREFIX}&MI_{mi:02d}\\7&{tag}&0&{mi:04d}', 'BULK Interface', service='libusb0_device', parent=parent)
        for mi in (3, 4, 5, 6, 7)]


def two_devices():
    return stock_mode('753XN9N702FSPF', G3_BUS, 'a1') + integra_nodes()


class FakeSession:
    """Records every run_session; the real one is lane A's gui/stream.Session."""

    def __init__(self, result=None, busy=False):
        self.calls, self.result, self._busy = [], result, busy

    def run_session(self, kind, options):
        self.calls.append((kind, list(options)))
        return self.result if self.result is not None else js.ok(kind=kind)

    def clean_stop(self, reason):
        self.calls.append(('clean_stop', reason))
        return js.ok(clean=True, text='')

    def busy(self):
        return self._busy


class Bus:
    def __init__(self):
        self.last, self.events = {}, []

    def emit(self, name, payload):
        self.last[name] = payload
        self.events.append((name, payload))


def make_api(nodes=None, session=None, **kw):
    from gui.goggles import GogglesApi
    session = session or FakeSession()
    pnp = (lambda: winpnp.dji_devices(nodes)) if nodes is not None else None
    kw.setdefault('opener', lambda url: True)     # u161-ux: tests never open a real browser
    kw.setdefault('flat_wait_s', 0.3)
    return GogglesApi(session, Bus().emit, pnp=pnp, **kw), session


@pytest.fixture
def read_only(monkeypatch):
    """Every step that could open, bind or talk to a device raises; usb_nodes gives the synthetic list."""
    import deploy_goggles3
    import goggles_usb

    def boom(*a, **k):
        raise AssertionError('the table touched a device')
    for mod, name in ((winpnp, 'bind_winusb'), (winpnp, 'run_elevated'), (winpnp, 'close_dji_assistant'),
                      (goggles_usb, 'detect'), (goggles_usb, 'enable')):
        if hasattr(mod, name):
            monkeypatch.setattr(mod, name, boom)
    monkeypatch.setattr(goggles_usb.Goggles, 'open', boom)
    monkeypatch.setattr(deploy_goggles3.Adb, '__init__', boom)
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    nodes = two_devices() + stock_mode('N3SERIAL01', N3_BUS, 'c3')
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: list(nodes))
    return nodes


def test_two_same_id_devices_are_two_rows_by_bus_name(read_only):
    from gui.goggles import BRIDGE_MODEL, GogglesApi
    session = FakeSession()
    api = GogglesApi(session, Bus().emit)                 # the default path: winpnp.dji_devices() over usb_nodes()
    res = api.devices()
    assert res['ok'] is True
    rows = {r['bus_name']: r for r in res['devices']}
    assert list(rows) == [G3_BUS, INTEGRA_BUS, N3_BUS]
    g3, integra, n3 = rows[G3_BUS], rows[INTEGRA_BUS], rows[N3_BUS]
    assert (g3['model'], g3['path'], g3['supported'], g3['experimental']) == ('DJI Goggles 3', 'receiver', True, False)
    # u161-ux S1 item 3: the Integra (e3t-<serial>, the bridge layout) is supported, no experimental label
    assert (integra['model'], integra['path'], integra['supported'], integra['experimental']) == \
        (BRIDGE_MODEL, 'bridge', True, False)
    assert integra['code'] is None and g3['code'] == 'zv902'
    assert (n3['model'], n3['path'], n3['supported']) == ('DJI Goggles N3', 'refused', False)
    assert all(r['state'] == 'connected' and r['selected'] is False for r in rows.values())
    assert session.calls == []


def test_path_column_is_the_launchers_dispatch(read_only):
    api, _ = make_api()
    for row, dev in zip(api.devices()['devices'], winpnp.dji_devices()):
        assert row['path'] == device_profiles.dispatch(dev['code'], dev['verdict'], experimental=True)


def test_named_integra_and_goggles2_rows():
    nodes = integra_nodes('6&AA&0&1', 'DJI Goggles Integra-1A2B', 'd4') + integra_nodes('6&BB&0&2', 'Goggles2-9F8E', 'e5')
    api, _ = make_api(nodes)
    rows = api.devices()['devices']
    assert [(r['model'], r['code'], r['path']) for r in rows] == [
        ('DJI Goggles Integra', 'zv901', 'bridge'), ('DJI Goggles 2', 'zv900', 'bridge')]


def test_select_by_bus_name_and_the_launcher_picks_that_one(read_only):
    api, session = make_api()
    assert api.select('Goggles3')['error']['code'] == 'unknown'            # a prefix is not a row
    assert api.select('USB\\VID_2CA3&PID_0020')['error']['code'] == 'unknown'
    assert api.select(INTEGRA_BUS) == js.ok(bus_name=INTEGRA_BUS)
    rows = {r['bus_name']: r for r in api.devices()['devices']}
    assert rows[INTEGRA_BUS]['selected'] and not rows[G3_BUS]['selected']
    assert api.devices()['selected'] == INTEGRA_BUS
    nodes = read_only
    # the launcher's own choice by that name (winpnp.pick_device, used by --goggles) is that device, not the other
    assert winpnp.pick_device(nodes, bus_name=INTEGRA_BUS)['bus_name'] == INTEGRA_BUS
    assert winpnp.pick_device(nodes, bus_name=G3_BUS)['bus_name'] == G3_BUS
    assert api.select('') == js.ok(bus_name=None) and api.devices()['selected'] is None
    assert session.calls == []


def test_a_drone_is_a_refused_row_and_never_chosen_for_the_bridge():
    nodes = stock_mode('DRONE1', 'Avata2-ABC', 'f6') + integra_nodes()
    api, session = make_api(nodes)
    rows = {r['bus_name']: r for r in api.devices()['devices']}
    assert rows['Avata2-ABC']['path'] == 'refused' and rows['Avata2-ABC']['kind'] == 'other'
    assert api.start_bridge(True)['ok'] is True
    assert session.calls == [('bridge', ['--experimental-bridge'])]   # one goggles: the launcher chooses as on the console


def test_driver_problem_and_service_mode_states():
    from fake_pnp import adb_mode
    nodes = adb_mode('753XN9N702FSPF', G3_BUS, 'a1') + integra_nodes()
    nodes[-1]['problem'] = 28
    api, _ = make_api(nodes)
    states = {r['bus_name']: r['state'] for r in api.devices()['devices']}
    assert states == {G3_BUS: 'service mode', INTEGRA_BUS: 'driver problem (code 28)'}


def test_a_usb_list_failure_is_a_calm_error():
    from gui.goggles import GogglesApi

    def broken():
        raise OSError('SetupDi failed')
    api = GogglesApi(FakeSession(), Bus().emit, pnp=broken)
    assert api.devices()['error']['code'] == 'failed'
    assert api.select(G3_BUS)['error']['code'] == 'failed'


def test_the_host_builds_this_class_as_session_emit():
    from gui import host
    from gui.goggles import GogglesApi
    bus = host.Bus()
    api = host.lane_handler('goggles', 'GogglesApi', FakeSession(), bus)
    assert type(api) is GogglesApi and api._bus is bus
    assert js.public_methods(GogglesApi) == js.public_methods(js.GogglesApi)   # no method JS could call beyond the contract


def test_devices_carry_the_notices_byte_for_byte():
    import bridge_goggles2
    import n3_report
    res = make_api([])[0].devices()
    assert res['devices'] == []
    assert res['bridge_notice'] == bridge_goggles2.EXPERIMENTAL_NOTICE
    assert res['virtual_flight'] == bridge_goggles2.VIRTUAL_FLIGHT_HINT
    assert res['n3_consent'] == n3_report.CONSENT


# -- the spec block and the two screens ---------------------------------------------------------------------

def test_spec_lists_gui_goggles_in_lane_bs_marked_block(tmp_path):
    from pathlib import Path

    from test_spec_hiddenimports import _spec_hiddenimports
    assert 'gui.goggles' in set(_spec_hiddenimports(tmp_path))
    spec = (Path(__file__).resolve().parents[1] / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    block = spec.split('# --- lane B: gui modules ---\n', 1)[1].split('# --- end lane B ---', 1)[0]
    assert block == "hiddenimports += ['gui.goggles']\n"


@pytest.mark.parametrize('screen', ['goggles', 'video360'])
def test_screens_call_only_contract_methods_and_never_inject_markup(screen):
    import re
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'screens' / (screen + '.html')).read_text(encoding='utf-8')
    called = set(re.findall(r'api\.(\w+)\.(\w+)\(', html))
    allowed = {('goggles', m) for m in js.public_methods(js.GogglesApi)} | {('home', 'status'), ('home', 'stop')}
    assert called and called <= allowed
    assert 'innerHTML' not in html                       # bus names and texts from Python go in as textContent only
    assert '#scr-%s ' % screen in html and 'ggl.on(' in html
    if screen == 'goggles':
        assert "start_bridge($('gg-risk').checked === true)" in html and "n3_report($('gg-n3ack').checked === true)" in html
    else:
        assert "watch('deovr')" in html and 'api.goggles.pose()' in html
