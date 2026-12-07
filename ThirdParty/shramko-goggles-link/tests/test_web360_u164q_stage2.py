"""u164-q stage 2 (lead 33, 06.12): Q1d both spellings of the high-performance GPU switch; Q2b the slow-draw rule knows
the screen's refresh rate (a page cannot draw faster than its monitor). Fake refresh values, fake clock, no browser."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_p = os.path.join(ROOT, 'eyepiece-pc')
if _p not in sys.path:
    sys.path.insert(0, _p)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import eyepiece_pc as ep_pc  # noqa: E402
from gui import stream  # noqa: E402
from web360 import browser as wb  # noqa: E402
from web360 import session as ws  # noqa: E402

STEP = ws.POLL_S


class _Proc:
    pid = 0
    returncode = None

    def poll(self):
        return None


def test_q1d_both_spellings_in_every_launch(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(wb.subprocess, 'Popen', lambda args, *a, **k: seen.append(list(args)) or _Proc())
    monkeypatch.setattr(wb, 'end_left_behind', lambda *a, **k: 0)
    monkeypatch.setattr(wb.Browser, '_wait_port', lambda self, *a, **k: 1)
    for kw in ({}, {'headless': True}):
        wb.Browser.launch(str(tmp_path / 'p'), exe='chrome.exe', **kw)
    assert len(seen) == 2
    for args in seen:
        assert args.count('--force_high_performance_gpu') == 1 and args.count('--force-high-performance-gpu') == 1
        assert args[-1] == 'about:blank'


def _session(refresh, gpu=None):
    s = ws.Web360Session('deovr', {}, say=lambda line: None, refresh_hz=refresh)
    s.gpu_name = gpu
    return s


def _feed(s, hz, seconds):
    for i in range(int(round(seconds / STEP))):
        s._slow_check(1000.0 / hz, now=i * STEP)


def test_q2b_30hz_screen_drawing_30_is_the_refresh_line_not_the_slow_line():
    s = _session(lambda: 30)
    _feed(s, 30, 60)
    assert s.lines == [ws.SLOW_REFRESH_LINE % 30], s.lines


def test_q2b_unknown_refresh_keeps_45():
    for r in (None, lambda: None, lambda: 0, lambda: 1/0):
        s = _session(r)
        _feed(s, 30, 60)
        assert s.lines == [ws.SLOW_DRAW_LINE % (30, ws.SLOW_GPU_UNKNOWN)], (r, s.lines)
        s2 = _session(r)
        _feed(s2, 50, 60)
        assert s2.lines == []


def test_q2b_60hz_screen_below_45_is_slow_and_above_is_fine():
    s = _session(lambda: 60, 'Intel')
    _feed(s, 30, 60)
    assert s.lines == [ws.SLOW_DRAW_LINE % (30, 'Intel')]       # 0.75 x 60 = 45 = the old limit
    s = _session(lambda: 60)
    _feed(s, 50, 60)
    assert s.lines == []


def test_q2b_165hz_screen_limit_stays_45():
    s = _session(lambda: 165)
    _feed(s, 40, 60)
    assert len(s.lines) == 1 and 'pictures per second' in s.lines[0]
    s = _session(lambda: 165)
    _feed(s, 46, 60)
    assert s.lines == []


def test_q2b_low_refresh_screen_slow_below_three_quarters_is_still_slow():
    s = _session(lambda: 30)
    _feed(s, 15, 60)                 # 15 < 22.5: not the refresh, the page is slow
    assert len(s.lines) == 1 and 'pictures per second' in s.lines[0]


def test_q2b_59_94_counts_as_60_and_refresh_line_needs_below_50():
    s = _session(lambda: 59)
    assert s._refresh() == 60.0
    s = _session(lambda: 48)
    _feed(s, 47, 60)                 # 47 >= 45 and refresh 48: fine, no line at all
    assert s.lines == []
    s = _session(lambda: 48)
    _feed(s, 40, 60)                 # 40 >= 0.8 x 48 and < 45: the screen limits
    assert s.lines == [ws.SLOW_REFRESH_LINE % 48]


def test_q2b_window_notice_and_five_languages():
    class Rec:
        def __init__(self):
            self.events = []

        def _emit(self, name, payload):
            self.events.append((name, payload))
    rec = Rec()
    ev = stream.Events(rec, 'web360')
    line = ws.SLOW_REFRESH_LINE % 30
    ev.line(line)
    ev.line(ws.SLOW_DRAW_LINE % (20, 'X'))
    assert [p['id'] for _n, p in rec.events] == ['slow_refresh'] and rec.events[0][1]['n'] == 30
    page = open(os.path.join(ROOT, 'gui', 'ui', 'screens', 'video360.html'), encoding='utf-8').read()
    assert "ggl.t('video360.slow_draw_refresh'" in page and "'slow_refresh'" in page
    for lang in ('en', 'ru', 'uk', 'pl', 'tr'):
        t = json.load(open(os.path.join(ROOT, 'gui', 'ui', 'i18n', lang + '.json'), encoding='utf-8'))
        assert '{n}' in t['video360.slow_draw_refresh'], lang


def test_q2b_launcher_reads_the_refresh_of_the_captured_monitor_only(monkeypatch):
    class Cur:
        hz = 30

    class Backend:
        def current(self, name):
            assert name == r'\\.\DISPLAY1'
            return Cur()
    monkeypatch.setattr(ep_pc, '_display_backend', lambda: Backend())
    a = type('A', (), {'display': type('D', (), {'name': r'\\.\DISPLAY1'})()})()
    assert ep_pc.display_refresh_hz(a) == 30
    assert ep_pc.display_refresh_hz(type('A', (), {})()) is None
    monkeypatch.setattr(ep_pc, '_display_backend', lambda: None)
    assert ep_pc.display_refresh_hz(a) is None
