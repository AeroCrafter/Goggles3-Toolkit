"""Lane fix-tmp-order (#131 #136 #85 #76 #128 #71 #79 #87 #122): goggles whose /data/local/tmp the root shell
cannot even stat while SELinux is enforcing. Against a fake adb (no device) and the watchdog harness.

The open-folder runs (goggles like ours) are compared with tests/data/fix_tmp_order_1_5_0.json: the command
lists the same scenarios gave on eb5c37f (= v1.5.0), recorded by running this file's run_open() against that
commit's orchestrator/deploy_goggles3.py."""
import json
import os
import re
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb
from watchdog_harness import BYTE as H_BYTE, ENFORCING as H_ENFORCING, Goggles as HGoggles, drop_client_at, find_sh

TMP = '/data/local/tmp'
PROBE = dg.TMP_PROBE                            # round 3: ls -ld plus the write of our own probe file
LS = getattr(dg, 'TMP_LS', PROBE)               # the listing alone (mode reads)
MODE_READ = getattr(dg, 'TMP_MODE_READ', LS)    # closed order, permissive: leftover probe file removed + listing
WD_PROC = getattr(dg, 'WD_PROC', None)          # round 3: read-only process check (passes through a closed folder)
DENIED = 'ls: /data/local/tmp: Permission denied\n'
REFUSAL = 'adb: error: stat failed when trying to push to {r}: Permission denied'
VENDOR_OK = '/dev/block/by-name/vendor on /vendor type ext4 (ro,seclabel,relatime)\n'
DF = ('Filesystem 1K-blocks Used Available Use% Mounted on\n'
      '/dev/block/by-name/vendor 300000 250000 50000 50% /vendor\n')
KNOWN_FW = '01.00.1400'
ADDR = 0x17b6648
DUMP_START = 0x80000
ENFORCING_BYTES = [0x00, 0x01, 0x00, 0x01]
GOLDEN = Path(__file__).resolve().parent / 'data' / 'fix_tmp_order_1_5_0.json'
WRITES = re.compile(r'devmem 0x\S+ \d+ 0x|^push |remount|mkdir|chmod|setsid|\bmv\b|\btouch\b|rm -|\s>\s|kill|^start ')


def fresh():
    return {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False, 'receiver_started': False}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.delenv('SHRAMKO_RX_METRICS', raising=False)
    monkeypatch.setattr(dg, 'SESSION', fresh())
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(notices, 'UNINSTALL_DONE', 'UNINSTALL-DONE-TEXT')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def ls_line(mode):
    perm = ''.join(c if int(d) & b else '-' for d in mode[-3:] for b, c in ((4, 'r'), (2, 'w'), (1, 'x')))
    return f'd{perm} 2 root root 4096 2026-12-01 10:00 /data/local/tmp\n'


def dump_with(offsets):
    """4 MB of kernel data with a selinux_state-shaped record at each offset (multiple of 8)."""
    blob = bytearray(4 << 20)
    for off in offsets:
        blob[off:off + 8] = bytes([0, 1, 0, 1, 1, 1, 0, 0])
        struct.pack_into('<QQ', blob, off + 8, 0xFFFFFF8000001000, 0xFFFFFF8000002000)
    return bytes(blob)


