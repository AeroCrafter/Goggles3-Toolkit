"""u164-vq (lead 33, 06.12): what the 360 video itself does on this PC, as one log line per reading.

Laptop run 3a: DeoVR at 3840p updated only ~15 times a second already on the laptop screen; the owner keeps the
quality at the maximum ("DeoVR quality must be the maximum; find other ways to make it play smoothly"), so the
session measures and logs, it changes nothing on the page:

  VQ1   a page-side window over the playing <video> of about WINDOW_S, from the decoder counters only
        (getVideoPlaybackQuality): the film's frame rate (frames per media second), decoded per media second,
        the dropped share, and that playback advanced (not paused, not buffering, no seek). No
        requestVideoFrameCallback of ours: a frame callback on the site's off-DOM video can change how Chromium
        paces it, and a log line must never change playback. Nothing of ours keeps running in the page.
        One page call starts a window, one page call reads it (`START_JS`, `READ_JS`); `parse()` is pure Python.
  VQ1b  the decoder: the CDP Media domain of the page (`MediaFacts.feed` gets Media.* events: kVideoDecoderName,
        kIsPlatformVideoDecoder, kVideoTracks codec, kResolution, kFramerate) and the MIME type the page gave
        MediaSource (`MIME_JS`, part of the session's page script). Missing = '?', never an error.

`Measure` is the schedule on a clock the caller gives (tests: a fake one): a window soon after the 360 player is
engaged (the quality call is part of engaging), then one every EVERY_S; an invalid window (paused, buffering, seek,
no video) is tried again after RETRY_S, TRIES times, then one `not measured` line per video until a reading works.
"""
import collections
import json
import re
import threading

WINDOW_S = 6.0          # one reading covers this much playback
FIRST_S = 1.0           # the first window starts this long after engaging (the player settles its quality)
EVERY_S = 60.0          # a reading every minute while the video plays
RETRY_S = 2.0           # an invalid window is tried again this soon
TRIES = 3               # invalid windows in a row before the one `not measured` line
MIN_WINDOW_S = 1.0      # a shorter window gives no reading
ADVANCE_MIN = 0.7       # playback advanced at least this share of the window (else buffering)
SMOOTH_DECODED = 0.9    # smooth: decoded >= 0.9 x film fps ...
SMOOTH_DROPPED = 0.05   # ... and at most 5 % of the decoded frames dropped
MAX_PLAYERS = 32        # Media domain players remembered (old documents' players drop out first)

# Starts one window on the playing video (the largest playing one: DeoVR's video is not in the DOM, the session's
# page script collects every played media element in window.__gglVids). Returns {w, h} or null (no video). Nothing
# of ours keeps running in the page: it only remembers the starting counters (no requestVideoFrameCallback: a frame
# callback on the site's own video can change how Chromium paces it, a log line must never change playback).
START_JS = r"""(()=>{window.__gglVq=null;
const vs=[...new Set([...document.querySelectorAll('video'),...(window.__gglVids||[])])].filter(v=>v.videoWidth>0)
 .sort((a,b)=>(a.paused-b.paused)||(b.videoWidth*b.videoHeight-a.videoWidth*a.videoHeight));
const v=vs[0];if(!v)return null;const q=v.getVideoPlaybackQuality?v.getVideoPlaybackQuality():null;
window.__gglVq={v,t0:performance.now(),c0:v.currentTime,q0:q?[q.totalVideoFrames,q.droppedVideoFrames]:null};
return {w:v.videoWidth,h:v.videoHeight}})()"""

# Ends the window without a reading (disengage): the page forgets the video.
STOP_JS = "window.__gglVq=null"

