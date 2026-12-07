"""Lane fix-tmp-order, round 2 (adversary HOLD, review-24/fix-tmp-order-adversary.md): F1 beyond the adversary's
two cases, the F2 flag, F3 read while permissive, and m4-m7. Fake adb only, no device (device rule 2).

On 16bb41c (the head before round 2) every test here fails except the m4 pin, which records the safe outcome
of a case this round does not change (it passes there too)."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deadman
import deploy_goggles3 as dg
import notices
from test_fix_tmp_order import ADDR, LS, PROBE, Unit, fresh

STATE_READ = f'cat {dg.WD_STATE} 2>/dev/null'


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.delenv('SHRAMKO_RX_METRICS', raising=False)
    monkeypatch.setattr(dg, 'SESSION', fresh())
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(notices, 'UNINSTALL_DONE', 'UNINSTALL-DONE-TEXT')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


# -- F1: the uninstall kind removes its state file before its SELinux write ----------------------------------------

class UninstallActUnit(Unit):
    """Closed folder, --uninstall: the WD_CLOSED=uninstall watchdog, after the stop request, needs `act_polls` state
    reads to reach the line where it removes its state, log and script, then `gap_polls` more until its one SELinux
    write lands. WD_STOP is modelled as its shell text runs: it waits only while the state file reads 'acting', so
    with the state file gone it kills at once, before the write."""

    def __init__(self, act_polls, gap_polls, **kw):
        super().__init__(closed=True, vendor_files=True, **kw)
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
                self.watchdog = None                    # rm -f state, log, script: reads '' while permissive
            if self.polls >= self.act_polls + self.gap_polls:
                self.acting = False
                self._watchdog_acts()
                self.watchdog = None
        if cmd == dg.WD_STOP and self.acting:
            if self.watchdog == 'acting':               # WD_STOP's own wait: until its write, then the kill
                self.acting = False
                self._watchdog_acts()
            else:
                self.acting, self.killed, self.wd_restore = False, True, None
        return super().shell(cmd, check=check, timeout=timeout)


def test_f1_closed_uninstall_waits_for_the_devmem_word_not_for_the_state_file():
    adb = UninstallActUnit(act_polls=8, gap_polls=1)
    lines = []
    dg.uninstall(adb, log=lines.append)
    assert not adb.killed and adb._enforcing()
    assert 'UNINSTALL-DONE-TEXT' in lines and not any('RECOVERY' in ln for ln in lines)


def test_f1_closed_stop_leaves_a_watchdog_that_has_not_written_selinux_within_the_budget():
    """Past WD_FINISH_S with SELinux still permissive the PC does not end the watchdog: it is the only one that
    writes enforcing (rule A). The stop says RECOVERY, --uninstall fails with the watchdog left to finish."""
    adb = UninstallActUnit(act_polls=20, gap_polls=20)
    lines = []
    with pytest.raises(dg.UninstallFailed, match='left on the goggles'):
        dg.uninstall(adb, log=lines.append)
    assert not adb.killed
    assert dg.WD_STOP not in adb.calls[adb.calls.index(dg.WD_STOP_REQUEST):]
    assert any('RECOVERY' in ln for ln in lines)
    assert any('left running' in ln for ln in lines)


# -- F2: the flag behind the close handler's text ---------------------------------------------------------------

def test_f2_session_active_is_unguarded_only_between_the_selinux_write_and_the_watchdog():
    assert deadman.session_active({'selinux_wrote': True, 'wd_pending': True}) == deadman.UNGUARDED
    assert deadman.session_active({'selinux_wrote': True, 'wd_pending': False}) is True
    assert deadman.session_active({'selinux_wrote': False, 'wd_pending': True}) is False
    assert deadman.session_active({'receiver_started': True, 'selinux_wrote': True, 'wd_pending': True}) is True


def test_f2_close_in_the_pre_guard_window_says_permissive_until_power_off(monkeypatch):
    adb = Unit(closed=True)
    said = []
    dm = deadman.Deadman(lambda timeout: dg.request_stop(adb, timeout=timeout),
                         lambda: deadman.session_active(dg.SESSION), log=said.append, exit=lambda code: None)
    orig = dg.push_verified

    def push(adb_, name, remote, want, log=print):
        if name == 'natartos_watchdog.sh' and dg.SESSION['selinux_wrote']:
            dm.request('console close')
            raise SystemExit('the process ends')
        return orig(adb_, name, remote, want, log=log)
    monkeypatch.setattr(dg, 'push_verified', push)
    with pytest.raises(SystemExit):
        dg.deploy(adb, log=lambda s: None)
    text = '\n'.join(said)
    assert 'permissive until the goggles are switched off' in text and 'switch them off and on' in text


# -- F3: the closed uninstall lists /data/local/tmp while it still can ------------------------------------------

def test_f3_closed_uninstall_reads_its_tmp_files_while_permissive_and_says_what_it_did_not_check():
    adb = Unit(closed=True, vendor_files=True)
    lines = []
    dg.uninstall(adb, log=lines.append)
    c = adb.calls
    ls = [i for i, x in enumerate(c) if x.startswith('ls -d /vendor/natartos ')]
    assert ls and ls[0] < c.index(dg.WD_STOP_REQUEST)             # read before the stop, i.e. while permissive
    assert f'{dg.TMP}/natartos_watchdog.log' not in c[ls[0]]      # the watchdog's own files are not in that list
    text = '\n'.join(lines)
    assert "Not checked: the watchdog's own files" in text and 'UNINSTALL-DONE-TEXT' in lines


# -- m4: a closed unit probed while permissive (adversary r3 A2: the closed order now) ---------------------------

def test_m4_pin_closed_unit_found_permissive_ends_enforcing_without_recovery():
    """A pre-guard death without a power cycle: the probe's write passes (permissive), but the probe also reads
    SELinux permissive, so the closed order runs and adopts permissive (D3); the closed-kind watchdog does the stop.
    Enforcing, no RECOVERY, no 'did not finish', the PC wrote nothing to SELinux."""
    adb = Unit(closed=True)
    adb.mem[ADDR + 1] = 0x00
    lines = []
    dg.deploy(adb, log=lines.append)
    assert adb.calls.count(PROBE) >= 1 and dg.SESSION.get('closed_tmp')
    dg.stop_receiver(adb, log=lines.append)
    text = '\n'.join(lines)
    assert adb._enforcing() and adb.devmem_writes() == [] and adb.wd_writes == 1
    assert 'RECOVERY' not in text and 'reads enforcing' in text and 'did not finish the stop' not in text


# -- m5: the RECOVERY text of the pre-guard window -------------------------------------------------------------

def test_m5_failure_before_the_watchdog_starts_does_not_blame_a_watchdog():
    """Round 3 (item 2): the PC now sets SELinux back itself here; the text still names no watchdog."""
    adb = Unit(closed=True)
    adb.corrupt.add('natartos_watchdog.sh')
    lines, warns = [], []
    with pytest.raises(dg.PushMismatch):
        dg.deploy(adb, log=lines.append, warn=warns.append)
    text = '\n'.join(lines + warns)
    assert 'no watchdog ran in this session, so this PC sets it back' in text
    assert 'the watchdog on the goggles did not set it back' not in text


# -- m6: the watchdog acts on its own while the PC waits for the stock screen program ---------------------------

class OwnActUnit(Unit):
    """Closed folder: the PC's TERM to our dji_glasses makes the watchdog's own rule (the receiver ended) act at
    once: stock screen program, then enforcing. From then on the PC's shell sees no process of another domain."""

    def shell(self, cmd, check=False, timeout=60):
        out = super().shell(cmd, check=check, timeout=timeout)
        if re.fullmatch(r'kill 901', cmd) and self.watchdog == 'watching':
            self._watchdog_acts()
        return out