class Unit(FakeAdb):
    """A Goggles 3 for deploy, stop and uninstall. closed=True: while SELinux is enforcing the root shell cannot
    reach anything in /data/local/tmp (ls: Permission denied, cat reads nothing, a push is refused at stat, a
    write does not land, the watchdog cannot be started, getenforce is denied, other domains' processes are
    invisible), as on #85; permissive opens it, as 1.2.0 saw. closed=False: like our 01.00.1400 unit."""

    def __init__(self, closed, mode=None, fw=KNOWN_FW, addr=ADDR, dump=b'', vendor_files=False, probe=None):
        self.mount_state = VENDOR_OK
        self.vendor_files = vendor_files
        handlers = [
            (r'^mount -o remount,(r[ow]) /vendor', self._remount),
            (r'^mount$', lambda m: self.mount_state),
            (r'^df -k /vendor', lambda m: DF),
            (r'\*LD_PRELOAD=\*natartos_loader\.so\*\) echo loader=', lambda m: 'loader=901\n'),
            (r'cat /proc/net/tcp', lambda m: '  0: 0100007F:A5B4 00000000:0000 0A\n'),
            (r'^rm -rf /vendor/natartos$', self._rm_vendor),
            (r'^ls -d /vendor/natartos', lambda m: '/vendor/natartos\n' if self.vendor_files else ''),
        ]
        props = {'ro.product.device': 'e3t_zv902', 'ro.build.version.incremental': fw}
        super().__init__(props=props, handlers=handlers, dump=dump, selinux_addr=addr,
                         mem={addr + i: b for i, b in enumerate(ENFORCING_BYTES)})
        self.closed, self.probe = closed, probe
        self.mode = mode or ('771' if closed else '777')
        self.refused, self.wd_env = [], ''

    def _remount(self, m):
        mode = m.group(1)
        self.mount_state = self.mount_state.replace('(ro,', f'({mode},').replace('(rw,', f'({mode},')
        return ''

    def _rm_vendor(self, m):
        self.vendor_files = False
        return ''

    def shut(self):
        return self.closed and self._enforcing()

    def stat_shut(self):
        """ls -ld of the folder refused (round 3 subclasses: a stat can pass while writes stay refused)."""
        return self.shut()

    def shell(self, cmd, check=False, timeout=60):
        if cmd == PROBE:
            self.calls.append(cmd)
            if self.probe is not None:
                return self.probe
            out = DENIED if self.stat_shut() else ls_line(self.mode)
            if 'tmp_write' in cmd:      # the write part of the round-3 probe: refused while the folder is shut
                out += 'tmp_write=refused\n' if self.shut() else 'tmp_write=ok\n'
            if 'getenforce' in cmd:     # adversary r3 A2 patch: the probe reads SELinux too (refused while shut)
                out += '' if self.shut() else 'Permissive\n0\n' if not self._enforcing() else 'Enforcing\n1\n'
            return out
        if cmd in (LS, MODE_READ):
            self.calls.append(cmd)
            return DENIED if self.stat_shut() else ls_line(self.mode)
        if self.shut():
            if cmd.startswith('getenforce'):
                self.calls.append(cmd)
                return '' if '2>/dev/null' in cmd else "getenforce: Couldn't get enforcing status: Permission denied\n"
            if cmd.startswith('echo svc='):
                self.calls.append(cmd)
                return f'svc={self.ui["svc"]}\n'
            if TMP in cmd and cmd not in (dg.WD_STOP, WD_PROC) and not cmd.startswith('ls -d /vendor'):
                self.calls.append(cmd)
                self.refused.append(cmd)
                return ''
        m = re.match(r'chmod (\d+) /data/local/tmp 2>/dev/null; ' + re.escape(LS) + '$', cmd)
        if m:
            self.calls.append(cmd)
            self.mode = m.group(1)
            return ls_line(self.mode)
        if cmd.startswith('mkdir -p ') and cmd.endswith('chmod 777 /data/local/tmp'):
            self.mode = '777'
        m = re.search(r'((?:WD_\w+=\S+ )*)setsid sh /data/local/tmp/natartos_watchdog\.sh', cmd)
        if m:
            self.wd_env = m.group(1)
        return super().shell(cmd, check=check, timeout=timeout)

    def push(self, local, remote):
        if self.shut():
            self.calls.append(f'push {local} {remote}')
            self.refused.append('push ' + remote)
            raise RuntimeError(f'push {local} -> {remote} failed: ' + REFUSAL.format(r=remote))
        super().push(local, remote)

    def _watchdog_acts(self):
        m = re.search(r'WD_TMPMODE=(\d+)', self.wd_env)
        if m:
            self.mode = m.group(1)
        super()._watchdog_acts()


def norm(calls):
    d = str(dg.DIST)
    return [c.replace(d, '<DIST>').replace('<DIST>\\', '<DIST>/') for c in calls]


