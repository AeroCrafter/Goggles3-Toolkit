"""web360 session: our own browser on the streamed monitor, the goggles' head pose turns the site's 360 player.

One `Web360Session` per mode. It only READS the pose the sender already has (`stats['pose']`); nothing is sent to
the goggles. Two threads talk to the page (CDP sends are locked; CDP is not shared with the caller): the pose pump
sends each new pose the moment `reader_loop` signals it (`stats['pose_event']`, `stats['pose_seq']`) and nothing
else; the control thread does every call that waits for the page (detect, engage, full screen, quality, pull):

  search  every 0.5 s `sites.detect`; an advertisement or the site's cookie question is waited out (one line,
          nothing touched); DeoVR waits until its video plays (one line, "press play"); a 360 player ->
  engage  adapter + self-check (sites.open_adapter), top quality, the player's own full screen, the view angle,
          the synthetic pointer parked in the middle (the bar and the pointer hide by themselves), yaw recentred ->
  track   pose pump: every new pose (100 a second from the goggles), the newest only, at most `POSE_HZ_MAX` a
          second; while the page has `MAX_INFLIGHT` poses unanswered (slow or stuck browser) nothing queues: older
          unsent poses are dropped and counted, the newest goes when the page answers. Every 0.5 s detect again
          (advertisement, other page, player gone -> search); a status line every `STATUS_EVERY_S`.

Navigation and reload (Page.frameNavigated, navigatedWithinDocument with a new URL) go back to search. The window
closed (the page connection dies and no page is left) ends the session. Keys in the browser window (ours, captured
before the site sees them, ignored while typing in a text field): Z narrower, X wider, G 1:1 with the goggles,
R recentre (yaw and pitch: the current head becomes straight ahead; roll stays from level), B full screen again. The user leaving full screen (Esc) is not fought: one line, and full screen
comes back only on the next video or with B. Every wait has a deadline.

Pose to drawn frame: the page records when the frame after the one that used a pose starts (requestAnimationFrame);
the time from our send (page clock, offset measured each poll) to it is the `draw` number of the status line.
"""
import collections
import json
import math
import os
import re
import sys
import threading
import time
import urllib.parse

from . import browser as wb
from . import cdp_ws, posestep, predict, proof, sites, videoq

# Latency stage L1: the hops of the status line, in chain order (ms p95; draw also p50). `?` = not measured in this run.
LAT_HOPS = ('pose->pc', 'pump', 'page', 'draw', 'cap->send', 'send->push')
POSE_LOG = 'web360-pose.csv'

GOGGLES_HFOV_DEG = sites.GOGGLES_HFOV_DEG   # 1:1 key: a head degree is a picture degree
DEFAULT_VIEW_DEG = 70.0     # lead decision 9: close to pixel for pixel for an 8K video on the goggles
VIEW_STEP_DEG = 5.0
VIEW_LIMITS = (20.0, 120.0)
POSE_HZ_MAX = 200.0     # only a guard against a runaway source; the goggles send 100 a second, all of them pass
PUMP_WAIT_S = 0.05      # the pump wakes on the pose event; this only bounds a missed or absent event
PUMP_POLL_S = 0.001     # a pose source without an event (tests, other callers) is polled this often
MAX_INFLIGHT = 2        # unanswered pose sends before the pump holds the next one (the newest wins)
STUCK_S = 1.0           # an answer older than this is not waited for any more (counted)
POLL_S = 0.5
KEYS_QUEUED_MAX = 4     # key actions waiting for the control thread; older ones drop (a page calling in a loop)
STATUS_EVERY_S = 5.0
CALM_HZ = 59.0
QUALITY_RETRY_S = 30.0
START_URLS = {'deovr': 'https://deovr.com/', 'youtube': 'https://www.youtube.com/'}
# Not used by either site (checked: tests/test_web360_session.py live scan of the sites' scripts, plan Status):
KEYS = {'KeyZ': 'narrow', 'KeyX': 'wide', 'KeyG': 'one', 'KeyR': 'recentre', 'KeyB': 'fullscreen', 'KeyP': 'predict'}
# u163-simpose (lead 31, 06.12): on the simulator page (sites.SIM_HOST) every key belongs to the simulator (P pause,
# B feedback, Z/X its course editor, F full screen, Esc pause; its key list: review-30/gsfpv-headtrack-result.md).
# Ours there only: plain R recentres AND still reaches the page (R = back to the start, so the yaw zero and the start
# coincide); Shift+R recentres only (the simulator binds no Shift+R). A leading '+' = the key also goes to the page.
SIM_KEYS = {'KeyR': '+recentre', 'Shift+KeyR': 'recentre'}
AD_LINE = 'web360: advertisement, waiting'
AD_AGAIN_LINE = 'web360: head tracking on again after the advertisement'
CONSENT_LINE = 'web360: the site asks about cookies; answer it in the browser window, then the 360 video goes on'
PLAY_LINE = 'web360: press play'
FS_LEFT_LINE = 'web360: full screen closed; it stays off for this video (B in the browser: full screen again)'
SIM_FS_LEFT_LINE = ("web360: full screen closed (Esc also pauses the simulator); F in the simulator: full screen "
                    "again")
# Fix D9 (live 21c: YouTube showed "Something went wrong" at ~141 s and the session said nothing). Said once per
# episode; the program never clicks or reloads anything on the site. A reload by the user re-attaches by itself
# (frameNavigated -> search -> the player found again -> "head tracking on").
PLAYER_ERROR_LINE = ("web360: the site's video player stopped with an error; the goggles keep showing the page. "
                     "Press F5 in the browser window to reload it: head tracking comes back by itself when the "
                     "video plays.")
STALL_S = 6.0           # the page has not answered the adapter for this long while the browser runs
PLAYER_STALL_LINE = ("web360: the site's page has not answered for %d s although the browser is open; the goggles "
                     "keep showing it. Press F5 in the browser window to reload it; if it stays stuck, close the "
                     "program and start it again." % STALL_S)
# DeoVR: its view is set by the mouse wheel, which scrolls the page unless the player is full screen (live
# 2026-12-04: "a cut strip" at the top of a scrolled page). Head tracking on DeoVR therefore starts in full screen.
DEOVR_FS_LINE = "web360: DeoVR turns with the head in full screen: press B or the player's full-screen button"
FS_RETRY_S = 10.0
# Plan section 6 "Honest text" and the owner's words of 02.12 15:05: calm, no number, no warning heading. Said once
# per session at the first `head tracking on`. Off only when the lead sets HONEST_NOTICE = False after a
# camera-measured p95 of 60 ms or less (the session's own chain misses #7 and #12, so it never decides this).
HONEST_NOTICE = True
HONEST_LINE = ('web360: the picture follows your head with a noticeable delay for now. If you easily get motion sick, '
               'better not to try it yet. This part is still in development and may get much better after the next '
               'tests or with your help: https://github.com/AndriiShramko/shramko-goggles-link/issues')
KEYS_LINE = 'keys in the browser: Z narrower, X wider, G 1:1, R centre, B full screen, P raw pose / ahead'
# u163-simpose: the simulator page (sites.Sim) gets the head pose as the contract event; its view is its own.
SIM_ON_LINE = ('web360: ShramkoGSFPV found; head pose goes to the simulator (it turns the FPV view while its Goggles '
               "gyro switch is on%s). keys: R back to the start and centre, Shift+R centre only; every other key is "
               "the simulator's")
