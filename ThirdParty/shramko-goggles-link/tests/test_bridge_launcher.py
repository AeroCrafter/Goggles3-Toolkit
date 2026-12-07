"""The launcher side of the Goggles 2 path (lane t4-c, stage S4).

Fakes only: the launcher's functions are called with recording fakes (no main() run reaches USB, adb or the
goggles; nothing is started as a program). No USB device, no goggles-bridge code.

- DJI Assistant 2 is never closed or ended on the bridge path; a running one gets one line (adversary test 8, D6);
- a busy claim of interface 4 stops with "Close DJI Assistant 2, then start again", counts no attempt (D17);
- a frozen build runs the path as a source run does (owner 2026-12-04, replaces D7): notice, wait, run;
- the update check runs once per start with the flag (m1);
- --selfcheck without the flag prints the 1.3.2 lines only (m2);
- closing the console window sets the engine's stop_event (m4);
- the bridge's own ffmpeg lookup never looks in the current folder (m5);
- --bridge-probe is accepted only together with --experimental-bridge;
- the simulator no longer puts upstream's tests folder on sys.path.
"""
import errno
import os
import shutil
import subprocess
import sys
import threading
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT))

import bridge_goggles2 as bridge  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402

FLAG = '--experimental-bridge'
PROBE = '--bridge-probe'
D17 = 'Close DJI Assistant 2, then start again'


class Stop(Exception):
    """Raised by a fake where the real code would go on to adb or the goggles."""


class FakeUsbError(Exception):
    """Stands for goggles_bridge.usb_transport.UsbTransportError (the engine retries it)."""


def dev():
    return dict(bus_name='e3t', instance_id='USB\\VID_2CA3&PID_0020\\SIM', port='Port_#0003.Hub_#0002', code=None,
                verdict='not_zv902', layout={4: 'ff/43/01'}, nodes=[{'id': 'SIM-MI04', 'mi': 4}])   # int pr73: t3-e reads nodes


# ---- check_argv: --bridge-probe only with the flag -------------------------------------------------------

def test_bridge_probe_is_accepted_only_with_the_flag():
    assert sl.check_argv([PROBE]) == PROBE
    assert sl.check_argv([FLAG, PROBE]) is None
    assert sl.check_argv([PROBE, FLAG, '--bridge-seconds=5']) is None
    assert sl.check_argv([FLAG, '--bridge-prob']) == '--bridge-prob'
    assert set(bridge.BRIDGE_FLAGS) == sl.BRIDGE_ONLY_FLAGS


# ---- bridge_path: Assistant never closed (adversary test 8), frozen first ---------------------------------

@pytest.fixture
def path_rig(monkeypatch):
    """bridge_path with every outside call faked; rig['said'], rig['run'], rig['kills'] record what happened."""
    import device_profiles
    import winpnp
    rig = dict(said=[], run=[], kills=[], waited=0)
    monkeypatch.setattr(sl, 'say', lambda text='': rig['said'].append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'environment_report', lambda: '')

    def wait(*a, **k):
        rig['waited'] += 1
        return dev()
    monkeypatch.setattr(bridge, 'wait_for_device', wait)
    monkeypatch.setattr(device_profiles, 'dispatch', lambda code, verdict, experimental=False: 'bridge')
    monkeypatch.setattr(bridge, 'run_bridge', lambda *a, **k: rig['run'].append(k) or {})
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: [(4321, 'DJI Assistant 2.exe')])
    monkeypatch.setattr(winpnp, 'close_dji_assistant', lambda *a, **k: rig['kills'].append('close_dji_assistant'))
    monkeypatch.setattr(winpnp, 'dji_devices', lambda: [dev()])
    for mod, name in ((os, 'kill'), (subprocess, 'run'), (subprocess, 'Popen'), (subprocess, 'call'),
                      (subprocess, 'check_call'), (subprocess, 'check_output')):
        monkeypatch.setattr(mod, name, lambda *a, _n=name, **k: rig['kills'].append(_n), raising=False)
    monkeypatch.setitem(sys.modules, 'eyepiece_pc', types.SimpleNamespace(find_ffmpeg=lambda: 'C:/ff/ffmpeg.exe'))
    return rig


def test_bridge_path_does_not_close_assistant_up_front(path_rig):
    assert sl.bridge_path([FLAG]) is True
    assert path_rig['kills'] == []                                  # no close, no kill, no process started
    assert len(path_rig['run']) == 1 and path_rig['run'][0]['ffmpeg'] == 'C:/ff/ffmpeg.exe'
    lines = [s for s in path_rig['said'] if 'DJI Assistant 2' in s]
    assert len(lines) == 1 and 'does not close it' in lines[0] and 'Closing' not in lines[0]


