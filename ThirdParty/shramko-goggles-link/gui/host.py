"""Lane A: the program window (`--gui`). `gui.launch(argv)` calls `main(argv)`.

Two hosts for the same HTML (gui/ui/shell.html + screens):
  * the window: pywebview with `js_api=Desktop(...)`; its `closing` event goes through `Desktop.closing()` (S1);
  * the fallback when pywebview or WebView2 is missing (or SHRAMKO_GUI_HOST=browser): the default browser on
    http://127.0.0.1:<random port>/<random token>/ . The server binds 127.0.0.1 only; every request outside
    /<token>/ or with another Host header gets 403. The JS API is the same object (`window.pywebview.api`, a shim
    of POSTs injected into the shell), events come by long poll; closing the tab sends a beacon, and with no poll
    for HEARTBEAT_S the page counts as closed: both end in `Desktop.closing()` (S1), as the window close does.
Both hosts serve the files from one local server; the window loads the same address (pywebview injects its API).

S1 exits bound here: window close (closing -> Desktop.closing -> Session.clean_stop('window')), an exception from
the window loop (clean_stop('exception')), SIGTERM / SIGBREAK / SIGHUP (clean_stop('signal')) and interpreter exit
(atexit, clean_stop('exit')). The one-copy guard is taken before any window, exactly like the console.
"""
import atexit
import collections
import html.parser
import http.server
import json
import logging
import os
import queue
import secrets
import signal
import sys
import threading
import time
import webbrowser
from pathlib import Path

from gui import jsapi as js
from gui import texts

UI_DIR = Path(__file__).resolve().parent / 'ui'
HOST_ENV = 'SHRAMKO_GUI_HOST'          # 'browser' = the fallback host even when the window is available
HEARTBEAT_S = 60.0                     # fallback: no event poll for this long = the page is gone
BYE_GRACE_S = 5.0                      # fallback: a reload polls again within this; a closed tab does not
FIRST_POLL_S = 120.0                   # fallback: no page ever polled (never opened, closed while loading) = gone
POLL_S = 25.0                          # one long poll waits at most this long
DRAIN_S = 1.0                          # window close: events already queued reach the page within this
WINDOW_SIZE = (1100, 760)
# U1 (plan section 13): the app icon from packaging/icon, in the source tree or in the bundle (the spec's lane A
# datas block puts it at the same relative path). Served by the http host at these names (the fallback's favicon,
# and a logo the shell may use); /favicon.ico at the server root too, since browsers ask there without the token.
ICON_DIR = ('packaging', 'icon')
ICON_FILES = {'favicon.ico': ('shramko-goggles-link.ico', 'image/x-icon'),
              'shramko-goggles-link.png': ('shramko-goggles-link.png', 'image/png')}   # the shell's logo (3b)
# Lane D / G6 (lead 25): the author's photo is served from docs/assets (source tree or bundle, spec lane D
# photo block); no second copy of the binary under gui/ui.
ASSET_FILES = {'community/andrii-shramko.webp': (('docs', 'assets'), 'andrii-shramko.webp', 'image/webp')}
APP_ID = 'Shramko.GogglesLink'         # from source only: the taskbar shows our icon, not python.exe's group
TYPES = {'.html': 'text/html; charset=utf-8', '.json': 'application/json', '.js': 'text/javascript',
         '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon',
         '.webp': 'image/webp'}                                            # lane D: the author's photo


class Bus:
    """Python -> JS events (gui/jsapi.EVENTS). Keeps the last payload of each event (HomeApi.status/stats) and
    hands every event to the sinks (the window, the fallback's event log). Never raises."""

    def __init__(self):
        self.last = {}
        self.sinks = []
        self._lock = threading.Lock()

    def emit(self, name, payload):
        payload = texts.window_payload(name, payload)   # u161-ux S2 items 2, 10: window words, the consent code
        with self._lock:
            self.last[name] = payload
            sinks = list(self.sinks)
        for sink in sinks:
            try:
                sink(name, payload)
            except Exception:  # noqa: BLE001
                pass


