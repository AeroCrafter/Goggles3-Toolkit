"""Stage 2 of web360: site adapters (sites.py) and the image-shift self-check (proof.py).

Always run (no network): pure-Python PNG / FFT / phase correlation, conventions, the DeoVR hook locator on the
real deovr.com statement shape, and a LOCAL test page (tests/web360_fixture, served from a temporary folder on
127.0.0.1) with a WebGL equirect sphere in a headless browser of ours: 1-10 degree steps measured within 0.1 degree,
negative controls 0 px, short drift. The browser uses only a temporary profile under U:/Temp/goggles-video/web360-tests/
and is closed by the fixture.

Opt-in:  GGL_WEB360_LONG=1  drift after 120 s on the local page (< 0.05 degree).
         GGL_WEB360_LIVE=1  live youtube.com and deovr.com (network): the check stage 5 turns into
                            scripts/web360_selftest.py; writes web360-tests/live-<time>.json. The harness (not the
                            product) answers the YouTube consent dialog with "Reject all" and pauses the video so that
                            the picture holds still; it never skips ads and never signs in.
"""
import functools
import http.server
import json
import math
import os
import random
import shutil
import struct
import tempfile
import threading
import time
import zlib

import pytest

from web360 import browser as wb
from web360 import proof, sites

_FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web360_fixture')
_TEST_ROOT = 'U:/Temp/goggles-video/web360-tests'
_EXE = wb.find_browser()
needs_browser = pytest.mark.skipif(_EXE is None, reason='no Chrome or Edge found')
VIEW = (960, 720)
STEPS = (1, 2, 5, 10, -5, -10)
TOL_DEG = 0.1


def _root():
    root = _TEST_ROOT if os.path.isdir('U:/Temp') else tempfile.gettempdir()
    os.makedirs(root, exist_ok=True)
    return root


# ---- pure Python parts ----

def _png(rows_rgb, w):
    """Encoder for the test: RGB, filter types 0..4 in turn, so the decoder meets every filter."""
    raw, prev = bytearray(), bytearray(w * 3)
    for i, row in enumerate(rows_rgb):
        ft = i % 5
        out = bytearray([ft])
        for x in range(len(row)):
            a = row[x - 3] if x >= 3 else 0
            b = prev[x]
            c = prev[x - 3] if x >= 3 else 0
            if ft == 0:
                pred = 0
            elif ft == 1:
                pred = a
            elif ft == 2:
                pred = b
            elif ft == 3:
                pred = (a + b) >> 1
            else:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
            out.append((row[x] - pred) & 255)
        raw += out
        prev = row

    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, len(rows_rgb), 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(bytes(raw))) + chunk(b'IEND', b''))


