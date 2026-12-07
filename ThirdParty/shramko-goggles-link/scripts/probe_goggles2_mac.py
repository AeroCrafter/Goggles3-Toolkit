"""macOS / Linux: does DJI Goggles 2 / Integra answer the identity request with nothing sent before it?

The question from the PR #134 review: main's --experimental-bridge sends only the identity request on a new
open (guard stage 1) and streams only after the goggles named themselves. main's bridge picks the device from
Windows PnP data, so it cannot run on a Mac; this script asks the same question there with main's own code:

  - the packet is main's identity template (bridge_goggles2.build_packet), written through main's
    GuardedTransport in stage 1, which refuses every other packet (no heartbeat, no simulator mode, no video,
    no service mode, nothing written to the goggles);
  - the reply is read and judged by main's probe_identity / match_identity;
  - the device is chosen by its USB location (bus and port path), never "the first DJI device": more than one
    2ca3:0020 device on USB is refused (Goggles 3 shares that id), and the location is checked again on
    every open;
  - libusb-1.0 comes from the system (Homebrew) or, when there is none, from the libusb-package wheel.

    python3 scripts/probe_goggles2_mac.py           # up to 3 opens, one identity request each
    python3 scripts/probe_goggles2_mac.py --list    # what is on USB; opens nothing, sends nothing

Run it twice: once with the goggles on their home screen, once with More > DJI Virtual Flight open,
and post both outputs on the PR.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import platform
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'orchestrator'))

import bridge_goggles2 as bridge  # noqa: E402

VENDOR_ID, PRODUCT_ID = 0x2CA3, 0x0020
INTERFACE, OUT_ENDPOINT, IN_ENDPOINT = 4, 0x04, 0x85      # control interface MI_04 (= goggles-bridge usb_transport)
WRITE_SIZE = 2048


class NoDevice(Exception):
    pass


def usb_backend():
    """libusb-1.0 for PyUSB: the product's own loader (goggles_usb.libusb1_backend: the system copy first, else
    the libusb-package wheel). None when neither loads."""
    import goggles_usb
    return goggles_usb.libusb1_backend()


def location(dev):
    """'bus-port.port...' as macOS / Linux tools print it, e.g. '20-1.2'; None when the backend gives no ports."""
    ports = getattr(dev, 'port_numbers', None)
    if not ports:
        return None
    return '%d-%s' % (dev.bus, '.'.join(str(p) for p in ports))


def dji_devices(find, backend):
    return list(find(find_all=True, backend=backend, idVendor=VENDOR_ID, idProduct=PRODUCT_ID) or [])


def pick(devices):
    """The one DJI device's location. Refuses none, more than one, or one without a USB location."""
    if not devices:
        raise NoDevice('No DJI 2ca3:0020 device on USB. Switch the goggles on, connect them with a data cable '
                       'and start again. Nothing was sent.')
    if len(devices) > 1:
        raise NoDevice('%d DJI devices with USB id 2ca3:0020 are connected (%s). DJI Goggles 3 uses the same id, '
                       'so this script does not guess.\n  Unplug the other DJI device and start again. Nothing was '
                       'sent.' % (len(devices), ', '.join(location(d) or '?' for d in devices)))
    loc = location(devices[0])
    if loc is None:
        raise NoDevice('The USB backend gives no port path for the device, so it cannot be chosen by location. '
                       'Nothing was sent.')
    return loc


class UsbLink:
    """Bulk reads and writes on MI_04 of one opened device (the inner transport under main's GuardedTransport)."""

    def __init__(self, dev, usb_util, usb_core):
        self.dev, self.util, self.core = dev, usb_util, usb_core
        self.closed = False
        self.claimed = False
        self.detached = False              # Linux: we took MI_04 from its kernel driver and must give it back
        try:
            if sys.platform.startswith('linux') and dev.is_kernel_driver_active(INTERFACE):
                dev.detach_kernel_driver(INTERFACE)
                self.detached = True
            usb_util.claim_interface(dev, INTERFACE)
            self.claimed = True
        except BaseException:
            self.close()
            raise

    def write(self, data):
        data = bytes(data)
        for i in range(0, len(data), WRITE_SIZE):
            chunk = data[i:i + WRITE_SIZE]
            if self.dev.write(OUT_ENDPOINT, chunk, timeout=500) != len(chunk):
                raise IOError('short USB write')

    def read(self, timeout_ms=100):
        try:
            return bytes(self.dev.read(IN_ENDPOINT, 4096, timeout=timeout_ms))
        except self.core.USBError as e:
            if getattr(e, 'errno', None) in (60, 110) or 'timed out' in str(e).lower():
                return b''
            raise

    def close(self):
        """Every exit path: release MI_04, give it back to the kernel driver if we detached it (Linux), close.
        Each step runs even when the one before it failed, so the interface is never left detached."""
        if self.closed:
            return
        self.closed = True
        try:
            if self.claimed:
                self.util.release_interface(self.dev, INTERFACE)
        except Exception:
            pass
        finally:                           # a second Ctrl+C during the release must not skip the reattach
            try:
                if self.detached:
                    self.dev.attach_kernel_driver(INTERFACE)
                    self.detached = False
            finally:
                self.util.dispose_resources(self.dev)


