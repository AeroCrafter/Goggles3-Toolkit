"""Lane t3-c-h8-read (H8 stage 1): when the goggles refuse the first upload, the PC reads a fixed read-only set
and logs it; nothing new is written and nothing has to be undone. Against tests/fake_adb.py only."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb

REFUSAL = ('push C:\\x\\natartos_watchdog.sh -> /data/local/tmp/natartos_watchdog.sh.tmp failed: adb: error: '
           'stat failed when trying to push to /data/local/tmp/natartos_watchdog.sh.tmp: Permission denied')
VENDOR_OK = '/dev/block/by-name/vendor on /vendor type ext4 (ro,seclabel,relatime)\n'
DF = ('Filesystem 1K-blocks Used Available Use% Mounted on\n'
      '/dev/block/by-name/vendor 300000 250000 50000 50% /vendor\n')
MOUNT_ALL = (VENDOR_OK + '/dev/block/by-name/userdata on /data type ext4 (rw,seclabel)\n'
             '/dev/fuse on /data/local/tmp type fuse (rw,nosuid)\n/proc on /proc type proc (rw)\n')
STATUS = 'Name:\tsh\nUid:\t0\t0\t0\t0\nCapEff:\t0000003fffffffff\nNoNewPrivs:\t0\nSeccomp:\t0\nVmRSS:\t1 kB\n'
LS_TMP = ('drwxr-xr-x root root u:object_r:rootfs:s0 /\ndrwxrwx--x system system u:object_r:system_data_file:s0 /data\n'
          'drwxr-x--x root root u:object_r:system_data_file:s0 /data/local\n'
          'drwxrwx--x shell shell u:object_r:shell_data_file:s0 /data/local/tmp\n')
FORBIDDEN = re.compile(r'remount|/dev/mem|devmem|setenforce|chmod|mkdir|\bmv\b|\btouch\b|\bstart |setprop')


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


class RefusingAdb(FakeAdb):
    """FakeAdb whose push answers like the refusing units of #71/#79/#85/#87, recording each shell timeout."""

    def __init__(self, push_error=REFUSAL, pidof='1234\n', **kw):
        handlers = [
            (r'^mount$', lambda m: VENDOR_OK),                        # vendor_gate's own read
            (r'^df -k /vendor', lambda m: DF),
            (r'^mount 2>&1$', lambda m: MOUNT_ALL),
            (r'^id 2>&1$', lambda m: 'uid=0(root) gid=0(root) context=u:r:su:s0\n'),
            (r'^cat /proc/self/attr/current 2>&1$', lambda m: 'u:r:su:s0\x00'),
            (r'^cat /proc/self/status 2>&1$', lambda m: STATUS),
            (r'^ls -ldZ ', lambda m: LS_TMP),
            (r'^cat /sys/fs/selinux/enforce 2>&1$', lambda m: '1\n'),
            (r'^pidof adbd 2>&1$', lambda m: pidof),
            (r'^cat /proc/1234/attr/current 2>&1$', lambda m: 'u:r:adbd:s0\x00'),
            (r'^cat /proc/uptime 2>&1$', lambda m: '1234.5 2000.1\n'),
        ]
        props = {'ro.product.device': 'e3t_zv902', 'ro.build.version.incremental': '01.00.1400',
                 'ro.build.fingerprint': 'DJI/e3t/zv902:11/RKQ1/1400:user/release-keys',
                 'ro.serialno': 'SECRETSERIAL42'}
        super().__init__(props=props, handlers=handlers, **kw)
        self.push_error = push_error
        self.timeouts = []

    def shell(self, cmd, check=False, timeout=60):
        self.timeouts.append((cmd, timeout))
        return super().shell(cmd, check=check, timeout=timeout)

    def push(self, local, remote):
        self.calls.append(f'push {local} {remote}')
        raise RuntimeError(self.push_error)


# D13 (fix-tmp-order E): selinux_candidates' two reads (no /proc/iomem answer here: the fallback range)
D13_READS = ['cat /proc/iomem', 'exec-out busybox dd if=/dev/mem bs=4096 skip=128 count=8064 2>/dev/null']


def expected_h8(adbd=True):
    cmds = [f'{c} 2>&1' for c in dg.H8_READS]
    if adbd:
        cmds.append('cat /proc/1234/attr/current 2>&1')
    return cmds + ['getprop 2>/dev/null'] + D13_READS   # firmware_of, only its return value is logged


