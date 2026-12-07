"""t4-c r2 R1: a busy claim of interface 4 (DJI Assistant 2 holds the goggles) is recognised by its code, not by
English words, so a French, German or Russian Windows gets the clear BUSY_TEXT refusal instead of a silent wait.

The libusb0 message is built the way PyUSB 1.2.1 builds it (`usb.backend.libusb0._check`: the bytes of
`usb_strerror()` and the return code, errno None), as seen live on a French Windows 11 (PR #73, Integra step 8):
`libusb0-dll:err [claim_interface] could not claim interface 4, win error: La ressource demandée est en cours
d'utilisation.` The Windows text is what FormatMessage(ERROR_BUSY = 170) gives in that language; the test plays
that Windows by patching `windows_message` and the ANSI code page."""
import types

import pytest

import bridge_goggles2 as bridge

usb_core = pytest.importorskip('usb.core')

BUSY = {   # FormatMessage(170) of each Windows, and its ANSI code page
    'fr': ("La ressource demandée est en cours d’utilisation.", 'cp1252'),
    'de': ('Die angeforderte Ressource wird bereits verwendet.', 'cp1252'),
    'ru': ('Запрошенный ресурс уже используется.', 'cp1251'),
}
GONE = {   # FormatMessage(1167) ERROR_DEVICE_NOT_CONNECTED: a claim that failed for another reason
    'fr': ("Le périphérique n’est pas connecté.", 'cp1252'),
    'de': ('Das Gerät ist nicht angeschlossen.', 'cp1252'),
    'ru': ('Устройство не подключено.', 'cp1251'),
}


def windows(monkeypatch, lang):
    text, cp = BUSY[lang]
    monkeypatch.setattr(bridge, 'windows_message', lambda code: text.rstrip('.') if code == 170 else '',
                        raising=False)   # raising=False: the NEG runs the old code's logic
    monkeypatch.setattr(bridge, 'ansi_encoding', lambda: cp, raising=False)


def libusb0_claim_error(win_text, cp, code=-5):
    msg = (b'libusb0-dll:err [claim_interface] could not claim interface 4, win error: '
           + win_text.encode(cp) + b'\r\n')
    return usb_core.USBError(msg, code)          # PyUSB: errno None, backend_error_code = the return code


@pytest.mark.parametrize('lang', sorted(BUSY))
def test_localized_libusb0_busy_claim_is_busy(monkeypatch, lang):
    windows(monkeypatch, lang)
    exc = libusb0_claim_error(*BUSY[lang])
    assert exc.errno is None
    assert bridge.is_busy_claim(exc)


@pytest.mark.parametrize('lang', sorted(BUSY))
def test_localized_busy_claim_raised_from_the_upstream_open_is_busy(monkeypatch, lang):
    windows(monkeypatch, lang)
    try:
        try:
            raise libusb0_claim_error(*BUSY[lang])
        except usb_core.USBError as e:
            raise RuntimeError('Could not open the goggles control interface') from e
    except RuntimeError as outer:
        assert bridge.is_busy_claim(outer)


@pytest.mark.parametrize('lang', sorted(GONE))
def test_localized_claim_failure_of_another_kind_is_not_busy(monkeypatch, lang):
    windows(monkeypatch, lang)
    assert not bridge.is_busy_claim(libusb0_claim_error(*GONE[lang]))


@pytest.mark.parametrize('exc', [
    usb_core.USBError('', -16),                  # libusb0: -EBUSY, no text
    usb_core.USBError('', -6),                   # libusb1: LIBUSB_ERROR_BUSY
    OSError(16, ''),                             # errno EBUSY
], ids=['libusb0-code', 'libusb1-code', 'errno'])
def test_code_only_busy_is_busy(monkeypatch, exc):
    monkeypatch.setattr(bridge, 'windows_message', lambda code: '', raising=False)
    assert bridge.is_busy_claim(exc)


def test_winerror_170_alone_is_busy(monkeypatch):
    monkeypatch.setattr(bridge, 'windows_message', lambda code: '', raising=False)
    exc = OSError(0, '')
    exc.winerror = 170                           # what a Windows call reports; no text at all
    assert bridge.is_busy_claim(exc)


def test_control_opener_refuses_a_french_busy_claim_with_busy_text(monkeypatch):
    windows(monkeypatch, 'fr')

    def control_usb(dll, write_size):
        raise libusb0_claim_error(*BUSY['fr'])
    up = types.SimpleNamespace(usb=types.SimpleNamespace(select_control_device=lambda devices: None,
                                                         ControlUsb=control_usb))
    monkeypatch.setattr(bridge, 'device_selector', lambda up: up.usb.select_control_device)
    with pytest.raises(bridge.BusyClaim) as e:
        bridge.control_opener(up)('libusb0.dll')
    assert str(e.value) == bridge.BUSY_TEXT
