"""Fix tests of review 20 part A (lane t3-a-web360): the DeoVR debugger never leaves the page paused (M1), the pose
predictor restarts on a device clock that goes back (M2), a browser start is abortable by stop and a browser left
by a killed program does not break the next start (m1, m2, p2). Browsers: the lane's headless fixture or a fake
browser (`web360_fixture/fake_browser.py`, a Python script behind a .cmd); no visible window, no goggles."""
import os
import shutil
import sys
import tempfile
import threading
import time

import pytest

from web360 import browser as wb
from web360 import predict, session, sites
from test_web360_sites import _open, stand  # noqa: F401  (the lane's headless fixture)

_FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web360_fixture', 'fake_browser.py')
_ROOT = 'U:/Temp/goggles-video/web360-tests'


# ---- M1 ----

def test_m1_pause_that_happens_anyway_is_resumed_and_said_once(stand):  # noqa: F811
    """Belt under setSkipAllPauses: with skipping switched off by hand, `debugger;` pauses the page; the adapter
    resumes it at once, counts it and says one line (not one per pause)."""
    c = _open(stand, 'deovr')
    lines = []
    a, notice, info = sites.open_adapter(c, say=lines.append)
    try:
        assert isinstance(a, sites.DeoVRDirect) and notice is None, info
        c.send('Debugger.setSkipAllPauses', {'skip': False})
        c.evaluate("window.__advRaf=0;(function f(){window.__advRaf++;requestAnimationFrame(f)})();1")
        for _ in range(2):
            c.evaluate("setTimeout(()=>{debugger;},0);1")
            time.sleep(0.3)
        r0 = c.evaluate('window.__advRaf', timeout=3.0)
        time.sleep(0.5)
        r1 = c.evaluate('window.__advRaf', timeout=3.0)
        assert r1 - r0 >= 5, (r0, r1)
        assert a.pauses == 2, a.pauses
        assert len([ln for ln in lines if 'paused in its debugger' in ln]) == 1, lines
    finally:
        a.close()
    assert a._on_pause not in c.listeners       # nothing of ours stays on the connection after close


# ---- M2 ----

def _turn(p, t0, n, yaw0=0.0, rate=100.0):
    return [p.pose(yaw0 + rate * i * 0.01, 0.0, 0.0, t0 + i * 10_000, age_ms=1.0) for i in range(n)]


def test_m2_clock_back_first_poses_go_raw_then_prediction_resumes():
    p = predict.Predict(60.0, say=lambda s: None)
    _turn(p, 50_000_000, 10)
    out = _turn(p, 1_000_000, 10, yaw0=30.0)          # goggles restarted mid-turn, still turning
    for i in range(predict.SPEED_N - 1):
        assert out[i][0] == pytest.approx(30.0 + i * 1.0, abs=1e-9)   # raw: lead exactly zero
    assert out[-1][0] > 30.0 + 9 * 1.0 + 1.0          # a fresh window of the new run: ahead again
    assert p.resets == 1


def test_m2_gap_longer_than_window_and_duplicates():
    p = predict.Predict(60.0, say=lambda s: None)
    _turn(p, 1_000_000, 10)
    y, _, _ = p.pose(50.0, 0.0, 0.0, 1_000_000 + 9 * 10_000 + 500_000, age_ms=1.0)   # 0.5 s hole
    assert y == 50.0
    p2 = predict.Predict(60.0, say=lambda s: None)
    out = _turn(p2, 1_000_000, 10)
    again = p2.pose(9.0, 0.0, 0.0, 1_000_000 + 9 * 10_000, age_ms=1.0)   # same time again: not a reset
    assert p2.resets == 0 and again[0] == pytest.approx(out[-1][0], abs=1e-6)


# ---- m1, m2, p2: the fake browser ----

@pytest.fixture
def fake(tmp_path):
    if os.name != 'nt':
        pytest.skip('the fake browser wrapper is a .cmd (Windows)')
    root = _ROOT if os.path.isdir('U:/Temp') else tempfile.gettempdir()
    os.makedirs(root, exist_ok=True)
    d = tempfile.mkdtemp(prefix='fb-', dir=root)
    cmd = os.path.join(d, 'fakebrowser.cmd')
    with open(cmd, 'w', encoding='ascii') as f:
        f.write('@"%s" -X utf8 "%s" %%*\r\n' % (sys.executable, _FAKE))
    prof = os.path.join(d, 'web360-profile')
    yield cmd, prof
    for pid in wb.process_ids_with_profile(prof):
        wb.Browser._kill_tree(pid)
    shutil.rmtree(d, ignore_errors=True)


def _gone(prof, wait=5.0):
    end = time.monotonic() + wait
    while time.monotonic() < end and wb.process_ids_with_profile(prof):
        time.sleep(0.2)
    return wb.process_ids_with_profile(prof) == []


