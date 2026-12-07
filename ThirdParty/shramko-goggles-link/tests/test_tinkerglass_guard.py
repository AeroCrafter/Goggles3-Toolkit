"""The tinkerglass guard (orchestrator/tinkerglass_guard.py): our install path never acts on goggles that run tinkerglass.

- Windows launcher: reach_service_mode ends with one Fatal text before any adb query or DUML packet when goggles in
  tinkerglass' USB mode are on USB, and goes on exactly as before when they are not;
- Linux and macOS launchers: the same stop, right after the goggles appear and before adb or the DUML enable;
- the detection: Windows paths under tinkerglass' interface GUID (only 2CA3:0020), a PyUSB device with bcdDevice
  0x0540 elsewhere; present() never raises.
No device and no real USB read: conftest makes present() False by default, the tests here set what they need.
"""
import importlib.util
import os
from types import SimpleNamespace

import pytest

import tinkerglass_guard as tgg

import shramko_goggles_link as sl  # noqa: E402

REAL_PRESENT = tgg.present          # taken at import, before conftest's autouse fixture replaces it
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


def test_the_install_path_stops_before_adb_on_tinkerglass_goggles(monkeypatch):
    monkeypatch.setattr(sl, 'log_only', lambda text='', mark=True: None)
    monkeypatch.setattr(tgg, 'present', lambda *a, **k: True)
    adb = Adb()
    with pytest.raises(sl.Fatal) as e:
        sl.reach_service_mode(adb)
    assert adb.calls == []                                     # not even an adb query; no DUML packet either
    text = str(e.value)
    assert 'stopped here' in text and '"Start automatically at power-on"' in text and 'Back held' not in text
    assert '--tinkerglass' not in text                         # no switch of that name exists on this path


def test_stock_goggles_go_on_as_before(monkeypatch):
    monkeypatch.setattr(tgg, 'present', lambda *a, **k: False)
    adb = Adb()
    sl.reach_service_mode(adb)                                 # adb sees the goggles: service mode reached
    assert adb.calls == ['find_goggles']


def _launcher(path, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize('path', ['linux/goggles_link_linux.py', 'mac/goggles_link_mac.py'])
def test_the_linux_and_mac_launchers_stop_before_adb(monkeypatch, path):
    mod = _launcher(path, 'launcher_' + os.path.basename(path)[:-3])
    goggles = SimpleNamespace(driver='libusb-1.0', adb_mode=False,
                              detect=lambda: pytest.fail('identity request after the guard'),
                              enable=lambda log=None: pytest.fail('DUML enable after the guard'))
    monkeypatch.setattr(mod, 'wait_for_goggles', lambda *a, **k: goggles)
    monkeypatch.setattr(mod, 'say', lambda msg: None)
    monkeypatch.setattr(tgg, 'present', lambda *a, **k: True)
    adb = Adb()
    with pytest.raises(SystemExit) as e:
        mod.reach_service_mode(adb)
    assert str(e.value) == tgg.GUARD_TEXT and adb.calls == []
    monkeypatch.setattr(tgg, 'present', lambda *a, **k: False)
    mod.reach_service_mode(adb)                                # stock goggles: adb is asked, as before
    assert adb.calls == ['online']


def test_windows_detection_counts_only_the_goggles_interfaces():
    goggles = r'\\?\usb#vid_2ca3&pid_0020&mi_01#7&2104c440&0&0001#{fb3e79db-1002-4c4b-8308-ed6ae1d27e4a}'
    other = r'\\?\usb#vid_1234&pid_5678&mi_00#1&2&3&0000#{fb3e79db-1002-4c4b-8308-ed6ae1d27e4a}'
    assert tgg.detect('win32', windows_paths=lambda: [other, goggles]) is True
    assert tgg.detect('win32', windows_paths=lambda: [other]) is False
    assert tgg.detect('win32', windows_paths=lambda: []) is False


def test_pyusb_detection_reads_the_device_descriptor_only():
    stock = SimpleNamespace(bcdDevice=0x0100)
    tg_mode = SimpleNamespace(bcdDevice=tgg.MODE_BCD)
    assert tgg.detect('linux', devices=lambda: [stock, tg_mode]) is True
    assert tgg.detect('darwin', devices=lambda: [stock]) is False
    assert tgg.detect('linux', devices=lambda: []) is False


def test_present_never_raises(monkeypatch):
    def broken(*a, **k):
        raise OSError('SetupAPI not available')
    monkeypatch.setattr(tgg, 'detect', broken)
    assert REAL_PRESENT() is False                             # the path then goes on as before this guard
    monkeypatch.setattr(tgg, 'detect', lambda *a, **k: True)
    assert REAL_PRESENT() is True
