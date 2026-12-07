"""Adversary round 3 of lane fix-tmp-order (lead 25, 04.12.2026): how the round-3 fix (write probe, no permissive
without a watching watchdog, the PC's own enforcing write, F-acting) can leave the goggles non-stock.
Fake adb only (no device, no launcher)."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg
import notices
from test_fix_tmp_order import ADDR, Unit, fresh
from test_fix_tmp_order_r3 import Cached, assert_clean_end, run


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.delenv('SHRAMKO_RX_METRICS', raising=False)
    monkeypatch.setattr(dg, 'SESSION', fresh())
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(notices, 'UNINSTALL_DONE', 'UNINSTALL-DONE-TEXT')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def new_process():
    dg.SESSION.clear()
    dg.SESSION.update(fresh())


def pc_restores(adb):
    return len([w for w in adb.devmem_writes() if w.endswith(' 8 0x01')])


def restores(adb):
    """Every write of the enforcing byte: the PC's (_pc_restore) and the watchdog's (fake model)."""
    return pc_restores(adb) + getattr(adb, 'wd_writes', 0)


# -- A1: rule B after the PC's own restore did not read back --------------------------------------------------------

def test_a1_pc_restore_mismatch_blocks_the_next_run_of_the_same_power_cycle():
    """_pc_restore's read-back mismatch must outlive the process as the permissive write's does (`echo blocked`,
    rule B): else the next run in the same power cycle finds permissive, adopts it (D3) and its watchdog writes the
    byte a second time, the write rule 4 forbids after a mismatch."""
    adb = Unit(closed=True)
    adb.watchdog_fails = True
    orig = adb._devmem
    adb._devmem = lambda m: '' if m.group(3) == '0x01' else orig(m)        # the byte does not take
    lines = []
    with pytest.raises(SystemExit):
        dg.deploy(adb, log=lines.append, warn=lines.append)
    assert pc_restores(adb) == 1 and dg.SESSION['blocked'] and not adb._enforcing(), '\n'.join(lines)
    adb.watchdog_fails = False                                               # the user starts again, no power cycle
    new_process()
    lines = []
    try:
        dg.deploy(adb, log=lines.append, warn=lines.append)
        dg.stop_receiver(adb, log=lines.append, warn=lines.append)
    except (SystemExit, dg.SelinuxWriteMismatch):
        pass
    assert restores(adb) == 1, '\n'.join(lines)


# -- A2: the probe while SELinux is already permissive ------------------------------------------------------------

class CachedRealOpenKind(Cached):
    """Cached, plus what the real script's open kind (no WD_CLOSED) does there: after its SELinux write its
    `rm -f` and `echo done >` into this folder are refused (enforcing again), so the state keeps 'acting'."""

    def _watchdog_acts(self):
        super()._watchdog_acts()
        if 'WD_CLOSED' not in self.wd_env and self.shut():
            self.watchdog = 'acting'


@pytest.mark.parametrize('kind', ['deploy', 'uninstall'])
def test_a2_a_probe_write_under_permissive_is_no_proof_of_an_open_folder(kind):
    """An earlier run died in the closed order's pre-guard window (cable, PC off): permissive, no watchdog. The
    probe's write passes because of the permissive state alone; the closed order must still be taken, since the
    stop ends under enforcing in a folder that is closed again."""
    adb = CachedRealOpenKind(vendor_files=(kind == 'uninstall'))
    adb.mem[ADDR + 1] = 0                                                   # permissive, left by the dead run
    text = run(adb, kind)
    assert dg.SESSION.get('closed_tmp'), text
    assert_clean_end(adb, text)


# -- A3/A4: Ctrl+C and a dead PC at every step of the closed order ------------------------------------------------

class Dead(BaseException):
    """The PC is gone: this and every later command never reaches the goggles."""


def counting(base):
    class Counting(base):
        """Counts commands from this session's SELinux write on; the k-th raises `exc` before it runs (Dead: every
        later one too)."""
        k = n = exc = hit = None
        dead = False

        def _tick(self, what):
            if self.dead:
                raise Dead(what)
            if self.n is None or self.k is None:
                return
            self.n += 1
            if self.n == self.k:
                self.dead, self.hit = self.exc is Dead, what
                raise self.exc(what)

        def _watchdog_acts(self):
            super()._watchdog_acts()
            # the real act() runs vendor_readonly (remount,ro) before its SELinux step; the shared fake does not
            self.mount_state = self.mount_state.replace('(rw,', '(ro,')

        def shell(self, cmd, check=False, timeout=60):
            self._tick(cmd)
            out = super().shell(cmd, check=check, timeout=timeout)
            if self.n is None and re.search(r'busybox devmem 0x\S+ 8 0x00', cmd):
                self.n = 0
            return out

        def push(self, local, remote):
            self._tick('push ' + remote)
            return super().push(local, remote)
    return Counting


def session(adb):
    """deploy, then the launcher's stop hook; a Ctrl+C that escapes runs the hook once more (safe to repeat)."""
    lines = []
    try:
        try:
            dg.deploy(adb, log=lines.append, warn=lines.append)
        finally:
            dg.stop_receiver(adb, log=lines.append, warn=lines.append)
    except KeyboardInterrupt:
        dg.stop_receiver(adb, log=lines.append, warn=lines.append)
    except (SystemExit, Dead):
        pass
    return '\n'.join(lines)


