"""Made-up Windows PnP nodes for tests (the shape winpnp.usb_nodes returns). Nothing is opened."""
import winpnp

PREFIX = 'USB\\VID_2CA3&PID_0020'


def node(inst, name, bus_name='', service='usbccgp', parent='USB\\ROOT_HUB30\\X', cls='USB'):
    vid, pid, mi = winpnp._ids(inst)
    return dict(id=inst, vid=vid, pid=pid, mi=mi, service=service, cls=cls, name=name, bus_name=bus_name,
                problem=0, parent=parent)


def adb_mode(inst_tail, bus_name, tag):
    """One DJI device in service (ADB) mode: MI_00 CDC serial + MI_02 ADB Interface on WinUSB,
    as the Goggles 3 shows in G8 run 3 (01-usb-drivers-during.txt)."""
    parent = f'{PREFIX}\\{inst_tail}'
    return [node(parent, 'USB Composite Device', bus_name),
            node(f'{PREFIX}&MI_00\\6&{tag}&0&0000', 'USB Serial Device (COM9)', service='usbser', parent=parent,
                 cls='Ports'),
            node(f'{PREFIX}&MI_02\\6&{tag}&0&0002', 'ADB Interface', service='WINUSB', parent=parent,
                 cls='AndroidUsbDeviceClass')]


def stock_mode(inst_tail, bus_name, tag):
    """One DJI device in stock mode: bulk MI_03..MI_07 on libusb0_device."""
    parent = f'{PREFIX}\\{inst_tail}'
    return [node(parent, 'USB Composite Device', bus_name)] + [
        node(f'{PREFIX}&MI_{mi:02d}\\6&{tag}&0&{mi:04d}', 'BULK Interface', service='libusb0_device', parent=parent)
        for mi in (3, 4, 5, 6, 7)]
