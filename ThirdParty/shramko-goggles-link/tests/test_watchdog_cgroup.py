"""natartos_watchdog.sh leaves adbd's service group (lane p132-a stage 1, lead decisions D1-D3).

The made-up goggles (tests/watchdog_harness.py) get the fw 01.00.1400 layout: own cpuacct line
/uid_0/pid_5009, /acct a cgroup v1 mount with cpuacct, a fake /acct under WD_CGROOT. The harness kernel
moves the shell when a pid lands in acct/cgroup.procs (visible from the next tick). Tests named "layout"
or "fails" fail on the script before this stage (negative control); the "guard" tests are must-not-write
guards that pass on the old script too.
"""
import pytest

from watchdog_harness import (ALIVE, CGROUP_1400, CGROUP_ROOT, ENFORCING, FLOWING, MOUNTS_1400, PERMISSIVE,
                              Goggles, bridge_back_at, bridge_gone_at, find_sh)

pytestmark = pytest.mark.skipif(find_sh() is None, reason='no POSIX shell on this machine')

GROUP = '/acct/uid_0/pid_5009'
GAVE_UP = (f'cgroup: could not leave {GROUP} (/acct/cgroup.procs is not visible as a file); '
           'if the goggles leave service mode, this watchdog ends with it')


def receiver_ends_at(tick):
    """The PC is there (frames, keep-alive); the earlier receiver is replaced by the session's own at tick 3
    (deploy), which ends by itself at `tick` (Back with -b, a crash, the cgroup kill of adbd's group)."""
    return FLOWING + ALIVE + bridge_gone_at(2) + bridge_back_at(3) + bridge_gone_at(tick)


def cpuacct(g):
    return [ln for ln in g.read('proc/self/cgroup').splitlines() if ':cpuacct:' in ln]


def acct_files(g):
    return sorted(p.name for p in (g.root / 'acct').iterdir())


def test_layout_fw1400_leaves_with_own_pid_and_keeps_watching(tmp_path):
    g = Goggles(tmp_path)
    g.service_group()
    g.hook(FLOWING + ALIVE)
    r = g.run(WD_MAX_TICKS=8)
    log = g.log()
    pid = g.read('tmp/natartos_watchdog.pid').strip()
    assert pid and g.read('acct/cgroup.procs').strip() == pid, (log, r.stderr)
    assert f'cgroup: left {GROUP} (attempt 1)' in log, log
    assert log.count('cgroup: ') == 1, log
    assert cpuacct(g) == ['2:cpuacct:/']
    assert acct_files(g) == ['cgroup.procs']
    assert g.state() == 'watching'
    assert g.writes() == [] and g.read('sim/word').strip() == PERMISSIVE


def test_layout_denied_three_times_then_left_on_attempt_4(tmp_path):
    g = Goggles(tmp_path)
    g.service_group(deny=3)                     # enforcing: the file is not visible for 3 attempts
    g.hook(FLOWING + ALIVE)
    g.run(WD_MAX_TICKS=10)
    log = g.log()
    assert log.count(f'cgroup: not yet out of {GROUP} (/acct/cgroup.procs is not visible as a file), '
                     'trying again') == 1, log
    assert f'cgroup: left {GROUP} (attempt 4)' in log, log
    assert g.read('acct/cgroup.procs').strip() == g.read('tmp/natartos_watchdog.pid').strip()
    assert g.read('sim/moved').strip() == '4'   # written at tick 3 (attempt 4), seen moved at tick 4
    assert g.state() == 'watching'


def test_layout_bridge_gone_after_the_move_acts_and_is_done(tmp_path):
    g = Goggles(tmp_path)
    g.service_group()
    g.hook(receiver_ends_at(7))
    r = g.run()
    log = g.log()
    assert r.returncode == 0, r.stderr
    assert f'cgroup: left {GROUP} (attempt 1)' in log
    assert 'acting: the receiver ended on the goggles' in log, log
    assert log.index('cgroup: left') < log.index('acting:')
    assert g.state() == 'done'
    assert g.writes()                           # permissive in memory, restore file: one SELinux byte


def test_target_directory_write_fails_bound_of_120_ticks_then_acts_as_before(tmp_path):
    g = Goggles(tmp_path)
    g.service_group(target='dir')
    g.hook(receiver_ends_at(125))
    r = g.run(timeout=300)
    log = g.log()
    assert r.returncode == 0, r.stderr
    assert log.count('trying again') == 1, log
    assert log.count(GAVE_UP) == 1, log
    assert log.index(GAVE_UP) < log.index('acting: the receiver ended on the goggles')
    assert 'cgroup: left' not in log
    assert (g.root / 'acct' / 'cgroup.procs').is_dir() and not any((g.root / 'acct' / 'cgroup.procs').iterdir())
    assert g.state() == 'done'


