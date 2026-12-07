"""Integration of PR #73 into train-3 (lead 22, brief22-int-pr73): start order of main() and --selfcheck lines.

Without --experimental-bridge a run must be exactly c7a3d50 (train-3 before the merge): the call order below is
the one of c7a3d50's main(), hard-coded. With the flag: the reviewed order of 48e82e3 (sender checks deferred on
the bridge path) plus the train-3 steps (display check, feedback start once), and --play360 / --web360 refused.
Every collaborator is a recorder: nothing here touches USB, adb, a display or the goggles.
"""
import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
sys.path.insert(0, str(ROOT))

import device_profiles  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402

FLAG = '--experimental-bridge'

# c7a3d50 main(), a plain stream start, up to environment_report (where adb would follow)
C7_PLAIN = ['start_log', 'stream_options', 'latprobe_options', 'sender_args', 'monitor_option', 'play360_option',
            'display_check_at_start', 'take_instance_guard', 'tune_before_goggles', 'show_start_notice',
            'feedback_start', 'update_check_at_start', 'environment_report']
C7_SELFCHECK = C7_PLAIN[:8] + ['selfcheck']
C7_RESTORE = C7_PLAIN[:8] + ['restore_usb']
C7_SCAN = C7_PLAIN[:8] + ['show_start_notice', 'feedback_start', 'environment_report']   # no tuning, no updates

# 48e82e3 with the train-3 steps: sender checks deferred, notice + feedback + update check once before the path
BRIDGE_START = ['start_log', 'stream_options', 'latprobe_options', 'display_check_at_start', 'take_instance_guard',
                'tune_before_goggles', 'bridge_import_stop', 'show_start_notice', 'feedback_start',
                'update_check_at_start', 'bridge_path']


class Stop(Exception):
    """Raised where the real code would go on to adb."""


@pytest.fixture
def rec(monkeypatch):
    calls = []
    rig = dict(calls=calls, bridge_path=True, selfcheck=0, restore_usb=0)

    def recorder(name, value=None):
        def f(*a, **k):
            calls.append(name)
            if name == 'environment_report':
                raise Stop()
            if name == 'sender_args':
                return types.SimpleNamespace(play360=None)
            if name in ('bridge_path', 'selfcheck', 'restore_usb'):
                return rig[name]
            if name in ('stream_options', 'tune_before_goggles'):
                return []
            return value
        return f

    for name in ('start_log', 'stream_options', 'latprobe_options', 'sender_args', 'monitor_option',
                 'play360_option', 'display_check_at_start', 'take_instance_guard', 'tune_before_goggles',
                 'show_start_notice', 'feedback_start', 'update_check_at_start', 'environment_report',
                 'selfcheck', 'restore_usb', 'bridge_import_stop', 'bridge_path'):
        monkeypatch.setattr(sl, name, recorder(name), raising=False)   # raising=False: also runs on c7a3d50
    monkeypatch.setattr(sl, 'say', lambda text='': None)
    monkeypatch.setattr(sl, 'log_only', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'quick_edit_off', lambda *a: None)
    monkeypatch.setattr(sl.os, 'name', 'nt')
    return rig


def run_main(monkeypatch, argv):
    monkeypatch.setattr(sys, 'argv', ['sgl'] + argv)
    monkeypatch.setattr(sl, 'window_default', lambda: False)   # lead 25: no options = the window on Windows
    return sl.main()


@pytest.mark.parametrize('argv, want', [([], C7_PLAIN), (['--fps=60'], C7_PLAIN), (['--uninstall'], C7_SCAN),
                                        (['--scan-report'], C7_SCAN)])
def test_noflag_order_is_c7a3d50(rec, monkeypatch, argv, want):
    with pytest.raises(Stop):
        run_main(monkeypatch, argv)
    assert rec['calls'] == want


@pytest.mark.parametrize('rc', [0, 1])
def test_noflag_selfcheck_and_restore_usb_order_and_exit_codes(rec, monkeypatch, rc):
    rec['selfcheck'] = rec['restore_usb'] = rc
    for argv, want in ((['--selfcheck'], C7_SELFCHECK), (['--restore-usb'], C7_RESTORE)):
        rec['calls'].clear()
        with pytest.raises(SystemExit) as e:
            run_main(monkeypatch, argv)
        assert e.value.code == rc and rec['calls'] == want


def test_flag_bridge_path_order_notice_and_feedback_once(rec, monkeypatch):
    assert run_main(monkeypatch, [FLAG]) is None
    assert rec['calls'] == BRIDGE_START


def test_flag_goggles3_falls_through_with_one_notice_feedback_and_update_check(rec, monkeypatch):
    rec['bridge_path'] = False
    with pytest.raises(Stop):
        run_main(monkeypatch, [FLAG])
    assert rec['calls'] == BRIDGE_START + ['sender_args', 'monitor_option', 'play360_option', 'environment_report']


def test_flag_selfcheck_order(rec, monkeypatch):
    with pytest.raises(SystemExit):
        run_main(monkeypatch, ['--selfcheck', FLAG])
    assert rec['calls'] == ['start_log', 'stream_options', 'latprobe_options', 'display_check_at_start',
                            'take_instance_guard', 'selfcheck']


@pytest.mark.parametrize('extra', [['--play360=a.mp4'], ['--play360', 'a.mp4'], ['--web360'], ['--web360=youtube'],
                                   ['--web360-fov', '80'], ['--fov360=90']])
