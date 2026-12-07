"""train-1-fix D9: the Goggles 3 and the Integra report one USB serial string. adb must pick the
Goggles 3 by `getprop ro.product.device` per transport id, in both enumeration orders. No device."""
import pytest

import deploy_goggles3 as dg

SERIAL = '987654321ABCDEF'
G3 = (SERIAL, 'product:e3t_zv902 model:Android_NATIVE_on_E3T_zv902 device:e3t_zv902 transport_id:7',
      'e3t_zv902', '7')
INTEGRA = (SERIAL, 'product:e3t_zv900 model:Android_NATIVE_on_E3T_zv900 device:e3t_zv900 transport_id:8',
           'e3t_zv900', '8')


def real_adb(table, seen):
    """Adb._run stand-in that answers like adb does: `-s S` with two devices of serial S fails with
    'more than one device', `-t T` reaches exactly that transport."""
    def run(self, args, timeout=60, targeted=True):
        seen.append(list(args))
        if args[:1] == ['devices']:
            out = 'List of devices attached\n' + ''.join(f'{s} device {d}\n' for s, d, _p, _t in table)
            return dg.subprocess.CompletedProcess(args, 0, out, '')
        flag, key = args[0], args[1]
        rows = [r for r in table if (r[3] if flag == '-t' else r[0]) == key]
        if len(rows) != 1:
            return dg.subprocess.CompletedProcess(args, 1, '', "adb: error: more than one device/emulator")
        return dg.subprocess.CompletedProcess(args, 0, rows[0][2] + '\n', '')
    return run


@pytest.mark.parametrize('order', [[G3, INTEGRA], [INTEGRA, G3]], ids=['g3_first', 'integra_first'])
def test_adb_picks_goggles3_by_transport_when_serials_match(order, monkeypatch):
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    seen = []
    monkeypatch.setattr(dg.Adb, '_run', real_adb(order, seen))
    a = dg.Adb('adb')
    assert a.find_goggles() == SERIAL and a.transport == '7'
    assert a._target() == ['-t', '7']               # every later command (shell, push, exec-out) pinned


@pytest.mark.parametrize('order', [[G3, INTEGRA], [INTEGRA, G3]], ids=['g3_first', 'integra_first'])
def test_goggles_flag_with_the_bus_name_still_takes_only_zv902(order, monkeypatch):
    import fake_pnp
    import winpnp
    bus = fake_pnp.adb_mode(SERIAL, 'Goggles3-753XN9N702FSPF', 'G3') + \
        fake_pnp.adb_mode('5&1F10FE4B&0&1', 'e3t-5VPDKCA00399NQ', 'INT')
    monkeypatch.setenv('SHRAMKO_GOGGLES', 'Goggles3-753XN9N702FSPF')
    monkeypatch.setattr(dg, 'PNP_LIST', True)
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: bus)
    monkeypatch.setattr(dg.Adb, '_run', real_adb(order, []))
    a = dg.Adb('adb')
    assert a.find_goggles() == SERIAL and a.transport == '7'


def test_lone_integra_in_adb_mode_is_never_taken(monkeypatch):
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setattr(dg.Adb, '_run', real_adb([INTEGRA], []))
    a = dg.Adb('adb')
    assert a.find_goggles() is None and a.transport is None