def test_png_decoder_every_filter_and_luma():
    rnd = random.Random(7)
    w, h = 13, 11
    rows = [bytearray(rnd.randrange(256) for _ in range(w * 3)) for _ in range(h)]
    dw, dh, gray = proof.png_decode(_png(rows, w))
    assert (dw, dh) == (w, h)
    for r, g in zip(rows, gray):
        assert list(g) == [(299 * r[k] + 587 * r[k + 1] + 114 * r[k + 2]) // 1000 for k in range(0, w * 3, 3)]
    assert proof.profile(gray, 'y')[0] == pytest.approx(sum(gray[0]) / w)
    assert proof.profile(gray, 'x')[0] == pytest.approx(sum(r[0] for r in gray) / h)


def test_fft_roundtrip_and_known_spectrum():
    x = [complex(math.sin(i * 0.7), math.cos(i * 0.3)) for i in range(64)]
    back = proof.fft(proof.fft(x), inverse=True)
    assert max(abs(a - b) for a, b in zip(x, back)) < 1e-9
    spec = proof.fft([math.cos(2 * math.pi * 5 * i / 32) for i in range(32)])
    assert abs(spec[5]) == pytest.approx(16) and abs(spec[3]) < 1e-9


def _scene(n, s):
    """A band profile of a smooth random scene seen shifted by s samples (b(x) = a(x - s))."""
    rnd = random.Random(3)
    waves = [(rnd.uniform(0.01, 0.4), rnd.uniform(0, 6.3), rnd.uniform(0.2, 1)) for _ in range(40)]
    return [sum(a * math.sin(k * (x - s) + ph) for k, ph, a in waves) for x in range(n)]


@pytest.mark.parametrize('s', [0.0, 0.37, -1.6, 13.25, -87.5, 209.4])
def test_shift_1d_subpixel_and_large(s):
    got = proof.shift_1d(_scene(720, 0.0), _scene(720, s))
    assert abs(got - s) < 0.1, got


def test_angles_and_focal_length():
    f = proof.focal_px(960, 44.0)
    assert proof.px_to_deg(f * math.tan(math.radians(7)), f) == pytest.approx(7)
    assert proof.hfov_from_vfov(30, 1600, 900) == pytest.approx(50.94, abs=0.01)


def test_pose_map_convention_and_recentre():
    pm = sites.PoseMap()
    assert pm.site(10, 5, 2) == (-10.0, 5.0, 2.0)       # head right -> site yaw -, head up -> site pitch +
    pm.recentre(170)
    assert pm.site(-170, 0, 0)[0] == pytest.approx(-20)  # wraps across +-180
    assert pm.site(0, 120, 0)[1] == 90.0


# the statement as served by deovr.com on 2026-12-03 (sharedCanvas-DMOAveuC.js, offset 324228)
REAL_DEOVR = ('Pp=()=>{kp?(Mf(kp,Ep),Ot(wf,Cf),Ot(J.object.quaternion,wf)):(Mf(kp,Tp),Lf()),(()=>{let e=-J.object.'
              'matrixWorld[8],t=-J.object.matrixWorld[10];ft(t)<1e-5&&(e=J.object.matrixWorld[4]),Of=dt(t,e)+ct/2})()},Fp')


def test_deovr_hook_found_by_shape_real_and_renamed():
    off, cond = sites.find_deovr_hook(REAL_DEOVR)
    assert REAL_DEOVR[off:].startswith('(()=>{let e=-J.object.matrixWorld[8]')
    # the condition proven in the recon (error <= 0.064 deg, drift 0), plus the run counter of the self-check log
    assert cond == '(window.__gglHits=(window.__gglHits|0)+1,window.__gglTp&&(Mf(!1,window.__gglTp),Ot(wf,Cf),Ot(J.object.quaternion,wf)),false)'
    with open(os.path.join(_FIX, 'sharedCanvas-fixture.js'), encoding='utf-8') as fh:
        renamed = fh.read()
    off2, cond2 = sites.find_deovr_hook(renamed)
    assert cond2 == '(window.__gglHits=(window.__gglHits|0)+1,window.__gglTp&&(Mb(!1,window.__gglTp),Ob(Wb,Cb),Ob(Jx.object.quaternion,Wb)),false)'
    assert sites.find_deovr_hook(REAL_DEOVR.replace('Lf()),', 'Lf());')) is None      # shape changed
    assert sites.find_deovr_hook(REAL_DEOVR + ';' + REAL_DEOVR) is None                # ambiguous


# ---- local test page in our headless browser ----

class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture(scope='module')
def stand():
    if _EXE is None:
        pytest.skip('no Chrome or Edge found')
    tmp = tempfile.mkdtemp(prefix='s2-', dir=_root())
    site = os.path.join(tmp, 'site')
    shutil.copytree(_FIX, site)
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(_Quiet, directory=site))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    b = wb.Browser.launch(os.path.join(tmp, 'profile'), headless=True, window_size=VIEW)
    c = None
    try:
        c = b.connect_page()
        c.send('Page.enable')
        c.send('Runtime.enable')
        c.send('Emulation.setDeviceMetricsOverride', {'width': VIEW[0], 'height': VIEW[1], 'deviceScaleFactor': 1,
                                                      'mobile': False})
        yield c, 'http://127.0.0.1:%d/index.html' % srv.server_address[1]
    finally:
        if c:
            c.close()
        b.close()
        srv.shutdown()
        srv.server_close()
        assert not b.pids()
        shutil.rmtree(tmp, ignore_errors=True)


