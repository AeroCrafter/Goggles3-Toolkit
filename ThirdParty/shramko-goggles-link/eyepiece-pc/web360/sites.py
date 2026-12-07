"""Site adapters of web360: the head pose turns the view inside the site's own 360 player.

- YouTube: the player's own `movie_player.setSphericalProperties({yaw, pitch, roll, fov})`. Nothing else on the
  page is touched by the product except the player's own quality call and its fullscreen button: no ads, no
  sign-in, no consent dialogs, no play/pause.
- DeoVR direct: a CDP conditional breakpoint right after the player's camera easing runs the player's own camera
  function on our pose every frame (no easing, roll included). The statement is located by the SHAPE of the code,
  not by minified names or lines (`find_deovr_hook`), and is proven by an image-shift self-check before use.
- DeoVR fallback: the page's own gyroscope path (synthetic `deviceorientation`, Settings > Gyroscope on). The
  player eases it (about 2x slower) and ignores roll; used only when the direct hook is not found or fails.

- ShramkoGSFPV (the author's FPV simulator, train 1.6.3): no player of ours; every pose goes to the page as the
  event of the fixed contract (`Sim`, `sim_event_js`), only on the whitelisted simulator page (`SIM_PAGES`).

All angle conventions live in this file (`SITE_SIGN`, `HEAD_TO_SITE`, `SITE_TO_CONTRACT`, `PoseMap`).
"""
import json
import math
import re
import time
import urllib.parse

from . import proof

# ---- conventions: the ONE place ----
# Both sites, measured 2026-12-03 (recon, 24 of 24 steps): + yaw moves the picture right (the view turns left),
# + pitch moves the picture down (the view turns up). The local test page follows the same convention.
SITE_SIGN = {'yaw': +1, 'pitch': +1}
# Head pose as handed in (degrees): + yaw = head turns right, + pitch = head up, + roll = head tilts right.
# To follow the head the view turns right (site yaw -), up (site pitch +). NOT confirmed on goggles: stage 3 maps
# the reader's pose to this convention once on real goggles and changes only this tuple.
HEAD_TO_SITE = (-1.0, +1.0, +1.0)
# Site angles (the convention above, what `PoseMap.site` gives) back to the simulator contract's head angles
# (docs/wip/train-163/00-plan.md: + yaw head turned right, + pitch head up, + roll tilt to the right shoulder). Fixed
# by the site convention, not by the reader: a stage-3 change of HEAD_TO_SITE reaches the simulator as it reaches the
# 360 sites.
SITE_TO_CONTRACT = (-1.0, +1.0, +1.0)
# The simulator page that gets the contract event: the 'fly' page of gui/sim.py's whitelist (PAGES['fly']), without
# its query (the app's UTM) or fragment; tests/test_web360_simpose.py ties the two. No other page or host gets it.
SIM_SITE = 'gsfpv'
SIM_HOST = 'gsfpv.flyreelstudio.eu'
SIM_PAGES = ('https://' + SIM_HOST + '/en/fly/',)
SIM_EVENT = 'shramko-headpose'
# DJI's published field of view of one Goggles 3 screen (DJI does not say along which side): the 1:1 view until the
# lead measures it at the eyepiece; change only here. The default view of the session is wider (session.py).
GOGGLES_HFOV_DEG = 44.0
YOUTUBE_FOV = GOGGLES_HFOV_DEG  # YouTube `fov` = horizontal field of view of the canvas (fitted 44.0 at 44)
YOUTUBE_FOV_RANGE = (30.0, 120.0)   # the player's own clamp (seen 2026-12-03); not re-measured per release
DEOVR_MIN_VFOV = 30.0       # DeoVR narrowest vertical field of view (mouse wheel 0.05 deg per unit)
DEOVR_MAX_VFOV = 100.0      # widest view the session asks for (the local page's clamp; deovr.com not measured)
DEOVR_WHEEL_DEG = 0.05      # vertical degrees per wheel deltaY unit
DEOVR_ZOOM_WHEEL = -1200    # wheel deltaY that reaches it from any start


def vfov_from_hfov(hfov_deg, width, height):
    return math.degrees(2 * math.atan(math.tan(math.radians(hfov_deg) / 2) * height / width))


def wrap180(a):
    return (a + 180.0) % 360.0 - 180.0


