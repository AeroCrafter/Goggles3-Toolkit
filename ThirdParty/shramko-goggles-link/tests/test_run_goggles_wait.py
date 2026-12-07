"""run_goggles.py (t2-c stage 3): the goggles probe waits for free goggles, takes the lock as holder,
releases it in a finally, never kills, never connects, and refuses a session that is not its child.

Fake lock (a tmp file), fake bridge status (the clients() table), fake launcher (a Popen-like child that
writes the run dir as the launcher's probe mode would). Nothing here starts the launcher, adb or ffmpeg.
"""
import json
import os
import socket
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'latprobe'))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))

import run_goggles  # noqa: E402

CHILD_PID = 5150
OTHER_PID = 4242


@pytest.fixture(autouse=True)
def no_side_effects(monkeypatch, tmp_path):
    """No connect, no kill, never the real lock path."""
    calls = []

    def no_connect(*a, **k):
        calls.append(('connect', a))
        raise AssertionError('the probe must never connect')

    monkeypatch.setattr(socket.socket, 'connect', no_connect)
    monkeypatch.setattr(socket.socket, 'connect_ex', no_connect)
    monkeypatch.setattr(socket, 'create_connection', no_connect)

    def no_kill(*a, **k):
        calls.append(('kill', a))
        raise AssertionError('the probe must never kill')

    monkeypatch.setattr(os, 'kill', no_kill)
    try:
        import psutil
        for name in ('kill', 'terminate', 'send_signal', 'suspend'):
            monkeypatch.setattr(psutil.Process, name, no_kill)
    except ImportError:
        pass
    monkeypatch.setattr(run_goggles, 'LOCK', tmp_path / 'not-the-real-lock')
    yield calls
    assert calls == []


class FakeChild:
    """Popen-like. mode: 'ok' streams, 'dies' exits before the first EP_FRAME, 'wrong_session'."""

    def __init__(self, probe, env, mode):
        self.pid = CHILD_PID
        self.probe = probe
        self.mode = mode
        self.code = None
        rd = probe.run_dir
        rd.mkdir(parents=True, exist_ok=True)
        if mode == 'dies':
            self.code = 3
            return
        sid = env[run_goggles.SESSION_ENV] if mode != 'wrong_session' else 'someone-else'
        (rd / 'meta.json').write_text(json.dumps(dict(latprobe=probe.seconds, fps=100, pid=CHILD_PID,
                                                      session_id=sid)), encoding='utf-8')
        (rd / 'frames.csv').write_text('pts,t_recv,t_shown,decode_us,convert_us,queue_depth,dropped,t_pc_arrival\n'
                                       '1000,2000,5000,3000,0,0,0,2500\n', encoding='utf-8')
        probe.streaming = True

    def poll(self):
        return self.code

    def wait(self):
        if self.code is None:
            self.code = 0
        self.probe.streaming = False
        return self.code


class FakeProbe(run_goggles.GogglesProbe):
    poll_s = 1.0

    def __init__(self, tmp_path, mode='ok', busy_polls=0, lock_polls=None, port_extra=(), spawn_error=None):
        super().__init__(5, run_dir=tmp_path / 'run', lock=tmp_path / 'goggles-lock', holder='tester',
                         lane='t2-c-test', log=self.logline, launcher=tmp_path / 'no-launcher.py')
        self.lines = []
        self.mode = mode
        self.t = 1_000_000.0
        self.polls = 0
        self.busy_polls = busy_polls
        self.lock_polls = lock_polls
        self.port_extra = set(port_extra)
        self.spawn_error = spawn_error
        self.streaming = False
        self.spawned = []
        self.lock_seen = None
        self.analyzed = None

    def logline(self, s):
        self.lines.append(s)

    def now(self):
        return self.t

    def clock(self):
        return self.t

    def sleep(self, s):
        self.t += s
        self.polls += 1
        if self.lock_polls is not None and self.polls == self.lock_polls:
            self.lock.unlink()                 # the other holder ends its run
        time.sleep(0.001)

    def clients(self):
        if self.polls < self.busy_polls:
            return {OTHER_PID}
        return ({CHILD_PID} if self.streaming else set()) | self.port_extra

    def family(self, pid):
        return {pid} if pid == CHILD_PID and self.mode != 'gone' else set()

    def spawn(self, cmd, env):
        self.spawned.append(cmd)
        self.lock_seen = self.lock.read_text(encoding='utf-8')
        if self.spawn_error:
            raise self.spawn_error
        return FakeChild(self, env, 'ok' if self.mode == 'gone' else self.mode)

    def draw(self, stop, presents):
        assert stop.wait(10), 'the marker must be stopped by the watcher'
        presents.append((1, 10, 20))

    def analyze(self, presents):
        self.analyzed = list(presents)
        return {'A': {'p50': 0, 'p95': 0, 'p99': 0}}


def test_launcher_command_is_probe_mode_only(tmp_path):
    p = FakeProbe(tmp_path)
    cmd = p.launcher_cmd()
    assert cmd[-4:] == ['--latprobe', '5', '--latprobe-dir', str(tmp_path / 'run')]
    assert cmd[-5].endswith('no-launcher.py')
    assert run_goggles.LAUNCHER.name == 'shramko_goggles_link.py'