class EventLog:
    """The fallback's event queue: numbered events for the long poll."""

    def __init__(self, keep=500):
        self.items = []
        self.seq = 0
        self.keep = keep
        self.cond = threading.Condition()

    def __call__(self, name, payload):
        with self.cond:
            self.seq += 1
            self.items.append((self.seq, name, payload))
            del self.items[:-self.keep]
            self.cond.notify_all()

    def after(self, n, wait_s):
        end = time.monotonic() + wait_s
        with self.cond:
            while True:
                out = [e for e in self.items if e[0] > n]
                left = end - time.monotonic()
                if out or left <= 0:
                    return out
                self.cond.wait(left)


class WindowSink:
    """Events into the pywebview window from one thread of its own: a blocked GUI thread (closing) never blocks
    the session thread that emits. close() (before the window is destroyed): what is queued gets DRAIN_S to reach
    the page, then nothing more goes to the window (K3: evaluate_js on a disposed WebView2)."""

    def __init__(self, window):
        self.window = window
        self.q = queue.Queue()
        self.closed = threading.Event()
        threading.Thread(target=self._run, name='ggl-window-events', daemon=True).start()

    def __call__(self, name, payload):
        if not self.closed.is_set():
            self.q.put((name, payload))

    def close(self, drain_s=DRAIN_S):
        end = time.monotonic() + drain_s
        while self.q.unfinished_tasks and time.monotonic() < end and not self.closed.is_set():
            time.sleep(0.02)
        self.closed.set()

    def _run(self):
        while True:
            name, payload = self.q.get()
            try:
                if not self.closed.is_set():
                    self.window.evaluate_js('window.ggl && window.ggl.emit(%s, %s)'
                                            % (json.dumps(name), json.dumps(payload)))
            except Exception:  # noqa: BLE001 - the window is gone or not loaded yet
                pass
            finally:
                self.q.task_done()


class GoneWindowFilter(logging.Filter):
    """K3: pywebview logs 'Error occurred in script' with a traceback when an evaluate_js call meets the disposed
    WebView2 (the window closed while an event was on its way). That is the window's end, not an error: dropped.
    Every other pywebview record passes."""

    def filter(self, record):
        exc = record.exc_info[1] if record.exc_info else None
        text = '%s %s' % (type(exc).__name__, exc) if exc is not None else ''
        return 'ObjectDisposed' not in text and 'disposed object' not in text


# FA2-2b (G8 A2, lead 26): a session started 15 s after a Stop with no click (fallback host). Each call carries an
# id unique to this page and call; a start also carries the page's one-use click token. The server never delivers
# an id twice and runs a start only with the current token (then rotates it): a replayed or re-sent POST, or a
# POST that did not come from the page's own call, starts nothing.
START_METHODS = ('home.start', 'home.uninstall', 'home.restore_usb', 'goggles.watch_web360', 'goggles.play360',
                 'goggles.start_bridge', 'goggles.n3_report')
STALE_START_TEXT = ('This start was not a new click in the window (it came twice or from elsewhere): nothing was '
                    'started. Click the button again.')
CALLS_KEPT = 512                       # ids remembered (a replay comes within seconds)

SHIM = """<script>(function(){'use strict';
const T=%(base)s, NS=%(ns)s, ST=%(start)s; let tok=%(tok)s, seq=0;
const PG=Math.random().toString(36).slice(2)+Date.now().toString(36);
function call(ns,m,a){const b={args:a,id:PG+'.'+(++seq)};if(ST.indexOf(ns+'.'+m)>=0)b.tok=tok;
 return fetch(T+'api/'+ns+'/'+m,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})
 .then(r=>r.json()).then(r=>{if(r&&r.tok)tok=r.tok;if(r&&r.__error)throw new Error(r.__error);return r.value;});}
const api={};for(const ns in NS){if(ns==='desktop'){NS[ns].forEach(m=>api[m]=(...a)=>call(ns,m,a));continue;}
 api[ns]={};NS[ns].forEach(m=>api[ns][m]=(...a)=>call(ns,m,a));}
window.pywebview={api:api,fallback:true};let after=0;
function poll(){fetch(T+'events?after='+after).then(r=>r.json()).then(d=>{(d.events||[]).forEach(e=>{after=e[0];
 if(window.ggl)window.ggl.emit(e[1],e[2]);});poll();}).catch(()=>setTimeout(poll,2000));}
window.addEventListener('DOMContentLoaded',poll);
window.addEventListener('pagehide',()=>{try{navigator.sendBeacon(T+'bye');}catch(e){}});
window.dispatchEvent(new Event('pywebviewready'));
})();</script>"""


