"""u163-simpose stage A: the head pose into ShramkoGSFPV by the fixed contract (docs/wip/train-163/00-plan.md).

`window.dispatchEvent(new CustomEvent('shramko-headpose', {detail: {yaw, pitch, roll, t}}))`, degrees, + yaw head
right, + pitch head up, + roll tilt to the right shoulder, zero at session start, R re-zeros. Fakes only: no browser,
no page, no goggles."""
import threading
import urllib.parse

import pytest

from web360 import proof, session, sites

import gui.sim as gsim

SIM_URL = gsim.LINKS['fly']          # the address the Simulator tab opens (with the app's UTM)


def _unguard(expr):
    """What `Sim.set` sends inside its simulator-page guard (review 31 m3)."""
    guard = 'if(%s){' % sites.SIM_GUARD
    assert expr.startswith(guard) and expr.endswith('}'), expr
    return expr[len(guard):-1]


def _event(expr):
    """The pose fields of one dispatched contract event, as numbers (`Sim.set`'s page guard taken off)."""
    if expr.startswith('if('):
        expr = _unguard(expr)
    head = 'window.dispatchEvent(new CustomEvent("shramko-headpose",{detail:{'
    assert expr.startswith(head), expr
    body = expr[len(head):expr.index('}}))')]
    out = {}
    for part in body.split(','):
        k, v = part.split(':', 1)
        out[k] = v
    assert list(out) == ['yaw', 'pitch', 'roll', 't'], out
    assert out['t'] == 'performance.now()'
    return {k: float(v) for k, v in out.items() if k != 't'}


class PageCDP:
    """The simulator page as the session sees it: detect says gsfpv, a canvas fills the screen, full screen opens
    after the page's own requestFullscreen."""
    dead = False

    def __init__(self, href=SIM_URL):
        self.href = href
        self.evals, self.sends, self.nowait = [], [], []
        self.fs = False

    def evaluate(self, expr, timeout=30.0, **_k):
        self.evals.append(expr)
        if expr == 'location.href':
            return self.href
        if expr == sites.DETECT or 'readyState' in expr:
            return {'site': sites.SIM_SITE, 'fs': self.fs}
        if expr == sites.FS_STATE:
            return {'ok': self.fs, 'fs': self.fs}
        if expr == proof.JS_CANVAS_RECT:
            return {'x': 0, 'y': 0, 'w': 1920, 'h': 1080}
        return None

    def send(self, method, params=None, timeout=None):
        self.sends.append((method, params or {}))
        if method == 'Runtime.evaluate' and 'requestFullscreen' in (params or {}).get('expression', ''):
            self.fs = True
            return {'result': {'value': True}}
        return {}

    def send_nowait(self, method, params):
        self.nowait.append((method, params))


def _engaged(monkeypatch, head=(30.0, 4.0, 1.0)):
    """A session engaged on the simulator page with the head at `head` when it engaged."""
    for name in ('deovr_fullscreen', 'deovr_zoom_min', 'deovr_quality_top', 'deovr_bar'):
        monkeypatch.setattr(sites, name, lambda *a, **k: pytest.fail('DeoVR step on the simulator page'))
    monkeypatch.setattr(sites.YouTube, '__init__', lambda *a, **k: pytest.fail('YouTube adapter on the simulator'))
    stats = {'pose_event': threading.Event(),
             'pose': {'yaw': head[0], 'pitch': head[1], 'roll': head[2], 't_dev_us': 1}}
    lines = []
    s = session.Web360Session(SIM_URL, stats, say=lines.append, status_every=1e9)
    cdp = PageCDP()
    s.cdp = cdp
    s.predict.pose = lambda y, p, r, *a: (y, p, r)        # raw pose: exact numbers below
    s._engage(sites.SIM_SITE)
    return s, cdp, lines


def _send(s, yaw, pitch, roll):
    s._send((yaw, pitch, roll, {'t_dev_us': 2, 'yaw': yaw, 'pitch': pitch, 'roll': roll}))
    method, params = s.cdp.nowait[-1]
    assert method == 'Runtime.evaluate'
    return params['expression']


# ---- the event and its signs ------------------------------------------------------------------------------------

