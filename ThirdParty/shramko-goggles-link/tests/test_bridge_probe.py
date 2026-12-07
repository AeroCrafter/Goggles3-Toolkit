"""The identity probe of the Goggles 2 path (lane t4-c, stage S2).

Fakes only: replies are built with the repo's orchestrator/duml.py (frame, identity_pkt), the upstream module is a
SimpleNamespace, the device is a recording fake; no USB device, no goggles-bridge code. The simulator
(scripts/simulate_goggles2.py) is imported for its FakeGoggles only and never run as a program.

- every open writes exactly the identity template first, and only an exact ZV900 / ZV901 reply opens stage 2
  (adversary tests 4, 5);
- failed probes are capped across reconnects; the stop is IdentityRefused, not a retried type (adversary test 6);
- the match is exact: case, the code's end, sender, sequence, status, response bit, CRC (adversary test 7);
- 'E3T ZV902' stops at once: one write in total, no retry; the inner link is closed on every failed probe;
- --bridge-probe writes exactly one packet and never builds the engine;
- the simulator answers identity cold, and with cold_identity False (--no-cold-identity) it does not.
"""
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'scripts'))

import bridge_goggles2 as bridge  # noqa: E402
import duml  # noqa: E402

HOST, G28_1, G28_5 = 0x2A, 0x3C, 28 | (5 << 5)          # 10/1, 28/1, 28/5 (literal, not the module's names)
FLAG = '--experimental-bridge'
PROBE_SEQ = 0x2700          # = bridge.PROBE_SEQ; literal so that every test collects, and fails on its own, on old code


class FakeUsbError(Exception):
    """Stands for goggles_bridge.usb_transport.UsbTransportError (the engine retries it)."""


class FakeSessionLost(Exception):
    """Stands for goggles_bridge's SessionLost (the engine retries it)."""


def reply(text, seq=PROBE_SEQ, sender=G28_1, receiver=HOST, flags=0xC0, status=0, cmd=(0x00, 0xFF), crc_ok=True):
    """The goggles' answer to an identity request, built by hand."""
    body = bytes([sender, receiver, seq & 0xFF, seq >> 8, flags, cmd[0], cmd[1], status]) + text
    pkt = bytearray(duml.frame(body))
    if not crc_ok:
        pkt[-1] ^= 0xFF
    return bytes(pkt)


class Link:
    """A fake inner transport: records writes, answers each identity request with `answer(seq)` (bytes or None)."""

    def __init__(self, answer=None, fail_read=False):
        self.answer, self.fail_read = answer, fail_read
        self.writes, self.pending, self.closed = [], [], False

    def write(self, data):
        data = bytes(data)
        self.writes.append(data)
        if data[9:11] == b'\x00\xff' and self.answer:
            got = self.answer(data[6] | data[7] << 8)
            if got:
                self.pending.append(got)

    def read(self, timeout_ms=100):
        if self.fail_read:
            raise FakeUsbError('read failed')
        return self.pending.pop(0) if self.pending else b''

    def close(self):
        self.closed = True


def fake_up(links):
    """An upstream namespace whose ControlUsb hands out the given links in order."""
    opened = []

    def control_usb(dll, write_size=16384):
        link = links.pop(0)
        opened.append(link)
        return link
    usb = types.SimpleNamespace(ControlUsb=control_usb, UsbTransportError=FakeUsbError,
                                select_control_device=lambda devices: devices[0])
    return types.SimpleNamespace(usb=usb, session=types.SimpleNamespace(SessionError=type('SE', (Exception,), {}),
                                                                         SessionLost=FakeSessionLost)), opened


def answering(text):
    return lambda seq: reply(text, seq)


def make_factory(up):
    return bridge.transport_factory(up, 'e3t', 'Port_#0003.Hub_#0002', None, pnp=lambda: [dev()],
                                    goggles2_consent=True)      # 1.6.1 C1: these ZV900 replies stand for a consented run


def writes(links):
    return [w for link in links for w in link.writes]


