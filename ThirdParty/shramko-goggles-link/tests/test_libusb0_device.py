"""Lane t2-u-libusb0: Goggles 3 on DJI's libusb0_device driver (DJI Assistant 2) are reached with no USB setup.

The fake libusb0 backend reproduces what libusb0_device.dll showed on our Goggles 3 on 03.12.2026
(U:/Temp/goggles-video/train-2/usb-diag/diag1_enum.txt, diag2_ident.txt; serial replaced): five nodes, one
per bulk interface MI_03..MI_07, each with a device descriptor whose iProduct (11..15) names the interface
string 'BULK Interface', while string 2 of the device is its product string = PnP bus name. Nothing is opened.
"""
import sys
import types

import pytest

import goggles_usb
import winpnp

PREFIX = 'USB\\VID_2CA3&PID_0020'
G3_BUS = 'Goggles3-SERIALG3'
INTEGRA_BUS = 'e3t-SERIALG3'          # the Integra reports the same USB serial as the Goggles 3


def _pnp(inst_tail, bus_name, tag, port):
    """PnP nodes of one DJI device in normal mode, as on our PC: RNDIS MI_00, storage MI_02, bulk MI_03..07."""
    parent = f'{PREFIX}\\{inst_tail}'

    def n(inst, service, cls, bus='', par='USB\\ROOT_HUB30\\X'):
        return {'id': inst, 'mi': winpnp._ids(inst)[2], 'service': service, 'cls': cls, 'name': 'x',
                'bus_name': bus, 'problem': 0, 'parent': par, 'location': port if bus else ''}
    out = [n(parent, 'usbccgp', 'USB', bus_name),
           n(f'{PREFIX}&MI_00\\6&{tag}&0&0000', 'usbrndis6', 'Net', par=parent),
           n(f'{PREFIX}&MI_02\\6&{tag}&0&0002', 'USBSTOR', 'USB', par=parent)]
    out += [n(f'{PREFIX}&MI_{mi:02d}\\6&{tag}&0&{mi:04d}', 'libusb0_device', 'libusb-win32 devices', par=parent)
            for mi in (3, 4, 5, 6, 7)]
    return out


class _Intf(list):
    def __init__(self, num, ep_out, ep_in):
        list.__init__(self, [types.SimpleNamespace(bEndpointAddress=ep_out),
                             types.SimpleNamespace(bEndpointAddress=ep_in)])
        self.bInterfaceNumber = num
        self.bInterfaceClass, self.bInterfaceSubClass, self.bInterfaceProtocol = 0xFF, 0x43, 0x01


class _Node:
    """One libusb0_device node as observed: device descriptor rewritten per interface, strings from the device."""

    def __init__(self, mi, product, readable=True):
        self.mi = mi
        self.iProduct = 8 + mi
        self.strings = {1: 'DJI', 2: product, 3: 'SERIALG3', 4: 'rndis,mass_storage,bulk,acm',
                        self.iProduct: 'BULK Interface'} if readable else {}
        self.cfg = [_Intf(mi, mi, 0x80 | (mi + 1))]

    def get_active_configuration(self):
        return self.cfg


def _device(product, readable=True):
    return [_Node(mi, product, readable) for mi in (3, 4, 5, 6, 7)]


@pytest.fixture
def usb_world(monkeypatch):
    """Install PnP nodes and libusb0 nodes; returns a dict with the enumeration counter."""
    import usb.core
    import usb.util
    state = {'pnp': [], 'libusb0': [], 'enumerated': 0}

    def find(find_all=True, idVendor=None, idProduct=None, backend=None):
        state['enumerated'] += 1
        return list(state['libusb0'])

    def get_string(dev, index, langid=None):
        if index not in dev.strings:
            raise ValueError('STALL')
        return dev.strings[index]

    monkeypatch.setattr(goggles_usb.sys, 'platform', 'win32')
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: state['pnp'])
    monkeypatch.setattr(goggles_usb, '_system32', lambda name: 'C:/fake/System32/' + name
                        if name == 'libusb0_device.dll' else None)
    monkeypatch.setattr(goggles_usb, 'libusb0_dlls', lambda: ['C:/fake/System32/libusb0_device.dll'])
    monkeypatch.setattr(goggles_usb, '_libusb0_backend',
                        lambda dll: types.SimpleNamespace(shramko_layout={'name': 'dji'}))
    monkeypatch.setattr(usb.core, 'find', find)
    monkeypatch.setattr(usb.util, 'get_string', get_string)
    return state