class _InjectAt(html.parser.HTMLParser):
    """K2: where the fallback's shim goes: at the first real <script> start tag or </head>, whichever comes first.
    The parser skips comments, attribute values and script text (shell.html names `<script>` in a comment)."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.at = None

    def handle_starttag(self, tag, attrs):
        if self.at is None and tag == 'script':
            self.at = self.getpos()

    def handle_endtag(self, tag):
        if self.at is None and tag == 'head':
            self.at = self.getpos()


def inject_shim(body, shim):
    """`body` (the shell's bytes, utf-8) with `shim` placed by _InjectAt; with no such tag, at the end (the shim
    then announces itself with the `pywebviewready` event the shell waits for)."""
    text = body.decode('utf-8')
    p = _InjectAt()
    p.feed(text)
    p.close()
    if p.at is None:
        return (text + '\n' + shim).encode('utf-8')
    line, col = p.at
    lines = text.split('\n')                 # HTMLParser counts lines by '\n'; col is in characters
    off = sum(len(x) + 1 for x in lines[:line - 1]) + col
    return (text[:off] + shim + '\n' + text[off:]).encode('utf-8')


def asset_file(parts, name):
    """A file at the same relative path in the frozen bundle (sys._MEIPASS) or the source tree, or None."""
    bases = [Path(__file__).resolve().parent.parent]
    mei = getattr(sys, '_MEIPASS', None)
    if mei:
        bases.insert(0, Path(mei))
    for base in bases:
        p = base.joinpath(*parts, name)
        if p.is_file():
            return p
    return None


def icon_file(name='shramko-goggles-link.ico'):
    """U1: the icon file from the frozen bundle (sys._MEIPASS) or the source tree, or None."""
    return asset_file(ICON_DIR, name)


def set_app_id(frozen=None):
    """U1, from source: an own AppUserModelID, so the taskbar button shows the window's icon instead of grouping
    under python.exe. The built exe keeps the default (its pinned / Start-menu shortcut groups with it)."""
    frozen = getattr(sys, 'frozen', False) if frozen is None else frozen
    if frozen or os.name != 'nt':
        return False
    try:
        import ctypes
        return ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID) == 0
    except Exception:  # noqa: BLE001
        return False


def api_methods():
    """{namespace: [method]} JS may call in the fallback: exactly the contract's names (no `closing`)."""
    out = {ns: sorted(js.public_methods(cls)) for ns, cls in js.NAMESPACES.items()}
    out['desktop'] = ['api_version', 'version']
    return out


GONE_ERRORS = (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)


class QuietHTTPServer(http.server.ThreadingHTTPServer):
    """FA3-3 (G8 A3, lead 26): a closed tab aborts its long event poll mid-answer; that is the page leaving, not a
    fault, so no traceback goes to the run log. Any other handler error keeps the standard report."""

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], GONE_ERRORS):
            return
        super().handle_error(request, client_address)


