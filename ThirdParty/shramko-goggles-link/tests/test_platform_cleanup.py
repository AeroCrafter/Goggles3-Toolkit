"""macOS/Linux launchers must use the checked receiver stop on hard exits."""
import importlib.util
import sys
from pathlib import Path

import pytest

import deploy_goggles3 as deploy
from fake_adb import FakeAdb


REPO = Path(__file__).resolve().parents[1]
REAL_STOP_RECEIVER = deploy.stop_receiver


def _load(name):
    path = REPO / name
    spec = importlib.util.spec_from_file_location(path.stem.replace('-', '_') + '_cleanup_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rig(monkeypatch, name, argv, stream=None):
    module = _load(name)
    calls = []

    class Adb:
        def __init__(self, executable):
            calls.append(('adb', executable))

        def forward(self, port):
            calls.append(('forward', port))

    monkeypatch.setattr(module.deploy, 'Adb', Adb)
    monkeypatch.setattr(module.deploy, 'find_adb', lambda explicit=None: explicit or 'adb')
    def fake_deploy(*args, **kwargs):
        calls.append(('deploy',))
        module.deploy.SESSION['receiver_started'] = True     # as the real deploy() marks a started receiver

    monkeypatch.setattr(module.deploy, 'deploy', fake_deploy)
    def stop_receiver(*args, **kwargs):
        calls.append(('stop_receiver',))
        return 'finished'

    monkeypatch.setattr(module.deploy, 'stop_receiver', stop_receiver)
    monkeypatch.setattr(module.deploy, 'SESSION', {})
    monkeypatch.setattr(module, 'already_deployed', lambda _adb: False)
    monkeypatch.setattr(module, 'reach_service_mode', lambda _adb: calls.append(('service-mode',)))
    monkeypatch.setattr(module.signal, 'signal', lambda *args: calls.append(('signal',)))

    import deadman
    monkeypatch.setattr(deadman, 'install', lambda *args, **kwargs: calls.append(('keepalive',)))
    monkeypatch.setattr(deadman, 'marking', lambda log: log)
    monkeypatch.setattr(deadman, 'session_active', lambda session: False)

    def run_stream(_sender, _argv):
        calls.append(('stream',))
        if stream is not None:
            raise stream

    monkeypatch.setattr(deadman, 'run_stream', run_stream)
    monkeypatch.setattr(sys, 'argv', [str(REPO / name), *argv])
    return module, calls


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
@pytest.mark.parametrize('stream', [None, KeyboardInterrupt()])
def test_hard_exit_stops_receiver(monkeypatch, name, stream):
    module, calls = _rig(monkeypatch, name, [], stream=stream)
    module.main()
    assert calls[-1] == ('stop_receiver',)


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
def test_error_exit_stops_receiver(monkeypatch, name):
    module, calls = _rig(monkeypatch, name, [], stream=RuntimeError('sender failed'))
    with pytest.raises(RuntimeError, match='sender failed'):
        module.main()
    assert calls[-1] == ('stop_receiver',)


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
@pytest.mark.parametrize('mode', [['--no-restore'], ['--no-stream']])
def test_explicit_handoff_does_not_stop_receiver(monkeypatch, name, mode):
    module, calls = _rig(monkeypatch, name, mode)
    module.main()
    assert ('stop_receiver',) not in calls


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
def test_stop_receiver_command_runs_only_checked_stop(monkeypatch, name):
    module, calls = _rig(monkeypatch, name, ['--stop-receiver'])
    module.main()
    assert calls == [('adb', 'adb'), ('stop_receiver',)]


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
@pytest.mark.parametrize('result', ['finished', 'ended', 'left'])
def test_stop_receiver_command_reports_cleanup_result_to_process(monkeypatch, name, result):
    module, _calls = _rig(monkeypatch, name, ['--stop-receiver'])
    monkeypatch.setattr(module.deploy, 'stop_receiver', lambda *args, **kwargs: result)
    if result == 'finished':
        module.main()
    else:
        with pytest.raises(SystemExit, match=f'incomplete \\({result}\\)'):
            module.main()


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
def test_stop_receiver_command_cleans_an_adopted_receiver_with_fresh_session(monkeypatch, name):
    """Exercise the real stop path from the helper's fresh process state."""
    module = _load(name)
    session = {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
               'receiver_started': False, 'unrestorable': False, 'buttons': False}
    adb = FakeAdb(
        props={'ro.product.device': 'e3t_zv902'},
        ui={'svc': 'stopped', 'loop': ['700'], 'ours': ['701'], 'stock': [], 'bridge': ['702']},
    )
    adb.watchdog = 'watching'
    adb.handlers.insert(0, (r'^busybox pkill -9 eyepiece_bridge',
                            lambda _match: adb.ui.update(bridge=[]) or ''))
    outcomes = []

    monkeypatch.setattr(module.deploy, 'SESSION', session)
    monkeypatch.setattr(module.deploy, 'Adb', lambda _executable: adb)
    monkeypatch.setattr(module.deploy, 'find_adb', lambda _explicit=None: 'adb')

    def run_real_stop(actual_adb, **kwargs):
        outcomes.append(REAL_STOP_RECEIVER(actual_adb, **kwargs))
        return outcomes[-1]

    monkeypatch.setattr(module.deploy, 'stop_receiver', run_real_stop)
    monkeypatch.setattr(sys, 'argv', [str(REPO / name), '--stop-receiver'])

    module.main()

    assert outcomes == ['finished']
    assert session['receiver_started'] is False
    assert adb.watchdog == 'done'
    assert adb.ui == {'svc': 'running', 'loop': [], 'ours': [], 'stock': ['902'],
                      'bridge': []}
    assert adb.wd_stop_requests == 1


def test_mac_gui_hard_stop_invokes_checked_launcher_cleanup():
    text = (REPO / 'mac' / 'menubar_app.py').read_text(encoding='utf-8')
    hard_stop = text[text.index('def _restore_goggles'):text.index('# ---- the flow')]
    assert "[PYTHON, LAUNCHER, '--stop-receiver']" in hard_stop
    assert "'touch /data/local/tmp/fb_stop'" in hard_stop


# Review point 1 on #118: the finally stops only when something of ours runs (stop_once in
# shramko_goggles_link.py), so a run that never reached the goggles prints no power-cycle line.
@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
def test_run_that_never_reached_the_goggles_does_not_stop(monkeypatch, name):
    module, calls = _rig(monkeypatch, name, [])

    def no_goggles(_adb):
        raise SystemExit('no goggles')

    monkeypatch.setattr(module, 'reach_service_mode', no_goggles)
    with pytest.raises(SystemExit):
        module.main()
    assert ('stop_receiver',) not in calls


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
def test_adopted_receiver_is_stopped_at_exit(monkeypatch, name):
    module, calls = _rig(monkeypatch, name, [])
    monkeypatch.setattr(module, 'already_deployed', lambda _adb: True)
    module.main()
    assert ('deploy',) not in calls
    assert calls[-1] == ('stop_receiver',)


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
@pytest.mark.parametrize('flag', ['selinux_wrote', 'unrestorable'])
def test_half_done_deploy_is_stopped_at_exit(monkeypatch, name, flag):
    module, calls = _rig(monkeypatch, name, [])

    def half_way(*args, **kwargs):
        module.deploy.SESSION[flag] = True
        raise RuntimeError('deploy failed')

    monkeypatch.setattr(module.deploy, 'deploy', half_way)
    with pytest.raises(RuntimeError, match='deploy failed'):
        module.main()
    assert calls[-1] == ('stop_receiver',)


# Review point 3 on #118: a failed --stop-receiver shows the user the tail of its output.
def _menubar(monkeypatch, run):
    import types
    fake_objc = types.SimpleNamespace(python_method=lambda f: f)
    appkit = types.SimpleNamespace(NSAlert=None, NSAlertFirstButtonReturn=1000, NSApplication=None,
                                   NSApplicationActivationPolicyRegular=0)
    foundation = types.SimpleNamespace(NSObject=type('NSObject', (), {}))
    pyobjctools = types.SimpleNamespace(AppHelper=None)
    for mod_name, mod in (('objc', fake_objc), ('AppKit', appkit), ('Foundation', foundation),
                          ('PyObjCTools', pyobjctools)):
        monkeypatch.setitem(sys.modules, mod_name, mod)
    module = _load('mac/menubar_app.py')
    monkeypatch.setattr(module.subprocess, 'run', run)
    app = module.GogglesDelegate()
    alerts = []
    app._alert = lambda title, info, buttons: alerts.append((title, info, buttons))
    return app, alerts


def _finished(returncode, stdout='', stderr=''):
    import types
    return types.SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


def test_mac_gui_failed_cleanup_shows_the_recovery_tail(monkeypatch):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        if '--stop-receiver' in cmd:
            return _finished(1, 'step one\nstep two\nPower the goggles off and on.\n',
                             'receiver cleanup is incomplete (ended)\n')
        return _finished(0)

    app, alerts = _menubar(monkeypatch, run)
    app._restore_goggles()
    assert len(alerts) == 1
    assert 'Power the goggles off and on.' in alerts[0][1]
    assert 'receiver cleanup is incomplete (ended)' in alerts[0][1]
    assert any('touch /data/local/tmp/fb_stop' in c for c in calls[1:])


def test_mac_gui_cleanup_that_could_not_run_shows_an_alert(monkeypatch):
    def run(cmd, **kwargs):
        if '--stop-receiver' in cmd:
            raise OSError('no python')
        return _finished(0)

    app, alerts = _menubar(monkeypatch, run)
    app._restore_goggles()
    assert len(alerts) == 1 and 'no python' in alerts[0][1]


def test_mac_gui_finished_cleanup_shows_nothing(monkeypatch):
    calls = []
    app, alerts = _menubar(monkeypatch, lambda cmd, **kwargs: calls.append(cmd) or _finished(0))
    app._restore_goggles()
    assert alerts == [] and len(calls) == 1