IDLE_S = 3.0        # without mouse input: the pointer is hidden over the full-screen player
# u164-q Q2 (lead 33, 06.12; laptop: the page on Intel UHD stuttered in the goggles). One line per session when the
# page's draw rate (the page's requestAnimationFrame rate: median frame interval `fi` of the last 240 frames, read every
# POLL_S while tracking) stays low while the stream sends. Nothing when the rate is fine. gui/stream.py shows the same
# line in the window (SLOW_DRAW in gui/stream.py matches it: keep the words up to ", so the picture").
SLOW_DRAW_HZ = 45.0     # estimate, to be checked on the laptop: below this a head turn stutters in the goggles
SLOW_WARMUP_S = 10.0    # the first seconds of measuring (player loading, full screen opening) never count
SLOW_FOR_S = 10.0       # the rate stays below SLOW_DRAW_HZ this long, every reading
SLOW_GAP_S = 2.0        # no reading this long (search, advertisement, the page busy): the low run starts again
SLOW_REFRESH_FRAC = 0.75    # u164-q Q2b: the page cannot draw faster than the screen it is on: low = below 0.75 x refresh
SLOW_REFRESH_LOW_HZ = 50    # a screen below this is the likely limit; a page drawing near its refresh gets the refresh line
SLOW_NEAR_REFRESH = 0.8     # "near the refresh" = at least this share of it
SLOW_GPU_UNKNOWN = "this PC's graphics"     # the GPU line (Q1b) gave no name
SLOW_DRAW_LINE = ('web360: the 360 page draws only %d pictures per second on %s, so the picture in the goggles '
                  'stutters. On a laptop: plug in the charger and in Windows Settings > System > Display > Graphics set '
                  'Google Chrome (or Microsoft Edge) to High performance; close other heavy windows.')


SLOW_REFRESH_LINE = ('web360: this screen runs at %d Hz, so the 360 page cannot draw more than that and the picture in '
                     'the goggles looks less smooth. Raise it in Windows Settings > System > Display > Advanced '
                     'display > refresh rate (60 Hz or more), or use the 1920x1080 mode of the screen.')


# u164-vq (lead 33, 06.12; owner: "DeoVR quality must be the maximum; find other ways to make it play smoothly"): the
# engaged 360 video is measured (videoq: shown film frames, film rate, dropped, the decoder) and logged as one line
# `web360 video: ...` soon after engaging and every minute. Log only: no window text, nothing changed on the page.
VIDEO_SITES = ('deovr', 'youtube')
MEDIA_ENABLE_S = 3.0    # the CDP Media domain (decoder facts); no answer or an error = no facts, never a failure


