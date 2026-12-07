"""Adversary review round 2 of lane fix-tmp-order (review-24/fix-tmp-order-adversary-r2.md). Fake adb only, no
device (device rule 2).

F1 from the other sender: the NEXT session's take_guard (stop_by_watchdog, then WD_STOP before the probe) meets
the WD_CLOSED watchdog of a session whose PC went away, while it is in the middle of its act.
- deploy kind: its state file keeps 'acting' through the SELinux write (round 2), so take_guard waits and WD_STOP
  (it waits while the state reads 'acting') cannot kill it before the write. Positive check.
- uninstall kind: it removes its state file before the write, so WD_STOP does not wait. This is the open case the
  lane Status documents; the pin records its outcome: the kill leaves the goggles permissive, the probe then
  reads the folder, the 1.5.0 order adopts permissive (D3) and this session's own watchdog sets enforcing back.
  The PC writes nothing to SELinux and no RECOVERY is needed."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg
import notices
from test_fix_tmp_order import ADDR, PROBE, Unit, fresh, needs_sh
from watchdog_harness import Goggles as HGoggles, drop_client_at

STATE_READ = f'cat {dg.WD_STATE} 2>/dev/null'
WD_STOP_WAIT = 30           # the `while [ $i -lt 30 ] && state = acting` of dg.WD_STOP


@pytest.fixture(scope='module')
def held(tmp_path_factory):
    """What the REAL natartos_watchdog.sh (WD_CLOSED=deploy) leaves in its state file at its SELinux write, from
    the shell harness: the model below uses it, so this test fails on a script that writes 'done' before it."""
    g = HGoggles(tmp_path_factory.mktemp('held'))
    g.hook(drop_client_at(2))
    r = g.run(WD_CLOSED='deploy')
    assert r.returncode == 0, r.stderr
    return g.read('sim/state_at_enforcing').strip()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.delenv('SHRAMKO_RX_METRICS', raising=False)
    monkeypatch.setattr(dg, 'SESSION', fresh())
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


class LeftByDeadPc(Unit):
    """Closed-folder goggles left permissive by a session whose PC went away; that session's WD_CLOSED=`kind`
    watchdog still watches with its restore file. On the stop request it acts for `act_polls` state reads (one per
    second of the PC's poll), then its one SELinux write lands. kind 'deploy': the state reads 'acting' until the
    write (after it the folder is closed: reads refused). kind 'uninstall': the state file is removed `gap_polls`
    reads before the write. WD_STOP as its shell text runs: while the state reads 'acting' and the watchdog lives
    it waits up to 30 s, then kill -9."""

    def __init__(self, kind, act_polls, gap_polls=1, held='acting'):
        super().__init__(closed=True)
        self.held = held                                        # deploy kind: the state from the gap to the write
        self.mem[ADDR + 1] = 0x00                               # permissive, written by the earlier session
        self.watchdog = 'watching'
        self.wd_restore = f'{dg._hex(ADDR)} {dg._hex(ADDR + 1)} {dg._hex(dg.SELINUX_PERMISSIVE, 8)}'
        self.kind, self.act_polls, self.gap_polls = kind, act_polls, gap_polls
        self.prev, self.acting, self.polls, self.killed = True, False, 0, False

    def _write(self):
        self.acting = self.prev = False
        self._watchdog_acts()                                   # its one SELinux write: enforcing again
        self.watchdog = 'acting' if self.kind == 'deploy' else None   # the file it leaves (refused from now on)

    def shell(self, cmd, check=False, timeout=60):
        if self.prev and cmd == dg.WD_STOP_REQUEST and self.watchdog == 'watching' and not self.shut():
            self.calls.append(cmd)
            self.wd_stop_requests += 1
            self.acting, self.watchdog, self.polls = True, 'acting', 0
            return ''
        if self.acting and cmd == STATE_READ:
            self.polls += 1
            if self.polls == self.act_polls - self.gap_polls:
                # uninstall: rm -f state, log, script before restore_selinux; deploy: what the script holds there
                self.watchdog = None if self.kind == 'uninstall' else self.held
            if self.polls >= self.act_polls:
                self._write()
        if cmd == dg.WD_STOP and self.acting:
            if self.watchdog == 'acting' and self.act_polls - self.polls <= WD_STOP_WAIT:
                self._write()                                   # WD_STOP's own wait covers the rest of the act
            else:
                self.acting = self.prev = False                 # kill -9 before the write
                self.killed, self.wd_restore, self.watchdog = True, None, None
        return super().shell(cmd, check=check, timeout=timeout)


def want_sha():
    return dg.verify_dist(['natartos_watchdog.sh'])['natartos_watchdog.sh']


@needs_sh
@pytest.mark.parametrize('act_polls', [6, 20, 45])
def test_f1_next_take_guard_never_kills_a_closed_deploy_watchdog_before_its_write(act_polls, held):
    """45: longer than stop_by_watchdog's 30 polls; WD_STOP's own 30-s wait on 'acting' still covers it."""
    adb = LeftByDeadPc('deploy', act_polls, held=held)
    assert dg.take_guard(adb, want_sha(), log=lambda s: None) == 'selinux_first'
    assert not adb.killed and adb._enforcing() and adb.wd_writes == 1
    assert adb.devmem_writes() == []                            # rule A: the PC wrote nothing


def test_open_case_pin_next_take_guard_kills_an_uninstall_watchdog_in_its_gap_and_the_session_restores():
    """The lane's documented open case (Status, round 2, F1): accepted as minor only while this outcome holds."""
    adb = LeftByDeadPc('uninstall', act_polls=8, gap_polls=1)
    lines = []
    dg.deploy(adb, log=lines.append)
    assert adb.killed and not adb._enforcing()                  # the race: killed in the gap, still permissive
    # adversary r3 A2 (fix-1): the probe reads SELinux permissive here, so the closed order adopts it (D3)
    assert adb.calls.count(PROBE) >= 1 and dg.SESSION['closed_tmp'] and dg.SESSION['selinux_wrote']
    dg.stop_receiver(adb, log=lines.append)
    text = '\n'.join(lines)
    assert adb._enforcing() and adb.devmem_writes() == [] and adb.wd_writes == 1
    assert 'RECOVERY' not in text