def opener(find, backend, loc, usb_util, usb_core):
    """open_inner for main's probe: finds the devices again and opens only the one at `loc`."""
    def open_inner(_dll=None):
        devices = dji_devices(find, backend)
        if len(devices) != 1 or location(devices[0]) != loc:
            raise NoDevice('The DJI device at USB location %s is not the only one there any more (now: %s). '
                           'Nothing was sent.' % (loc, ', '.join(location(d) or '?' for d in devices) or 'none'))
        return UsbLink(devices[0], usb_util, usb_core)
    return open_inner


def probe(open_inner, say, attempts=bridge.PROBE_ATTEMPTS, clock=time.monotonic):
    """Up to `attempts` opens; on each, main's stage-1 GuardedTransport and one identity request (sequence
    PROBE_SEQ + k, as the launcher). Returns (Identity or None, opens used)."""
    for k in range(attempts):
        guarded = bridge.GuardedTransport(open_inner(None))
        try:
            found = bridge.probe_identity(guarded, bridge.PROBE_SEQ + k, clock=clock)
        finally:
            guarded.close()
        say('open %d: identity request sent, reply: %s' % (k + 1, '"%s"' % found.text if found else 'none within %.1f s'
                                                                  % bridge.PROBE_WINDOW_S))
        if found is not None:
            return found, k + 1
    return None, attempts


def verdict(found):
    if found is None:
        return 'NO REPLY: the goggles did not answer the identity request without a heartbeat first.'
    if found.code in bridge.MODELS:
        return 'REPLY: %s answered the identity request with nothing sent before it.' % bridge.MODELS[found.code]
    return 'REPLY from another model ("%s"): main\'s bridge would refuse it.' % found.text


def main(argv=None, find=None, usb_util=None, usb_core=None, backend=None, say=print):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--list', action='store_true', help='list DJI 2ca3:0020 devices and their USB location; send nothing')
    ap.add_argument('--attempts', type=int, default=bridge.PROBE_ATTEMPTS, choices=range(1, bridge.PROBE_ATTEMPTS + 1),
                    help='opens to try, one identity request each (default %d, as the launcher)' % bridge.PROBE_ATTEMPTS)
    args = ap.parse_args(argv)
    if find is None:
        import usb.core
        import usb.util
        find, usb_util, usb_core = usb.core.find, usb.util, usb.core
        backend = usb_backend()
        if backend is None:
            say('libusb-1.0 is missing. Install it with: python3 -m pip install libusb-package  (or: brew install libusb)')
            return 2
    try:
        devices = dji_devices(find, backend)
        if args.list:
            for d in devices:
                say('DJI 2ca3:0020 at USB location %s' % (location(d) or '?'))
            say('%d device(s). Nothing was opened or sent.' % len(devices))
            return 0
        loc = pick(devices)
        say('DJI 2ca3:0020 at USB location %s. Sending only the identity request (DUML 00/ff).' % loc)
        found, opens = probe(opener(find, backend, loc, usb_util, usb_core), say, attempts=args.attempts)
    except NoDevice as e:
        say(str(e))
        return 1
    say('')
    say('--- copy from here to the PR ---')
    say('Identity probe on %s %s (Python %s), USB location %s' % (platform.system(), platform.mac_ver()[0]
                                                                 or platform.release(), platform.python_version(), loc))
    say('Goggles screen during the run: <home screen / Virtual Flight open>, firmware <...>')
    say('Opens: %d, packets sent: %d identity request(s), nothing else' % (opens, opens))
    say('Result: %s' % verdict(found))
    return 0 if found is not None else 3


if __name__ == '__main__':
    sys.exit(main())
