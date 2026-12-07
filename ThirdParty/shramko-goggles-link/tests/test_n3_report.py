"""Lane n3-a: --experimental-n3-report, a read-only N3 readiness report over an adb connection that already exists.

Fake adb only (tests/fake_adb.py); nothing here reaches USB, adb or goggles. Not confirmed on goggles.
"""
import re
import shlex
import sys
import types

import pytest

import device_profiles
import n3_report as nr
import shramko_goggles_link as sl
from fake_adb import FakeAdb
from test_launcher_131 import Stop, rig  # noqa: F401 - rig is a fixture

N3_USB = [('GogglesN3-FAKE01', 'zv300')]
SERIAL = '9Z3QK7M2X81F0A'
MAC = 'a4:c1:38:0f:22:7e'

# The brief's read-only set, written here independently of the module (the walk must not trust the module).
READ_ONLY = {'getprop', 'getenforce', 'mount', 'df', 'ls', 'ps', 'uname', 'cat', 'id', 'sha256sum'}
WRITING_WORDS = {'su', 'setprop', 'setenforce', 'rm', 'push', 'install', 'mv', 'cp', 'dd', 'touch', 'chmod', 'chown',
                 'mkdir', 'kill', 'pkill', 'reboot', 'devmem', 'echo', 'tee', 'sh', 'busybox', 'start', 'stop',
                 'remount', 'rw', 'ln', 'insmod', 'svc', 'am', 'pm', 'settings', 'write', 'sync'}
WRITE_CHARS = set('>|;&`$(){}\n\r*?\\')

# 1.4.0 texts (v1.4.0:shramko_goggles_link.py, not_goggles3_text / refuse_service_mode) for an N3, verbatim.
TEXT_140_PNP = ('DJI Goggles N3 found on USB. It is not a DJI Goggles 3, so this program leaves it as it is.\n'
                '  This version works with DJI Goggles 3 (zv902) only. Nothing was sent to it and its USB driver was '
                'not changed.\n'
                '  If a Goggles 3 is connected too, run again with --goggles <its name> (see --selfcheck).')
TEXT_140_SERVICE = ('DJI Goggles N3 found on USB. It is not supported yet, so this program left it as it is:\n'
                    '  no service mode, nothing changed on the device. This version works with DJI Goggles 3 (zv902) '
                    'only.\n'
                    '  Goggles N3 is not supported; the research is here: '
                    'https://github.com/AndriiShramko/shramko-goggles-link/issues/7')

# What a Goggles-3-like device would answer (values our code relies on); the N3 may differ, that is the point.
G3_LIKE = {
    'getprop ro.product.device': 'fake_zv300\n',     # r22 F1: only a model naming zv300 is read further
    'getprop ro.product.cpu.abi': 'arm64-v8a\n',
    'uname -a': 'Linux localhost 4.9.118 #1 SMP PREEMPT %s aarch64\n' % MAC,
    'cat /proc/cpuinfo': 'Processor\t: AArch64 Processor rev 4 (aarch64)\nCPU architecture: 8\nSerial\t\t: %s\n' % SERIAL,
    'getprop': '[ro.serialno]: [%s]\n[ro.build.version.sdk]: [28]\n[ro.dji.version]: [01.00.1400]\n' % SERIAL,
    'getenforce': 'Enforcing\n',
    'cat /sys/fs/selinux/enforce': '1\n',
    'cat /proc/iomem': 'cat: /proc/iomem: Permission denied\n',
    'ls -la /dev/mem': 'crw------- 1 root root 1, 1 2020-01-01 00:00 /dev/mem\n',
    'id': 'uid=0(root) gid=0(root) groups=0(root) context=u:r:su:s0\n',
    'getprop init.svc.dji_glasses': 'running\n',
    'ps -A': 'USER PID PPID VSZ RSS WCHAN ADDR S NAME\nroot 1 0 0 0 0 0 S init\nroot 2 0 0 0 0 0 S kthreadd\n'
             'root 900 1 0 0 0 0 S dji_glasses\n',
    'mount': '/dev/block/by-name/vendor on /vendor type ext4 (ro,seclabel,relatime)\n'
             'none on /acct type cgroup (rw,nosuid,nodev,noexec,relatime,cpuacct)\n',
    'df -k /vendor': 'Filesystem 1K-blocks Used Available Use% Mounted on\n/dev/block/by-name/vendor 300000 200000 '
                     '100000 67% /vendor\n',
    'ls -lad /data/local/tmp': 'drwxrwx--x 2 shell shell 4096 2020-01-01 00:00 /data/local/tmp\n',
    'df -k /data/local/tmp': 'Filesystem 1K-blocks Used Available Use% Mounted on\n/dev/block/dm-0 900000 100000 '
                             '800000 12% /data\n',
    'ls -lad /vendor/natartos': 'ls: /vendor/natartos: No such file or directory\n',
    'ls -la /system/bin/linker64': '-rwxr-xr-x 1 root shell 1 2020-01-01 00:00 /system/bin/linker64\n',
    'cat /proc/net/tcp': '  sl  local_address rem_address   st tx_queue rx_queue\n',
}


