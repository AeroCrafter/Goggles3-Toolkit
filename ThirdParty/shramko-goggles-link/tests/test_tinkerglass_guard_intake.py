"""Intake of PR #170: the maintainer fixes on top of the author's tinkerglass guard (orchestrator/tinkerglass_guard.py).

- M1 (Linux/macOS): the guard reads bcdDevice of the goggles the launcher already opened. The bus list is only the
  fallback and goes through the launcher's own libusb-1.0 backend, so a Mac without Homebrew (a bare
  usb.core.find raises NoBackendError there) is no longer silently unguarded.
- M2 (Windows): the PnP hardware ID USB\\VID_2CA3&PID_0020&REV_0540 stops goggles whose WinUSB binding under
  tinkerglass' GUID is missing (first plug-in, failed binding, Zadig), while their ADB interface may answer.
- A check that cannot read is said in one log line; "could not look" is never taken silently for stock goggles.
No device and no real USB read: every source here is a fake.
"""
import importlib.util
import os
from types import SimpleNamespace

import pytest

import tinkerglass_guard as tgg
import winpnp

import shramko_goggles_link as sl  # noqa: E402

REAL_PRESENT = tgg.present                         # taken at import, before conftest's autouse fixture replaces it
REAL_HWIDS = getattr(tgg, '_hardware_ids', None)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TG_HWIDS = ['USB\\VID_2CA3&PID_0020&REV_0540&MI_08', 'USB\\VID_2CA3&PID_0020&MI_08']
STOCK_HWIDS = ['USB\\VID_2CA3&PID_0020&REV_0100', 'USB\\VID_2CA3&PID_0020']


class NoBackendError(Exception):
    """What usb.core.find without a backend raises on a Mac that has only the libusb-package wheel."""


def no_backend(*a, **k):
    raise NoBackendError('No backend available')


class Adb:
    """Records every adb query; the guard must come before the first one."""

    def __init__(self, found=True):
        self.calls, self.found = [], found

    def find_goggles(self):
        self.calls.append('find_goggles')
        return self.found

    def online(self):
        self.calls.append('online')
        return True


