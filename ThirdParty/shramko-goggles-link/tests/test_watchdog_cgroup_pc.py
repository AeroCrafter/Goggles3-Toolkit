"""p132-a stage 2 (D4), moved by D7: right after the SELinux write, before anything else changes the goggles,
the PC reads the watchdog's cgroup, read-only, every deploy round, and never refuses.
Against tests/fake_adb.py; no device is touched."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg
from fake_adb import WD_CGROUP_INSIDE, WD_CGROUP_OUTSIDE
from test_deploy_guard import vendor_adb

QUIET = 'runs outside the USB service'
RW = 'mount -o remount,rw /vendor'


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False})
    monkeypatch.setattr(dg, 'selinux_permissive', lambda adb, log=print: True)
    sleeps = []
    monkeypatch.setattr(dg.time, 'sleep', sleeps.append)
    return sleeps


def deploy(adb):
    lines, warns = [], []
    dg.deploy(adb, log=lines.append, warn=warns.append)     # must not raise in any case here
    return lines, warns


def cg_reads(adb):
    return [c for c in adb.calls if '/cgroup' in c]


def wait_sleeps(sleeps):
    return [s for s in sleeps if s == dg.WD_CGROUP_STEP_S]


def test_f1_watchdog_move_confirmed_before_vendor_rw():
    """Adversary r1 F1, ported (D7): the PC sees the watchdog's group before it opens /vendor rw."""
    adb = vendor_adb()
    dg.deploy(adb, log=lambda *a: None, warn=lambda *a: None)
    rw = adb.calls.index(RW)
    reads = [i for i, c in enumerate(adb.calls) if '/cgroup' in c]
    assert reads, 'no read of the watchdog group at all'
    assert reads[0] < rw, ('the PC opens /vendor rw (call %d) before it ever checks the watchdog left adbd\'s '
                           'group (first read at call %d): a drop in that gap strands permissive + rw'
                           % (rw, reads[0]))


def test_outside_is_one_quiet_line_before_anything_changes(clean):
    adb = vendor_adb()
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'outside'
    assert cg_reads(adb) == [dg.WD_CGROUP_CMD]
    assert sum(QUIET in ln for ln in lines) == 1 and warns == []
    assert not any(dg.WD_CGROUP_WARN in ln for ln in lines)
    assert wait_sleeps(clean) == []                                  # 'outside' ends the wait at once
    read = adb.calls.index(dg.WD_CGROUP_CMD)
    starts = [i for i, c in enumerate(adb.calls) if 'setsid sh /data/local/tmp/natartos_watchdog.sh' in c]
    assert starts and starts[-1] < read < adb.calls.index(RW)
    # the read comes after [1/6] and before [2/6] in the log
    i1 = next(i for i, ln in enumerate(lines) if ln.startswith('[1/6]'))
    i2 = next(i for i, ln in enumerate(lines) if ln.startswith('[2/6]'))
    iq = next(i for i, ln in enumerate(lines) if QUIET in ln)
    assert i1 < iq < i2


def test_inside_polls_half_seconds_within_the_wait_warns_once_and_deploy_goes_on(clean):
    adb = vendor_adb()
    adb.wd_cgroup = WD_CGROUP_INSIDE
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'inside'
    assert warns == [dg.WD_CGROUP_WARN]
    assert sum(dg.WD_CGROUP_WARN in ln for ln in lines) == 1
    steps = round(dg.WD_CGROUP_WAIT_S / dg.WD_CGROUP_STEP_S)
    assert dg.WD_CGROUP_STEP_S == 0.5 and dg.WD_CGROUP_WAIT_S == 10        # D8: 10 s, was 5
    assert adb.calls.count(dg.WD_CGROUP_NUDGE) == steps                  # D8: one read-only nudge per wait step
    assert dg.WD_CGROUP_NUDGE == 'busybox dd if=/dev/zero of=/dev/null bs=4M count=8 2>/dev/null'
    assert len(cg_reads(adb)) == steps + 1                            # first at once, then every 0.5 s
    assert len(wait_sleeps(clean)) == steps and sum(wait_sleeps(clean)) == dg.WD_CGROUP_WAIT_S
    assert dg.WD_STOP_REQUEST not in adb.calls                       # no stop: the stream goes on
    assert RW in adb.calls