def _open(stand, mode):
    c, url = stand
    c.send('Page.navigate', {'url': url + '?mode=' + mode})
    end = time.monotonic() + 15
    while time.monotonic() < end:
        try:
            if c.evaluate("document.readyState==='complete'&&!!document.querySelector('canvas')&&"
                          "document.querySelector('canvas').width>0"):
                break
        except Exception:
            pass
        time.sleep(0.1)
    proof.wait_frames(c, 5)
    return c


def _steps(c, adapter, grabber, hfov, settle, steps=STEPS):
    rows = [proof.measure_step(c, adapter.set, grabber, hfov, ax, d, settle) for ax in ('yaw', 'pitch') for d in steps]
    worst = max(abs(r['err_deg']) for r in rows)
    print('\n%s hfov %.3f worst error %.4f deg' % (adapter.name, hfov, worst))
    assert worst <= TOL_DEG, [(r['axis'], r['cmd'], r['px'], r['err_deg']) for r in rows]
    return worst


def _drift(c, adapter, grabber, hfov, sec, settle):
    proof.hold(c, adapter.set, (0, 0, 0), settle)
    a = grabber.grab()
    t0 = time.monotonic()
    n = 0
    while time.monotonic() - t0 < sec:
        t = time.monotonic() - t0
        adapter.set(30 * math.sin(2 * math.pi * t / 7) + 10 * math.sin(2 * math.pi * t / 2.3),
                    15 * math.sin(2 * math.pi * t / 5.3), 3 * math.sin(2 * math.pi * t / 3.1))
        n += 1
        time.sleep(0.01)
    proof.hold(c, adapter.set, (0, 0, 0), settle)
    dx, dy = proof.Grabber.shift(a, grabber.grab())
    err = proof.px_to_deg(math.hypot(dx, dy), grabber.focal(hfov))
    print('%s drift after %.0f s, %d poses: %.4f deg' % (adapter.name, sec, n, err))
    assert err < 0.05


def _drift_sec():
    return 120.0 if os.environ.get('GGL_WEB360_LONG') == '1' else 3.0


@needs_browser
def test_youtube_adapter_on_local_page(stand):
    c = _open(stand, 'yt')
    a, notice, info = sites.open_adapter(c)
    assert isinstance(a, sites.YouTube) and notice is None and info['site'] == 'youtube'
    g = proof.Grabber(c, proof.canvas_rect(c))
    proof.hold(c, a.set, (0, 0, 0))
    neg = proof.negative_control(c, g)
    assert abs(neg['dx']) < 0.01 and abs(neg['dy']) < 0.01, neg
    _steps(c, a, g, a.hfov(), 0.03)
    a.set(370.0, -12.5, 3.0)
    proof.wait_frames(c, 3)
    rb = a.read()
    assert (rb['yaw'], rb['pitch'], rb['roll'], rb['fov']) == (pytest.approx(10.0), -12.5, 3.0, 44.0)
    _drift(c, a, g, a.hfov(), _drift_sec(), 0.1)


@needs_browser
def test_deovr_direct_hook_on_local_page(stand):
    c = _open(stand, 'deovr')
    rect = proof.canvas_rect(c)
    g = proof.Grabber(c, rect)
    # NEG: our pose without the hook moves nothing (the page never reads window.__gglTp by itself)
    raw = sites.DeoVRDirect(c)
    raw.install()
    a0 = g.grab()
    raw.set(10.0, 6.0, 0.0)
    time.sleep(0.2)
    proof.wait_frames(c, 3)
    dx, dy = proof.Grabber.shift(a0, g.grab())
    assert abs(dx) < 0.01 and abs(dy) < 0.01
    a, notice, info = sites.open_adapter(c)
    try:
        assert isinstance(a, sites.DeoVRDirect) and notice is None, info
        assert 'sharedCanvas' in a.script_url and info['self_check']['ok'], info
        hfov = a.hfov(rect)
        assert c.evaluate('1') == 1   # the page is not paused by our breakpoint
        _steps(c, a, g, hfov, 0.03)
        proof.hold(c, a.set, (0, 0, 0))
        neg = proof.negative_control(c, g)
        assert abs(neg['dx']) < 0.01 and abs(neg['dy']) < 0.01, neg
        _drift(c, a, g, hfov, _drift_sec(), 0.1)
    finally:
        a.close()
    # hook removed: the pose no longer reaches the camera, the player's own (mouse) camera is back at 0
    a.set(10.0, 0.0, 0.0)
    proof.hold(c, lambda *p: None, (0, 0, 0), 0.4)
    proof.hold(c, a.set, (0, 0, 0), 0.0)
    b0 = g.grab()
    a.set(8.0, 0.0, 0.0)
    time.sleep(0.2)
    proof.wait_frames(c, 3)
    assert abs(proof.Grabber.shift(b0, g.grab())[0]) < 0.01


