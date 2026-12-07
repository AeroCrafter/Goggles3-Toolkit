"""One DJI device, checked at every open, on the Goggles 2 path (lane t4-c, stage S3; D5, D15).

Fakes only: PnP lists are plain dicts, upstream's backend list holds fake nodes with descriptor attributes, the
upstream module is a SimpleNamespace and the device link records writes. No USB device, no PnP query, no
goggles-bridge code.

- the PnP count is rechecked at every factory call: 1 device at start, 2 at the reconnect refuses (adversary
  test 10), before anything is opened or written;
- two 2ca3:0020 MI_04 nodes in the backend list refuse even with one PnP device;
- the one PnP device must be the launcher's pick: another bus name or port refuses;
- no device at all is no attempt (retried by the engine, not counted);
- run_bridge (engine and --bridge-probe) ends with the refusal and writes nothing;
- no string descriptor read (get_string) and no 'strict' left on the bridge path (grep).
"""
import inspect
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT))

import bridge_goggles2 as bridge  # noqa: E402
import duml  # noqa: E402

FLAG = '--experimental-bridge'
PROBE_SEQ = 0x2700                      # = bridge.PROBE_SEQ, literal so the file collects on old code
BUS, PORT = 'e3t', 'Port_#0003.Hub_#0002'
UNPLUG = 'unplug the other dji device'


class FakeUsbError(Exception):
    """Stands in for goggles_bridge.usb_transport.UsbTransportError (retried by the engine)."""


def pnp_dev(bus_name=BUS, port=PORT):
    return dict(bus_name=bus_name, port=port, instance_id='USB\\VID_2CA3&PID_0020\\' + bus_name, code=None,
                verdict='not_zv902')


def reply(text, seq):
    body = bytes([0x3C, 0x2A, seq & 0xFF, seq >> 8, 0xC0, 0x00, 0xFF, 0x00]) + text
    return bytes(duml.frame(body))


class Link:
    """A fake inner transport: records writes, answers each identity request with ZV901 (Integra: no consent needed)."""

    def __init__(self):
        self.writes, self.pending, self.closed = [], [], False

    def write(self, data):
        data = bytes(data)
        self.writes.append(data)
        if data[9:11] == b'\x00\xff':
            self.pending.append(reply(b'E3T ZV901 AC', data[6] | data[7] << 8))

    def read(self, timeout_ms=100):
        return self.pending.pop(0) if self.pending else b''

    def close(self):
        self.closed = True


class Node:
    """A node of upstream's backend list: VID:PID and one configuration with one interface (cached descriptors)."""

    def __init__(self, mi, vid=0x2CA3, pid=0x0020, cls=(0xFF, 0x43, 0x01)):
        self.idVendor, self.idProduct, self.mi = vid, pid, mi
        intf = types.SimpleNamespace(bInterfaceNumber=mi, bInterfaceClass=cls[0], bInterfaceSubClass=cls[1],
                                     bInterfaceProtocol=cls[2])
        self.configs = [[intf]]

    def __iter__(self):
        return iter(self.configs)


def backend_up(backend, links):
    """Upstream whose ControlUsb runs select_control_device over `backend` and only then makes a link."""
    seen = []

    def base_select(devices):
        seen.append([d.mi for d in devices])
        return devices[0]

    def control_usb(dll, write_size=16384):
        up.usb.select_control_device(list(backend))
        link = Link()
        links.append(link)
        return link
    up = types.SimpleNamespace(usb=types.SimpleNamespace(ControlUsb=control_usb, UsbTransportError=FakeUsbError,
                                                         select_control_device=base_select))
    return up, seen, base_select


def counted(answers):
    """pnp callable returning the given lists in order (the last one repeats); calls are counted."""
    calls = []

    def pnp():
        calls.append(1)
        return answers[min(len(calls), len(answers)) - 1]
    return pnp, calls


G2 = [Node(mi) for mi in (3, 4, 5, 6, 7)]


# ---- adversary test 10: one device at start, two at the reconnect ------------------------------------------

def test_one_dji_device_rechecked_at_every_open():
    links = []
    up, _seen, _base = backend_up(G2, links)
    pnp, calls = counted([[pnp_dev()], [pnp_dev(), pnp_dev('Goggles3-SIM', 'Port_#0002.Hub_#0002')]])
    factory = bridge.transport_factory(up, BUS, PORT, None, pnp=pnp)
    t = factory('x.dll')
    assert t.stage == 2 and links[0].writes == [duml.identity_pkt(PROBE_SEQ)]
    with pytest.raises(bridge.DeviceRefused) as e:
        factory('x.dll')                                   # the reconnect: a second DJI device is there now
    assert UNPLUG in str(e.value).lower() and len(links) == 1          # nothing opened, nothing written
    assert isinstance(e.value, bridge.Refused) and not isinstance(e.value, FakeUsbError)
    with pytest.raises(bridge.DeviceRefused):
        factory('x.dll')                                   # refused for good, without asking PnP again
    assert len(calls) == 2 and len(links) == 1 and factory.state['failed'] == 0


