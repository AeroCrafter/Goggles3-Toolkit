"""t4-a: the Goggles 2 / Integra bridge path, without goggles.

What is checked here, no device, no USB, no adb:
- dispatch: zv902 -> receiver; zv900 / zv901 -> bridge only with --experimental-bridge; zv300 and
  unknown -> refused; the registry keeps zv900 / zv901 unsupported and never service mode;
- no service-mode packet can pass the bridge guard for any device: the DUML enable packet and every
  packet of the Goggles 3 enable plan are refused before they reach the transport;
- the frame guard: one MAX_FRAME_BYTES frame passes, a larger one is held back, repeats stop the stream;
- the launcher: the flag is the only way to the bridge; without it the 1.3.1 path runs untouched;
- with goggles-bridge fetched (_upstream/goggles-bridge): the wire limit equals the real packetizer, the
  encoder command has no B-frames and a buffer at most 56 000 * 8 bits, and the identity gate sends
  no simulator mode to a ZV902 / ZV300 identity.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bridge_goggles2 as bridge  # noqa: E402
import device_profiles as dp  # noqa: E402
import duml  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402

UPSTREAM = (bridge.upstream_root() / 'goggles_bridge' / 'engine.py').is_file()
needs_upstream = pytest.mark.skipif(not UPSTREAM, reason='goggles-bridge not fetched (scripts/fetch_upstreams.ps1)')


# ---- dispatch and the registry ---------------------------------------------------------------

def test_dispatch_table():
    assert dp.dispatch('zv902', 'zv902', False) == 'receiver'
    assert dp.dispatch('zv902', 'zv902', True) == 'receiver'
    for code in ('zv900', 'zv901'):
        assert dp.dispatch(code, 'not_zv902', False) == 'refused', code
        assert dp.dispatch(code, 'not_zv902', True) == 'bridge', code
    assert dp.dispatch('zv300', 'not_zv902', False) == 'refused'
    assert dp.dispatch('zv300', 'not_zv902', True) == 'refused'
    # PnP cannot classify at all (no name, no layout hint): the 1.3.1 path, identity request only
    assert dp.dispatch(None, 'unknown', False) == 'receiver'
    assert dp.dispatch(None, 'unknown', True) == 'receiver'
    # Goggles 2 / Integra USB layout with a name that says no model ('e3t'): bridge only with the flag,
    # and the bridge path streams only after the identity says ZV900 / ZV901
    assert dp.dispatch(None, 'not_zv902', False) == 'refused'
    assert dp.dispatch(None, 'not_zv902', True) == 'bridge'


def test_dispatch_matches_classify_usb_of_real_layouts():
    integra_layout = {0: 'rndis', 2: 'storage', 3: 'bulk', 4: 'bulk', 5: 'bulk', 6: 'bulk', 7: 'bulk'}
    assert dp.dispatch(*dp.classify_usb('e3t', integra_layout), experimental=True) == 'bridge'
    assert dp.dispatch(*dp.classify_usb('e3t', integra_layout), experimental=False) == 'refused'
    assert dp.dispatch(*dp.classify_usb('Goggles2-SIM', integra_layout), experimental=True) == 'bridge'
    assert dp.dispatch(*dp.classify_usb('Integra-SIM', integra_layout), experimental=True) == 'bridge'
    assert dp.dispatch(*dp.classify_usb('Goggles3-SIM', {3: 'bulk', 4: 'bulk'}), experimental=True) == 'receiver'
    assert dp.dispatch(*dp.classify_usb('N3-SIM', integra_layout), experimental=True) == 'refused'


def test_bridge_models_stay_unsupported_and_never_service_mode():
    assert dp.bridge_codes() == {'zv900', 'zv901'}
    for code in ('zv900', 'zv901'):
        p = dp.lookup(code)
        assert p.path == 'bridge' and p.supported is False and p.service_mode_allowed is False
    assert dp.BRIDGE_FLAG == bridge.FLAG == sl.BRIDGE_FLAG == '--experimental-bridge'


def test_no_service_mode_for_any_profile_but_zv902():
    for code, p in dp.PROFILES.items():
        assert p.service_mode_allowed is (code == 'zv902'), code
    assert dp.lookup(None).service_mode_allowed is False
    assert dp.lookup('zv902 zv900').service_mode_allowed is False       # conflicting identity


# ---- the guard: allowlist ----------------------------------------------------------------------

class Recorder:
    def __init__(self):
        self.writes = []

    def write(self, data):
        self.writes.append(bytes(data))

    def read(self, timeout_ms=100):
        return b''

    def close(self):
        pass


def v1(cmd_set, cmd_id, payload=b'\x00', seq=1):
    """A DUML V1 packet as the repo's duml builds it (bytes 9 and 10 are cmd_set / cmd_id)."""
    return duml.make_pkt(0x1C, cmd_set, cmd_id, list(payload), 0x40, seq)