class UiServer:
    """gui/ui over http on 127.0.0.1 only, under a random per-run token. api=None: files only (the window, whose
    API pywebview injects); api=Desktop: also /api/, /events and /bye (the browser fallback)."""

    def __init__(self, api=None, root=UI_DIR, token=None, on_gone=None, heartbeat_s=HEARTBEAT_S,
                 first_poll_s=FIRST_POLL_S):
        self.api, self.root = api, Path(root).resolve()
        self.token = token or secrets.token_urlsafe(24)
        self.events = EventLog()
        self.on_gone = on_gone
        self.heartbeat_s, self.first_poll_s = heartbeat_s, first_poll_s
        self.started = time.monotonic()
        self.loaded = None            # when the shell page was last served (K2: the no-poll close arms from here)
        self.last_poll = None
        self.polls = 0
        self._gone = threading.Event()
        self._serving = False
        self.click_token = secrets.token_urlsafe(16)    # FA2-2b: one start per token
        self._calls = collections.OrderedDict()         # FA2-2b: call id -> answer (None while it runs)
        self._calls_lock = threading.Lock()
        self.httpd = QuietHTTPServer(('127.0.0.1', 0), self._handler())
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]

    @property
    def base(self):
        return '/%s/' % self.token

    @property
    def url(self):
        return 'http://127.0.0.1:%d%s' % (self.port, self.base)

    def start(self):
        self._serving = True
        self.started = time.monotonic()
        threading.Thread(target=self.httpd.serve_forever, name='ggl-ui-server', daemon=True).start()
        if self.api is not None and self.on_gone is not None:
            threading.Thread(target=self._watch, name='ggl-ui-heartbeat', daemon=True).start()
        return self

    def close(self):
        try:
            if self._serving:
                self.httpd.shutdown()        # waits for serve_forever: only when it was started
            self.httpd.server_close()
        except Exception:  # noqa: BLE001
            pass

    def _watch(self):
        while not self._gone.wait(min(1.0, self.heartbeat_s, self.first_poll_s)):
            now = time.monotonic()
            ref = self.last_poll if self.last_poll is not None else self.loaded   # K2: armed from the page load
            if ref is not None and now - ref > self.heartbeat_s:
                self.gone('no event poll for %.0f s' % self.heartbeat_s)
            elif ref is None and now - self.started > self.first_poll_s:
                self.gone('the page did not open within %.0f s' % self.first_poll_s)

    def bye(self):
        seen = self.polls

        def later():
            time.sleep(BYE_GRACE_S)
            if self.polls == seen:
                self.gone('the page was closed')
        threading.Thread(target=later, daemon=True).start()

    def gone(self, why):
        if self._gone.is_set():
            return
        self._gone.set()
        if self.on_gone is not None:
            self.on_gone(why)

    def allowed_hosts(self):
        return {'127.0.0.1:%d' % self.port, 'localhost:%d' % self.port}

    def file(self, rel):
        """The file under gui/ui for a path below the token, or None (outside the folder, missing)."""
        rel = rel or 'shell.html'
        p = (self.root / rel).resolve()
        if self.root not in p.parents and p != self.root:
            return None
        return p if p.is_file() else None

    def call(self, ns, method, args, call_id=None, tok=None):
        names = api_methods()
        if method not in names.get(ns, ()):
            return {'__error': 'unknown method %s.%s' % (ns, method)}
        start = '%s.%s' % (ns, method) in START_METHODS
        fresh = None
        with self._calls_lock:
            if call_id is not None:
                if call_id in self._calls:      # FA2-2b: a replayed / re-sent POST is never delivered twice
                    out = self._calls[call_id]
                    return out if out is not None else {'value': js.fail('stale', STALE_START_TEXT)}
                self._calls[call_id] = None
                while len(self._calls) > CALLS_KEPT:
                    self._calls.popitem(last=False)
            if start:
                if not (isinstance(tok, str) and secrets.compare_digest(tok, self.click_token)):
                    out = {'value': js.fail('stale', STALE_START_TEXT), 'tok': self.click_token}
                    if call_id is not None:
                        self._calls[call_id] = out
                    return out
                fresh = self.click_token = secrets.token_urlsafe(16)   # used: the next start needs the new one
        target = self.api if ns == 'desktop' else getattr(self.api, ns)
        try:
            out = {'value': getattr(target, method)(*args)}
        except Exception as e:  # noqa: BLE001 - JS gets a line, never a trace
            out = {'__error': '%s: %s' % (type(e).__name__, e)}
        if fresh is not None:
            out['tok'] = fresh
        if call_id is not None:
            with self._calls_lock:
                if call_id in self._calls:
                    self._calls[call_id] = out
        return out

    def _handler(self):
        srv = self

        class H(http.server.BaseHTTPRequestHandler):
            server_version = 'ShramkoGogglesLink'

            def log_message(self, *a):
                pass

            def _send(self, code, body=b'', ctype='text/plain; charset=utf-8'):
                self.send_response(code)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                if self.command != 'HEAD':
                    self.wfile.write(body)

            def _rel(self):
                """Path below /<token>/, or None (403): wrong token, no token, or a foreign Host header."""
                if self.headers.get('Host', '') not in srv.allowed_hosts():
                    return None
                path = self.path.split('?', 1)[0]
                if not path.startswith(srv.base):
                    return None
                return path[len(srv.base):]

            def _icon(self, name):
                fname, ctype = ICON_FILES[name]
                p = icon_file(fname)
                if p is None:
                    return self._send(404, b'not found')
                return self._send(200, p.read_bytes(), ctype)

            def do_GET(self):
                if (self.path.split('?', 1)[0] == '/favicon.ico'
                        and self.headers.get('Host', '') in srv.allowed_hosts()):
                    return self._icon('favicon.ico')      # U1: the browser's own request, without the token
                rel = self._rel()
                if rel is None:
                    return self._send(403, b'forbidden')
                if rel in ICON_FILES:
                    return self._icon(rel)
                if rel in ASSET_FILES:
                    parts, fname, ctype = ASSET_FILES[rel]
                    p = asset_file(parts, fname)
                    return self._send(200, p.read_bytes(), ctype) if p else self._send(404, b'not found')
                if srv.api is not None and rel == 'events':
                    srv.last_poll, srv.polls = time.monotonic(), srv.polls + 1
                    q = self.path.partition('?')[2]
                    after = 0
                    for part in q.split('&'):
                        k, _, v = part.partition('=')
                        if k == 'after' and v.isdigit():
                            after = int(v)
                    ev = srv.events.after(after, POLL_S)
                    srv.last_poll = time.monotonic()
                    return self._send(200, json.dumps({'events': ev}).encode(), 'application/json')
                p = srv.file(rel)
                if p is None:
                    return self._send(404, b'not found')
                body = p.read_bytes()
                if srv.api is not None and p.name == 'shell.html' and p.parent == srv.root:
                    shim = SHIM % {'base': json.dumps(srv.base), 'ns': json.dumps(api_methods()),
                                   'start': json.dumps(list(START_METHODS)), 'tok': json.dumps(srv.click_token)}
                    body = inject_shim(body, shim)
                    srv.loaded = time.monotonic()
                self._send(200, body, TYPES.get(p.suffix.lower(), 'application/octet-stream'))

            def do_HEAD(self):
                self.do_GET()

            def do_POST(self):
                try:
                    n = int(self.headers.get('Content-Length') or 0)
                except ValueError:
                    n = 0
                if n > (1 << 20):
                    return self._send(413, b'too large')
                raw = self.rfile.read(n) if n > 0 else b''   # read first: a 403 never resets the connection
                rel = self._rel()
                if rel is None or srv.api is None:
                    return self._send(403, b'forbidden')
                if rel == 'bye':
                    srv.bye()
                    return self._send(204)
                parts = rel.split('/')
                if len(parts) != 3 or parts[0] != 'api':
                    return self._send(404, b'not found')
                try:
                    body = json.loads(raw or b'{}')
                    args = body.get('args') or []
                    if not isinstance(args, list):
                        raise ValueError('args')
                except Exception:  # noqa: BLE001
                    return self._send(400, b'bad request')
                cid = body.get('id')
                cid = cid if isinstance(cid, str) and 0 < len(cid) <= 100 else None
                out = srv.call(parts[1], parts[2], args, call_id=cid, tok=body.get('tok'))
                try:
                    data = json.dumps(out, allow_nan=False)
                except ValueError:      # a NaN/Infinity somewhere: answer a strict-JSON failure, never drop the link
                    data = json.dumps(js.fail('not_json', 'The answer had a number that is not a number.'))
                self._send(200, data.encode(), 'application/json')

        return H


