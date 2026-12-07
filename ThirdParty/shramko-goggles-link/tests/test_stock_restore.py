"""train-1-fix D3, D4, D5: the end of a run leaves the stock state (enforcing, stock dji_glasses,
no pid file) also when the run began from a state a killed run left. Fake adb only."""
import pytest

import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb
from test_deploy_guard import (KNOWN_ADDR, KNOWN_FW, W0, W1, armed, dump_with, launcher, mem_at,
                               run_uninstall, uninstall_adb)

PERMISSIVE = [0x00, 0x00, 0x00, 0x01]
PID = '/data/local/tmp/natartos_inject.pid'
# what G8 left (train-1-fix 01-state-before.txt): the inject loop 26511 runs dji_glasses 27002 with our
# loader mapped, the init service is stopped, the pid file is there
G8_UI = {'svc': 'stopped', 'loop': ['26511'], 'ours': ['27002'], 'stock': []}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def left_permissive(ui=None, known=True):
    """uninstall_adb in the state a killed run leaves: SELinux permissive (byte 0 at the address)."""
    adb = uninstall_adb()
    if ui is not None:
        adb.ui = dict(ui)
    if known:
        adb.props['ro.build.version.incremental'] = KNOWN_FW
    adb.mem.update(mem_at(KNOWN_ADDR, PERMISSIVE))
    adb.selinux_addr = KNOWN_ADDR
    adb.files[PID] = 'pid'
    return adb


# -- D3 ---------------------------------------------------------------------------------------
def with_watchdog(adb):
    """As take_guard + permissive_guarded leave it: this session's watchdog watches with the restore file."""
    adb.watchdog = 'watching'
    dg.write_restore(adb)


def test_started_permissive_quit_restores_enforcing():
    adb = left_permissive()
    assert dg.selinux_permissive(adb, wait_s=0.1, log=lambda s: None)
    with_watchdog(adb)
    lines, said = [], []
    dg.stop_receiver(adb, log=lines.append, warn=said.append)
    assert adb.devmem_writes() == [] and adb.calls.count(W1) == 0     # the watchdog's write, not the PC's
    assert adb.wd_writes == 1 and adb._enforcing()
    assert said == [] and 'reads enforcing; nothing written' in '\n'.join(lines)


def test_started_permissive_unknown_address_prints_recovery_on_console():
    adb = left_permissive(known=False)
    adb.dump = dump_with([])                          # the search finds nothing: not restorable
    assert dg.selinux_permissive(adb, wait_s=0.1, log=lambda s: None)
    said = []
    dg.stop_receiver(adb, log=lambda s: None, warn=said.append)
    assert adb.devmem_writes() == [] and not adb._enforcing()
    assert any('RECOVERY-TEXT' in s for s in said)


def test_started_permissive_wrong_bytes_never_written():
    adb = left_permissive()
    adb.mem.update(mem_at(KNOWN_ADDR, [0x00, 0x00, 0x07, 0x01]))
    adb.selinux_addr = None                           # getenforce: permissive by the cache, bytes odd
    adb.handlers.insert(0, (r'^getenforce', lambda m: 'Permissive\n0\n'))
    assert dg.selinux_permissive(adb, wait_s=0.1, log=lambda s: None)
    said = []
    dg.stop_receiver(adb, log=lambda s: None, warn=said.append)
    assert adb.devmem_writes() == [] and any('RECOVERY-TEXT' in s for s in said)


def test_started_permissive_uninstall_ends_enforcing(monkeypatch):
    adb = left_permissive(ui=G8_UI)
    monkeypatch.setattr(notices, 'UNINSTALL_DONE', 'UNINSTALL-DONE-TEXT')
    lines = []
    dg.uninstall(adb, log=lines.append)
    assert adb.devmem_writes() == [] and adb.wd_writes == 1 and adb._enforcing()     # the watchdog, after ro
    assert adb.calls.index(dg.WD_STOP_REQUEST) > adb.calls.index('mount -o remount,ro /vendor')


def test_launcher_quit_from_permissive_start_restores(monkeypatch):
    adb = armed()
    adb.mem.update(mem_at(KNOWN_ADDR, PERMISSIVE))
    code = launcher(monkeypatch, adb, lambda args, log=print: None)
    assert code == 0 and adb.devmem_writes() == [] and adb.wd_writes == 1 and adb._enforcing()
    assert W0 not in adb.calls


