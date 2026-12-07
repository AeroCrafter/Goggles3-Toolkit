"""Review 22 (device-safety adversary) of lane n3-a: holes found in 4aa3e94, one test each.

Fake adb and a local fake socket only; nothing here reaches USB, a real adb server or goggles.
"""
import re
import socket
import threading

import n3_report as nr
from test_n3_report import G3_LIKE, N3_USB, SERIAL, N3Adb, _run


# F1: a phone with USB debugging (or any non-N3 adb device) listed alone while an N3 sits on USB without adb.
def test_a_device_whose_model_does_not_name_an_n3_gets_only_the_model_read(tmp_path):
    answers = dict(G3_LIKE, **{'getprop ro.product.device': 'sunfish\n'})
    r = _run(rows=[('PHONE0001', 'device', 'product:sunfish model:Pixel_4a device:sunfish transport_id:3')],
             answers=answers, tmp_path=tmp_path)
    assert r.adb.calls == ['getprop ro.product.device']
    assert r.rc == 1 and r.path is None
    assert any('sunfish' in s and 'Nothing more was read' in s for s in r.said)


# F2: an adb server of another program (another version) must not be killed and restarted by our `adb devices`.
def _run_with_server(monkeypatch, tmp_path, running, mine):
    monkeypatch.setattr(nr, 'adb_server_version', lambda *a, **k: running)
    monkeypatch.setattr(nr, 'client_version', lambda *a, **k: mine)
    adb = N3Adb([(SERIAL, 'device', 'transport_id:4')])
    said = []
    ctx = {'arch': 'aarch64', 'sums': {}, 'need_kb': 5000, 'tmp_kb': 1024, 'known_builds': {}}
    rc, path = nr.run(N3_USB, lambda: adb, lambda q: 'y', said.append, '1.5.0-test', ctx=ctx, folder=tmp_path, now=0)
    return rc, path, adb, said


def test_a_running_adb_server_of_another_version_is_left_alone(monkeypatch, tmp_path):
    rc, path, adb, said = _run_with_server(monkeypatch, tmp_path, running=39, mine=41)
    assert adb.listed == 0 and adb.calls == []
    assert rc == 1 and path is None
    assert any('leaves it alone' in s for s in said)


def test_the_same_version_or_no_server_goes_on(monkeypatch, tmp_path):
    for running in (41, None):
        rc, path, adb, said = _run_with_server(monkeypatch, tmp_path, running=running, mine=41)
        assert adb.listed == 1 and rc == 0 and path is not None


