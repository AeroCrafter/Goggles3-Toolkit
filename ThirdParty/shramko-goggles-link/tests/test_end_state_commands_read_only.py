"""Lane t3-d, stage d2: the read-only end-state reads from the goggles (`feedback.end_state`, ADV-19 B3, M1-M5).

Invariant: d2 adds NO command that writes to the goggles, changes their state, or runs before the stop is complete;
a refusal or a hang of any read never delays or changes the stop and never changes what the person is told about it.

Fakes only: no launcher start, no adb, no device, no network. Not confirmed on goggles.
"""
import io
import json
import re
import subprocess
import sys
import time

import pytest

import deploy_goggles3 as deploy
import feedback
import shramko_goggles_link as sl

FORBIDDEN = ('>', '|', ';', '&', 'rm', 'echo', 'setprop', 'kill', 'mount -o', '-c', 'push', 'setenforce', '/dev/mem')
GETPROP_KEYS = ('ro.product.device', 'init.svc.dji_glasses')
SECRETS = ('A1B2C3D4E5F6', 'a4:c1:38:5e:9f:10', 'MyHomeWifi', 'DJI_20261201_0007', '6F2A-19C3')
RAW = {
    feedback.READ_COMMANDS[0]: 'done\n',
    'getprop ro.product.device': 'e3t_zv902\n',
    'getprop init.svc.dji_glasses': 'running\n',
    feedback.READ_COMMANDS[3]: 'wd: watching\nwd: stop request -> acting\nwd: done ' + 'x' * 3000 + '\n',
    'pidof eyepiece_bridge dji_glasses': '1234\n',
    'cat /proc/uptime': '5123.45 10000.12\n',
    'getenforce': 'Enforcing\n',
    'id': 'uid=0(root) gid=0(root) groups=0(root) context=u:r:su:s0\n',
    'cat /proc/self/attr/current': 'u:r:su:s0\n',
    'ls -ld /data/local /data/local/tmp': ('drwxr-x--x 4 root root 4096 2026-12-04 10:00 /data/local\n'
                                           'drwxrwx--x 2 shell shell 4096 2026-12-04 10:00 /data/local/tmp\n'),
    'mount': ('/dev/block/dm-1 on /vendor type ext4 (ro,seclabel,relatime)\n'
              '/dev/block/vold/public:179,1 on /mnt/media_rw/6F2A-19C3 type vfat (rw,dirsync)\n'
              '/dev/block/dm-0 on / type ext4 (ro)\n'),
    'df /vendor /data': 'Filesystem 1K-blocks Used Available Use% Mounted on\n/dev/block/dm-1 300000 250000 50000 84% /vendor\n',
    'dmesg': ('[    0.000000] Kernel command line: console=ttyS0 androidboot.serialno=A1B2C3D4E5F6\n'
              '[   12.1] wlan: connected to SSID MyHomeWifi bssid a4:c1:38:5e:9f:10\n'
              '[   13.2] android_usb: serial A1B2C3D4E5F6\n'
              '[  100.1] audit: avc: denied { read } for pid=88 comm="dji_glasses" '
              'path="/storage/6F2A-19C3/DCIM/DJI_20261201_0007.MP4" dev="sda1" ino=12 scontext=u:r:x:s0\n'
              '[  101.1] audit: avc: denied { write } for pid=90 comm="eyepiece_bridge" name="fb_shared" '
              'dev="dm-5" ino=3 scontext=u:r:x:s0\n'
              '[  102.1] audit: avc: denied { open } for pid=91 comm="sh" path="/data/local/tmp/natartos.log" '
              'dev="dm-5" ino=4\n'),
}


class FakeAdb:
    """`deploy.Adb` shape: `_run(args, timeout)` and `shell(cmd, timeout)`; records every call with the time."""

    def __init__(self, outputs=None, state='device', transport='7', clock=None, delay=None, events=None):
        self.outputs = RAW if outputs is None else outputs
        self.state, self.transport, self.clock, self.delay = state, transport, clock, delay
        self.calls, self.events = [], events if events is not None else []

    def _run(self, args, timeout=60, targeted=True):
        self.calls.append(('run', tuple(args), timeout))
        self.events.append('adb')
        ok = self.state == 'device'
        return subprocess.CompletedProcess(args, 0 if ok else 1, self.state + '\n' if ok else '',
                                           '' if ok else 'error: device %s' % self.state)

    def shell(self, cmd, check=False, timeout=60):
        self.calls.append(('shell', cmd, timeout))
        self.events.append('adb')
        if self.delay is not None:
            d = self.delay(cmd, timeout)
            if self.clock is not None:
                self.clock.t += d
            else:
                time.sleep(d)
            if d >= timeout:
                return 'adb timed out after %d s' % timeout
        out = self.outputs.get(cmd, '')
        return out() if callable(out) else out


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _up(*a, **k):
    return True