def test_two_dji_devices_at_start_refuse_before_any_open():
    links = []
    up, _seen, _base = backend_up(G2, links)
    factory = bridge.transport_factory(up, BUS, PORT, None, pnp=lambda: [pnp_dev(), pnp_dev('x', 'Port_#0001')])
    with pytest.raises(bridge.DeviceRefused) as e:
        factory('x.dll')
    assert UNPLUG in str(e.value).lower() and links == []


# ---- the backend list: two MI_04 nodes refuse with one PnP device --------------------------------------------

def test_two_control_nodes_in_the_backend_refuse_with_one_pnp_device():
    links = []
    up, seen, base = backend_up(G2 + [Node(4), Node(5)], links)
    factory = bridge.transport_factory(up, BUS, PORT, None, pnp=lambda: [pnp_dev()])
    with pytest.raises(bridge.DeviceRefused) as e:
        factory('x.dll')
    assert UNPLUG in str(e.value).lower()
    assert links == [] and seen == []                      # upstream's selector never ran, no link was made
    assert up.usb.select_control_device is base            # upstream's selector is put back
    with pytest.raises(bridge.DeviceRefused):
        factory('x.dll')
    assert links == []


def test_one_control_node_goes_to_upstream_unchanged():
    links = []
    others = [Node(4, pid=0x001F), Node(4, cls=(0xFF, 0x42, 0x01))]     # another PID; not the control class
    up, seen, base = backend_up(G2 + others, links)
    t = bridge.transport_factory(up, BUS, PORT, None, pnp=lambda: [pnp_dev()])('x.dll')
    assert t.stage == 2 and seen == [[3, 4, 5, 6, 7, 4, 4]] and up.usb.select_control_device is base
    assert links[0].writes == [duml.identity_pkt(PROBE_SEQ)]


def test_unreadable_descriptor_counts_as_a_control_node():
    class Broken(Node):
        def __iter__(self):
            raise OSError('descriptor')
    links = []
    up, _seen, _base = backend_up(G2 + [Broken(4)], links)
    with pytest.raises(bridge.DeviceRefused):
        bridge.transport_factory(up, BUS, PORT, None, pnp=lambda: [pnp_dev()])('x.dll')
    assert links == []


# ---- the one PnP device must be the launcher's pick ------------------------------------------------------------

@pytest.mark.parametrize('now', [pnp_dev('Goggles3-SIM', PORT), pnp_dev(BUS, 'Port_#0004.Hub_#0002'),
                                 pnp_dev('', PORT), pnp_dev(BUS, '')])
def test_another_bus_name_or_port_refuses(now):
    links = []
    up, _seen, _base = backend_up(G2, links)
    pnp, calls = counted([[now]])
    factory = bridge.transport_factory(up, BUS, PORT, None, pnp=pnp)
    with pytest.raises(bridge.DeviceRefused) as e:
        factory('x.dll')
    assert 'another dji device' in str(e.value).lower() and links == []
    with pytest.raises(bridge.DeviceRefused):
        factory('x.dll')
    assert len(calls) == 1 and links == []


def test_the_same_device_passes_whatever_the_case():
    links = []
    up, _seen, _base = backend_up(G2, links)
    t = bridge.transport_factory(up, BUS, PORT, None, pnp=lambda: [pnp_dev(' E3T ', PORT.upper())])('x.dll')
    assert t.stage == 2


def test_no_dji_device_is_no_attempt():
    links = []
    up, _seen, _base = backend_up(G2, links)
    pnp, _calls = counted([[], [], [pnp_dev()]])
    factory = bridge.transport_factory(up, BUS, PORT, None, pnp=pnp)
    for _ in range(2):
        with pytest.raises(FakeUsbError):
            factory('x.dll')                               # gone: the engine waits and retries
    assert links == [] and factory.state['failed'] == 0 and factory.state['refused'] is None
    assert factory('x.dll').stage == 2


# ---- run_bridge: the engine path and --bridge-probe end with the refusal ---------------------------------------