class PoseMap:
    """Head pose -> site angles. Yaw zero: the head at the start and at R; pitch zero: level until the first R, then
    the head pitch at R (u164-pose, lead 32: goggles worn level showed the floor; R makes the current head straight
    ahead). Roll is never re-zeroed: a tilted horizon is worse than an offset."""

    def __init__(self, signs=HEAD_TO_SITE):
        self.signs = signs
        self.yaw0 = 0.0
        self.pitch0 = 0.0

    def recentre(self, head_yaw, head_pitch=None):
        """Yaw zero = `head_yaw`; with `head_pitch` (the R and Shift+R keys) the pitch zero too. The session start
        passes no pitch: the goggles may still lie on the desk then, so the pitch zero stays (level, or the last R)."""
        self.yaw0 = head_yaw
        if head_pitch is not None and math.isfinite(head_pitch):
            self.pitch0 = max(-90.0, min(90.0, head_pitch))

    def site(self, yaw, pitch, roll):
        sy, sp, sr = self.signs
        return sy * wrap180(yaw - self.yaw0), sp * max(-90.0, min(90.0, pitch - self.pitch0)), sr * roll


# ---- page side ----

SHIM = r"""(()=>{if(!window.__ggl)window.__ggl={n:0,apply:null,err:null,
 s(y,p,r){this.n++;try{this.apply&&this.apply(y,p,r)}catch(e){this.err=String(e)}}};return true})()"""

# The simulator's host is decided first and only by its whitelisted page with a drawn canvas: no YouTube or DeoVR
# check ever runs there.
SIM_DETECT = (" if(location.hostname===%s){const c=[...document.querySelectorAll('canvas')].some(e=>e.getBoundingClientRect().width>0);"
              "return {site:%s.includes(location.protocol+'//'+location.host+location.pathname)&&c?%s:null,fs};}\n"
              % (json.dumps(SIM_HOST), json.dumps(list(SIM_PAGES)), json.dumps(SIM_SITE)))
DETECT = r"""(()=>{const fs=!!document.fullscreenElement,mp=document.getElementById('movie_player');
""" + SIM_DETECT + r""" const vis=q=>[...document.querySelectorAll(q)].some(e=>!e.hidden&&e.getClientRects().length>0);
 if(/^consent\./.test(location.hostname)||vis('ytd-consent-bump-v2-lightbox'))return {site:'youtube',consent:true,fs};
 if(mp&&mp.classList.contains('ad-showing'))return {site:'youtube',ad:true,fs};
 if(mp&&(vis('#movie_player .ytp-error')||[...mp.querySelectorAll('video')].some(v=>v.error)))
  return {site:null,player_error:'youtube',fs};
 if(mp&&typeof mp.getSphericalProperties==='function'&&mp.querySelector('canvas')){
  let s=null;try{s=mp.getSphericalProperties()}catch(e){}
  if(s&&typeof s.yaw==='number')return {site:'youtube',fs};}
 const big=[...document.querySelectorAll('canvas')].sort((a,b)=>b.width*b.height-a.width*a.height)[0];
 const deo=/(^|\.)deovr\.com$/.test(location.hostname)||[...document.scripts].some(s=>/sharedCanvas/.test(s.src))
  ||performance.getEntriesByType('resource').some(e=>/sharedCanvas/.test(e.name));
 if(deo){const vs=[...document.querySelectorAll('video'),...(window.__gglVids||[])];
  if(vs.some(v=>v.error))return {site:null,player_error:'deovr',fs};
  if(big&&big.width*big.height>0)return {site:'deovr',fs,playing:vs.some(v=>!v.paused&&!v.ended&&v.readyState>=2)};}
 return {site:null,fs};})()"""

# The page's full-screen state, checked two ways: the page says so AND the biggest canvas is as large as the screen.
FS_STATE = r"""(()=>{const c=[...document.querySelectorAll('canvas')].sort((a,b)=>b.width*b.height-a.width*a.height)[0];
 const r=c?c.getBoundingClientRect():{width:0,height:0};const f=document.fullscreenElement;
 return {fs:!!f,el:f?(f.id||f.tagName):null,focus:document.hasFocus(),vis:document.visibilityState,cw:Math.round(r.width),ch:Math.round(r.height),sw:screen.width,sh:screen.height,
  ok:!!f&&Math.abs(r.width-screen.width)<=2&&Math.abs(r.height-screen.height)<=2}})()"""

# The deepest element at a point (through shadow roots), its button if it is inside one.
DEEP_AT = ("((x,y)=>{let e=document.elementFromPoint(x,y);while(e&&e.shadowRoot){const f=e.shadowRoot.elementFromPoint(x,y);"
           "if(!f||f===e)break;e=f}return e&&(e.closest('button')||e)})(%f,%f)")


def detect(cdp):
    """{'site': 'youtube' | 'deovr' | None, ...}: is a 360 player of a known site on the page?"""
    return cdp.evaluate(DETECT) or {'site': None}


def gesture_click(cdp, element_js):
    """The element's own `.click()` as a user gesture (Runtime.evaluate userGesture: full screen needs a gesture).
    False when the element is not on the page."""
    r = cdp.send('Runtime.evaluate', {'expression': '(()=>{const e=%s;if(!e)return false;e.click();return true})()'
                                      % element_js, 'userGesture': True, 'returnByValue': True}, timeout=5.0)
    return bool(r.get('result', {}).get('value'))