# ---- adversary test 4: the probe comes first, byte-exact, then stage 2 ------------------------------------

def test_factory_probes_identity_before_engine():
    link = Link(answering(b'E3T ZV900 AC Jun  5 2026|10:33:04'))
    up, opened = fake_up([link])
    t = make_factory(up)('libusb0_device.dll')
    assert link.writes == [duml.identity_pkt(PROBE_SEQ)]          # the first and only write before return
    w = link.writes[0]
    assert (w[4], w[5], w[8], w[9], w[10], w[11:-2]) == (HOST, G28_1, 0x40, 0x00, 0xFF, b'\x00')
    assert t.stage == 2 and t.inner is link and not link.closed


# ---- adversary test 5: the stage lives on each open ----------------------------------------------------

def test_stage_resets_on_every_open():
    first, second = Link(answering(b'E3T ZV900 X')), Link()
    up, opened = fake_up([first, second])
    factory = make_factory(up)
    assert factory('x.dll').stage == 2
    with pytest.raises(FakeUsbError):
        factory('x.dll')                                   # the second open is silent: no transport for the engine
    assert second.closed and second.writes == [duml.identity_pkt(PROBE_SEQ)]
    fresh = bridge.GuardedTransport(Link())                # what every open starts with
    with pytest.raises(bridge.ForbiddenPacket):
        fresh.write(bridge.build_packet('simulator mode', 1))


# ---- adversary test 6: attempts capped across reconnects -------------------------------------------------

def test_identity_attempts_capped_across_reconnects():
    links = [Link() for _ in range(bridge.PROBE_ATTEMPTS + 2)]
    up, opened = fake_up(list(links))
    factory = make_factory(up)
    for _ in range(bridge.PROBE_ATTEMPTS - 1):
        with pytest.raises(FakeUsbError):
            factory('x.dll')
    for _ in range(2):                                     # the cap, and every later call: refused, nothing opened
        with pytest.raises(bridge.IdentityRefused) as e:
            factory('x.dll')
        assert not isinstance(e.value, (FakeUsbError, FakeSessionLost))
        assert isinstance(e.value, bridge.BridgeError)
    assert len(opened) == bridge.PROBE_ATTEMPTS == 3
    assert len(writes(opened)) == 3 and all(link.closed for link in opened)
    assert [w[6] | w[7] << 8 for w in writes(opened)] == [PROBE_SEQ + k for k in range(3)]


def test_failed_read_counts_and_closes():
    links = [Link(fail_read=True) for _ in range(3)]
    up, opened = fake_up(list(links))
    factory = make_factory(up)
    for _ in range(2):
        with pytest.raises(FakeUsbError):
            factory('x.dll')
    with pytest.raises(bridge.IdentityRefused):
        factory('x.dll')
    assert all(link.closed for link in opened) and len(writes(opened)) == 3


def test_open_failing_before_the_write_does_not_count():
    up, opened = fake_up([])
    calls = []

    def gone(dll, write_size=16384):       # a busy claim stops at once instead (D17, tests/test_bridge_launcher.py)
        calls.append(dll)
        raise FakeUsbError('no DJI control interface found')
    up.usb.ControlUsb = gone
    factory = make_factory(up)
    for _ in range(5):
        with pytest.raises(FakeUsbError):
            factory('x.dll')
    assert len(calls) == 5 and factory.state['failed'] == 0 and factory.state['refused'] is None


# ---- adversary test 7: the match is exact ------------------------------------------------------------------