def _free_port():
    import socket
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture(autouse=True)
def no_real_adb_server(monkeypatch):
    """Review 20 R1: no d2 test may depend on an adb server of this PC. The port points at a free port and
    ADB_SERVER_SOCKET is unset, so a real probe finds nothing whether or not a server listens on 5037."""
    monkeypatch.setenv('ANDROID_ADB_SERVER_PORT', str(_free_port()))
    monkeypatch.delenv('ADB_SERVER_SOCKET', raising=False)


def _shells(adb):
    return [c for c in adb.calls if c[0] == 'shell']


def _violations(commands):
    bad = []
    for cmd in commands:
        c = cmd.replace('2>&1', '')
        for f in FORBIDDEN:
            hit = re.search(r'(^|\s)%s(\s|$)' % re.escape(f), c) if f.isalpha() or f.startswith('-') else f in c
            if hit:
                bad.append((cmd, f))
        if cmd.startswith('getprop') and (len(cmd.split()) != 2 or cmd.split()[1] not in GETPROP_KEYS):
            bad.append((cmd, 'getprop key'))
    return bad


EXPECTED = (    # ADV-19 M1, verbatim from the lane plan; any change to the tuple needs a new adversary read
    'cat /data/local/tmp/natartos_watchdog.state', 'getprop ro.product.device', 'getprop init.svc.dji_glasses',
    'tail -n 200 /data/local/tmp/natartos_watchdog.log', 'pidof eyepiece_bridge dji_glasses', 'cat /proc/uptime',
    'getenforce', 'id', 'cat /proc/self/attr/current', 'ls -ld /data/local /data/local/tmp', 'mount',
    'df /vendor /data', 'dmesg')


IDENT = 'getprop ro.product.device'
# the order on the wire: the identity read first and again before every other read (device-safety rule 2)
SENT = [IDENT, EXPECTED[0]] + [c for cmd in EXPECTED[2:] for c in (IDENT, cmd)]


def _tuple_ok(t):
    return tuple(t) == EXPECTED and not _violations(t)


# ---------------------------------------------------------------- what is sent

def test_end_state_commands_read_only():
    """Every command end_state sends is in READ_COMMANDS; none can write; each timeout <= 10 s."""
    assert _tuple_ok(feedback.READ_COMMANDS)
    adb = FakeAdb()
    es = feedback.end_state(adb, phase='ended', server_running=_up)
    sent = [c[1] for c in _shells(adb)]
    assert sent == SENT and set(sent) == set(feedback.READ_COMMANDS)   # the full set for a `done` watchdog, in order
    assert all(c[2] <= 10 for c in _shells(adb))
    assert [c[1] for c in adb.calls if c[0] == 'run'] == [('get-state',)]
    assert adb.calls[0] == ('run', ('get-state',), 3)
    assert es['status'] == 'read'
    assert feedback.WD_STATE_PATH == deploy.WD_STATE and feedback.WD_LOG_PATH == deploy.WD_LOG


def test_end_state_mutation_control():
    """The checker itself catches a writing command added to the tuple (control by mutation)."""
    for extra in ('rm -f /data/local/tmp/a', 'echo 1 > /sys/x', 'setprop a b', 'dmesg -c',
                  'mount -o remount,rw /vendor', 'getprop', 'getprop ro.serialno', 'cat a | sh', 'a; b', 'a & b'):
        assert _violations(feedback.READ_COMMANDS + (extra,)), extra
    assert not _tuple_ok(feedback.READ_COMMANDS + ('touch x',))           # `touch` is no listed word: the
    assert not _tuple_ok(('touch x',) + feedback.READ_COMMANDS[1:])        # exact tuple catches it


def test_end_state_mutated_tuple_is_what_gets_sent(monkeypatch):
    """end_state sends the tuple and nothing else: a mutated tuple shows up in what is sent (and fails above)."""
    monkeypatch.setattr(feedback, 'READ_COMMANDS', feedback.READ_COMMANDS + ('touch x',))
    adb = FakeAdb()
    feedback.end_state(adb, phase='ended', server_running=_up)
    assert [c[1] for c in _shells(adb)][-1] == 'touch x'