def test_allowlist_is_exactly_the_four_virtual_flight_commands():
    assert set(bridge.ALLOWED) == {(0x00, 0x00), (0x00, 0xFF), (0x0B, 0x1A), (0x0B, 0x53)}
    assert (0x07, 0x64) not in bridge.ALLOWED
    assert {t.cmd for t in bridge.TEMPLATES.values()} == set(bridge.ALLOWED)
    assert bridge.STAGE_TEMPLATES == {1: ('identity',), 2: ('heartbeat', 'identity', 'simulator mode', 'video')}


def test_service_mode_packet_never_passes_the_guard():
    for stage in (1, 2):
        inner = Recorder()
        g = bridge.GuardedTransport(inner, stage=stage)
        with pytest.raises(bridge.ForbiddenPacket):
            g.write(duml.adb_enable_pkt())
        plan = duml.enable_plan()
        for pkt in list(plan['handshake']) + [plan['enable']]:
            with pytest.raises(bridge.ForbiddenPacket):
                g.write(bytes(pkt))
        for cmd_set, cmd_id in ((0x07, 0x64), (0x00, 0x01), (0x00, 0x51), (0x00, 0x32), (0x00, 0x4F), (0x07, 0x65)):
            with pytest.raises(bridge.ForbiddenPacket):
                g.write(v1(cmd_set, cmd_id))
        assert inner.writes == []                   # nothing reached the USB transport


def test_enable_plan_handshake_is_outside_the_allowlist():
    plan = duml.enable_plan()
    pkts = list(plan['handshake']) + [plan['enable']]
    assert len(pkts) == 29, 'the enable plan: 4 init + 24 version reads + the enable'
    for pkt in pkts:
        cmds = bridge.packets_in(bytes(pkt))
        assert cmds and all(c not in bridge.ALLOWED for c in cmds), pkt.hex()


def test_allowed_packets_pass_and_are_counted():
    inner = Recorder()
    g = bridge.GuardedTransport(inner, stage=2)
    for name in ('heartbeat', 'identity', 'simulator mode'):
        g.write(bridge.build_packet(name, 1))
    g.write(video_write(100))
    g.write(bridge.build_packet('heartbeat', 2) + bridge.build_packet('identity', 3))     # two packets in one write
    assert len(inner.writes) == 5
    assert g.sent == {(0, 0): 2, (0, 255): 2, (11, 26): 1, (11, 83): 1}
    for cmd in bridge.ALLOWED:                      # set and id alone are not enough: route and payload count
        with pytest.raises(bridge.ForbiddenPacket):
            g.write(v1(*cmd))
    assert len(inner.writes) == 5


def test_bytes_that_are_not_v1_packets_never_go_out():
    inner = Recorder()
    g = bridge.GuardedTransport(inner)
    for junk in (b'', b'\x55', b'\x00' * 20, v1(0x00, 0x00)[:-1], v1(0x00, 0x00) + b'\x01'):
        if junk == b'':
            g.write(junk)                           # an empty write is nothing to refuse
            continue
        with pytest.raises(bridge.ForbiddenPacket):
            g.write(junk)
    assert inner.writes == [b'']


# ---- the guard: frame size ---------------------------------------------------------------------

def video_write(frame_bytes, key=False):
    """A video frame of frame_bytes on the wire, as 978-byte chunks in 1023-byte V1 packets to 28/1 with ack 0;
    byte 2 of the 32-byte video header is 1 on the last packet."""
    out = b''
    k = 0
    while k < frame_bytes:
        chunk = min(bridge.V1_CHUNK, frame_bytes - k)
        header = [0] * 32
        header[bridge.VIDEO_LAST] = 1 if k + chunk == frame_bytes else 0
        body = ([0, 0, 0, 1, 0x65] + [0] * (chunk - 5)) if key and k == 0 else [0] * chunk     # IDR slice first
        out += duml.make_pkt(bridge.GOGGLES_1, 0x0B, 0x53, header + body, 0x00, k)
        k += chunk
    assert len(out) == bridge.wire_limit(frame_bytes)
    return out


