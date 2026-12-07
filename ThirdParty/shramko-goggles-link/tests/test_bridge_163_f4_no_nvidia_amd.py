"""Train 1.6.3 F4: the bridge path (Goggles 2 / Integra) on a PC without an NVIDIA or AMD encoder ends with one line
that names the video cards and says this path needs NVIDIA or AMD today (report A-20261205-0014: Intel Arc B580 only,
1.6.0 ended with "Capture ended", 0 pictures). What goes to the goggles does not change when an encoder works.

run_bridge on the fakes of tests/test_bridge_161_f1c.py (simulated transport, fake upstream, fake prewarm runs).
No goggles, no adb, no USB, no ffmpeg, no launcher.
"""
import functools

import pytest
from test_bridge_161_f1c import bridge, run

ARC = [('Intel(R) Arc(TM) B580 Graphics', 'intel')]
LAPTOP = [('Intel(R) UHD Graphics', 'intel'), ('NVIDIA GeForce RTX 4060 Laptop GPU', 'nvidia')]
NONE = {'nvenc': False, 'amf': False}
LEFT_OVER = {'nvenc': True, 'amf': False}       # an NVIDIA driver left behind after the card was changed
LINE = ('This PC has no NVIDIA or AMD video card that can encode (video cards found: Intel(R) Arc(TM) B580 Graphics): '
        'the Goggles 2 / Integra path needs NVIDIA or AMD today; the Goggles 3 path also works with Intel.')
ALL_FAIL = {(100, 32): 1, (60, 24): 1, (60, 16): 1}


@pytest.fixture
def pc(monkeypatch):
    """pc(cards, dlls): from then on the hardware check is on (the real default of a non-simulated run) with this
    PC's cards and DLLs faked; returns the list that grows with every make_settings call."""
    made = []
    real, real_make = bridge.run_bridge, bridge.make_settings

    def set_pc(cards, dlls):
        monkeypatch.setattr(bridge, 'run_bridge', functools.partial(real, hardware_check=True))
        monkeypatch.setattr(bridge, 'make_settings', lambda *a, **k: made.append(1) or real_make(*a, **k))
        monkeypatch.setattr(bridge, 'video_cards', lambda *a, **k: list(cards))
        monkeypatch.setattr(bridge, 'encoder_dlls', lambda *a, **k: dict(dlls))
        return made
    return set_pc


def test_no_encoder_dll_and_an_intel_card_stop_before_any_encoder_test(tmp_path, monkeypatch, pc):
    made = pc(ARC, NONE)
    with pytest.raises(bridge.BridgeError) as e:
        run(tmp_path, monkeypatch)
    assert str(e.value) == LINE + ' Nothing was sent to the goggles.'
    assert made == [] and not list(tmp_path.glob('*.prewarm-*.log'))     # no settings, no ffmpeg, no goggles


def test_a_left_over_nvidia_dll_fails_the_encoder_test_then_names_the_card(tmp_path, monkeypatch, pc):
    pc(ARC, LEFT_OVER)
    with pytest.raises(bridge.BridgeError) as e:
        run(tmp_path, monkeypatch, rc=ALL_FAIL)
    assert str(e.value) == LINE + ' Nothing was sent to the goggles.'
    assert len(list(tmp_path.glob('*.prewarm-*.log'))) == 4              # the encoder test ran as in 1.6.2


def test_a_laptop_with_an_nvidia_card_keeps_the_encoder_message(tmp_path, monkeypatch, pc):
    pc(LAPTOP, LEFT_OVER)
    with pytest.raises(bridge.BridgeError) as e:
        run(tmp_path, monkeypatch, rc=ALL_FAIL)
    assert str(e.value).startswith('The video encoder (NVIDIA NVENC) could not encode on this PC'), str(e.value)


def test_capture_ended_without_an_encoder_test_names_the_card(tmp_path, monkeypatch, pc):
    pc(ARC, LEFT_OVER)

    def script(engine, r):
        raise RuntimeError('Capture ended. See %s' % (tmp_path / 'encoder.log'))
    with pytest.raises(bridge.BridgeError) as e:
        run(tmp_path, monkeypatch, env={'SHRAMKO_BRIDGE_PREWARM': 'off'}, script=script)
    assert str(e.value) == LINE                     # the session had started: no "Nothing was sent"


def test_a_working_encoder_sends_the_same_with_or_without_the_check(tmp_path, monkeypatch, pc):
    plain = run(tmp_path / 'a', monkeypatch)
    pc(ARC, LEFT_OVER)                              # the check runs and finds no NVIDIA card, but the encoder works
    checked = run(tmp_path / 'b', monkeypatch)
    assert checked.started == plain.started and checked.order == plain.order and checked.said == plain.said


@pytest.mark.parametrize('cards, dlls, tried, want', [
    (ARC, NONE, False, True),                       # nothing can load NVENC or AMF
    (ARC, LEFT_OVER, False, False),                 # a DLL is there: only a failed encode decides
    (ARC, LEFT_OVER, True, True),
    (LAPTOP, LEFT_OVER, True, False),               # the laptop's NVIDIA card (render only) is listed by DXGI
    (LAPTOP, NONE, False, False),
    ([('AMD Radeon RX 7600', 'amd')], NONE, True, False),
    ([('Intel(R) UHD Graphics', 'unknown')], LEFT_OVER, True, False),   # names only: vendor not known
    ([], LEFT_OVER, True, False),
    ([], NONE, False, True),
])
def test_neither_encoder_can_open(cards, dlls, tried, want):
    assert bridge.no_nvidia_amd(cards, dlls, tried=tried) is want


def test_encoder_dlls_look_in_system32(tmp_path):
    (tmp_path / 'System32').mkdir()
    assert bridge.encoder_dlls(tmp_path) == NONE
    (tmp_path / 'System32' / 'amfrt64.dll').write_bytes(b'')
    assert bridge.encoder_dlls(tmp_path) == {'nvenc': False, 'amf': True}


def test_video_cards_from_dxgi_without_software_adapters_then_from_names():
    analysis = {'adapters': [
        {'name': 'Intel(R) Arc(TM) B580 Graphics', 'vendor_id': 0x8086, 'vendor': 'intel', 'software': False},
        {'name': 'Microsoft Basic Render Driver', 'vendor_id': 0x1414, 'vendor': 'microsoft', 'software': True}]}
    assert bridge.video_cards(analyze=lambda: analysis, names=lambda: ['x']) == ARC

    def broken():
        raise OSError('no dxgi')
    assert bridge.video_cards(analyze=broken, names=lambda: ['Intel(R) Arc(TM) B580 Graphics', '']) == [
        ('Intel(R) Arc(TM) B580 Graphics', 'unknown')]
    assert bridge.video_cards(analyze=broken, names=broken) == []