def click(cdp, x, y):
    """A trusted mouse click through CDP input (the player's buttons need a real gesture)."""
    cdp.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': x, 'y': y})
    for t in ('mousePressed', 'mouseReleased'):
        cdp.send('Input.dispatchMouseEvent', {'type': t, 'x': x, 'y': y, 'button': 'left', 'clickCount': 1})
        time.sleep(0.05)


class Adapter:
    name = ''
    eased = False       # True: the site smooths our pose (slower, needs settle time)
    roll = True
    JS = ''

    def __init__(self, cdp):
        self.cdp = cdp

    def install(self):
        self.cdp.evaluate(SHIM)
        self.cdp.evaluate(self.JS)

    def set(self, yaw, pitch, roll=0.0, extra=''):
        """Send one pose in site angles (fire and forget, about 1 ms). `extra`: JS run right after it."""
        expr = 'window.__ggl&&__ggl.s(%.4f,%.4f,%.4f)' % (yaw, pitch, roll)
        self.cdp.send_nowait('Runtime.evaluate', {'expression': expr + (';' + extra if extra else '')})

    def hfov(self, rect):
        raise NotImplementedError

    def view_range(self, rect):
        """(narrowest, widest) horizontal view in degrees the site can show on this canvas."""
        raise NotImplementedError

    def set_view(self, hfov_deg, rect):
        """Show `hfov_deg` degrees of the scene across the canvas (caller clamps to `view_range`)."""
        raise NotImplementedError

    def close(self):
        pass


# ---- YouTube ----

class YouTube(Adapter):
    name = 'youtube'

    def __init__(self, cdp, fov=YOUTUBE_FOV):
        super().__init__(cdp)
        self.fov = fov
        self.JS = ("(()=>{const g=window.__ggl;g.fov=%r;g.apply=function(y,p,r){"
                   "const mp=document.getElementById('movie_player');if(mp.classList.contains('ad-showing'))return;"
                   "mp.setSphericalProperties({yaw:((y%%360)+360)%%360,pitch:p,roll:r,fov:this.fov})};return 1})()"
                   % float(fov))

    def hfov(self, rect=None):
        return self.fov

    def view_range(self, rect=None):
        return YOUTUBE_FOV_RANGE

    def set_view(self, hfov_deg, rect=None):
        self.fov = float(hfov_deg)
        self.cdp.evaluate('window.__ggl&&(__ggl.fov=%r),1' % self.fov, timeout=5.0)
        return self.fov

    def read(self):
        return self.cdp.evaluate("document.getElementById('movie_player').getSphericalProperties()")

    def quality_top(self):
        """The player's own quality call: highest available. Returns the quality it reports."""
        return self.cdp.evaluate("(()=>{const mp=document.getElementById('movie_player');"
                                 "mp.setPlaybackQualityRange&&mp.setPlaybackQualityRange('highres');"
                                 "return mp.getPlaybackQuality&&mp.getPlaybackQuality()})()")

    def fullscreen(self, gesture=True):
        """The player's own full-screen button: its `.click()` as a user gesture, or (gesture=False, the fallback)
        a trusted mouse click on it. False when it is not on the page."""
        q = "document.querySelector('#movie_player .ytp-fullscreen-button')"
        if gesture:
            return gesture_click(self.cdp, q)
        r = self.cdp.evaluate("(()=>{const b=%s;if(!b)return null;const r=b.getBoundingClientRect();"
                              "return {x:r.x+r.width/2,y:r.y+r.height/2}})()" % q)
        if not r:
            return False
        click(self.cdp, r['x'], r['y'])
        return True


# ---- ShramkoGSFPV (the simulator: the contract event, nothing else) ----

def sim_page(url):
    """True only for the whitelisted simulator page (`SIM_PAGES`; any query or fragment, no other scheme, host, port
    or path)."""
    try:
        p = urllib.parse.urlsplit(str(url or ''))
    except ValueError:
        return False
    return '%s://%s%s' % (p.scheme.lower(), p.netloc.lower(), p.path) in SIM_PAGES


def sim_event_js(yaw, pitch, roll):
    """The contract event for one pose in SITE angles (what `PoseMap.site` gives): degrees in the contract's signs,
    `t` = the page's own performance.now() at dispatch."""
    # rounded first, then + 0.0: -1e-05 and -0.0 both become 0.0 (no "-0.0000", which the page parses as -0)
    y, p, r = (round(s * a, 4) + 0.0 for s, a in zip(SITE_TO_CONTRACT, (yaw, pitch, roll)))
    return ("window.dispatchEvent(new CustomEvent(%s,{detail:{yaw:%.4f,pitch:%.4f,roll:%.4f,t:performance.now()}}))"
            % (json.dumps(SIM_EVENT), y, p, r))