def run_open(kind):
    """The run on goggles like ours (folder open, mode 777): deploy then the stop hook, or --uninstall."""
    adb = Unit(closed=False, vendor_files=(kind == 'uninstall'))
    lines = []
    if kind == 'deploy':
        dg.deploy(adb, log=lines.append)
        dg.stop_receiver(adb, log=lines.append)
    else:
        dg.uninstall(adb, log=lines.append)
    return adb, lines


def written_enforcing(adb):
    return f'busybox devmem 0x{ADDR + 1:X} 8 0x00'


# -- A: the probe and the order -------------------------------------------------------------------------------

@pytest.mark.parametrize('out, want', [
    (DENIED, (True, None)),
    ("ls: '/data/local/tmp': Permission denied\n", (True, None)),
    (ls_line('777'), (False, '777')),
    (ls_line('771'), (False, '771')),
    ('drwxrwx--t 2 shell shell 4096 2026-12-01 10:00 /data/local/tmp\n', (False, '1771')),
    ('drwxrwx--x 2 shell shell u:object_r:shell_data_file:s0 4096 2026-12-01 10:00 /data/local/tmp\n',
     (False, '771')),
    ('', (False, None)),
    ('error: device offline\n', (False, None)),
    ('ls: /data/local/tmp: No such file or directory\n', (False, None)),
    # round 3 (live C12): the stat passes after a permissive period, the write of our probe file does not
    (ls_line('777') + 'tmp_write=refused\n', (True, '777')),
    (ls_line('777') + 'tmp_write=ok\n', (False, '777')),
    (DENIED + 'tmp_write=ok\n', (True, None)),           # any refusal sign is the closed order
    (DENIED + 'tmp_write=refused\n', (True, None)),
])
def test_probe_reads_refusal_and_mode(out, want):
    adb = FakeAdb(handlers=[(r'^ls -ld /data/local/tmp 2>&1', lambda m: out)])
    assert dg.tmp_probe(adb) == want
    assert adb.calls == [PROBE]


def test_probe_without_answer_is_doubt_not_refusal():
    def boom(m):
        raise RuntimeError('adb timed out')
    assert dg.tmp_probe(FakeAdb(handlers=[(r'^ls -ld ', boom)])) == (False, None)


@pytest.mark.parametrize('kind', ['deploy', 'uninstall'])
def test_open_folder_sends_the_commands_of_1_5_0_plus_the_probe(kind):
    adb, lines = run_open(kind)
    calls = norm(adb.calls)
    assert calls.count(PROBE) == 1 and calls[calls.index(PROBE) - 1] == dg.WD_STOP
    gold = json.loads(GOLDEN.read_text(encoding='utf-8'))[kind]
    assert [c for c in calls if c != PROBE] == gold
    assert not any('RECOVERY' in ln for ln in lines)


def closed_deploy(**kw):
    adb = Unit(closed=True, **kw)
    lines = []
    dg.deploy(adb, log=lines.append)
    return adb, lines


def test_closed_folder_deploy_switches_selinux_first_then_guards():
    adb, lines = closed_deploy()
    c = adb.calls
    push = next(i for i, x in enumerate(c) if x.startswith('push ') and x.endswith('natartos_watchdog.sh.tmp'))
    start = next(i for i, x in enumerate(c) if 'setsid sh /data/local/tmp/natartos_watchdog.sh' in x)
    assert c.index(PROBE) < c.index(written_enforcing(adb)) < push < start < c.index('mount -o remount,rw /vendor')
    assert len(adb.devmem_writes()) == 1                    # rule 4: one byte, once
    assert [x for x in adb.refused if WRITES.search(x)] == []   # nothing was sent into the closed folder
    assert adb.wd_env == 'WD_CLOSED=deploy WD_TMPMODE=771 ' and adb.watchdog == 'watching'
    assert adb.wd_restore and dg.SESSION['tmp_mode_owed'] == '771' and adb.mode == '777'
    assert lines[-1].endswith('bridge listening on 42420, port forwarded')