def permissive_dump(off):
    """4 MB of kernel data with one selinux_state record in the permissive shape (enforcing byte 0)."""
    blob = bytearray(dump_with([off]))
    blob[off + 1] = 0
    return bytes(blob)


def test_started_permissive_unknown_firmware_found_by_permissive_shape():
    # live 2026-12-01: this Goggles 3 has no NN.NN.NNNN version property (ro.dji.build.version is
    # 10.00.62.24), so the address comes from the search, which looked only for enforcing=1
    off = 0x6648
    addr = 0x80000 + off
    adb = left_permissive(known=False)
    adb.mem = mem_at(addr, PERMISSIVE)
    adb.selinux_addr = addr
    adb.dump = permissive_dump(off)
    assert dg.selinux_permissive(adb, wait_s=0.1, log=lambda s: None)
    assert dg.SESSION['selinux_addr'] == addr and not dg.SESSION['unrestorable']
    with_watchdog(adb)
    assert adb.wd_restore == f'0x{addr:X} 0x{addr + 1:X} 0x01000000'
    dg.stop_receiver(adb, log=lambda s: None)
    assert adb.devmem_writes() == [] and adb.wd_writes == 1 and adb._enforcing()


def test_deploy_over_an_earlier_receiver_stops_it_before_remount_rw():
    from test_deploy_guard import call_deploy
    adb = armed()
    adb.ui = dict(G8_UI)
    err, _lines = call_deploy(adb)
    assert err is None, err
    c = adb.calls
    assert c.index('kill 27002') < c.index('start dji_glasses') < c.index('mount -o remount,rw /vendor')


# -- D4, D5 -----------------------------------------------------------------------------------
def test_uninstall_brings_stock_dji_glasses_back_before_rm_and_drops_pid(monkeypatch):
    adb = left_permissive(ui=G8_UI)
    err, lines = run_uninstall(adb, monkeypatch, permissive=lambda adb, log=print: True)
    assert err is None, err
    c = adb.calls
    i_loop = c.index(f'kill -9 26511 2>/dev/null; rm -f {PID}')
    i_ui = c.index('kill 27002')
    i_start = c.index('start dji_glasses')
    assert i_loop < i_ui < i_start < c.index('mount -o remount,rw /vendor') < c.index('rm -rf /vendor/natartos')
    assert adb.ui['ours'] == [] and adb.ui['loop'] == [] and adb.ui['svc'] == 'running'
    assert PID not in adb.files                       # D5
    assert 'own dji_glasses again' in '\n'.join(lines)


def test_quit_also_brings_stock_back():
    adb = left_permissive(ui=G8_UI)
    lines = []
    dg.stop_receiver(adb, log=lines.append)
    assert adb.ui['svc'] == 'running' and adb.ui['ours'] == [] and PID not in adb.files


def test_stubborn_dji_glasses_gets_kill_9():
    adb = left_permissive(ui=dict(G8_UI, stubborn=True))
    assert dg.restore_stock_ui(adb, log=lambda s: None)
    assert 'kill -9 27002' in adb.calls and adb.ui['svc'] == 'running'


def test_stock_not_back_prints_recovery_and_uninstall_still_removes(monkeypatch):
    adb = left_permissive(ui=dict(G8_UI, no_start=True))
    said = []
    assert not dg.restore_stock_ui(adb, log=lambda s: None, warn=said.append)
    assert any('RECOVERY-TEXT' in s for s in said)
    adb = left_permissive(ui=dict(G8_UI, no_start=True))
    err, lines = run_uninstall(adb, monkeypatch, permissive=lambda adb, log=print: True)
    assert err is None and 'rm -rf /vendor/natartos' in adb.calls
    assert any('RECOVERY-TEXT' in s for s in lines)


def test_stock_already_running_kills_nothing():
    adb = FakeAdb(props={'ro.product.device': 'e3t_zv902'})
    assert dg.restore_stock_ui(adb, log=lambda s: None)
    assert not any(c.startswith(('kill', 'start')) for c in adb.calls)