class N3Adb(FakeAdb):
    """FakeAdb with an `adb devices` row and answers per exact command (anything else: '')."""

    def __init__(self, rows, answers=None):
        answers = dict(G3_LIKE if answers is None else answers)
        super().__init__(handlers=[(r'^(.*)$', lambda m: answers.get(m.group(1), ''))])
        self.rows = rows
        self.listed = 0
        self.serial = None
        self.transport = None

    def devices(self):
        self.listed += 1
        return self.rows


def _run(usb=N3_USB, rows=((SERIAL, 'device', 'product:wm_n3 transport_id:4'),), answers=None, ask='y',
         tmp_path=None, made=None):
    said, asked = [], []
    adb = N3Adb(list(rows), answers)

    def make_adb():
        if made is not None:
            made.append(1)
        return adb

    def ask_fn(q):
        asked.append(q)
        return ask

    ctx = {'arch': 'aarch64', 'sums': {}, 'need_kb': 5000, 'tmp_kb': 1024, 'known_builds': {'01.00.1400': 1}}
    rc, path = nr.run(usb, make_adb, ask_fn, said.append, '1.5.0-test', ctx=ctx, folder=tmp_path, now=0,
                      **({'server_check': lambda adb: None} if 'server_check' in nr.run.__kwdefaults__ else {}))
    return types.SimpleNamespace(rc=rc, path=path, said=said, asked=asked, adb=adb)


# -- whitelist walk ---------------------------------------------------------------------------------------------

def test_every_command_in_the_table_is_read_only():
    assert len(nr.CHECKS) >= 20
    for chk in nr.CHECKS:
        cmd = chk.cmd
        assert not (set(cmd) & WRITE_CHARS), (chk.key, cmd)
        words = shlex.split(cmd)
        assert words[0] in READ_ONLY, (chk.key, cmd)
        assert not (set(words) & WRITING_WORDS), (chk.key, cmd)
        assert '-o' not in words and not any(w.startswith('-') and 'o' in w and words[0] == 'mount' for w in words)
        if words[0] == 'sha256sum':
            assert all(w in nr.OUR_FILES for w in words[1:]), cmd
        assert nr.command_problems(cmd) == [], (chk.key, cmd)


def test_our_files_are_the_install_targets():
    import deploy_goggles3 as dg
    assert set(nr.OUR_FILES) == set(dg.REMOTE.values())


@pytest.mark.parametrize('cmd', ['mount -o remount,rw /vendor', 'getprop > /data/local/tmp/x', 'setprop a b',
                                 'setenforce 0', 'ls -la /x; rm -rf /x', 'cat /proc/version | tee /data/x',
                                 'su -c id', 'sha256sum /system/bin/sh', 'rm -f /vendor/natartos', 'push a b',
                                 'install x.apk', 'cat /data/local/tmp/x', 'ls -la $(echo /)', 'df -k /vendor >x',
                                 'getprop ro.a ro.b', 'id\nreboot'])
def test_the_validator_refuses_writes_and_metacharacters(cmd):
    assert nr.command_problems(cmd)