def refused_deploy(adb):
    lines = []
    with pytest.raises(dg.TmpRefused) as ei:
        dg.deploy(adb, log=lines.append)
    return ei.value, lines


def after_push(adb):
    i = max(n for n, c in enumerate(adb.calls) if c.startswith('push '))
    return adb.calls[i + 1:]


# -- T1 -----------------------------------------------------------------------------------------------

def test_t1_refused_push_reads_the_set_and_names_it():
    adb = RefusingAdb()
    err, lines = refused_deploy(adb)
    assert isinstance(err, RuntimeError)
    log = '\n'.join(lines)
    assert dg.H8_HEADER in log
    assert after_push(adb) == expected_h8()
    sent = {c for c in expected_h8()}
    assert all(t <= dg.H8_TIMEOUT_S for c, t in adb.timeouts if c in sent)
    block = log[log.index(dg.H8_HEADER):]
    assert 'SECRETSERIAL42' not in block and '[ro.serialno]' not in block    # A1: no raw getprop dump
    assert 'firmware: 01.00.1400' in block and 'u:r:adbd:s0' in block
    assert '/dev/fuse on /data/local/tmp' in block and '/proc on /proc' not in block   # D8 kept, filtered
    assert 'CapEff' in block and 'VmRSS' not in block
    for part in ('shell context u:r:su:s0', '/data/local/tmp statable yes', 'enforce readable yes',
                 'fingerprint DJI/e3t/zv902', 'firmware 01.00.1400'):
        assert part in err.summary and part in log


def test_t1_set_is_cut_at_the_budget(monkeypatch):
    clock = {'t': 0.0}

    def tick():
        clock['t'] += 7.0
        return clock['t']
    monkeypatch.setattr(dg.time, 'monotonic', tick)
    adb = RefusingAdb()
    _err, lines = refused_deploy(adb)
    sent = after_push(adb)
    assert 0 < len(sent) < len(expected_h8()) and sent == expected_h8()[:len(sent)]
    assert any(f'stopped after {dg.H8_BUDGET_S} s; skipped' in ln for ln in lines)


# -- T2: every read is read-only by its text ------------------------------------------------------------

READ_START = ('id', 'cat ', 'ls -l', 'getprop ', 'getenforce', 'mount', 'pidof ')


def read_only(cmd):
    c = cmd.replace('2>&1', '')
    if not c.startswith(READ_START):
        return False
    return not any(bad in c for bad in ('>', '&', '|', ';', '`', '$(')) and '/data/local/tmp/' not in c


def test_t2_every_read_is_whitelisted():
    assert isinstance(dg.H8_READS, tuple) and len(dg.H8_READS) == 20      # D12 added by fix-tmp-order
    assert all(read_only(c) and read_only(c + ' 2>&1') for c in dg.H8_READS)


@pytest.mark.parametrize('bad', ['touch x', 'id; touch x', 'cat a > /data/local/tmp/x', 'ls -l | sh',
                                 'cat $(x)', 'getprop a && rm b', 'cat /data/local/tmp/x'])
def test_t2_whitelist_mutation_fails(bad):
    assert not read_only(bad)


# -- T2b: D11 only from one pid ------------------------------------------------------------------------

def test_t2b_adbd_read_only_from_one_pid():
    assert dg.h8_adbd_read('1234\n') == 'cat /proc/1234/attr/current'
    assert read_only(dg.h8_adbd_read('1234'))
    for bad in ('12 34', 'pidof: Permission denied', '', '12;id', '-1', '1234\n5678'):
        assert dg.h8_adbd_read(bad) is None


@pytest.mark.parametrize('pidof', ['12 34\n', 'pidof: denied\n', ''])
def test_t2b_several_pids_or_text_skip_d11(pidof):
    adb = RefusingAdb(pidof=pidof)
    _err, lines = refused_deploy(adb)
    assert after_push(adb) == expected_h8(adbd=False)
    assert any('adbd domain: skipped' in ln for ln in lines)


# -- T3 (S1-c): the refusal path has nothing to undo ---------------------------------------------------

