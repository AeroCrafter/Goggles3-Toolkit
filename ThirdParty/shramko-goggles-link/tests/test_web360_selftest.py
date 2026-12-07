"""Stage 5 of web360: scripts/web360_selftest.py, its three outcomes on the LOCAL test page (no network), headless.

pass     the YouTube-like and the DeoVR-like page: player reached, adapter, measured turns within 0.1 degree,
         driver off 0, a delay measured; exit code 0; JSON written; no browser process left
fail     the same page with the driver broken on purpose (control: the pass case of the same page); and the DeoVR
         direct hook broken on purpose: the fallback with the plan's notice is a `fail` of the self-test (exit 1)
blocked  a page without a player, and a DeoVR-like page whose video never starts: exit code 0
         (control: the pass cases reach a player on the same server within the same deadline)
"""
import functools
import http.server
import importlib.util
import json
import os
import shutil
import tempfile
import threading

import pytest

from web360 import browser as wb
from web360 import sites

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('web360_selftest', os.path.join(ROOT, 'scripts', 'web360_selftest.py'))
st = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(st)

_FIX = os.path.join(ROOT, 'tests', 'web360_fixture')
_EXE = wb.find_browser()
REACH_S = 25.0


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture(scope='module')
def stand():
    if _EXE is None:
        pytest.skip('no Chrome or Edge found')
    root = 'U:/Temp/goggles-video/web360-tests' if os.path.isdir('U:/Temp') else tempfile.gettempdir()
    os.makedirs(root, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix='s5-', dir=root)
    site = os.path.join(tmp, 'site')
    shutil.copytree(_FIX, site)
    with open(os.path.join(site, 'empty.html'), 'w', encoding='utf-8') as fh:
        fh.write('<!doctype html><title>no player</title><p>nothing here</p>')
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(_Quiet, directory=site))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield tmp, 'http://127.0.0.1:%d/' % srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(tmp, ignore_errors=True)


def _run(stand, kind, page, **kw):
    tmp, base = stand
    out = os.path.join(tmp, 'r-%s-%s.json' % (kind, len(os.listdir(tmp))))
    lines = []
    code, res = st.run([(kind, base + page)], out, exe=_EXE, reach_s=kw.pop('reach_s', REACH_S), say=lines.append,
                       root=tmp, **kw)
    r = res['sites'][kind]
    with open(out, encoding='utf-8') as fh:
        assert json.load(fh)['sites'][kind]['status'] == r['status']
    assert len(lines) == 1 and lines[0].startswith('%s: %s' % (kind, r['status'])), lines
    assert r.get('left_processes', 0) == 0, r
    assert not [d for d in os.listdir(tmp) if d.startswith('st-')], 'temporary profile left behind'
    print('\n' + lines[0])
    return code, r


def test_pass_youtube_like_page(stand):
    code, r = _run(stand, 'youtube', 'index.html?mode=yt')
    assert code == 0 and r['status'] == 'pass', r
    assert r['adapter'] == 'youtube' and r['worst_err_deg'] <= st.TOL_DEG
    assert r['neg']['deg'] <= 0.001 and r['delay']['n'] > 0 and r['delay']['p95_ms'] > 0
    assert r['browser'] and r['fullscreen'] in (True, False)


def test_fail_youtube_like_page_with_the_driver_broken(stand):
    """NEG of the pass case: the very same page, the adapter's setter does nothing."""
    code, r = _run(stand, 'youtube', 'index.html?mode=yt', break_driver=True)
    assert code == 1 and r['status'] == 'fail', r
    assert 'did not change the picture' in r['reason'] and r['worst_err_deg'] >= 9.9, r


def test_pass_deovr_like_page_direct_hook(stand):
    code, r = _run(stand, 'deovr', 'index.html?mode=deovr')
    # u164-fix: the short cause first (a long dict is cut by pytest; CI 06.12 kept only "self-check: 5...")
    assert code == 0 and r['status'] == 'pass', (r.get('reason'), r.get('direct_hook'), r)
    assert r['adapter'] == 'deovr-direct' and r['direct_hook']['used'] and r['notice'] is None, r['direct_hook']
    assert [t['found'] for t in r['direct_hook']['tries']] == [True] and r['direct_hook']['tries'][0]['hits'], r
    assert r['quality'] == '3840p' and r['neg']['deg'] <= 0.001