# Review 31 m3: each pose checks, in the document it runs in, that this is still the simulator page: between a
# cross-document navigation and the control thread seeing it, the 100 Hz pump never reaches another page.
SIM_GUARD = '%s.includes(location.protocol+"//"+location.host+location.pathname)' % json.dumps(list(SIM_PAGES))


class Sim(Adapter):
    """ShramkoGSFPV: every pose the session computes (recentred yaw, prediction, the 100 a second pump) is dispatched
    on the page's `window` as the contract event; the simulator turns its own FPV view (its Goggles gyro switch). No
    player, view angle or quality of ours; full screen is the page's own `requestFullscreen`."""
    name = SIM_SITE

    def install(self):
        pass                # nothing on the page: each pose is one self-contained dispatch

    def set(self, yaw, pitch, roll=0.0, extra=''):
        self.cdp.send_nowait('Runtime.evaluate', {'expression': 'if(%s){%s%s}' % (
            SIM_GUARD, sim_event_js(yaw, pitch, roll), ';' + extra if extra else '')})

    def hfov(self, rect=None):
        return GOGGLES_HFOV_DEG

    def view_range(self, rect=None):
        return (0.0, 360.0)         # the simulator's camera keeps its own field of view: nothing to clamp

    def set_view(self, hfov_deg, rect=None):
        return float(hfov_deg)      # not sent: the view angle is the simulator's

    def quality_top(self):
        return None

    def fullscreen(self, gesture=True):
        """The page's own full screen (Runtime.evaluate as a user gesture; same call without one)."""
        r = self.cdp.send('Runtime.evaluate', {'expression': '(()=>{const e=document.documentElement;'
                                               'if(!e.requestFullscreen)return false;e.requestFullscreen();return true})()',
                                               'userGesture': True, 'returnByValue': True}, timeout=5.0)
        return bool(r.get('result', {}).get('value'))


# ---- DeoVR direct (CDP conditional breakpoint located by code shape) ----

# kp ? (Mf(kp,Ep), Ot(wf,Cf), Ot(J.object.quaternion,wf)) : (Mf(kp,Tp), Lf()), (()=>{let e=-J.object.matrixWorld[8]
# The gyroscope branch already holds the no-easing copy; we reuse its names for our pose.
_ID = r'[\w$]+'
DEOVR_SHAPE = re.compile(
    r'(?P<flag>{i})\?\((?P<cam>{i})\((?P=flag),{i}\),(?P<cp>{i})\((?P<eased>{i}),(?P<target>{i})\),'
    r'(?P=cp)\((?P<obj>{i}(?:\.{i})*)\.object\.quaternion,(?P=eased)\)\):'
    r'\((?P=cam)\((?P=flag),{i}\),{i}\(\)\),'
    r'(?=\(\(\)=>\{{let {i}=-(?P=obj)\.object\.matrixWorld\[8\])'.format(i=_ID))
COND_DIRECT = ('(window.__gglHits=(window.__gglHits|0)+1,window.__gglTp&&({cam}(!1,window.__gglTp),{cp}({eased},{target}),'
               '{cp}({obj}.object.quaternion,{eased})),false)')


def find_deovr_hook(source):
    """(offset, condition) of the statement after the player's camera easing, or None (no or several matches)."""
    found = list(DEOVR_SHAPE.finditer(source))
    if len(found) != 1:
        return None
    m = found[0]
    return m.end(), COND_DIRECT.format(**m.groupdict())


def _line_col(source, offset):
    line = source.count('\n', 0, offset)
    return line, offset - (source.rfind('\n', 0, offset) + 1)


class _DeoVRView:
    """DeoVR view by the mouse wheel over the player: narrowest first, then wider by `DEOVR_WHEEL_DEG` a unit."""
    vfov = None

    def hfov(self, rect):
        return proof.hfov_from_vfov(self.vfov or DEOVR_MIN_VFOV, rect['w'], rect['h'])

    def view_range(self, rect):
        return (proof.hfov_from_vfov(DEOVR_MIN_VFOV, rect['w'], rect['h']),
                proof.hfov_from_vfov(DEOVR_MAX_VFOV, rect['w'], rect['h']))

    def set_view(self, hfov_deg, rect):
        v = max(DEOVR_MIN_VFOV, min(DEOVR_MAX_VFOV, vfov_from_hfov(hfov_deg, rect['w'], rect['h'])))
        deovr_zoom_min(self.cdp, rect)
        units = round((v - DEOVR_MIN_VFOV) / DEOVR_WHEEL_DEG)
        if units:
            self.cdp.send('Input.dispatchMouseEvent', {'type': 'mouseWheel', 'x': rect['x'] + rect['w'] / 2,
                                                       'y': rect['y'] + rect['h'] / 2, 'deltaX': 0, 'deltaY': units})
            time.sleep(0.3)
        self.vfov = DEOVR_MIN_VFOV + units * DEOVR_WHEEL_DEG
        return self.hfov(rect)


