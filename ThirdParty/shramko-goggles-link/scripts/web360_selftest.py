"""Headless self-test of `--web360` against the REAL sites (YouTube, DeoVR) with the product's own adapters.

No goggles, no stream, no visible window: a headless Chrome or Edge with a TEMPORARY profile (never the product's
own `web360-profile`), removed at the end; no browser process is left behind (`browser.Browser.close`).

Per site: the 360 player is reached, the adapter is chosen (DeoVR: direct hook or the fallback, said which), a
scripted pose sequence turns the view and the image-shift self-check of `proof.py` measures each turn (error in
degrees), the negative control (driver off: nothing sent, the picture must not move), the quality chosen, and the
pose-to-drawn delay measured the way the session does it (`session.PAGE_JS` draw log, page clock offset).

Outcomes per site (JSON `status`):
  pass     the player was reached and every check holds
  fail     a player was reached and the adapter or the measured turn is wrong (exit code 1)
  blocked  the site did not let a headless browser reach a player (cookie wall, bot check, an advertisement that
           does not end, network) or the player drew no picture to measure: not a failure of the program (exit 0)

The HARNESS (not the product) answers the YouTube cookie question with "Reject all", pauses the video for a still
picture while it measures, and starts DeoVR's video by a click on the player, as a user would. It never skips
advertisements and never signs in.

Usage: python -X utf8 scripts/web360_selftest.py [--out FILE.json] [--site youtube|deovr] [--reach-s 120]
"""
import argparse
import json
import math
import os
import shutil
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(_HERE), 'eyepiece-pc'))

from web360 import browser as wb      # noqa: E402
from web360 import cdp_ws, proof, session, sites   # noqa: E402

SITES = {'youtube': 'https://www.youtube.com/watch?v=tR8ZtyhSDYw', 'deovr': 'https://deovr.com/00ypyv'}
WINDOW = (1280, 720)
STEPS = (('yaw', 1.0), ('yaw', 5.0), ('yaw', 10.0), ('yaw', -5.0), ('pitch', 1.0), ('pitch', 5.0), ('pitch', -5.0))
TOL_DEG = 0.1           # plan stage 2: 1-10 degree steps measured within 0.1 degree
# driver off: nothing is sent for 0.5 s and the picture must hold. Local page and paused YouTube: 0 px (bound 0.05,
# unchanged). Paused live DeoVR is not still: 12 headless runs on 2026-12-06 (lane u164-fix,
# U:/Temp/goggles-video/web360-selftest/u164/neg-spread.jsonl) moved 0.0016-0.1252 deg (mean 0.027, sd 0.033; 2 of 12
# above the old 0.05), earlier runs 0.0503 (1.6.3 P0) and 0.347 (2026-12-04, passed on the re-run), while the
# smallest real turn of the driver (the 1 degree step) measured 0.975-0.994 deg in the same 12 runs. DeoVR bound:
# 0.5 deg = 1.4 x the largest ever seen, 4 x this lane's largest, half the smallest real turn.
NEG_TOL_DEG = {'youtube': 0.05, 'deovr': 0.5}


def neg_ok(kind, deg):
    """The driver-off control holds for `kind` (bound per site; an unknown kind gets the strict 0.05)."""
    return deg <= NEG_TOL_DEG.get(kind, 0.05)
MIN_CONTRAST = 8        # luma range of the measuring band below this: no picture to measure (black canvas)
DELAY_POSES = 300       # scripted poses at 100 Hz for the delay (3 s)
REACH_S = 120.0
STABLE_S = 6.0          # YouTube: the player must be there without a cookie question or advertisement this long