def refused(kind, adb, monkeypatch):
    # so a mutant that moves take_guard past [1/6] reaches [2/6] instead of stopping at the SELinux step
    monkeypatch.setattr(dg, 'permissive_guarded', lambda adb, log=print: True)
    monkeypatch.setattr(dg, 'watchdog_cgroup', lambda adb, log=print, warn=None: 'outside')
    with pytest.raises(dg.TmpRefused):
        if kind == 'deploy':
            dg.deploy(adb, log=lambda s: None)
        else:
            dg.uninstall(adb, log=lambda s: None)


@pytest.mark.parametrize('kind', ['deploy', 'uninstall'])
def test_t3_refused_run_sends_nothing_to_undo(kind, monkeypatch):
    adb = RefusingAdb()
    refused(kind, adb, monkeypatch)
    # D13: a dd read of /dev/mem. fix-tmp-order round 3: TMP_PROBE creates, renames and removes only its own
    # probe file (.ggl_probe_<pid>); on a refusing unit that write is refused, nothing lands
    others = [c for c in adb.calls if c not in (dg.WD_STOP, D13_READS[1], dg.TMP_PROBE)]
    assert adb.calls.count(dg.WD_STOP) == 1
    assert [c for c in others if FORBIDDEN.search(c)] == []
    assert [c for c in others if re.search(r'\brm\b|\bkill\b|pkill', c)] == []
    assert adb.devmem_writes() == [] and adb.wd_starts == 0
    # the launcher's stop_once acts only on these three; all false = it sends nothing after the refusal
    assert not any(dg.SESSION.get(k) for k in ('receiver_started', 'selinux_wrote', 'unrestorable'))


# -- T4 (S1-b): an unreadable SELinux state is doubt, not enforcing ------------------------------------

KNOWN_ADDR = dg.KNOWN_BUILDS['01.00.1400']
STARTS_KILLS = re.compile(r'\bstart\b|\bkill\b|pkill|setenforce|remount')


@pytest.mark.parametrize('out, want', [('Enforcing\n1\n', 'enforcing'), ('Permissive\n0\n', 'permissive'),
                                       ('1\n', 'enforcing'), ('Enforcing\n0\n', None), ('', None),
                                       ('adb timed out after 60 s', None), ('10\n', None),
                                       ('cat: enforce: Permission denied 0\n', None), ('permissive\n', 'permissive')])
def test_t4_selinux_read_whole_lines(out, want):
    adb = FakeAdb(handlers=[(r'^getenforce 2>/dev/null; cat ', lambda m: out)])
    assert dg.selinux_read(adb) == want


def doubt_adb(answer):
    adb = FakeAdb(props={'ro.product.device': 'e3t_zv902'},
                  mem={KNOWN_ADDR + i: b for i, b in enumerate([0x00, 0x01, 0x07, 0x01])},
                  handlers=[(r'^getenforce 2>/dev/null; cat ', lambda m: answer)])
    return adb


@pytest.mark.parametrize('answer', ['', 'adb timed out after 60 s', 'getenforce: Permission denied\n'])
def test_t4_refused_reads_keep_the_restore_owed(answer, monkeypatch):
    baseline = doubt_adb(answer)
    dg.restore_stock_ui(baseline, log=lambda s: None)      # what it sends today for the same goggles state
    allowed = [dg.WD_STOP, 'busybox pkill -9 eyepiece_bridge 2>/dev/null'] + \
        [c for c in baseline.calls if STARTS_KILLS.search(c)]
    monkeypatch.setitem(dg.SESSION, 'selinux_addr', KNOWN_ADDR)
    monkeypatch.setitem(dg.SESSION, 'selinux_wrote', True)
    adb = doubt_adb(answer)
    lines = []
    assert dg.stop_receiver(adb, log=lines.append) == 'ended'
    assert dg.SESSION['selinux_wrote'] is True
    assert 'could not be read' in '\n'.join(lines) and 'RECOVERY-TEXT' in '\n'.join(lines)
    first = len(adb.calls)
    dg.stop_receiver(adb, log=lines.append)              # stop_once runs it again: selinux_wrote is still True
    for part in (adb.calls[:first], adb.calls[first:]):
        assert [c for c in part if STARTS_KILLS.search(c)] == allowed
    assert adb.devmem_writes() == [] and not any('/dev/mem' in c and 'of=' in c for c in adb.calls)
    assert '\n'.join(lines).count('RECOVERY-TEXT') == 2


# -- T7: other push errors go the old way -------------------------------------------------------------