# Reads and ends the window (null: no window on this page, e.g. a new document). No address leaves the page, only
# 'blob' (MediaSource) or the file extension.
READ_JS = r"""(()=>{const P=window.__gglVq;if(!P)return null;window.__gglVq=null;const v=P.v;
const q=v.getVideoPlaybackQuality?v.getVideoPlaybackQuality():null;
const M=(window.__gglMime||[]).filter(s=>/^video\//i.test(s)),s=String(v.currentSrc||'');
return {dt:(performance.now()-P.t0)/1000,c0:P.c0,c1:v.currentTime,q0:P.q0,
 q1:q?[q.totalVideoFrames,q.droppedVideoFrames]:null,
 paused:v.paused,ended:v.ended,seeking:v.seeking,ready:v.readyState,rate:v.playbackRate,
 w:v.videoWidth,h:v.videoHeight,mime:M.length?M[M.length-1]:'',
 src:s.startsWith('blob:')?'blob':((/\.(\w{2,5})(?:[?#]|$)/.exec(s)||['',''])[1]).toLowerCase()}})()"""

# Part of the session's page script (runs before the site's own): the MIME types the page gives MediaSource, the
# last 8 (YouTube and DeoVR's adaptive streams; a plain file has its extension instead). No '%' (format string).
# Its own try: whatever happens here never reaches the player or the rest of the page script.
MIME_JS = (r"""try{const AS=window.MediaSource&&MediaSource.prototype.addSourceBuffer;"""
           r"""if(AS)MediaSource.prototype.addSourceBuffer=function(t){try{const M=window.__gglMime||"""
           r"""(window.__gglMime=[]);M.push(String(t).slice(0,120));if(M.length>8)M.shift()}catch(_){}"""
           r"""return AS.apply(this,arguments)}}catch(_){}""" + "\n")

LINE = 'web360 video: %s film %s/s decoded %s/s dropped %s decoder %s hw=%s codec %s'
NOT_LINE = 'web360 video: %s not measured (%s); decoder %s hw=%s codec %s'
HW = {True: 'yes', False: 'no', None: '?'}
CODECS = (('avc1', 'h264'), ('avc3', 'h264'), ('vp09', 'vp9'), ('vp9', 'vp9'), ('vp8', 'vp8'), ('av01', 'av1'),
          ('hev1', 'hevc'), ('hvc1', 'hevc'))
EXT_MIME = {'mp4': 'video/mp4', 'm4v': 'video/mp4', 'webm': 'video/webm', 'mov': 'video/quicktime',
            'mkv': 'video/x-matroska'}


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _pair(v):
    if isinstance(v, (list, tuple)) and len(v) == 2 and all(_num(x) is not None for x in v):
        return float(v[0]), float(v[1])
    return None


def codec_from_mime(mime):
    """'video/mp4; codecs="avc1.640033"' -> 'h264'; '' when the MIME names no known codec."""
    m = re.search(r'codecs\s*=\s*"?([\w]+)', str(mime or ''), re.I)
    c = m.group(1).lower() if m else ''
    return next((name for pre, name in CODECS if c.startswith(pre)), '')


