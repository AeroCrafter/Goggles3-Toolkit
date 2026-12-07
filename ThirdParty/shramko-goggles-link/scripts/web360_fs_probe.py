"""Diagnostic probe (stage 3 of t3-a web360, not part of the product): why does the player's full screen not open in
a VISIBLE browser window? Starts our own Chrome exactly like the session (`--start-fullscreen`, own profile), runs
a list of steps and records, after every step, the page's full-screen state, focus, user activation and every
`fullscreenchange` / `fullscreenerror` event with a timestamp, plus the Windows foreground window.

    python -X utf8 scripts/web360_fs_probe.py --steps state,req,state --url local:deovr --cap 30

Steps (comma separated, run in order):
  state            page state + Windows foreground window + new full-screen events
  req[=JS]         `(JS or document.documentElement).requestFullscreen()` via Runtime.evaluate userGesture +
                   awaitPromise -> 'ok' or the rejection's name and message
  bring            Page.bringToFront           activate   Target.activateTarget (browser connection)
  winfs / winmax / winnormal   Browser.setWindowBounds windowState for this page's window
  fgwin            Win32 SetForegroundWindow on the browser's top window (from this process)
  move / wheel / tclick         trusted mouse moved / wheel / click at the canvas centre
  key=X            trusted key (e.g. key=f, key=b, key=Escape)
  button / tbutton the player's full-screen button: `.click()` as gesture / trusted click (YouTube or DeoVR)
  shot             Page.captureScreenshot      grab=NAME   whole-monitor PNG to the out dir
  sleep=S          wait S seconds              eval=JS     evaluate JS (result logged)
The window is always closed in `finally`; `--cap` seconds hard limit (the browser is killed by a watchdog).
"""
import argparse
import ctypes
import functools
import http.server
import json
import os
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
sys.path.insert(0, os.path.join(ROOT, 'tests'))

from web360 import browser as wb, cdp_ws, proof, sites, session  # noqa: E402

OUT = 'U:/Temp/goggles-video/web360-tests'
LISTEN = r"""(()=>{if(window.__fsLog)return;window.__fsLog=[];const t0=performance.timeOrigin;
const rec=(k,e)=>window.__fsLog.push({k,t:Math.round(t0+performance.now()),el:document.fullscreenElement?
 (document.fullscreenElement.id||document.fullscreenElement.tagName):null,focus:document.hasFocus()});
document.addEventListener('fullscreenchange',e=>rec('change',e),true);
document.addEventListener('fullscreenerror',e=>rec('error',e),true);})()"""
STATE = r"""(()=>{const f=document.fullscreenElement;const ua=navigator.userActivation||{};
return {fs:f?(f.id||f.tagName):null,vis:document.visibilityState,focus:document.hasFocus(),ua:!!ua.isActive,
 uah:!!ua.hasBeenActive,dpr:devicePixelRatio,sw:screen.width,sh:screen.height,iw:innerWidth,ih:innerHeight,
 sy:Math.round(scrollY),log:(window.__fsLog||[]).splice(0)}})()"""
REQ = r"""(async()=>{const e=%s;try{await e.requestFullscreen();return 'ok'}catch(x){return (x&&x.name)+': '+
(x&&x.message)}})()"""
YT_BUTTON = "document.querySelector('#movie_player .ytp-fullscreen-button')"


def foreground():
    """The Windows foreground window: its process image and title."""
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    u.GetForegroundWindow.restype = ctypes.c_void_p
    h = u.GetForegroundWindow()
    pid = ctypes.c_ulong()
    u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(pid))
    title = ctypes.create_unicode_buffer(256)
    u.GetWindowTextW(ctypes.c_void_p(h), title, 256)
    exe = ''
    ph = k.OpenProcess(0x1000, False, pid.value)
    if ph:
        buf, n = ctypes.create_unicode_buffer(400), ctypes.c_ulong(400)
        k.QueryFullProcessImageNameW(ctypes.c_void_p(ph), 0, buf, ctypes.byref(n))
        k.CloseHandle(ctypes.c_void_p(ph))
        exe = os.path.basename(buf.value)
    return {'hwnd': h, 'pid': pid.value, 'exe': exe, 'title': title.value[:80]}


