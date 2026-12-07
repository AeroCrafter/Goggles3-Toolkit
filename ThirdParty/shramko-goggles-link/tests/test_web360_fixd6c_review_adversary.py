"""Review lead 21, D6 fix of lane t3-a (head c412ce5): adversary test, kept outside the worktree.

Finding m1: the launcher's reconnect round is not gated on deadman.STOPPING. A --web360 session (dead-man has
steps) loses the goggles; the window is closed while stream_rounds sleeps its 3 s or waits in reach_service_mode;
dead-man runs its steps up to 4.5 s, and meanwhile the main thread goes on into reach_service_mode and asks the
goggles over adb (find_goggles = getprop on the device; with goggles back in normal mode: the USB service-mode
switch). Expected after the fix: no device call after STOPPING. Fails on c412ce5 for that reason.

Run: GGL_WT=C:/dev/ggl-wt/t3-a pytest C:/dev/ggl-wt/review-21/test_t3a_d6_adversary.py
No device, no adb, no USB: every device module is a fake.
"""
import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(os.environ.get('GGL_WT', os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import deadman  # noqa: E402
import eyepiece_pc as real_ep  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402


class _EndOfTest(BaseException):
    pass


def test_reconnect_round_talks_to_goggles_after_deadman_fired(monkeypatch):
    deadman.STOPPING.clear()
    events = []

    class FakeAdb:
        def find_goggles(self):
            events.append(('find_goggles', deadman.STOPPING.is_set()))
            return True

    fake_profiles = types.SimpleNamespace(TwoGoggles=type('TwoGoggles', (Exception,), {}),
                                          lookup=lambda name: types.SimpleNamespace(name=name))
    monkeypatch.setitem(sys.modules, 'device_profiles', fake_profiles)
    monkeypatch.setitem(sys.modules, 'goggles_usb', types.SimpleNamespace())
    monkeypatch.setitem(sys.modules, 'winpnp', types.SimpleNamespace(list_goggles=lambda: []))
    monkeypatch.setitem(sys.modules, 'deadman', deadman)
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'set_phase', lambda phase: None, raising=False)

    def sleep(s):
        if s == 3:                       # the window is closed while the launcher waits to reconnect
            deadman.STOPPING.set()       # what Deadman.request sets first when a --web360 step is registered

    monkeypatch.setattr(sl.time, 'sleep', sleep)

    def park():                          # a fix that parks the launcher ends the test instead of os._exit
        if deadman.STOPPING.is_set():
            raise _EndOfTest()

    monkeypatch.setattr(deadman, 'park_if_stopping', park)
    monkeypatch.setattr(real_ep, 'park_if_stopping', park)
    runs = []

    def run(args, log=None):
        runs.append(1)
        if len(runs) > 1:
            raise _EndOfTest()           # not reached on the head (deploy ends it); a fix that parks ends earlier
        raise real_ep.GogglesLost('cable pulled')

    def deploy_fn(adb, log=None, warn=None, **k):
        events.append(('deploy', deadman.STOPPING.is_set()))
        if deadman.STOPPING.is_set():
            raise _EndOfTest()           # the real deploy parks here (gate of the fix); the test stops

    deploy = types.SimpleNamespace(deploy=deploy_fn, SESSION={},
                                   SelinuxWriteMismatch=type('SelinuxWriteMismatch', (Exception,), {}),
                                   TmpRefused=type('TmpRefused', (RuntimeError,), {}))
    ep = types.SimpleNamespace(run=run, GogglesLost=real_ep.GogglesLost, StreamError=real_ep.StreamError,
                               PictureStopped=real_ep.PictureStopped)
    args = types.SimpleNamespace(play360=None, latprobe=0, on_stats=deadman.stats_progress)
    try:
        with pytest.raises(_EndOfTest):
            sl.stream_rounds([], FakeAdb(), args, deploy, ep)
    finally:
        deadman.STOPPING.clear()
    after = [name for name, stopping in events if stopping and name != 'deploy']
    assert not after, ('after dead-man fired the reconnect round still asked the goggles: %s (all: %s)'
                       % (after, events))