class DeoVRDirect(_DeoVRView, Adapter):
    name = 'deovr-direct'
    # alpha = yaw, beta = 90 + pitch, gamma = roll: the desktop branch of the player's camera function
    JS = ("(()=>{const g=window.__ggl;g.apply=function(y,p,r){window.__gglTp=[((y%360)+360)%360,90+p,r,0]};"
          "return 1})()")

    def __init__(self, cdp, say=None):
        super().__init__(cdp)
        self.breakpoint = None
        self.script_url = None
        self.say = say          # one line at the first pause we had to resume (set by the session)
        self.pauses = 0         # pauses resumed by us (a `debugger;` statement of the page, should skip fail)
        self._guard_on = False

    def _on_pause(self, m):
        """Reader thread: the page is never left paused while we hold the debugger. Resumed at once without
        waiting for the reply (a blocking send here would wait on this very thread)."""
        if m.get('method') != 'Debugger.paused':
            return
        self.pauses += 1
        try:
            self.cdp.send_nowait('Debugger.resume')
        except Exception:
            pass
        if self.pauses == 1 and self.say:
            try:
                self.say('web360: the page paused in its debugger (reason %s); resumed, the player goes on'
                         % m.get('params', {}).get('reason', '?'))
            except Exception:
                pass

    def _guard(self, on):
        if on and not self._guard_on:
            self.cdp.listeners.append(self._on_pause)
            self._guard_on = True
        elif not on and self._guard_on:
            try:
                self.cdp.listeners.remove(self._on_pause)
            except ValueError:
                pass
            self._guard_on = False

    def locate(self, settle=0.4):
        """Enable the debugger, find the hook by shape and set the never-pausing conditional breakpoint.
        Returns True when the breakpoint resolved exactly where it was asked. While the debugger is on, every
        pause is skipped (`setSkipAllPauses`: V8 still evaluates our breakpoint's condition, the hook) and a pause
        that happens anyway is resumed at once (`_on_pause`)."""
        scripts = []

        def on_event(m):
            if m.get('method') == 'Debugger.scriptParsed':
                scripts.append(m['params'])
        self.cdp.listeners.append(on_event)
        self._guard(True)
        try:
            self.cdp.send('Debugger.enable')
            self.cdp.send('Debugger.setSkipAllPauses', {'skip': True})
            time.sleep(settle)
        finally:
            self.cdp.listeners.remove(on_event)
        cands = [s for s in scripts if s.get('url') and not s['url'].startswith('chrome')]
        cands.sort(key=lambda s: 'sharedCanvas' not in s['url'])
        for s in cands:
            try:
                src = self.cdp.send('Debugger.getScriptSource', {'scriptId': s['scriptId']})['scriptSource']
            except Exception:
                continue
            hook = find_deovr_hook(src)
            if not hook:
                continue
            line, col = _line_col(src, hook[0])
            r = self.cdp.send('Debugger.setBreakpoint', {
                'location': {'scriptId': s['scriptId'], 'lineNumber': line, 'columnNumber': col},
                'condition': hook[1]})
            loc = r.get('actualLocation', {})
            self.breakpoint, self.script_url = r.get('breakpointId'), s['url']
            self.location = {'asked': [line, col], 'actual': [loc.get('lineNumber'), loc.get('columnNumber')]}
            # V8 may move the location to the next breakable position inside the same arrow call; the image
            # self-check is the real proof that the hook runs
            if loc.get('lineNumber') == line and 0 <= (loc.get('columnNumber') or -1) - col <= 40:
                return True
            self.close()
            return False
        self.cdp.send('Debugger.disable')
        self._guard(False)
        return False

    def close(self):
        try:
            if self.breakpoint:
                self.cdp.send('Debugger.removeBreakpoint', {'breakpointId': self.breakpoint})
            self.cdp.send('Debugger.disable')
            self.cdp.evaluate('window.__gglTp=null,1')
        except Exception:
            pass
        self._guard(False)
        self.breakpoint = None


# ---- DeoVR fallback: the page's gyroscope path ----

