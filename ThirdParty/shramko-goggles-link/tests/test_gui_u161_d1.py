"""u161-d1: the report note names the screen the report was opened from, on every open (G8 of bd2a535, D1).
The real gui/ui/shell.html + report screen in headless Edge over a fake window.pywebview.api (u161_d1_fake_api.js)."""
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
FAKE = Path(__file__).resolve().parent / 'u161_d1_fake_api.js'
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'


@pytest.fixture(scope='module')
def shell():
    if not os.path.exists(EDGE):
        pytest.skip('Edge not on this PC')
    tmp = Path(tempfile.mkdtemp(prefix='ggl-d1-'))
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


def run(server, scen):
    tmp, port = server
    url = 'http://127.0.0.1:%d/shell.html?scen=%s' % (port, scen)
    r = subprocess.run([EDGE, '--headless=new', '--disable-gpu', '--user-data-dir=' + str(tmp / ('edge-' + scen)),
                        '--virtual-time-budget=15000', '--dump-dom', url],
                       capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    m = re.search(r'<pre id="adv-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-500:] + r.stderr[-500:]
    return json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&'))


def test_after_a_sent_report_the_next_open_names_its_own_screen(shell):
    out = run(shell, 'sent')
    first, _stage, second = out['seen']
    assert first.startswith('On the ') and second.startswith('On the '), out
    assert first != second and first.split(' screen.')[0] != second.split(' screen.')[0], out
    assert out['notes'][-1] == 'Problem: ' + second, out      # the text shown is the text sent


def test_the_persons_own_words_are_kept_when_the_screen_changes(shell):
    out = run(shell, 'own')
    first, second = out['seen']
    assert first.split(' screen.')[0] != second.split(' screen.')[0], out
    assert second.endswith(' My own words.') and second.count('My own words.') == 1, out
    assert second.startswith('On the '), out
    assert out['notes'][-1] == 'Problem: ' + second, out


def test_a_rewritten_note_is_kept_as_it_is(shell):
    out = run(shell, 'rewrite')
    assert out['seen'][-1] == 'Totally my text', out
