"""Lane t4-c, fix of review round 1 (reviewer and device-safety adversary on 296e37b).

- B1: --bridge-probe never falls through to the Goggles 3 (1.3.1) path: a device the dispatch does not send to
  the bridge path (Goggles 3 by name, unknown, a refused model) ends with a text, nothing run, closed or bound;
  main() refuses the probe flag whenever the bridge path did not handle it.
- M1 / m2 (Ctrl+C stop text): in tests/test_bridge_texts.py.
- m1: --fps on the bridge path is 60 or 100 only (code, error text and help agree).
- m2: a missing or unimportable bridge_goggles2 gives the "not available in this build" text.
- adversary m1 / a8: a probe whose open fails ends with a window text (BridgeError), nothing sent.
Fakes only: no USB, no adb, no goggles-bridge import, nothing run as a program.
"""
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'orchestrator', ROOT / 'eyepiece-pc', ROOT / 'scripts', ROOT):
    sys.path.insert(0, str(p))

import bridge_goggles2 as bridge  # noqa: E402
import device_profiles  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import winpnp  # noqa: E402

FLAG, PROBE = '--experimental-bridge', '--bridge-probe'


class Stop(Exception):
    pass


class FakeUsbError(RuntimeError):
    pass


def dev(**kw):
    d = dict(bus_name='e3t', instance_id='USB\\VID_2CA3&PID_0020\\X', port='Port_#0003.Hub_#0002', code=None,
             verdict='not_zv902', layout={})
    d.update(kw)
    return d


# ---- B1: the probe flag never reaches another path ---------------------------------------------------------

@pytest.fixture
def probe_rig(monkeypatch):
    rig = dict(touched=[], said=[])

    def touch(name):
        return lambda *a, **k: rig['touched'].append(name)
    monkeypatch.setattr(sl, 'say', lambda text='': rig['said'].append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'environment_report', lambda: rig['touched'].append('environment_report') or '')
    monkeypatch.setattr(bridge._paths, 'frozen', lambda: False)
    monkeypatch.setattr(bridge, 'run_bridge', touch('run_bridge'))
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: [(4321, 'DJI Assistant 2.exe')])
    monkeypatch.setattr(winpnp, 'close_dji_assistant', touch('close_dji_assistant'))
    for name in ('setup_winusb', 'remember_device'):
        if hasattr(sl, name):
            monkeypatch.setattr(sl, name, touch(name))
    return rig


@pytest.mark.parametrize('verdict, code', [('zv902', 'zv902'), ('zv902', None), ('unknown', None)])
def test_probe_with_a_device_dispatched_to_the_goggles3_path_is_refused(probe_rig, monkeypatch, verdict, code):
    d = dev(verdict=verdict, code=code, bus_name='' if code is None else 'wm1000')
    monkeypatch.setattr(bridge, 'wait_for_device', lambda *a, **k: d)
    assert device_profiles.dispatch(code, verdict, experimental=True) == 'receiver'
    with pytest.raises(sl.Fatal) as e:
        sl.bridge_path([FLAG, PROBE])
    assert 'Nothing was sent' in str(e.value) and PROBE in str(e.value)
    assert probe_rig['touched'] == []


def test_probe_with_a_refused_model_sends_nothing(probe_rig, monkeypatch):
    # another named model, probe flag given: Fatal before anything, also before remember_device
    monkeypatch.setattr(bridge, 'wait_for_device', lambda *a, **k: dev(code='zv300', verdict='not_zv902'))
    assert device_profiles.dispatch('zv300', 'not_zv902', experimental=True) == 'refused'
    with pytest.raises(sl.Fatal):
        sl.bridge_path([FLAG, PROBE])
    assert probe_rig['touched'] == []


def test_flag_without_probe_keeps_the_goggles3_path(probe_rig, monkeypatch):
    # guard (no NEG): plan "Goggles 3 on USB: the 1.3.1 Goggles 3 path, unchanged; the bridge sends nothing"
    monkeypatch.setattr(bridge, 'wait_for_device', lambda *a, **k: dev(code='zv902', verdict='zv902'))
    assert sl.bridge_path([FLAG]) is False
    assert probe_rig['touched'] == []