def test_frame_limit_is_56000_and_never_raised():
    assert bridge.MAX_FRAME_BYTES == 56_000
    assert bridge.MAX_VBV_BITS == 56_000 * 8
    assert bridge.wire_limit(56_000) == 58_610


def test_frame_guard_drops_a_larger_frame_and_stops_after_three():
    events = []
    inner = Recorder()
    g = bridge.GuardedTransport(inner, on_event=lambda e, **f: events.append((e, f)), stage=2, clock=lambda: 0.0)
    g.write(video_write(56_000))                    # exactly the limit: sent
    g.write(video_write(56_000))                    # the next frame starts from zero
    assert len(inner.writes) == 2
    g.write(video_write(56_001, key=True))          # one byte over: not sent, the stream goes on
    assert events[-1][0] == 'frame_dropped' and events[-1][1]['frame_bytes'] == 56_001
    g.write(video_write(100))                       # no keyframe yet: dropped too, not counted
    g.write(video_write(56_001, key=True))          # a keyframe, also too large: second drop
    with pytest.raises(bridge.FrameTooLarge):
        g.write(video_write(56_001, key=True))      # the third within 10 s: the stream stops
    assert events[-1][0] == 'frame_guard'
    with pytest.raises(bridge.FrameTooLarge):
        g.write(video_write(100))                   # nothing more after the stop
    assert len(inner.writes) == 2
    assert g.sent == {(11, 83): 116}                # only the two fitting frames' 58 packets each went out


# ---- options -----------------------------------------------------------------------------------

def test_bridge_options_only_with_the_flag():
    assert sl.check_argv(['--bridge-seconds=60']) == '--bridge-seconds=60'
    assert sl.check_argv(['--bridge-bitrate-mbps=16']) == '--bridge-bitrate-mbps=16'
    assert sl.check_argv(['--experimental-bridge']) is None
    assert sl.check_argv(['--experimental-bridge', '--bridge-seconds=60', '--bridge-bitrate-mbps=16', '--fps=60']) is None
    assert sl.check_argv(['--experimental-bridge', '--bridge-seconds']) == '--bridge-seconds'
    assert sl.check_argv(['--experimental-bridg']) == '--experimental-bridg'


def test_parse_options_checks_values():
    o = bridge.parse_options(['--experimental-bridge', '--fps=60', '--bridge-bitrate-mbps=16', '--bridge-seconds=60',
                              '--encoder=h264_nvenc', '--capture=gfxcapture', '--once'])
    assert o == dict(fps=60, bitrate_mbps=16, seconds=60, capture='gfxcapture', encoder='nvenc', once=True, probe=False)
    assert bridge.parse_options([]) == dict(fps=None, bitrate_mbps=None, seconds=0, capture=None, encoder=None, once=False,
                                            probe=False)
    for bad in ('--fps=50', '--bridge-bitrate-mbps=64', '--bridge-seconds=-1', '--encoder=libx264', '--capture=gdigrab'):
        with pytest.raises(bridge.BridgeError):
            bridge.parse_options([bad])


# ---- the launcher ------------------------------------------------------------------------------

class Stop(Exception):
    pass


@pytest.fixture
def launcher(monkeypatch):
    out = []
    monkeypatch.setattr(sl, 'start_log', lambda: None)
    monkeypatch.setattr(sl, 'take_instance_guard', lambda argv: None)
    monkeypatch.setattr(sl, 'show_start_notice', lambda: out.append('notice'))
    monkeypatch.setattr(sl, 'update_check_at_start', lambda argv: None)
    monkeypatch.setattr(sl, 'say', lambda text='': out.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'environment_report', lambda: '')
    monkeypatch.setattr(sl, 'quick_edit_off', lambda *a: None)
    monkeypatch.setattr(sl.os, 'name', 'nt')
    import deploy_goggles3 as deploy

    def no_further(*a, **k):
        raise Stop('the 1.3.1 path')
    monkeypatch.setattr(deploy, 'find_adb', no_further)
    return out


