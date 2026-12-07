"""u164-vq VQ1 + VQ1b (lead 33, 06.12; owner: "DeoVR quality must be the maximum; find other ways to make it play
smoothly"): the engaged 360 video is measured and logged as ONE line per reading, nothing on the page changes.

  web360 video: 3840p film 60/s decoded 23/s dropped 61 % decoder <name> hw=<yes|no> codec <c>

Fake readings (what READ_JS returns), fake Media domain events, a fake clock for the schedule; the page scripts run
under node against a fake <video> when node is installed. No browser, no site, no goggles."""
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_p = os.path.join(ROOT, 'eyepiece-pc')
if _p not in sys.path:
    sys.path.insert(0, _p)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from gui import stream  # noqa: E402
from web360 import cdp_ws, sites, videoq  # noqa: E402
from web360 import session as ws  # noqa: E402

F60 = 1000.0 / 60


def reading(**kw):
    """A 6 s window of a playing 7680x3840 video, 60 fps film, every frame shown, nothing dropped."""
    r = {'dt': 6.0, 'c0': 10.0, 'c1': 16.0, 'q0': [1000, 10], 'q1': [1360, 10], 'paused': False, 'ended': False, 'seeking': False, 'ready': 4, 'rate': 1.0,
         'w': 7680, 'h': 3840, 'mime': '', 'src': 'blob'}
    r.update(kw)
    return r


# ---- VQ1: parsing the readings ----------------------------------------------------------------------------------

def test_60_fps_film_decoded_23_a_second_is_the_laptop_case():
    # the decoder counters: 360 frames in 6 media seconds, 61 % of them dropped
    rd = videoq.parse(reading(q1=[1360, 230]))
    assert rd['ok'] and round(rd['film']) == 60
    assert round(rd["decoded"]) == 23 and round(rd['dropped'] * 100) == 61
    assert rd['smooth'] is False
    assert videoq.line(rd) == 'web360 video: 3840p film 60/s decoded 23/s dropped 61 % decoder ? hw=? codec ?'


def test_59_of_60_is_smooth():
    rd = videoq.parse(reading(q1=[1360, 18]))
    assert rd['ok'] and round(rd['film']) == 60 and round(rd['decoded']) == 59 and rd['smooth'] is True
    assert videoq.line(rd).startswith('web360 video: 3840p film 60/s decoded 59/s dropped 2 % ')


def test_30_fps_film():
    rd = videoq.parse(reading(q0=[0, 0], q1=[180, 0], w=5760, h=2880))
    assert round(rd['film']) == 30 and round(rd['decoded']) == 30 and rd['smooth'] is True
    assert ' 2880p film 30/s decoded 30/s dropped 0 % ' in videoq.line(rd)


def test_a_zero_is_printed_as_zero_not_a_question_mark():
    assert videoq._n(0) == '0' and videoq._n(None) == '?'
    rd = videoq.parse(reading(q1=[1360, 370]))       # every frame dropped
    assert rd['ok'] and videoq.line(rd).startswith('web360 video: 3840p film 60/s decoded 0/s dropped 100 % ')


@pytest.mark.parametrize('kw,why', [
    ({'paused': True}, 'paused'),
    ({'ended': True}, 'ended'),
    ({'seeking': True}, 'seeking'),
    ({'c1': 12.0}, 'buffering'),                    # 2 s of playback in a 6 s window
    ({'c1': 4.0}, 'seek'),                          # went back (a loop or the user)
    ({'c1': 30.0}, 'seek'),                         # jumped ahead
    ({'q1': [5, 0]}, 'video reloaded'),             # counters started again: a new source
    ({'dt': 0.5}, 'window too short'),
    ({'q0': None, 'q1': None}, 'no frame counters'),
    ({'q0': [1000, 10], 'q1': [1360, 400]}, 'counters reset'),   # more dropped than total: never a negative number
    ({'q0': [1000, 10], 'q1': [1000, 10]}, 'no frame counters'),
])
def test_a_window_without_steady_playback_is_not_a_reading(kw, why):
    rd = videoq.parse(reading(**kw))
    assert rd['ok'] is False and rd['why'] == why
    assert videoq.line(rd) == 'web360 video: 3840p not measured (%s); decoder ? hw=? codec ?' % why