# the "Reject all" button of the cookie question, scrolled into view: its centre for a trusted mouse click (the
# element's own .click() did not close the question, 2026-12-04)
CONSENT_REJECT = ("(()=>{const b=[...document.querySelectorAll('button,tp-yt-paper-button')].find(x=>"
                  "/^(Reject all|Odrzuć wszystko)$/i.test((x.innerText||'').trim())&&x.getClientRects().length);"
                  "if(!b)return null;b.scrollIntoView({block:'center'});const r=b.getBoundingClientRect();"
                  "return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
BOT_CHECK = ("(()=>{const t=(document.body&&document.body.innerText||'').slice(0,4000);"
             "return /not a bot|unusual traffic|verify you are human|captcha/i.test(t)})()")
PLAYING = "[...(window.__gglVids||[]),...document.querySelectorAll('video')].some(v=>!v.paused&&!v.ended)"
PAUSE_ALL = ("(()=>{const mp=document.getElementById('movie_player');if(mp&&mp.pauseVideo)mp.pauseVideo();"
             "[...(window.__gglVids||[]),...document.querySelectorAll('video')].forEach(v=>{try{v.pause()}catch(e){}});"
             "return 1})()")
PLAY_ALL = ("(()=>{const mp=document.getElementById('movie_player');if(mp&&mp.playVideo)mp.playVideo();"
            "[...(window.__gglVids||[]),...document.querySelectorAll('video')].forEach(v=>{try{v.play()}catch(e){}});"
            "return 1})()")
# Harness only (YouTube, headless): a paused spherical video is not drawn again when the view changes; a seek to the
# same time draws the same video frame with the new view.
REDRAW = ("(()=>{const v=document.querySelector('#movie_player video');if(v&&v.paused)v.currentTime=v.currentTime;"
          "return 1})()")
SOCS_REJECT = 'CAESEwgDEgk0ODE3Nzk3MjQaAmVuIAEaBgiA_LyaBg'     # Google's stored "Reject all" answer (no tracking)
VIDEO_SIZE = ("(()=>{const v=[...(window.__gglVids||[]),...document.querySelectorAll('video')]"
              ".sort((a,b)=>b.videoWidth-a.videoWidth)[0];return v?[v.videoWidth,v.videoHeight]:[0,0]})()")


class Blocked(Exception):
    """The site did not let the headless browser reach a measurable player."""


def _root():
    root = 'U:/Temp/goggles-video/web360-selftest' if os.path.isdir('U:/Temp') else tempfile.gettempdir()
    os.makedirs(root, exist_ok=True)
    return root


def _move_away(c):
    c.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': 3, 'y': 3})


def _reach(c, kind, reach_s, out):
    """Wait for a 360 player of `kind`; Blocked with the reason when none comes in `reach_s`."""
    end = time.monotonic() + reach_s
    seen, clicked, ready = set(), 0, 0.0
    while time.monotonic() < end:
        time.sleep(1.0)
        try:
            at = c.evaluate(CONSENT_REJECT, timeout=5.0) if kind == 'youtube' else None
            if at:
                time.sleep(0.3)
                sites.click(c, at['x'], at['y'])
                note = 'cookie question answered "Reject all"'
                if note not in out['harness']:
                    out['harness'].append(note)
            if c.evaluate(BOT_CHECK, timeout=5.0):
                seen.add('bot check')
            info = sites.detect(c)
        except cdp_ws.CDPError as e:
            seen.add('page error: %s' % str(e)[:80])
            continue
        if not (info.get('site') == 'youtube' and not info.get('consent') and not info.get('ad')):
            ready = 0.0
        if info.get('consent'):
            seen.add('cookie question')
        elif info.get('ad'):
            seen.add('advertisement')
        elif info.get('site') == kind == 'youtube':
            # the cookie question comes a few seconds after the player (seen 2026-12-04): the player must hold
            ready = ready or time.monotonic()
            if time.monotonic() - ready >= STABLE_S:
                return info
            continue
        elif info.get('site') == kind == 'deovr':
            if info.get('playing'):
                return info
            if clicked < 3 and time.monotonic() > end - reach_s + 6:
                rect = proof.canvas_rect(c)
                if rect:
                    sites.click(c, rect['x'] + rect['w'] / 2, rect['y'] + rect['h'] / 2)   # play, as a user would
                    clicked += 1
                    out['harness'].append('clicked the player to start the video')
                    time.sleep(2.0)
    raise Blocked('no %s 360 player in %.0f s%s' % (kind, reach_s, (': ' + ', '.join(sorted(seen))) if seen else ''))


def _fullscreen(c, kind, adapter=None):
    for gesture in (True, False):
        rect = proof.canvas_rect(c)
        if kind == 'youtube':
            adapter.fullscreen(gesture)
        else:
            sites.deovr_fullscreen(c, rect, gesture)
        end = time.monotonic() + 3.0
        while time.monotonic() < end:
            st = c.evaluate(sites.FS_STATE, timeout=3.0) or {}
            if st.get('ok'):
                return True
            time.sleep(0.1)
    return False


def _delay(c, adapter, n=DELAY_POSES):
    """Pose -> drawn frame as the session measures it: the page clock offset from one `take()`, each pose marked
    with our send time on the page clock, the page logs the start of the frame after the one that used it."""
    t0 = time.time() * 1000.0
    r = c.evaluate('window.__gglLat?__gglLat.take():null', timeout=3.0)
    t1 = time.time() * 1000.0
    if not r:
        return None
    off = r['now'] - (t0 + t1) / 2.0
    for i in range(n):
        y = 15.0 * math.sin(i / 100.0 * 2 * math.pi / 2.0)
        t = time.time() * 1000.0 + off
        adapter.set(y, 3.0 * math.sin(i / 100.0 * 2 * math.pi / 3.0), 0.0,
                    extra='window.__gglLat&&__gglLat.mark(%.3f)' % t)
        time.sleep(0.01)
    proof.wait_frames(c, 4)
    adapter.set(0.0, 0.0, 0.0)
    r = c.evaluate('window.__gglLat.take()', timeout=3.0) or {}
    d = sorted(r.get('d') or ())
    if not d:
        return {'n': 0}
    return {'n': len(d), 'p50_ms': round(d[len(d) // 2], 1), 'p95_ms': round(session.p95(d), 1),
            'frame_ms': round(r.get('fi') or 0, 2), 'offset_rtt_ms': round(t1 - t0, 1)}


def _try(t):
    """One direct-hook attempt of `sites.open_adapter` in short: which step gave way when the hook is not used
    (found, ms until the hook ran, the self-check's measured turn and band change, hook runs, canvas settle, frames
    drawn in 0.5 s). u164-fix: a hosted CI run fell back with only "self-check: 5..." left in the log."""
    chk, cv, pl = t.get('check') or {}, t.get('canvas') or {}, t.get('player') or {}
    return {'found': t.get('found'), 'hook_wait_ms': t.get('hook_wait_ms'), 'meas_deg': chk.get('meas_deg'),
            'band_diff': chk.get('band_diff'), 'hits': t.get('hits'), 'canvas_stable_ms': cv.get('stable_ms'),
            'raf_500ms': pl.get('raf_500ms'), 'hits_500ms': pl.get('hits_500ms'), 'reason': t.get('reason')}


def _measure(c, setter, rect, hfov, settle):
    g = proof.Grabber(c, rect)
    band = g.grab('x')['x']
    if max(band) - min(band) < MIN_CONTRAST:
        raise Blocked('the player draws no picture in the headless browser (band luma %d..%d)'
                      % (min(band), max(band)))
    rows = [proof.measure_step(c, setter, g, hfov, ax, d, settle) for ax, d in STEPS]
    proof.hold(c, setter, (0.0, 0.0, 0.0), settle)
    neg = proof.negative_control(c, g)
    neg['deg'] = round(proof.px_to_deg(math.hypot(neg['dx'], neg['dy']), g.focal(hfov)), 4)
    return rows, neg


def check_site(kind, url, exe=None, reach_s=REACH_S, break_driver=False, root=None):
    """One site in its own headless browser and temporary profile. `break_driver` (tests only): the adapter's
    setter does nothing, so a reached player must come out `fail`."""
    out = {'site': kind, 'url': url, 'status': 'fail', 'reason': '', 'harness': [], 'browser': None}
    tmp = tempfile.mkdtemp(prefix='st-%s-' % kind, dir=root or _root())
    b = c = adapter = None
    try:
        try:
            b = wb.Browser.launch(os.path.join(tmp, 'profile'), headless=True, exe=exe, window_size=WINDOW)
            c = b.connect_page()
            out['browser'] = (c.send('Browser.getVersion', timeout=5.0) or {}).get('product')
            c.send('Page.enable', timeout=5.0)
            c.send('Runtime.enable', timeout=5.0)
            # no keys of ours here (both key maps empty, no simulator host); stage C made it 4 arguments
            js = session.PAGE_JS % (session.IDLE_S * 1000, '{}', '{}', json.dumps(''))
            c.send('Page.addScriptToEvaluateOnNewDocument', {'source': js}, timeout=5.0)
            if kind == 'youtube' and url.startswith('https://www.youtube.com/'):
                # harness: the answer "Reject all" stored the way the cookie question stores it (its click in a
                # headless browser did not close the question, 2026-12-04)
                c.send('Network.setCookie', {'name': 'SOCS', 'value': SOCS_REJECT, 'domain': '.youtube.com',
                                             'path': '/', 'secure': True}, timeout=5.0)
                out['harness'].append('cookie question pre-answered "Reject all" (SOCS cookie)')
            nav = c.send('Page.navigate', {'url': url}, timeout=30.0) or {}
            if nav.get('errorText'):
                raise Blocked('network: %s' % nav['errorText'])
            out['detect'] = _reach(c, kind, reach_s, out)
        except (cdp_ws.CDPError, OSError) as e:
            raise Blocked('browser or network: %s' % str(e)[:160])
        # ---- a player is reached: from here on a wrong result is a `fail` ----
        if kind == 'deovr':
            out['fullscreen'] = _fullscreen(c, kind)
            time.sleep(1.0)
        adapter, notice, info = sites.open_adapter(c, direct=True)
        if adapter is None:
            out['reason'] = 'player found, no adapter (%s)' % info
            return out
        out['adapter'] = adapter.name if not isinstance(adapter, sites.DeoVRGyro) else 'deovr-gyro (fallback)'
        out['notice'] = notice
        d = info.get('direct')
        if d is not None:
            out['direct_hook'] = {'used': isinstance(adapter, sites.DeoVRDirect), 'reason': d.get('reason'),
                                  'self_check': info.get('self_check'), 'attempts': len(d.get('attempts') or ()),
                                  'tries': [_try(t) for t in d.get('attempts') or ()]}
        rect = proof.canvas_rect(c)
        if kind == 'youtube':
            out['fullscreen'] = _fullscreen(c, kind, adapter)
            c.evaluate(PLAY_ALL)                       # the cookie question may have left it paused
            time.sleep(2.0)
            # the top quality is asked AFTER the measurement: a paused 8K video is not drawn again in a headless
            # browser (2026-12-04: 0 px for every step at 7680 wide, 187 px for 10 degrees at 1280 wide)
            hfov, settle = adapter.hfov(), 0.2
        else:
            out['quality'] = sites.deovr_quality_top(c, rect)
            hfov = adapter.hfov(rect)
            settle = 0.8 if isinstance(adapter, sites.DeoVRGyro) else 0.2
        if break_driver:
            adapter.set = lambda *a, **k: None
            out['harness'].append('driver broken on purpose (test)')
        c.evaluate(PAUSE_ALL)
        time.sleep(0.5)
        if c.evaluate(PLAYING) and kind == 'deovr':
            bar = sites.deovr_bar(c, rect)
            if bar:
                sites.click(c, bar[0]['x'], bar[0]['y'])      # the player's own pause button
                time.sleep(0.8)
        out['paused'] = not c.evaluate(PLAYING)
        out['harness'].append('video paused for a still picture')
        setter = adapter.set
        if kind == 'youtube':
            def setter(y, p, r=0.0, extra='', _set=adapter.set):
                _set(y, p, r, extra=REDRAW + (';' + extra if extra else ''))
        _move_away(c)
        time.sleep(3.5)                                # the player's bar and pause icon fade out
        rect = proof.canvas_rect(c)
        if kind == 'deovr':
            hfov = adapter.hfov(rect)       # the quality menu's Escape can end full screen: the canvas size changes
            out['fullscreen_at_measure'] = bool((c.evaluate(sites.FS_STATE, timeout=3.0) or {}).get('ok'))
        rows, neg = _measure(c, setter, rect, hfov, settle)
        out['steps'] = [(r['axis'], r['cmd'], r['meas_deg'], r['err_deg']) for r in rows]
        out['worst_err_deg'] = max(abs(r['err_deg']) for r in rows)
        out['neg'] = neg
        c.evaluate(PLAY_ALL)
        time.sleep(1.0)
        out['delay'] = _delay(c, adapter)
        if kind == 'youtube':
            out['video_measured'] = c.evaluate(VIDEO_SIZE)
            adapter.quality_top()                      # the product's own call (session._youtube_quality)
            end = time.monotonic() + 30.0
            while time.monotonic() < end and (c.evaluate(VIDEO_SIZE) or [0])[0] < 3840:
                time.sleep(1.0)
            out['quality'] = session.quality_label(*(c.evaluate(VIDEO_SIZE) or [0, 0])) or adapter.quality_top()
        bad = []
        if kind == 'deovr' and not isinstance(adapter, sites.DeoVRDirect):
            bad.append('DeoVR direct hook not used (%s); fallback notice %s'
                       % ((d or {}).get('reason'), 'as planned' if notice == sites.DEOVR_FALLBACK_NOTICE
                          else 'WRONG: %r' % notice))
        if out['worst_err_deg'] > TOL_DEG:
            bad.append('measured turn off by %.3f deg (tolerance %.2f)' % (out['worst_err_deg'], TOL_DEG))
        if any(r['band_diff'] == 0 for r in rows):
            bad.append('a pose step did not change the picture')
        if not neg_ok(kind, neg['deg']):
            bad.append('driver off, the picture moved %.3f deg (bound %.2f)'
                       % (neg['deg'], NEG_TOL_DEG.get(kind, 0.05)))
        out['status'] = 'fail' if bad else 'pass'
        out['reason'] = '; '.join(bad)
        return out
    except Blocked as e:
        out['status'], out['reason'] = 'blocked', str(e)
        return out
    except Exception as e:      # a reached player that breaks the adapter or the measurement
        out['status'], out['reason'] = 'fail', '%s: %s' % (type(e).__name__, str(e)[:200])
        return out
    finally:
        try:
            if adapter is not None:
                adapter.close()
        except Exception:
            pass
        if c is not None:
            c.close()
        if b is not None:
            b.close()
            out['left_processes'] = len(b.pids())
        shutil.rmtree(tmp, ignore_errors=True)


def line(r):
    if r['status'] == 'blocked':
        return '%s: blocked | %s | %s' % (r['site'], r['reason'], r.get('browser') or '?')
    dl = r.get('delay') or {}
    return ('%s: %s | adapter %s | worst error %s deg | driver off %s deg | quality %s | draw p50/p95 %s/%s ms | %s%s'
            % (r['site'], r['status'], r.get('adapter'), r.get('worst_err_deg'), (r.get('neg') or {}).get('deg'),
               r.get('quality'), dl.get('p50_ms'), dl.get('p95_ms'), r.get('browser') or '?',
               (' | ' + r['reason']) if r.get('reason') else ''))


def run(targets, out_path, exe=None, reach_s=REACH_S, say=print, **kw):
    """Check each (kind, url); write the JSON; returns (exit code, results)."""
    exe = exe or wb.find_browser()
    res = {'when': time.strftime('%Y-%m-%d %H:%M:%S'), 'exe': exe, 'sites': {}}
    for kind, url in targets:
        if exe is None:
            r = {'site': kind, 'url': url, 'status': 'blocked', 'reason': 'no Chrome or Edge on this machine'}
        else:
            r = check_site(kind, url, exe=exe, reach_s=reach_s, **kw)
        res['sites'][kind] = r
        say(line(r))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as fh:
        json.dump(res, fh, indent=1, default=str)
    return (1 if any(r['status'] == 'fail' for r in res['sites'].values()) else 0), res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', default=os.path.join(_root(), 'web360-selftest-%s.json' % time.strftime('%Y%m%d-%H%M%S')))
    ap.add_argument('--site', choices=sorted(SITES), action='append')
    ap.add_argument('--reach-s', type=float, default=REACH_S)
    a = ap.parse_args(argv)
    # the address the 360 session itself would open (DeoVR: with the owner's utm marks, lead 22)
    code, _ = run([(k, session.start_url(SITES[k])) for k in (a.site or ('youtube', 'deovr'))], a.out,
                  reach_s=a.reach_s)
    print('json: %s' % a.out)
    return code


if __name__ == '__main__':
    sys.exit(main())