def test_layout_bound_is_counted_in_ticks(tmp_path):
    g = Goggles(tmp_path)
    g.service_group(target=None)
    g.hook(FLOWING + ALIVE)
    g.run(WD_MAX_TICKS=12, WD_CG_TICKS=4)
    lines = g.log().splitlines()
    gave = [i for i, ln in enumerate(lines) if 'cgroup: could not leave' in ln]
    assert len(gave) == 1, lines
    assert not (g.root / 'acct' / 'cgroup.procs').exists()


def test_guard_all_groups_at_root_no_attempt(tmp_path):
    g = Goggles(tmp_path)
    g.service_group(cgroup=CGROUP_ROOT)
    g.hook(FLOWING + ALIVE)
    g.run(WD_MAX_TICKS=6)
    log = g.log()
    assert g.read('acct/cgroup.procs') == ''
    assert 'cgroup: left' not in log and 'trying again' not in log
    if 'cgroup:' in log:                        # the old script says nothing at all
        assert log.count('cgroup: not in a known service group') == 1, log


@pytest.mark.parametrize('cgroup,mounts', [
    (CGROUP_ROOT, MOUNTS_1400),
    (CGROUP_1400, MOUNTS_1400.replace('none /acct cgroup', 'none /acct ext4')),
], ids=['root-groups', 'mount-ext4'])
def test_layout_not_as_d2_says_so_once_and_never_tries(tmp_path, cgroup, mounts):
    """Review r1 minor 2 (D7): the D3 line for a layout not as D2 is pinned without a condition; no attempt
    line of any kind follows it."""
    g = Goggles(tmp_path)
    g.service_group(cgroup=cgroup, mounts=mounts)
    g.hook(FLOWING + ALIVE)
    g.run(WD_MAX_TICKS=5)
    log = g.log()
    assert log.count('cgroup: not in a known service group') == 1, log
    assert sum('cgroup:' in ln for ln in log.splitlines()) == 1, log       # that line and no other
    assert 'trying again' not in log and 'cgroup: left' not in log and 'could not leave' not in log
    assert g.read('acct/cgroup.procs') == ''


@pytest.mark.parametrize('mounts', [
    MOUNTS_1400.replace('none /acct cgroup', 'none /acct ext4'),
    MOUNTS_1400.replace('none /acct cgroup', 'none /acct\\040x cgroup'),
    MOUNTS_1400.replace('none /acct cgroup', 'none /data/acct cgroup'),
    MOUNTS_1400.replace('relatime,cpuacct 0 0', 'relatime,cpuacct2 0 0'),
    MOUNTS_1400.replace('none /acct cgroup', 'none /acct cgroup2'),
    '',
    None,
], ids=['ext4', 'space', 'other-mountpoint', 'no-whole-cpuacct', 'cgroup2', 'empty', 'missing'])
def test_guard_mount_not_as_d2_no_write(tmp_path, mounts):
    g = Goggles(tmp_path)
    g.service_group(mounts=mounts)
    g.hook(FLOWING + ALIVE)
    g.run(WD_MAX_TICKS=5)
    assert g.read('acct/cgroup.procs') == ''
    assert acct_files(g) == ['cgroup.procs']
    assert cpuacct(g) == ['2:cpuacct:/uid_0/pid_5009']
    assert 'cgroup: left' not in g.log()


def test_guard_target_missing_never_created(tmp_path):
    g = Goggles(tmp_path)
    g.service_group(target=None)
    g.hook(FLOWING + ALIVE)
    g.run(WD_MAX_TICKS=8)
    assert acct_files(g) == []
    assert cpuacct(g) == ['2:cpuacct:/uid_0/pid_5009']


def test_guard_no_cgroup_file_no_write(tmp_path):
    g = Goggles(tmp_path)
    g.service_group(cgroup=None)
    g.hook(FLOWING + ALIVE)
    g.run(WD_MAX_TICKS=5)
    assert g.read('acct/cgroup.procs') == ''


def test_guard_stale_restore_file_with_memory_enforcing_writes_nothing(tmp_path):
    g = Goggles(tmp_path, word=ENFORCING, restore=True)
    g.service_group()
    g.hook(receiver_ends_at(7))
    r = g.run()
    assert r.returncode == 0, r.stderr
    assert g.writes() == [], g.calls()
    assert g.read('sim/word').strip() == ENFORCING
    assert 'SELinux report (nothing written)' in g.log()
    assert g.state() == 'done'


def test_guard_layout_constant_is_the_live_one():
    assert '2:cpuacct:/uid_0/pid_5009' in CGROUP_1400.splitlines()
    assert 'none /acct cgroup rw,nosuid,nodev,noexec,relatime,cpuacct 0 0' in MOUNTS_1400.splitlines()