def test_frozen_build_runs_the_path_with_the_same_notice(path_rig, monkeypatch):
    monkeypatch.setattr(bridge._paths, 'frozen', lambda: True)
    assert sl.bridge_path([FLAG]) is True
    assert path_rig['said'][0] == sl.BRIDGE_START_TEXT and path_rig['waited'] == 1   # u161-ux m5: launcher's text
    assert len(path_rig['run']) == 1 and path_rig['kills'] == []
    assert not hasattr(bridge, 'FROZEN_TEXT') and not hasattr(sl, 'bridge_frozen_stop')


# ---- main: update check once, frozen before the notice ----------------------------------------------------

@pytest.fixture
def main_rig(monkeypatch):
    rig = dict(notice=0, updates=0, said=[])
    monkeypatch.setattr(sl, 'start_log', lambda: None)
    monkeypatch.setattr(sl, 'take_instance_guard', lambda argv: None)
    monkeypatch.setattr(sl, 'show_start_notice', lambda: rig.__setitem__('notice', rig['notice'] + 1))
    monkeypatch.setattr(sl, 'update_check_at_start', lambda argv: rig.__setitem__('updates', rig['updates'] + 1))
    monkeypatch.setattr(sl, 'say', lambda text='': rig['said'].append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'quick_edit_off', lambda *a: None)
    monkeypatch.setattr(sl.os, 'name', 'nt')

    def no_further():
        raise Stop('the 1.3.1 path')
    monkeypatch.setattr(sl, 'environment_report', no_further)    # before adb on the 1.3.1 path
    return rig


def test_update_check_runs_once_when_the_flag_falls_through(main_rig, monkeypatch):
    monkeypatch.setattr(sl, 'bridge_path', lambda argv: False)       # a Goggles 3 is on USB
    monkeypatch.setattr(sys, 'argv', ['sgl', FLAG])
    with pytest.raises(Stop):
        sl.main()
    assert (main_rig['notice'], main_rig['updates']) == (1, 1)


def test_update_check_runs_once_on_the_bridge_path(main_rig, monkeypatch):
    monkeypatch.setattr(sl, 'bridge_path', lambda argv: True)
    monkeypatch.setattr(sys, 'argv', ['sgl', FLAG])
    assert sl.main() is None
    assert (main_rig['notice'], main_rig['updates']) == (1, 1)


def test_frozen_main_with_the_flag_reaches_the_bridge_path_after_the_notice(main_rig, monkeypatch):
    monkeypatch.setattr(bridge._paths, 'frozen', lambda: True)
    monkeypatch.setattr(sl, 'bridge_path', lambda argv: True)
    monkeypatch.setattr(sys, 'argv', ['sgl', FLAG])
    assert sl.main() is None
    assert (main_rig['notice'], main_rig['updates']) == (1, 1)


# ---- --selfcheck: the 1.3.2 lines without the flag --------------------------------------------------------

@pytest.fixture
def selfcheck_rig(monkeypatch, tmp_path):
    dist = tmp_path / 'dist'
    dist.mkdir()
    for m in ('natartos_loader.so', 'eyepiece_bridge', 'inject.sh'):
        (dist / m).write_text('x')
    eyepiece = types.SimpleNamespace(find_ffmpeg=lambda: 'ff.exe', ENCODERS=['libx264'])
    deploy = types.SimpleNamespace(find_adb=lambda: 'adb.exe', ADB_ENV={}, MODS=[], DIST=dist)
    usb = types.SimpleNamespace(Goggles=None, NoDriver=type('NoDriver', (Exception,), {}), libusb0_dlls=lambda: [])
    pnp = types.SimpleNamespace(dji_devices=lambda: [dev()], list_goggles=lambda: [], mode=lambda nodes: 'absent',
                                describe=lambda nodes: '')
    for name, mod in (('eyepiece_pc', eyepiece), ('deploy_goggles3', deploy), ('goggles_usb', usb), ('winpnp', pnp)):
        monkeypatch.setitem(sys.modules, name, mod)

    def run(cmd, **k):
        return types.SimpleNamespace(stdout='libx264' if cmd[0] == 'ff.exe' else 'Android Debug Bridge version 1.0.41\n')
    monkeypatch.setattr(sl.subprocess, 'run', run)
    monkeypatch.setattr(sl, 'absent_text', lambda chosen: 'ABSENT')
    monkeypatch.setattr(bridge, 'selfcheck_lines', lambda d: ['INFO  BRIDGE LINE'])
    monkeypatch.setattr(sl, 'play360_gl_ready', lambda timeout=None: 'GL OK')   # 1.4.0: one INFO line, no child process here
    return dist


