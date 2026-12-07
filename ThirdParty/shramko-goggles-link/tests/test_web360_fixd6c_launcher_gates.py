"""Fix D6c (review 21 m1): the launcher's reconnect round is gated on deadman.STOPPING.

From the moment dead-man fires in a --web360 session (STOPPING is set only when a before-exit step is registered)
the launcher starts no new round and sends the goggles nothing: no adb query, no service-mode switch, no deploy,
no stream start. One test per gated place, each fails on c412ce5 because the goggles call it records happens.
The last test: without a registered step (no --web360) the reconnect round runs exactly as before.

No device, no adb, no USB: every device module is a fake. park_if_stopping is replaced by one that ends the test
instead of waiting for dead-man's os._exit.
"""
import sys
import types

import pytest

import deadman
import eyepiece_pc as real_ep
import shramko_goggles_link as sl


class _EndOfTest(BaseException):
    pass


def _park():
    if deadman.STOPPING.is_set():
        raise _EndOfTest()


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'set_phase', lambda phase: None, raising=False)
    monkeypatch.setitem(sys.modules, 'device_profiles', types.SimpleNamespace(
        TwoGoggles=type('TwoGoggles', (Exception,), {}),
        lookup=lambda name: types.SimpleNamespace(name=str(name), service_mode_allowed=True, why='')))
    yield
    deadman.STOPPING.clear()


def _park_ends_test(monkeypatch):
    monkeypatch.setattr(deadman, 'park_if_stopping', _park)


def _deploy(fn=None, **extra):
    return types.SimpleNamespace(deploy=fn or (lambda adb, log=None, warn=None, **k: None), SESSION={},
                                 SelinuxWriteMismatch=type('SelinuxWriteMismatch', (Exception,), {}),
                                 TmpRefused=type('TmpRefused', (RuntimeError,), {}), **extra)


def _ep(run):
    return types.SimpleNamespace(run=run, GogglesLost=real_ep.GogglesLost, StreamError=real_ep.StreamError,
                                 PictureStopped=real_ep.PictureStopped)


def _args():
    return types.SimpleNamespace(play360=None, latprobe=0, on_stats=deadman.stats_progress)


# 1. stream_rounds loop top: the window closed during the 3 s wait -> no new round (no reach_service_mode)
def test_no_new_round_after_deadman_fired_in_the_wait(monkeypatch, quiet):
    _park_ends_test(monkeypatch)
    calls = []

    def reach(adb, first=True):
        calls.append(('reach_service_mode', deadman.STOPPING.is_set()))
        if deadman.STOPPING.is_set():
            raise _EndOfTest()
    monkeypatch.setattr(sl, 'reach_service_mode', reach)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: deadman.STOPPING.set() if s == 3 else None)

    def run(args, log=None):
        raise real_ep.GogglesLost('cable pulled')
    with pytest.raises(_EndOfTest):
        sl.stream_rounds([], object(), _args(), _deploy(), _ep(run))
    assert calls == [('reach_service_mode', False)], calls


# 2. reach_service_mode loop top: dead-man fired while it waited 1 s -> no further adb query
def test_reach_service_mode_asks_nothing_after_deadman_fired(monkeypatch, quiet):
    _park_ends_test(monkeypatch)
    events = []

    class Adb:
        def find_goggles(self):
            events.append(('find_goggles', deadman.STOPPING.is_set()))
            if deadman.STOPPING.is_set():
                raise _EndOfTest()
            return False

        def kill_server(self):
            pass
    monkeypatch.setitem(sys.modules, 'goggles_usb', types.SimpleNamespace())
    monkeypatch.setitem(sys.modules, 'winpnp', types.SimpleNamespace(list_goggles=lambda: [],
                                                                    mode=lambda nodes: 'adb'))
    monkeypatch.setattr(sl.time, 'sleep', lambda s: deadman.STOPPING.set())
    with pytest.raises(_EndOfTest):
        sl.reach_service_mode(Adb(), first=False)
    assert events == [('find_goggles', False)], events