def test_server_version_is_read_with_host_version_only():
    srv = socket.socket()
    srv.bind(('127.0.0.1', 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    got = []

    def serve():
        c, _ = srv.accept()
        got.append(c.recv(64))
        c.sendall(b'OKAY00040029')
        c.close()
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    assert nr.adb_server_version(port) == 41
    t.join(5)
    srv.close()
    assert got == [b'000chost:version']
    assert nr.adb_server_version(port) is None      # nothing listens any more


# F3: terminal escape sequences in device output must not reach the console or the file raw.
def test_terminal_escapes_from_the_device_never_reach_the_screen_or_the_file(tmp_path):
    evil = '\x1b]0;owned\x07\x1b[2J\x9b31m'
    answers = dict(G3_LIKE, **{'getenforce': 'Enforcing%s\n' % evil, 'uname -a': 'Linux %s aarch64\n' % evil})
    r = _run(answers=answers, tmp_path=tmp_path)
    assert r.rc == 0
    text = r.path.read_text(encoding='utf-8')
    for ch in '\x1b\x07\x9b':
        assert ch not in text
        assert not any(ch in s for s in r.said)


# -- minors of review 22, closed by lead 22's brief (brief22-n3-minors) ---------------------------------------------

def _verdicts(text):
    return {m.group(1): m.group(2) for m in re.finditer(r'^\s*\d+\. (\S+)\s+(.+)$', text, re.M)}


# m2: a read that failed (adb timeout, adb error, empty answer) is "unknown" with the reason, never "differs".
def test_a_failed_read_is_unknown_with_the_reason_never_differs(tmp_path):
    answers = dict(G3_LIKE, **{'mount': 'error: device offline\n',
                               'getprop init.svc.dji_glasses': '',
                               'ls -la /system/bin/dji_glasses': 'adb: error: closed\n',
                               'cat /proc/net/tcp': 'adb timed out after 20 s'})     # last read: nothing after it
    r = _run(answers=answers, tmp_path=tmp_path)
    text = r.path.read_text(encoding='utf-8')
    v = _verdicts(text)
    for key in ('vendor_dm', 'vendor_ro', 'acct', 'glasses_svc', 'glasses_bin', 'net_tcp'):
        assert v[key] == 'unknown', (key, v[key])
    assert 'read failed: error: device offline' in text and 'read failed: adb timed out after 20 s' in text
    assert 'read failed: empty answer' in text


class ClockAdb(N3Adb):
    """N3Adb on a fake clock: every read costs `step` s; from the `hang_from`-th read on, the device stays silent
    for the whole timeout (as Adb._run reports it)."""

    def __init__(self, step, hang_from=None):
        super().__init__([(SERIAL, 'device', 'transport_id:4')])
        self.t, self.step, self.hang_from, self.timeouts = 0.0, step, hang_from, []

    def clock(self):
        return self.t

    def shell(self, cmd, check=False, timeout=60):
        self.timeouts.append(timeout)
        if self.hang_from is not None and len(self.timeouts) >= self.hang_from:
            self.t += timeout
            self.calls.append(cmd)
            return 'adb timed out after %d s' % timeout
        self.t += self.step
        return super().shell(cmd, timeout=timeout)


def _run_clocked(adb, tmp_path):
    said = []
    ctx = {'arch': 'aarch64', 'sums': {}, 'need_kb': 5000, 'tmp_kb': 1024, 'known_builds': {}}
    rc, path = nr.run(N3_USB, lambda: adb, lambda q: 'y', said.append, '1.5.0-test', ctx=ctx, folder=tmp_path, now=0,
                      server_check=lambda a: None, clock=adb.clock)
    return rc, path, said


# m1: a slow device: one deadline for the whole report, progress at most every 10 s, the report still written.
def test_a_slow_device_meets_one_deadline_and_the_report_says_what_did_not_run(tmp_path):
    adb = ClockAdb(step=9)
    rc, path, said = _run_clocked(adb, tmp_path)
    assert rc == 0 and path is not None
    assert adb.t <= 90 + 1 and len(adb.calls) < 25
    progress = [s for s in said if s.startswith('Reading:')]
    assert progress and len(progress) <= 90 // 10
    text = path.read_text(encoding='utf-8')
    assert re.search(r'^Not run \(the 90 s limit of the report was reached\): .*net_tcp\.$', text, re.M)
    assert _verdicts(text)['net_tcp'] == 'unknown'


# m1: a device that stops answering costs one timeout, not 25 of them.
def test_a_device_that_stops_answering_costs_one_timeout(tmp_path):
    adb = ClockAdb(step=1, hang_from=3)
    rc, path, said = _run_clocked(adb, tmp_path)
    assert rc == 0 and path is not None
    assert len(adb.calls) == 3 and adb.t <= 2 + 20
    text = path.read_text(encoding='utf-8')
    assert 'Not run (the goggles stopped answering (a read timed out))' in text


def _first_sentence(text):
    return ' '.join(text.split()).split('. ')[0]


# m7: the consent says first that the program opens nothing on an N3, needs adb opened by the owner, and that the
# N3 is not supported.
def test_the_consent_first_sentence_says_opens_nothing_owner_opened_adb_not_supported():
    first = _first_sentence(nr.CONSENT)
    assert 'opens nothing on a DJI Goggles N3' in first
    assert 'owner has already opened adb' in first and 'himself' in first
    assert 'is not supported' in first


# m8: the instruction for owners, in the report and in the usage text, names version 1.5.0 or later.
def test_report_and_usage_name_version_1_5_0_or_later(tmp_path):
    import shramko_goggles_link as sl
    r = _run(tmp_path=tmp_path)
    assert '1.5.0 or later' in r.path.read_text(encoding='utf-8').splitlines()[2]
    usage = sl.usage()
    block = usage[usage.index('--experimental-n3-report'):].split('\n  --')[0]
    assert '1.5.0 or later' in block


# m3: the validator allows only the commands of the table, not everything its patterns would let through.
def test_the_validator_allows_only_commands_of_the_table():
    for cmd in ('cat /proc/kmsg', 'ls -la /data/data', 'df -k /sdcard', 'getprop persist.sys.timezone'):
        assert nr.command_problems(cmd), cmd


# m5: with ADB_SERVER_SOCKET set the server may be elsewhere than 127.0.0.1: left alone, no `adb devices`.
def test_adb_server_socket_in_the_environment_is_left_alone(monkeypatch):
    monkeypatch.setenv('ADB_SERVER_SOCKET', 'tcp:192.0.2.1:5037')
    monkeypatch.setattr(nr, 'adb_server_version', lambda *a, **k: None)
    assert 'leaves it alone' in (nr.server_problem(object()) or '')


def test_a_failed_model_read_stops_with_the_reason(tmp_path):
    answers = dict(G3_LIKE, **{'getprop ro.product.device': 'adb timed out after 20 s'})
    r = _run(answers=answers, tmp_path=tmp_path)
    assert r.adb.calls == ['getprop ro.product.device'] and r.rc == 1 and r.path is None
    assert any('gave no answer of the device' in s and 'timed out' in s for s in r.said)