def test_fail_deovr_hook_broken_gives_the_plans_fallback_notice(stand, monkeypatch):
    """Item 4: the hook broken on purpose (not found): the product takes the gyroscope path with the plan's notice;
    the self-test reports it as `fail` (a daily job must learn of a DeoVR change) and says which adapter."""
    monkeypatch.setattr(sites.DeoVRDirect, 'locate', lambda self, settle=0.4: False)
    code, r = _run(stand, 'deovr', 'index.html?mode=deovr')
    assert code == 1 and r['status'] == 'fail', r
    assert r['adapter'] == 'deovr-gyro (fallback)' and not r['direct_hook']['used']
    assert r['notice'] == sites.DEOVR_FALLBACK_NOTICE == 'DeoVR changed its player; head turns are slower until we update.'
    assert 'fallback notice as planned' in r['reason'] and r['worst_err_deg'] <= st.TOL_DEG, r


def test_blocked_page_without_player(stand):
    code, r = _run(stand, 'youtube', 'empty.html', reach_s=8.0)
    assert code == 0 and r['status'] == 'blocked', r
    assert r['reason'].startswith('no youtube 360 player in 8 s'), r


def test_blocked_deovr_video_never_starts(stand):
    """Like a site whose player never plays in a headless browser: blocked, not fail (the click is tried)."""
    code, r = _run(stand, 'deovr', 'index.html?mode=deovr&play=-1', reach_s=12.0)
    assert code == 0 and r['status'] == 'blocked', r
    assert 'clicked the player to start the video' in r['harness'], r


def test_no_browser_is_blocked_not_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(st.wb, 'find_browser', lambda: None)
    code, res = st.run([('youtube', 'http://127.0.0.1:9/')], str(tmp_path / 'r.json'), say=lambda s: None)
    assert code == 0 and res['sites']['youtube']['status'] == 'blocked'
    assert 'no Chrome or Edge' in res['sites']['youtube']['reason']


def test_driver_off_bound_from_the_measured_spread():
    """u164-fix F1b: the DeoVR driver-off bound covers the spread measured on the live site (12 headless runs
    2026-12-06: largest 0.1252 deg; earlier 0.0503 and 0.347) and a real turn of the driver still fails it (smallest
    measured 1 degree step: 0.975 deg). YouTube and unknown sites keep 0.05 (paused: 0 px)."""
    for seen in (0.0016, 0.0503, 0.0533, 0.1252, 0.347):
        assert st.neg_ok('deovr', seen), seen
    for driver_on in (0.975, 0.994, 5.0):
        assert not st.neg_ok('deovr', driver_on), driver_on
    assert st.neg_ok('youtube', 0.0) and not st.neg_ok('youtube', 0.06) and not st.neg_ok('other', 0.06)


def test_line_and_exit_code_rules(tmp_path, monkeypatch):
    seq = iter([{'site': 'youtube', 'status': 'blocked', 'reason': 'x'}, {'site': 'deovr', 'status': 'fail',
                                                                          'reason': 'y'}])
    monkeypatch.setattr(st, 'check_site', lambda *a, **k: next(seq))
    lines = []
    code, _ = st.run([('youtube', 'u'), ('deovr', 'v')], str(tmp_path / 'r.json'), exe='x', say=lines.append)
    assert code == 1 and lines[0] == 'youtube: blocked | x | ?' and lines[1].startswith('deovr: fail')
    seq = iter([{'site': 'youtube', 'status': 'blocked', 'reason': 'x'}])
    monkeypatch.setattr(st, 'check_site', lambda *a, **k: next(seq))
    assert st.run([('youtube', 'u')], str(tmp_path / 'r2.json'), exe='x', say=lines.append)[0] == 0
