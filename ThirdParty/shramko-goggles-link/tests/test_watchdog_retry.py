"""A stream retry after watchdog restoration must start a fresh guarded deploy."""

import types

import pytest

import deploy_goggles3 as deploy
import shramko_goggles_link as launcher
from test_deploy_guard import W0, armed


class Lost(Exception):
    pass


@pytest.mark.parametrize('mode', ['redeploy', 'once', 'bad-watchdog'])
def test_stream_loss_after_watchdog_restore(monkeypatch, mode):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    adb = armed()
    monkeypatch.setattr(deploy, 'SESSION', {
        'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
        'receiver_started': False, 'unrestorable': False,
    })
    monkeypatch.setattr(deploy.time, 'sleep', lambda seconds: None)
    monkeypatch.setattr(launcher, 'remember_device', lambda name: None)
    monkeypatch.setattr(launcher, 'say', lambda text='': None)
    monkeypatch.setattr(launcher, 'log_only', lambda text: None)
    monkeypatch.setattr(launcher, 'reach_service_mode', lambda adb, first: adb.calls.append('service mode'))
    sends = []

    def run(args, log):
        sends.append(len(adb.calls))
        assert adb.watchdog == 'watching', 'sender restarted without a fresh watchdog'
        assert adb.calls.count(f'forward {deploy.EP_PORT}') == len(sends)
        if len(sends) == 1:
            adb._watchdog_acts()
            assert adb.watchdog == 'done' and adb._enforcing()
            assert adb.wd_restore is None and adb.wd_writes == 1
            if mode == 'bad-watchdog':
                # Force the verified push path instead of reusing the matching installed script.
                adb.files.pop(deploy.WD_REMOTE)
                adb.corrupt.add('natartos_watchdog.sh')
            raise Lost('receiver gone after watchdog restoration')

    sender = types.SimpleNamespace(run=run, GogglesLost=Lost, StreamError=RuntimeError)
    argv = ['--once'] if mode == 'once' else []
    if mode == 'bad-watchdog':
        with pytest.raises(launcher.Fatal, match='receiver in the goggles failed'):
            launcher.stream_rounds(argv, adb, object(), deploy, sender)
    else:
        launcher.stream_rounds(argv, adb, object(), deploy, sender)

    retry = adb.calls[sends[0]:]
    if mode == 'once':
        assert retry == []
    elif mode == 'bad-watchdog':
        assert any(c.startswith('push ') and deploy.WD_REMOTE in c for c in retry)
        assert adb.wd_starts == 1 and adb.devmem_writes() == [W0]
        assert 'mount -o remount,rw /vendor' not in retry
        assert f'forward {deploy.EP_PORT}' not in retry
        assert len(sends) == 1 and adb.watchdog == 'done' and adb._enforcing()
    else:
        start = next(i for i, c in enumerate(retry) if 'setsid sh ' + deploy.WD_REMOTE in c)
        assert retry.index('service mode') < retry.index(deploy.WD_STOP) < start < retry.index(W0)
        assert retry.index(W0) < retry.index(deploy.WD_CGROUP_CMD) < retry.index('mount -o remount,rw /vendor')
        assert retry.index('mount -o remount,rw /vendor') < retry.index(f'forward {deploy.EP_PORT}')
        assert len(sends) == 2 and adb.wd_starts == 2