def test_busy_bridge_waits_then_runs(tmp_path):
    p = FakeProbe(tmp_path, busy_polls=4)
    rc, res = p.run()
    assert rc == 0 and res is not None
    assert p.polls >= 4
    waits = [x for x in p.lines if 'waiting' in x]
    assert len(waits) == 1 and str(OTHER_PID) in waits[0]
    assert len(p.spawned) == 1


def test_lock_held_waits_until_released(tmp_path):
    p = FakeProbe(tmp_path, lock_polls=3)
    p.lock.write_text('holder=lead\nlane=g8\nstart=now\nstart_epoch=%.0f\n' % p.t, encoding='utf-8')
    rc, _ = p.run()
    assert rc == 0
    assert p.polls >= 3
    assert not any('older than 2 h' in x for x in p.lines)
    assert any('lock' in x and 'lead' in x for x in p.lines if 'waiting' in x)


def test_free_lock_written_and_released(tmp_path):
    p = FakeProbe(tmp_path)
    rc, res = p.run()
    assert rc == 0
    assert 'holder=tester' in p.lock_seen and 'lane=t2-c-test' in p.lock_seen
    assert 'start=' in p.lock_seen and 'start_epoch=' in p.lock_seen
    assert not p.lock.exists()
    assert p.analyzed == [(1, 10, 20), (1, 10, 20)]


def test_lock_released_when_child_raises(tmp_path):
    p = FakeProbe(tmp_path, spawn_error=RuntimeError('launcher exploded'))
    with pytest.raises(RuntimeError):
        p.run()
    assert p.lock_seen and 'holder=tester' in p.lock_seen
    assert not p.lock.exists()


def test_stale_lock_one_message_still_waits(tmp_path):
    p = FakeProbe(tmp_path, lock_polls=6)
    p.lock.write_text('holder=old\nlane=x\nstart=long ago\nstart_epoch=%.0f\n' % (p.t - 3 * 3600),
                      encoding='utf-8')
    rc, _ = p.run()
    assert rc == 0
    assert p.polls >= 6, 'a stale lock is waited for, not removed'
    assert sum('older than 2 h' in x for x in p.lines) == 1


def test_stale_lock_never_removed_by_probe(tmp_path):
    p = FakeProbe(tmp_path)
    p.max_wait_s = 30
    p.lock.write_text('holder=old\nlane=x\nstart_epoch=%.0f\n' % (p.t - 5 * 3600), encoding='utf-8')
    rc, _ = p.run()
    assert rc == 1 and p.spawned == []
    assert p.lock.read_text(encoding='utf-8').startswith('holder=old')


def test_child_exits_before_first_frame_refused(tmp_path):
    p = FakeProbe(tmp_path, mode='dies')
    rc, res = p.run()
    assert rc == 1 and res is None and p.analyzed is None
    assert any('REFUSED' in x and 'before its first EP_FRAME' in x for x in p.lines)
    assert not p.lock.exists()


def test_child_not_running_refused(tmp_path):
    p = FakeProbe(tmp_path, mode='gone')
    rc, _ = p.run()
    assert rc == 1 and p.analyzed is None
    assert any('REFUSED' in x and 'not running' in x for x in p.lines)
    assert not p.lock.exists()


def test_foreign_client_after_start_refused(tmp_path):
    p = FakeProbe(tmp_path)
    orig = p.clients

    def clients():
        return orig() | ({OTHER_PID} if p.streaming else set())
    p.clients = clients
    rc, _ = p.run()
    assert rc == 1 and p.analyzed is None
    assert any('REFUSED' in x and 'different session' in x for x in p.lines)
    assert not p.lock.exists()


def test_wrong_session_id_refused(tmp_path):
    p = FakeProbe(tmp_path, mode='wrong_session')
    rc, _ = p.run()
    assert rc == 1 and p.analyzed is None
    assert any('REFUSED' in x and 'session id' in x for x in p.lines)


def test_lost_race_waits_again(tmp_path):
    p = FakeProbe(tmp_path)
    real_take = run_goggles.GogglesProbe.take_lock
    n = []

    def take():
        if not n:
            n.append(1)
            p.lock.write_text('holder=racer\nstart_epoch=%.0f\n' % p.t, encoding='utf-8')
            p.lock_polls = p.polls + 2
            return real_take(p)
        return real_take(p)
    p.take_lock = take
    rc, _ = p.run()
    assert rc == 0 and len(p.spawned) == 1


def test_hump_verdict():
    one = [3.0 + 0.1 * (i % 10) for i in range(200)]
    two = [3.0 + 0.1 * (i % 5) for i in range(116)] + [14.0 + 0.2 * (i % 10) for i in range(84)]
    assert run_goggles.decode_histogram(one).endswith('one hump')
    assert 'two humps' in run_goggles.decode_histogram(two)


