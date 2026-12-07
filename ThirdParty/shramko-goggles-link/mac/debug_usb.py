#!/usr/bin/env python3
"""Read-only USB debug for the Mac port: shows the interfaces/endpoints of each DJI device and the one
Goggles.open() picked, and tries the DUML handshake on every Goggles 3 link, printing errors instead of hiding them. Other models get no handshake;
a device already in ADB mode gets nothing.
Changes nothing on the goggles."""
import sys, time, traceback
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'orchestrator'))
import usb.core, usb.util
import goggles_usb, duml


def product_of(dev):
    """USB product string, read the way Goggles._open_libusb1() reads it; '' when unreadable."""
    try:
        return usb.util.get_string(dev, dev.iProduct) if dev.iProduct else ''
    except Exception:
        return ''


def name_and_place(dev):
    """USB product name and bus-port (the form Goggles.open() matches a port against)."""
    return '%r at %s-%s' % (product_of(dev) or '(no name)', dev.bus,
                            '.'.join(str(p) for p in (dev.port_numbers or ())))


devices = list(usb.core.find(find_all=True, idVendor=duml.VID, idProduct=duml.PID,
                            backend=goggles_usb.libusb1_backend()) or [])
if not devices:
    sys.exit('goggles not on USB')
for dev in devices:
    print('\nDJI device', name_and_place(dev))
    for intf in dev.get_active_configuration():
        eps = ', '.join('%s 0x%02x %s' % ('IN ' if e.bEndpointAddress & 0x80 else 'OUT',
                                         e.bEndpointAddress,
                                         ['ctrl', 'iso', 'bulk', 'intr'][e.bmAttributes & 3]) for e in intf)
        try:
            active = dev.is_kernel_driver_active(intf.bInterfaceNumber)
        except Exception as ex:
            active = 'n/a (%s)' % ex.__class__.__name__
        print('iface %d alt %d class %02x/%02x/%02x  kernel_driver=%s  eps: %s' % (
            intf.bInterfaceNumber, intf.bAlternateSetting, intf.bInterfaceClass,
            intf.bInterfaceSubClass, intf.bInterfaceProtocol, active, eps))

g = goggles_usb.Goggles.open()
print('\npicked by Goggles.open():', name_and_place(g.links[0].dev) if g.links else
      'a device with no DUML link - nothing will be sent')
print('links the code will try:', [(l.iface, hex(l.ep_out), hex(l.ep_in)) for l in g.links] if g.links else
      'none - nothing will be sent')
plan = duml.enable_plan()
print('expect bytes:', plan['expect'])
if g.adb_mode:                          # ADB is already on (Android interface present): like detect(), send nothing
    print('\nADB is already on (Android interface present) - no handshake sent')
for link in ([] if g.adb_mode else g._each_open_link()):
    print('\n== link', link.label)
    try:
        g._drain(link)
        code = g._classify(link)        # not known as zv902: at most the identity request (device-safety rule 2)
        if code != 'zv902':
            print('  not DJI Goggles 3 (%s) - no handshake sent' % (code or 'no identity'))
            continue
        for i, pkt in enumerate(plan['handshake'][:3]):
            n = link.write(pkt)
            time.sleep(0.1)
            data = link.read(65536, 500)
            print('  wrote %d bytes -> read %r' % (len(pkt), (bytes(data[:48]) if data else data)))
    except Exception:
        traceback.print_exc()
