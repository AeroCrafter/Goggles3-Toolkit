"""goggles_usb.libusb1_backend: the system libusb-1.0 first, else the libusb-package wheel (macOS without
Homebrew), else None so usb.core.find keeps raising its own NoBackendError. No USB access."""
import sys
import types

import usb.backend.libusb1 as libusb1

import goggles_usb


def test_system_libusb_first(monkeypatch):
    calls = []
    monkeypatch.setattr(libusb1, 'get_backend', lambda **kw: calls.append(kw) or 'system')
    assert goggles_usb.libusb1_backend() == 'system' and calls == [{}]


def test_wheel_when_the_system_has_none(monkeypatch):
    wheel = types.SimpleNamespace(find_library=lambda name: '/wheel/libusb-1.0.dylib')
    monkeypatch.setitem(sys.modules, 'libusb_package', wheel)
    monkeypatch.setattr(libusb1, 'get_backend',
                        lambda find_library=None: 'wheel' if find_library is wheel.find_library else None)
    assert goggles_usb.libusb1_backend() == 'wheel'


def test_none_without_system_library_or_wheel(monkeypatch):
    monkeypatch.setitem(sys.modules, 'libusb_package', None)          # import fails
    monkeypatch.setattr(libusb1, 'get_backend', lambda **kw: None)
    assert goggles_usb.libusb1_backend() is None


def test_open_libusb1_asks_for_that_backend(monkeypatch):
    import usb.core
    seen = {}
    monkeypatch.setattr(goggles_usb, 'libusb1_backend', lambda: 'B')
    monkeypatch.setattr(usb.core, 'find', lambda **kw: seen.update(kw) or [])
    try:
        goggles_usb.Goggles._open_libusb1(set())
    except goggles_usb.NotConnected:
        pass
    assert seen.get('backend') == 'B'
