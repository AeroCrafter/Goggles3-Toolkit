"""Round-3 review (t1-d): --uninstall must not remove the watchdog's files when the receiver stop did not
finish. Removing its pid file makes a living watchdog exit without acting (natartos_watchdog.sh), so the
goggles would stay permissive with nobody owing the restore. Fake adb only."""
import pytest

import deploy_goggles3 as dg
import notices
from test_deploy_guard import TMP_RM_WD, armed


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT')
    monkeypatch.setattr(notices, 'UNINSTALL_DONE', 'UNINSTALL-DONE-TEXT')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def fail_once_after_removal(adb, prefix, exc):
    """One adb command of stop_receiver fails once (after the removal's sync, while permissive is owed)."""
    state = {'armed': True}
    orig = adb.shell

    def shell(cmd, check=False, timeout=60):
        if state['armed'] and dg.SESSION['selinux_wrote'] and 'sync' in adb.calls and cmd.startswith(prefix):
            state['armed'] = False
            adb.calls.append(cmd)
            raise exc
        return orig(cmd, check=check, timeout=timeout)
    adb.shell = shell


@pytest.mark.parametrize('prefix,exc', [
    ('cat /data/local/tmp/natartos_watchdog.state', RuntimeError('adb timeout')),
    ('getprop ro.product.device', RuntimeError('adb: device offline')),
    ('getprop ro.product.device', dg.VendorRefused('empty getprop')),
])
def test_unfinished_stop_leaves_the_watchdog_and_its_restore(prefix, exc):
    adb = armed()
    fail_once_after_removal(adb, prefix, exc)
    lines = []
    with pytest.raises(dg.UninstallFailed):
        dg.uninstall(adb, log=lines.append)
    assert TMP_RM_WD not in adb.calls
    assert adb._enforcing() or (adb.watchdog == 'watching' and adb.wd_restore)
    assert not any('UNINSTALL-DONE' in ln for ln in lines)
    assert any('RECOVERY-TEXT' in ln for ln in lines)


def test_finished_stop_still_removes_the_watchdog_files():
    adb = armed()
    lines = []
    dg.uninstall(adb, log=lines.append)
    assert TMP_RM_WD in adb.calls and adb.watchdog is None and adb._enforcing()
    assert any('UNINSTALL-DONE' in ln for ln in lines) and not any('RECOVERY' in ln for ln in lines)
