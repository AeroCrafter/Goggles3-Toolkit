"""u161-ux S2, fix round 2 (review 28 r2: B1 a shown Stop is never disabled by the guard, B2 monotonic
clock). The round-2 adversary's tests adapted to tests/. No goggles, no adb, no USB, no launcher: the real
gui/ui/shell.html in headless Edge over a fake window.pywebview.api (u161_fix2_fake_api.js, next to this file).
"""
import http.server
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

LANE = Path(__file__).resolve().parents[1]
UI = LANE / 'gui' / 'ui'
FAKE = Path(__file__).resolve().parent / 'u161_fix2_fake_api.js'
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'


@pytest.fixture(scope='module')
def shell():
    if not os.path.exists(EDGE):
        pytest.skip('Edge not on this PC')
    tmp = Path(tempfile.mkdtemp(prefix='ggl-adv-r2-'))
    ui = tmp / 'ui'
    shutil.copytree(UI, ui)
    shutil.copy(FAKE, ui / 'fake.js')
    src = (ui / 'shell.html').read_text(encoding='utf-8')
    assert '<script>\n(function(){' in src
    (ui / 'shell.html').write_text(src.replace('<script>\n(function(){', '<script src="fake.js"></script>\n<script>\n'
                                               '(function(){', 1), encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield tmp, srv.server_address[1]
    srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)


def run(server, scen, delay=0):
    tmp, port = server
    url = 'http://127.0.0.1:%d/shell.html?scen=%s&delay=%d' % (port, scen, delay)
    r = subprocess.run([EDGE, '--headless=new', '--disable-gpu', '--user-data-dir=' + str(tmp / ('edge-%s-%d' % (scen, delay))),
                        '--virtual-time-budget=12000', '--dump-dom', url],
                       capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    m = re.search(r'<pre id="adv-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-500:] + r.stderr[-500:]
    return json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&'))


def test_r2_control_a_stop_press_2_s_after_the_picture_stops(shell):
    """Control: the harness reaches a pressable Stop and a press 2 s after the picture came is a real Stop."""
    out = run(shell, 'pic_press', 2000)
    assert out['seen'][0] == 'before:stop:Stop:false', out
    assert out['calls'] == ['stop'], out


def test_r2_a_stop_pressed_just_after_the_picture_appears_is_a_stop(shell):
    """B1: waiting -> picture keeps the button a Stop, yet the guard disables it for 1.5 s; a press 300 ms after the
    picture appeared (the moment a person sees the wrong screen in the goggles) is dropped, with no message."""
    out = run(shell, 'pic_press', 300)
    assert out['seen'][0] == 'before:stop:Stop:false', out    # a pressable Stop before the change
    assert out['calls'] == ['stop'], out


def test_r2_a_flapping_link_never_leaves_the_bar_without_a_working_stop(shell):
    """B1: waiting <-> picture once a second (a flaky cable on the bridge: link ended / back on USB / confirmed). Each
    change restarts the 1.5 s guard, so 22 presses on Stop over 5.4 s while the session runs reach nothing."""
    out = run(shell, 'flap')
    assert all(s.split(':')[1] == 'stop' for s in out['seen']), out   # the button showed Stop the whole time
    assert 'stop' in out['calls'], out
    assert 'start' not in out['calls'], out


def test_r2_a_wall_clock_step_back_never_freezes_the_bar(shell):
    """B2: the guard is measured on Date.now (the wall clock) and re-rendered by one timer. The clock steps back 60 s
    within the 1.5 s (a time sync); the timer fires, Date.now() < guardUntil, nothing renders again: a press 2.5 s
    after the change (and for the next minute, until a state change) finds the bar's Stop disabled."""
    out = run(shell, 'clock')
    assert out['seen'][0] == 'before:stop:Stop:false', out
    assert out['calls'] == ['stop'], out