def test_only_whitelisted_commands_reach_adb_each_once(tmp_path):
    r = _run(tmp_path=tmp_path)
    assert r.rc == 0
    assert r.adb.calls, 'no reads'
    assert len(r.adb.calls) == len(set(r.adb.calls)) == len({c.cmd for c in nr.CHECKS})
    for c in r.adb.calls:
        assert nr.command_problems(c) == [], c


# -- the N3 path --------------------------------------------------------------------------------------------------

def test_n3_with_no_adb_device_says_one_calm_line_and_reads_nothing(tmp_path):
    r = _run(rows=[], tmp_path=tmp_path)
    assert r.rc == 0 and r.path is None
    assert r.said[-1] == nr.NO_ADB
    assert 'does not open adb' in nr.NO_ADB
    assert r.adb.calls == [] and r.adb.listed == 1
    assert list(tmp_path.iterdir()) == []


def test_offline_or_unauthorized_rows_are_no_device(tmp_path):
    r = _run(rows=[(SERIAL, 'unauthorized', ''), ('X1', 'offline', '')], tmp_path=tmp_path)
    assert r.said[-1] == nr.NO_ADB and r.adb.calls == []


def test_consent_comes_before_the_first_adb_command_and_no_means_nothing(tmp_path):
    made = []
    r = _run(ask='', tmp_path=tmp_path, made=made)
    assert r.said[0] == nr.CONSENT and r.asked == [nr.ASK]
    assert 'writes nothing' in nr.CONSENT.replace('Nothing is written', 'writes nothing') and 'not supported' in nr.CONSENT
    assert r.said[-1] == nr.STOPPED and made == [] and r.adb.listed == 0 and r.rc == 0


def test_report_first_line_verdicts_and_file(tmp_path):
    r = _run(tmp_path=tmp_path)
    text = r.path.read_text(encoding='utf-8')
    first = text.splitlines()[0]
    assert first == nr.TITLE % '1.5.0-test'
    assert 'N3 readiness report, read-only, nothing was written to the goggles' in first
    assert r.path.parent == tmp_path and r.path.name.startswith('n3-readiness-')
    assert r.said[:len(text.splitlines())][-1] == text.splitlines()[-1] or text.splitlines()[-1] in r.said
    verdict = {m.group(1): m.group(2) for m in re.finditer(r'^\s*\d+\. (\S+)\s+(.+)$', text, re.M)}
    assert verdict['model'] == 'DIFFERS'                       # wm_n3_fake is not e3t_zv902
    for key in ('abi', 'kernel', 'cpu', 'firmware', 'selinux', 'selinux_file', 'iomem', 'devmem', 'root', 'context',
                'glasses_svc', 'glasses_ps', 'vendor_dm', 'vendor_ro', 'acct', 'vendor_free', 'tmp_dir', 'tmp_free',
                'ours_dir', 'linker', 'net_tcp'):
        assert verdict[key] == nr.SAME, (key, verdict[key])
    for key in ('busybox', 'tools', 'libs', 'glasses_bin'):    # no answer from the fake: nothing concluded
        assert verdict[key] in (nr.UNKNOWN, 'DIFFERS'), key
    assert verdict['glasses_bin'] == nr.UNKNOWN


def test_differences_are_reported_not_hidden(tmp_path):
    answers = dict(G3_LIKE, **{'getenforce': 'Permissive\n',
                               'mount': '/dev/block/dm-3 on /vendor type ext4 (ro)\n',
                               'getprop ro.product.cpu.abi': 'armeabi-v7a\n',
                               'ls -la /system/bin/dji_glasses': 'ls: /system/bin/dji_glasses: No such file or directory\n'})
    r = _run(answers=answers, tmp_path=tmp_path)
    text = r.path.read_text(encoding='utf-8')
    verdict = {m.group(1): m.group(2) for m in re.finditer(r'^\s*\d+\. (\S+)\s+(.+)$', text, re.M)}
    assert verdict['selinux'] == verdict['vendor_dm'] == verdict['abi'] == verdict['glasses_bin'] == 'DIFFERS'
    assert verdict['acct'] == 'DIFFERS'
    assert '/dev/block/dm-3 on /vendor' in text


# -- refusals before any adb command -----------------------------------------------------------------------------