# -- the program ----------------------------------------------------------------------------------------------

def window_available():
    """pywebview importable and, on Windows, the WebView2 runtime present."""
    if os.environ.get(HOST_ENV, '').lower() == 'browser':
        return False
    try:
        import webview  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    if os.name == 'nt':
        try:
            from webview.platforms.winforms import _is_chromium
            return bool(_is_chromium())
        except Exception:  # noqa: BLE001
            return False
    return True


def lane_handler(module, name, session, bus, home=None):
    """Lane B / C handler: `cls(session, emit)` (lead decision 4; `session` = stream.Session, `emit` = Bus.emit)
    when its file landed, else (or when that constructor fails) the contract class, whose methods answer
    `not_ready`: the window opens in any case."""
    try:
        mod = __import__('gui.' + module, fromlist=[name])
        cls = getattr(mod, name)
    except Exception:  # noqa: BLE001
        return getattr(js, name)()
    try:
        return cls(session, bus.emit)
    except Exception as e:  # noqa: BLE001
        try:
            sys.stderr.write('gui.%s.%s(session, emit) failed: %r; the screen answers not_ready\n' % (module, name, e))
        except Exception:  # noqa: BLE001
            pass
        return getattr(js, name)()


class Program:
    """Everything the window process holds; built by main(), used by the S1 exits."""

    def __init__(self, session, desktop, bus):
        self.session, self.desktop, self.bus = session, desktop, bus
        self.window = None
        self.server = None
        self.devices = None                    # home.DeviceWatch (build() sets it, main() starts it)
        self.done = threading.Event()
        self.closed = threading.Event()        # Desktop.closing() returned: the window may close now
        self._closing = threading.Lock()

    # S1: the window close. The first close starts the stop on a thread and keeps the window open (it shows
    # "Stopping..."), then closes it; Desktop.closing() runs Session.clean_stop('window') once.
    def on_closing(self):
        if self.closed.is_set():
            return True
        if self._closing.acquire(blocking=False):
            threading.Thread(target=self._close_after_stop, name='ggl-close', daemon=True).start()
        return False

    def _close_after_stop(self):
        try:
            self._exit_stop('window', self.desktop.closing)
        finally:
            self.closed.set()
            self.quit()

    def _exit_stop(self, reason, stop=None):
        """FA2-2a (G8 A2, lead 26): every exit of the process. No new session starts from here, the one clean stop
        runs, then the exit waits until the session thread ended: a stop that gave up while a launcher step was
        still running (a start in progress: service mode, receiver install, the SELinux step, the watchdog start)
        is never followed by an exit that kills that thread mid-step. The window shows 'stopping' meanwhile."""
        close = getattr(self.session, 'close_for_exit', None)
        if close is not None:
            close()
        try:
            if stop is not None:
                stop()
            else:
                self.session.clean_stop(reason)
        finally:
            wait = getattr(self.session, 'wait_ended', None)
            if wait is not None:
                wait()

    def on_gone(self, why):
        """Fallback: the page was closed (beacon) or stopped polling: the same as the window close."""
        self.on_closing()

    def on_signal(self, signum, _frame=None):
        try:
            self._exit_stop('signal')
        finally:
            self.closed.set()
            self.quit()

    def on_exception(self):
        self._exit_stop('exception')

    def at_exit(self):
        self._exit_stop('exit')

    def quit(self):
        self.done.set()
        if self.devices is not None:
            self.devices.stop()
        for sink in list(self.bus.sinks):
            close = getattr(sink, 'close', None)        # K3: no event goes to a destroyed window
            if close is not None:
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass
        w = self.window
        if w is not None:
            try:
                w.destroy()
            except Exception:  # noqa: BLE001
                pass


