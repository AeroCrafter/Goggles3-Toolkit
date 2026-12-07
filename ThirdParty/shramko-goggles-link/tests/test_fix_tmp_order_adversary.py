"""Adversary review of lane fix-tmp-order (review-24/fix-tmp-order-adversary.md). Fake adb only, no device.

Each test names the finding it proves. On the branch at 16bb41c they FAIL: each is a hole, not a pin."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deadman
import deploy_goggles3 as dg
import notices
from test_fix_tmp_order import Unit, fresh

STATE_READ = f'cat {dg.WD_STATE} 2>/dev/null'


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.delenv('SHRAMKO_RX_METRICS', raising=False)
    monkeypatch.setattr(dg, 'SESSION', fresh())
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(notices, 'UNINSTALL_DONE', 'UNINSTALL-DONE-TEXT')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


# -- F1 (major): the PC kills a WD_CLOSED watchdog between its 'done' and its SELinux write ------------------------

class SlowActUnit(Unit):
    """Closed-folder goggles whose watchdog, after the PC's stop request, needs `act_polls` state reads (one
    per second of the PC's poll loop) to reach its 'done' line, then `gap_polls` more until its one SELinux
    write lands. With WD_CLOSED the script writes 'done' BEFORE restore_selinux (natartos_watchdog.sh act()),
    so 'done' no longer means "finished". Its own stop takes this long by design: up to 2 s for the bridge,
    restore_stock_ui up to 16 s (TERM, 5 s, KILL, start, 10 s). A WD_STOP (kill -9) that arrives while it
    is still acting kills it before the write: nobody sets SELinux back until the goggles are switched off."""

    def __init__(self, act_polls=6, gap_polls=1, **kw):
        super().__init__(closed=True, **kw)
        self.act_polls, self.gap_polls = act_polls, gap_polls
        self.acting, self.polls, self.killed = False, 0, False

    def shell(self, cmd, check=False, timeout=60):
        if cmd == dg.WD_STOP_REQUEST and self.watchdog == 'watching' and not self.shut():
            self.calls.append(cmd)
            self.wd_stop_requests += 1
            self.acting, self.watchdog, self.polls = True, 'acting', 0
            return ''
        if self.acting and cmd == STATE_READ:
            self.polls += 1
            if self.polls == self.act_polls:
                self.ui.update(loop=[], ours=[], svc='running', stock=['902'])
                self.watchdog = 'done'                  # WD_CLOSED: written before restore_selinux
            if self.polls >= self.act_polls + self.gap_polls:
                self.acting = False
                self._watchdog_acts()                   # its one SELinux write lands (enforcing again)
        if cmd == dg.WD_STOP and self.acting:
            self.acting, self.killed, self.wd_restore = False, True, None   # kill -9 before the write
        return super().shell(cmd, check=check, timeout=timeout)


@pytest.mark.parametrize('act_polls', [6, 8])
def test_f1_closed_stop_never_kills_the_watchdog_before_its_selinux_write(act_polls):
    adb = SlowActUnit(act_polls=act_polls)
    dg.deploy(adb, log=lambda s: None)
    lines, warns = [], []
    dg.stop_receiver(adb, log=lines.append, warn=warns.append)
    text = '\n'.join(lines)
    # 1.5.0 waits up to WD_FINISH_S (30 s) for a 'done' that comes after the SELinux write; the closed path
    # breaks on 'done' (or '') after WD_REACT_S (5) polls and WD_STOP waits only while the state says 'acting'
    assert not adb.killed, 'WD_STOP killed the watchdog after its "done" and before its SELinux write'
    assert adb._enforcing(), 'SELinux left permissive until power-off by the PC\'s own kill'
    assert 'RECOVERY' not in text and not warns


def test_f1_control_a_watchdog_that_finishes_within_5_s_ends_clean():
    """Positive control of the model above (passes on the branch): the same unit, a 3-s act."""
    adb = SlowActUnit(act_polls=3)
    dg.deploy(adb, log=lambda s: None)
    lines = []
    assert dg.stop_receiver(adb, log=lines.append) == 'finished'
    assert not adb.killed and adb._enforcing() and 'SELinux reads enforcing' in '\n'.join(lines)


# -- F2 (minor): the close handler promises a return to stock in the pre-guard window -------------------------------

def test_f2_close_in_the_pre_guard_window_does_not_claim_the_goggles_return_by_themselves(monkeypatch):
    """Closed folder: selinux_wrote is True from just before the SELinux write, so deadman.session_active() is
    True while no watchdog runs yet (permissive_first, SESSION['wd_pending']). A console close there sends the
    stop request to nobody and logs that the goggles return to their own state; they stay permissive until
    they are switched off."""
    adb = Unit(closed=True)
    said = []
    dm = deadman.Deadman(lambda timeout: dg.request_stop(adb, timeout=timeout),
                         lambda: deadman.session_active(dg.SESSION), log=said.append, exit=lambda code: None)
    orig = dg.push_verified

    def push(adb_, name, remote, want, log=print):
        if name == 'natartos_watchdog.sh' and dg.SESSION['selinux_wrote']:
            dm.request('console close')            # the window closed while the watchdog file is on its way
            raise SystemExit('the process ends')
        return orig(adb_, name, remote, want, log=log)
    monkeypatch.setattr(dg, 'push_verified', push)
    with pytest.raises(SystemExit):
        dg.deploy(adb, log=lambda s: None)
    assert adb.wd_starts == 0                                 # the window: no watchdog
    # round 3 (item 2): a process that still reaches deploy's unwind has the PC set SELinux back (no watchdog of
    # this session ran); the close handler's text below is for a process that ends before it
    assert adb._enforcing() and len(adb.devmem_writes()) == 2
    text = '\n'.join(said)
    assert 'return to their own state' not in text, text


# -- F3 (minor): closed-folder --uninstall says "removed" for /data/local/tmp it could only list blind --------------

class LeftoverUnit(Unit):
    """Closed folder, --uninstall: one of our files in /data/local/tmp outlives the PC's `rm -f` (a directory, a
    busy file). `ls -d` sees it only while SELinux is permissive; under enforcing the stat is refused and
    `2>/dev/null` hides that, exactly like the push refusal of #85."""

    LEFT = '/data/local/tmp/fb_shared'

    def shell(self, cmd, check=False, timeout=60):
        if cmd.startswith('ls -d /vendor/natartos '):
            self.calls.append(cmd)
            out = '/vendor/natartos\n' if self.vendor_files else ''
            return out + ('' if self.shut() else self.LEFT + '\n')
        return super().shell(cmd, check=check, timeout=timeout)


def test_f3_closed_uninstall_does_not_report_done_without_reading_data_local_tmp():
    adb = LeftoverUnit(closed=True, vendor_files=True)
    lines = []
    try:
        dg.uninstall(adb, log=lines.append)
    except dg.UninstallFailed:
        return                                     # the leftover was seen: that is the wanted answer
    assert 'UNINSTALL-DONE-TEXT' not in lines, ('"removed" claimed for /data/local/tmp although its only check '
                                                'ran under enforcing, where that folder cannot be listed')