def test_no_video_and_garbage_never_raise():
    for r in (None, [], 'x', {}, {'dt': 'a', 'c0': None, 'q0': ['a', 1], 'st': 5}, {'st': 5, 'q0': 3, 'q1': {}, 'dt': 6, 'c0': 1, 'c1': 7}):
        rd = videoq.parse(r)
        assert rd['ok'] is False and rd['why']
        videoq.line(rd)
    assert videoq.parse(None)['why'] == 'no video'


def test_codec_from_the_mime_the_page_gave_media_source():
    assert videoq.codec_from_mime('video/mp4; codecs="avc1.640033"') == 'h264'
    assert videoq.codec_from_mime('video/webm; codecs="vp09.00.51.08"') == 'vp9'
    assert videoq.codec_from_mime('video/mp4; codecs="av01.0.16M.08"') == 'av1'
    assert videoq.codec_from_mime('video/mp4') == '' and videoq.codec_from_mime(None) == ''
    rd = videoq.parse(reading(mime='video/webm; codecs="vp9"'))
    assert videoq.line(rd).endswith(' codec vp9')
    assert videoq.parse(reading(mime='', src='mp4'))['mime'] == 'video/mp4'


# ---- VQ1b: the decoder from the Media domain --------------------------------------------------------------------

def _props(pid, **kw):
    return ('Media.playerPropertiesChanged',
            {'playerId': pid, 'properties': [{'name': k, 'value': v} for k, v in kw.items()]})


def test_media_facts_pick_the_player_of_the_measured_video():
    m = videoq.MediaFacts()
    m.feed('Media.playersCreated', {'players': ['p1', {'playerId': 'p2', 'domNodeId': 7}]})
    m.feed(*_props('p2', kVideoDecoderName='"D3D11VideoDecoder"', kIsPlatformVideoDecoder='true',
                   kResolution='{"height":3840,"width":7680}', kFramerate='59.94',
                   kVideoTracks=json.dumps([{'codec': 'h264', 'profile': 'h264 high'}])))
    m.feed(*_props('p1', kVideoDecoderName='"VpxVideoDecoder"', kIsPlatformVideoDecoder='false',
                   kResolution='{"height":320,"width":640}', kVideoTracks='[{"codec":"vp9"}]'))
    f = m.facts(7680, 3840)
    assert f == {'decoder': 'D3D11VideoDecoder', 'hw': True, 'codec': 'h264', 'resolution': (7680, 3840),
                 'fps': 59.94}
    assert m.facts(640, 320)['decoder'] == 'VpxVideoDecoder' and m.facts(640, 320)['hw'] is False
    assert m.facts()['decoder'] == 'VpxVideoDecoder'            # no size: the last updated player
    rd = videoq.parse(reading(n=91, st=[4 * F60] * 90, q1=[1360, 230]))
    assert videoq.line(rd, f) == ('web360 video: 3840p film 60/s decoded 23/s dropped 61 % decoder D3D11VideoDecoder '
                                  'hw=yes codec h264')


def test_media_facts_chromium_raw_value_format():
    # InspectorMediaEventHandler: string values raw, sizes as "WxH", numbers and booleans as JSON text
    m = videoq.MediaFacts()
    m.feed('Media.playersCreated', {'players': ['p']})
    m.feed(*_props('p', kVideoDecoderName='D3D11VideoDecoder', kIsPlatformVideoDecoder='true',
                   kResolution='7680x3840', kFramerate='60', kVideoTracks='[{"codec":"hevc"}]'))
    assert m.facts(7680, 3840) == {'decoder': 'D3D11VideoDecoder', 'hw': True, 'codec': 'hevc',
                                   'resolution': (7680, 3840), 'fps': 60.0}
    m.feed(*_props('q', kVideoDecoderName='VpxVideoDecoder', kResolution='640x320', kVideoTracks='vp9'))
    f = m.facts(640, 320)
    assert f['decoder'] == 'VpxVideoDecoder' and f['codec'] == 'vp9' and f['resolution'] == (640, 320)


