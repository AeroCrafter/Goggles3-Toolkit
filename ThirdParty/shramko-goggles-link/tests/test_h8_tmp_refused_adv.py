"""Device-safety adversary of lane t3-c-h8-read (review chat 18): each test fails if a guard of the H8 read set
is removed. Fake adb only; nothing here talks to a device."""
import os
import re
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb
from test_h8_tmp_refused import D13_READS, RefusingAdb, expected_h8, after_push

D11 = re.compile(r'^cat /proc/[0-9]+/attr/current 2>&1$')


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def allowed(cmd):
    """The only strings the H8 code may send: the literal set, D11 from one pid, firmware_of's getprop."""
    return (cmd in {f'{c} 2>&1' for c in dg.H8_READS} or bool(D11.match(cmd)) or cmd == 'getprop 2>/dev/null'
            or cmd in D13_READS)        # fix-tmp-order E: selinux_candidates' two reads (D13)


class Hostile(FakeAdb):
    """Every H8 answer is hostile: shell metacharacters, huge, binary, NULs."""

    def __init__(self, pidof):
        super().__init__(props={'ro.serialno': 'SECRETSERIAL42'})
        self.pidof = pidof

    def shell(self, cmd, check=False, timeout=60):
        self.calls.append(cmd)
        if cmd.startswith('pidof adbd'):
            return self.pidof
        if cmd.startswith('getprop 2>'):
            return '[ro.serialno]: [SECRETSERIAL42]\n'
        return ('x' * 50 + '\x00\ufffd;rm -rf /\n') * 5000


@pytest.mark.parametrize('pidof', ['1; reboot\n', '$(reboot)', '12\n13\n', '../1', '1 2', '1\n', ' 7 \n'])
def test_hostile_answers_never_build_a_new_command(pidof):
    adb = Hostile(pidof)
    lines = []
    dg.tmp_refusal_report(adb, log=lines.append)
    assert adb.calls and all(allowed(c) for c in adb.calls), [c for c in adb.calls if not allowed(c)]
    assert len(adb.calls) <= len(dg.H8_READS) + 2 + len(D13_READS)    # each read once, no retry
    assert all(len(ln) < 200_000 for ln in lines)
    per_cmd = len(lines) / (len(dg.H8_READS) + 2)
    assert per_cmd <= dg.H8_MAX_LINES + 2                                # 5000-line answers capped at 40
    assert 'SECRETSERIAL42' not in '\n'.join(lines)
    body = [ln for ln in lines if not ln.startswith('      summary: ')]
    assert '\x00' not in '\n'.join(body)                                 # NULs dropped from every logged answer


def test_summary_has_no_nul():
    summary = dg.tmp_refusal_report(Hostile('1\n'), log=lambda s: None)
    assert '\x00' not in summary


def test_device_gone_mid_set_never_raises_and_never_retries():
    class Gone(RefusingAdb):
        def shell(self, cmd, check=False, timeout=60):
            if len(self.calls) > 3:
                self.calls.append(cmd)
                raise OSError('device vanished')
            return super().shell(cmd, check=check, timeout=timeout)
    adb = Gone()
    lines = []
    summary = dg.tmp_refusal_report(adb, log=lines.append)
    assert 'firmware' in summary
    assert len(adb.calls) == len(adb.calls and set(adb.calls))           # no command sent twice
    assert sum('read failed' in ln for ln in lines) >= len(dg.H8_READS) - 4


def test_budget_no_command_starts_after_the_cap(monkeypatch):
    clock = {'t': 0.0}
    monkeypatch.setattr(dg.time, 'monotonic', lambda: clock['t'])

    bad = []                                    # recorded, not asserted: the report swallows exceptions

    class Slow(RefusingAdb):
        def shell(self, cmd, check=False, timeout=60):
            if clock['t'] >= dg.H8_BUDGET_S or timeout > dg.H8_TIMEOUT_S:
                bad.append((clock['t'], cmd, timeout))
            clock['t'] += timeout                                          # every read hangs to its timeout
            return super().shell(cmd, check=check, timeout=timeout)
    adb = Slow()
    lines = []
    dg.tmp_refusal_report(adb, log=lines.append)
    assert bad == []
    assert clock['t'] <= dg.H8_BUDGET_S                                   # the last read is cut to the cap (m1)
    assert any('skipped' in ln for ln in lines)


def test_answer_lines_are_capped_in_length():
    class Long(RefusingAdb):
        def shell(self, cmd, check=False, timeout=60):
            if cmd.endswith(' 2>&1'):
                self.calls.append(cmd)
                return 'Cap' + 'y' * 100_000 + ' /data\n'
            return super().shell(cmd, check=check, timeout=timeout)
    lines = []
    dg.tmp_refusal_report(Long(), log=lines.append)
    assert lines and max(len(ln) for ln in lines) <= dg.H8_MAX_COLS + 200   # m3: no 100 kB line in the log