def test_goggles3_on_libusb0_device_open_without_setup(usb_world):
    """The node of 03.12.2026: product string 'BULK Interface' on every node; old code raised NoDriver."""
    usb_world['pnp'] = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    usb_world['libusb0'] = g3 = _device(G3_BUS)
    g = goggles_usb.Goggles.open()
    assert [(link.iface, link.ep_out, link.ep_in) for link in g.links] == [(4, 0x04, 0x85)]
    assert g.links[0].dev is g3[1]
    assert g.links[0].model_code == 'zv902'
    assert g.driver == 'libusb0_device.dll (dji layout)'


def test_two_dji_devices_stay_strict(usb_world):
    """Goggles 3 and Integra on USB, same serial: only nodes that report the Goggles 3 bus name get a link."""
    integra_pnp = _pnp('SERIALG3', INTEGRA_BUS, '1A2B3C', 'Port_#0002.Hub_#0001')
    usb_world['pnp'] = integra_pnp + _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    integra, g3 = _device(INTEGRA_BUS), _device(G3_BUS)
    for order in (integra + g3, g3 + integra):
        usb_world['libusb0'] = order
        g = goggles_usb.Goggles.open()
        assert [link.dev for link in g.links] == [g3[1]]


def test_two_dji_devices_unreadable_strings_refused(usb_world):
    """strict: a node whose device reports no string is never taken, even if it is the only one."""
    usb_world['pnp'] = (_pnp('SERIALG3', INTEGRA_BUS, '1A2B3C', 'Port_#0002.Hub_#0001')
                        + _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001'))
    usb_world['libusb0'] = _device(G3_BUS, readable=False)
    with pytest.raises(goggles_usb.NoDriver):
        goggles_usb.Goggles.open()


def test_device_that_is_not_goggles3_is_refused_before_usb(usb_world):
    usb_world['pnp'] = _pnp('SERIALG3', INTEGRA_BUS, '1A2B3C', 'Port_#0002.Hub_#0001')
    usb_world['libusb0'] = _device(INTEGRA_BUS)
    with pytest.raises(goggles_usb.NotGoggles3):
        goggles_usb.Goggles.open()
    assert usb_world['enumerated'] == 0


def test_node_of_another_device_gives_no_link(usb_world):
    """PnP saw only the Goggles 3, but the libusb0 nodes belong to another device (it arrived in between)."""
    usb_world['pnp'] = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    usb_world['libusb0'] = _device(INTEGRA_BUS)
    with pytest.raises(goggles_usb.NoDriver) as e:
        goggles_usb.Goggles.open()
    assert 'no goggles interface found (5 device node(s))' in str(e.value)
    assert e.value.verdict == 'zv902'


def _wire_up(monkeypatch, nodes):
    """Record every DUML packet written to the fake nodes; the nodes never answer."""
    import usb.util
    sent = []
    for node in nodes:
        node.write = lambda ep, data, timeout=None, _n=node: sent.append((_n.mi, bytes(data)))
        node.read = lambda ep, length, timeout=None: b''
    monkeypatch.setattr(usb.util, 'claim_interface', lambda dev, iface: None)
    monkeypatch.setattr(usb.util, 'release_interface', lambda dev, iface: None)
    monkeypatch.setattr(goggles_usb.time, 'sleep', lambda s: None)
    return sent


def test_unproven_node_is_not_marked_zv902(usb_world):
    """Review F1 (adversary r1): PnP saw only the Goggles 3; an Integra arrived before the libusb0 enumeration
    and does not answer string requests yet. Its MI_04 node may get a link, but never the 'zv902' mark."""
    usb_world['pnp'] = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    usb_world['libusb0'] = _device(INTEGRA_BUS, readable=False)
    g = goggles_usb.Goggles.open()
    marks = [link.model_code for link in g.links]
    assert 'zv902' not in marks, f'unproven libusb0 node handed a link marked {marks}'


def test_detect_sends_only_identity_to_unproven_node(usb_world, monkeypatch):
    """Review F1 to the wire: the first and only packet the unproven node gets is the identity request 00/ff."""
    import duml
    usb_world['pnp'] = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    usb_world['libusb0'] = integra = _device(INTEGRA_BUS, readable=False)
    sent = _wire_up(monkeypatch, integra)
    goggles_usb.Goggles.open().detect()
    kinds = [duml.pkt_kind(pkt) for _mi, pkt in sent]
    assert kinds == [duml.pkt_kind(duml.identity_pkt())], f'{len(kinds)} packets to the Integra node: {kinds[:4]}'


def test_enable_sends_only_identity_to_unproven_node(usb_world, monkeypatch):
    """Review F1 through enable(): no answer to the identity request -> nothing else is sent."""
    import duml
    usb_world['pnp'] = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    usb_world['libusb0'] = integra = _device(INTEGRA_BUS, readable=False)
    sent = _wire_up(monkeypatch, integra)
    with pytest.raises(RuntimeError):
        goggles_usb.Goggles.open().enable(log=lambda s: None)
    assert [duml.pkt_kind(p) for _mi, p in sent] == [duml.pkt_kind(duml.identity_pkt())]


def test_other_device_gets_only_string_requests(usb_world, monkeypatch):
    """Adversary r1 Q3: with both devices on libusb0 the Integra nodes get string requests only (indices
    1..15, one scan per node), no DUML packet, no link."""
    import usb.util
    usb_world['pnp'] = (_pnp('SERIALG3', INTEGRA_BUS, '1A2B3C', 'Port_#0002.Hub_#0001')
                        + _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001'))
    integra, g3 = _device(INTEGRA_BUS), _device(G3_BUS)
    usb_world['libusb0'] = integra + g3
    asked = []
    real = usb.util.get_string

    def counting(dev, index, langid=None):
        asked.append((id(dev) in {id(n) for n in integra}, index))
        return real(dev, index, langid)
    monkeypatch.setattr(usb.util, 'get_string', counting)
    sent = _wire_up(monkeypatch, integra)
    g = goggles_usb.Goggles.open()
    to_integra = [i for other, i in asked if other]
    assert len(to_integra) == 5 * 15 and set(to_integra) == set(range(1, 16))
    assert [link.dev for link in g.links] == [g3[1]] and sent == []


def _slow_world(monkeypatch, usb_world, per_request_s, timeout):
    """A fake clock; every string request costs `per_request_s` and either times out or finds no string."""
    import usb.core
    import usb.util
    now = [0.0]
    asked = []
    monkeypatch.setattr(goggles_usb, '_clock', lambda: now[0], raising=False)

    def get_string(dev, index, langid=None):
        asked.append((dev.mi, index, getattr(dev, 'default_timeout', None)))
        now[0] += per_request_s
        if timeout:
            raise usb.core.USBTimeoutError('Operation timed out', errno=110)
        raise ValueError('STALL')
    monkeypatch.setattr(usb.util, 'get_string', get_string)
    return now, asked


def test_string_scan_stops_at_first_timeout(usb_world, monkeypatch):
    """Review F2: strings that never answer cost one short request per node, not 16 full timeouts."""
    usb_world['pnp'] = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    usb_world['libusb0'] = nodes = _device(G3_BUS)
    for node in nodes:
        node.default_timeout = 1000
    now, asked = _slow_world(monkeypatch, usb_world, 0.2, timeout=True)
    g = goggles_usb.Goggles.open()
    assert len(asked) == 5, asked
    assert {t for _mi, _i, t in asked} == {200} and all(n.default_timeout == 1000 for n in nodes)
    assert now[0] <= 1.0
    # accepted unproven (one DJI device): identity first, no 'zv902' mark
    assert [link.model_code for link in g.links] == [None]


def test_string_scan_has_a_total_cap(usb_world, monkeypatch):
    """Review F2: a device whose strings answer slowly (0.25 s each, none matching) is cut off by the per-node
    cap and the cap of the whole scan; since review r2 the caps never take a node's first two requests, so
    the nodes after the 3 s cap get exactly two each (worst case SCAN_S + 2 requests per later node)."""
    usb_world['pnp'] = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    usb_world['libusb0'] = _device(G3_BUS)
    now, asked = _slow_world(monkeypatch, usb_world, 0.25, timeout=False)   # 0.25 s: exact in binary
    goggles_usb.Goggles.open()
    per_node = [sum(1 for mi, _i, _t in asked if mi == m) for m in (3, 4, 5, 6, 7)]
    assert per_node == [4, 4, 4, 2, 2], per_node
    assert now[0] == goggles_usb.SCAN_S + 2 * goggles_usb.FIRST_REQUESTS * 0.25


def test_total_cap_never_skips_the_chosen_devices_first_requests(usb_world, monkeypatch):
    """Review r2 minor: two DJI devices (strict). The other device's nodes come first and answer strings
    slowly (0.3 s each, never the chosen bus name) and use up the shared 3 s cap; the Goggles 3 nodes still
    get iProduct and index 2, so the start works instead of ending in NoDriver (and the USB setup request)."""
    import usb.util
    usb_world['pnp'] = (_pnp('SERIALG3', INTEGRA_BUS, '1A2B3C', 'Port_#0002.Hub_#0001')
                        + _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001'))
    integra, g3 = _device(INTEGRA_BUS), _device(G3_BUS)
    usb_world['libusb0'] = integra + g3
    now = [0.0]
    monkeypatch.setattr(goggles_usb, '_clock', lambda: now[0], raising=False)
    real = usb.util.get_string
    slow = {id(n) for n in integra}

    def get_string(dev, index, langid=None):
        if id(dev) in slow:
            now[0] += 0.3
        return real(dev, index, langid)
    monkeypatch.setattr(usb.util, 'get_string', get_string)
    g = goggles_usb.Goggles.open()
    assert now[0] > goggles_usb.SCAN_S          # the other device did use up the shared cap
    assert [link.dev for link in g.links] == [g3[1]]
    assert g.links[0].model_code == 'zv902' and g.links[0].bus_proven is True


# ---- review r2 R2-1: the libusb-1.0 (Linux / macOS) and WinUSB paths send what they sent at ab57ae8 ----

class _Dev1:
    """One device as libusb-1.0 sees it on Linux / macOS: all interfaces on one device object."""
    iProduct = 2
    bus, address, port_numbers = 1, 5, (1,)

    def __init__(self, eps):
        self._eps = [types.SimpleNamespace(bEndpointAddress=a) for a in eps]
        self.sent = []

    def get_active_configuration(self):
        intf = _Intf(4, 0, 0)
        intf[:] = self._eps
        return [intf]

    def write(self, ep, data, timeout=None):
        self.sent.append(bytes(data))

    def read(self, ep, length, timeout=None):
        return b''


def _linux_goggles3(monkeypatch):
    import device_profiles
    import duml
    import usb.core
    import usb.util
    eps = set()
    for p in duml.enable_plan()['ports']:
        eps |= {p.ep_out, p.ep_in | 0x80}
    dev = _Dev1(sorted(eps))
    monkeypatch.setattr(goggles_usb.sys, 'platform', 'linux')
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [dev])
    monkeypatch.setattr(usb.util, 'get_string', lambda d, i, langid=None: G3_BUS)
    monkeypatch.setattr(usb.util, 'claim_interface', lambda d, i: None)
    monkeypatch.setattr(usb.util, 'release_interface', lambda d, i: None)
    monkeypatch.setattr(goggles_usb.time, 'sleep', lambda s: None)
    monkeypatch.setattr(device_profiles, 'classify_usb', lambda product, tags: ('zv902', 'zv902'))
    return goggles_usb.Goggles.open(), dev


def test_r2_1_libusb1_link_keeps_descriptor_zv902_mark(monkeypatch):
    """Adversary r2: Link1 of _open_libusb1 is a Libusb0Link subclass but keeps the descriptor 'zv902' mark."""
    g, _dev = _linux_goggles3(monkeypatch)
    marks = [link.model_code for link in g.links]
    assert marks and all(m == 'zv902' for m in marks), f'libusb-1.0 links lost the zv902 mark: {marks}'


def test_r2_1_libusb1_classify_sends_nothing_to_known_goggles3(monkeypatch):
    """Adversary r2: _classify sends no identity request on a libusb-1.0 link already known as zv902."""
    g, dev = _linux_goggles3(monkeypatch)
    codes = [g._classify(link) for link in g.links]
    assert dev.sent == [] and codes and set(codes) == {'zv902'}


def test_r2_1_libusb1_detect_sends_exactly_the_handshake(monkeypatch):
    """The packets detect() writes on Linux / macOS are the version handshake, in order, and nothing else
    (as at ab57ae8): no identity request first."""
    import duml
    g, dev = _linux_goggles3(monkeypatch)
    g.detect()
    want = [bytes(p) for p in duml.enable_plan()['handshake']]
    assert dev.sent[:len(want)] == want and len(dev.sent) % len(want) == 0, \
        [duml.pkt_kind(p) for p in dev.sent[:3]]
    assert bytes(duml.identity_pkt()) not in dev.sent


@pytest.mark.skipif(sys.platform != 'win32', reason='WinUsbLink loads winusb.dll')
def test_r2_1_winusb_path_sends_exactly_the_handshake(usb_world, monkeypatch):
    """WinUSB on MI_04 (found by the instance id): the link keeps the PnP 'zv902' mark and detect() writes the
    version handshake in order, no identity request (as at ab57ae8). Nothing is opened: the link's I/O is fake."""
    import duml
    nodes = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    for n in nodes:
        if n['mi'] == goggles_usb.DUML_MI:
            n['service'] = 'WinUSB'
    usb_world['pnp'] = nodes
    monkeypatch.setattr(winpnp, 'interface_guids', lambda inst: ['{00000000-0000-0000-0000-000000000000}'])
    monkeypatch.setattr(winpnp, 'interface_path', lambda guid, inst: '\\\\?\\fake-winusb-path')
    monkeypatch.setattr(goggles_usb.time, 'sleep', lambda s: None)
    g = goggles_usb.Goggles.open()
    assert [link.kind for link in g.links] == ['winusb'] and g.links[0].model_code == 'zv902'
    sent = []
    link = g.links[0]
    link.open = lambda: None
    link.close = lambda: None
    link.write = lambda pkt, timeout_ms=500: sent.append(bytes(pkt))
    link.read = lambda length=65536, timeout_ms=0: b''
    g.detect()
    assert sent == [bytes(p) for p in duml.enable_plan()['handshake']], [duml.pkt_kind(p) for p in sent[:3]]
    assert usb_world['enumerated'] == 0


def test_chosen_device_matches_on_the_first_requests(usb_world, monkeypatch):
    """Review F2: the Goggles 3 node is matched on its 2nd request (iProduct first, then index 2)."""
    import usb.util
    usb_world['pnp'] = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    usb_world['libusb0'] = g3 = _device(G3_BUS)
    asked = []
    real = usb.util.get_string

    def counting(dev, index, langid=None):
        asked.append((dev.mi, index))
        return real(dev, index, langid)
    monkeypatch.setattr(usb.util, 'get_string', counting)
    g = goggles_usb.Goggles.open()
    assert [i for mi, i in asked if mi == 4] == [g3[1].iProduct, 2]
    assert g.links[0].model_code == 'zv902' and g.links[0].bus_proven is True


def test_late_second_device_nodes_are_skipped(usb_world):
    """Same race, both devices on libusb0: only the chosen device's node gets the link."""
    usb_world['pnp'] = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    integra, g3 = _device(INTEGRA_BUS), _device(G3_BUS)
    usb_world['libusb0'] = integra + g3
    assert [link.dev for link in goggles_usb.Goggles.open().links] == [g3[1]]
