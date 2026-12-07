"""#12 (JF-Belanger): a libusb-1.0 write that timed out (errno 60 on a Mac) is a timeout, not the goggles
leaving USB. Before, every write error raised UsbGone and _send_and_wait read it as "service mode enabled".

Windows is unchanged: its links (Libusb0Link on libusb-win32, WinUsbLink) still raise UsbGone on any write
error; only Libusb1Link (made by Goggles._open_libusb1, macOS / Linux) raises UsbTimeout. The Windows-shaped
tests below pass on the code before this change and after it."""
import pytest
import usb.core

import goggles_usb
from test_libusb0_device import _linux_goggles3

ENABLE = bytes(range(0x55, 0x55 + 13))      # any packet: _send_and_wait only logs pkt[10]


class _Dev:
    def __init__(self, err):
        self.err = err

    def write(self, ep, data, timeout=None):
        raise self.err

    def read(self, ep, length, timeout=None):
        raise usb.core.USBTimeoutError('Operation timed out', -7, 60)


def _win_timeout():
    # libusb-win32 through PyUSB's libusb0 backend: ETIMEDOUT is 116 there
    return usb.core.USBTimeoutError('libusb0-dll:err [_usb_reap_async] timeout error', -116, 116)


def _mac_timeouts():
    return [usb.core.USBTimeoutError('Operation timed out', -7, 60),
            usb.core.USBError('[Errno 60] Operation timed out', None, 60),
            usb.core.USBError('[Errno 110] Operation timed out', None, 110)]


def _gone():
    return usb.core.USBError('No such device (it may have been disconnected)', -4, 19)


# ---- Windows-shaped: same result before and after -------------------------------------------------------

def test_windows_libusb0_write_timeout_is_still_gone():
    link = goggles_usb.Libusb0Link(_Dev(_win_timeout()), 0, 0x01, 0x81, 'libusb0.dll')
    with pytest.raises(goggles_usb.UsbGone):
        link.write(b'x')


def test_windows_send_and_wait_still_reads_a_failed_write_as_enabled():
    link = goggles_usb.Libusb0Link(_Dev(_win_timeout()), 0, 0x01, 0x81, 'libusb0.dll')
    seen = []
    assert goggles_usb.Goggles._send_and_wait(None, link, ENABLE, 50, seen.append) is True
    assert seen == ['service mode enabled by cmd_id 0x%02x' % ENABLE[10]]


# ---- macOS / Linux: a write timeout is not a successful enable ------------------------------------------

@pytest.mark.parametrize('err', _mac_timeouts())
def test_libusb1_write_timeout_raises_usbtimeout(err):
    link = goggles_usb.Libusb1Link(_Dev(err), 0, 0x01, 0x81, 'libusb-1.0')
    with pytest.raises(goggles_usb.UsbTimeout):
        link.write(b'x')


def test_libusb1_write_to_a_gone_device_is_still_gone():
    link = goggles_usb.Libusb1Link(_Dev(_gone()), 0, 0x01, 0x81, 'libusb-1.0')
    with pytest.raises(goggles_usb.UsbGone):
        link.write(b'x')


@pytest.mark.parametrize('err', _mac_timeouts())
def test_send_and_wait_write_timeout_is_not_success(err):
    link = goggles_usb.Libusb1Link(_Dev(err), 0, 0x01, 0x81, 'libusb-1.0')
    seen = []
    assert goggles_usb.Goggles._send_and_wait(None, link, ENABLE, 50, seen.append) is False
    assert not any('enabled' in s for s in seen)


def test_open_libusb1_makes_libusb1_links(monkeypatch):
    g, _dev = _linux_goggles3(monkeypatch)
    assert g.links and all(type(link) is goggles_usb.Libusb1Link and link.kind == 'libusb1' for link in g.links)