def parse(r):
    """One window as the page gave it (READ_JS) -> {ok, why, w, h, film, decoded, dropped, smooth, mime}. ok False
    with `why` when playback did not run through the window or nothing was counted. Decoder counters only: film
    fps = frames per media second, decoded = (frames - dropped) per media second."""
    out = {'ok': False, 'why': None, 'w': 0, 'h': 0, 'film': None, 'decoded': None, 'dropped': None,
           'smooth': None, 'mime': ''}
    if not isinstance(r, dict):
        out['why'] = 'no video'
        return out
    out['w'], out['h'] = int(_num(r.get('w')) or 0), int(_num(r.get('h')) or 0)
    src = str(r.get('src') or '')
    out['mime'] = str(r.get('mime') or '') or EXT_MIME.get(src, '')
    dt, c0, c1 = _num(r.get('dt')), _num(r.get('c0')), _num(r.get('c1'))
    rate = _num(r.get('rate')) or 1.0
    q0, q1 = _pair(r.get('q0')), _pair(r.get('q1'))
    why = 'ended' if r.get('ended') else 'paused' if r.get('paused') else 'seeking' if r.get('seeking') else None
    if why is None and (dt is None or dt < MIN_WINDOW_S or c0 is None or c1 is None):
        why = 'window too short'
    if why is None and q0 and q1 and (q1[0] < q0[0] or q1[1] < q0[1]):
        why = 'video reloaded'      # the counters start again: a new source in the same element
    if why is None and q0 and q1 and q1[1] - q0[1] > q1[0] - q0[0]:
        why = 'counters reset'      # more dropped than total: never a negative number
    if why is None:
        media, expect = c1 - c0, dt * rate
        if media < 0 or media > expect * 1.5 + 0.5:
            why = 'seek'
        elif media < ADVANCE_MIN * expect:
            why = 'buffering'
    if why:
        out['why'] = why
        return out
    media = c1 - c0
    if q0 and q1 and media > 0.5 and q1[0] - q0[0] > 0:
        total, dropped = q1[0] - q0[0], q1[1] - q0[1]
        out['film'] = total / media         # every film frame passes the decoder (decoded or dropped)
        out['dropped'] = dropped / total
        out['decoded'] = (total - dropped) / media
    if out['decoded'] is None:
        out['why'] = 'no frame counters'
        return out
    out['ok'] = True
    out['smooth'] = out['decoded'] >= SMOOTH_DECODED * out['film'] and out['dropped'] <= SMOOTH_DROPPED
    return out


def _n(v):
    return '%d' % round(v) if v is not None else '?'


def line(rd, facts=None, label=''):
    """The log line of one reading (`parse`) with the decoder facts (`MediaFacts.facts`); `label`: the session's
    quality name when the page gave no video height."""
    f = facts or {}
    lab = '%dp' % rd['h'] if rd.get('h') else (label or '?')
    dec, hw = f.get('decoder') or '?', HW.get(f.get('hw'), '?')
    codec = f.get('codec') or codec_from_mime(rd.get('mime')) or '?'
    if not rd.get('ok'):
        return NOT_LINE % (lab, rd.get('why') or '?', dec, hw, codec)
    d = rd.get('dropped')
    film = rd.get('film') if rd.get('film') is not None else f.get('fps')
    return LINE % (lab, _n(film), _n(rd.get('decoded')), '?' if d is None else '%d %%' % round(d * 100), dec, hw,
                   codec)


# ---- VQ1b: the decoder from the CDP Media domain ----

def _val(v):
    """Chromium sends string properties raw (`D3D11VideoDecoder`, `7680x3840`) and the rest as JSON text (`true`,
    `59.94`, `[{"codec":"h264"}]`); older builds quoted strings too. JSON when it parses, else as it is."""
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _size(v):
    if isinstance(v, dict):
        w, h = _num(v.get('width')), _num(v.get('height'))
        return (int(w), int(h)) if w and h else None
    if isinstance(v, (list, tuple)):
        p = _pair(v)
        return (int(p[0]), int(p[1])) if p else None
    m = re.search(r'(\d+)\s*[x×,]\s*(\d+)', str(v or ''))
    return (int(m.group(1)), int(m.group(2))) if m else None


def _codec(v):
    """kVideoTracks: a list of track configs (or one) with 'codec'; a plain string is the codec itself."""
    if isinstance(v, list):
        v = next((t for t in v if isinstance(t, dict)), v[0] if v else None)
    if isinstance(v, dict):
        v = v.get('codec')
    return str(v).strip().lower()[:24] if v not in (None, '') else ''


