"""scripts/probe_goggles2_mac.py against made-up goggles: only identity requests go out, the device is chosen
by USB location and checked again on every open, and the verdict says whether a cold identity was answered."""
import queue
import sys
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'orchestrator'))
sys.path.insert(0, str(REPO / 'scripts'))

import bridge_goggles2 as bridge  # noqa: E402
import duml  # noqa: E402
import probe_goggles2_mac as probe  # noqa: E402


class FakeDev:
    def __init__(self, bus=20, ports=(1, 2), identity='E3T ZV900 AC SIM', cold=True):
        self.bus, self.port_numbers = bus, ports
        self.identity, self.cold = identity, cold
        self.sent = []                       # (cmd_set, cmd_id) of every packet written
        self.replies = queue.Queue()
        self.claimed = 0

    def is_kernel_driver_active(self, _i):
        return False

    def write(self, ep, data, timeout=0):
        assert ep == probe.OUT_ENDPOINT
        for req in bridge.incoming_packets(bytes(data)):
            self.sent.append(req.cmd)
            if req.cmd == bridge.IDENTITY and (self.cold or bridge.HEARTBEAT in self.sent):
                body = bytes([req.receiver, req.sender, req.seq & 0xFF, req.seq >> 8, 0xC0, *req.cmd]) \
                    + b'\0' + self.identity.encode()
                self.replies.put(duml.frame(body))
        return len(data)

    def read(self, ep, size, timeout=0):
        assert ep == probe.IN_ENDPOINT
        try:
            return self.replies.get_nowait()
        except queue.Empty:
            raise FakeCore.USBError('Operation timed out', errno=60)


class FakeCore:
    class USBError(Exception):
        def __init__(self, msg, errno=None):
            super().__init__(msg)
            self.errno = errno


class FakeUtil:
    @staticmethod
    def claim_interface(dev, i):
        assert i == probe.INTERFACE
        dev.claimed += 1

    @staticmethod
    def dispose_resources(dev):
        pass


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 0.5
        return self.t


def run(devs, argv=(), monkey_clock=True):
    out = []
    find = lambda **kw: list(devs)  # noqa: E731
    if monkey_clock:
        orig = probe.probe
        probe.probe = lambda o, s, attempts: orig(o, s, attempts=attempts, clock=Clock())
    try:
        code = probe.main(list(argv), find=find, usb_util=FakeUtil, usb_core=FakeCore, backend=object(), say=out.append)
    finally:
        if monkey_clock:
            probe.probe = orig
    return code, '\n'.join(out)


def test_cold_identity_answered_sends_one_identity_only():
    g = FakeDev()
    code, text = run([g])
    assert code == 0 and 'REPLY: DJI Goggles 2 answered' in text and 'location 20-1.2' in text
    assert g.sent == [bridge.IDENTITY] and g.claimed == 1


def test_no_cold_identity_three_opens_identity_only():
    g = FakeDev(cold=False)
    code, text = run([g])
    assert code == 3 and 'NO REPLY' in text
    assert g.sent == [bridge.IDENTITY] * bridge.PROBE_ATTEMPTS and g.claimed == bridge.PROBE_ATTEMPTS
    assert bridge.HEARTBEAT not in g.sent and bridge.SIM_MODE not in g.sent


def test_other_model_named():
    g = FakeDev(identity='E3T ZV902 AC SIM')
    code, text = run([g])
    assert code == 0 and 'another model' in text and g.sent == [bridge.IDENTITY]


def test_two_devices_refused_nothing_sent():
    a, b = FakeDev(ports=(1,)), FakeDev(ports=(2,))
    code, text = run([a, b])
    assert code == 1 and '2 DJI devices' in text and a.sent == b.sent == [] and a.claimed == b.claimed == 0


def test_no_device_and_list():
    assert run([])[0] == 1
    g = FakeDev()
    code, text = run([g], ['--list'])
    assert code == 0 and '20-1.2' in text and g.sent == [] and g.claimed == 0


def test_location_checked_again_on_open():
    g = FakeDev()
    devs = [g]
    opener = probe.opener(lambda **kw: list(devs), object(), '20-1.2', FakeUtil, FakeCore)
    g.port_numbers = (3,)                      # replugged into another port between pick and open
    try:
        opener()
    except probe.NoDevice as e:
        assert '20-1.2' in str(e) and '20-3' in str(e)
    else:
        raise AssertionError('opened a device at another location')
    assert g.sent == [] and g.claimed == 0


# Linux: MI_04 is taken from its kernel driver on open; every exit path must give it back (else it stays
# detached until replug).

class LinuxDev(FakeDev):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.driver_active = True
        self.detaches = self.attaches = 0

    def is_kernel_driver_active(self, i):
        assert i == probe.INTERFACE
        return self.driver_active

    def detach_kernel_driver(self, i):
        assert i == probe.INTERFACE
        self.driver_active = False
        self.detaches += 1

    def attach_kernel_driver(self, i):
        assert i == probe.INTERFACE
        self.driver_active = True
        self.attaches += 1


class LinuxUtil(FakeUtil):
    released = 0

    @staticmethod
    def release_interface(dev, i):
        assert i == probe.INTERFACE
        LinuxUtil.released += 1


class ClaimFails(LinuxUtil):
    @staticmethod
    def claim_interface(dev, i):
        raise FakeCore.USBError('Resource busy', errno=16)


def on_linux(monkeypatch):
    monkeypatch.setattr(probe, 'sys', types.SimpleNamespace(platform='linux'))


def test_linux_driver_given_back_after_every_open(monkeypatch):
    on_linux(monkeypatch)
    monkeypatch.setattr(sys.modules[__name__], 'FakeUtil', LinuxUtil)
    g = LinuxDev(cold=False)                   # no reply: all PROBE_ATTEMPTS opens are used
    code, _ = run([g])
    assert code == 3 and g.detaches == bridge.PROBE_ATTEMPTS
    assert g.attaches == bridge.PROBE_ATTEMPTS and g.driver_active


def test_linux_driver_given_back_when_claim_fails(monkeypatch):
    on_linux(monkeypatch)
    g = LinuxDev()
    with pytest.raises(FakeCore.USBError):
        probe.opener(lambda **kw: [g], object(), '20-1.2', ClaimFails, FakeCore)()
    assert g.detaches == 1 and g.attaches == 1 and g.driver_active and g.sent == []


def test_linux_driver_given_back_when_write_fails(monkeypatch):
    on_linux(monkeypatch)

    class Broken(LinuxDev):
        def write(self, ep, data, timeout=0):
            raise FakeCore.USBError('No such device', errno=19)

    g = Broken()
    with pytest.raises(FakeCore.USBError):
        probe.probe(probe.opener(lambda **kw: [g], object(), '20-1.2', LinuxUtil, FakeCore), lambda s: None,
                    attempts=1, clock=Clock())
    assert g.detaches == 1 and g.attaches == 1 and g.driver_active


def test_macos_driver_untouched(monkeypatch):
    monkeypatch.setattr(probe, 'sys', types.SimpleNamespace(platform='darwin'))
    g = LinuxDev()
    probe.opener(lambda **kw: [g], object(), '20-1.2', LinuxUtil, FakeCore)().close()
    assert g.detaches == 0 and g.attaches == 0 and g.driver_active
