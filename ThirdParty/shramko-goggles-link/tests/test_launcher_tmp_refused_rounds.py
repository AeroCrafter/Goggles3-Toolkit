"""Adversary r1 of t3-d d0 (review 19). Fakes only: no goggles, no adb, the launcher is not started as a program.

Copied into the lane tests (d1.3 part 1). Original run line:
  C:/dev/ggl-wt/venv313/Scripts/python.exe -X utf8 -m pytest -q -p no:cacheprovider \
      C:/dev/ggl-wt/review-19/test_t3d_d0_adversary_r1.py --rootdir C:/dev/ggl-wt/t3-d

m1: a TmpRefused in a LATER round of the same run (round 1 installed the receiver, streamed, the cable dropped,
the redeploy's first upload is refused) prints TMP_REFUSED_TEXT, whose lines "This run installed nothing on the
goggles. It did not change SELinux or /vendor." are false then: round 1 of this same process wrote /vendor and SELinux.
RULE: a text says "this run installed / changed nothing" only when this process installed and changed nothing.
"""
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import deploy_goggles3 as real_deploy  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402


class _Lost(Exception):
    pass


class _Stream(Exception):
    pass


class _Stopped(_Stream):
    pass


def test_m1_refusal_in_a_later_round_does_not_claim_this_run_installed_nothing(monkeypatch):
    out, calls = [], []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: out.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False: None)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)

    def deploy_call(adb, log=None, warn=None, **k):
        calls.append('deploy')
        if len(calls) > 1:                      # round 2: the redeploy after the cable came back
            raise real_deploy.TmpRefused('S')

    def run(args, log=None):                    # round 1 streamed, then the connection ended
        raise _Lost('cable')

    deploy = types.SimpleNamespace(deploy=deploy_call, SelinuxWriteMismatch=real_deploy.SelinuxWriteMismatch,
                                   TmpRefused=real_deploy.TmpRefused, TMP_REFUSED_TEXT=real_deploy.TMP_REFUSED_TEXT)
    adb = types.SimpleNamespace(find_goggles=lambda: True)
    ep = types.SimpleNamespace(run=run, GogglesLost=_Lost, PictureStopped=_Stopped, StreamError=_Stream)
    with pytest.raises(sl.Fatal) as e:
        sl.stream_rounds([], adb, types.SimpleNamespace(), deploy, ep)
    assert calls == ['deploy', 'deploy']        # round 1 installed the receiver; round 2 was refused
    text = str(e.value)
    assert 'This run installed nothing' not in text, text
    assert 'It did not change SELinux or /vendor' not in text, text