def test_the_adapter_dispatches_the_contract_event_with_the_contract_signs():
    sent = []
    cdp = type('C', (), {'send_nowait': lambda self, m, p: sent.append(p['expression'])})()
    a = sites.Sim(cdp)
    a.set(*sites.PoseMap().site(10.0, -5.0, 2.0))       # head 10 right, 5 down, 2 to the right shoulder
    assert _unguard(sent[-1]) == ('window.dispatchEvent(new CustomEvent("shramko-headpose",{detail:{yaw:10.0000,'
                                  'pitch:-5.0000,roll:2.0000,t:performance.now()}}))')
    for head, want in (((15.0, 0.0, 0.0), (15.0, 0.0, 0.0)), ((-15.0, 0.0, 0.0), (-15.0, 0.0, 0.0)),
                       ((0.0, 7.0, 0.0), (0.0, 7.0, 0.0)), ((0.0, 0.0, -3.0), (0.0, 0.0, -3.0))):
        a.set(*sites.PoseMap().site(*head), extra='X()')
        assert _unguard(sent[-1]).endswith('}}));X()')
        assert _event(_unguard(sent[-1]).rsplit(';', 1)[0]) == dict(zip(('yaw', 'pitch', 'roll'), want))
    a.set(0.0, 0.0, 0.0)
    assert '-0.0000' not in sent[-1]
    for tiny in (-1e-05, -4.9e-05, -0.0):                   # review 31 m1: rounded first, then no "-0"
        a.set(tiny, tiny, tiny)
        assert '-0.0000' not in sent[-1] and _event(sent[-1]) == {'yaw': 0.0, 'pitch': 0.0, 'roll': 0.0}, sent[-1]
    assert sites.SIM_EVENT == 'shramko-headpose'


def test_the_simulator_page_gets_the_session_pose_zeroed_at_start_and_by_r(monkeypatch):
    s, cdp, lines = _engaged(monkeypatch, head=(30.0, 4.0, 1.0))
    assert isinstance(s.adapter, sites.Sim) and s.state == 'track' and s.site == sites.SIM_SITE
    assert _event(_send(s, 30.0, 0.0, 0.0))['yaw'] == 0.0           # zero = the head yaw at the start
    assert _event(_send(s, 40.0, -5.0, 2.0)) == {'yaw': 10.0, 'pitch': -5.0, 'roll': 2.0}
    assert _event(_send(s, 20.0, 0.0, 0.0))['yaw'] == -10.0
    _send(s, 55.0, 0.0, 0.0)
    s._key('recentre')                                              # R in the browser
    assert _event(_send(s, 55.0, 0.0, 0.0))['yaw'] == 0.0
    assert _event(_send(s, 65.0, 0.0, 0.0))['yaw'] == 10.0
    assert 'web360: centre reset (yaw and pitch; head pitch from level 0.0 deg)' in lines
    assert any(ln.startswith('web360: ShramkoGSFPV found; head pose goes to the simulator') for ln in lines)


def test_prediction_applies_to_the_simulator_as_to_the_360_sites(monkeypatch):
    s, cdp, _ = _engaged(monkeypatch, head=(0.0, 0.0, 0.0))
    calls = []

    def ahead(y, p, r, t_dev_us, age):
        calls.append(t_dev_us)
        return y + 1.0, p, r
    s.predict.pose = ahead
    assert _event(_send(s, 10.0, 0.0, 0.0))['yaw'] == 11.0 and calls == [2]


def test_engaging_the_simulator_runs_no_deovr_or_youtube_step(monkeypatch):
    s, cdp, _ = _engaged(monkeypatch)
    own = [e for e in cdp.evals if e != sites.DETECT and 'readyState' not in e]
    for e in own:
        assert 'movie_player' not in e and 'sharedCanvas' not in e and '__ggl.s' not in e, e
    assert not any(m == 'Input.dispatchMouseEvent' and p.get('type') != 'mouseMoved' for m, p in cdp.sends)
    fs = [p for m, p in cdp.sends if m == 'Runtime.evaluate' and 'requestFullscreen' in p.get('expression', '')]
    assert len(fs) == 1 and fs[0]['userGesture'] is True and s.fs is True
    cdp.fs = False      # the session's full-screen step (B on the 360 sites; on this page B and F are the simulator's)
    s._key('fullscreen')
    assert s.fs is True and len([p for m, p in cdp.sends if 'requestFullscreen' in p.get('expression', '')]) == 2