def install_signals(program):
    for name in ('SIGTERM', 'SIGBREAK', 'SIGHUP'):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            signal.signal(sig, program.on_signal)
        except (ValueError, OSError):
            pass


def build(argv, guard=None, core=None):
    """The objects of one window process (no window yet)."""
    from gui import home as home_mod
    from gui import stream
    bus = Bus()
    core = core if core is not None else stream.LauncherCore(guard=guard)
    session = stream.Session(core, emit=bus.emit)
    version = ''
    try:
        import shramko_goggles_link as sl
        version = sl.__version__
    except Exception:  # noqa: BLE001
        pass
    home = home_mod.HomeApi(session, bus, base_options=list(argv), version=version)
    goggles = lane_handler('goggles', 'GogglesApi', session, bus)
    report = lane_handler('report', 'ReportApi', session, bus)
    sim = lane_handler('sim', 'SimApi', session, bus)                      # lane D: Simulator tab
    community = lane_handler('community', 'CommunityApi', session, bus)    # lane D: Community tab
    update = lane_handler('update', 'UpdateApi', session, bus)              # lane gui-andrey: update notice
    desktop = js.Desktop(home, goggles, report, session, version=version, sim=sim, community=community,
                         update=update)
    program = Program(session, desktop, bus)
    program.devices = home_mod.DeviceWatch(session, bus)   # U3/U4: nogoggles / ready; main() starts it
    home._devices = lambda: program.devices   # U5: Home's Start reads this watch's listing (None: no listing)
    return program


