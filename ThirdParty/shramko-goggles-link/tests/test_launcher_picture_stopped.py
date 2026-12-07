"""t3-d d0, request R-b1 of t3-b (#76): the launcher ends the stream on the sender's PictureStopped.

No "could not encode" line, no reconnect, no redeploy; main()'s finally (stop_once) does the checked stop.
Also R-b1 part 2 item 2: the stats-progress state is reset before EVERY eyepiece_pc.run of stream_rounds.
Fakes only: nothing is sent to goggles, no adb, the launcher is not started as a program."""
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc', ROOT / 'tests'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import deadman  # noqa: E402
import eyepiece_pc as real_ep  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
from test_launcher_131 import _plain_start, rig  # noqa: E402,F401 - rig is a fixture


def _rounds(monkeypatch, run, play360=None):
    """stream_rounds with a deploy that counts calls and a fake sender carrying the real exception classes."""
    calls, out = [], []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: out.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False: calls.append('reach_service_mode'))
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)
    monkeypatch.setitem(sys.modules, 'deadman', deadman)
    deploy = types.SimpleNamespace(deploy=lambda adb, log=None, warn=None, **k: calls.append('deploy'),
                                   SelinuxWriteMismatch=type('SelinuxWriteMismatch', (Exception,), {}),
                                   TmpRefused=type('TmpRefused', (RuntimeError,), {}))

    def counted(args, log=None):
        calls.append('run')
        return run(args, log)

    ep = types.SimpleNamespace(run=counted, GogglesLost=real_ep.GogglesLost, StreamError=real_ep.StreamError,
                               PictureStopped=real_ep.PictureStopped)
    args = types.SimpleNamespace(play360=play360, on_stats=deadman.stats_progress)
    return calls, out, (lambda: sl.stream_rounds([], 'adb-simulated', args, deploy, ep))


def _stopped(args, log=None):
    raise real_ep.PictureStopped(real_ep.PICTURE_STOPPED_TEXT)


@pytest.mark.parametrize('play360', [None, 'C:/videos/x360.mp4'])
def test_picture_stopped_ends_with_its_own_text_no_redeploy(monkeypatch, play360):
    calls, out, go = _rounds(monkeypatch, _stopped, play360)
    with pytest.raises(sl.Fatal) as e:
        go()
    assert str(e.value) == real_ep.PICTURE_STOPPED_TEXT
    assert 'could not encode' not in str(e.value) and '360 player stopped' not in str(e.value)
    assert calls.count('deploy') == 1 and calls.count('run') == 1
    assert not any('comes back by itself' in t for t in out)


def test_picture_stopped_ends_through_the_checked_stop(rig):  # noqa: F811
    """main(): the Fatal leaves stream_rounds, and main()'s finally runs stop_once -> deploy.stop_receiver."""
    import deploy_goggles3 as deploy
    stops = []
    rig.monkeypatch.setattr(deploy, 'stop_receiver', lambda adb, log=None, warn=None, **k: stops.append(adb))
    rig.monkeypatch.setitem(sys.modules, 'deadman', deadman)
    rig.monkeypatch.setattr(deadman, 'install', lambda *a, **k: None)
    runs = []

    def run(args, log=None):
        runs.append(1)
        deploy.SESSION['receiver_started'] = True        # what the real deploy leaves behind
        raise real_ep.PictureStopped(real_ep.PICTURE_STOPPED_TEXT)

    with pytest.raises(sl.Fatal) as e:
        _plain_start(rig, run)
    assert str(e.value) == real_ep.PICTURE_STOPPED_TEXT
    assert rig.calls.count('deploy') == 1 and len(runs) == 1
    assert len(stops) == 1


def test_every_run_starts_outside_retry(monkeypatch):
    """R-b1 part 2 item 2 (t3-b r3 R1): round 1 ends in RETRY by GogglesLost; round 2 must start clean."""
    seen = []
    deadman.reset_stats_progress()

    def run(args, log=None):
        if not seen:
            seen.append(None)
            args.on_stats('picture stopped: x')
            assert deadman.in_picture_retry()
            raise real_ep.GogglesLost('no frames')
        seen.append(deadman.in_picture_retry())

    calls, out, go = _rounds(monkeypatch, run)
    go()
    assert seen == [None, False]
    assert calls == ['reach_service_mode', 'deploy', 'run', 'reach_service_mode', 'deploy', 'run']