class MediaFacts:
    """Decoder facts per media player of the page, fed from CDP events on the CDP reader thread (`feed` never
    raises), read by the control thread (`facts`)."""
    PROPS = ('kVideoDecoderName', 'kIsPlatformVideoDecoder', 'kVideoTracks', 'kResolution', 'kFramerate')

    def __init__(self):
        self._p = collections.OrderedDict()     # player id -> {property: value}; last updated last
        self._lock = threading.Lock()
        self.enabled = None                     # Media.enable answered: True / False; None = not tried

    def feed(self, method, params):
        try:
            params = params or {}
            if method == 'Media.playerPropertiesChanged':
                for p in params.get('properties') or ():
                    self._set(params.get('playerId'), p.get('name'), p.get('value'))
            elif method == 'Media.playerEventsAdded':
                for e in params.get('events') or ():        # older browsers sent some properties as events
                    v = _val(e.get('value'))
                    if isinstance(v, dict):
                        for k, x in v.items():
                            self._set(params.get('playerId'), k, x)
            elif method == 'Media.playersCreated':
                for p in params.get('players') or ():
                    pid = p.get('playerId') if isinstance(p, dict) else p
                    with self._lock:
                        if pid is not None and pid not in self._p:
                            self._p[pid] = {}
                            self._trim()
        except Exception:  # noqa: BLE001 - a fact we cannot read is a '?', never a failure of the session
            pass

    def _set(self, pid, name, value):
        if pid is None or name not in self.PROPS:
            return
        with self._lock:
            d = self._p.pop(pid, {})
            d[name] = _val(value)
            self._p[pid] = d
            self._trim()

    def _trim(self):
        while len(self._p) > MAX_PLAYERS:
            self._p.popitem(last=False)

    def facts(self, w=0, h=0):
        """{decoder, hw, codec, resolution, fps} of the player showing a w x h video (else the last updated player
        that has a decoder); {} when none is known."""
        with self._lock:
            players = [dict(d) for d in self._p.values()]
        known = [d for d in players if d.get('kVideoDecoderName') or d.get('kVideoTracks')]
        same = [d for d in known if w and h and _size(d.get('kResolution')) == (int(w), int(h))]
        d = (same or known or [None])[-1]
        if not d:
            return {}
        hw = d.get('kIsPlatformVideoDecoder')
        fps = _num(d.get('kFramerate'))
        return {'decoder': str(d.get('kVideoDecoderName') or '')[:40] or None,
                'hw': hw if isinstance(hw, bool) else None,
                'codec': _codec(d.get('kVideoTracks')) or None,
                'resolution': _size(d.get('kResolution')),
                'fps': fps if fps and 1 <= fps <= 480 else None}


# ---- the schedule ----

class Measure:
    """When to start and read a window for the engaged video; `due(now)` -> 'start' | 'read' | None. The caller does
    the page call and hands the answer to `started` / `read` (or `failed` when the page did not answer); `read`
    returns the line to log or None."""

    def __init__(self, now):
        self.step, self.at = 'start', now + FIRST_S
        self.tries = 0
        self.not_said = False
        self.readings = []

    def due(self, now):
        return self.step if now >= self.at else None

    def _invalid(self, now):
        self.tries += 1
        self.step = 'start'
        if self.tries < TRIES:
            self.at = now + RETRY_S
            return False
        self.tries = 0
        self.at = now + EVERY_S - WINDOW_S
        if self.not_said:
            return False
        self.not_said = True
        return True

    def started(self, now, r):
        if isinstance(r, dict):
            self.step, self.at = 'read', now + WINDOW_S
            return None
        rd = parse(None)
        self.readings.append(rd)
        return line(rd) if self._invalid(now) else None

    def read(self, now, r, media=None, label=''):
        rd = parse(r)
        self.readings.append(rd)
        facts = media.facts(rd['w'], rd['h']) if media is not None else {}
        if rd['ok']:
            self.tries, self.not_said = 0, False
            self.step, self.at = 'start', now + EVERY_S - WINDOW_S
            return line(rd, facts, label)
        return line(rd, facts, label) if self._invalid(now) else None

    def failed(self, now):
        """The page did not answer (CDP error): a try that counts, never a line; TRIES of them -> the next minute."""
        self.tries += 1
        self.step, self.at = 'start', now + RETRY_S
        if self.tries >= TRIES:
            self.tries, self.at = 0, now + EVERY_S - WINDOW_S
