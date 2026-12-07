"""Tester browser switches (lead 33, 06.12): SHRAMKO_BROWSER_SWITCHES adds only the allowed vsync switches.

The laptop tester measured DeoVR 8K HEVC decoded on the RTX but shown 49.9 of 60 per second, unevenly, in plain Chrome
too (Chrome's output to a screen on the Intel GPU); `--disable-gpu-vsync --disable-frame-rate-limit` gave 59.9/s.
Before it is a default, testers turn it on by an environment variable; nothing else can reach the browser's command
line that way. No browser runs here: the process start is a spy."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_p = os.path.join(ROOT, 'eyepiece-pc')
if _p not in sys.path:
    sys.path.insert(0, _p)
from web360 import browser as wb  # noqa: E402

VSYNC, LIMIT = '--disable-gpu-vsync', '--disable-frame-rate-limit'


class _Proc:
    pid = 0
    returncode = None

    def poll(self):
        return None


def _launch(monkeypatch, tmp_path, env=None):
    seen = []

    def popen(args, *a, **k):
        seen.append(list(args))
        return _Proc()
    if env is None:
        monkeypatch.delenv(wb.TESTER_SWITCHES_ENV, raising=False)
    else:
        monkeypatch.setenv(wb.TESTER_SWITCHES_ENV, env)
    monkeypatch.setattr(wb.subprocess, 'Popen', popen)
    monkeypatch.setattr(wb, 'end_left_behind', lambda *a, **k: 0)
    monkeypatch.setattr(wb.Browser, '_wait_port', lambda self, *a, **k: 1)
    b = wb.Browser.launch(str(tmp_path / 'web360-profile'), exe='chrome.exe')
    return seen[0], b


def test_default_adds_nothing(monkeypatch, tmp_path):
    args, b = _launch(monkeypatch, tmp_path)
    assert VSYNC not in args and LIMIT not in args
    assert b.tester_switches == [] and b.tester_ignored == []


@pytest.mark.parametrize('env,want', [
    (VSYNC, [VSYNC]),
    (LIMIT, [LIMIT]),
    ('%s %s' % (VSYNC, LIMIT), [VSYNC, LIMIT]),
    ('%s,%s' % (LIMIT, VSYNC), [VSYNC, LIMIT]),
    ('%s %s' % (VSYNC, VSYNC), [VSYNC]),
])
def test_allowed_switches_reach_the_browser_before_the_url(monkeypatch, tmp_path, env, want):
    args, b = _launch(monkeypatch, tmp_path, env)
    assert [a for a in args if a in (VSYNC, LIMIT)] == want
    assert args[-1] == 'about:blank'
    assert b.tester_switches == want


@pytest.mark.parametrize('bad', ['--remote-debugging-address=0.0.0.0', '--user-data-dir=C:/x', '--load-extension=C:/e',
                                 'about:evil', '--disable-web-security'])
def test_anything_else_is_ignored_and_named(monkeypatch, tmp_path, bad):
    args, b = _launch(monkeypatch, tmp_path, '%s %s' % (bad, VSYNC))
    assert bad not in args
    assert VSYNC in args
    assert b.tester_ignored == [bad]


def test_parser_without_launch():
    assert wb.tester_switches({}) == ([], [])
    assert wb.tester_switches({wb.TESTER_SWITCHES_ENV: ' ,, '}) == ([], [])
    assert wb.tester_switches({wb.TESTER_SWITCHES_ENV: '--disable-frame-rate-limit x'}) == ([LIMIT], ['x'])