@pytest.mark.parametrize('answer, refused_at_once', [
    (lambda s: reply(b'e3t zv900 x', s), True),                     # lower case: another model
    (lambda s: reply(b'E3T ZV9001 x', s), True),                    # the code goes on
    (lambda s: reply(b'E3T ZV902 AC', s), True),                    # Goggles 3
    (lambda s: reply(b'XE3T ZV900 AC', s), True),                   # not at the start
    (lambda s: reply(b'E3T ZV900 x', s, sender=G28_5), False),      # from 28/5
    (lambda s: reply(b'E3T ZV900 x', s, receiver=0x1C), False),     # not to the PC
    (lambda s: reply(b'E3T ZV900 x', s + 1), False),                # another sequence
    (lambda s: reply(b'E3T ZV900 x', s, status=1), False),          # status 01
    (lambda s: reply(b'E3T ZV900 x', s, flags=0x40), False),        # no response bit
    (lambda s: reply(b'E3T ZV900 x', s, crc_ok=False), False),      # bad CRC
    (lambda s: reply(b'E3T ZV900 x', s, cmd=(0x00, 0x00)), False),  # a heartbeat reply
])
def test_identity_match_is_exact(answer, refused_at_once):
    link = Link(answer)
    up, opened = fake_up([link])
    with pytest.raises(bridge.IdentityRefused if refused_at_once else FakeUsbError):
        make_factory(up)('x.dll')
    assert link.closed and len(link.writes) == 1


@pytest.mark.parametrize('text, code', [(b'E3T ZV900', 'ZV900'), (b'E3T ZV901 AC', 'ZV901'),
                                        (b'E3T ZV900\x00junk', 'ZV900'), (b'E3T ZV900\n', None)])
def test_match_identity_codes(text, code):
    got = bridge.match_identity(b'\x00\x55junk' + reply(text, 0x1234), 0x1234)
    assert got is not None and got.code == code
    assert bridge.match_identity(reply(text, 0x1234), 0x1235) is None


# ---- ZV902 stops at once -------------------------------------------------------------------------------

def test_zv902_stops_at_once_without_retry():
    links = [Link(answering(b'E3T ZV902 AC')), Link(answering(b'E3T ZV900 AC'))]
    up, opened = fake_up(list(links))
    factory = make_factory(up)
    with pytest.raises(bridge.IdentityRefused) as e:
        factory('x.dll')
    assert 'E3T ZV902 AC' in str(e.value)
    with pytest.raises(bridge.IdentityRefused):
        factory('x.dll')                                   # refused for the rest of the run, nothing opened
    assert len(opened) == 1 and len(writes(opened)) == 1 and opened[0].closed


# ---- run_bridge: --bridge-probe, and the refusal mapping -----------------------------------------------------

def dev():
    return dict(bus_name='e3t', port='Port_#0003.Hub_#0002', code=None, verdict='not_zv902')


def engine_up(engine_run, built):
    """An upstream namespace with a fake engine whose run() is engine_run(transport_factory)."""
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


@pytest.mark.parametrize('text, verdict', [(b'E3T ZV900 AC', 'DJI Goggles 2'), (b'E3T ZV902 AC', 'another model'),
                                           (None, 'no valid reply')])
def test_bridge_probe_writes_one_packet_and_never_builds_the_engine(tmp_path, text, verdict):
    link, built, lines = Link(answering(text) if text else None), [], []
    up = engine_up(lambda f: pytest.fail('engine ran'), built)
    up.engine.BridgeEngine = lambda *a, **k: pytest.fail('engine built')
    got = bridge.run_bridge(dev(), [FLAG, bridge.PROBE_FLAG], lines.append, lambda t: None, log_dir=tmp_path,
                            up=up, transport=lambda dll: link)
    assert link.writes == [duml.identity_pkt(PROBE_SEQ)] and link.closed and not built
    assert verdict in got['verdict'] and any(verdict in ln for ln in lines)
    assert bridge.parse_options([FLAG, bridge.PROBE_FLAG])['probe'] is True
    assert bridge.parse_options([FLAG])['probe'] is False and bridge.PROBE_FLAG in bridge.BRIDGE_FLAGS


def test_run_bridge_routes_the_fake_link_through_the_probe(tmp_path):
    link, built, sent = Link(answering(b'E3T ZV901 AC')), [], []

    def run(factory):
        t = factory('x.dll')
        t.write(bridge.build_packet('heartbeat', 1))
        sent.append(t.stage)
    bridge.run_bridge(dev(), [FLAG], lambda t='': None, lambda t: None, log_dir=tmp_path,
                      up=engine_up(run, built), transport=lambda dll: link)
    assert sent == [2] and link.writes == [duml.identity_pkt(PROBE_SEQ), bridge.build_packet('heartbeat', 1)]


