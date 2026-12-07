"""Round-5 review (t1-d), lead's rules. A: one restorer: in a session that started a watchdog the PC never
writes the enforcing byte; every way out asks the watchdog and then only reads. B: 'blocked' (a SELinux
write that did not read back) is remembered on the goggles in the watchdog's state file; every session
start reads it before anything clears it. Fake adb only."""
import pytest

import deploy_goggles3 as dg
import notices
from test_deploy_guard import KNOWN_ADDR, W0, W1, armed


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT')
    monkeypatch.setattr(notices, 'UNINSTALL_DONE', 'UNINSTALL-DONE-TEXT')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def streaming(stuck=False):
    """After deploy: this session wrote permissive, its watchdog watches and holds the restore file."""
    dg.SESSION.update(selinux_addr=KNOWN_ADDR, selinux_wrote=True, receiver_started=True)
    adb = armed()
    adb.mem[KNOWN_ADDR + 1] = 0
    adb.watchdog = 'watching'
    adb.wd_restore = f'0x{KNOWN_ADDR:X} 0x{KNOWN_ADDR + 1:X} 0x01000000'
    if stuck:
        adb.stuck.add(KNOWN_ADDR + 1)
    return adb


def new_session():
    dg.SESSION.update(selinux_addr=None, selinux_wrote=False, blocked=False, receiver_started=False)


# -- rule A ----------------------------------------------------------------------------------------

def test_watchdog_acted_on_its_own_timer_and_did_not_read_back_quit_writes_nothing():
    adb = streaming(stuck=True)
    adb._watchdog_acts()                        # the PC slept past STALL; the watchdog acted, 'blocked'
    lines = []
    dg.stop_receiver(adb, log=lines.append)
    assert adb.calls.count(W1) == 0 and adb.wd_writes == 1
    assert dg.SESSION['blocked'] and any('RECOVERY' in ln for ln in lines)


def test_watchdog_that_never_acts_quit_writes_nothing_and_says_recovery():
    adb = streaming()
    adb.wd_stuck = True                         # alive but never finishes, then ended by the PC
    lines = []
    dg.stop_receiver(adb, log=lines.append)
    assert adb.devmem_writes() == [] and not adb._enforcing()
    assert dg.SESSION['blocked'] and any('RECOVERY' in ln for ln in lines)


def test_watchdog_gone_before_the_quit_writes_nothing():
    adb = streaming()
    adb.watchdog, adb.wd_restore = None, None   # killed / never started: no state file
    lines = []
    dg.stop_receiver(adb, log=lines.append)
    assert adb.devmem_writes() == [] and any('RECOVERY' in ln for ln in lines)


# -- rule B ----------------------------------------------------------------------------------------

def test_blocked_and_still_permissive_deploy_guard_writes_nothing():
    adb = armed()
    adb.mem[KNOWN_ADDR + 1] = 0                 # not restarted since the mismatch
    adb.watchdog = 'blocked'
    with pytest.raises(dg.SelinuxWriteMismatch):
        dg.take_guard(adb, 'x' * 64)
    assert adb.devmem_writes() == [] and adb.wd_starts == 0 and adb.watchdog == 'blocked'


def test_blocked_and_still_permissive_uninstall_writes_nothing():
    adb = armed()
    adb.mem[KNOWN_ADDR + 1] = 0
    adb.watchdog = 'blocked'
    with pytest.raises(dg.SelinuxWriteMismatch):
        dg.uninstall(adb, log=lambda s: None)
    assert adb.devmem_writes() == [] and adb.wd_starts == 0 and dg.SESSION['blocked']


def test_blocked_but_restarted_since_goes_on():
    adb = armed()                               # enforcing again: the goggles were powered off and on
    adb.watchdog = 'blocked'
    lines = []
    dg.uninstall(adb, log=lines.append)
    assert adb.calls.count(W0) == 1 and adb._enforcing() and 'UNINSTALL-DONE-TEXT' in lines


def test_pc_permissive_mismatch_writes_blocked_once_and_it_outlives_the_stop():
    adb = armed()
    adb.stuck.add(KNOWN_ADDR + 1)               # the PC's permissive write does not read back
    with pytest.raises(dg.SelinuxWriteMismatch):
        dg.uninstall(adb, log=lambda s: None)
    assert adb.calls.count(W0) == 1 and adb.calls.count(W1) == 0
    assert adb.calls.count('echo blocked > ' + dg.WD_STATE) == 1 and adb.watchdog == 'blocked'


def test_watchdog_mismatch_is_remembered_and_the_next_session_writes_nothing():
    adb = streaming(stuck=True)
    adb._watchdog_acts()                        # its own timer; its write does not read back
    dg.stop_receiver(adb, log=lambda s: None)
    assert adb.watchdog == 'blocked'
    new_session()                               # a new run of the program, goggles not restarted
    with pytest.raises(dg.SelinuxWriteMismatch):
        dg.uninstall(adb, log=lambda s: None)
    assert adb.devmem_writes() == [] and adb.wd_writes == 1