class DeoVRGyro(_DeoVRView, Adapter):
    name = 'deovr-gyro'
    eased = True
    roll = False
    # Phone upright facing the horizon = beta 90. Roll needs a full decomposition:
    # R = Rz(yaw) Rx(pitch) Ry(roll) Rx(90) -> W3C Z-X'-Y'' (alpha, beta, gamma).
    JS = r"""(()=>{const g=window.__ggl,D=Math.PI/180;
 const mul=(A,B)=>A.map(r=>[0,1,2].map(j=>r[0]*B[0][j]+r[1]*B[1][j]+r[2]*B[2][j]));
 const Rx=t=>{const c=Math.cos(t),s=Math.sin(t);return [[1,0,0],[0,c,-s],[0,s,c]]};
 const Ry=t=>{const c=Math.cos(t),s=Math.sin(t);return [[c,0,s],[0,1,0],[-s,0,c]]};
 const Rz=t=>{const c=Math.cos(t),s=Math.sin(t);return [[c,-s,0],[s,c,0],[0,0,1]]};
 g.toEuler=function(y,p,r){const R=mul(mul(mul(Rz(y*D),Rx(p*D)),Ry(r*D)),Rx(90*D));
  const b0=Math.asin(Math.max(-1,Math.min(1,R[2][1])))/D,want=90+p;
  let b=Math.abs(b0-want)<=Math.abs(180-b0-want)?b0:180-b0;const cb=Math.cos(b*D);
  if(Math.abs(cb)<1e-6)return [((y%360)+360)%360,b,0];
  const a=Math.atan2(-R[0][1]/cb,R[1][1]/cb)/D,gm=Math.atan2(-R[2][0]/cb,R[2][2]/cb)/D;if(b>180)b-=360;
  return [((a%360)+360)%360,b,gm]};
 g.apply=function(y,p,r){const e=this.toEuler(y,p,r);window.dispatchEvent(new DeviceOrientationEvent(
  'deviceorientation',{alpha:e[0],beta:e[1],gamma:e[2],absolute:true}))};return 1})()"""

    def announce(self, n=5):
        """The Gyroscope setting appears only after the page has seen a valid deviceorientation event."""
        for _ in range(n):
            self.cdp.evaluate("window.dispatchEvent(new DeviceOrientationEvent('deviceorientation',"
                              "{alpha:0,beta:90,gamma:0,absolute:true})),1")
            time.sleep(0.05)

    def enable(self, rect):
        """Announce a gyroscope and switch Settings > Gyroscope on. Returns the switch state seen."""
        self.announce()
        bar = deovr_bar(self.cdp, rect)
        btn = _bar_button(bar, 'Settings')
        if not btn:
            return None
        click(self.cdp, btn['x'], btn['y'])
        time.sleep(0.6)
        g = self.cdp.evaluate(_ALL + r"""(()=>{const t=all(document).find(e=>e.children.length===0&&
          /^Gyroscope$/.test((e.textContent||'').trim()));if(!t)return null;let row=t;
          while(row.parentElement&&row.getBoundingClientRect().width<200)row=row.parentElement;
          const sw=row.querySelector('input');const r=row.getBoundingClientRect();
          return {x:r.right-24,y:r.y+r.height/2,checked:sw?sw.checked:null}})()""")
        if g and g.get('checked') is not True:
            click(self.cdp, g['x'], g['y'])
            time.sleep(0.4)
        _escape(self.cdp, rect)
        return g


# ---- DeoVR page controls (zoom, quality, fullscreen) ----

_ALL = ("var all=(root,acc=[])=>{for(const e of root.querySelectorAll('*')){acc.push(e);"
        "if(e.shadowRoot)all(e.shadowRoot,acc)}return acc};")


def _escape(cdp, rect):
    cdp.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': rect['x'] + rect['w'] / 2,
                                          'y': rect['y'] + rect['h'] / 2 - 100})
    if cdp.evaluate('!!document.fullscreenElement'):
        return              # Escape would also leave full screen; the picked entry closes DeoVR's menu itself
    for t in ('keyDown', 'keyUp'):
        cdp.send('Input.dispatchKeyEvent', {'type': t, 'key': 'Escape', 'code': 'Escape', 'windowsVirtualKeyCode': 27})


def deovr_bar(cdp, rect):
    """Buttons of the player's control bar, left to right [{x, y, l}], after a mouse move shows the bar.
    Seen on deovr.com 2026-12-03: [pause, next, mute, quality, settings, reset, fullscreen]."""
    cx, cy = rect['x'] + rect['w'] / 2, rect['y'] + rect['h'] / 2
    for dx in (0, 7, 14):
        cdp.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': cx + dx, 'y': cy - 50})
        time.sleep(0.1)
    time.sleep(0.5)
    return cdp.evaluate(_ALL + "(()=>{const y0=%f,y1=%f;return all(document).filter(e=>e.tagName==='BUTTON')"
                        ".map(e=>[e.getBoundingClientRect(),e.getAttribute('aria-label')||e.innerText.trim()])"
                        ".filter(([r])=>r.y>y0&&r.y<y1&&r.width>0).sort((a,b)=>a[0].x-b[0].x)"
                        ".map(([r,l])=>({x:r.x+r.width/2,y:r.y+r.height/2,l}))})()"
                        % (rect['y'] + rect['h'] * 0.85, rect['y'] + rect['h'] + 5)) or []


