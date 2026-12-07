"""u164-q Q2 (lead 33, 06.12): ONE line, in the log and in the program window, when the 360 page keeps drawing slowly.

Rule (web360.session.SlowDraw, fake clock here): after the first SLOW_WARMUP_S of measuring, the page's draw rate stays
below SLOW_DRAW_HZ (an estimate, to be checked on the laptop) for SLOW_FOR_S while the stream sends -> one line per
session; no line when the rate is fine, before the warm-up, while the stream does not send. The window gets it as the
'notice' event (gui/stream.py) and the 360 screen words it in five languages. No browser, no goggles."""
import json
import os
import re
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_p = os.path.join(ROOT, 'eyepiece-pc')
if _p not in sys.path:
    sys.path.insert(0, _p)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import eyepiece_pc as ep_pc  # noqa: E402
from gui import stream  # noqa: E402
from web360 import session as ws  # noqa: E402

STEP = ws.POLL_S        # the control thread reads the page this often while tracking


def run(rates, sending=True, start=100.0):
    """Feed one reading per STEP; returns [(t from the start, result)] of every non-None result."""
    sd = ws.SlowDraw()
    out = []
    for i, hz in enumerate(rates):
        t = start + i * STEP
        r = sd.feed(t, hz, sending(i) if callable(sending) else sending)
        if r is not None:
            out.append((t - start, r))
    return out


def secs(s):
    return int(round(s / STEP))


def test_threshold_is_a_named_estimate():
    assert ws.SLOW_DRAW_HZ == 45.0 and ws.SLOW_WARMUP_S == 10.0 and ws.SLOW_FOR_S == 10.0
    src = open(ws.__file__, encoding='utf-8').read()
    assert re.search(r'SLOW_DRAW_HZ = 45\.0 .*estimate, to be checked on the laptop', src)


def test_slow_from_the_start_fires_once_after_warmup_plus_ten_seconds():
    out = run([30.0] * secs(60))
    assert out == [(ws.SLOW_WARMUP_S + ws.SLOW_FOR_S, 30.0)], out


def test_fine_rate_never_fires():
    assert run([60.0] * secs(120)) == []
    assert run([ws.SLOW_DRAW_HZ] * secs(120)) == []         # at the threshold is fine


def test_not_before_ten_seconds_of_low_rate():
    # fine for 30 s, then low: fires 10 s after the low run began, not earlier
    rates = [60.0] * secs(30) + [40.0] * secs(30)
    assert run(rates) == [(30.0 + ws.SLOW_FOR_S, 40.0)]
    # low for 9.5 s at a time with a fine reading between: never
    burst = ([40.0] * secs(9.5) + [60.0]) * 8
    assert run([60.0] * secs(10) + burst) == []


def test_warmup_readings_never_count():
    # low only inside the warm-up, then fine
    assert run([20.0] * secs(ws.SLOW_WARMUP_S) + [60.0] * secs(60)) == []


def test_no_line_while_the_stream_does_not_send():
    assert run([30.0] * secs(60), sending=False) == []
    # sending again: the run starts again from there
    out = run([30.0] * secs(60), sending=lambda i: i * STEP >= 30.0)
    assert out == [(30.0 + ws.SLOW_FOR_S, 30.0)], out


def test_a_gap_without_readings_starts_the_run_again():
    sd = ws.SlowDraw()
    t = 0.0
    while t < 18.0:                         # 8 s low after the warm-up
        assert sd.feed(t, 30.0) is None
        t += STEP
    t += ws.SLOW_GAP_S + 1.0                # not tracking for a while (advertisement, search)
    first = t
    while sd.feed(t, 30.0) is None:
        t += STEP
        assert t < 60
    assert t - first == ws.SLOW_WARMUP_S + ws.SLOW_FOR_S     # u164-q m1: the warm-up starts again after a gap


def test_no_reading_is_not_slow():
    assert run([None] * secs(60)) == [] and run([0.0] * secs(60)) == []


def _session(stats=None, gpu=None):
    s = ws.Web360Session('deovr', {}, say=lambda line: None, stream_stats=(lambda: stats) if stats is not None
                         else None)
    s.gpu_name = gpu
    return s


def _feed(s, fi_ms, seconds, start=0.0):
    for i in range(secs(seconds)):
        s._slow_check(fi_ms, now=start + i * STEP)