def test_without_the_flag_the_bridge_is_never_touched(monkeypatch, launcher):
    def boom(argv):
        raise AssertionError('bridge_path called without the flag')
    monkeypatch.setattr(sl, 'bridge_path', boom)
    monkeypatch.setattr(sys, 'argv', ['sgl'])
    monkeypatch.setattr(sl, 'window_default', lambda: False)   # lead 25: no options = the window on Windows
    with pytest.raises(Stop):
        sl.main()
    assert launcher.count('notice') == 1


def test_with_the_flag_a_goggles3_takes_the_old_path_after_one_notice(monkeypatch, launcher):
    monkeypatch.setattr(sl, 'bridge_path', lambda argv: False)
    monkeypatch.setattr(sys, 'argv', ['sgl', '--experimental-bridge'])
    with pytest.raises(Stop):
        sl.main()
    assert launcher.count('notice') == 1


def test_with_the_flag_a_bridge_device_ends_the_run_without_adb(monkeypatch, launcher):
    monkeypatch.setattr(sl, 'bridge_path', lambda argv: True)
    monkeypatch.setattr(sys, 'argv', ['sgl', '--experimental-bridge'])
    assert sl.main() is None                           # no Stop: adb was never looked for
    assert launcher.count('notice') == 1


def fake_pnp(code, verdict, bus_name='e3t', service='libusb0_device'):
    import types
    dev = dict(bus_name=bus_name, instance_id='USB\\VID_2CA3&PID_0020\\SIM', serial='SIM', port='Port_#0003.Hub_#0002',
               layout={0: 'rndis', 2: 'storage', 4: 'bulk'}, code=code, verdict=verdict, kind='unknown',
               nodes=[dict(id='USB\\VID_2CA3&PID_0020&MI_04\\SIM', mi=4, service=service, cls='libusb-win32 devices',
                           name='MI04', bus_name='', problem=0, parent='USB\\VID_2CA3&PID_0020\\SIM')])
    m = types.ModuleType('winpnp')
    m.pick_device = lambda *a, **k: dev
    m.dji_devices = lambda *a, **k: [dev]
    m.dji_assistant_processes = lambda: []
    m.close_dji_assistant = lambda *a, **k: (0, 0)
    return m, dev


@pytest.fixture
def bridge_rig(monkeypatch):
    calls = []
    monkeypatch.setattr(sl, 'say', lambda text='': None)
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'environment_report', lambda: '')
    monkeypatch.setattr(sl, 'remember_device', lambda name: calls.append(('remember', name)))
    monkeypatch.setattr(bridge, 'run_bridge', lambda dev, argv, *a, **k: calls.append(('run', dev['code'], dev['verdict'])) or {})
    return calls


def test_bridge_path_dispatches_from_pnp_data(monkeypatch, bridge_rig):
    for code, verdict, expected in (('zv900', 'not_zv902', 'run'), ('zv901', 'not_zv902', 'run'),
                                    (None, 'not_zv902', 'run')):
        bridge_rig.clear()
        m, _dev = fake_pnp(code, verdict)
        monkeypatch.setitem(sys.modules, 'winpnp', m)
        assert sl.bridge_path(['--experimental-bridge']) is True
        assert ('run', code, verdict) in bridge_rig, (code, verdict)
    bridge_rig.clear()
    m, _dev = fake_pnp('zv902', 'zv902', bus_name='Goggles3-SIM')
    monkeypatch.setitem(sys.modules, 'winpnp', m)
    assert sl.bridge_path(['--experimental-bridge']) is False       # the 1.3.1 path goes on
    assert bridge_rig == []
    for code, verdict in (('zv300', 'not_zv902'), ('zv300', 'not_zv902')):
        bridge_rig.clear()
        m, _dev = fake_pnp(code, verdict, bus_name='N3-SIM')
        monkeypatch.setitem(sys.modules, 'winpnp', m)
        with pytest.raises(sl.Fatal) as e:
            sl.bridge_path(['--experimental-bridge'])
        assert 'Goggles N3' in str(e.value) and 'Nothing was sent' in str(e.value)
        assert ('run', code, verdict) not in bridge_rig


def test_driver_problem_never_binds_and_names_the_dji_driver(tmp_path):
    _m, dev = fake_pnp('zv900', 'not_zv902', service='WinUSB')
    text = bridge.driver_problem(dev, dll=tmp_path / 'libusb0_device.dll')
    assert 'WinUSB' in text and 'libusb0_device' in text and 'No driver was changed' in text
    _m, dev = fake_pnp('zv900', 'not_zv902')
    assert 'missing' in bridge.driver_problem(dev, dll=tmp_path / 'libusb0_device.dll')
    (tmp_path / 'libusb0_device.dll').write_bytes(b'x')
    assert bridge.driver_problem(dev, dll=tmp_path / 'libusb0_device.dll') is None