def _bar_button(bar, label, index=None):
    """A bar button by its label, else by its place: the quality button shows '<n>p' (DeoVR buttons carry no
    labels; 2026-12-04 a paused player showed 6 buttons ['', '', '', '2160p', '', '']), settings is the next one,
    fullscreen the last."""
    for b in bar:
        if (b.get('l') or '').strip().lower() == label.lower():
            return b
    q = next((i for i, b in enumerate(bar) if re.fullmatch(r'\d{3,4}p', (b.get('l') or '').strip())), None)
    if label == 'Quality':
        return bar[q] if q is not None else None
    if label == 'Settings':
        return bar[q + 1] if q is not None and q + 1 < len(bar) else None
    if label == 'Fullscreen':
        return bar[-1] if bar else None
    return bar[index] if index is not None and len(bar) > abs(index) else None


def deovr_zoom_min(cdp, rect):
    """Narrowest field of view (vertical 30 deg) by the mouse wheel over the player."""
    cdp.send('Input.dispatchMouseEvent', {'type': 'mouseWheel', 'x': rect['x'] + rect['w'] / 2,
                                          'y': rect['y'] + rect['h'] / 2, 'deltaX': 0, 'deltaY': DEOVR_ZOOM_WHEEL})
    time.sleep(0.4)


def deovr_quality_top(cdp, rect):
    """Open the quality menu and pick the highest '<n>p' entry. Returns the label picked, or None."""
    bar = deovr_bar(cdp, rect)
    btn = _bar_button(bar, 'Quality')
    if not btn:
        return None
    click(cdp, btn['x'], btn['y'])
    time.sleep(0.6)
    best = cdp.evaluate(_ALL + r"""(()=>{let best=null;for(const e of all(document)){
      if(e.children.length)continue;const m=/^(\d{3,4})p/.exec((e.textContent||'').trim());if(!m)continue;
      const r=e.getBoundingClientRect();if(!r.width)continue;const v=+m[1];
      if(!best||v>best.v)best={v,l:e.textContent.trim(),x:r.x+r.width/2,y:r.y+r.height/2}}return best})()""")
    if best:
        click(cdp, best['x'], best['y'])
        time.sleep(0.4)
    _escape(cdp, rect)
    return best and best['l']


def deovr_fullscreen(cdp, rect, gesture=True):
    """The bar's full-screen button: the element's own `.click()` as a user gesture, or (gesture=False) a trusted
    mouse click on its place."""
    if gesture and gesture_click(cdp, DEOVR_FS_BUTTON):
        return True
    bar = deovr_bar(cdp, rect)
    at = cdp.evaluate('(()=>{const b=%s;if(!b)return null;const r=b.getBoundingClientRect();'
                      'return r.width?{x:r.x+r.width/2,y:r.y+r.height/2}:null})()' % DEOVR_FS_BUTTON)
    btn = at or _bar_button(bar, 'Fullscreen')
    if not btn:
        return False
    if gesture:
        return gesture_click(cdp, DEEP_AT % (btn['x'], btn['y']))
    click(cdp, btn['x'], btn['y'])
    return True


# The full-screen button by its title (deovr.com 2026-12-04: title "Enter Fullscreen", icon name "fullscreen"; the
# rects of the bar move while the player loads, so the element is found by name, not by place).
DEOVR_FS_BUTTON = ('(()=>{' + _ALL + "return all(document).find(e=>e.tagName==='BUTTON'&&!/exit/i.test((e.getAttribute("
                   "'aria-label')||'')+(e.title||''))&&(/full\\s*screen/i.test((e.getAttribute('aria-label')||'')+' '+"
                   "(e.title||''))||e.querySelector('svg[name=fullscreen]')))||null})()")


# ---- choice ----

DEOVR_FALLBACK_NOTICE = 'DeoVR changed its player; head turns are slower until we update.'


