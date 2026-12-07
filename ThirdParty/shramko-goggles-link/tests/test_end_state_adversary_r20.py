"""Review 20, t3-d stage d2, round 1: adversary tests (from C:/dev/ggl-wt/review-20/test_t3d_d2_adversary_r1.py).

Each failed on 026a436 because of the path it names. Fakes only: no launcher, no adb client, no device, no network
(the real TCP probe is blocked).
"""
import socket
import subprocess

import feedback


class _Adb:
    transport = '7'

    def __init__(self, device='e3t_zv902'):
        self.device, self.calls = device, []

    def _run(self, args, timeout=60, targeted=True):
        self.calls.append(('run', tuple(args)))
        return subprocess.CompletedProcess(args, 0, 'device\n', '')

    def shell(self, cmd, check=False, timeout=60):
        self.calls.append(('shell', cmd))
        return {feedback.READ_COMMANDS[0]: 'done\n',
                'getprop ro.product.device': self.device + '\n'}.get(cmd, 'x\n')


def _no_real_server(monkeypatch):
    def refuse(*a, **k):
        raise OSError('blocked by the adversary test: no real adb server is probed')
    monkeypatch.setattr(socket, 'create_connection', refuse)


def test_r20_d2_a2_launcher_tests_do_not_depend_on_a_live_adb_server(monkeypatch):
    """The `env` fixture of tests/test_end_state_commands_read_only.py patches feedback.adb_server_running, but
    end_state bound the real probe as a default argument at import, and goggles_end_state passes none. So the
    launcher tests read only when a real adb server listens on 127.0.0.1:5037 (this PC: yes; CI runners: no).
    On 026a436 the module-level patch is ignored: status 'skipped: no adb server runs'."""
    _no_real_server(monkeypatch)
    monkeypatch.setattr(feedback, 'adb_server_running', lambda *a, **k: True)
    adb = _Adb()
    es = feedback.end_state(adb, phase='ended')
    assert es['status'] == 'read', es['status']


def test_r20_d2_a1_reads_stop_at_a_device_that_is_not_goggles3(monkeypatch):
    """Device-safety rule 2: a device not identified as Goggles 3 gets at most an identification request.
    Path: the transport id is the only identity; adb restarts transport ids at 1 when its server restarts (another
    adb tool, or adb version fight), and an Integra / Goggles 2 enumerated first takes this run's id. get-state says
    `device`; end_state then sends all 13 commands although `getprop ro.product.device` (its own 2nd read) says
    another model. On 026a436: 13 shell commands are sent."""
    adb = _Adb(device='e3t_wm170')
    feedback.end_state(adb, phase='ended', server_running=lambda: True)
    sent = [c[1] for c in adb.calls if c[0] == 'shell']
    assert set(sent) <= {'getprop ro.product.device'}, sent