def test_session_says_the_line_once_with_rate_and_gpu():
    s = _session(gpu='Intel(R) UHD Graphics')
    _feed(s, 1000.0 / 30, 120)
    lines = [x for x in s.lines if 'pictures per second' in x]
    assert len(lines) == 1, s.lines
    assert lines[0] == ws.SLOW_DRAW_LINE % (30, 'Intel(R) UHD Graphics')
    assert 'plug in the charger' in lines[0] and 'High performance' in lines[0]


def test_session_unknown_gpu_and_fine_rate():
    s = _session()
    _feed(s, 1000.0 / 30, 60)
    assert [x for x in s.lines if "on this PC's graphics" in x]
    s2 = _session(gpu='NVIDIA GeForce RTX 4090')
    _feed(s2, 1000.0 / 60, 120)
    assert s2.lines == []


def test_session_paused_or_not_sending_stream_says_nothing():
    for stats in ({'paused': True, 'send_fps': 90.0}, {'paused': False, 'send_fps': 0.0}):
        s = _session(stats)
        _feed(s, 1000.0 / 30, 60)
        assert s.lines == [], stats
    s = _session({'paused': False, 'send_fps': 99.0})
    _feed(s, 1000.0 / 30, 60)
    assert len(s.lines) == 1


def test_the_link_gives_the_session_the_stream_stats(monkeypatch):
    got = {}

    class Fake:
        def __init__(self, target, pose, **kw):
            got.update(kw)

        def start(self):
            return True

        def stop(self, timeout=15.0):
            pass
    monkeypatch.setattr(ep_pc, 'WEB360_FACTORY', Fake)
    link = ep_pc.Web360Link(types.SimpleNamespace(web360='deovr'), log=lambda *_a: None)
    stats = {'send_fps': 100.0, 'paused': False}
    link.picture(stats)
    assert got['stream_stats']() is stats
    link.stop()


# ---- the window ----------------------------------------------------------------------------------------------------

class Rec:
    def __init__(self):
        self.events = []

    def _emit(self, name, payload):
        self.events.append((name, payload))


def test_window_gets_one_notice_per_session():
    rec = Rec()
    ev = stream.Events(rec, 'web360')
    line = ws.SLOW_DRAW_LINE % (31, 'Intel(R) UHD Graphics')
    ev.line(line)
    ev.line(line)
    notes = [p for n, p in rec.events if n == 'notice']
    assert notes == [{'kind': 'web360', 'id': 'slow_draw', 'n': 31, 'gpu': 'Intel(R) UHD Graphics',
                      'text': line[len('web360: '):]}], rec.events
    assert [n for n, _p in rec.events] == ['notice']        # no status, no dialog


def test_window_unknown_gpu_and_nothing_after_the_end():
    rec = Rec()
    ev = stream.Events(rec, 'web360')
    ev.line('12:00:01 ' + ws.SLOW_DRAW_LINE % (20, ws.SLOW_GPU_UNKNOWN))
    assert rec.events[-1][1]['gpu'] is None and rec.events[-1][1]['n'] == 20
    rec2 = Rec()
    ev2 = stream.Events(rec2, 'web360')
    ev2.close()
    ev2.line(ws.SLOW_DRAW_LINE % (20, 'X'))
    assert rec2.events == []


def test_window_and_session_agree():
    assert stream.SLOW_GPU_UNKNOWN == ws.SLOW_GPU_UNKNOWN
    m = stream.SLOW_DRAW.search(ws.SLOW_DRAW_LINE % (44, 'AMD Radeon(TM) Graphics, the one'))
    assert m and m.group(1) == '44'


def test_the_360_screen_shows_it_in_five_languages():
    page = open(os.path.join(ROOT, 'gui', 'ui', 'screens', 'video360.html'), encoding='utf-8').read()
    assert 'id="v-slowmsg"' in page and "ggl.on('notice'" in page
    assert "ggl.t('video360.slow_draw'" in page and "ggl.t('video360.slow_draw_nogpu'" in page
    for lang in ('en', 'ru', 'uk', 'pl', 'tr'):
        t = json.load(open(os.path.join(ROOT, 'gui', 'ui', 'i18n', lang + '.json'), encoding='utf-8'))
        assert '{n}' in t['video360.slow_draw'] and '{gpu}' in t['video360.slow_draw'], lang
        assert '{n}' in t['video360.slow_draw_nogpu'] and '{gpu}' not in t['video360.slow_draw_nogpu'], lang
        if lang != 'en':
            assert t['video360.slow_draw'] != t.get('video360.opening_the_file') and 'Chrome' in t['video360.slow_draw']