def test_flag_with_360_options_is_refused_before_anything(rec, monkeypatch, extra):
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, [FLAG] + extra)
    assert 'cannot be combined with --experimental-bridge: nothing was started' in str(e.value.code)
    assert rec['calls'] == ['start_log']


# ---- --selfcheck lines ------------------------------------------------------------------------------------

def device(code, verdict, node='N1'):
    return dict(bus_name='e3t', instance_id='USB\\VID_2CA3&PID_0020\\' + node, port='Port_#0003.Hub_#0002',
                code=code, verdict=verdict, layout={4: 'ff/43/01'}, nodes=[{'id': node, 'mi': 4}])


@pytest.fixture
def sc(monkeypatch, tmp_path):
    rig = dict(devs=[], opened=0)
    dist = tmp_path / 'dist'
    dist.mkdir()
    for m in ('natartos_loader.so', 'eyepiece_bridge', 'inject.sh'):
        (dist / m).write_text('x')

    class Goggles:
        driver = 'WinUSB'

        @classmethod
        def open(cls):
            rig['opened'] += 1
            return cls()
    eyepiece = types.SimpleNamespace(find_ffmpeg=lambda: 'ff.exe', ENCODERS=['libx264'])
    deploy = types.SimpleNamespace(find_adb=lambda: 'adb.exe', ADB_ENV={}, MODS=[], DIST=dist)
    usb = types.SimpleNamespace(Goggles=Goggles, NoDriver=type('NoDriver', (Exception,), {}), libusb0_dlls=lambda: [])
    pnp = types.SimpleNamespace(dji_devices=lambda: rig['devs'], mode=lambda nodes: 'service' if nodes else 'absent',
                                list_goggles=lambda: [n for d in rig['devs'] for n in d['nodes']],
                                describe=lambda nodes: 'DESCRIBE')
    bridge = types.SimpleNamespace(
        selfcheck_lines=lambda d: (['INFO  BRIDGE LINE'] if device_profiles.dispatch(
            d['code'], d['verdict'], experimental=True) == 'bridge' else []),
        bundle_line=lambda: None)
    for name, mod in (('eyepiece_pc', eyepiece), ('deploy_goggles3', deploy), ('goggles_usb', usb), ('winpnp', pnp),
                      ('bridge_goggles2', bridge)):
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.setattr(sl.subprocess, 'run', lambda cmd, **k: types.SimpleNamespace(
        stdout='libx264' if cmd[0] == 'ff.exe' else 'Android Debug Bridge version 1.0.41\n'))
    monkeypatch.setattr(sl, 'absent_text', lambda chosen: 'ABSENT')
    monkeypatch.setattr(sl, 'play360_gl_ready', lambda timeout=None: 'GL OK')
    return rig


def lines(capsys, *a, **k):
    rc = sl.selfcheck(*a, **k)
    return rc, capsys.readouterr().out.splitlines()


G2 = ('DJI device e3t', None)
FOUND_G2 = 'FOUND  DJI device e3t on USB: this version works with DJI Goggles 3 only; nothing was sent to it'


@pytest.mark.skipif(os.name != 'nt', reason='the DJI device lines of --selfcheck are Windows only')
def test_noflag_selfcheck_goggles2_is_refused_as_in_c7a3d50(sc, capsys):
    sc['devs'] = [device(None, 'not_zv902')]
    rc, out = lines(capsys)
    assert rc == 1 and out[5] == FOUND_G2 and out[-1] == 'selfcheck: UNSUPPORTED MODEL'
    assert 'PASS' not in out[-1] and sc['opened'] == 0 and 'INFO  BRIDGE LINE' not in out


@pytest.mark.skipif(os.name != 'nt', reason='the DJI device lines of --selfcheck are Windows only')
@pytest.mark.parametrize('code', [None, 'zv900', 'zv901'])
def test_flag_selfcheck_goggles2_integra_not_refused_not_opened(sc, capsys, code):
    if code and code not in device_profiles.bridge_codes():
        pytest.skip('%s is not a bridge code here' % code)
    sc['devs'] = [device(code, 'not_zv902')]
    rc, out = lines(capsys, bridge=True)
    assert rc == 0 and out[-1] == 'selfcheck: PASS'
    assert not any(ln.startswith('FOUND') for ln in out) and 'INFO  BRIDGE LINE' in out
    assert sc['opened'] == 0 and not any('goggles on USB' in ln for ln in out)


@pytest.mark.skipif(os.name != 'nt', reason='the DJI device lines of --selfcheck are Windows only')
@pytest.mark.parametrize('code, verdict', [('zv300', 'not_zv902'), ('zv902', 'zv902')])
def test_flag_selfcheck_other_models_same_as_without(sc, capsys, code, verdict):
    sc['devs'] = [device(code, verdict)]
    rc0, out0 = lines(capsys)
    rc1, out1 = lines(capsys, bridge=True)
    assert (rc1, out1) == (rc0, out0)
    if verdict == 'not_zv902':
        assert rc1 == 1 and out1[-1] == 'selfcheck: UNSUPPORTED MODEL' and any(ln.startswith('FOUND') for ln in out1)
    else:
        assert rc1 == 0 and 'PASS  USB link: WinUSB' in out1