def engine_up(engine_run, built):
    up = types.SimpleNamespace(root=Path('.'), usb=types.SimpleNamespace(UsbTransportError=FakeUsbError),
                               session=types.SimpleNamespace(SessionError=type('SE', (Exception,), {})))

    class Engine:
        def __init__(self, settings, log_path, transport_factory=None, **kw):
            built.append(kw)
            self.factory = transport_factory

        def run(self):
            engine_run(self.factory)
    up.engine = types.SimpleNamespace(
        BridgeEngine=Engine,
        BridgeSettings=lambda dll, ffmpeg, **kw: types.SimpleNamespace(windows=True, fps=60, bitrate_mbps=16,
                                                                       capture='gfxcapture', encoder='nvenc'),
        encoder_command=lambda s: ['ffmpeg', '-c:v', 'h264_nvenc', '-bf', '0', '-bufsize', '100000'])
    return up


@pytest.mark.parametrize('swallow', [False, True])
def test_run_bridge_refuses_a_second_device_at_the_reconnect(tmp_path, swallow):
    built, opened, stops = [], [], []
    pnp, _calls = counted([[pnp_dev()], [pnp_dev(), pnp_dev('Goggles3-SIM', 'Port_#0002.Hub_#0002')]])

    def run(factory):
        factory('x.dll')
        try:
            factory('x.dll')
        except Exception:  # noqa: BLE001 - the engine under test may swallow anything
            if not swallow:
                raise
        stops.append(built[0]['stop_event'].is_set())
    with pytest.raises(bridge.DeviceRefused):
        bridge.run_bridge(pnp_dev(), [FLAG], lambda t='': None, lambda t: None, log_dir=tmp_path, pnp=pnp,
                          up=engine_up(run, built), transport=lambda dll: opened.append(Link()) or opened[-1])
    assert len(opened) == 1 and opened[0].writes == [duml.identity_pkt(PROBE_SEQ)]
    assert stops == ([True] if swallow else [])


def test_bridge_probe_refuses_two_devices_and_writes_nothing(tmp_path):
    opened = []
    up = engine_up(lambda f: pytest.fail('engine ran'), [])
    with pytest.raises(bridge.DeviceRefused):
        bridge.run_bridge(pnp_dev(), [FLAG, '--bridge-probe'], lambda t='': None, lambda t: None, log_dir=tmp_path,
                          pnp=lambda: [pnp_dev(), pnp_dev('x', 'Port_#0001')], up=up,
                          transport=lambda dll: opened.append(Link()) or opened[-1])
    assert opened == []


def test_simulated_run_defaults_to_the_device_alone(tmp_path):
    link, built = Link(), []
    sent = []
    bridge.run_bridge(pnp_dev(), [FLAG], lambda t='': None, lambda t: None, log_dir=tmp_path,
                      up=engine_up(lambda f: sent.append(f('x.dll').stage), built), transport=lambda dll: link)
    assert sent == [2]


def test_launcher_hands_the_pnp_list_to_the_bridge(monkeypatch):
    import shramko_goggles_link as sl
    dev = dict(pnp_dev(), code='zv900', verdict='not_zv902')
    pnp_calls, runs = [], []
    m = types.ModuleType('winpnp')
    m.pick_device = lambda *a, **k: dev
    m.dji_devices = lambda *a, **k: pnp_calls.append(1) or [dev]
    m.dji_assistant_processes = lambda: []
    m.close_dji_assistant = lambda *a, **k: (0, 0)
    monkeypatch.setitem(sys.modules, 'winpnp', m)
    for name, value in (('say', lambda text='': None), ('log_only', lambda text: None),
                        ('environment_report', lambda: ''), ('remember_device', lambda name: None)):
        monkeypatch.setattr(sl, name, value)
    monkeypatch.setattr(bridge, 'run_bridge', lambda dev, argv, *a, **k: runs.append(k) or {})
    assert sl.bridge_path([FLAG]) is True
    assert runs[0]['pnp'] is m.dji_devices and 'strict' not in runs[0] and pnp_calls == []


# ---- grep: no string descriptor read, no strict selection left -------------------------------------------------

def test_no_string_descriptor_read_and_no_strict_on_the_bridge_path():
    import shramko_goggles_link as sl
    src = (ROOT / 'orchestrator' / 'bridge_goggles2.py').read_text(encoding='utf-8')
    for word in ('get_string', 'iProduct', 'strict', 'port_number', 'location_fields', '_product_of',
                 '_location_of'):
        assert word not in src, word
    assert 'get_string' not in (ROOT / 'scripts' / 'simulate_goggles2.py').read_text(encoding='utf-8')
    launcher = inspect.getsource(sl.bridge_path)
    assert 'strict' not in launcher and 'dji_devices()' not in launcher
    params = inspect.signature(bridge.transport_factory).parameters
    assert params['pnp'].kind is inspect.Parameter.KEYWORD_ONLY and params['pnp'].default is inspect.Parameter.empty
    assert 'strict' not in params and 'strict' not in inspect.signature(bridge.run_bridge).parameters