def test_media_facts_from_events_and_odd_values():
    m = videoq.MediaFacts()
    m.feed('Media.playerEventsAdded', {'playerId': 'a', 'events': [
        {'timestamp': 1, 'value': '{"event":"kPlay"}'},
        {'timestamp': 2, 'value': json.dumps({'kVideoDecoderName': 'Dav1dVideoDecoder',
                                              'kIsPlatformVideoDecoder': False, 'kResolution': '3840x1920'})}]})
    f = m.facts(3840, 1920)
    assert f['decoder'] == 'Dav1dVideoDecoder' and f['hw'] is False and f['resolution'] == (3840, 1920)
    assert f['codec'] is None and f['fps'] is None
    for method, params in (('Media.playerPropertiesChanged', None), ('Media.playerPropertiesChanged', {'x': 1}),
                           ('Media.playerPropertiesChanged', {'playerId': 'b', 'properties': 5}),
                           ('Media.playerEventsAdded', {'playerId': 'b', 'events': [{'value': '{bad json'}]}),
                           ('Media.playersCreated', {'players': None}), ('Media.playerMessagesLogged', {})):
        m.feed(method, params)          # never raises
    assert videoq.MediaFacts().facts(1, 1) == {}
    m.feed(*_props('c', kVideoDecoderName='"X"', kFramerate='9999'))
    assert m.facts()['fps'] is None                             # not a film rate
    for i in range(videoq.MAX_PLAYERS + 5):
        m.feed('Media.playersCreated', {'players': ['n%d' % i]})
    assert len(m._p) == videoq.MAX_PLAYERS


# ---- the schedule -----------------------------------------------------------------------------------------------

LAPTOP = reading(q1=[1360, 230])


def test_schedule_first_reading_soon_after_engaging_then_every_minute():
    q = videoq.Measure(100.0)
    assert q.due(100.5) is None and q.due(101.0) == 'start'
    assert q.started(101.0, {'w': 7680, 'h': 3840}) is None
    assert q.due(106.9) is None and q.due(107.0) == 'read'
    ln = q.read(107.0, LAPTOP)
    assert ln.startswith('web360 video: 3840p film 60/s decoded 23/s')
    assert q.due(160.9) is None and q.due(161.0) == 'start'
    q.started(161.0, {'w': 1})
    assert q.due(167.0) == 'read' and q.read(167.0, LAPTOP)      # 60 s after the first reading


def test_schedule_invalid_windows_retry_then_one_line_per_video():
    q = videoq.Measure(0.0)
    out, t = [], 1.0
    for _ in range(9):              # three rounds of TRIES paused windows
        assert q.due(t) == 'start'
        q.started(t, {'w': 1})
        t += videoq.WINDOW_S
        out.append(q.read(t, reading(paused=True)))
        t = q.at
    said = [x for x in out if x]
    assert said == ['web360 video: 3840p not measured (paused); decoder ? hw=? codec ?'], out
    assert out[2] == said[0]        # after TRIES windows, not before
    q.started(t, {'w': 1})
    assert q.read(t + 6, LAPTOP)    # a reading works: a later failure may be said again
    assert q.not_said is False
    # no video at the start of a window: the same rule
    q2 = videoq.Measure(0.0)
    lines = [q2.started(q2.at, None) for _ in range(videoq.TRIES)]
    assert lines[:-1] == [None] * (videoq.TRIES - 1) and lines[-1].endswith('not measured (no video); decoder ? hw=? '
                                                                              'codec ?')


def test_schedule_page_not_answering_backs_off_to_the_next_minute():
    q = videoq.Measure(0.0)
    for i in range(videoq.TRIES - 1):
        q.failed(10.0)
        assert q.at == 10.0 + videoq.RETRY_S
    q.failed(10.0)
    assert q.at == 10.0 + videoq.EVERY_S - videoq.WINDOW_S and q.step == 'start'


# ---- the session --------------------------------------------------------------------------------------------------

class PageCDP:
    dead = False

    def __init__(self, read=LAPTOP, fail=False, media_error=False):
        self.read, self.fail, self.media_error = read, fail, media_error
        self.evals, self.sends, self.listeners, self.nowait = [], [], [], []

    def evaluate(self, expr, timeout=30.0, **_k):
        self.evals.append(expr)
        if self.fail:
            raise cdp_ws.CDPError('evaluate: no reply in 3.0 s')
        if expr == videoq.START_JS:
            return {'w': 7680, 'h': 3840}
        if expr == videoq.READ_JS:
            return self.read
        if expr == 'location.href':
            return 'https://www.youtube.com/watch?v=x'
        return None

    def send_nowait(self, method, params=None, session_id=None):
        self.nowait.append((method, params))
        return 1

    def send(self, method, params=None, timeout=None):
        self.sends.append(method)
        if method == 'Media.enable' and self.media_error:
            raise RuntimeError('unknown method')        # any failure: no facts, no error
        return {}