def start_update_check(program, argv):
    """Lane gui-andrey: once at window start, the update notice's background check (gui/update.py UpdateApi._begin:
    respects --no-update-check, never blocks, never raises). Returns the thread or None."""
    begin = getattr(getattr(program.desktop, 'update', None), '_begin', None)
    if begin is None:
        return None
    try:
        return begin(list(argv))
    except Exception:  # noqa: BLE001
        return None


def run_window(program, server):
    import webview
    logging.getLogger('pywebview').addFilter(GoneWindowFilter())
    w = webview.create_window('Shramko Goggles Link', server.url, js_api=program.desktop,
                              width=WINDOW_SIZE[0], height=WINDOW_SIZE[1], background_color='#0e1116')
    program.window = w
    sink = WindowSink(w)
    program.bus.sinks.append(sink)
    w.events.closing += program.on_closing
    w.events.closed += lambda: sink.close(0)      # K3: a window gone any other way gets no more pushes
    set_app_id()
    icon = icon_file()
    webview.start(private_mode=True, icon=str(icon) if icon else None)   # U1: title bar + taskbar (WinForms)


def _open_browser(url):
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001
        pass


def run_browser(program, server):
    program.bus.sinks.append(server.events)
    # FA3-2 (G8 A3): flushed, so the windowed build's block-buffered stdout shows the URL now, not at the exit
    print('The program window opens in your browser: %s' % server.url, flush=True)
    # FA3-2: on its own thread. webbrowser.open waits for a BROWSER command to end (GenericBrowser p.wait(); G8 A3's
    # stand-in was cmd.exe), and a main thread held there never reaches the loop below, so no exit ends the process
    threading.Thread(target=_open_browser, args=(server.url,), name='ggl-open-browser', daemon=True).start()
    while not program.done.wait(0.5):
        pass


def main(argv):
    import shramko_goggles_link as sl
    try:
        guard = sl.take_instance_guard([])        # one copy per PC, before any window (rc 3 = another copy)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 1
    program = build(argv, guard=guard)
    atexit.register(program.at_exit)
    install_signals(program)
    use_window = window_available()
    server = UiServer(api=None if use_window else program.desktop, on_gone=program.on_gone).start()
    program.server = server
    if program.devices is not None:
        program.devices.start()                   # read-only PnP listing, every 2 s while no session runs
    start_update_check(program, argv)             # the console's daily update check, in the background (gui/update.py)
    code = 0
    try:
        (run_window if use_window else run_browser)(program, server)
    except BaseException:  # noqa: BLE001 - S1: a crash of the window loop stops the session first
        program.on_exception()
        code = 1
        raise
    finally:
        program.at_exit()
        server.close()
        try:
            sl._stop_bundled_adb()
        except Exception:  # noqa: BLE001
            pass
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