def test_closed_folder_clean_stop_confirms_by_the_devmem_read():
    adb, _ = closed_deploy()
    lines, warns = [], []
    got = dg.stop_receiver(adb, log=lines.append, warn=warns.append)
    text = '\n'.join(lines)
    assert got == 'finished' and warns == []
    assert 'SELinux reads enforcing' in text and 'did not finish' not in text
    assert 'RECOVERY' not in text and dg.BLIND_UNKNOWN not in text
    assert adb._enforcing() and adb.wd_writes == 1 and len(adb.devmem_writes()) == 1   # the PC only read it back
    assert adb.mode == '771' and 'has its own mode 771 again' in text
    c = adb.calls
    assert c.index(dg.UI_STATE, c.index('getprop ro.product.device', c.index('forward 42420'))) < c.index(dg.WD_STOP_REQUEST)


def test_closed_folder_failure_before_the_watchdog_starts_is_set_back_by_the_pc():
    """Round 3 (item 2): before round 3 this ended in RECOVERY (permissive until power-off). No watchdog of the
    session ever ran, so the PC makes the one enforcing write itself by rule 4 (4-byte read, one byte, read-back)."""
    adb = Unit(closed=True)
    adb.corrupt.add('natartos_watchdog.sh')
    lines, warns = [], []
    with pytest.raises(dg.PushMismatch):
        dg.deploy(adb, log=lines.append, warn=warns.append)
    b = f'0x{ADDR + 1:X}'
    assert adb.devmem_writes() == [f'busybox devmem {b} 8 0x00', f'busybox devmem {b} 8 0x01']
    assert adb.wd_starts == 0 and dg.WD_STOP_REQUEST not in adb.calls
    assert not any('remount' in x for x in adb.calls)
    assert not any('RECOVERY-TEXT' in w for w in warns + lines)
    assert adb._enforcing() and 'written by this PC, read back' in '\n'.join(lines)


# -- A3: unknown firmware in the new order --------------------------------------------------------------------

@pytest.mark.parametrize('matches', [[], [0x100000, 0x200000]])
@pytest.mark.parametrize('kind', ['deploy', 'uninstall'])
def test_closed_folder_unknown_firmware_refuses_with_zero_writes(matches, kind):
    adb = Unit(closed=True, fw='01.00.1600', dump=dump_with(matches))
    lines = []
    with pytest.raises(SystemExit) as ei:
        (dg.deploy if kind == 'deploy' else dg.uninstall)(adb, log=lines.append)
    assert 'not supported yet' in str(ei.value) or 'could not be switched to permissive' in str(ei.value)
    assert adb.devmem_writes() == [] and adb._enforcing() and adb.wd_starts == 0
    # WD_STOP: as 1.5.0 here; the probe's write of our own file is refused on these goggles (nothing lands)
    assert [x for x in adb.calls if x not in (dg.WD_STOP, PROBE) and WRITES.search(x)] == []
    assert f'matches={len(matches)}' in '\n'.join(lines)


def test_closed_folder_unknown_firmware_with_one_match_goes_on():
    addr = DUMP_START + 0x100000
    adb = Unit(closed=True, fw='01.00.1600', addr=addr, dump=dump_with([0x100000]))
    lines = []
    dg.deploy(adb, log=lines.append)
    assert adb.devmem_writes() == [f'busybox devmem 0x{addr + 1:X} 8 0x00'] and adb.watchdog == 'watching'


# -- uninstall on closed-folder goggles (the 1.2.0 files in /vendor/natartos) ---------------------------------

def test_closed_folder_uninstall_removes_the_earlier_files():
    adb = Unit(closed=True, vendor_files=True)
    lines = []
    dg.uninstall(adb, log=lines.append)
    c = adb.calls
    assert c.index(PROBE) < c.index(written_enforcing(adb)) < c.index('rm -rf /vendor/natartos')
    assert adb.wd_env.startswith('WD_CLOSED=uninstall ') and not adb.vendor_files
    assert 'UNINSTALL-DONE-TEXT' in lines and not any('RECOVERY' in ln for ln in lines)
    assert adb._enforcing() and len(adb.devmem_writes()) == 1 and adb.wd_writes == 1
    assert 'mount -o remount,ro /vendor' in c


# -- chmod 777 of /data/local/tmp ------------------------------------------------------------------------------

