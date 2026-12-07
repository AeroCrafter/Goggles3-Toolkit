"""Lane t3-d, d2 fix of review 20 r1, item 3 (D2): the end-state reads talk only to the adb server that this run's
own bundled adb started, and no path runs an adb client, so no path can start an adb server.

A fake adb server (a thread speaking the adb host protocol on a free port of 127.0.0.1) stands in for the real one;
`subprocess.run`/`Popen` fail the test if anything tries to run a program. No launcher, no adb, no device.
"""
import os
import socket
import subprocess
import sys
import threading

import pytest

import deploy_goggles3 as deploy
import feedback
from test_end_state_commands_read_only import RAW, SENT


class FakeAdbServer:
    """Answers host:version, host-transport-id:<t>:get-state, host:transport-id:<t> + shell:<cmd> from RAW."""

    def __init__(self, transport='7', version='0029', device=None, not_adb=False):
        self.transport, self.version, self.not_adb = transport, version, not_adb
        self.outputs = dict(RAW, **({'getprop ro.product.device': device + '\n'} if device else {}))
        self.requests, self.ls = [], socket.socket()
        self.ls.bind(('127.0.0.1', 0))
        self.ls.listen(8)
        self.port = self.ls.getsockname()[1]
        self.after_version = None           # callable run after the first host:version (e.g. the server dies)
        threading.Thread(target=self._serve, daemon=True).start()

    def _req(self, c):
        n = int(c.recv(4), 16)
        r = b''
        while len(r) < n:
            r += c.recv(n - len(r))
        r = r.decode()
        self.requests.append(r)
        return r

    def _serve(self):
        while True:
            try:
                c, _ = self.ls.accept()
            except OSError:
                return
            with c:
                try:
                    self._one(c)
                except (OSError, ValueError):
                    pass

    def _one(self, c):
        if self.not_adb:
            c.sendall(b'HTTP/1.1 400 Bad Request\r\n\r\n')
            return
        r = self._req(c)
        if r == 'host:version':
            c.sendall(b'OKAY' + b'%04x' % len(self.version) + self.version.encode())
            if self.after_version:
                self.after_version()
        elif r == 'host-transport-id:%s:get-state' % self.transport:
            c.sendall(b'OKAY0006device')
        elif r == 'host:transport-id:%s' % self.transport:
            c.sendall(b'OKAY')
            cmd = self._req(c)[len('shell:'):]
            c.sendall(b'OKAY' + self.outputs.get(cmd, '').encode())
        else:
            msg = b"device '%s' not found" % self.transport.encode()
            c.sendall(b'FAIL' + b'%04x' % len(msg) + msg)

    def close(self):
        # t3-ci: on Linux close() alone does not wake the accept() of the serving thread, the port keeps answering
        try:
            self.ls.shutdown(socket.SHUT_RDWR)
        except OSError:     # Windows: not connected (a listening socket); close() is enough there
            pass
        self.ls.close()


@pytest.fixture
def frozen(monkeypatch, tmp_path):
    """A frozen build: its folder, its bundled adb client, its adb.exe running; nothing may run a program."""
    base = tmp_path / '_MEI4242'
    base.mkdir()
    monkeypatch.setattr(sys, '_MEIPASS', str(base), raising=False)
    monkeypatch.delenv('ADB_SERVER_SOCKET', raising=False)
    monkeypatch.setattr(feedback, '_bundled_adb_running', lambda b: b == str(base), raising=False)
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: pytest.fail('a program was run: %r' % (a,)))
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('a program was run: %r' % (a,)))
    srv = FakeAdbServer()
    monkeypatch.setenv('ANDROID_ADB_SERVER_PORT', str(srv.port))
    adb = deploy.Adb(str(base / 'adb.exe'))
    adb.transport = '7'
    yield adb, srv, base
    srv.close()


def _shells(srv):
    return [r[len('shell:'):] for r in srv.requests if r.startswith('shell:')]


def test_own_server_reads_over_the_wire_without_any_adb_client(frozen):
    adb, srv, base = frozen
    es = feedback.end_state(adb, phase='ended')
    assert es['status'] == 'read', es['status']
    assert _shells(srv) == SENT and [c for c, _ in es['sent']] == SENT
    assert es['goggles']['device'] == 'e3t_zv902' and es['goggles']['wdState'] == 'done'
    assert 'host-transport-id:7:get-state' in srv.requests


