"""Stage 5 of web360, items 3 and 4, on the LOCAL test page in a headless browser (temporary profile).

3. The delay notice (plan t3-a-web360-lat.md section 6, `session.HONEST_LINE`) is said once per session: not again
   when the page reloads and the player is found a second time.
4. The DeoVR direct hook broken on purpose: the session takes the gyroscope path and says the plan's fallback notice
   (`sites.DEOVR_FALLBACK_NOTICE`) once.
"""
import functools
import http.server
import os
import shutil
import tempfile
import threading
import time

import pytest

from web360 import browser as wb
from web360 import cdp_ws, session, sites

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_FIX = os.path.join(ROOT, 'tests', 'web360_fixture')
_EXE = wb.find_browser()
TRACK = 'head tracking on ('


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture(scope='module')
def stand():
    if _EXE is None:
        pytest.skip('no Chrome or Edge found')
    root = 'U:/Temp/goggles-video/web360-tests' if os.path.isdir('U:/Temp') else tempfile.gettempdir()
    os.makedirs(root, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix='s5n-', dir=root)
    site = os.path.join(tmp, 'site')
    shutil.copytree(_FIX, site)
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(_Quiet, directory=site))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield tmp, 'http://127.0.0.1:%d/index.html' % srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(tmp, ignore_errors=True)


def _wait(cond, sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def _session(tmp, url, name, lines):
    return session.Web360Session(url, lambda: (0.0, 0.0, 0.0), say=lines.append, headless=True, exe=_EXE,
                                 profile_dir=os.path.join(tmp, name), window_size=(1280, 720))


def test_delay_notice_once_per_session_not_per_reload(stand):
    tmp, url = stand
    lines = []
    s = _session(tmp, url + '?mode=yt', 'p-honest', lines)
    c = None
    try:
        assert s.start()
        assert _wait(lambda: sum(TRACK in x for x in lines) >= 1, 40), lines
        assert _wait(lambda: session.HONEST_LINE in lines, 5), lines
        first = [i for i, x in enumerate(lines) if TRACK in x][0]
        assert lines.index(session.HONEST_LINE) == first + 1, lines[first:first + 3]
        c = cdp_ws.connect_page(s.browser.port)
        for n in (2, 3):                         # the page reloads: search again, the player is found again
            c.send('Page.reload', {'ignoreCache': True})
            assert _wait(lambda: sum(TRACK in x for x in lines) >= n, 40), lines
        time.sleep(1.0)
        assert lines.count(session.HONEST_LINE) == 1, lines
        # the plan's text, and what the user gets besides it: P switches the prediction (keys line), predict line
        assert session.HONEST_LINE.startswith('web360: the picture follows your head with a noticeable delay')
        assert 'P raw pose / ahead' in session.KEYS_LINE and any(x.startswith('web360 predict:') for x in lines)
    finally:
        if c:
            c.close()
        s.stop()
    assert not s.browser.pids()


def test_deovr_hook_broken_session_says_the_plans_fallback_notice(stand, monkeypatch):
    tmp, url = stand
    monkeypatch.setattr(sites.DeoVRDirect, 'locate', lambda self, settle=0.4: False)     # broken on purpose
    lines = []
    s = _session(tmp, url + '?mode=deovr', 'p-fallback', lines)
    try:
        assert s.start()
        assert _wait(lambda: s.state == 'track' and s.site == 'deovr', 40), lines
        assert isinstance(s.adapter, sites.DeoVRGyro), lines
        want = 'web360: ' + sites.DEOVR_FALLBACK_NOTICE
        assert want == 'web360: DeoVR changed its player; head turns are slower until we update.'
        assert lines.count(want) == 1, lines
        assert any('direct hook NOT used' in x and 'gyroscope path' in x for x in lines), lines
    finally:
        s.stop()
    assert not s.browser.pids()