@needs_browser
def test_deovr_gyro_fallback_on_local_page(stand):
    c = _open(stand, 'deovr')
    a, notice, info = sites.open_adapter(c, direct=False)
    assert isinstance(a, sites.DeoVRGyro) and notice == sites.DEOVR_FALLBACK_NOTICE
    assert info['gyro_switch'] and info['gyro_switch']['checked'] is False
    assert c.evaluate("document.getElementById('gyro').checked") is True
    rect = proof.canvas_rect(c)
    g = proof.Grabber(c, rect)
    _steps(c, a, g, a.hfov(rect), sites.settle_time(a), steps=(1, 5, 10, -10))
    assert sites.deovr_quality_top(c, rect) == '3840p'
    assert c.evaluate('window.__fixtureQuality') == '3840p'


@needs_browser
def test_deovr_self_check_fails_when_view_does_not_match(stand):
    """The self-check is a real measurement: a wrong field of view (zoom not applied) fails it."""
    c = _open(stand, 'deovr')
    rect = proof.canvas_rect(c)
    a = sites.DeoVRDirect(c)
    a.install()
    try:
        assert a.locate()
        chk = proof.self_check(c, a.set, proof.Grabber(c, rect), a.hfov(rect))   # vfov 70, not 30
        assert not chk['ok'], chk
    finally:
        a.close()


# ---- opt-in live sites (network) ----

LIVE_YT = 'https://www.youtube.com/watch?v=tR8ZtyhSDYw'
LIVE_DEOVR = 'https://deovr.com/00ypyv'
needs_live = pytest.mark.skipif(os.environ.get('GGL_WEB360_LIVE') != '1' or _EXE is None,
                                reason='live-site check is opt-in: GGL_WEB360_LIVE=1')


def _live_rows(c, a, g, hfov, settle, steps=(1, 5, 10, -5)):
    rows = [proof.measure_step(c, a.set, g, hfov, ax, d, settle) for ax in ('yaw', 'pitch') for d in steps
            if not (ax == 'pitch' and abs(d) > 6)]
    return {'worst_err_deg': max(abs(r['err_deg']) for r in rows), 'rows': rows,
            'neg': proof.negative_control(c, g)}