def test_wait_for_device_polls_pnp_and_hints(monkeypatch):
    import types
    answers = [None, None, None, {'code': 'zv900', 'verdict': 'not_zv902'}]
    m = types.ModuleType('winpnp')
    m.pick_device = lambda *a, **k: answers.pop(0)
    now = [0.0]
    said = []
    dev = bridge.wait_for_device(m, said.append, lambda t: None, sleep=lambda s: now.__setitem__(0, now[0] + 7),
                                 clock=lambda: now[0])
    assert dev['code'] == 'zv900'
    assert any('Waiting for the goggles on USB' in s for s in said)


def test_reporter_hints_virtual_flight_and_remembers_the_model():
    said, status, names = [], [], []
    r = bridge.Reporter(said.append, lambda t: None, status.append, names.append, clock=lambda: 0.0)
    silent = (bridge.load_upstream().session.SIMULATOR_SILENT if UPSTREAM else
              'The goggles answered but ignored simulator mode. Open More > DJI Virtual Flight on the goggles')
    r(dict(seconds=0, event='connected', attempt=1))
    r(dict(seconds=1, event='waiting', message=silent))
    assert said[-1] == bridge.VIRTUAL_FLIGHT_HINT
    r(dict(seconds=2, event='connected', attempt=2))             # the engine retries the handshake
    r(dict(seconds=2, event='waiting', message=silent))
    assert said.count(bridge.VIRTUAL_FLIGHT_HINT) == 1 and r.waiting[0] == 'virtual_flight'
    r(dict(seconds=3, event='ready', model='DJI Goggles 2', identity='E3T ZV900 AC SIM'))
    assert names == ['DJI Goggles 2']
    r(dict(seconds=4, event='streaming', encoder_pid=1, gpu_realtime=False))
    assert bridge.READY_TEXT in said and 'no head tracking' in bridge.READY_TEXT
    r(dict(seconds=5, event='stats', frames=10, bytes=1, queued_frames=0, fps=59.9, queue_ms_p95=0.1,
           send_ms_p95=2.0, frame_bytes_max=50_054, oversize_frames=0))
    assert status and 'largest frame 50 KB' in status[-1]
    r(dict(seconds=6, event='waiting', message='Waiting for powered goggles in Virtual Flight mode'))
    assert said[-1] == bridge.LOST_TEXT
    r(dict(seconds=7, event='connected', attempt=2))
    assert said[-1] == bridge.BACK_TEXT
    r(dict(seconds=8, event='session_ended', frames=123, bytes=456, discarded_bytes=0))
    assert r.summary['largest_frame'] == 50_054 and r.summary['frames'] == 123 and r.summary['lost'] == 1


# ---- device selection: one DJI device, checked at every open (lane t4-c S3, tests/test_bridge_one_device.py) ----

class Node:
    """A node of upstream's backend list: 2ca3:0020, one configuration with one interface."""

    def __init__(self, mi, cls=(0xFF, 0x43, 0x01)):
        self.idVendor, self.idProduct, self.mi = 0x2CA3, 0x0020, mi
        intf = type('Intf', (), dict(bInterfaceNumber=mi, bInterfaceClass=cls[0], bInterfaceSubClass=cls[1],
                                     bInterfaceProtocol=cls[2]))
        self.configs = [[intf]]

    def __iter__(self):
        return iter(self.configs)


def selector():
    import types
    up = types.SimpleNamespace(usb=types.SimpleNamespace(select_control_device=lambda devs: [d.mi for d in devs]))
    return bridge.device_selector(up)


G2 = [Node(mi) for mi in (3, 4, 5, 6, 7)]


def test_one_dji_device_passes_every_node_to_goggles_bridge():
    # one Goggles 2: one MI_04 control node among the DJI driver's nodes; the whole list goes to upstream
    assert selector()(G2) == [3, 4, 5, 6, 7]


def test_two_control_nodes_refuse_without_guessing():
    with pytest.raises(bridge.DeviceRefused) as e:
        selector()(G2 + [Node(4)])
    assert 'unplug the other dji device' in str(e.value).lower()
    assert selector()(G2 + [Node(4, cls=(0xFF, 0x42, 0x01))]) == [3, 4, 5, 6, 7, 4]      # not a control class