def chrome_top_window(profile_title_hint=None):
    """The visible top-level window of a chrome.exe/msedge.exe process (the first one found)."""
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    found = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(h, _):
        if not u.IsWindowVisible(ctypes.c_void_p(h)):
            return True
        cls = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(ctypes.c_void_p(h), cls, 64)
        if cls.value == 'Chrome_WidgetWin_1':
            pid = ctypes.c_ulong()
            u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(pid))
            t = ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(ctypes.c_void_p(h), t, 256)
            if t.value and (profile_title_hint is None or profile_title_hint in t.value):
                found.append((h, pid.value, t.value))
        return True
    u.EnumWindows(proto(cb), None)
    _ = k
    return found


class Probe:
    def __init__(self, a):
        self.a = a
        self.rows = []
        self.t0 = time.monotonic()

    def log(self, step, **kw):
        row = dict(t=round((time.monotonic() - self.t0) * 1000), step=step, **kw)
        self.rows.append(row)
        print(json.dumps(row, ensure_ascii=False)[:600], flush=True)

    def centre(self):
        r = proof.canvas_rect(self.c)
        return r['x'] + r['w'] / 2, r['y'] + r['h'] / 2

    def window_state(self, state):
        bc = cdp_ws.connect_browser(self.b.port)
        try:
            tid = self.target_id()
            w = bc.send('Browser.getWindowForTarget', {'targetId': tid}, timeout=5)
            bc.send('Browser.setWindowBounds', {'windowId': w['windowId'], 'bounds': {'windowState': state}},
                    timeout=5)
            return bc.send('Browser.getWindowBounds', {'windowId': w['windowId']}, timeout=5)
        finally:
            bc.close()

    def target_id(self):
        return self.c.send('Target.getTargetInfo', timeout=5)['targetInfo']['targetId']

    def step(self, s):
        name, _, arg = s.partition('=')
        c = self.c
        out = None
        if name == 'state':
            out = dict(c.evaluate(STATE, timeout=5) or {}, fg=foreground())
        elif name == 'req':
            js = arg or 'document.documentElement'
            r = c.send('Runtime.evaluate', {'expression': REQ % js, 'userGesture': True, 'awaitPromise': True,
                                            'returnByValue': True}, timeout=8)
            out = r.get('result', {}).get('value')
        elif name == 'bring':
            out = c.send('Page.bringToFront', timeout=5)
        elif name == 'activate':
            bc = cdp_ws.connect_browser(self.b.port)
            try:
                out = bc.send('Target.activateTarget', {'targetId': self.target_id()}, timeout=5)
            finally:
                bc.close()
        elif name in ('winfs', 'winmax', 'winnormal'):
            out = self.window_state({'winfs': 'fullscreen', 'winmax': 'maximized', 'winnormal': 'normal'}[name])
        elif name == 'fgwin':
            ws = chrome_top_window()
            u = ctypes.windll.user32
            res = []
            for h, pid, title in ws:
                if self.page_title and self.page_title[:20] in title:
                    res.append((title[:40], bool(u.SetForegroundWindow(ctypes.c_void_p(h)))))
            out = res or [w[2][:40] for w in ws]
        elif name in ('move', 'wheel', 'tclick'):
            x, y = self.centre()
            if name == 'move':
                c.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': x, 'y': y}, timeout=5)
            elif name == 'wheel':
                c.send('Input.dispatchMouseEvent', {'type': 'mouseWheel', 'x': x, 'y': y, 'deltaX': 0,
                                                    'deltaY': 100}, timeout=5)
            else:
                sites.click(c, x, y)
            out = [round(x), round(y)]
        elif name == 'key':
            key = arg or 'f'
            code = 'Key' + key.upper() if len(key) == 1 else key
            vk = ord(key.upper()) if len(key) == 1 else {'Escape': 27}.get(key, 0)
            for t in ('keyDown', 'keyUp'):
                ev = {'type': t, 'key': key, 'code': code, 'windowsVirtualKeyCode': vk}
                if t == 'keyDown' and len(key) == 1:
                    ev['text'] = key
                c.send('Input.dispatchKeyEvent', ev, timeout=5)
        elif name in ('button', 'tbutton'):
            gesture = name == 'button'
            if 'youtube' in self.a.url or 'mode=yt' in self.a.url:
                out = self.yt_button(gesture)
            else:
                out = sites.deovr_fullscreen(c, proof.canvas_rect(c), gesture)
        elif name == 'shot':
            out = len(c.send('Page.captureScreenshot', {'format': 'png'}, timeout=10).get('data', ''))
        elif name == 'grab':
            import test_web360_session as t
            path = os.path.join(self.a.out, '%s-%s.png' % (arg or 'probe', time.strftime('%Y%m%d-%H%M%S')))
            out = [path, t._grab_screen(path, step=1)]
        elif name == 'sleep':
            time.sleep(float(arg or 1))
        elif name == 'eval':
            out = c.evaluate(arg, timeout=8)
        else:
            raise ValueError('unknown step ' + s)
        after = c.evaluate(STATE, timeout=5) or {}
        self.log(s, out=out, fs=after.get('fs'), focus=after.get('focus'), ua=after.get('ua'), sy=after.get('sy'),
                 events=after.get('log'))

    def yt_button(self, gesture):
        if gesture:
            return sites.gesture_click(self.c, YT_BUTTON)
        r = self.c.evaluate("(()=>{const b=%s;if(!b)return null;const r=b.getBoundingClientRect();"
                            "return {x:r.x+r.width/2,y:r.y+r.height/2}})()" % YT_BUTTON)
        if r:
            sites.click(self.c, r['x'], r['y'])
        return r

    def run(self):
        a = self.a
        url, srv = a.url, None
        if url.startswith('local:'):
            site = os.path.join(ROOT, 'tests', 'web360_fixture')
            srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(
                type('Q', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *x: None}), directory=site))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            mode = url.split(':', 1)[1]
            url = 'http://127.0.0.1:%d/index.html?mode=%s' % (srv.server_address[1], mode)
            a.url = url
        prof = a.profile or tempfile.mkdtemp(prefix='fsprobe-', dir='U:/Temp/goggles-video')
        extra = ([] if a.no_start_fullscreen else ['--start-fullscreen']) + session.monitor_args(None)
        self.b = wb.Browser.launch(prof, url='about:blank', headless=a.headless, window_size=None, extra_args=extra)
        dog = threading.Timer(a.cap, self.b.close)
        dog.daemon = True
        dog.start()
        try:
            self.c = self.b.connect_page()
            self.c.send('Page.enable', timeout=5)
            self.c.send('Page.addScriptToEvaluateOnNewDocument', {'source': LISTEN}, timeout=5)
            self.log('launch', out={'url': url, 'fg': foreground()})
            self.c.send('Page.navigate', {'url': url}, timeout=10)
            end = time.monotonic() + 20
            while time.monotonic() < end and self.c.evaluate('document.readyState', timeout=5) != 'complete':
                time.sleep(0.2)
            time.sleep(a.settle)
            self.page_title = self.c.evaluate('document.title', timeout=5) or ''
            for s in a.steps.split(','):
                if s:
                    self.step(s)
        except Exception as e:
            self.log('error', out=repr(e)[:300])
        finally:
            dog.cancel()
            try:
                self.c.close()
            except Exception:
                pass
            self.b.close()
            if srv:
                srv.shutdown()
            path = os.path.join(a.out, 'fsprobe-%s.json' % time.strftime('%Y%m%d-%H%M%S'))
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({'args': vars(a), 'rows': self.rows}, f, indent=1, ensure_ascii=False)
            print('log', path)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--url', default='local:deovr', help='local:deovr | local:yt | a live URL')
    p.add_argument('--steps', default='state,req,state')
    p.add_argument('--cap', type=float, default=30.0)
    p.add_argument('--settle', type=float, default=1.0)
    p.add_argument('--profile')
    p.add_argument('--headless', action='store_true')
    p.add_argument('--no-start-fullscreen', action='store_true')
    p.add_argument('--out', default=OUT)
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    Probe(a).run()


if __name__ == '__main__':
    main()