def _launcher(path, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _opened(bcd):
    """Goggles as goggles_usb.Goggles.open() returns them on Linux/macOS: links that carry the PyUSB device."""
    return SimpleNamespace(driver='libusb-1.0', adb_mode=False,
                           links=[SimpleNamespace(dev=SimpleNamespace(bcdDevice=bcd))],
                           detect=lambda: pytest.fail('identity request after the guard'),
                           enable=lambda log=None: pytest.fail('DUML enable after the guard'))


@pytest.mark.parametrize('path', ['linux/goggles_link_linux.py', 'mac/goggles_link_mac.py'])
def test_m1_without_a_system_libusb_the_opened_goggles_still_stop_the_path(monkeypatch, path):
    mod = _launcher(path, 'intake170_' + os.path.basename(path)[:-3])
    monkeypatch.setattr(mod, 'wait_for_goggles', lambda *a, **k: _opened(tgg.MODE_BCD))
    monkeypatch.setattr(mod, 'say', lambda msg: None)
    monkeypatch.setattr(tgg, 'sys', SimpleNamespace(platform='darwin'))
    monkeypatch.setattr(tgg, '_pyusb_devices', no_backend)     # the bus list cannot be read on this Mac
    monkeypatch.setattr(tgg, '_windows_paths', lambda *a, **k: pytest.fail('Windows check on macOS'))
    monkeypatch.setattr(tgg, 'present', REAL_PRESENT)
    adb = Adb()
    with pytest.raises(SystemExit) as e:
        mod.reach_service_mode(adb)
    assert str(e.value) == tgg.GUARD_TEXT and adb.calls == []


def test_m1_the_bus_list_goes_through_the_launchers_backend(monkeypatch):
    import goggles_usb
    import usb.core
    backend, seen = object(), {}
    monkeypatch.setattr(goggles_usb, 'libusb1_backend', lambda: backend)

    def find(**k):
        seen.update(k)
        return [SimpleNamespace(bcdDevice=tgg.MODE_BCD)]
    monkeypatch.setattr(usb.core, 'find', find)
    assert len(tgg._pyusb_devices()) == 1
    assert seen.get('backend') is backend and (seen['idVendor'], seen['idProduct']) == (tgg.VID, tgg.PID)


def test_m1_stock_opened_goggles_decide_without_listing_the_bus():
    listed = lambda: pytest.fail('bus listed although the opened goggles answered')  # noqa: E731
    assert tgg.detect('linux', goggles=_opened(0x0100), devices=listed) is False
    assert tgg.detect('darwin', goggles=_opened(tgg.MODE_BCD), devices=listed) is True


def test_m1_unreadable_opened_goggles_are_said_and_the_list_decides(monkeypatch):
    monkeypatch.setattr(tgg, '_told', set())
    lines = []
    tg_list = lambda: [SimpleNamespace(bcdDevice=0x0100), SimpleNamespace(bcdDevice=tgg.MODE_BCD)]  # noqa: E731
    assert tgg.detect('darwin', goggles=SimpleNamespace(links=[]), devices=tg_list, log=lines.append) is True
    assert len(lines) == 1 and 'could not read' in lines[0] and 'opened goggles' in lines[0]


def test_no_check_can_read_is_said_once_and_the_path_goes_on(monkeypatch):
    monkeypatch.setattr(tgg, '_told', set())
    monkeypatch.setattr(tgg, 'sys', SimpleNamespace(platform='darwin'))
    monkeypatch.setattr(tgg, '_pyusb_devices', no_backend)
    lines = []
    assert REAL_PRESENT(SimpleNamespace(links=[]), log=lines.append) is False
    assert REAL_PRESENT(SimpleNamespace(links=[]), log=lines.append) is False      # every round: said once per run
    assert len(lines) == 1 and 'could not read the USB state' in lines[0] and 'NoBackendError' in lines[0]


def test_m2_windows_goggles_without_its_winusb_binding_stop_before_adb(monkeypatch):
    monkeypatch.setattr(tgg, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(tgg, 'present', REAL_PRESENT)
    monkeypatch.setattr(tgg, '_hardware_ids', REAL_HWIDS)
    monkeypatch.setattr(tgg, '_windows_paths', lambda *a, **k: [])     # nothing bound under tinkerglass' GUID
    node = dict(id='USB\\VID_2CA3&PID_0020&MI_08\\7&1&0&0008', vid=0x2CA3, pid=0x0020, mi=8, problem=28,
                hwids=TG_HWIDS)
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: [node])
    logged = []
    monkeypatch.setattr(sl, 'log_only', lambda text='', mark=True: logged.append(text))
    adb = Adb()                                                         # its ADB interface would answer
    with pytest.raises(sl.Fatal) as e:
        sl.reach_service_mode(adb)
    assert adb.calls == [] and 'stopped here' in str(e.value)
    assert any(t.startswith('tinkerglass guard:') for t in logged)


def test_m2_stock_and_other_devices_hardware_ids_are_no_hit():
    other = ['USB\\VID_1234&PID_5678&REV_0540']
    assert tgg.detect('win32', windows_paths=lambda: [], hardware_ids=lambda: STOCK_HWIDS + other) is False
    assert tgg.detect('win32', windows_paths=lambda: [], hardware_ids=lambda: TG_HWIDS) is True


def test_m2_a_failed_guid_read_is_said_and_the_hardware_id_decides(monkeypatch):
    monkeypatch.setattr(tgg, '_told', set())
    lines = []

    def broken():
        raise OSError('SetupAPI failed')
    assert tgg.detect('win32', windows_paths=broken, hardware_ids=lambda: TG_HWIDS, log=lines.append) is True
    assert len(lines) == 1 and 'GUID' in lines[0] and 'OSError' in lines[0]


def test_m2_winpnp_reads_the_whole_hardware_id_list():
    class SetupApi:
        def SetupDiGetDeviceRegistryPropertyW(self, h, dd, prop, regtype, buf, size, need):
            assert prop == winpnp.SPDRP_HARDWAREID
            for i, ch in enumerate('\0'.join(TG_HWIDS) + '\0\0'):
                buf[i] = ch
            return 1
    assert winpnp._prop_multi(SetupApi(), None, winpnp.SP_DEVINFO_DATA(), winpnp.SPDRP_HARDWAREID) == TG_HWIDS


def test_f2_a_log_that_raises_never_turns_a_hit_into_no_hit(monkeypatch):
    monkeypatch.setattr(tgg, '_told', set())

    def broken_log(text):
        raise UnicodeEncodeError('ascii', 'x', 0, 1, 'cannot print')

    def broken():
        raise OSError('SetupAPI failed')
    assert tgg.detect('win32', windows_paths=broken, hardware_ids=lambda: TG_HWIDS, log=broken_log) is True
    monkeypatch.setattr(tgg, '_told', set())
    monkeypatch.setattr(tgg, 'detect', lambda **k: tgg._note(k['log'], 'x') or True)
    assert REAL_PRESENT(log=broken_log) is True


def test_f3_an_empty_pnp_node_list_is_a_failed_read_not_nothing_found(monkeypatch):
    monkeypatch.setattr(tgg, '_told', set())
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: [])
    with pytest.raises(LookupError):
        REAL_HWIDS()
    lines = []

    def broken():
        raise OSError('SetupAPI failed')
    monkeypatch.setattr(tgg, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(tgg, '_windows_paths', broken)
    monkeypatch.setattr(tgg, '_hardware_ids', REAL_HWIDS)
    assert REAL_PRESENT(log=lines.append) is False
    assert len(lines) == 1 and 'could not read the USB state' in lines[0]


def test_f3_a_failed_class_devs_read_raises_instead_of_an_empty_list(monkeypatch):
    import ctypes

    class FakeSetupApi:
        def __init__(self):
            self.SetupDiGetClassDevsW = lambda *a: 0
            for n in ('SetupDiEnumDeviceInterfaces', 'SetupDiGetDeviceInterfaceDetailW', 'SetupDiDestroyDeviceInfoList'):
                setattr(self, n, lambda *a: 0)

    monkeypatch.setattr(ctypes, 'WinDLL', lambda *a, **k: FakeSetupApi(), raising=False)
    monkeypatch.setattr(ctypes, 'get_last_error', lambda: 5, raising=False)
    with pytest.raises(OSError):
        tgg._windows_paths()