def open_adapter(cdp, direct=True, say=None):
    """Adapter for the 360 player on the page, installed and self-checked. Returns (adapter, notice, info);
    (None, None, info) when no known 360 player is there yet. DeoVR: zoom to the narrowest view first. `say`:
    where the direct hook reports a page pause it resumed (one line)."""
    info = detect(cdp)
    site = info.get('site')
    if site == SIM_SITE:
        if not sim_page(cdp.evaluate('location.href')):        # the page check again, in Python
            return None, None, dict(info, site=None)
        return Sim(cdp), None, info
    if site == 'youtube':
        a = YouTube(cdp)
        a.install()
        return a, None, info
    if site != 'deovr':
        return None, None, info
    # order: the canvas holds one size (full screen settled), the view set (narrowest: the exact measuring view),
    # then the hook is armed and self-checked; one re-arm after a short wait before the gyroscope path
    canvas = wait_canvas_stable(cdp)
    rect = proof.canvas_rect(cdp)
    deovr_zoom_min(cdp, rect)
    if direct:
        a = DeoVRDirect(cdp, say=say)
        a.install()
        att = info['direct'] = {'canvas': canvas, 'attempts': []}
        for n in range(2):
            if n:
                a.close()
                time.sleep(DIRECT_RETRY_S)
            t = {'found': a.locate(), 'location': getattr(a, 'location', None)}
            att['attempts'].append(t)
            if t['found']:
                t['hook_wait_ms'] = wait_hook_runs(cdp)      # the player draws again (live: 0 runs right after
                t['canvas'] = wait_canvas_stable(cdp)        # full screen) and holds its new size
                rect = proof.canvas_rect(cdp)
                t['player'] = player_state(cdp)
                h0 = hook_hits(cdp)
                chk = proof.self_check(cdp, a.set, proof.Grabber(cdp, rect), a.hfov(rect))
                t.update(check=chk, canvas_after=canvas_info(cdp), hfov=round(a.hfov(rect), 3),
                         hits=[h0, hook_hits(cdp)])
                info['self_check'] = chk
                if not chk['ok']:
                    t['reason'] = 'self-check: %.1f deg asked, %.2f measured, hook ran %s times' % (
                        chk['cmd'], chk['meas_deg'], (t['hits'][1] or 0) - (t['hits'][0] or 0))
            else:
                t['reason'] = 'hook not found in the player script' if not t['location'] else \
                    'breakpoint moved to %s (asked %s)' % (t['location']['actual'], t['location']['asked'])
            att.update({k: v for k, v in t.items() if k != 'player'})
            if t.get('check', {}).get('ok'):
                att.pop('reason', None)
                return a, None, info
        a.close()
    g = DeoVRGyro(cdp)
    g.install()
    info['gyro_switch'] = g.enable(rect)
    return g, DEOVR_FALLBACK_NOTICE, info


CANVAS_INFO = ("(()=>{const v=[...document.querySelectorAll('canvas')].sort((a,b)=>b.width*b.height-a.width*a.height)[0];"
               "if(!v)return null;const r=v.getBoundingClientRect();return {css:[Math.round(r.width),Math.round(r.height)],"
               "px:[v.width,v.height],fs:!!document.fullscreenElement,t:Math.round(performance.now())}})()")


DIRECT_RETRY_S = 1.0


def wait_hook_runs(cdp, timeout=4.0, step=0.1):
    """Wait until the armed hook has run (the player updates its camera = draws). Milliseconds waited, None: not
    within `timeout` (the self-check then reports 0 runs)."""
    t0 = time.monotonic()
    h0 = hook_hits(cdp) or 0
    while time.monotonic() - t0 < timeout:
        time.sleep(step)
        if (hook_hits(cdp) or 0) > h0:
            return round((time.monotonic() - t0) * 1000)
    return None


def wait_canvas_stable(cdp, timeout=3.0, step=0.15):
    """Wait until two readings in a row give the same canvas size (CSS and drawing buffer): after full screen the
    player resizes over a few frames. Returns the last reading with 'stable_ms' (None: not stable in time)."""
    t0 = time.monotonic()
    last = canvas_info(cdp)
    while time.monotonic() - t0 < timeout:
        time.sleep(step)
        cur = canvas_info(cdp)
        if cur and last and cur.get('css') == last.get('css') and cur.get('px') == last.get('px'):
            return dict(cur, stable_ms=round((time.monotonic() - t0) * 1000))
        last = cur
    return dict(last or {}, stable_ms=None)


PLAYER_STATE = ("(async()=>{const vs=[...new Set([...document.querySelectorAll('video'),...(window.__gglVids||[])])];"
                "const h0=window.__gglHits|0,t=performance.now();let n=0;await new Promise(r=>{const f=()=>{n++;"
                "performance.now()-t<500?requestAnimationFrame(f):r()};requestAnimationFrame(f)});"
                "return {videos:vs.map(v=>[v.paused,Math.round(v.currentTime*100)/100,v.readyState]),raf_500ms:n,"
                "hits_500ms:(window.__gglHits|0)-h0}})()")


def player_state(cdp):
    """Videos (paused, time, readyState), animation frames and hook runs in 0.5 s: is the player drawing at all."""
    try:
        return cdp.evaluate(PLAYER_STATE, await_promise=True, timeout=3.0)
    except Exception as e:
        return {'error': str(e)[:80]}


def hook_hits(cdp):
    """How many times the direct hook's breakpoint condition ran (it counts every camera update it sees)."""
    try:
        return cdp.evaluate('window.__gglHits|0', timeout=3.0)
    except Exception:
        return None


def canvas_info(cdp):
    """The player's canvas: CSS size, drawing-buffer size, full screen, page time (ms) - for the self-check log."""
    try:
        return cdp.evaluate(CANVAS_INFO, timeout=3.0)
    except Exception as e:
        return {'error': str(e)[:80]}


def settle_time(adapter):
    """How long a still pose needs to be drawn exactly (eased path: about 10 frames)."""
    return 0.6 if adapter.eased else 0.15