def test_m6_pc_gone_blind_mid_wait_gives_the_blind_verdict_not_a_false_recovery():
    adb = OwnActUnit(closed=True)
    dg.deploy(adb, log=lambda s: None)
    adb.ui.update(svc='running', loop=['800'], ours=['901'], stock=[])
    lines, warns = [], []
    dg.stop_receiver(adb, log=lines.append, warn=warns.append)
    text = '\n'.join(lines + warns)
    assert adb._enforcing()
    assert 'did not bring their own screen program back' not in text and 'RECOVERY' not in text
    assert dg.BLIND_UNKNOWN in text


# -- m7: tmp_mode_back reads a listing with a trailing \r ------------------------------------------------------

class CrlfUnit(Unit):
    def shell(self, cmd, check=False, timeout=60):
        out = super().shell(cmd, check=check, timeout=timeout)
        if cmd.startswith('chmod ') and cmd.endswith(LS) and isinstance(out, str):
            return out.replace('\n', ' \r\n')
        return out


def test_m7_mode_set_back_is_confirmed_from_a_crlf_listing():
    adb = CrlfUnit(closed=False, mode='771')
    lines = []
    dg.deploy(adb, log=lines.append)
    dg.stop_receiver(adb, log=lines.append)
    text = '\n'.join(lines)
    assert adb.mode == '771' and 'has its own mode 771 again' in text and 'could not be confirmed' not in text