def test_open_folder_mode_changed_by_chmod_777_is_set_back_at_the_stop():
    adb = Unit(closed=False, mode='771')
    lines = []
    dg.deploy(adb, log=lines.append)
    assert adb.mode == '777' and adb.wd_env == 'WD_TMPMODE=771 '
    dg.stop_receiver(adb, log=lines.append)
    assert adb.mode == '771' and 'has its own mode 771 again' in '\n'.join(lines)
    assert dg.SESSION.get('tmp_mode_owed') is None


def test_unreadable_mode_is_never_changed():
    adb = Unit(closed=False, probe='')
    lines = []
    dg.deploy(adb, log=lines.append)
    mk = next(c for c in adb.calls if c.startswith('mkdir -p '))
    assert 'chmod 777' not in mk and adb.wd_env == '' and adb.mode == '777'
    assert 'could not be read, so it is left as it is' in '\n'.join(lines)


# -- E: two read-only facts in the refusal report ---------------------------------------------------------------

def test_h8_report_reads_file_contexts_and_the_candidate_count():
    ctx = (''.join(f'/system/foo{i}(/.*)?  u:object_r:system_file:s0\n' for i in range(300))
           + '/data/local/tmp(/.*)?  u:object_r:shell_data_file:s0\n'
           + 'cat: /file_contexts: No such file or directory\n')
    adb = FakeAdb(handlers=[(r'plat_file_contexts', lambda m: ctx)], dump=dump_with([0x100000, 0x200000]))
    lines = []
    dg.tmp_refusal_report(adb, log=lines.append, firmware='01.00.1600')
    text = '\n'.join(lines)
    assert '/data/local/tmp(/.*)?  u:object_r:shell_data_file:s0' in text and '/system/foo' not in text
    assert 'cat: /file_contexts' in text and 'selinux_candidates: 2' in text
    assert adb.devmem_writes() == [] and not any(WRITES.search(c) for c in adb.calls)


# -- A2 and chmod in the watchdog script itself (POSIX shell harness) ------------------------------------------

needs_sh = pytest.mark.skipif(find_sh() is None, reason='no POSIX shell on this machine')


@needs_sh
def test_watchdog_closed_writes_its_files_before_the_selinux_write(tmp_path):
    g = HGoggles(tmp_path / 'closed')
    g.hook(drop_client_at(2))
    r = g.run(WD_CLOSED='deploy', WD_TMPMODE='771')
    assert r.returncode == 0, r.stderr
    assert g.writes() == [f'busybox devmem {H_BYTE} 8 0x01'] and g.read('sim/word').strip() == H_ENFORCING
    # round 2 (F1): 'acting' through the SELinux write, never 'done' before it, so WD_STOP (it waits while the
    # state reads 'acting') cannot kill the script between the two
    assert g.read('sim/state_at_enforcing').strip() == 'acting'
    at = g.read('sim/tmp_at_enforcing').split()
    assert not {'natartos_watchdog.pid', 'natartos_watchdog.stop', 'natartos_watchdog.alive'} & set(at)
    calls = g.calls()
    ch = next(i for i, c in enumerate(calls) if c.startswith('chmod 771 '))
    assert ch < calls.index(f'busybox devmem {H_BYTE} 8 0x01')
    # without the two words: the order of 1.5.0 (state written after the SELinux step), no chmod
    o = HGoggles(tmp_path / 'open')
    o.hook(drop_client_at(2))
    r = o.run()
    assert r.returncode == 0, r.stderr
    assert o.read('sim/state_at_enforcing').strip() == 'acting' and o.state() == 'done'
    assert not any(c.startswith('chmod') for c in o.calls())


@needs_sh
def test_watchdog_closed_uninstall_removes_its_own_files_before_the_selinux_write(tmp_path):
    g = HGoggles(tmp_path)
    g.put('tmp/natartos_watchdog.sh', '# the pushed copy\n')
    g.hook(drop_client_at(2))
    r = g.run(WD_CLOSED='uninstall')
    assert r.returncode == 0, r.stderr
    assert g.read('sim/word').strip() == H_ENFORCING
    at = set(g.read('sim/tmp_at_enforcing').split())
    assert not {n for n in at if n.startswith('natartos_watchdog.')}, at
    assert g.read('tmp/natartos_watchdog.log') is None and g.state() == ''
