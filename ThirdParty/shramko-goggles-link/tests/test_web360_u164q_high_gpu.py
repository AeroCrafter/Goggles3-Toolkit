"""u164-q Q1 (lead 33, 06.12): the program's own browser always starts on the high-performance GPU.

The laptop tester measured (Chrome 140, Optimus laptop): without a switch the page drew on ANGLE Intel UHD, with
`--force_high_performance_gpu` on ANGLE NVIDIA RTX 3070. Every launch of our browser carries it (web360, the
simulator page, headless or not); no setting, no LUID. No browser runs here: the process start is a spy."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_p = os.path.join(ROOT, 'eyepiece-pc')
if _p not in sys.path:
    sys.path.insert(0, _p)
from web360 import browser as wb  # noqa: E402

SWITCH = '--force_high_performance_gpu'     # the spelling the laptop tester measured (underscores)


class _Proc:
    pid = 0
    returncode = None

    def poll(self):
        return None


def _launch_args(monkeypatch, tmp_path, **kw):
    seen = []

    def popen(args, *a, **k):
        seen.append(list(args))
        return _Proc()
    monkeypatch.setattr(wb.subprocess, 'Popen', popen)
    monkeypatch.setattr(wb, 'end_left_behind', lambda *a, **k: 0)
    monkeypatch.setattr(wb.Browser, '_wait_port', lambda self, *a, **k: 1)
    wb.Browser.launch(str(tmp_path / 'web360-profile'), exe='chrome.exe', **kw)
    assert len(seen) == 1
    return seen[0]


@pytest.mark.parametrize('kw', [{}, {'headless': True}, {'extra_args': ['--start-fullscreen'], 'window_size': (800, 600)}],
                         ids=['window', 'headless', 'fullscreen'])
def test_every_launch_carries_the_high_performance_gpu_switch(monkeypatch, tmp_path, kw):
    args = _launch_args(monkeypatch, tmp_path, **kw)
    assert args.count(SWITCH) == 1, args
    assert args.index(SWITCH) < len(args) - 1       # a switch, before the start URL (the last argument)
    assert args[-1] == 'about:blank'


def test_no_adapter_luid_and_no_other_gpu_choice(monkeypatch, tmp_path):
    args = _launch_args(monkeypatch, tmp_path)
    assert not [a for a in args if a.startswith(('--use-adapter-luid', '--use-angle'))]