def test_latprobe_target_goggles_hands_over(monkeypatch):
    import latprobe
    seen = []

    class P:
        def __init__(self, seconds, **k):
            seen.append(seconds)

        def run(self):
            return 1, None
    monkeypatch.setattr(run_goggles, 'GogglesProbe', P)
    assert latprobe.main(['--target', 'goggles', '--seconds', '7']) == 1
    assert seen == [7.0]


def test_port_clients_reads_table_only(monkeypatch):
    import collections
    psutil = pytest.importorskip('psutil')
    A = collections.namedtuple('A', 'ip port')
    C = collections.namedtuple('C', 'raddr status pid')
    rows = [C(A('127.0.0.1', 42420), 'ESTABLISHED', 11), C(A('127.0.0.1', 5037), 'ESTABLISHED', 12),
            C((), 'LISTEN', 13), C(A('127.0.0.1', 42420), 'TIME_WAIT', 14)]
    monkeypatch.setattr(psutil, 'net_connections', lambda kind='tcp': rows)
    assert run_goggles.port_clients() == {11}


class _ReleaseSpy(FakeProbe):
    """Records the child's exit code at the moment the lock is released (None = still running)."""

    def __init__(self, tmp_path, draw_exc=None, bad_meta=False, verify_exc=None, **kw):
        super().__init__(tmp_path, **kw)
        self.draw_exc, self.bad_meta, self.verify_exc = draw_exc, bad_meta, verify_exc
        self.code_at_release = 'not released'

    def spawn(self, cmd, env):
        self.kid = super().spawn(cmd, env)
        if self.bad_meta:        # a launcher build that writes meta.json as a list
            (self.run_dir / 'meta.json').write_text(json.dumps([1, 2]), encoding='utf-8')
        return self.kid

    def draw(self, stop, presents):
        if self.draw_exc is not None:
            raise self.draw_exc   # Ctrl+C out of root.update(), or TclError: no desktop
        return super().draw(stop, presents)

    def family(self, pid):
        if self.verify_exc is not None:
            raise self.verify_exc
        return super().family(pid)

    def release_lock(self):
        if self.lock_mine is not None:
            self.code_at_release = self.kid.poll() if getattr(self, 'kid', None) else 'no child'
        return super().release_lock()


@pytest.mark.parametrize('exc', [KeyboardInterrupt(), RuntimeError('TclError: no display name')])
def test_lock_held_until_child_exits_when_marker_raises(tmp_path, exc):
    p = _ReleaseSpy(tmp_path, draw_exc=exc)
    with pytest.raises(type(exc)):
        p.run()
    assert p.code_at_release is not None, 'lock released while the launcher child still runs'
    assert not p.lock.exists()


def test_lock_held_until_child_exits_on_watcher_error(tmp_path):
    p = _ReleaseSpy(tmp_path, verify_exc=AttributeError('boom'))
    with pytest.raises(AttributeError):
        p.run()
    assert p.code_at_release is not None, 'lock released while the launcher child still runs'


def test_non_dict_meta_is_refused_and_child_awaited(tmp_path):
    p = _ReleaseSpy(tmp_path, bad_meta=True)
    rc, res = p.run()
    assert (rc, res) == (1, None)
    assert any('not an object' in x for x in p.lines)
    assert p.code_at_release is not None


def test_ctrl_c_while_waiting_for_child_keeps_waiting(tmp_path):
    p = _ReleaseSpy(tmp_path, draw_exc=KeyboardInterrupt())

    class Stubborn(FakeChild):
        hits = 0

        def wait(self):
            if Stubborn.hits == 0:
                Stubborn.hits += 1
                raise KeyboardInterrupt()   # a second Ctrl+C while the stop hook runs
            return super().wait()

    p.spawn = lambda cmd, env: setattr(p, 'kid', Stubborn(p, env, 'ok')) or p.kid
    with pytest.raises(KeyboardInterrupt):
        p.run()
    assert Stubborn.hits == 1 and p.code_at_release is not None


def test_spawn_gives_the_launcher_its_own_console(monkeypatch, tmp_path):
    import subprocess
    seen = {}

    def fake_popen(cmd, **kw):
        seen.update(kw)
        return 'child'
    monkeypatch.setattr(subprocess, 'Popen', fake_popen)
    run_goggles.GogglesProbe(5, run_dir=tmp_path).spawn(['x'], {})
    assert seen.get('creationflags', 0) == getattr(subprocess, 'CREATE_NEW_CONSOLE', 0)
    if sys.platform == 'win32':
        assert seen['creationflags'] != 0


def _probe_threads():
    """Running threads whose target is run_goggles code (the watch thread, the child waiter).

    Only these: an absolute threading.active_count() bound also counted the threads other test files
    leave behind (the window's update check, opener, device watch) and broke at 20 on CI."""
    own = []
    for t in threading.enumerate():
        fn = getattr(t, '_target', None)   # CPython drops _target when run() returns
        fn = getattr(fn, '__func__', fn)
        if getattr(fn, '__module__', None) == run_goggles.__name__:
            own.append(t)
    return own


def test_threads_do_not_leak():
    deadline = time.monotonic() + 5.0
    while _probe_threads() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert _probe_threads() == []