# ---- only the whitelisted simulator page --------------------------------------------------------------------------

@pytest.mark.parametrize('url', [SIM_URL, sites.SIM_PAGES[0], sites.SIM_PAGES[0] + '?x=1#scene',
                                 'HTTPS://GSFPV.flyreelstudio.eu/en/fly/'])
def test_the_simulator_page_is_recognised(url):
    assert sites.sim_page(url)


@pytest.mark.parametrize('url', ['http://gsfpv.flyreelstudio.eu/en/fly/', 'https://gsfpv.flyreelstudio.eu/en/',
                                 'https://gsfpv.flyreelstudio.eu/en/sound/', 'https://gsfpv.flyreelstudio.eu/en/fly/x',
                                 'https://gsfpv.flyreelstudio.eu:8443/en/fly/', 'https://a@gsfpv.flyreelstudio.eu/en/fly/',
                                 'https://gsfpv.flyreelstudio.eu.evil.example/en/fly/',
                                 'https://flyreelstudio.eu/en/fly/', 'https://deovr.com/', 'https://www.youtube.com/',
                                 '', None, 'about:blank'])
def test_no_other_address_gets_the_simulator_adapter(url):
    assert not sites.sim_page(url)


def test_the_whitelist_is_the_simulator_tabs_fly_page():
    p = urllib.parse.urlsplit(gsim.PAGES['fly'])
    assert sites.SIM_PAGES == ('%s://%s%s' % (p.scheme, p.netloc, p.path),)
    assert urllib.parse.urlsplit(SIM_URL).netloc == sites.SIM_HOST


def test_detect_decides_the_simulator_host_first_and_only_by_its_page():
    d = sites.DETECT
    assert sites.SIM_DETECT in d
    assert d.index(sites.SIM_DETECT) < d.index('ytd-consent') < d.index('sharedCanvas')
    assert '"%s"' % sites.SIM_HOST in sites.SIM_DETECT and '["%s"]' % sites.SIM_PAGES[0] in sites.SIM_DETECT
    assert 'site:' in sites.SIM_DETECT and ':null,fs}' in sites.SIM_DETECT   # the host, other page: no site at all


def test_open_adapter_checks_the_page_again_in_python():
    class C:
        def __init__(self, href):
            self.href = href

        def evaluate(self, expr, timeout=30.0, **_k):
            return self.href if expr == 'location.href' else {'site': sites.SIM_SITE, 'fs': False}
    a, notice, info = sites.open_adapter(C(SIM_URL))
    assert isinstance(a, sites.Sim) and notice is None and info['site'] == sites.SIM_SITE
    a, notice, info = sites.open_adapter(C('https://gsfpv.flyreelstudio.eu/en/sound/'))
    assert a is None and info['site'] is None


# ---- keys on the simulator page (lead 31, 06.12) ------------------------------------------------------------------
# The simulator binds P (pause), B (feedback), Z/X (course editor), G, F, Esc, R (back to the start) ...
# (review-30/gsfpv-headtrack-result.md). On its page only R stays ours, and it still reaches the page.

KEY_HARNESS = r"""
let h=null;const got=[];
globalThis.addEventListener=(t,f,c)=>{if(t==='keydown')h=f};
globalThis.window={__gglKey:k=>got.push(k)};
globalThis.location={hostname:process.argv[1]};
%s
const out={};
for(const [code,shift] of JSON.parse(process.argv[2])){
 let pd=0;const n=got.length;
 h({code,shiftKey:shift,ctrlKey:false,altKey:false,metaKey:false,composedPath:()=>[{tagName:'CANVAS'}],
    target:{tagName:'CANVAS'},preventDefault(){pd=1},stopImmediatePropagation(){}});
 out[(shift?'Shift+':'')+code]={ours:got.length>n?got[got.length-1]:null,page:!pd};
}
console.log(JSON.stringify(out));
"""
PRESSES = [['KeyR', False], ['KeyR', True], ['KeyP', False], ['KeyB', False], ['KeyZ', False], ['KeyX', False],
           ['KeyG', False], ['KeyF', False], ['Escape', False], ['KeyB', True], ['KeyW', False]]