@pytest.mark.parametrize('err', [
    'stat failed when trying to push to /data/local/tmp/natartos_watchdog.sh.tmp: Permission denied',
    "adb: error: failed to copy 'natartos_watchdog.sh' to '/data/local/tmp/natartos_watchdog.sh': "
    "remote couldn't create file: Permission denied",
])
def test_remote_refusal_wordings_still_count(err):
    adb = RefusingAdb(push_error=err)
    with pytest.raises(dg.TmpRefused):
        dg.deploy(adb, log=lambda s: None)


@pytest.mark.parametrize('product', ['e3t_zv901', 'wa530', ''])
def test_no_read_set_on_a_device_that_is_not_goggles3(product):
    adb = RefusingAdb()
    adb.props['ro.product.device'] = product
    with pytest.raises((dg.VendorRefused, SystemExit)):
        dg.deploy(adb, log=lambda s: None)
    assert not any(c.endswith(' 2>&1') for c in adb.calls)
    assert not any(c.startswith('push ') for c in adb.calls)


def test_refused_run_leaves_nothing_owed_and_no_watchdog():
    adb = RefusingAdb()
    with pytest.raises(dg.TmpRefused) as ei:
        dg.deploy(adb, log=lambda s: None)
    assert dg.SESSION['selinux_wrote'] is False and dg.SESSION['blocked'] is False
    assert adb.wd_starts == 0 and adb.devmem_writes() == []
    assert after_push(adb) == expected_h8()                              # reads only after the refusal
    assert 'Users' not in str(ei.value) and 'SECRETSERIAL42' not in str(ei.value)


def test_refusal_only_on_permission_denied():
    adb = RefusingAdb(push_error='push a -> b failed: adb: error: failed to copy: remote No space left on device')
    with pytest.raises(RuntimeError) as ei:
        dg.deploy(adb, log=lambda s: None)
    assert not isinstance(ei.value, dg.TmpRefused) and after_push(adb) == []


def test_scan_report_reads_firmware_once():
    adb = RefusingAdb()
    adb.handlers.append((r'cat /proc/iomem', lambda m: ''))
    dg.scan_report(adb, log=lambda s: None)
    assert adb.calls.count('getprop 2>/dev/null') == 1                   # no second raw getprop dump
    h8 = [c for c in adb.calls if c.endswith(' 2>&1')]
    assert all(allowed(c) for c in h8) and adb.devmem_writes() == []


# -- restore_enforcing doubt: speak when it must, stay silent when it can -------------------------------

KNOWN_ADDR = dg.KNOWN_BUILDS['01.00.1400']


def owed(answer):
    dg.SESSION.update(selinux_addr=KNOWN_ADDR, selinux_wrote=True)
    adb = FakeAdb(props={'ro.product.device': 'e3t_zv902'},
                  mem={KNOWN_ADDR + i: b for i, b in enumerate([0x00, 0x01, 0x07, 0x01])},
                  handlers=[(r'^getenforce 2>/dev/null; cat ', lambda m: answer)])
    lines = []
    dg.restore_enforcing(adb, log=lines.append)
    return '\n'.join(lines)


@pytest.mark.parametrize('answer', ['error: no devices/emulators found\n', 'error: device offline\n',
                                    'Enforcing\n0\n', 'adb timed out after 60 s'])
def test_doubt_speaks(answer):
    assert 'RECOVERY-TEXT' in owed(answer) and dg.SESSION['selinux_wrote'] is True


@pytest.mark.parametrize('answer', ['Enforcing\n1\n', 'adb: warning: x\nEnforcing\n', '1\n'])
def test_enforcing_stays_silent(answer):
    assert 'RECOVERY-TEXT' not in owed(answer) and dg.SESSION['selinux_wrote'] is False


# -- finding M1: a PC-side "Permission denied" is blamed on the goggles ------------------------------------

def test_local_permission_denied_is_not_a_goggles_refusal(monkeypatch):
    real = dg.Adb('adb-simulated', serial='S1')
    local = r'C:\Users\Jane\AppData\Local\Temp\_MEI1\goggles-mods\dist\natartos_watchdog.sh'
    monkeypatch.setattr(real, '_run', lambda args, timeout=60, targeted=True: subprocess.CompletedProcess(
        args, 1, '', f"adb: error: cannot stat '{local}': Permission denied\n"))
    adb = RefusingAdb()
    adb.push = real.push
    with pytest.raises(RuntimeError) as ei:
        dg.deploy(adb, log=lambda s: None)
    assert not isinstance(ei.value, dg.TmpRefused)