@pytest.fixture
def main_rig(monkeypatch):
    rig = dict(said=[])
    monkeypatch.setattr(sl, 'start_log', lambda: None)
    monkeypatch.setattr(sl, 'take_instance_guard', lambda argv: None)
    monkeypatch.setattr(sl, 'show_start_notice', lambda: None)
    monkeypatch.setattr(sl, 'update_check_at_start', lambda argv: None)
    monkeypatch.setattr(sl, 'say', lambda text='': rig['said'].append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'quick_edit_off', lambda *a: None)
    monkeypatch.setattr(bridge._paths, 'frozen', lambda: False)

    def no_further():
        raise Stop('the 1.3.1 path')
    monkeypatch.setattr(sl, 'environment_report', no_further)    # before adb on the 1.3.1 path
    return rig


def test_main_never_runs_the_goggles3_path_with_the_probe_flag(main_rig, monkeypatch):
    monkeypatch.setattr(sl.os, 'name', 'nt')
    monkeypatch.setattr(sl, 'bridge_path', lambda argv: False)       # whatever made the bridge path decline
    monkeypatch.setattr(sys, 'argv', ['sgl', FLAG, PROBE])
    with pytest.raises(sl.Fatal) as e:
        sl.main()
    assert 'Nothing was sent' in str(e.value)


# ---- m1: fps 60 or 100 only --------------------------------------------------------------------------------

@pytest.mark.parametrize('fps', ['75', '90'])
def test_fps_75_and_90_are_refused(fps):
    with pytest.raises(bridge.BridgeError) as e:
        bridge.parse_options([FLAG, '--fps=' + fps])
    assert str(e.value).endswith('60, 100')


def test_fps_60_and_100_are_accepted_and_match_the_help():
    assert bridge.FPS_CHOICES == (60, 100)
    for fps in (60, 100):
        assert bridge.parse_options([FLAG, '--fps=%d' % fps])['fps'] == fps
    assert '--fps=60|100' in sl.usage()


# ---- m2: bridge_goggles2 missing or broken -------------------------------------------------------------------

def test_missing_bridge_module_gives_the_not_available_text(monkeypatch):
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setitem(sys.modules, 'bridge_goggles2', None)       # import raises ImportError
    with pytest.raises(sl.Fatal) as e:
        sl.bridge_import_stop()
    assert 'not available in this build' in str(e.value) and 'Nothing was sent' in str(e.value)


# ---- adversary m1 / a8: a probe whose open fails --------------------------------------------------------------

def run_probe_over(tmp_path, open_inner):
    up = types.SimpleNamespace(usb=types.SimpleNamespace(UsbTransportError=FakeUsbError), root=tmp_path)
    return bridge.run_bridge(dev(), [FLAG, PROBE], lambda t='': None, lambda t: None, up=up, transport=open_inner,
                             pnp=lambda: [dev()])


def test_probe_open_error_is_a_window_text_and_nothing_is_sent(tmp_path):
    def open_inner(dll):
        raise FakeUsbError('Waiting for powered goggles in Virtual Flight mode')
    with pytest.raises(bridge.BridgeError) as e:
        run_probe_over(tmp_path, open_inner)
    assert 'Nothing was sent' in str(e.value)


def test_probe_read_error_is_a_window_text_and_the_link_is_closed(tmp_path):
    class Link:
        writes, closed = [], False

        def write(self, data):
            self.writes.append(bytes(data))

        def read(self, timeout_ms=100):
            raise FakeUsbError('read failed')

        def close(self):
            self.closed = True
    link = Link()
    with pytest.raises(bridge.BridgeError) as e:
        run_probe_over(tmp_path, lambda dll: link)
    assert 'Only the identity request was sent' in str(e.value)
    assert link.closed and len(link.writes) <= 1