def test_end_state_every_getprop_has_one_named_key():
    props = [c for c in feedback.READ_COMMANDS if c.startswith('getprop')]
    assert sorted(c.split()[1] for c in props) == sorted(GETPROP_KEYS)
    assert all(len(c.split()) == 2 for c in props)
    assert not any('dmesg' in c and '-c' in c for c in feedback.READ_COMMANDS)


# ---------------------------------------------------------------- when

@pytest.mark.parametrize('phase', ['setup', 'stream'])
def test_end_state_only_after_main_returned(phase):
    adb = FakeAdb()
    es = feedback.end_state(adb, phase=phase, server_running=_up)
    assert adb.calls == [] and es['status'] == 'skipped: phase %s' % phase


def test_end_state_skips_while_watchdog_acting():
    for st in ('acting', 'watching', 'cat: x: Permission denied'):
        adb = FakeAdb(outputs=dict(RAW, **{feedback.READ_COMMANDS[0]: st + '\n'}))
        es = feedback.end_state(adb, phase='ended', server_running=_up)
        assert [c[1] for c in _shells(adb)] == [IDENT, feedback.WATCHDOG_ONLY[0], IDENT, feedback.WATCHDOG_ONLY[1]], st
        assert set(es['goggles']) == {'device', 'wdState'} and es['watchdog'], st
    adb = FakeAdb(outputs=dict(RAW, **{feedback.READ_COMMANDS[0]: 'cat: %s: No such file or directory\n'
                                       % deploy.WD_STATE}))
    feedback.end_state(adb, phase='ended', server_running=_up)
    assert [c[1] for c in _shells(adb)] == SENT        # absent: the full set


def test_end_state_error_exit_starts_no_adb_server():
    """No server listening, no transport, or the goggles not answering: no adb client call that could start one."""
    adb = FakeAdb()
    es = feedback.end_state(adb, phase='ended', server_running=lambda: False)
    assert adb.calls == [] and es['status'] == 'skipped: no adb server runs'
    adb = FakeAdb(transport=None)
    assert feedback.end_state(adb, phase='ended', server_running=_up)['status'].startswith('skipped')
    assert adb.calls == []
    adb = FakeAdb(state='offline')
    es = feedback.end_state(adb, phase='ended', server_running=_up)
    assert adb.calls == [('run', ('get-state',), 3)] and es['status'] == 'skipped: the goggles do not answer'


def test_end_state_server_probe_is_a_plain_connect(monkeypatch):
    """The probe runs no program; without this run's bundled adb, or with a closed port, it is False (the full
    ownership check: tests/test_end_state_own_server.py)."""
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: pytest.fail('adb client started'))
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('adb client started'))
    assert feedback.adb_server_running(None, port=_free_port()) is False
    assert feedback.adb_server_running(FakeAdb(), port=_free_port()) is False


def test_end_state_budget_30s():
    """Fake adb taking 9.5 s per read (fake clock): every timeout <= 10, all within one 30 s deadline."""
    clock = Clock()
    adb = FakeAdb(clock=clock, delay=lambda cmd, t: min(9.5, t))
    start = clock()
    es = feedback.end_state(adb, phase='ended', server_running=_up, clock=clock)
    assert clock() - start < 31
    assert all(c[2] <= 10 for c in _shells(adb))
    assert es['status'].startswith('stopped')
    # a hang: the read takes its whole timeout -> the first timeout ends the set
    clock = Clock()
    adb = FakeAdb(clock=clock, delay=lambda cmd, t: t)
    es = feedback.end_state(adb, phase='ended', server_running=_up, clock=clock)
    assert len(_shells(adb)) == 1 and es['status'].startswith('stopped: timeout') and clock() - 1000.0 <= 10


def test_end_state_budget_real_time(monkeypatch):
    """The same with the real clock, scaled down: the whole set ends at the budget."""
    monkeypatch.setattr(feedback, 'READ_BUDGET_S', 0.6)
    monkeypatch.setattr(feedback, 'READ_TIMEOUT_S', 0.2)
    adb = FakeAdb(delay=lambda cmd, t: min(0.15, t))
    t0 = time.monotonic()
    feedback.end_state(adb, phase='ended', server_running=_up)
    assert time.monotonic() - t0 < 0.75
    assert len(_shells(adb)) < len(feedback.READ_COMMANDS)


def test_end_state_other_model_gets_only_the_identity_read():
    """Device-safety rule 2 (review 20 D1): another model on this run's transport id gets one getprop, no more."""
    for answer in ('e3t_wm170', 'zv902', '', 'e3t_zv902 x'):
        adb = FakeAdb(outputs=dict(RAW, **{IDENT: answer + '\n'}))
        es = feedback.end_state(adb, phase='ended', server_running=_up)
        assert [c[1] for c in _shells(adb)] == [IDENT], answer
        assert es['status'] == feedback.NOT_OURS and es['goggles'] == {} and es['watchdog'] == [], answer
    assert feedback.GOGGLES3_PRODUCT == deploy.GOGGLES3_PRODUCT


