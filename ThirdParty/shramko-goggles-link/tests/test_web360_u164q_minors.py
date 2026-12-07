"""u164-q stage 4 (review minors m1-m4): warm-up after a re-engage, a stale draw value, the _pull -> _slow_check wiring,
a software renderer named instead of devices[0]. Fake clock and fake CDP; no browser."""
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_p = os.path.join(ROOT, 'eyepiece-pc')
if _p not in sys.path:
    sys.path.insert(0, _p)
from web360 import browser as wb  # noqa: E402
from web360 import session as ws  # noqa: E402

STEP = ws.POLL_S


def _session():
    return ws.Web360Session('deovr', {}, say=lambda line: None)


def test_m1_warmup_starts_again_after_a_gap():
    sd = ws.SlowDraw()
    t = 100.0
    for _ in range(int(30 / STEP)):
        assert sd.feed(t, 60.0) is None
        t += STEP
    t += ws.SLOW_GAP_S + 1.0
    for _ in range(int(12 / STEP)):         # a slow load of the new document, shorter than warm-up + run
        assert sd.feed(t, 30.0) is None
        t += STEP


def test_m2_a_page_that_draws_nothing_gives_no_line():
    s = _session()
    for i in range(int(30 / STEP) * 3):
        s._slow_check(33.3, now=i * STEP, fresh=False)
    assert s.lines == []


def test_m3_pull_reaches_the_slow_check(monkeypatch):
    s = _session()
    s.cdp = types.SimpleNamespace(evaluate=lambda *a, **k: {'d': [], 'pg': [], 'fi': 33.3, 'now': 0})
    clock = [1000.0]
    monkeypatch.setattr(ws.time, 'perf_counter', lambda: clock[0])
    for _ in range(50):
        clock[0] += 0.5
        s._pull()
    assert len([x for x in s.lines if 'pictures per second' in x]) == 1, s.lines


def test_m3_pull_with_no_new_frames_is_no_reading(monkeypatch):
    s = _session()
    s.cdp = types.SimpleNamespace(evaluate=lambda *a, **k: {'d': [], 'pg': [], 'fi': 33.3, 'n': 0, 'now': 0})
    clock = [1000.0]
    monkeypatch.setattr(ws.time, 'perf_counter', lambda: clock[0])
    for _ in range(80):
        clock[0] += 0.5
        s._pull()
    assert [x for x in s.lines if 'pictures per second' in x] == []


def test_m4_software_renderer_is_not_named_as_the_first_device():
    intel = {'vendorId': 0x8086, 'deviceId': 0x9a60, 'deviceString': 'Intel(R) UHD Graphics', 'driverVendor': 'Intel',
             'driverVersion': '31.0'}
    info = {'gpu': {'devices': [intel], 'auxAttributes': {
        'glRenderer': 'ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)'}}}
    line, name = wb.gpu_summary(info)
    assert name is None and 'SwiftShader' in line, (line, name)