def _session(cdp):
    lines = []
    s = ws.Web360Session('deovr', {}, say=lines.append, status_every=1e9)
    s.cdp = cdp
    return s, lines


def test_session_logs_one_line_per_reading_with_the_decoder():
    cdp = PageCDP()
    s, lines = _session(cdp)
    s._on_event({'method': 'Media.playerPropertiesChanged', 'params': {'playerId': 'p', 'properties': [
        {'name': 'kVideoDecoderName', 'value': '"D3D11VideoDecoder"'},
        {'name': 'kIsPlatformVideoDecoder', 'value': 'true'},
        {'name': 'kResolution', 'value': '{"height":3840,"width":7680}'},
        {'name': 'kVideoTracks', 'value': '[{"codec":"hevc"}]'}]}})
    s._vq = videoq.Measure(0.0)
    t = 0.0
    while t <= 130.0:
        s._video_tick(t)
        t += ws.POLL_S
    got = [x for x in lines if x.startswith('web360 video:')]
    assert got == ['web360 video: 3840p film 60/s decoded 23/s dropped 61 % decoder D3D11VideoDecoder hw=yes '
                   'codec hevc'] * 3, lines
    assert cdp.evals.count(videoq.START_JS) == 3 and cdp.evals.count(videoq.READ_JS) == 3


def test_session_page_errors_never_raise_or_log():
    cdp = PageCDP(fail=True)
    s, lines = _session(cdp)
    s._vq = videoq.Measure(0.0)
    for i in range(400):
        s._video_tick(i * ws.POLL_S)
    assert lines == [] and cdp.evals
    s._vq = None
    s._video_tick(1e6)              # not engaged: nothing at all
    assert lines == []


@pytest.mark.parametrize('where', ['evaluate', 'parse'])
def test_any_error_in_measuring_is_logged_once_and_never_stops_the_session(where, monkeypatch):
    cdp = PageCDP()
    s, lines = _session(cdp)
    s._vq = videoq.Measure(0.0)
    if where == 'evaluate':
        def boom(expr, timeout=30.0, **_k):
            raise TypeError('page gave garbage')
        monkeypatch.setattr(cdp, 'evaluate', boom)
    else:
        monkeypatch.setattr(videoq, 'parse', lambda r: (_ for _ in ()).throw(ValueError('bad reading')))
    for i in range(400):
        s._video_tick(i * ws.POLL_S)            # never raises
    assert len(lines) == 1 and lines[0].startswith('web360 video: not measured (') and s._vq is None, lines


def test_disengage_tells_the_page_to_forget_the_video_and_survives_a_dead_page():
    cdp = PageCDP()
    s, _lines = _session(cdp)
    s._vq = videoq.Measure(0.0)
    s._disengage()
    assert cdp.nowait == [('Runtime.evaluate', {'expression': videoq.STOP_JS})] and s._vq is None
    cdp.send_nowait = lambda *a, **k: (_ for _ in ()).throw(cdp_ws.CDPError('closed'))
    s._vq = videoq.Measure(0.0)
    s._disengage()
    assert s._vq is None


def test_engage_measures_a_360_video_and_disengage_stops(monkeypatch):
    class A:
        def close(self):
            pass
    monkeypatch.setattr(sites, 'open_adapter', lambda cdp, direct=True, say=None: (A(), None, {'site': 'youtube'}))
    s, lines = _session(PageCDP())
    for name in ('_youtube_quality', '_park_pointer', '_predict_update'):
        monkeypatch.setattr(s, name, lambda *a, **k: None)
    monkeypatch.setattr(s, '_fullscreen', lambda: True)

    def view(quiet=False):
        s.view_shown = 70.0
    monkeypatch.setattr(s, '_apply_view', view)
    s._engage('youtube')
    assert s.state == 'track' and isinstance(s._vq, videoq.Measure)
    first = s._vq
    s._disengage()
    assert s._vq is None
    s._engage('youtube')                    # a new video: measured again from the start
    assert s._vq is not None and s._vq is not first and s._vq.readings == []
    monkeypatch.setattr(sites, 'open_adapter', lambda cdp, direct=True, say=None: (A(), None, {'site': sites.SIM_SITE}))
    s._disengage()
    s._engage(sites.SIM_SITE)
    assert s.state == 'track' and s._vq is None            # the simulator has no film to measure


