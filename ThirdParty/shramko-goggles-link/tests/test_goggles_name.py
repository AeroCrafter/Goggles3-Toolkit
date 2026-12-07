"""train-1-t1e: --goggles takes the name --selfcheck prints (the USB bus name), in ADB mode too.

G8 run 3 / 1.3.0: the Goggles 3 calls itself Goggles3-753XN9N702FSPF on the bus while adb reports the
descriptor serial 987654321ABCDEF (the same string an Integra reports), so comparing the part after
'Goggles3-' with the adb serial never matched. The adb device is now tied to the named bus device by
exclusion (deploy_goggles3.Adb._tie_to_bus_name). Fake adb and fake PnP nodes only; no device."""
import pytest

import deploy_goggles3 as dg
import device_profiles
import fake_pnp
import shramko_goggles_link as app
import winpnp
from test_same_serial import real_adb

SHARED = '987654321ABCDEF'
NAME = 'Goggles3-753XN9N702FSPF'
G3_ADB = (SHARED, 'product:e3t_zv902 model:Android_NATIVE_on_E3T_zv902 device:e3t_zv902 transport_id:7',
          'e3t_zv902', '7')
G3B_ADB = (SHARED, 'product:e3t_zv902 model:Android_NATIVE_on_E3T_zv902 device:e3t_zv902 transport_id:9',
           'e3t_zv902', '9')
INT_ADB = (SHARED, 'product:e3t_zv900 model:Android_NATIVE_on_E3T_zv900 device:e3t_zv900 transport_id:8',
           'e3t_zv900', '8')
G3_BUS = fake_pnp.adb_mode(SHARED, NAME, 'G3')
G3B_BUS = fake_pnp.adb_mode('5&2222&0&2', 'Goggles3-1ZZZZZZZZZZZZZ', 'G3B')
INT_BUS = fake_pnp.adb_mode('5&1F10FE4B&0&1', 'e3t-5VPDKCA00399NQ', 'INT')


def setup(monkeypatch, want, adb_rows, bus):
    if want is None:
        monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    else:
        monkeypatch.setenv('SHRAMKO_GOGGLES', want)
    listed = []

    def nodes(present=True):
        listed.append(present)
        return [n for dev in bus for n in dev]
    monkeypatch.setattr(dg, 'PNP_LIST', True)
    monkeypatch.setattr(winpnp, 'usb_nodes', nodes)
    monkeypatch.setattr(dg.Adb, '_run', real_adb(adb_rows, []))
    return dg.Adb('adb'), listed


@pytest.mark.parametrize('want', [NAME, NAME.lower()])
def test_name_selfcheck_prints_finds_goggles_in_adb_mode(want, monkeypatch):
    a, _ = setup(monkeypatch, want, [G3_ADB], [G3_BUS])
    assert a.find_goggles() == SHARED and a.transport == '7'


@pytest.mark.parametrize('order', [0, 1], ids=['g3_first', 'integra_first'])
def test_integra_with_the_same_adb_serial_is_not_taken(order, monkeypatch):
    rows, bus = [G3_ADB, INT_ADB], [G3_BUS, INT_BUS]
    a, _ = setup(monkeypatch, NAME, rows[::-1] if order else rows, bus[::-1] if order else bus)
    assert a.find_goggles() == SHARED and a.transport == '7'


@pytest.mark.parametrize('want', [NAME, 'e3t-5VPDKCA00399NQ'])
def test_lone_integra_in_adb_mode_is_never_taken_by_name(want, monkeypatch):
    a, _ = setup(monkeypatch, want, [INT_ADB], [G3_BUS, INT_BUS])
    assert a.find_goggles() is None and a.transport is None


def test_two_goggles3_in_adb_mode_are_refused(monkeypatch):
    a, _ = setup(monkeypatch, NAME, [G3_ADB, G3B_ADB], [G3_BUS, G3B_BUS])
    with pytest.raises(device_profiles.TwoGoggles):
        a.find_goggles()


def test_second_goggles3_in_adb_mode_not_yet_on_adb_is_refused(monkeypatch):
    a, _ = setup(monkeypatch, NAME, [G3_ADB], [G3_BUS, G3B_BUS])
    with pytest.raises(device_profiles.TwoGoggles):
        a.find_goggles()


def test_named_goggles_in_stock_mode_other_in_adb_mode_is_not_taken(monkeypatch):
    stock = fake_pnp.stock_mode(SHARED, NAME, 'G3')
    a, _ = setup(monkeypatch, NAME, [G3B_ADB], [stock, G3B_BUS])
    assert a.find_goggles() is None


def test_wrong_name_is_not_found_and_the_message_says_what_was_seen(monkeypatch):
    a, _ = setup(monkeypatch, 'Goggles3-WRONG', [G3_ADB, INT_ADB], [G3_BUS, INT_BUS])
    assert a.find_goggles() is None
    text = app.adb_wait_text(a, winpnp)
    assert 'Windows did not attach' not in text
    assert 'Goggles3-WRONG' in text and NAME in text and 'e3t-5VPDKCA00399NQ' in text
    assert 'product=e3t_zv902' in text and 'product=e3t_zv900' in text


def test_two_goggles_with_name_say_unplug_one(monkeypatch):
    a, _ = setup(monkeypatch, NAME, [G3_ADB, G3B_ADB], [G3_BUS, G3B_BUS])
    monkeypatch.setattr(winpnp, 'list_goggles', lambda *a, **k: [])
    with pytest.raises(app.Fatal) as e:
        app.reach_service_mode(a)
    assert 'Unplug the other goggles' in str(e.value) and NAME in str(e.value)


def test_without_goggles_flag_unchanged_and_bus_not_read(monkeypatch):
    a, listed = setup(monkeypatch, None, [INT_ADB, G3_ADB], [G3_BUS, INT_BUS])
    assert a.find_goggles() == SHARED and a.transport == '7'
    assert listed == []
    a, _ = setup(monkeypatch, None, [G3_ADB, G3B_ADB], [G3_BUS, G3B_BUS])
    with pytest.raises(device_profiles.TwoGoggles):
        a.find_goggles()
    assert app.adb_wait_text(type('A', (), {})(), winpnp).startswith(
        'The goggles are in service mode but Windows did not attach them.')


def test_name_without_a_pnp_list_is_said_once_not_ignored(monkeypatch, capsys):
    """Adversary review (macOS, Linux): the name cannot be checked there; the user is told once."""
    a, listed = setup(monkeypatch, 'Goggles3-SOMEOTHER', [G3_ADB], [G3_BUS])
    monkeypatch.setattr(dg, 'PNP_LIST', False)
    monkeypatch.setattr(dg, '_NAME_UNCHECKED_SAID', set())
    assert a.find_goggles() == SHARED and a.find_goggles() == SHARED
    out = capsys.readouterr().out
    assert out.count('--goggles Goggles3-SOMEOTHER cannot be checked') == 1 and listed == []
