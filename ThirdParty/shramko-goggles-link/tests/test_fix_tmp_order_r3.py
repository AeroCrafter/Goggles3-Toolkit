"""Lane fix-tmp-order round 3 (lead 25, live report r151 part 2, 04.12.2026): the live blockers.

C12 (F-statable): after an --uninstall in the same power cycle `ls -ld /data/local/tmp` passed under enforcing while
writes there stayed refused; 1.5.1 took the 1.5.0 order, its watchdog could not be placed (the push landed, the mv
did not), it went permissive anyway and left the goggles permissive (RECOVERY). C11 (F-acting): the closed-path
watchdog leaves 'acting' in its state file and exits; that unit's root shell reads it under enforcing, so the next
run waited 30 s and said "did not finish the stop". Fake adb only (no device, no launcher)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb
from test_fix_tmp_order import ADDR, PROBE, TMP, WD_PROC, Unit, fresh

STATE_READ = f'cat {dg.WD_STATE} 2>/dev/null'
START = 'setsid sh /data/local/tmp/natartos_watchdog.sh'
BYTE = f'0x{ADDR + 1:X}'


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.delenv('SHRAMKO_RX_METRICS', raising=False)
    monkeypatch.setattr(dg, 'SESSION', fresh())
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(notices, 'UNINSTALL_DONE', 'UNINSTALL-DONE-TEXT')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


class Cached(Unit):
    """Closed-folder goggles as live C10-C12 (fw 01.00.1400, stock label): from a power-on the root shell can
    neither stat nor write /data/local/tmp under enforcing. After a permissive period of the same power cycle
    (any session of ours) the stat and the reads pass under enforcing (ls -ld, cat of our state file, sha256sum)
    and a push of a new file lands, while every other write there (touch, mv, rm, echo >, the watchdog start)
    stays refused (C12: `natartos_watchdog.sh.tmp` was left, the watchdog never ran). The watchdog acts as the
    real script: WD_CLOSED=deploy leaves 'acting' in its state file and exits; WD_CLOSED=uninstall removes its
    state file and its script. WD_PROC answers from the process model (wd_proc)."""

    def __init__(self, **kw):
        super().__init__(closed=True, **kw)
        self.was_permissive, self.wd_proc = False, False

    def stat_shut(self):
        return self.shut() and not self.was_permissive

    def shell(self, cmd, check=False, timeout=60):
        if not self._enforcing():
            self.was_permissive = True
        if WD_PROC is not None and cmd == WD_PROC:
            self.calls.append(cmd)
            return ('wd=4242\n' if self.wd_proc else '') + 'wd_check=done\n'
        if self.shut() and self.was_permissive and (cmd == STATE_READ or cmd.startswith(f'sha256sum {TMP}/')):
            return FakeAdb.shell(self, cmd, check=check, timeout=timeout)     # reads pass after a permissive period
        before = self.watchdog
        out = super().shell(cmd, check=check, timeout=timeout)
        if cmd == dg.WD_STOP:
            self.wd_proc = False
            if before == 'acting':
                self.watchdog = 'acting'            # WD_STOP leaves the state file
        if START in cmd and self.watchdog == 'watching':
            self.wd_proc = True
        if not self._enforcing():
            self.was_permissive = True
        return out

    def push(self, local, remote):
        if self.shut() and self.was_permissive:
            FakeAdb.push(self, local, remote)       # a new file lands (C12)
            return
        super().push(local, remote)

    def _watchdog_acts(self):
        super()._watchdog_acts()
        self.wd_proc = False
        if self.watchdog == 'done' and 'WD_CLOSED=deploy' in self.wd_env:
            self.watchdog = 'acting'
        elif self.watchdog == 'done' and 'WD_CLOSED=uninstall' in self.wd_env:
            self.watchdog = None
            self.files.pop(dg.WD_REMOTE, None)


def run(adb, kind):
    """One run of the program on the same goggles (a new process: SESSION fresh). Returns its text."""
    dg.SESSION.clear()
    dg.SESSION.update(fresh())
    lines = []
    if kind == 'deploy':
        dg.deploy(adb, log=lines.append, warn=lines.append)
        dg.stop_receiver(adb, log=lines.append, warn=lines.append)
    else:
        dg.uninstall(adb, log=lines.append)
    return '\n'.join(lines)


def assert_clean_end(adb, text):
    assert adb._enforcing(), text
    assert '(ro,' in adb.mount_state, adb.mount_state
    assert 'RECOVERY' not in text, text
    assert 'did not finish the stop' not in text, text                  # F-acting
    assert 'safety watchdog on the goggles did not start' not in text, text


# -- item 4: sequences in one power cycle -----------------------------------------------------------------------

@pytest.mark.parametrize('make, kinds', [
    (lambda: Cached(), ['deploy', 'deploy']),                                   # fresh boot closed: session, session
    (lambda: Cached(vendor_files=True), ['deploy', 'uninstall', 'deploy']),     # C10-C12
    (lambda: Cached(vendor_files=True), ['uninstall', 'uninstall']),
    (lambda: Unit(closed=False), ['deploy', 'deploy']),                         # open folder (old bench label)
], ids=['closed-session-session', 'closed-session-uninstall-session', 'closed-uninstall-uninstall',
        'open-session-session'])
def test_sequences_in_one_power_cycle_end_enforcing_with_vendor_ro(make, kinds):
    adb = make()
    for n, kind in enumerate(kinds):
        text = run(adb, kind)
        assert_clean_end(adb, text)
        if isinstance(adb, Cached):
            # every run on these goggles takes the closed order: the probe's write decides, not the stat
            assert dg.SESSION['closed_tmp'], (n, kind, text)
            assert adb.wd_env.startswith(f'WD_CLOSED={kind} '), (n, adb.wd_env)
        else:
            assert not dg.SESSION['closed_tmp'] and adb.wd_env == ''


def test_c12_after_an_uninstall_the_stat_passes_but_the_probe_sees_the_refused_write():
    adb = Cached(vendor_files=True)
    run(adb, 'deploy')
    run(adb, 'uninstall')
    assert adb._enforcing() and not adb.stat_shut()                    # ls -ld passes now (C11)
    dg.SESSION.clear()
    dg.SESSION.update(fresh())
    assert dg.tmp_probe(adb) == (True, '771')


# -- item 2: never permissive without a running watchdog that sets it back ----------------------------------------

class NoStartWhileEnforcing(Unit):
    """Open folder by the probe, but the watchdog cannot be started while SELinux is enforcing (a refusal the
    probe did not try); while permissive it starts."""

    def shell(self, cmd, check=False, timeout=60):
        if START in cmd and self._enforcing():
            self.calls.append(cmd)
            self.wd_starts += 1
            return ''
        return super().shell(cmd, check=check, timeout=timeout)


@pytest.mark.parametrize('kind', ['deploy', 'uninstall'])
def test_watchdog_not_started_under_enforcing_switches_to_the_closed_order(kind):
    adb = NoStartWhileEnforcing(closed=False, vendor_files=(kind == 'uninstall'))
    text = run(adb, kind)
    assert_clean_end(adb, text)
    assert 'could not be started while SELinux is enforcing' in text
    c = adb.calls
    first_start = next(i for i, x in enumerate(c) if START in x)
    assert first_start < c.index(f'busybox devmem {BYTE} 8 0x00')         # no SELinux write before it failed
    assert adb.devmem_writes() == [f'busybox devmem {BYTE} 8 0x00']       # the watchdog set it back, not the PC
    assert adb.wd_writes == 1 and adb.wd_env.startswith(f'WD_CLOSED={kind} ')


@pytest.mark.parametrize('closed', [True, False], ids=['closed', 'open'])
@pytest.mark.parametrize('kind', ['deploy', 'uninstall'])
def test_watchdog_never_starts_the_run_stops_and_the_pc_sets_selinux_back(kind, closed):
    adb = Unit(closed=closed, vendor_files=(kind == 'uninstall'))
    adb.watchdog_fails = True
    lines = []
    with pytest.raises(SystemExit) as ei:
        (dg.deploy if kind == 'deploy' else dg.uninstall)(adb, log=lines.append, **({'warn': lines.append}
                                                                                       if kind == 'deploy' else {}))
    text = '\n'.join(lines)
    assert 'did not start' in str(ei.value)
    assert adb._enforcing() and '(ro,' in adb.mount_state and 'RECOVERY' not in text, text
    assert adb.devmem_writes() == [f'busybox devmem {BYTE} 8 0x00', f'busybox devmem {BYTE} 8 0x01']
    assert 'written by this PC, read back' in text
    assert not any('remount,rw' in x for x in adb.calls)                  # nothing installed, nothing removed
    assert adb.calls.index(dg.WD_STOP, adb.calls.index(f'busybox devmem {BYTE} 8 0x00')) \
        < adb.calls.index(f'busybox devmem {BYTE} 8 0x01')                # any late watchdog ended first


def test_pc_restore_that_does_not_read_back_writes_once_and_says_recovery():
    adb = Unit(closed=True)
    adb.watchdog_fails = True
    orig = adb._devmem

    def stuck_after_permissive(m):
        if m.group(3) == '0x01':
            return ''                                                     # the byte does not take
        return orig(m)
    adb._devmem = stuck_after_permissive
    lines = []
    with pytest.raises(SystemExit):
        dg.deploy(adb, log=lines.append, warn=lines.append)
    text = '\n'.join(lines)
    assert len([w for w in adb.devmem_writes() if w.endswith(' 8 0x01')]) == 1      # rule 4: no second write
    assert 'RECOVERY-TEXT' in text and dg.SESSION['blocked']


# -- item 3: F-acting ------------------------------------------------------------------------------------------------

def test_f_acting_a_finished_closed_watchdog_is_not_waited_for():
    adb = Cached()
    run(adb, 'deploy')
    assert adb.watchdog == 'acting' and not adb.wd_proc and adb._enforcing()
    n = len(adb.calls)
    lines = []
    assert dg.stop_by_watchdog(adb, log=lines.append) is False
    after = adb.calls[n:]
    assert after.count(STATE_READ) == 1 and dg.WD_STOP_REQUEST not in after
    assert 'did not finish the stop' not in '\n'.join(lines)


class LivingActing(FakeAdb):
    """A watchdog that is really acting: its process runs (WD_PROC answer `proc`) and it writes 'done' after
    `polls` state reads."""

    def __init__(self, proc, polls=4):
        super().__init__()
        self.watchdog, self.left, self.proc = 'acting', polls, proc

    def shell(self, cmd, check=False, timeout=60):
        if WD_PROC is not None and cmd == WD_PROC:
            self.calls.append(cmd)
            return self.proc
        if cmd == STATE_READ and self.watchdog == 'acting':
            self.left -= 1
            if self.left < 0:
                self.watchdog = 'done'
        return super().shell(cmd, check=check, timeout=timeout)


@pytest.mark.parametrize('proc', ['wd=77\nwd_check=done\n', 'wd=77\n', '', 'error: device offline\n'],
                         ids=['runs', 'cut-answer', 'no-answer', 'adb-error'])
def test_f_acting_a_living_or_unknown_watchdog_is_still_waited_for(proc):
    adb = LivingActing(proc)
    lines = []
    assert dg.stop_by_watchdog(adb, log=lines.append) is True
    assert adb.calls.count(STATE_READ) >= 5 and 'set their own state back' in '\n'.join(lines)


def test_probe_writes_only_its_own_file_and_names_it_by_pid():
    assert '/data/local/tmp/.ggl_probe_$$' in PROBE and PROBE.startswith(dg.TMP_LS)
    assert 'rm -f /data/local/tmp/.ggl_probe_* ' in dg.TMP_MODE_READ