OLD_LINES = ['PASS  ffmpeg: ff.exe (encoders: libx264)',
             'PASS  adb: adb.exe (Android Debug Bridge version 1.0.41)',
             'PASS  receiver files for the goggles: {dist}',
             'INFO  OpenGL for the 360 player: GL OK',
             'INFO  DJI device e3t (USB\\VID_2CA3&PID_0020\\SIM) port Port_#0003.Hub_#0002: interfaces '
             'MI_04=ff/43/01 -> not Goggles 3',
             # int pr73: train-3 t3-e line without the flag (c7a3d50); with the flag the bridge line replaces it
             'FOUND  DJI device e3t on USB: this version works with DJI Goggles 3 only; nothing was sent to it',
             'ABSENT',
             'INFO  DJI USB libraries on this PC: none (not needed)',
             'selfcheck: PASS']


@pytest.mark.skipif(os.name != 'nt', reason='the DJI device lines of --selfcheck are Windows only')
def test_selfcheck_without_the_flag_prints_the_old_lines(selfcheck_rig, capsys):
    assert sl.selfcheck() == 0
    want = [ln.replace('{dist}', str(selfcheck_rig)) for ln in OLD_LINES]
    assert capsys.readouterr().out.splitlines() == want


@pytest.mark.skipif(os.name != 'nt', reason='the DJI device lines of --selfcheck are Windows only')
def test_selfcheck_with_the_flag_adds_the_bridge_lines(selfcheck_rig, capsys):
    assert sl.selfcheck(bridge=True) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[5] == 'INFO  BRIDGE LINE' and len(out) == len(OLD_LINES)     # no FOUND line with the flag
    assert not any(ln.startswith('FOUND') for ln in out)


@pytest.mark.skipif(os.name != 'nt', reason='the DJI device lines of --selfcheck are Windows only')
@pytest.mark.parametrize('verdict', ['PASS', 'FAIL'])
def test_frozen_selfcheck_with_the_flag_says_the_bundle_line_once(selfcheck_rig, capsys, monkeypatch, verdict):
    line = '%s  goggles-bridge in this build: test' % verdict
    monkeypatch.setattr(bridge, 'bundle_line', lambda: line)
    assert sl.selfcheck() == 0                                       # without the flag: no bundle line
    assert line not in capsys.readouterr().out
    assert sl.selfcheck(bridge=True) == (0 if verdict == 'PASS' else 1)
    out = capsys.readouterr().out.splitlines()
    assert out.count(line) == 1 and out[6] == line and len(out) == len(OLD_LINES) + 1   # int pr73: FOUND gone


def test_main_passes_the_flag_to_selfcheck(main_rig, monkeypatch):
    got = []
    monkeypatch.setattr(sl, 'selfcheck', lambda bridge=False: got.append(bridge) or 0)
    for argv, want in ((['--selfcheck'], False), (['--selfcheck', FLAG], True)):
        monkeypatch.setattr(sys, 'argv', ['sgl'] + argv)
        with pytest.raises(SystemExit):
            sl.main()
        assert got.pop() is want


# ---- busy claim (D17) -------------------------------------------------------------------------------------

class BusyUsbError(Exception):
    """Stands for usb.core.USBError of PyUSB."""

    def __init__(self, text, code=None, err=None):
        super().__init__(text)
        self.backend_error_code, self.errno = code, err


def busy_up(error, calls):
    def control_usb(dll, write_size=16384):
        calls.append(dll)
        raise error
    usb = types.SimpleNamespace(ControlUsb=control_usb, UsbTransportError=FakeUsbError,
                                select_control_device=lambda devices: devices[0])
    return types.SimpleNamespace(usb=usb)


def wrapped(inner):
    try:
        raise inner
    except Exception as e:
        try:
            raise FakeUsbError('cannot claim interface 4') from e
        except FakeUsbError as outer:
            return outer


@pytest.mark.parametrize('error', [BusyUsbError('[Errno 16] Resource busy', -6, errno.EBUSY),
                                   BusyUsbError('libusb0-dll:err [claim_interface] could not claim interface 4, '
                                                'win error: The requested resource is in use.', -16, 16),
                                   BusyUsbError('x', None, errno.EBUSY),
                                   'wrapped'])
