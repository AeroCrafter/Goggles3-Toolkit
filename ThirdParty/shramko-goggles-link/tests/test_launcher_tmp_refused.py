"""t3-d d0, request R-c1 of t3-c (H8): the goggles refused the first upload into /data/local/tmp.

The launcher shows deploy.TMP_REFUSED_TEXT (uninstall: UNINSTALL_TMP_REFUSED_TEXT) with the summary, never retries
the round (no "goggles went away" loop, no second read set), and a stream start still ends through main()'s
stop_once. Fakes only: nothing is sent to goggles, no adb, the launcher is not started as a program."""
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc', ROOT / 'tests'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import deploy_goggles3 as real_deploy  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
from test_launcher_131 import FakeGuard, _plain_start, rig  # noqa: E402,F401 - rig is a fixture

SUMMARY = 'id uid=0(root); getenforce Enforcing; ls -ld /data/local/tmp drwxrwx--x shell shell'


def _refuse(*a, **k):
    raise real_deploy.TmpRefused(SUMMARY)


def _plain(text):
    assert SUMMARY in text
    assert 'run this program again' not in text and 'went away' not in text


def test_stream_setup_refusal_is_not_retried(monkeypatch):
    calls, out = [], []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: out.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False: calls.append('reach_service_mode'))
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)

    def deploy_call(adb, log=None, warn=None, **k):
        calls.append('deploy')
        _refuse()

    deploy = types.SimpleNamespace(deploy=deploy_call, SelinuxWriteMismatch=real_deploy.SelinuxWriteMismatch,
                                   TmpRefused=real_deploy.TmpRefused, TMP_REFUSED_TEXT=real_deploy.TMP_REFUSED_TEXT)
    adb = types.SimpleNamespace(find_goggles=lambda: calls.append('find_goggles') or False)   # as if gone
    ep = types.SimpleNamespace(run=lambda *a, **k: calls.append('run'))
    with pytest.raises(sl.Fatal) as e:
        sl.stream_rounds([], adb, object(), deploy, ep)
    assert str(e.value) == real_deploy.TMP_REFUSED_TEXT.format(summary=SUMMARY)
    _plain(str(e.value))
    assert calls == ['reach_service_mode', 'deploy']
    assert not any('went away' in t for t in out)


class _Session(dict):
    """deploy.SESSION that records which keys stop_once read."""

    def __init__(self, seen):
        super().__init__()
        self.seen = seen

    def get(self, key, default=None):
        self.seen.append(key)
        return super().get(key, default)


def test_stream_setup_refusal_ends_through_the_checked_stop(rig):  # noqa: F811
    seen, stops = [], []
    rig.monkeypatch.setattr(real_deploy, 'stop_receiver', lambda adb, log=None, warn=None, **k: stops.append(adb))

    def deploy_call(adb, log=None, warn=None, **k):
        rig.calls.append('deploy')
        real_deploy.SESSION = _Session(seen)      # restored by the rig's monkeypatch of SESSION
        _refuse()

    rig.answers.append(FakeGuard())
    rig.monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    rig.monkeypatch.setattr(real_deploy, 'deploy', deploy_call)
    rig.monkeypatch.setattr(real_deploy, 'SESSION', {})
    rig.monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py'])
    with pytest.raises(sl.Fatal) as e:
        sl.main()
    assert str(e.value) == real_deploy.TMP_REFUSED_TEXT.format(summary=SUMMARY)
    assert rig.calls.count('deploy') == 1
    assert 'receiver_started' in seen              # main()'s finally ran stop_once and read the session
    assert stops == []                             # nothing of ours runs: the checked stop sends nothing


def test_uninstall_refusal_has_its_own_text_and_no_retry(rig):  # noqa: F811
    tries = []

    def uninstall(adb, log=None):
        tries.append(adb)
        _refuse()

    rig.answers.append(FakeGuard())
    rig.monkeypatch.setattr(real_deploy, 'uninstall', uninstall)
    rig.monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py', '--uninstall'])
    with pytest.raises(sl.Fatal) as e:
        sl.main()
    assert str(e.value) == real_deploy.UNINSTALL_TMP_REFUSED_TEXT.format(summary=SUMMARY)
    _plain(str(e.value))
    assert len(tries) == 1