def test_connect_enables_the_media_domain_and_survives_without_it():
    for err in (False, True):
        cdp = PageCDP(media_error=err)
        s, _lines = _session(None)
        s.browser = type('B', (), {'connect_page': lambda self: cdp})()
        s._connect()
        assert 'Media.enable' in cdp.sends and s.cdp is cdp
        assert s.media.enabled is (not err)
        assert s._on_event in cdp.listeners


def test_the_page_script_carries_the_mime_hook():
    js = ws.PAGE_JS % ((ws.IDLE_S * 1000,) + ws.key_js_args())
    assert videoq.MIME_JS in js and '%' not in videoq.MIME_JS
    assert videoq.MIME_JS.startswith('try{') and videoq.MIME_JS.rstrip().endswith('catch(_){}')     # m4: own try


def test_the_page_scripts_never_use_request_video_frame_callback():
    # M1: a frame callback on the site's video can change how Chromium paces it; the probe reads counters only
    for js in (videoq.START_JS, videoq.READ_JS, videoq.STOP_JS, videoq.MIME_JS, ws.PAGE_JS):
        assert 'requestVideoFrameCallback' not in js


def test_the_video_line_is_log_only_no_window_text():
    class Rec:
        def __init__(self):
            self.events = []

        def _emit(self, name, payload):
            self.events.append((name, payload))
    rec = Rec()
    ev = stream.Events(rec, 'web360')
    ev.line('web360 video: 3840p film 60/s decoded 23/s dropped 61 % decoder D3D11VideoDecoder hw=yes codec h264')
    ev.line('web360 video: 3840p not measured (paused); decoder ? hw=? codec ?')
    assert [n for n, _p in rec.events if n == 'notice'] == [], rec.events


# ---- the page scripts under node ----------------------------------------------------------------------------------

NODE = shutil.which('node')

NODE_JS = r"""
const [START, READ, MIME, STOP] = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const cbs = [];
const v = {videoWidth: 7680, videoHeight: 3840, paused: false, ended: false, seeking: false, readyState: 4,
  playbackRate: 1, currentTime: 10, currentSrc: 'blob:https://deovr.com/abc', tot: 1000, drop: 10,
  getVideoPlaybackQuality() { return {totalVideoFrames: this.tot, droppedVideoFrames: this.drop}; },
  requestVideoFrameCallback(f) { cbs.push(f); }};
const small = Object.assign({}, v, {videoWidth: 640, videoHeight: 320});
function MS() {}
MS.prototype.addSourceBuffer = function (t) { return 'sb:' + t; };
const win = {__gglVids: new Set([small, v]), MediaSource: MS};
const doc = {querySelectorAll: () => []};
let T = 0;
const perf = {now: () => T};
new Function('window', 'MediaSource', MIME)(win, MS);
const sb = new MS().addSourceBuffer('video/mp4; codecs="avc1.640033"');
new MS().addSourceBuffer('audio/mp4; codecs="mp4a.40.2"');
const run = js => new Function('window', 'document', 'performance', 'return ' + js)(win, doc, perf);
const s = run(START);
const armed = win.__gglVq !== null;
T = 6000; v.currentTime = 16; v.tot = 1360; v.drop = 230;
const r = run(READ);
run(START); const stopped = (run(STOP), win.__gglVq);
console.log(JSON.stringify({s, r, sb, armed, cbs: cbs.length, stopped, again: run(READ)}));
"""


@pytest.mark.skipif(NODE is None, reason='node is not installed')
def test_page_scripts_measure_a_fake_video_under_node(tmp_path):
    script = tmp_path / 'probe.js'
    script.write_text(NODE_JS, encoding='utf-8')
    p = subprocess.run([NODE, str(script)], input=json.dumps([videoq.START_JS, videoq.READ_JS, videoq.MIME_JS, videoq.STOP_JS]),
                       capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    assert out['s'] == {'w': 7680, 'h': 3840}       # the largest playing video
    assert out['sb'] == 'sb:video/mp4; codecs="avc1.640033"'     # the page's own call still works
    r = out['r']
    assert r['src'] == 'blob' and r['mime'] == 'video/mp4; codecs="avc1.640033"' and 'n' not in r
    assert out['armed'] and out['cbs'] == 0                     # nothing of ours is left running in the page
    assert out['stopped'] is None and out['again'] is None      # STOP_JS / one read per window
    rd = videoq.parse(r)
    assert videoq.line(rd) == 'web360 video: 3840p film 60/s decoded 23/s dropped 61 % decoder ? hw=? codec h264'