def test_m1_stop_during_launch_leaves_no_browser(fake, monkeypatch):
    cmd, prof = fake
    monkeypatch.setenv('FAKE_BROWSER_MODE', 'slow')     # never opens its port (a slow first start)
    s = session.Web360Session('deovr', {}, say=lambda s: None, headless=True, profile_dir=prof, exe=cmd)
    assert s.start()
    end = time.monotonic() + 20
    while time.monotonic() < end and not wb.process_ids_with_profile(prof):
        time.sleep(0.2)
    assert wb.process_ids_with_profile(prof), 'fake browser did not start'
    t0 = time.monotonic()
    s.stop()
    took = time.monotonic() - t0
    assert not s._thread.is_alive()
    assert _gone(prof, 0.5), 'a browser of ours outlived stop()'
    assert took < 14.0, took


def test_m2_left_behind_browser_does_not_break_next_start(fake, monkeypatch):
    cmd, prof = fake
    monkeypatch.setenv('FAKE_BROWSER_MODE', 'normal')
    b1 = wb.Browser.launch(prof, headless=True, exe=cmd)
    b1.closed = True                                    # the program was killed: nobody closes it
    assert wb.process_ids_with_profile(prof)
    b2 = wb.Browser.launch(prof, headless=True, exe=cmd)  # on 4aa553b: "browser exited at start (code 0)"
    try:
        assert b2.port and b2.proc.poll() is None
        assert b1.proc.poll() is not None                # the old one of ours was ended first
    finally:
        b2.close(timeout=2.0)
    assert _gone(prof)


def test_m3_dead_or_reset_connection_is_a_cdperror_at_once():
    from web360 import cdp_ws
    c = object.__new__(cdp_ws.CDP)
    c._id, c._id_lock, c._pending, c.dead = 0, threading.Lock(), {}, True
    c.ws = None
    t0 = time.monotonic()
    with pytest.raises(cdp_ws.CDPError):
        c.send('Runtime.evaluate', timeout=5.0)      # dead reader: no 5 s wait
    assert time.monotonic() - t0 < 0.5

    class _Reset:
        def send_text(self, s):
            raise cdp_ws.ConnectionClosed('reset')
    c.dead, c.ws = False, _Reset()
    with pytest.raises(cdp_ws.CDPError):
        c.send('Runtime.evaluate', timeout=5.0)
    assert c._pending == {}


def test_m4_horizon_line_marks_constants_as_estimates():
    h, parts = predict.auto_horizon(12.0, [], 0.0)
    line = predict.horizon_line(h, parts)
    assert 'chain 12.0' in line and '#1 ~5.0 est' in line and '#12 ~10.0 est' in line, line


def test_p1_machine_wide_browser_before_a_per_user_chrome(tmp_path, monkeypatch):
    if os.name != 'nt':
        pytest.skip('Windows paths')
    pf, local = tmp_path / 'pf', tmp_path / 'local'
    edge = pf / 'Microsoft' / 'Edge' / 'Application' / 'msedge.exe'
    user = local / 'Google' / 'Chrome' / 'Application' / 'chrome.exe'
    for f in (edge, user):
        f.parent.mkdir(parents=True)
        f.write_bytes(b'')
    monkeypatch.setenv('PROGRAMFILES', str(pf))
    monkeypatch.setenv('PROGRAMFILES(X86)', str(tmp_path / 'none'))
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    assert wb.find_browser() == str(edge)
    edge.unlink()
    assert wb.find_browser() == str(user)            # the only one left


def test_p3_key_queue_is_bounded():
    s = session.Web360Session('deovr', {}, say=lambda s: None)
    for _ in range(1000):
        s._on_event({'method': 'Runtime.bindingCalled', 'params': {'name': '__gglKey', 'payload': 'fullscreen'}})
    assert 1 <= len(s._keys) <= 8, len(s._keys)


def test_p2_only_our_exact_profile_argument_matches():
    p = r'C:\Users\x\AppData\Local\ShramkoGogglesLink\web360-profile'
    if os.name != 'nt':     # t3-ci: the matcher compares with os.path.abspath(p); a Windows path is not absolute here
        p = '/home/x/.local/share/ShramkoGogglesLink/web360-profile'
    m = wb.cmdline_has_profile
    assert m('"chrome.exe" --user-data-dir=%s --no-first-run' % p, p)
    assert m('"chrome.exe" "--user-data-dir=%s" x' % p, p)
    assert m('chrome.exe --user-data-dir=%s' % p, p)
    assert m('chrome.exe --user-data-dir=%s' % p.upper(), p) == (os.name == 'nt')
    assert not m('chrome.exe --user-data-dir=%s-old' % p, p)
    assert not m('notepad.exe %s\\Default\\Preferences' % p, p)
    assert not m('robocopy %s D:\\backup' % p, p)
    assert not m('', p) and not m(None, p)