def test_end_state_device_change_between_reads_stops_the_set():
    """A device that changes between two reads (another adb server, transport ids reused) ends the set there and
    drops what was read."""
    answers = iter(['e3t_zv902\n'] * 3 + ['e3t_wm170\n'] + ['e3t_zv902\n'] * 20)
    adb = FakeAdb(outputs=dict(RAW, **{IDENT: lambda: next(answers)}))
    es = feedback.end_state(adb, phase='ended', server_running=_up)
    assert [c[1] for c in _shells(adb)] == SENT[:7]
    assert es['status'] == feedback.NOT_OURS and es['goggles'] == {} and es['watchdog'] == []


def test_end_state_refusal_ends_the_set():
    adb = FakeAdb(outputs=dict(RAW, **{'getprop ro.product.device': 'error: device offline\n'}))
    es = feedback.end_state(adb, phase='ended', server_running=_up)
    assert len(_shells(adb)) == 1 and es['status'] == 'stopped: adb error'


# ---------------------------------------------------------------- filters

def test_end_state_goggles_reads_filtered_before_log():
    es = feedback.end_state(FakeAdb(), phase='ended', server_running=_up)
    blob = json.dumps(es, ensure_ascii=False)
    for s in SECRETS:
        assert s not in blob, s
    g = es['goggles']
    assert g['mount'] == ['/dev/block/dm-1 on /vendor type ext4 (ro,seclabel,relatime)']
    assert len(g['avc']) == 3 and all('avc:' in a for a in g['avc'])
    assert 'path=<path>' in g['avc'][0] and 'dev=<dev>' in g['avc'][0]
    assert 'name="fb_shared"' not in g['avc'][1] and 'path="/data/local/tmp/natartos.log"' in g['avc'][2]
    assert g['device'] == 'e3t_zv902' and g['svcDjiGlasses'] == 'running' and g['wdState'] == 'done'
    assert all(len(ln) <= 1000 for ln in es['watchdog'])
    many = 'dmesg'
    raw = {many: ''.join('[%d] avc: denied { read } for path="/x/%d"\n' % (i, i) for i in range(80))}
    assert len(feedback.end_state_filter(raw)[0]['avc']) == 50


# ---------------------------------------------------------------- the launcher wiring (run() after main())

@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    log = tmp_path / 'ShramkoGogglesLink' / 'logs' / 'run-20261204-160000.log'
    log.parent.mkdir(parents=True)
    log.write_text('Shramko Goggles Link 1.5.0\nReceiver is running. Starting the picture...\n', encoding='utf-8')
    rec = {'say': [], 'log': [], 'events': []}
    monkeypatch.setattr(sl, 'FB', dict(sl.FB, phase='setup', state=None, prev=None, keys=None, sampler=None,
                                       samples=[], report=None, receiver_left=False, stop_unfinished=False,
                                       stop_open=False, adb=None, end_state=None))
    monkeypatch.setitem(sl.LOG, 'path', log)
    monkeypatch.setitem(sl.LOG, 'console', io.StringIO())
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: rec['say'].append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: rec['log'].append(text))
    monkeypatch.setattr(sl, '_stop_bundled_adb', lambda: rec['events'].append('kill-server'))
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: True)
    monkeypatch.setattr(sl, '_owns_console', lambda: False)
    monkeypatch.setattr(sl, '_offer_key', lambda: '\r')
    monkeypatch.setattr(sl, '_open_file', lambda p: None)
    monkeypatch.setattr(feedback, 'adb_server_running', _up)
    monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py'])
    rs = feedback.RunState()
    rs.running(log)
    sl.FB['state'] = rs
    return log, rec


def _main_with(adb, rec, fail=True, warn=None):
    def main():
        sl.FB['adb'] = adb
        sl.set_phase('stream')
        sl.on_key('m')                                 # a mark during the stream: no adb
        sl.set_phase('setup')
        sl.on_key('r')                                 # R during the setup (preview): no adb
        if warn:
            sl.stop_warn(deploy, warn)
        rec['events'].append('main returned')
        if fail:
            raise sl.Fatal('the setup failed')
    return main