# 3. reach_service_mode, the service-mode switch: dead-man fired during detect() of the same round -> no enable()
def test_no_service_mode_switch_after_deadman_fired(monkeypatch, quiet):
    _park_ends_test(monkeypatch)
    events = []

    class G:
        adb_mode = False
        driver = 'WinUSB'
        iface_summary = []

        def detect(self):
            deadman.STOPPING.set()        # the window is closed while the goggles are being identified
            return {'handshake_ok': True, 'device_id': 'zv902', 'model': 'DJI Goggles 3', 'firmware': 'x'}

        def enable(self, log=None):
            events.append(('enable', deadman.STOPPING.is_set()))
            raise _EndOfTest()

    class Adb:
        def find_goggles(self):
            return False
    exc = type('E', (Exception,), {})
    monkeypatch.setitem(sys.modules, 'goggles_usb', types.SimpleNamespace(
        Goggles=types.SimpleNamespace(open=lambda: G()), NotConnected=exc, NotGoggles3=exc, NoDriver=exc,
        UsbBusy=exc))
    monkeypatch.setitem(sys.modules, 'winpnp', types.SimpleNamespace(list_goggles=lambda: [],
                                                                    mode=lambda nodes: 'stock'))
    with pytest.raises(_EndOfTest):
        sl.reach_service_mode(Adb(), first=False)
    assert events == [], events


# 4. stream_rounds, deploy failed: dead-man fired meanwhile -> no "did the goggles go away" adb query
def test_no_adb_query_after_failed_deploy_once_deadman_fired(monkeypatch, quiet):
    _park_ends_test(monkeypatch)
    events = []
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=True: None)

    class Adb:
        def find_goggles(self):
            events.append('find_goggles')
            raise _EndOfTest()

    def deploy_fn(adb, log=None, warn=None, **k):
        deadman.STOPPING.set()            # a deploy past its own gate fails while the window is closed
        raise RuntimeError('device gone')
    with pytest.raises(_EndOfTest):
        sl.stream_rounds([], Adb(), _args(), _deploy(deploy_fn), _ep(lambda args, log=None: None))
    assert events == [], events


# 5. stream_rounds, goggles lost with --goggles-buttons: dead-man fired -> no back-stop adb check
def test_no_back_stop_check_after_deadman_fired(monkeypatch, quiet):
    _park_ends_test(monkeypatch)
    events = []
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=True: None)

    def ended(adb):
        events.append('ended_on_goggles')
        raise _EndOfTest()

    def run(args, log=None):
        deadman.STOPPING.set()
        raise real_ep.GogglesLost('capture lost')
    with pytest.raises(_EndOfTest):
        sl.stream_rounds([sl.BUTTONS_FLAG], object(), _args(), _deploy(ended_on_goggles=ended), _ep(run))
    assert events == [], events


# 6. without --web360: no before-exit step -> STOPPING never set -> the reconnect round runs as before
def test_without_web360_reconnect_round_unchanged(monkeypatch, quiet):
    calls = []
    exits = []
    dm = deadman.Deadman(send=lambda t: None, active=lambda: True, log=lambda s: None, exit=exits.append)
    assert dm.before_exit == []

    def sleep(s):
        if s == 3:
            dm.request('window closed')   # the 1.4.0 path: request, then exit (fake here); nothing parks
    monkeypatch.setattr(sl.time, 'sleep', sleep)
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=True: calls.append(('reach', first)))

    def deploy_fn(adb, log=None, warn=None, **k):
        calls.append('deploy')
    runs = []

    def run(args, log=None):
        runs.append(1)
        calls.append('run')
        if len(runs) == 1:
            raise real_ep.GogglesLost('cable pulled')
    sl.stream_rounds([], object(), _args(), _deploy(deploy_fn), _ep(run))
    assert not deadman.STOPPING.is_set()
    assert exits == [deadman.EXIT_CODE]
    assert calls == [('reach', True), 'deploy', 'run', ('reach', False), 'deploy', 'run'], calls
