"""Round-4 review (t1-d): once the watchdog did the stop, the PC never writes the SELinux byte in that stop
(one writer; rule 4 of 00-common.md: a read-back mismatch never triggers another write). Fake adb only."""
import pytest

import deploy_goggles3 as dg
import notices
from test_deploy_guard import KNOWN_ADDR, W1, armed


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT')
    monkeypatch.setattr(notices, 'UNINSTALL_DONE', 'UNINSTALL-DONE-TEXT')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def enforcing_write_sticks_not(adb):
    """After the removal's sync the enforcing byte write no longer reads back (watchdog's or PC's)."""
    orig = adb.shell

    def shell(cmd, check=False, timeout=60):
        if cmd == 'sync':
            adb.stuck.add(KNOWN_ADDR + 1)
        return orig(cmd, check=check, timeout=timeout)
    adb.shell = shell


def test_after_the_watchdog_write_did_not_read_back_the_pc_writes_nothing():
    adb = armed()
    enforcing_write_sticks_not(adb)
    lines = []
    with pytest.raises(dg.UninstallFailed):
        dg.uninstall(adb, log=lines.append)
    assert getattr(adb, 'wd_writes', 0) == 1                # the watchdog's one write, it did not take
    assert adb.calls.count(W1) == 0                         # no second writer
    assert dg.SESSION['blocked'] and any('RECOVERY' in ln for ln in lines)


def test_uninstall_failed_text_after_the_watchdog_write_did_not_take_claims_no_watchdog():
    adb = armed()
    enforcing_write_sticks_not(adb)
    lines = []
    with pytest.raises(dg.UninstallFailed):
        dg.uninstall(adb, log=lines.append)
    assert not any('left to finish it' in ln for ln in lines) and any('RECOVERY' in ln for ln in lines)


def test_uninstall_failed_text_when_the_pc_ended_a_stuck_watchdog_and_its_restore_failed():
    """The watchdog does not finish (ended by stop_watchdog), then the PC's own restore hits an adb error."""
    adb = armed()
    adb.wd_stuck = True
    orig = adb.shell
    state = {'ended': False, 'failed': False}

    def shell(cmd, check=False, timeout=60):
        if 'echo watchdog_stopped' in cmd and 'sync' in adb.calls:
            state['ended'] = True
        elif state['ended'] and not state['failed'] and cmd.startswith('busybox devmem'):
            state['failed'] = True
            raise RuntimeError('adb timeout')
        return orig(cmd, check=check, timeout=timeout)
    adb.shell = shell
    lines = []
    with pytest.raises(dg.UninstallFailed):
        dg.uninstall(adb, log=lines.append)
    assert state['failed'] and adb.watchdog is None and not adb._enforcing()
    assert not any('left to finish it' in ln for ln in lines) and any('RECOVERY' in ln for ln in lines)


def test_after_the_watchdog_restored_the_pc_reads_enforcing_and_writes_nothing():
    adb = armed()
    lines = []
    dg.uninstall(adb, log=lines.append)
    assert getattr(adb, 'wd_writes', 0) == 1 and adb.calls.count(W1) == 0 and adb._enforcing()
    assert not dg.SESSION['blocked'] and not any('RECOVERY' in ln for ln in lines)