def test_round_after_inside_reads_once_without_wait_or_second_warning(clean):
    adb = vendor_adb()
    adb.wd_cgroup = WD_CGROUP_INSIDE
    deploy(adb)
    clean.clear()
    adb2 = vendor_adb()                                               # reconnect round: a new watchdog
    adb2.wd_cgroup = WD_CGROUP_INSIDE
    lines2, warns2 = deploy(adb2)
    assert cg_reads(adb2) == [dg.WD_CGROUP_CMD]
    assert wait_sleeps(clean) == [] and warns2 == []
    assert not any(dg.WD_CGROUP_WARN in ln for ln in lines2)
    assert dg.SESSION['wd_cgroup'] == 'inside'
    assert RW in adb2.calls


def test_every_round_with_a_new_watchdog_reads_again():
    adb = vendor_adb()
    deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'outside'
    adb2 = vendor_adb()
    adb2.wd_cgroup = [WD_CGROUP_INSIDE, WD_CGROUP_OUTSIDE]
    lines2, _ = deploy(adb2)
    assert len(cg_reads(adb2)) == 2
    assert cg_reads(adb2)[0] == dg.WD_CGROUP_CMD and adb2.calls.index(dg.WD_CGROUP_CMD) < adb2.calls.index(RW)
    assert sum(QUIET in ln for ln in lines2) == 1


def test_inside_then_outside_within_the_wait():
    adb = vendor_adb()
    adb.wd_cgroup = [WD_CGROUP_INSIDE, WD_CGROUP_INSIDE, WD_CGROUP_OUTSIDE]
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'outside' and warns == []
    assert len(cg_reads(adb)) == 3 and sum(QUIET in ln for ln in lines) == 1


def test_adb_timeout_is_unknown_no_wait_and_deploy_goes_on(clean):
    adb = vendor_adb()
    adb.handlers.insert(0, (r'/proc/\$p/cgroup', lambda m: 'adb timed out after 10 s'))
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'unknown' and warns == []
    assert any("could not read the watchdog's group" in ln and 'timed out' in ln for ln in lines)
    assert len(cg_reads(adb)) == 1 and wait_sleeps(clean) == []      # 'unknown' never waits
    assert dg.WD_STOP_REQUEST not in adb.calls and RW in adb.calls   # never a refusal


def test_exception_in_the_read_is_unknown():
    adb = vendor_adb()

    def boom(m):
        raise RuntimeError('adb shell failed')
    adb.handlers.insert(0, (r'/proc/\$p/cgroup', boom))
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'unknown' and warns == []


def test_no_pid_file_is_unknown():
    adb = vendor_adb()
    # fix-tmp-order round 3: a watchdog that never starts now stops deploy before this read (SELinux set back,
    # tests/test_fix_tmp_order_r3.py); here it started and its pid file is gone by the time of the read
    adb.wd_cgroup = 'cg_nopid\n'
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'unknown'
    assert any('no pid file' in ln for ln in lines)


def test_command_is_read_only():
    cmd = dg.WD_CGROUP_CMD
    assert '>' not in cmd.replace('2>/dev/null', '')
    assert '/acct' not in cmd and 'cgroup.procs' not in cmd
    assert not re.search(r'\b(echo|printf)\b[^;]*\d', cmd)          # echo only of fixed markers
    assert re.findall(r'\becho (\S+)', cmd) == ['cg_nopid;;', 'cg_noread;;']


def test_parser():
    assert dg._cpuacct_path(WD_CGROUP_INSIDE) == '/uid_0/pid_5009'
    assert dg._cpuacct_path(WD_CGROUP_OUTSIDE) == '/'
    assert dg._cpuacct_path('3:cpu,cpuacct:/uid_0/pid_1\n') == '/uid_0/pid_1'
    assert dg._cpuacct_path('2:cpuacctx:/uid_0\n0::/\n') is None
    assert dg._cpuacct_path('') is None


def test_r2_1_no_second_warning_or_wait_after_inside_even_with_an_unknown_round_between(clean):
    """Round 2, R2-1: the 'inside' of this launcher process is remembered apart from the last result."""
    class Answers:
        def __init__(self, outs):
            self.outs = list(outs)

        def shell(self, cmd, timeout=60, check=False):
            if cmd == dg.WD_CGROUP_NUDGE:
                return ''
            assert cmd == dg.WD_CGROUP_CMD
            return self.outs.pop(0)

    warns = []
    dg.watchdog_cgroup(Answers([WD_CGROUP_INSIDE] * 21), log=lambda *a: None, warn=warns.append)
    assert dg.SESSION['wd_cgroup'] == 'inside' and warns == [dg.WD_CGROUP_WARN]
    dg.watchdog_cgroup(Answers(['adb timed out after 10 s']), log=lambda *a: None, warn=warns.append)
    assert dg.SESSION['wd_cgroup'] == 'unknown'
    clean.clear()
    lines = []
    dg.watchdog_cgroup(Answers([WD_CGROUP_INSIDE] * 11), log=lines.append, warn=warns.append)
    assert wait_sleeps(clean) == [], 'a round after an earlier inside waited again: %r' % clean
    assert warns == [dg.WD_CGROUP_WARN], 'second warning in one launcher process: %r' % warns
    assert lines == [], 'a silent round was expected after the one warning: %r' % lines