@pytest.mark.parametrize('msg', ['push a -> b failed: adb timed out after 120 s',
                                 'push a -> b failed: adb: error: no devices/emulators found'])
def test_t7_other_push_errors_unchanged(msg):
    adb = RefusingAdb(push_error=msg)
    lines = []
    with pytest.raises(RuntimeError) as ei:
        dg.deploy(adb, log=lines.append)
    assert not isinstance(ei.value, dg.TmpRefused) and str(ei.value) == msg
    assert after_push(adb) == [] and dg.H8_HEADER not in '\n'.join(lines)


# -- T5a (S1-d): the two texts a person reads at the refusal ---------------------------------------------

SUMMARY = 'shell context u:r:su:s0; /data/local/tmp statable no; enforce readable no; fingerprint x; firmware y'
CAUSE = re.compile(r'because|caused|due to|the cause|selinux (is|blocks|block|refused|denied|stopped)|'
                   r'it is selinux', re.I)


def texts():
    return {'setup': dg.TMP_REFUSED_TEXT.format(summary=SUMMARY),
            'uninstall': dg.UNINSTALL_TMP_REFUSED_TEXT.format(summary=SUMMARY)}


@pytest.mark.parametrize('kind', ['setup', 'uninstall'])
def test_t5a_texts_say_what_this_run_did(kind):
    import test_start_notice as tone
    text = texts()[kind]
    low = text.lower()
    assert 'refused the first file' in low and '/data/local/tmp' in text
    assert SUMMARY in text and 'report file' in low and 'would otherwise ask you to type' in low
    assert 'service mode stays on until you switch the goggles off' in low
    assert 'run this program again' not in low and 'again' not in low                         # A8
    assert 'fixed' not in low.split() and 'works' not in low.split()
    for m in re.finditer(r'nothing', low):                                                     # A8
        assert 'this run' in low[max(0, m.start() - 20):m.start()]
    assert 'nothing changed' not in low and not CAUSE.search(text)                             # A7
    assert [b for b in tone.BANNED if b in low] == []
    assert not any(rx.search(text) for rx in (tone.LATENCY_NUMBER, tone.SHOUTING, tone.FUTURE_DATE))
    assert '{' not in text and '}' not in text
    if kind == 'setup':                                                                        # A5
        assert 'this run installed nothing' in low and 'did not change selinux or /vendor' in low
        assert 'earlier version' in low and 'not touched' in low
    else:                                                                                      # A4
        assert 'this run removed nothing' in low and 'still in /vendor/natartos' in low


def test_t5a_cause_check_catches_a_planted_cause():
    assert CAUSE.search('The upload was refused because SELinux blocks it.')
    assert CAUSE.search('It is SELinux.')
    assert not CAUSE.search('It did not change SELinux or /vendor.')


# -- T6 (S1-e): a push error names the local file, never its folder --------------------------------------

@pytest.mark.parametrize('local', [r'C:\Users\Jane Doe\AppData\Local\Temp\_MEI123\dist\natartos_watchdog.sh',
                                   'C:/Users/Jane Doe/AppData/Local/Temp/_MEI123/dist/natartos_watchdog.sh'])
def test_t6_push_error_has_no_local_folder(local, monkeypatch):
    import subprocess
    adb = dg.Adb('adb-simulated', serial='S1')
    seen = []

    def run(args, timeout=60, targeted=True):
        seen.append(args)
        err = (f"adb: error: cannot stat '{local}': Permission denied\n"
               'adb: error: stat failed when trying to push to /data/local/tmp/natartos_watchdog.sh.tmp: '
               'Permission denied\n')
        return subprocess.CompletedProcess(args, 1, '', err)
    monkeypatch.setattr(adb, '_run', run)
    with pytest.raises(RuntimeError) as ei:
        adb.push(local, '/data/local/tmp/natartos_watchdog.sh.tmp')
    msg = str(ei.value)
    assert seen == [['push', local, '/data/local/tmp/natartos_watchdog.sh.tmp']]   # adb still gets the full path
    assert 'Jane Doe' not in msg and 'Users' not in msg and '_MEI123' not in msg
    assert msg.startswith('push natartos_watchdog.sh -> /data/local/tmp/natartos_watchdog.sh.tmp failed:')
    assert 'Permission denied' in msg                                       # take_guard still sees the refusal