def _press(host):
    import json
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not on PATH')
    js = KEY_HARNESS % (session.KEY_JS % session.key_js_args())
    r = subprocess.run([node, '-e', js, host, json.dumps(PRESSES)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_on_the_simulator_page_every_key_reaches_the_simulator_and_r_also_recentres():
    got = _press(sites.SIM_HOST)
    assert got['KeyR'] == {'ours': 'recentre', 'page': True}          # back to the start AND yaw zero
    assert got['Shift+KeyR'] == {'ours': 'recentre', 'page': False}   # centre only (the simulator binds no Shift+R)
    for k in ('KeyP', 'KeyB', 'KeyZ', 'KeyX', 'KeyG', 'KeyF', 'Escape', 'Shift+KeyB', 'KeyW'):
        assert got[k] == {'ours': None, 'page': True}, k


def test_the_360_sites_keep_their_keys():
    got = _press('deovr.com')
    for k, action in (('KeyR', 'recentre'), ('KeyP', 'predict'), ('KeyB', 'fullscreen'), ('KeyZ', 'narrow'),
                      ('KeyX', 'wide'), ('KeyG', 'one'), ('Shift+KeyR', 'recentre'), ('Shift+KeyB', 'fullscreen')):
        assert got[k] == {'ours': action, 'page': False}, k
    for k in ('KeyF', 'Escape', 'KeyW'):
        assert got[k] == {'ours': None, 'page': True}, k


def test_the_page_script_formats_and_carries_both_key_maps():
    js = session.PAGE_JS % ((session.IDLE_S * 1000,) + session.key_js_args())
    assert '"Shift+KeyR": "recentre"' in js and '"KeyP": "predict"' in js and '"%s"' % sites.SIM_HOST in js
    assert set(session.SIM_KEYS) == {'KeyR', 'Shift+KeyR'}


def test_the_simulator_lines_name_its_keys_not_ours(monkeypatch):
    s, cdp, lines = _engaged(monkeypatch, head=(0.0, 0.0, 0.0))
    on = [ln for ln in lines if ln.startswith('web360: ShramkoGSFPV found')]
    assert on and 'Shift+R centre only' in on[0] and 'B full screen' not in on[0] and 'P raw pose' not in on[0]
    assert 'Esc also pauses the simulator' in session.SIM_FS_LEFT_LINE and 'B in' not in session.SIM_FS_LEFT_LINE


# ---- review 31 M1: the simulator rewrites its own address (history.replaceState) --------------------------------

class LoopCDP(PageCDP):
    """PageCDP for the session's own control loop: at each poll the next scripted step runs first (a navigation,
    the head turning, Esc), and what the loop had left is noted; no step left = the loop stops."""

    def __init__(self, s, steps):
        import queue
        super().__init__()
        self.events = queue.Queue()
        self.s, self.steps, self.seen = s, list(steps), []

    def evaluate(self, expr, timeout=30.0, **_k):
        if expr.startswith("document.readyState==='complete'?"):        # the control loop's poll only
            s = self.s
            self.seen.append((s.state, s.adapter, s.pose_map.yaw0, s.fs))
            if self.steps:
                self.steps.pop(0)()
            else:
                s._stop.set()
        return super().evaluate(expr, timeout, **_k)


def _fs_calls(cdp):
    return len([p for m, p in cdp.sends if m == 'Runtime.evaluate' and 'requestFullscreen' in p.get('expression', '')])


def test_the_simulator_rewriting_its_own_address_is_the_same_page(monkeypatch):
    """boot.ts scene open, course.ts ?course=, rooms.ts ?room= are Page.navigatedWithinDocument: the same page (no
    re-engage, no new yaw zero, no full screen after the user's Esc, no second on-line); a reload re-engages."""
    for name in ('deovr_fullscreen', 'deovr_zoom_min', 'deovr_quality_top', 'deovr_bar'):
        monkeypatch.setattr(sites, name, lambda *a, **k: pytest.fail('DeoVR step on the simulator page'))
    monkeypatch.setattr(session, 'POLL_S', 0.02)
    stats = {'pose_event': threading.Event(), 'pose': {'yaw': 30.0, 'pitch': 0.0, 'roll': 0.0, 't_dev_us': 1}}
    lines, got = [], []
    s = session.Web360Session(SIM_URL, stats, say=lines.append, status_every=1e9)
    s.predict.pose = lambda y, p, r, *a: (y, p, r)
    page = sites.SIM_PAGES[0]

    def nav(kind, query, head=None):
        def step():
            if head is not None:
                stats['pose'] = dict(stats['pose'], yaw=head)
            s.cdp.href = page + query
            s._nav = (kind, page + query)
        return step

    def esc():
        s.cdp.fs = False                    # Esc: the simulator pauses and full screen closes

    def pose():
        got.append(_event(_send(s, 70.0, 0.0, 0.0))['yaw'])

    steps = [lambda: None,                                  # poll 1: the simulator found, engaged at head yaw 30
             nav('same', '?scene=hall', head=70.0),         # a scene picked with the head turned 40 deg
             nav('same', '?scene=hall&course=c1'), nav('same', '?scene=hall&room=r7'),
             pose, esc, nav('same', '?scene=dock'),          # a scene picked in the pause menu after Esc
             nav('new', '?scene=dock'), lambda: None]       # a reload: a new document
    s.cdp = cdp = LoopCDP(s, steps)
    s.state = 'search'                      # as after start(): the page is being looked for
    s._control()
    seen = cdp.seen
    a = seen[1][1]
    assert seen[1][:3] == ('track', a, 30.0) and isinstance(a, sites.Sim)
    assert all(x[:3] == ('track', a, 30.0) for x in seen[1:8]), seen          # no gap, same adapter, same zero
    assert got == [40.0]                                                      # no new zero without R
    assert seen[7][3] is False and session.SIM_FS_LEFT_LINE in lines          # the user's Esc stands
    on = [ln for ln in lines if ln.startswith('web360: ShramkoGSFPV found')]
    assert seen[8][0] == 'search' and seen[-1][0] == 'track' and seen[-1][1] is not a and seen[-1][2] == 70.0
    assert len(on) == 2 and _fs_calls(cdp) == 1, (on, _fs_calls(cdp))         # the reload: still no full screen
    assert session._same_page(page + '?scene=a', SIM_URL) and not session._same_page(page, 'https://example.com/')
    assert not session._same_page('https://deovr.com/a?x=1', 'https://deovr.com/a?x=2')     # 360 sites as before


# ---- review 31 minors -----------------------------------------------------------------------------------------------

def _node(js, *args):
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not on PATH')
    r = subprocess.run([node, '-e', js] + list(args), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    import json
    return json.loads(r.stdout)


def test_a_pose_that_is_not_a_number_never_reaches_the_page(monkeypatch):
    """m2: max(-90, min(90, nan)) is 90: a NaN pitch went out as head straight up. Now that pose is skipped (a gap =
    no tracking by the contract) and the yaw zero keeps the last real head yaw."""
    s, cdp, _ = _engaged(monkeypatch, head=(30.0, 0.0, 0.0))
    _send(s, 45.0, 0.0, 0.0)                                        # the last real head pose
    n = len(cdp.nowait)
    for bad in ((40.0, float('nan'), 0.0), (float('nan'), 0.0, 0.0), (40.0, 0.0, float('inf')),
                (float('-inf'), 0.0, 0.0)):
        assert s._send(bad + ({'t_dev_us': 3},)) is False, bad
    assert len(cdp.nowait) == n and s._head == (45.0, 0.0, 0.0)
    s._key('recentre')                                              # R after the bad poses: the real head yaw
    assert s.pose_map.yaw0 == 45.0
    assert _event(_send(s, 50.0, 2.0, 0.0)) == {'yaw': 5.0, 'pitch': 2.0, 'roll': 0.0}


GUARD_HARNESS = r"""
const got=[];
globalThis.CustomEvent=class{constructor(n,o){this.type=n;this.detail=o.detail}};
globalThis.__gglLat={mark:t=>got.push('mark')};
globalThis.window={dispatchEvent:e=>got.push(e.type),__gglLat};
globalThis.location=new URL(process.argv[1]);
eval(process.argv[2]);
console.log(JSON.stringify(got));
"""


@pytest.mark.parametrize('href,want', [
    (SIM_URL, ['shramko-headpose', 'mark']), (sites.SIM_PAGES[0] + '?scene=a#x', ['shramko-headpose', 'mark']),
    ('https://example.com/en/fly/', []), ('https://gsfpv.flyreelstudio.eu/en/', []),
    ('https://gsfpv.flyreelstudio.eu:8443/en/fly/', []), ('http://gsfpv.flyreelstudio.eu/en/fly/', [])])
def test_a_pose_sent_while_the_window_leaves_the_simulator_reaches_no_other_page(monkeypatch, href, want):
    """m3: the 100 Hz pump may send before the control thread sees Page.frameNavigated: the expression itself
    checks the document it runs in (run under node with that document's location)."""
    s, cdp, _ = _engaged(monkeypatch, head=(0.0, 0.0, 0.0))
    expr = _send(s, 10.0, 0.0, 0.0)
    assert _node(GUARD_HARNESS, href, expr) == want


CANVAS_HARNESS = r"""
const [href,w]=[process.argv[1],+process.argv[2]];
globalThis.location=new URL(href);
const cv={width:300,height:150,getBoundingClientRect:()=>({width:w,height:w?400:0,x:0,y:0})};
globalThis.document={fullscreenElement:null,getElementById:()=>null,querySelectorAll:q=>q==='canvas'?[cv]:[],
 scripts:[]};
console.log(JSON.stringify(eval(process.argv[3])));
"""


def test_detect_takes_only_a_visible_canvas_on_the_simulator_page():
    """m4: a hidden or zero-size canvas (300x150 by default) is not the simulator's drawn view."""
    assert _node(CANVAS_HARNESS, SIM_URL, '800', sites.DETECT)['site'] == sites.SIM_SITE
    assert _node(CANVAS_HARNESS, SIM_URL, '0', sites.DETECT)['site'] is None


def test_no_visible_canvas_does_not_stop_the_session(monkeypatch):
    """m4: proof.canvas_rect is None when no canvas is visible; full screen and the pointer step skip it (it was a
    TypeError out of _engage, and the session stopped)."""
    monkeypatch.setattr(proof, 'canvas_rect', lambda cdp: None)
    s, cdp, lines = _engaged(monkeypatch, head=(0.0, 0.0, 0.0))
    assert s.state == 'track' and isinstance(s.adapter, sites.Sim) and s.fs is True
    assert not any(m == 'Input.dispatchMouseEvent' for m, p in cdp.sends)
    cdp.fs = False
    s._key('fullscreen')
    assert s.fs is True and _fs_calls(cdp) == 2


def test_the_status_line_names_f_and_follows_the_simulators_own_full_screen(monkeypatch):
    """G8 (lead 31): after Esc the status line said "B full screen" (B = the simulator's feedback form) and kept
    saying it after the simulator's own F restored full screen."""
    for name in ('deovr_fullscreen', 'deovr_zoom_min', 'deovr_quality_top', 'deovr_bar'):
        monkeypatch.setattr(sites, name, lambda *a, **k: pytest.fail('DeoVR step on the simulator page'))
    monkeypatch.setattr(session, 'POLL_S', 0.02)
    stats = {'pose_event': threading.Event(), 'pose': {'yaw': 0.0, 'pitch': 0.0, 'roll': 0.0, 't_dev_us': 1}}
    lines, status = [], []
    s = session.Web360Session(SIM_URL, stats, say=lines.append, status_every=1e9)
    s.predict.pose = lambda y, p, r, *a: (y, p, r)

    def esc():
        s.cdp.fs = False                    # Esc: the simulator pauses and full screen closes

    def f_key():
        s.cdp.fs = True                     # the simulator's own F: full screen again

    def note():
        status.append(s.status_line())

    s.cdp = LoopCDP(s, [lambda: None, esc, lambda: None, note, f_key, lambda: None, note])
    s.state = 'search'
    s._control()
    assert 'F full screen' in status[0] and 'B full screen' not in status[0], status
    assert 'full screen' not in status[1] and s.fs is True, status