class SlowDraw:
    """Q2 rule on a clock the caller gives (tests: a fake one). `feed(now, hz, sending)` returns the median rate of the
    low run once, when the rate stayed below SLOW_DRAW_HZ for SLOW_FOR_S after SLOW_WARMUP_S of measuring; else None.
    `hz` None or 0 = no reading (counts as a gap, not as slow)."""

    def __init__(self):
        self.start = self.last = self.since = None
        self.rates = []
        self.fired = False
        self.kind = None        # Q2b: 'slow' (the slow-draw line) or 'refresh' (the screen's refresh is the limit)
        self._run_kind = None

    @staticmethod
    def classify(hz, refresh=None):
        """Q2b: 'slow' when hz < min(SLOW_DRAW_HZ, 0.75 x refresh); 'refresh' when the screen is below
        SLOW_REFRESH_LOW_HZ, the page is under SLOW_DRAW_HZ and near the refresh; else None. refresh None = unknown."""
        lim = SLOW_DRAW_HZ if not refresh else min(SLOW_DRAW_HZ, SLOW_REFRESH_FRAC * refresh)
        if hz < lim:
            return 'slow'
        if refresh and refresh < SLOW_REFRESH_LOW_HZ and hz < SLOW_DRAW_HZ and hz >= SLOW_NEAR_REFRESH * refresh:
            return 'refresh'
        return None

    def feed(self, now, hz, sending=True, refresh=None):
        if self.fired:
            return None
        if self.start is None:
            self.start = now
        if self.last is not None and now - self.last > SLOW_GAP_S:
            self.since, self.rates = None, []
            self.start = now        # u164-q m1: the page went away: a new document, the warm-up starts again
        self.last = now
        kind = self.classify(hz, refresh) if hz and sending else None
        if kind != self._run_kind:
            self.since, self.rates = None, []
        self._run_kind = kind
        if kind is None or now - self.start < SLOW_WARMUP_S:
            self.since, self.rates = None, []
            return None
        if self.since is None:
            self.since = now
        self.rates.append(hz)
        if now - self.since < SLOW_FOR_S:
            return None
        self.fired = True
        self.kind = kind
        r = sorted(self.rates)
        return r[len(r) // 2]

# Our keys in the page (formatted with KEYS, SIM_KEYS, the simulator host as JSON; tests run it under node).
KEY_JS = r"""const K=%s,KS=%s,SH=%s;
addEventListener('keydown',e=>{if(e.ctrlKey||e.altKey||e.metaKey)return;const t=e.composedPath()[0]||e.target;
 if(t&&(t.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName||'')))return;
 let k=location.hostname===SH?KS[(e.shiftKey?'Shift+':'')+e.code]:K[e.code];if(!k)return;
 if(k[0]==='+')k=k.slice(1);else{e.preventDefault();e.stopImmediatePropagation()}
 try{window.__gglKey(k)}catch(_){}},true);"""


def key_js_args():
    """The KEY_JS format arguments: our key maps and the simulator host, as JSON."""
    return (json.dumps(KEYS), json.dumps(SIM_KEYS), json.dumps(sites.SIM_HOST))


# The session's page script (before the site's own): drawn-frame log, our keys, every media element that plays
# (DeoVR's video is not in the DOM), and the pointer hidden after IDLE_S without mouse input in full screen (the
# sites hide their bars and pointer the same way; this covers a player that keeps its own cursor style).
PAGE_JS = r"""(()=>{if(window.__gglLat)return 1;
const V=window.__gglVids=new Set(),P=HTMLMediaElement.prototype.play;
HTMLMediaElement.prototype.play=function(){V.add(this);return P.apply(this,arguments)};
""" + videoq.MIME_JS + r"""
const st=document.createElement('style');st.textContent=':root.__gglIdle,:root.__gglIdle *{cursor:none!important}';
let it=0;const idle=()=>{const f=document.fullscreenElement;if(!f)return;
 (document.head||document.documentElement).appendChild(st);document.documentElement.classList.add('__gglIdle');
 f.style.setProperty('cursor','none','important');f.__gglCur=1};
const wake=()=>{clearTimeout(it);document.documentElement.classList.remove('__gglIdle');
 const f=document.fullscreenElement;if(f&&f.__gglCur){f.style.removeProperty('cursor');f.__gglCur=0}it=setTimeout(idle,%d)};
addEventListener('mousemove',wake,true);document.addEventListener('fullscreenchange',wake);
const L={pend:null,used:null,d:[],fi:[],pg:[],last:0,n:0,tk:0};L.mark=t=>{L.pend=t;
 L.pg.push(performance.timeOrigin+performance.now()-t);if(L.pg.length>4000)L.pg.splice(0,2000)};
const f=ts=>{const now=performance.timeOrigin+performance.now();
 if(L.used!==null){L.d.push(now-L.used);L.used=null;if(L.d.length>4000)L.d.splice(0,2000)}
 if(L.pend!==null){L.used=L.pend;L.pend=null}
 if(L.last){L.fi.push(ts-L.last);if(L.fi.length>240)L.fi.shift()}L.last=ts;L.n++;requestAnimationFrame(f)};
requestAnimationFrame(f);
L.take=()=>{const d=L.d,pg=L.pg,nf=L.n-L.tk;L.tk=L.n;L.d=[];L.pg=[];const s=L.fi.slice().sort((a,b)=>a-b);
 return {d,pg,fi:s.length?s[s.length>>1]:0,n:nf,now:performance.timeOrigin+performance.now(),href:location.href}};
window.__gglLat=L;""" + KEY_JS + "return 1})()"

def start_url(target):
    """'deovr' | 'youtube' | URL -> the URL the browser opens."""
    t = (target or 'deovr').strip()
    if t.lower() in START_URLS:
        url = START_URLS[t.lower()]
    elif re.match(r'^(https?://|about:|file:)', t, re.I):
        url = t
    elif re.fullmatch(r'[\w.-]+\.[a-z]{2,}(/\S*)?', t, re.I):
        url = 'https://' + t
    else:
        raise ValueError('web360: the start must be deovr, youtube or a web address, not %r' % target)
    return deovr_utm(url)       # the one place the 360 session's start address gets the owner's marks


# Owner's requirement (lead 22): a DeoVR address the 360 session opens says where the visit came from.
DEOVR_UTM = 'utm_source=shramko_goggles_link&utm_medium=app&utm_campaign=web360'


def deovr_utm(url):
    """`url` with `DEOVR_UTM` added when its host is deovr.com or a subdomain of it and it carries no `utm_*`
    parameter; every other address (other hosts, look-alikes, already marked) is returned byte for byte.
    Path, existing query and fragment are kept as they are."""
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname or ''
    except ValueError:
        return url
    if parts.scheme.lower() not in ('http', 'https') or '\\' in url:
        return url
    if host != 'deovr.com' and not host.endswith('.deovr.com'):
        return url
    if any(p.split('=', 1)[0].lower().startswith('utm_') for p in parts.query.split('&')):
        return url
    base, hash_, frag = url.partition('#')
    if '?' not in base:
        base += '?'
    elif not base.endswith(('?', '&')):
        base += '&'
    return base + DEOVR_UTM + hash_ + frag


def read_pose(source):
    """(yaw, pitch, roll, identity) from a callable or a mapping with 'pose' (the sender's stats); None if none yet.
    A pose is a dict with yaw/pitch/roll in degrees (ep_protocol.parse_pose) or a (yaw, pitch, roll) sequence."""
    p = source() if callable(source) else source.get('pose')
    if p is None:
        return None
    if isinstance(p, dict):
        return float(p['yaw']), float(p['pitch']), float(p.get('roll') or 0.0), p
    return float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0, p


def p95(values):
    v = sorted(values)
    return v[min(len(v) - 1, int(math.ceil(0.95 * len(v))) - 1)] if v else None


def monitor_notice(frame_ms):
    """The calm line when the browser draws below 60 Hz (the monitor's rate), else None."""
    if not frame_ms or frame_ms <= 0:
        return None
    hz = 1000.0 / frame_ms
    if hz >= CALM_HZ:
        return None
    return ('web360: this monitor shows %d frames a second; head turns look smoother at 60 Hz or more '
            '(Windows display settings, refresh rate).' % round(hz))


def quality_label(width, height=0):
    """Width of the 360 video -> '8K' | '6K' | '5K' | '4K' | '<h>p'."""
    for w, name in ((7680, '8K'), (5760, '6K'), (5120, '5K'), (3840, '4K')):
        if width >= w * 0.95:
            return name
    return '%dp' % height if height else ''


def monitor_args(monitor):
    """Window placement for a monitor given as {'left','top','width','height'} or (x, y, w, h)."""
    if not monitor:
        return []
    if isinstance(monitor, dict):
        x, y, w, h = (int(monitor[k]) for k in ('left', 'top', 'width', 'height'))
    else:
        x, y, w, h = (int(v) for v in monitor)
    return ['--window-position=%d,%d' % (x, y), '--window-size=%d,%d' % (w, h)]


class Web360Session:
    """See the module text and the plan's "Stage 4 contract". `start()` returns at once; `stop()` never raises."""

    def __init__(self, target, pose, monitor=None, view_deg=DEFAULT_VIEW_DEG, say=print, *, headless=False,
                 profile_dir=None, exe=None, direct=True, window_size=None, status_every=STATUS_EVERY_S,
                 pose_event=None, pose_meta=None, lat_meta=None, run_dir=None, predict_ms=None, stream_stats=None,
                 refresh_hz=None):
        self.url = start_url(target)
        self.pose_source = pose
        self.refresh_hz = refresh_hz        # u164-q Q2b: `refresh_hz()` -> the screen's refresh in Hz or None (unknown)
        self.stream_stats = stream_stats    # u164-q Q2: `stream_stats()` -> the sender's stats dict (send_fps, paused)
        # `lat_meta()` -> (latency.FrameJoin, its lock) of the stream, or None; a mapping source carries 'latency'
        self.lat_meta = lat_meta
        self.run_dir = run_dir
        self.page_ms = collections.deque(maxlen=3000)   # our send -> page receives the pose (page clock)
        self.pose_rx = collections.deque(maxlen=3000)   # (t_dev_us, PC receive us) of sent poses: pose->pc
        self._pose_log = None
        self._offset_ok = False
        # `pose_event`: set by reader_loop on each new pose; `pose_meta()` -> (sequence number, perf_counter time).
        # A mapping source (the sender's stats) carries both itself ('pose_event', 'pose_seq', 'pose_pt').
        self.pose_event, self.pose_meta = pose_event, pose_meta
        self.monitor = monitor
        self.view = max(VIEW_LIMITS[0], min(VIEW_LIMITS[1], float(view_deg)))
        self._say = say
        self.headless, self.exe, self.direct = headless, exe, direct
        self.profile_dir = profile_dir or os.path.join(
            os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'ShramkoGogglesLink', 'web360-profile')
        self.window_size = window_size
        self.status_every = status_every
        self.browser = self.cdp = self.adapter = None
        self.state = 'off'
        self.site = self.quality = ''
        self.view_shown = None
        self.pose_map = sites.PoseMap()
        self.draw_ms = collections.deque(maxlen=3000)
        self.sent = collections.deque(maxlen=6000)      # (page ms, site yaw, site pitch) for the tests
        self.sent_pt = collections.deque(maxlen=6000)   # perf_counter of each send (rate in the status line)
        self.pose_age_ms = collections.deque(maxlen=3000)   # pose received -> sent, when the source stamps it
        self.skipped = 0                # newer pose came before an older one was sent: the older one never goes
        self.held = 0                   # poses not sent because the page had not answered (slow or stuck page)
        self._pump_thread = None
        self._pump_stop = threading.Event()
        self._ad_url = None             # page where an advertisement stopped head tracking
        self.frame_ms = 0.0
        self.lines = []
        self._stop = threading.Event()
        self._thread = None
        self._alive = False
        self._keys = collections.deque(maxlen=KEYS_QUEUED_MAX)   # a page calling __gglKey in a loop: newest only
        self._nav = None
        self._offset_ms = 0.0
        self._last_pose = None
        self._head = (0.0, 0.0, 0.0)
        self._engaged_at = 0.0
        self._engaged_url = None
        self.fs = False                 # the player is full screen (checked: page state and canvas == screen)
        self.fs_check = None            # the last full-screen check (sites.FS_STATE), for tests and the log
        self._fs_declined = None        # page where the user left full screen: not reopened there
        self._fs_retry_at = 0.0         # DeoVR: next automatic full-screen attempt after a failed one
        self._fs_said = None            # DeoVR: page where DEOVR_FS_LINE was said
        self._close_lock = threading.Lock()
        self._dm = None                 # the deadman that holds self._exit_browser (fix 21 D2)
        self.step = posestep.from_env(say=self.say)    # TEST ONLY, environment variable only (posestep.py)
        # stage L3: the pose ahead by the delay; None = predict.PREDICT_DEFAULT (the one place of the default)
        self.predict = predict.Predict(predict.PREDICT_DEFAULT if predict_ms is None else predict_ms, say=self.say)
        self._honest_said = False
        self.gpu_name = None            # u164-q Q1b: the GPU the page draws on (browser.gpu_summary), None = unknown
        self.slow = SlowDraw()          # u164-q Q2: once per session
        self.media = videoq.MediaFacts()    # u164-vq VQ1b: decoder facts (CDP Media events, any thread)
        self._vq = None                 # u164-vq VQ1: the measuring schedule of the engaged 360 video

    # ---- public ----

    @property
    def alive(self):
        return self._alive

    def say(self, line):
        self.lines.append(line)
        try:
            self._say(line)
        except Exception:
            pass

    def start(self):
        """Open the browser and run. False (with one line) when neither Chrome nor Edge is installed."""
        if self._thread:
            return self._alive
        self.exe = self.exe or wb.find_browser()
        if not self.exe:
            self.say('web360: Google Chrome or Microsoft Edge is needed for 360 sites; install Chrome and start again.')
            return False
        self._alive = True
        self._thread = threading.Thread(target=self._run, name='web360', daemon=True)
        self._thread.start()
        return True

    def stop(self, timeout=15.0):
        """Close the browser and end the thread. Safe to call twice, before start and after the window closed."""
        self._stop.set()
        try:
            if self._thread and self._thread is not threading.current_thread():
                self._thread.join(timeout)
                if self._thread.is_alive():
                    # the thread is stuck: no browser of ours may outlive the program (daemon thread dies at exit)
                    for pid in wb.process_ids_with_profile(self.profile_dir):
                        wb.Browser._kill_tree(pid)
        except Exception:
            pass
        self._shutdown()

    # ---- thread ----

    def _launch(self):
        extra = [] if self.headless else ['--start-fullscreen'] + monitor_args(self.monitor)
        self.browser = wb.Browser.launch(self.profile_dir, url='about:blank', headless=self.headless, exe=self.exe,
                                         window_size=self.window_size, extra_args=extra, stop=self._stop)
        self._hand_browser_to_deadman()
        if self.browser.left_ended:
            self.say('web360: ended %d browser process(es) of ours left by an earlier run that was killed'
                     % self.browser.left_ended)
        if self.browser.profile_note:
            self.say('web360: could not mark the last browser exit clean (%s); Chrome may offer to restore pages, '
                     'close that box with its X.' % self.browser.profile_note)
        taken, ignored = getattr(self.browser, 'tester_switches', []), getattr(self.browser, 'tester_ignored', [])
        if taken or ignored:
            self.say('web360: tester browser switches from %s: %s%s' % (
                wb.TESTER_SWITCHES_ENV, ' '.join(taken) or 'none',
                ('; ignored (not allowed): ' + ' '.join(ignored)) if ignored else ''))
        self._connect()
        self.cdp.send('Page.navigate', {'url': self.url}, timeout=10.0)
        self._focus_page()
        # u164-q Q1b: once per browser start, beside the start (the GPU info may take seconds; its own connection)
        threading.Thread(target=self._log_gpu, args=(self.browser,), name='web360-gpu', daemon=True).start()

    def _log_gpu(self, browser):
        """One line `web360 gpu: <vendor> <device> <driver> (<renderer>)`; any failure is `web360 gpu: unknown
        (<reason>)` and never touches the session. Nothing is said once the session stops."""
        try:
            fn = getattr(browser, 'system_info', None)
            if fn is None:
                line, name = wb.GPU_LINE % 'unknown (this browser object gives no GPU info)', None
            else:
                line, name = wb.gpu_summary(fn(timeout=wb.GPU_INFO_S))
        except Exception as e:  # noqa: BLE001
            line, name = wb.GPU_LINE % ('unknown (%s: %s)' % (type(e).__name__, str(e)[:80])), None
        self.gpu_name = name
        if not self._stop.is_set():
            self.say(line)

    def _hand_browser_to_deadman(self):
        """Fix 21 D2: every dead-man exit (window close, Ctrl+Break, SIGTERM) ends our browser as its last step:
        after the goggles' stop request and the display restore, inside its deadline. Only a --web360 session has
        a Web360Session, so nothing is registered without --web360; the session's own end takes it back."""
        current = getattr(sys.modules.get('deadman'), 'current', None)
        try:
            dm = current() if current else None
        except Exception:  # noqa: BLE001
            dm = None
        if dm is None:
            return
        with self._close_lock:
            self._dm = dm
        dm.add_before_exit(self._exit_browser, last=True)

    def _release_deadman(self):
        dm, self._dm = self._dm, None
        if dm is not None:
            dm.remove_before_exit(self._exit_browser)

    def _exit_browser(self):
        b = self.browser
        if b is not None:
            b.end_now()

    def _focus_page(self):
        """Keyboard focus to the page. A window started with a URL by CDP keeps the focus in its own frame (the
        location bar): `document.hasFocus()` is false although the window is the Windows foreground window, and
        Chrome then refuses element full screen ('TypeError: not granted', probe 2026-12-04 01:20, visible) and our
        keys never reach the page. `Page.bringToFront` gives the page the focus (the next request: 'ok')."""
        try:
            self.cdp.send('Page.bringToFront', timeout=3.0)
        except cdp_ws.CDPError:
            pass

    def _connect(self):
        c = self.browser.connect_page()
        self.cdp = c
        c.listeners.append(self._on_event)
        c.send('Page.enable', timeout=5.0)
        c.send('Runtime.enable', timeout=5.0)
        c.send('Runtime.addBinding', {'name': '__gglKey'}, timeout=5.0)
        js = PAGE_JS % ((IDLE_S * 1000,) + key_js_args())
        c.send('Page.addScriptToEvaluateOnNewDocument', {'source': js}, timeout=5.0)
        try:
            c.evaluate(js, timeout=5.0)
        except cdp_ws.CDPError:
            pass
        try:
            c.send('Media.enable', timeout=MEDIA_ENABLE_S)
            self.media.enabled = True
        except Exception:  # noqa: BLE001 - u164-vq VQ1b: a browser without the Media domain gives no decoder facts
            self.media.enabled = False

    def _on_event(self, m):
        meth = m.get('method')
        if meth == 'Runtime.bindingCalled' and m['params'].get('name') == '__gglKey':
            self._keys.append(m['params'].get('payload'))
        elif meth == 'Page.frameNavigated' and not m['params']['frame'].get('parentId'):
            self._nav = ('new', m['params']['frame'].get('url', ''))      # new document (also a reload)
        elif meth == 'Page.navigatedWithinDocument':
            self._nav = ('same', m['params'].get('url', ''))
        elif isinstance(meth, str) and meth.startswith('Media.'):
            self.media.feed(meth, m.get('params'))

    def _run(self):
        try:
            self._launch()
            self.state = 'search'
            self._loop()
        except Exception as e:
            if not self._stop.is_set():
                self.say('web360: stopped (%s)' % str(e)[:200])
        finally:
            self._alive = False
            self._shutdown()

    def _loop(self):
        """Control thread; the pose pump runs beside it for as long as this loop runs."""
        self._pump_stop.clear()
        self._pump_thread = threading.Thread(target=self._pump, name='web360-pose', daemon=True)
        self._pump_thread.start()
        try:
            self._control()
        finally:
            self._pump_stop.set()
            self._pump_thread.join(2.0)

    def _control(self):
        next_poll = next_status = 0.0
        self._engaged_url = None
        said = set()
        answer_at = time.perf_counter()     # D9: the page's last answer to the adapter's poll
        err_said = stall_said = False
        while not self._stop.is_set():
            now = time.perf_counter()
            if self.cdp.dead and not self._reconnect():
                self.say('web360: browser window closed; 360 mode off.')
                return
            self._drain()
            while self._keys and not self._stop.is_set():
                self._key(self._keys.popleft())
            if self._nav is not None:
                (kind, url), self._nav = self._nav, None
                if kind == 'new':
                    err_said = False            # a reload or a new page: a new error is said again
                if self.state == 'track' and kind == 'same' and (
                        _same_page(url, self._engaged_url) or self.site == sites.SIM_SITE and sites.sim_page(url)):
                    # a hash change by the player itself; the simulator rewriting its own address (history.
                    # replaceState for a scene, ?course=, ?room=) is the same page: no re-engage, no new yaw zero
                    pass
                elif self.state == 'track':
                    self._disengage()
                    next_poll = 0.0
            if now >= next_poll:
                next_poll = now + POLL_S
                try:
                    # a half-loaded page can look like another site's player: detect only a loaded page
                    info = self.cdp.evaluate("document.readyState==='complete'?%s:{site:null}" % sites.DETECT,
                                             timeout=3.0) or {'site': None}
                    answer_at, stall_said = time.perf_counter(), False
                except cdp_ws.CDPError:
                    info = {'site': None, 'error': True}
                    if (not stall_said and time.perf_counter() - answer_at >= STALL_S
                            and self.browser.proc.poll() is None and not self.cdp.dead):
                        stall_said = True
                        self.say(PLAYER_STALL_LINE)
                if info.get('player_error') and not err_said:
                    err_said = True
                    self.say(PLAYER_ERROR_LINE)
                wait = AD_LINE if info.get('ad') else CONSENT_LINE if info.get('consent') else None
                if wait is None and self.state == 'search' and info.get('site') == 'deovr' \
                        and not info.get('playing'):
                    wait = PLAY_LINE            # DeoVR's player takes the view and the hook only while playing
                if wait:
                    if self.state == 'track' and wait != PLAY_LINE:
                        if wait == AD_LINE:
                            self._ad_url = self._engaged_url    # back on this page: "on again", not a 2nd line
                        self._disengage()
                    if wait not in said:
                        self.say(wait)
                        said.add(wait)
                elif self.state == 'search' and info.get('site'):
                    said.clear()
                    self._engage(info.get('site'))
                    next_status = time.perf_counter() + self.status_every
                elif self.state == 'track' and info.get('site') != self.site and not info.get('error'):
                    self._disengage()
                elif self.state == 'track' and self.fs and not info.get('fs') and not info.get('error'):
                    self.fs = False             # the user left full screen (Esc): do not fight him
                    self._fs_declined = self._engaged_url
                    self.say(SIM_FS_LEFT_LINE if self.site == sites.SIM_SITE else FS_LEFT_LINE)
                    self.say(self._fs_left_facts())
                elif (self.state == 'track' and self.site == sites.SIM_SITE and not self.fs and info.get('fs')
                      and not info.get('error')):
                    self.fs = True              # the simulator's own F put it back in full screen (lead 31, G8)
                if self.state == 'track':
                    self._pull()
                    self._video_tick(time.perf_counter())
            if self.state == 'track' and now >= next_status:
                next_status = now + self.status_every
                self.say(self.status_line())
                self.say(self.lat_line())
                self._predict_update()
                if self.site == 'youtube' and now - self._engaged_at < QUALITY_RETRY_S:
                    self._youtube_quality()
            self._stop.wait(0.01 if self.state == 'track' else 0.02)

    def _pump_wait(self):
        """Wait for the next pose: on the event of reader_loop, else a short poll. Returns at stop."""
        ev = self.pose_event
        if ev is None and isinstance(self.pose_source, dict):
            ev = self.pose_source.get('pose_event')
        if ev is not None:
            ev.wait(PUMP_WAIT_S)
            ev.clear()          # cleared before the read: a pose arriving now sets it again, none is missed
        else:
            time.sleep(PUMP_POLL_S)

    def _pose_meta(self):
        try:
            if self.pose_meta is not None:
                return self.pose_meta() or (None, None)
            if isinstance(self.pose_source, dict):
                return self.pose_source.get('pose_seq'), self.pose_source.get('pose_pt')
        except Exception:
            pass
        return None, None

    def _pump(self):
        try:
            self._pump_run()
        finally:
            log, self._pose_log = self._pose_log, None
            if log is not None:
                try:
                    log.close()
                except OSError:
                    pass
            if self.step is not None:
                self.step.close()       # Caps Lock as it was, also after an exception

    def _pump_run(self):
        """Pose pump: each new pose goes to the page as soon as it arrives. No call that waits for the page runs
        here (those are the control thread's); `adapter.set` only writes to the socket. Ends quietly at stop."""
        gap = 1.0 / POSE_HZ_MAX
        last_seq = None
        last_send = 0.0
        hold = False
        while not (self._stop.is_set() or self._pump_stop.is_set()):
            if hold:
                time.sleep(PUMP_POLL_S)     # waiting for the page's answer, not for a pose
            else:
                self._pump_wait()
            hold = False
            a = self.adapter
            if self.state != 'track' or a is None:
                last_seq = None
                self.predict.reset()        # no prediction from the poses before a pause (lost page, advert)
                continue
            try:
                n, oldest = a.cdp.inflight() if hasattr(a.cdp, 'inflight') else (0, 0.0)
            except Exception:
                n, oldest = 0, 0.0
            if n >= MAX_INFLIGHT and oldest < STUCK_S:
                self.held += 1          # the page has not answered: no queue; the newest pose goes when it does
                hold = True
                continue
            seq, pt = self._pose_meta()
            p = read_pose(self.pose_source)
            if p is None or p[3] is self._last_pose:    # not new (`_last_pose = None` forces a send)
                continue
            wait = gap - (time.perf_counter() - last_send)
            if wait > 0:
                time.sleep(wait)        # only a source faster than POSE_HZ_MAX; then the newest pose
                seq, pt = self._pose_meta()
                p = read_pose(self.pose_source) or p
            if seq is not None and last_seq is not None and seq - last_seq > 1:
                self.skipped += seq - last_seq - 1
            real, edge = p, False
            if self.step is not None:   # TEST ONLY: the square wave goes instead of the head, on the pose's beat
                p, edge = self.step.pose()
            try:
                if self._send(p, a, pt) is False:
                    self._last_pose = real[3]
                    continue        # not a number: not sent (the page sees a gap)
            except Exception:
                continue            # adapter closed under us (disengage, reconnect): the control thread decides
            last_send = time.perf_counter()
            if edge:
                t = self.step.edge(last_send)
                self.say('web360 step: edge %d yaw %.1f at perf_counter %.6f s' % (len(self.step.edges), p[0], t))
            self._last_pose = real[3]
            if pt is not None:
                self.pose_age_ms.append((last_send - pt) * 1000.0)
            self._stamp_pose(real[3], pt, last_send)
            last_seq = seq

    def _stamp_pose(self, ident, pt, t_send):
        """pose->pc sample (goggles time, PC receive time) and the pose log line (run dir only)."""
        t_dev = ident.get('t_dev_us') if isinstance(ident, dict) else None
        if t_dev is None or pt is None:
            return
        self.pose_rx.append((t_dev, pt * 1e6))
        if self.run_dir and self._pose_log is None:
            try:
                self._pose_log = open(os.path.join(self.run_dir, POSE_LOG), 'a', encoding='utf-8', newline='')
                self._pose_log.write('t_dev_us,t_pc_rx_us,t_pc_send_us,yaw,pitch,roll\n')
            except OSError:
                self.run_dir = None     # no log, no second try
                return
        if self._pose_log is not None:
            self._pose_log.write('%d,%.1f,%.1f,%.4f,%.4f,%.4f\n' % (
                t_dev, pt * 1e6, t_send * 1e6, ident.get('yaw', 0.0), ident.get('pitch', 0.0),
                ident.get('roll') or 0.0))

    def _reconnect(self):
        """The page connection died: a page of our browser still open -> attach to it; else the window is closed."""
        if self.browser.proc.poll() is not None:
            return False
        end = time.monotonic() + 3.0
        while time.monotonic() < end and not self._stop.is_set():
            try:
                self._connect()
                self._disengage()
                return True
            except Exception:
                time.sleep(0.3)
        return False

    def _drain(self):
        q = self.cdp.events
        try:
            while True:
                q.get_nowait()
        except Exception:
            pass

    # ---- engage / disengage ----

    def _engage(self, site=None):
        try:
            url = self.cdp.evaluate('location.href', timeout=3.0)
            declined = _same_page(url, self._fs_declined)
            if not declined:
                self._fs_declined = None
            self.fs = False
            if site == 'deovr':
                # full screen first: a stable layout (the canvas is the screen, the page cannot scroll) for the view
                # wheel and the direct hook's self-check (live 2026-12-04: the bar and the canvas moved while loading;
                # without full screen the wheel scrolled the page). No wheel before full screen is confirmed.
                if not declined and time.monotonic() >= self._fs_retry_at:
                    self.site = site
                    self.fs = self._fullscreen()
                    self.site = ''
                    self._fs_retry_at = time.monotonic() + FS_RETRY_S
                if not self.fs:
                    if not _same_page(url, self._fs_said):
                        self._fs_said = url
                        self.say(DEOVR_FS_LINE)
                    return
            a, notice, info = sites.open_adapter(self.cdp, direct=self.direct, say=self.say)
        except cdp_ws.CDPError as e:
            self.say('web360: the player is not ready (%s); trying again' % str(e)[:120])
            return
        if a is None:
            return
        self.adapter, self.site = a, info['site']
        self.engage_info = info         # detect + DeoVR self-check result, for the log and the tests
        d = info.get('direct') or {}
        if d:
            c = d.get('check') or {}
            self.say('web360: deovr direct hook %s (found %s, %s deg -> %s, error %s, canvas %s / %s, try %d)%s'
                     % ('passed' if 'reason' not in d else 'NOT used', d.get('found'), c.get('cmd'), c.get('meas_deg'),
                        c.get('err_deg'), (d.get('canvas') or {}).get('px'), (d.get('canvas_after') or {}).get('px'),
                        len(d.get('attempts') or ()), '' if 'reason' not in d else ': %s; gyroscope path' % d['reason']))
        if notice:
            self.say('web360: ' + notice)
        try:
            if self.site == 'deovr':
                self.quality = sites.deovr_quality_top(self.cdp, proof.canvas_rect(self.cdp)) or ''
            elif self.site == 'youtube':
                self._youtube_quality()
            if self.site in ('youtube', sites.SIM_SITE) and not declined:
                self.fs = self._fullscreen()
            elif self.site == 'deovr' and not declined:
                self.fs = self._fs_state_ok()
            self._apply_view(quiet=True)
            self._park_pointer()
        except cdp_ws.CDPError as e:
            self.say('web360: setting up the player failed (%s); trying again' % str(e)[:120])
            self._disengage()
            return
        p = (0.0,) if self.step is not None else read_pose(self.pose_source)    # the step wave is centred on 0
        if p and math.isfinite(p[0]):
            self.pose_map.recentre(p[0])        # yaw only: the goggles may still lie on the desk (pitch zero: R)
        self._engaged_url = url
        self._engaged_at = time.perf_counter()
        self._last_pose = None
        self.draw_ms.clear()
        self.state = 'track'
        # u164-vq VQ1: every engage (a new video, back after an advertisement) measures again
        self._vq = videoq.Measure(time.perf_counter()) if self.site in VIDEO_SITES else None
        again, self._ad_url = _same_page(url, self._ad_url), None
        if again:
            self.say(AD_AGAIN_LINE)
            return
        fs = ('' if self.fs else '; full screen off (B)' if declined
              else "; full screen did not open: press B or the player's full-screen button")
        if self.site == sites.SIM_SITE:         # B is the simulator's feedback form there; F is its full screen
            self.say(SIM_ON_LINE % ('' if self.fs else '; full screen off (F)' if declined
                                    else "; full screen did not open: press F in the simulator"))
        else:
            self.say('web360: %s 360 player found; head tracking on (%s, view %d deg%s). %s'
                     % (self.site, self.quality or 'quality ?', round(self.view_shown), fs, KEYS_LINE))
        if HONEST_NOTICE and not self._honest_said:
            self._honest_said = True
            self.say(HONEST_LINE)
        self._predict_update()

    def _predict_update(self):
        """Stage L3: the horizon from the measured chain (one line at the first call and on a change > 5 ms)."""
        try:
            chain, missing = self.lat_chain()
        except Exception:
            chain, missing = 0.0, list(LAT_HOPS)
        self.predict.update(chain, missing, self.frame_ms)

    def _disengage(self):
        a, self.adapter = self.adapter, None
        if self._vq is not None and self.cdp is not None:
            try:
                self.cdp.send_nowait('Runtime.evaluate', {'expression': videoq.STOP_JS})   # the page forgets the video
            except Exception:  # noqa: BLE001 - a dead page has nothing to forget
                pass
        self._vq = None
        self.state = 'search'           # the pump stops before the adapter closes
        if a:
            try:
                a.close()
            except Exception:
                pass
        self.site = ''

    def _video_tick(self, now):
        """u164-vq VQ1: the next step of measuring the engaged video, at most one page call (start or read a
        window); a reading -> one log line `web360 video: ...`. The pose pump is its own thread and never waits for
        this; a page that does not answer is a failed try, never an error."""
        vq = self._vq
        step = vq.due(now) if vq is not None else None
        if step is None:
            return
        try:
            r = self.cdp.evaluate(videoq.START_JS if step == 'start' else videoq.READ_JS, timeout=3.0)
        except cdp_ws.CDPError:
            vq.failed(now)
            return
        except Exception as e:  # noqa: BLE001 - measuring never stops the 360 session
            self._vq = None
            self.say('web360 video: not measured (%s)' % str(e)[:80])
            return
        try:
            ln = vq.started(now, r) if step == 'start' else vq.read(now, r, self.media, self.quality)
        except Exception as e:  # noqa: BLE001 - a reading we cannot parse stops measuring this video, nothing else
            self._vq = None
            self.say('web360 video: not measured (%s)' % str(e)[:80])
            return
        if ln:
            self.say(ln)

    def _youtube_quality(self):
        try:
            self.adapter.quality_top()
            v = self.cdp.evaluate("(()=>{const v=document.querySelector('#movie_player video');"
                                  "return v?[v.videoWidth,v.videoHeight]:[0,0]})()", timeout=3.0) or [0, 0]
            self.quality = quality_label(*v) or self.quality
        except cdp_ws.CDPError:
            pass

    def _fullscreen(self):
        """The player's own full screen (YouTube button, DeoVR bar's last button): first the button's `.click()` as
        a user gesture, then (fallback) a trusted mouse click on it. True only when the page reports full screen AND
        the player's canvas is as large as the screen (`self.fs_check`)."""
        self.fs_check = self.cdp.evaluate(sites.FS_STATE, timeout=3.0)
        if self.fs_check and self.fs_check['ok']:
            return True
        self._focus_page()          # the user may have clicked into the location bar since
        for gesture in (True, False):
            rect = proof.canvas_rect(self.cdp)      # None: no visible canvas (review 31 m4: no TypeError)
            if rect:
                self.cdp.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': rect['x'] + rect['w'] / 2,
                                                           'y': rect['y'] + rect['h'] / 2}, timeout=3.0)
                time.sleep(0.3)
            if self.site in ('youtube', sites.SIM_SITE):
                self.adapter.fullscreen(gesture)
            elif rect:
                sites.deovr_fullscreen(self.cdp, rect, gesture)
            else:
                return False            # DeoVR's bar button is found from the canvas: nothing to press
            end = time.monotonic() + 3.0
            while time.monotonic() < end:
                self.fs_check = self.cdp.evaluate(sites.FS_STATE, timeout=3.0) or {}
                self.fs_check['gesture'] = gesture
                if self.fs_check['ok']:
                    return True
                time.sleep(0.1)          # the canvas takes the new size on the next frames
            if self.fs_check.get('fs'):
                return False             # full screen but the picture does not fill it: a second press would leave
        return False

    def _fs_state_ok(self):
        self.fs_check = dict(self.cdp.evaluate(sites.FS_STATE, timeout=3.0) or {}, gesture=(self.fs_check or {}).get(
            'gesture'))
        return bool(self.fs_check.get('ok'))

    def _park_pointer(self):
        """Our synthetic pointer goes to the middle of the picture and stays: the site hides its bar and pointer."""
        rect = proof.canvas_rect(self.cdp)
        if not rect:
            return                  # no visible canvas: nothing to park on (review 31 m4)
        self.cdp.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': rect['x'] + rect['w'] / 2 + 1,
                                                   'y': rect['y'] + rect['h'] / 2}, timeout=3.0)

    def _apply_view(self, quiet=False):
        rect = proof.canvas_rect(self.cdp)
        if self.site == 'deovr' and not self.fs:
            # the wheel would scroll the page: the view is set again when full screen opens (B)
            if not quiet:
                self.say(DEOVR_FS_LINE)
            self.view_shown = self.view_shown or self.adapter.hfov(rect)
            return
        lo, hi = self.adapter.view_range(rect)
        want = self.view
        got = self.adapter.set_view(max(lo, min(hi, want)), rect)
        if want < lo - 0.05 or want > hi + 0.05:
            self.say('web360: %s cannot show %s %.0f degrees; showing %.1f.'
                     % (self.site, 'less than' if want < lo else 'more than', want, got))
            self.view = got
        elif not quiet:
            self.say('web360: view %.0f degrees%s' % (got, ' (1:1)' if abs(got - GOGGLES_HFOV_DEG) < 0.05 else ''))
        self.view_shown = got
        self._last_pose = None       # the next pose is sent even if the head is still

    # ---- pump ----

    def _send(self, p, adapter=None, pt=None):
        """One pose to the page. False (nothing sent) for a pose that is not a number (review 31 m2: a NaN pitch
        was clamped to +90, head straight up): the page sees a gap, which the simulator's contract reads as no
        tracking; the yaw zero (R) keeps the last real head yaw."""
        yaw, pitch, roll, ident = p
        self._last_pose = ident
        if not all(map(math.isfinite, (yaw, pitch, roll))):
            return False
        self._head = (yaw, pitch, roll)
        if self.step is None and isinstance(ident, dict):     # the test-only step wave goes raw
            age = (time.perf_counter() - pt) * 1000.0 if pt is not None else None
            yaw, pitch, roll = self.predict.pose(yaw, pitch, roll, ident.get('t_dev_us'), age)
        sy, sp, sr = self.pose_map.site(yaw, pitch, roll)
        if not all(map(math.isfinite, (sy, sp, sr))):
            return False
        t = time.time() * 1000.0 + self._offset_ms     # page clock (epoch ms) for the page's draw log
        (adapter or self.adapter).set(sy, sp, sr, extra='window.__gglLat&&__gglLat.mark(%.3f)' % t)
        self.sent.append((t, sy, sp))
        self.sent_pt.append(time.perf_counter())
        return True

    def _pull(self):
        """Drawn-frame times and the frame interval from the page; re-measures the page clock offset."""
        try:
            t0 = time.time() * 1000.0
            r = self.cdp.evaluate('window.__gglLat?__gglLat.take():null', timeout=3.0)
            t1 = time.time() * 1000.0
        except cdp_ws.CDPError:
            return
        if not r:
            return
        if self._offset_ok:         # page hop only with a measured page clock offset at send time
            self.page_ms.extend(r.get('pg') or ())
        if t1 - t0 < 8.0:
            self._offset_ms = r['now'] - (t0 + t1) / 2.0
            self._offset_ok = True
        self.draw_ms.extend(r['d'])
        if r['fi'] and not self.frame_ms:
            n = monitor_notice(r['fi'])
            if n:
                self.say(n)
        self.frame_ms = r['fi'] or self.frame_ms
        self._slow_check(r['fi'], fresh=r.get('n') != 0)     # u164-q m2: 0 new frames = no reading

    def _slow_check(self, fi, now=None, fresh=True):
        """Q2: one line when the page keeps drawing below SLOW_DRAW_HZ while the stream sends. `fresh` False: the page
        drew no frame since the last reading (hidden, minimized): the median is stale, so there is no reading at all
        (a long silence then counts as a gap)."""
        if not fresh:
            return
        hz = 1000.0 / fi if fi and fi > 0 else None
        n = self.slow.feed(time.perf_counter() if now is None else now, hz, self._stream_sending(), self._refresh())
        if n and self.slow.kind == 'refresh':
            self.say(SLOW_REFRESH_LINE % round(self._refresh() or n))
        elif n:
            self.say(SLOW_DRAW_LINE % (round(n), self.gpu_name or SLOW_GPU_UNKNOWN))

    def _refresh(self):
        """Q2b: the refresh rate of the screen the page is on (59..61 = 60); None = unknown or unreadable."""
        try:
            v = self.refresh_hz() if self.refresh_hz else None
            v = float(v) if v else None
        except Exception:  # noqa: BLE001
            return None
        return (60.0 if 59 <= v <= 61 else v) if v and v > 1 else None

    def _stream_sending(self):
        """The sender's stats (`stream_stats()`, else a mapping pose source): not paused and sending; none: True."""
        src = self.pose_source
        try:
            if self.stream_stats is not None:
                src = self.stream_stats()
        except Exception:  # noqa: BLE001
            src = None
        if not isinstance(src, dict):
            return True
        if src.get('paused'):
            return False
        fps = src.get('send_fps')
        return fps is None or fps > 0

    def _key(self, k):
        if k == 'predict':
            self.predict.toggle()
            self._last_pose = None
            return
        if k == 'recentre':
            # u164-pose: yaw AND pitch; the line keeps the head pitch from level (the goggles' offset, worn)
            self.pose_map.recentre(self._head[0], self._head[1])
            self._last_pose = None
            self.say('web360: centre reset (yaw and pitch; head pitch from level %.1f deg)' % self._head[1])
            return
        if k == 'fullscreen':
            self._fs_declined = None
            if self.state != 'track':
                self._fs_retry_at = 0.0         # DeoVR waiting for full screen: the next poll tries at once
                return
            if self.state == 'track':
                try:
                    self.fs = self._fullscreen()
                    if self.fs and self.site == 'deovr':
                        self._apply_view(quiet=True)    # the canvas has the screen's size now; the wheel is safe
                    self._park_pointer()
                except cdp_ws.CDPError:
                    self.fs = False
                self.say('web360: full screen on' if self.fs else "web360: full screen did not open; use the "
                         "player's full-screen button")
            return
        if k == 'narrow':
            self.view -= VIEW_STEP_DEG
        elif k == 'wide':
            self.view += VIEW_STEP_DEG
        elif k == 'one':
            self.view = GOGGLES_HFOV_DEG
        else:
            return
        self.view = max(VIEW_LIMITS[0], min(VIEW_LIMITS[1], self.view))
        if self.state == 'track':
            try:
                self._apply_view()
            except cdp_ws.CDPError:
                pass
        else:
            self.say('web360: view %.0f degrees (used when a 360 player opens)' % self.view)

    def status_line(self):
        y, p, _ = self._head
        rel = sites.wrap180(y - self.pose_map.yaw0)
        now = time.perf_counter()
        hz = sum(1 for s in list(self.sent_pt) if now - s <= 2.0) / 2.0
        d = p95(list(self.draw_ms)[-600:])
        age = p95(list(self.pose_age_ms)[-600:])
        return ('web360: %s %s | view %.0f | yaw %d pitch %d | pose %d Hz%s | draw p95 %s%s'
                % (self.site, self.quality or '?', self.view_shown or self.view, round(rel), round(p), round(hz),
                   ' (age p95 %.1f ms, skipped %d)' % (age, self.skipped) if age is not None else '',
                   '%.0f ms' % d if d is not None else '-',
                   '' if self.fs else ' | F full screen' if self.site == sites.SIM_SITE else ' | B full screen'))

    # ---- latency stage L1: hop by hop, one clock (perf_counter); never a guessed number ----

    def _join(self):
        try:
            if self.lat_meta is not None:
                return self.lat_meta() or (None, None)
            if isinstance(self.pose_source, dict):
                return self.pose_source.get('latency'), self.pose_source.get('lat_lock')
        except Exception:
            pass
        return None, None

    def lat_hops(self):
        """{hop: ms p95 or None}; 'draw' is (p50, p95). 'pose->pc' also gives its clock error in '_pose_err'."""
        h = dict.fromkeys(LAT_HOPS)
        tail = lambda q: list(q)[-600:]     # noqa: E731
        h['pump'] = p95(tail(self.pose_age_ms))
        h['page'] = p95(tail(self.page_ms))
        d = tail(self.draw_ms)
        if d:
            h['draw'] = (sorted(d)[len(d) // 2], p95(d))
        join, lock = self._join()
        if join is not None:
            try:
                if lock is not None:
                    with lock:
                        st, fit = join.stats(), join.clock.fit()
                else:
                    st, fit = join.stats(), join.clock.fit()
            except Exception:
                st, fit = {}, None
            h['cap->send'] = st.get('lat_a_p95_ms')
            h['send->push'] = st.get('lat_send_push_p95_ms')
            rx = tail(self.pose_rx)
            if fit is not None and rx:
                h['pose->pc'] = p95([(t_pc - fit.to_pc(t_dev)) / 1000.0 for t_dev, t_pc in rx])
                h['_pose_err'] = fit.rtt_min_us / 2000.0
        return h

    def lat_line(self, hops=None):
        """`web360 lat: pose->pc | pump | page | draw p50/p95 | cap->send | send->push` (ms p95, `?` unknown)."""
        return lat_line(self.lat_hops() if hops is None else hops)

    def lat_chain(self):
        """For stage L3: (sum of the measured hops in ms p95, [hops not measured in this run]). Draw counts its
        p95. Not in it: IMU sample -> bridge send is inside pose->pc only if t_dev_us is the sample time; the
        browser present and desktop composition (#7) and the panel (#12) are camera numbers, never here."""
        return lat_chain(self.lat_hops())

    def _fs_left_facts(self):
        """FS_LEFT: who took the full screen (page focus, visibility, the Windows foreground window)."""
        try:
            r = self.cdp.evaluate('({f:document.hasFocus(),v:document.visibilityState})', timeout=3.0) or {}
        except Exception:
            r = {}
        return ('web360 log: full screen left: page focus %s, visibility %s, foreground window %s'
                % (r.get('f', '?'), r.get('v', '?'), foreground_window()))

    def _shutdown(self):
        with self._close_lock:
            self._release_deadman()
            for obj in (self.cdp, self.browser):
                if obj is not None:
                    try:
                        obj.close()
                    except Exception:
                        pass


def _fmt(v):
    return '?' if v is None else '%.1f' % v


def lat_line(hops):
    """Status text of `lat_hops()`; `?` where a hop is not measured in this run (never an estimate)."""
    parts = []
    for k in LAT_HOPS:
        v = hops.get(k)
        if k == 'draw':
            parts.append('draw %s' % ('?' if not v else '%s/%s' % (_fmt(v[0]), _fmt(v[1]))))
        elif k == 'pose->pc' and v is not None and hops.get('_pose_err') is not None:
            parts.append('pose->pc %s+-%s' % (_fmt(v), _fmt(hops['_pose_err'])))
        else:
            parts.append('%s %s' % (k, _fmt(v)))
    return 'web360 lat: %s (ms p95; draw p50/p95)' % ' | '.join(parts)


def lat_chain(hops):
    """(sum of measured hops, ms p95, draw p95; [missing hops]) - see Web360Session.lat_chain."""
    total, missing = 0.0, []
    for k in LAT_HOPS:
        v = hops.get(k)
        if k == 'draw' and v:
            v = v[1]
        if v is None:
            missing.append(k)
        else:
            total += v
    return round(total, 2), missing


def foreground_window():
    """Title and class of the Windows foreground window, quoted, at most 60 characters; '?' elsewhere."""
    try:
        import ctypes
        u = ctypes.windll.user32
        h = u.GetForegroundWindow()
        if not h:
            return 'none'
        t, c = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(128)
        u.GetWindowTextW(h, t, 256)
        u.GetClassNameW(h, c, 128)
        return '%r (%s)' % (t.value[:60], c.value[:40])
    except Exception:
        return '?'


def _same_page(a, b):
    """Same page for the session: equal URL up to the hash (own clicks may change only the hash). The simulator's
    whitelisted page is one page whatever its query: it rewrites ?scene= ?course= ?room= itself (so the full screen
    the user left there stays left after a scene pick)."""
    return bool(a and b) and (a.split('#')[0] == b.split('#')[0] or sites.sim_page(a) and sites.sim_page(b))