# ---- with goggles-bridge fetched ---------------------------------------------------------------

@needs_upstream
def test_wire_limit_equals_the_real_packetizer():
    up = bridge.load_upstream()
    from goggles_bridge.pc_video import PcVideoPacketizer
    seq = iter(range(1 << 16))
    for size in (1, 977, 978, 979, 56_000, 56_001):
        wire = b''.join(PcVideoPacketizer().packetize(b'\x00' * size, lambda: next(seq)))
        assert len(wire) == bridge.wire_limit(size), size
        assert bridge.packets_in(wire) == [bridge.VIDEO] * ((size + 977) // 978)
    assert up.engine.MAX_FRAME_BYTES == bridge.MAX_FRAME_BYTES


@needs_upstream
def test_encoder_contract_no_b_frames_and_small_buffer(monkeypatch):
    up = bridge.load_upstream()
    monkeypatch.setattr(up.engine, 'default_windows_encoder', lambda *a, **k: 'nvenc')
    for kw in (dict(), dict(fps=60, bitrate_mbps=16), dict(fps=100, bitrate_mbps=32), dict(encoder='amf', capture='ddagrab')):
        s = bridge.make_settings(up, dict(kw), 'driver.dll', 'ffmpeg.exe')
        cmd = bridge.check_settings(up, s)
        assert cmd[cmd.index('-bf') + 1] == '0'
        assert int(cmd[cmd.index('-bufsize') + 1]) <= bridge.MAX_VBV_BITS
    with pytest.raises(bridge.BridgeError):
        bridge.make_settings(up, dict(fps=60, bitrate_mbps=40), 'driver.dll', 'ffmpeg.exe')    # frames too large


@needs_upstream
def test_encoder_contract_refuses_a_changed_upstream(monkeypatch):
    up = bridge.load_upstream()
    s = bridge.make_settings(up, dict(fps=60), 'driver.dll', 'ffmpeg.exe')
    real = up.engine.encoder_command
    monkeypatch.setattr(up.engine, 'encoder_command', lambda settings, frames=0: [c if c != '-bf' else '-bff' for c in real(settings)])
    with pytest.raises(bridge.BridgeError):
        bridge.check_settings(up, s)
    monkeypatch.setattr(up.engine, 'encoder_command',
                        lambda settings, frames=0: [str(bridge.MAX_VBV_BITS + 1) if c == real(settings)[real(settings).index('-bufsize') + 1] else c for c in real(settings)])
    with pytest.raises(bridge.BridgeError):
        bridge.check_settings(up, s)


@needs_upstream
def test_identity_gate_sends_simulator_mode_only_to_zv900_zv901():
    up = bridge.load_upstream()
    from goggles_bridge.control import V1Packet
    from dataclasses import replace

    def handshake(identity):
        session = up.session.ControlSession(models=bridge.MODELS)
        sent = [p for p in session.poll(0.0)]
        assert [p.command for p in sent] == [bridge.HEARTBEAT]

        def reply(req, payload):
            return replace(req, sender_type=req.receiver_type, sender_id=req.receiver_id, receiver_type=req.sender_type,
                           receiver_id=req.sender_id, is_response=1, ack=2, payload=payload)
        nxt = session.receive(reply(sent[0], b'\0'), 0.1)
        assert [p.command for p in nxt] == [bridge.IDENTITY]
        sent += nxt
        try:
            sent += session.receive(reply(nxt[0], b'\0' + identity), 0.2)
        except up.session.SessionError:
            return session, sent, 'refused'
        return session, sent, session.state

    for identity, name in ((b'E3T ZV900 AC SIM', 'DJI Goggles 2'), (b'E3T ZV901 SIM', 'DJI Goggles Integra')):
        session, sent, state = handshake(identity)
        assert state == 'simulator' and session.model == name
        assert [p.command for p in sent] == [bridge.HEARTBEAT, bridge.IDENTITY, bridge.SIM_MODE]
    for identity in (b'E3T ZV902 AC', b'DJI ZV300 N3', b'WM260 drone', b''):
        session, sent, state = handshake(identity)
        assert state == 'refused' and session.state == 'failed', identity
        assert [p.command for p in sent] == [bridge.HEARTBEAT, bridge.IDENTITY], identity
        assert all(isinstance(p, V1Packet) and p.command in bridge.ALLOWED for p in sent)