@pytest.mark.parametrize('usb', [[('Goggles3-753XN9N702FSPF', 'zv902')], [('GogglesIntegra-1', 'zv901')],
                                 [('DJI-unknown', None)], [], None,
                                 [('GogglesN3-A', 'zv300'), ('Goggles3-B', 'zv902')],
                                 [('GogglesN3-A', 'zv300'), ('GogglesN3-B', 'zv300')]])
def test_anything_but_one_n3_is_refused_before_any_adb_command(usb, tmp_path):
    made = []
    r = _run(usb=usb, tmp_path=tmp_path, made=made)
    assert r.rc == 1 and r.path is None
    assert made == [] and r.asked == [] and r.adb.listed == 0 and r.adb.calls == []


def test_adb_device_of_another_model_is_refused(tmp_path):
    r = _run(rows=[(SERIAL, 'device', 'product:e3t_zv902 device:e3t_zv902 transport_id:2')], tmp_path=tmp_path)
    assert r.rc == 1 and r.adb.calls == [] and 'DJI Goggles 3' in r.said[-1]
    r = _run(answers=dict(G3_LIKE, **{'getprop ro.product.device': 'e3t_zv902\n'}), tmp_path=tmp_path)
    assert r.rc == 1 and r.adb.calls == ['getprop ro.product.device'] and r.path is None


def test_two_adb_devices_are_refused(tmp_path):
    r = _run(rows=[(SERIAL, 'device', ''), ('X2', 'device', '')], tmp_path=tmp_path)
    assert r.rc == 1 and r.said[-1] == nr.ADB_MANY and r.adb.calls == []


def test_launcher_refuses_a_goggles3_with_the_flag_before_adb(rig, monkeypatch):  # noqa: F811 - pytest fixture
    monkeypatch.setattr(nr, 'usb_devices', lambda: [('Goggles3-753XN9N702FSPF', 'zv902')])
    from test_launcher_131 import FakeGuard
    rig.answers.append(FakeGuard())
    assert rig.main('--experimental-n3-report') == 1
    assert not [c for c in rig.calls if c in ('Adb', 'find_adb', 'reach_service_mode') or c.startswith('winpnp.')]
    assert any('only for a DJI Goggles N3' in o for o in rig.out)


# -- without the flag nothing changes ---------------------------------------------------------------------------

def test_refusal_texts_for_an_n3_are_those_of_1_4_0():
    assert sl.not_goggles3_text('GogglesN3-FAKE01', 'zv300') == TEXT_140_PNP
    with pytest.raises(sl.Fatal) as e:
        sl.refuse_service_mode({'refused': True, 'device_id': 'e3t_zv300'})
    assert str(e.value) == TEXT_140_SERVICE
    assert device_profiles.lookup('zv300').path == 'refused'


def test_plain_run_never_enters_the_n3_mode(rig, monkeypatch):  # noqa: F811 - pytest fixture
    entered = []
    monkeypatch.setattr(sl, 'n3_report_mode', lambda: entered.append(1) or 0)

    def stop(options):
        raise Stop()
    monkeypatch.setattr(sl, 'tune_before_goggles', stop)
    from test_launcher_131 import FakeGuard
    rig.answers.append(FakeGuard())
    monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py'])
    with pytest.raises(Stop):
        sl.main()
    assert entered == []
    assert sl.check_argv(['--experimental-n3-report']) is None


# -- masking -----------------------------------------------------------------------------------------------------

def test_serials_and_mac_are_masked_in_file_and_on_screen(tmp_path):
    r = _run(tmp_path=tmp_path)
    text = r.path.read_text(encoding='utf-8')
    screen = '\n'.join(r.said)
    for secret in (SERIAL, MAC, MAC.upper()):
        assert secret not in text and secret not in screen
    assert 'adb device: h:' in text
    assert re.search(r'h:[0-9a-f]{8}', text.split('kernel', 1)[1])


def test_mask_hides_serial_properties_and_macs():
    import feedback
    ctx = feedback.make_ctx(env={}, full_name='', hostname='')
    out = nr.mask('[ro.serialno]: [abc123def]\n[ro.boot.wifimac]: [%s]\nmac %s' % (MAC, MAC.upper()), ctx)
    assert 'abc123def' not in out and MAC not in out and MAC.upper() not in out
    assert out.count('h:') == 3