MAKERS = {'fresh-boot-closed': lambda cls: cls(closed=True), 'cached-closed': lambda cls: cls()}
BASES = {'fresh-boot-closed': Unit, 'cached-closed': Cached}


def total_steps(name):
    adb = MAKERS[name](counting(BASES[name]))
    adb.k = 10 ** 6
    session(adb)
    return adb.n


@pytest.mark.parametrize('name', list(MAKERS))
def test_a3_ctrl_c_at_every_step_of_the_closed_order_ends_enforcing_with_one_restorer(name):
    bad = []
    for k in range(1, total_steps(name) + 1):
        new_process()
        adb = MAKERS[name](counting(BASES[name]))
        adb.k, adb.exc = k, KeyboardInterrupt
        text = session(adb)
        one = not (pc_restores(adb) and getattr(adb, 'wd_writes', 0)) and restores(adb) <= 1
        if not (adb._enforcing() and '(ro,' in adb.mount_state and one):
            bad.append((k, adb.hit[:70], adb._enforcing(), restores(adb), adb.mount_state[-28:], text[-200:]))
    assert not bad, bad


@pytest.mark.parametrize('name', list(MAKERS))
def test_a4_a_dead_pc_at_every_step_leaves_a_watchdog_or_vendor_ro_and_no_receiver(name):
    """The PC dies (no stop at all): either a watchdog watches (its keep-alive timer acts: enforcing, ro) or it is
    the pre-guard window (permissive until power-off), where /vendor is still ro and no receiver runs."""
    bad, window = [], []
    for k in range(1, total_steps(name) + 1):
        new_process()
        adb = MAKERS[name](counting(BASES[name]))
        adb.k, adb.exc = k, Dead
        session(adb)
        adb.dead = False
        if adb.watchdog == 'watching':
            adb._watchdog_acts()                       # its own timer: the PC's keep-alive stopped
        if not adb._enforcing():
            window.append(k)
            if '(ro,' not in adb.mount_state or dg.SESSION.get('receiver_started'):
                bad.append((k, adb.hit[:70], adb.mount_state[-28:]))
        elif '(ro,' not in adb.mount_state:
            bad.append((k, adb.hit[:70], adb.mount_state[-28:]))
    assert not bad, bad
    assert window == list(range(window[0], window[0] + len(window))) if window else True, window


# -- A5: F-acting fails safe ------------------------------------------------------------------------------------------

class Ans:
    def __init__(self, out):
        self.out = out

    def shell(self, cmd, check=False, timeout=60):
        if isinstance(self.out, BaseException):
            raise self.out
        return self.out


@pytest.mark.parametrize('out, want', [
    (RuntimeError('adb: device offline'), None),
    ('', None),
    ('wd=4242\n', None),                                    # cut before the marker
    ('error: closed wd_check=done\n', None),                # the marker glued to adb's text is no answer
    ('wd_check=done\n', False),
    ('wd=4242\nwd_check=done\n', True),
    ('wd=4242\r\nwd_check=done\r\n', True),
    (None, None),
])
def test_a5_watchdog_runs_is_false_only_on_a_full_answer_without_a_watchdog(out, want):
    assert dg._watchdog_runs(Ans(out)) is want
