"""mac/debug_usb.py sends its handshake only to a Goggles 3 (device-safety rule 2).

The script runs against a fake PyUSB device, through the libusb-1.0 path macOS and Linux use.
No USB device is opened."""
import runpy
import sys
import types
from pathlib import Path

import duml
import goggles_usb
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'mac' / 'debug_usb.py'
RNDIS, STORAGE, BULK = (0xE0, 1, 3), (8, 6, 0x50), (0xFF, 0x43, 1)
N3_LAYOUT = [(0, RNDIS, [0x81]), (2, STORAGE, [0x02, 0x83]), (3, BULK, [0x03, 0x84]), (4, BULK, [0x04, 0x85])]
BULK_ONLY = [(3, BULK, [0x03, 0x84]), (4, BULK, [0x04, 0x85])]


class FakeInterface(list):
    def __init__(self, number, triple, endpoints):
        super().__init__(types.SimpleNamespace(bEndpointAddress=e, bmAttributes=2) for e in endpoints)
        self.bInterfaceNumber, self.bAlternateSetting = number, 0
        self.bInterfaceClass, self.bInterfaceSubClass, self.bInterfaceProtocol = triple


class USBError(OSError):
    pass


class USBTimeoutError(USBError):
    pass


class FakeDevice:
    """A DJI device on bus 1 at the given port. Records what is written to it; never answers."""
    bus, iProduct = 1, 2

    def __init__(self, product, layout, port=1):
        self.product, self.layout = product, layout
        self.address, self.port_numbers = port + 1, (port,)
        self.sent = []

    def get_active_configuration(self):
        return [FakeInterface(*i) for i in self.layout]

    def is_kernel_driver_active(self, number):
        return False

    def write(self, endpoint, data, timeout=0):
        self.sent.append(bytes(data))
        return len(data)

    def read(self, endpoint, length, timeout=0):
        raise USBTimeoutError('timed out')


def fake_libusb1_backend(monkeypatch, usb):
    """The fake `usb` is a plain module, so goggles_usb.libusb1_backend()'s `import usb.backend.libusb1` needs
    these two as well (else the test passes only when an earlier test imported the real pyusb backend)."""
    backend, libusb1 = types.ModuleType('usb.backend'), types.ModuleType('usb.backend.libusb1')
    libusb1.get_backend = lambda find_library=None: None
    usb.backend, backend.libusb1 = backend, libusb1
    for name, module in (('usb.backend', backend), ('usb.backend.libusb1', libusb1)):
        monkeypatch.setitem(sys.modules, name, module)


def _run(monkeypatch, *devices):
    """Run the script with these fake devices on USB, in this order; return every packet written."""
    usb, core, util = (types.ModuleType(n) for n in ('usb', 'usb.core', 'usb.util'))
    core.USBError, core.USBTimeoutError = USBError, USBTimeoutError
    core.find = lambda find_all=False, **ids: list(devices) if find_all else devices[0]
    util.get_string = lambda dev, index: dev.product
    util.claim_interface = util.release_interface = lambda dev, interface: None
    usb.core, usb.util = core, util
    for name, module in (('usb', usb), ('usb.core', core), ('usb.util', util)):
        monkeypatch.setitem(sys.modules, name, module)
    fake_libusb1_backend(monkeypatch, usb)
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setattr(sys, 'path', list(sys.path))        # the script adds orchestrator/ to it
    wanted = {(p.ep_out, p.ep_in | 0x80) for p in duml.enable_plan()['ports']}
    # open() takes the Windows path on Windows; the script is for the libusb-1.0 one
    monkeypatch.setattr(goggles_usb.Goggles, 'open', classmethod(lambda cls: cls._open_libusb1(wanted)))
    runpy.run_path(str(SCRIPT))
    return [pkt for dev in devices for pkt in dev.sent]


HANDSHAKE = [bytes(p) for p in duml.enable_plan()['handshake'][:3]]


@pytest.mark.parametrize('product', ['Goggles_N3-FAKE', 'DJI Goggles_N3', ''])
def test_nothing_is_sent_to_an_n3(monkeypatch, capsys, product):
    assert _run(monkeypatch, FakeDevice(product, N3_LAYOUT)) == []
    assert 'no handshake sent' in capsys.readouterr().out


def test_an_unknown_device_gets_only_the_identity_request(monkeypatch, capsys):
    assert _run(monkeypatch, FakeDevice('', BULK_ONLY)) == [duml.identity_pkt()]
    assert 'no handshake sent' in capsys.readouterr().out


def test_a_goggles_3_still_gets_the_handshake(monkeypatch):
    assert _run(monkeypatch, FakeDevice('Goggles3-FAKE', BULK_ONLY)) == HANDSHAKE


def test_the_output_names_the_device_that_gets_the_handshake(monkeypatch, capsys):
    n3 = FakeDevice('Goggles_N3-FAKE', N3_LAYOUT, port=1)       # found first
    g3 = FakeDevice('Goggles3-FAKE', BULK_ONLY, port=2)
    _run(monkeypatch, n3, g3)
    out = capsys.readouterr().out
    assert (n3.sent, g3.sent) == ([], HANDSHAKE)
    assert "DJI device 'Goggles_N3-FAKE' at 1-1" in out
    assert "DJI device 'Goggles3-FAKE' at 1-2" in out
    assert "picked by Goggles.open(): 'Goggles3-FAKE' at 1-2" in out