@pytest.mark.parametrize('swallow', [False, True])
def test_run_bridge_stops_on_refusal_even_if_the_engine_swallows_it(tmp_path, swallow):
    links, built, stops = [Link(answering(b'E3T ZV902 AC')), Link(answering(b'E3T ZV900 AC'))], [], []

    def run(factory):
        for _ in range(2):
            try:
                factory('x.dll')
            except Exception:  # noqa: BLE001 - the engine under test may swallow anything
                if not swallow:
                    raise
        stops.append(built[0]['stop_event'].is_set())
    opened = []
    with pytest.raises(bridge.IdentityRefused):
        bridge.run_bridge(dev(), [FLAG], lambda t='': None, lambda t: None, log_dir=tmp_path,
                          up=engine_up(run, built), transport=lambda dll: opened.append(links.pop(0)) or opened[-1])
    assert len(opened) == 1 and len(opened[0].writes) == 1 and opened[0].closed
    assert stops == ([True] if swallow else [])


# ---- the simulator: identity cold, and not ---------------------------------------------------------------

def sim_up():
    return types.SimpleNamespace(usb=types.SimpleNamespace(UsbTransportError=FakeUsbError))


def test_simulator_answers_identity_cold(monkeypatch):
    import simulate_goggles2 as sim
    monkeypatch.setattr(bridge, 'PROBE_READ_MS', 1)
    g = sim.FakeGoggles(sim_up())
    factory = bridge.transport_factory(g.up, '', '', None, pnp=lambda: [{}], open_inner=lambda dll: g.open(),
                                       goggles2_consent=True)
    t = factory('x.dll')
    t.write(bridge.build_packet('heartbeat', 2))
    assert t.stage == 2 and g.got == {bridge.IDENTITY: 1, bridge.HEARTBEAT: 1}
    assert factory.state['identity'].code == 'ZV900'


def test_simulator_without_cold_identity_stops_after_the_cap(monkeypatch):
    import simulate_goggles2 as sim
    monkeypatch.setattr(bridge, 'PROBE_READ_MS', 1)
    g = sim.FakeGoggles(sim_up(), cold_identity=False)
    links = []
    factory = bridge.transport_factory(g.up, '', '', None, pnp=lambda: [{}],
                                       open_inner=lambda dll: links.append(g.open()) or links[-1], goggles2_consent=True)
    for _ in range(bridge.PROBE_ATTEMPTS - 1):
        with pytest.raises(FakeUsbError):
            factory('x.dll')
    with pytest.raises(bridge.IdentityRefused):
        factory('x.dll')
    assert g.got == {bridge.IDENTITY: 3} and g.opens == 3 and all(link.closed for link in links)


def test_simulator_no_cold_identity_option():
    import simulate_goggles2 as sim
    assert sim.FakeGoggles(sim_up()).cold_identity is True
    try:
        assert sim.options(['--no-cold-identity', 'stream']) == ['stream']     # parsing only; no scene runs
        assert sim.FakeGoggles(sim_up()).cold_identity is False
    finally:
        sim.COLD_IDENTITY = True


def test_simulator_zv902_gets_one_packet(monkeypatch):
    import simulate_goggles2 as sim
    monkeypatch.setattr(bridge, 'PROBE_READ_MS', 1)
    g = sim.FakeGoggles(sim_up(), identity='E3T ZV902 AC SIM')
    factory = bridge.transport_factory(g.up, '', '', None, pnp=lambda: [{}], open_inner=lambda dll: g.open(),
                                       goggles2_consent=True)
    with pytest.raises(bridge.IdentityRefused):
        factory('x.dll')
    assert g.got == {bridge.IDENTITY: 1}