@pytest.mark.parametrize('case', ['socket_env', 'not_frozen', 'client_elsewhere', 'no_bundled_process',
                                  'not_adb', 'nobody_listens'])
def test_not_this_runs_server_reads_nothing(frozen, monkeypatch, tmp_path, case):
    adb, srv, base = frozen
    if case == 'socket_env':            # the run's client used another socket: its server is not on this port
        monkeypatch.setenv('ADB_SERVER_SOCKET', 'tcp:127.0.0.1:%d' % srv.port)
    elif case == 'not_frozen':          # a run from source: the adb client is the user's, its server too
        monkeypatch.delattr(sys, '_MEIPASS')
    elif case == 'client_elsewhere':    # platform-tools of the user: another version may kill and restart servers
        adb.adb = str(tmp_path / 'platform-tools' / 'adb.exe')
    elif case == 'no_bundled_process':  # the listener is not the server our adb started
        monkeypatch.setattr(feedback, '_bundled_adb_running', lambda b: False)
    elif case == 'not_adb':
        srv.close()
        other = FakeAdbServer(not_adb=True)
        monkeypatch.setenv('ANDROID_ADB_SERVER_PORT', str(other.port))
    else:
        srv.close()
    es = feedback.end_state(adb, phase='ended')
    assert es['status'] == 'skipped: no adb server runs' and es['sent'] == [], case
    assert _shells(srv) == [], case


def test_server_dies_between_the_check_and_get_state(frozen):
    """Review 20 D2 c: the check passes, then the server is gone; an adb client would start a new one here. Over
    the wire nothing starts (subprocess is blocked) and the reads end at get-state."""
    adb, srv, base = frozen
    srv.after_version = srv.close
    es = feedback.end_state(adb, phase='ended')
    assert es['status'] == 'skipped: the goggles do not answer' and es['sent'] == []


def test_server_dies_during_the_reads(frozen):
    adb, srv, base = frozen
    n = {'k': 0}
    real = srv._one

    def one(c):
        n['k'] += 1
        if n['k'] == 6:                  # version, get-state, identity, watchdog state, then gone
            srv.close()
        real(c)
    srv._one = one
    es = feedback.end_state(adb, phase='ended')
    assert es['status'] == 'stopped: adb error', es['status']


def test_wire_shell_timeout_and_fail():
    """A shell that never answers ends at its timeout; a FAIL is an `error:` answer (ends the set)."""
    ls = socket.socket()
    ls.bind(('127.0.0.1', 0))
    ls.listen(1)
    port = ls.getsockname()[1]
    try:
        out = feedback.WireAdb('7', port).shell('id', timeout=0.3)     # accepted by the backlog, never answered
        assert out == 'adb timed out after 0 s' or out.startswith('adb timed out after')
    finally:
        ls.close()
    srv = FakeAdbServer(transport='8')
    try:
        assert feedback.WireAdb('7', srv.port).shell('id').startswith('error: device')
        r = feedback.WireAdb('7', srv.port)._run(['get-state'])
        assert r.returncode == 1 and r.stdout == ''
        with pytest.raises(ValueError):
            feedback.WireAdb('7', srv.port)._run(['kill-server'])
    finally:
        srv.close()


def test_bundled_process_check_uses_the_build_folder(monkeypatch, tmp_path):
    import winpnp
    base = str(tmp_path / '_MEI1')
    procs = {11: os.path.join(base, 'adb.exe'), 12: str(tmp_path / 'platform-tools' / 'adb.exe')}
    monkeypatch.setattr(winpnp, '_processes', lambda: [(11, 'adb.exe'), (12, 'adb.exe')])
    monkeypatch.setattr(winpnp, '_process_path', lambda pid: procs[pid])
    assert feedback._bundled_adb_running(base) is True
    del procs[11]
    monkeypatch.setattr(winpnp, '_processes', lambda: [(12, 'adb.exe')])
    assert feedback._bundled_adb_running(base) is False
    assert feedback._bundled_adb_running(str(tmp_path / '_MEI')) is False      # a prefix is not the folder