def test_end_state_launcher_reads_after_main_before_kill_server(env, monkeypatch):
    log, rec = env
    adb = FakeAdb(events=rec['events'])
    monkeypatch.setattr(sl, 'report_show', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'main', _main_with(adb, rec))
    assert sl.run() == 1
    ev = rec['events']
    assert ev.index('main returned') < ev.index('adb') < ev.index('kill-server')
    assert ev[-1] == 'kill-server' and 'adb' not in ev[:ev.index('main returned')]
    assert [c[1] for c in _shells(adb)] == SENT
    # only the status word reaches the run log, never a read's text
    joined = '\n'.join(map(str, rec['log']))
    for s in SECRETS + ('zv902', 'Enforcing', '/dev/block/dm-1'):
        assert s not in joined, s
    rep = sl.report_build('error', log, 'error')
    g3 = rep.bundle.groups[3]
    assert g3['goggles']['device'] == 'e3t_zv902' and g3['goggles']['endState'] == 'read' and g3['watchdog']


def test_end_state_launcher_reads_with_the_real_probe_blocked(env, monkeypatch):
    """Review 20 R1: the fixture's probe replaces the real one at call time; the real TCP probe never runs."""
    import socket
    monkeypatch.setattr(socket, 'create_connection', lambda *a, **k: pytest.fail('real adb server probed'))
    log, rec = env
    adb = FakeAdb(events=rec['events'])
    monkeypatch.setattr(sl, 'report_show', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'main', _main_with(adb, rec))
    assert sl.run() == 1
    assert sl.FB['end_state']['status'] == 'read' and _shells(adb)


def test_end_state_launcher_no_server_reads_nothing(env, monkeypatch):
    """Review 20 R1: the `no_server` patch takes effect: not one adb call."""
    log, rec = env
    adb = FakeAdb(events=rec['events'])
    monkeypatch.setattr(feedback, 'adb_server_running', lambda *a, **k: False)
    monkeypatch.setattr(sl, 'report_show', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'main', _main_with(adb, rec))
    assert sl.run() == 1
    assert adb.calls == [] and sl.FB['end_state']['status'] == 'skipped: no adb server runs'


def test_end_state_launcher_clean_exit_reads_nothing(env, monkeypatch):
    log, rec = env
    adb = FakeAdb(events=rec['events'])
    monkeypatch.setattr(sl, 'report_show', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'main', _main_with(adb, rec, fail=False))
    assert sl.run() == 0
    assert adb.calls == []                             # no offer follows: nothing is read, nothing waits


def test_end_state_launcher_second_copy_reads_nothing(env, monkeypatch):
    log, rec = env
    adb = FakeAdb(events=rec['events'])

    def main():
        sl.FB['adb'] = adb
        raise SystemExit(sl.SECOND_COPY_RC)
    monkeypatch.setattr(sl, 'main', main)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)
    sl.run()
    assert adb.calls == []                             # another copy owns the goggles


@pytest.mark.parametrize('kind', ['hang', 'refuse', 'ctrl_c', 'no_server'])
def test_end_state_never_changes_the_stop_or_what_is_said(env, monkeypatch, kind):
    """The stop's lines and run.state are the same whatever the reads do."""
    log, rec = env
    monkeypatch.setattr(sl, 'report_show', lambda *a, **k: None)
    rec_ref = {'say': None}
    # reference run: the same stop, no adb object at all (no reads)
    monkeypatch.setattr(sl, 'main', _main_with(None, rec, warn=deploy.BRIDGE_LEFT))
    assert sl.run() == 1
    rec_ref['say'] = list(rec['say'])
    ref_state = feedback.RunState().read()[0]
    rec['say'].clear()
    sl.FB.update(receiver_left=False, end_state=None)
    feedback.RunState().running(log)
    if kind == 'hang':
        clock = Clock()
        adb = FakeAdb(clock=clock, delay=lambda cmd, t: t)
        real = feedback.end_state
        monkeypatch.setattr(feedback, 'end_state', lambda a, **k: real(a, **dict(k, clock=clock)))
    elif kind == 'refuse':
        adb = FakeAdb(outputs={c: 'error: closed' for c in feedback.READ_COMMANDS})
    elif kind == 'ctrl_c':
        adb = FakeAdb(outputs=dict(RAW, **{'getenforce': lambda: (_ for _ in ()).throw(KeyboardInterrupt)}))
    else:
        adb = FakeAdb()
        monkeypatch.setattr(feedback, 'adb_server_running', lambda *a, **k: False)
    monkeypatch.setattr(sl, 'main', _main_with(adb, rec, warn=deploy.BRIDGE_LEFT))
    assert sl.run() == 1
    assert rec['say'] == rec_ref['say']
    assert feedback.RunState().read()[0] == ref_state == 'trouble'