def test_busy_claim_gives_the_d17_text_and_counts_no_attempt(error):
    if error == 'wrapped':
        error = wrapped(BusyUsbError('Resource busy', None, errno.EBUSY))
    calls = []
    factory = bridge.transport_factory(busy_up(error, calls), 'e3t', 'Port_#0003.Hub_#0002', None,
                                       pnp=lambda: [dev()])
    with pytest.raises(bridge.Refused) as e:
        factory('libusb0_device.dll')
    assert D17 in str(e.value) and factory.state['failed'] == 0
    with pytest.raises(bridge.Refused):
        factory('libusb0_device.dll')                  # refused for good: ControlUsb is not tried again
    assert calls == ['libusb0_device.dll']


def test_other_open_errors_stay_retryable():
    calls = []
    factory = bridge.transport_factory(busy_up(FakeUsbError('no DJI control interface found'), calls), 'e3t',
                                       'Port_#0003.Hub_#0002', None, pnp=lambda: [dev()])
    with pytest.raises(FakeUsbError):
        factory('libusb0_device.dll')
    assert factory.state['failed'] == 0 and not factory.state['refused']


# ---- console close sets the engine's stop_event (m4) -------------------------------------------------------

def test_console_close_sets_the_engines_stop_event(tmp_path):
    hooks, removed, seen = [], [], {}

    def install(on_close):
        hooks.append(on_close)
        return lambda: removed.append(True)

    class Engine:
        def __init__(self, settings, log_path, stop_event=None, **kw):
            self.stop = stop_event

        def run(self):
            closer = threading.Thread(target=hooks[0], args=('the window was closed',), daemon=True)
            closer.start()
            seen['stopped'] = self.stop.wait(2.0)
            seen['closer_waiting'] = closer.is_alive()     # the handler waits for the engine to end
    up = types.SimpleNamespace(root=Path('.'), usb=types.SimpleNamespace(UsbTransportError=FakeUsbError),
                               session=types.SimpleNamespace(SessionError=type('SE', (Exception,), {})))
    up.engine = types.SimpleNamespace(
        BridgeEngine=Engine,
        BridgeSettings=lambda dll, ffmpeg, **kw: types.SimpleNamespace(windows=True, fps=60, bitrate_mbps=16,
                                                                       capture='gfxcapture', encoder='nvenc'),
        encoder_command=lambda s: ['ffmpeg', '-c:v', 'h264_nvenc', '-bf', '0', '-bufsize', '100000'])
    bridge.run_bridge(dev(), [FLAG], lambda t='': None, lambda t: None, log_dir=tmp_path, up=up,
                      transport=lambda dll: pytest.fail('nothing opened'), console_close=install)
    assert len(hooks) == 1 and seen == dict(stopped=True, closer_waiting=True) and removed == [True]


# ---- find_ffmpeg never looks in the current folder (m5) ----------------------------------------------------

def test_find_ffmpeg_skips_the_current_folder(tmp_path, monkeypatch):
    name = 'ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'
    here, other, local = tmp_path / 'here', tmp_path / 'bin', tmp_path / 'local'
    for d in (here, other, local):
        d.mkdir()
    (here / name).write_text('planted')
    monkeypatch.chdir(here)
    for env in ('SHRAMKO_FFMPEG', 'GOGGLES_FFMPEG'):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    monkeypatch.setattr(shutil, 'which', lambda *a, **k: pytest.fail('shutil.which called'))
    monkeypatch.setenv('PATH', os.pathsep.join(['.', '', 'bin', str(other)]))
    assert bridge.find_ffmpeg() is None
    (other / name).write_text('real')
    assert bridge.find_ffmpeg() == str(other / name)
    links = local / 'Microsoft' / 'WinGet' / 'Links'
    links.mkdir(parents=True)
    (links / name).write_text('winget')
    monkeypatch.setenv('PATH', '.')
    assert bridge.find_ffmpeg() == str(links / name)


# ---- the simulator: no upstream tests folder on sys.path ---------------------------------------------------

def test_simulator_does_not_put_upstream_tests_on_sys_path():
    src = (ROOT / 'scripts' / 'simulate_goggles2.py').read_text(encoding='utf-8')
    assert "upstream_root() / 'tests'" not in src and 'import avi_fixture' not in src
    import simulate_goggles2 as sim
    head = sim.avi_header(fps=60)
    assert head[:4] == b'RIFF' and head[8:12] == b'AVI ' and head.endswith(b'movi')
    assert b'hdrl' in head and b'strh' in head and b'H264' in head
    assert sim.avi_chunk(b'00dc', b'abc') == b'00dc\x03\x00\x00\x00abc\x00'