def test_r2_2_uninstall_reads_the_watchdog_group_before_it_changes_the_goggles(monkeypatch):
    """Round 2, R2-2: --uninstall holds the D7 rule too (read after its SELinux step, before pkill and rw)."""
    from test_deploy_guard import run_uninstall, uninstall_adb
    adb = uninstall_adb()
    err, lines = run_uninstall(adb, monkeypatch)
    assert err is None, err
    rw = adb.calls.index(RW)
    kill = next(i for i, c in enumerate(adb.calls) if 'pkill -9 eyepiece_bridge' in c)
    reads = [i for i, c in enumerate(adb.calls) if '/cgroup' in c]
    assert reads and reads[0] < kill < rw, ('uninstall changes the goggles (pkill at %d, rw at %d) before it '
                                            'read the watchdog group (reads at %r)' % (kill, rw, reads))


def test_d8_outside_at_the_first_read_sends_no_nudge_and_a_late_move_is_still_quiet(clean):
    """D8: no extra command when the watchdog is already out; a move seen on a later read (live: about 6 s
    after [1/6]) ends the wait without the warning, with one read-only nudge per step waited."""
    adb = vendor_adb()
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'outside' and dg.WD_CGROUP_NUDGE not in adb.calls and warns == []

    class Late:
        def __init__(self, inside):
            self.left, self.calls = inside, []

        def shell(self, cmd, timeout=60, check=False):
            self.calls.append(cmd)
            if cmd == dg.WD_CGROUP_NUDGE:
                return ''
            assert cmd == dg.WD_CGROUP_CMD
            self.left -= 1
            return WD_CGROUP_INSIDE if self.left >= 0 else WD_CGROUP_OUTSIDE

    dg.SESSION['wd_cgroup'] = None
    clean.clear()
    late, out, warns = Late(13), [], []          # 13 reads inside (6.5 s of steps), the 14th outside
    assert dg.watchdog_cgroup(late, log=out.append, warn=warns.append) == 'outside'
    assert warns == [] and len(out) == 1 and QUIET in out[0]
    assert late.calls.count(dg.WD_CGROUP_NUDGE) == 13 and len(wait_sleeps(clean)) == 13
    assert all(c in (dg.WD_CGROUP_CMD, dg.WD_CGROUP_NUDGE) for c in late.calls)


def test_r3_wait_ends_on_the_clock_and_on_a_nudge_that_timed_out(clean, monkeypatch):
    """Round 3: the bound of the wait is wall time (slow adb answers cannot stretch it past wait_s by more than
    one read), and a nudge that timed out ends the wait as 'unknown' without the warning."""
    class Inside:
        def __init__(self, nudge=''):
            self.calls, self.nudge = [], nudge

        def shell(self, cmd, timeout=60, check=False):
            self.calls.append(cmd)
            return self.nudge if cmd == dg.WD_CGROUP_NUDGE else WD_CGROUP_INSIDE

    now = [1000.0]
    monkeypatch.setattr(dg.time, 'monotonic', lambda: now[0])
    monkeypatch.setattr(dg.time, 'sleep', lambda s: now.__setitem__(0, now[0] + 4.0))   # each step costs 4 s
    slow, warns = Inside(), []
    assert dg.watchdog_cgroup(slow, log=lambda *a: None, warn=warns.append) == 'inside'
    assert slow.calls.count(dg.WD_CGROUP_CMD) == 4, slow.calls      # reads at 0, 4, 8 and 12 s; then the deadline
    assert warns == [dg.WD_CGROUP_WARN]

    dg.SESSION.update(wd_cgroup=None, wd_cgroup_warned=False)
    hung, warns, lines = Inside(nudge='adb timed out after 10 s'), [], []
    assert dg.watchdog_cgroup(hung, log=lines.append, warn=warns.append) == 'unknown'
    assert hung.calls == [dg.WD_CGROUP_CMD, dg.WD_CGROUP_NUDGE] and warns == []
    assert len(lines) == 1 and 'could not read' in lines[0]