@needs_live
def test_live_youtube_and_deovr():
    tmp = tempfile.mkdtemp(prefix='live-', dir=_root())
    out = {'when': time.strftime('%Y-%m-%d %H:%M:%S')}
    def launch(name, headless):
        br = wb.Browser.launch(os.path.join(tmp, name), headless=headless, window_size=(1280, 760))
        cc = br.connect_page()
        cc.send('Page.enable')
        cc.send('Runtime.enable')
        cc.send('Emulation.setDeviceMetricsOverride', {'width': 1280, 'height': 720, 'deviceScaleFactor': 1,
                                                       'mobile': False})
        return br, cc
    # YouTube in a window: headless, a paused 8K spherical video draws a black canvas (2026-12-04)
    b, c = launch('profile-yt', False)
    try:
        c.send('Page.navigate', {'url': LIVE_YT})
        info, end = {}, time.monotonic() + 150
        while time.monotonic() < end:
            time.sleep(2)
            c.evaluate("(()=>{const b=[...document.querySelectorAll('button')].find(x=>/^Reject all$/i.test("
                       "(x.innerText||'').trim()));if(b)b.click();return 1})()")   # harness only: consent "Reject all"
            info = sites.detect(c)
            if info.get('site') == 'youtube' and not info.get('ad'):
                break
        out['youtube_detect'] = info
        a, _, _ = sites.open_adapter(c)
        end = time.monotonic() + 45
        while time.monotonic() < end:                     # the player's quality call needs a few seconds of play
            out['youtube_quality'] = a.quality_top()
            vw = c.evaluate("(document.querySelector('#movie_player video')||{}).videoWidth||0")
            if vw >= 3840:
                break
            time.sleep(2)
        out['youtube_video_width'] = vw
        for _ in range(20):                               # harness only: a still picture for the measurement
            if c.evaluate("(()=>{const mp=document.getElementById('movie_player');mp.pauseVideo();"
                          "return mp.getPlayerState()})()") == 2:
                break
            time.sleep(0.3)
        c.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': 5, 'y': 5})
        time.sleep(4)                                     # controls and the pause icon fade out
        rect = proof.canvas_rect(c)
        out['youtube'] = _live_rows(c, a, proof.Grabber(c, rect), a.hfov(), 0.2)
        prof = proof.Grabber(c, rect).grab('x')['x']
        out['youtube_diag'] = c.evaluate(
            "(()=>{const mp=document.getElementById('movie_player');const e=document.elementFromPoint(innerWidth/2,"
            "innerHeight/2);return {err:__ggl.err,n:__ggl.n,sp:mp.getSphericalProperties(),state:mp.getPlayerState(),"
            "centre:e&&(e.tagName+'.'+e.className).slice(0,120),canvases:[...document.querySelectorAll('canvas')]"
            ".map(v=>[v.width,v.height,Math.round(v.getBoundingClientRect().width)])}})()")
        out['youtube_diag']['profile_range'] = [min(prof), max(prof)]
        c.close()
        b.close()
        b, c = launch('profile-deovr', True)                  # DeoVR works headless
        # DeoVR direct, then fallback
        c.send('Page.navigate', {'url': LIVE_DEOVR})
        time.sleep(10)
        rect = proof.canvas_rect(c)
        sites.click(c, rect['x'] + rect['w'] / 2, rect['y'] + rect['h'] / 2)     # play (as the user would)
        time.sleep(6)
        bar = sites.deovr_bar(c, rect)
        out['deovr_bar'] = [x['l'] for x in bar]
        if bar:
            sites.click(c, bar[0]['x'], bar[0]['y'])                               # harness only: pause
            time.sleep(0.8)
        c.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': 5, 'y': 5})
        a, notice, info = sites.open_adapter(c)
        out['deovr_direct_selfcheck'] = info.get('self_check')
        out['deovr_direct_used'] = isinstance(a, sites.DeoVRDirect)
        if out['deovr_direct_used']:
            out['deovr_direct'] = _live_rows(c, a, proof.Grabber(c, rect), a.hfov(rect), 0.2)
        a.close()
        c.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': 5, 'y': 5})
        time.sleep(3.5)
        out['deovr_quality'] = sites.deovr_quality_top(c, rect)
        g, notice, info = sites.open_adapter(c, direct=False)
        out['deovr_gyro_switch'] = info.get('gyro_switch')
        c.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': 5, 'y': 5})
        time.sleep(3.5)
        out['deovr_gyro'] = _live_rows(c, g, proof.Grabber(c, rect), g.hfov(rect), 0.8)
        c.close()
    finally:
        b.close()
        with open(os.path.join(_root(), 'live-%s.json' % time.strftime('%Y%m%d-%H%M%S')), 'w', encoding='utf-8') as fh:
            json.dump(out, fh, indent=1)
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({k: (v.get('worst_err_deg') if isinstance(v, dict) and 'rows' in v else v)
                      for k, v in out.items()}, default=str)[:1500])
    assert out['youtube']['worst_err_deg'] <= TOL_DEG
    assert out['deovr_direct_used'], out['deovr_direct_selfcheck']
