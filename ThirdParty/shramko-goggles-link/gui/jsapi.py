"""The one bridge between the window's JavaScript and the Python core (train GUI, lead contract file, frozen).

pywebview exposes the public methods of the `js_api` object and of its public attribute objects to JavaScript as
`window.pywebview.api.<namespace>.<method>(...)`, each returning a Promise. The object is `Desktop`; its three
namespaces are the lanes' handlers:

    home.*     HomeApi     lane A  gui/home.py     window, Home, Start/Stop, Picture, Diagnostics, About, settings
    goggles.*  GogglesApi  lane B  gui/goggles.py  device table, Watch DeoVR 360 (web360), 360 file, Goggles 2/Integra, N3
    report.*   ReportApi   lane C  gui/report.py   Report a problem over orchestrator/feedback.py
    sim.*      SimApi      lane D  gui/sim.py      Simulator tab: opens a whitelisted ShramkoGSFPV page in the browser
    community.* CommunityApi lane D gui/community.py Community tab: author, honor board, everyone, how to join
    update.*   UpdateApi   lane gui-andrey gui/update.py  "a newer version exists" banner (orchestrator/update_notice)

A lane subclasses its base class here in its own file and implements every method; it does not add a method JS can
call without a contract change by the lead (tests/test_gui_contract.py pins the names and signatures).

Rules every method keeps:
  * No flag is re-implemented. Each method calls the launcher's existing function for that mode (plan section 2).
  * Every session (picture, web360, 360 file, Goggles 2/Integra bridge, uninstall, restore USB) is started only
    through `Session.run_session()` (lane A, gui/stream.py): one live session per process, a second start is
    refused with `busy`. Lanes B and C never start threads, adb or USB themselves.
  * Results are plain JSON values: `ok(...)` -> {'ok': True, ...}; `fail(code, text)` -> {'ok': False, 'error':
    {'code': ..., 'text': ...}}. The window shows `text`; it never shows a Python trace.
  * Nothing in this module imports pywebview, touches USB, adb or the goggles at import time.

Safety contract S1 (single exit path): Stop, closing the window, an exception in the window thread, SIGTERM and
interpreter exit all end in `Session.clean_stop(reason)`, which performs exactly the console's Ctrl+C stop:
the dead-man stop request to the goggles (orchestrator/deadman.py), the launcher's `stop_once()` (stop the receiver,
SELinux back to enforcing, /vendor read-only), `eyepiece_pc.web360_stop(args)` for a web360 session (the browser
never outlives the program, the display mode comes back), then the session thread is joined. A windowed process has
no console, so `deadman`'s SetConsoleCtrlHandler never sees the window close: `Desktop.closing()` is the hook the
host binds to pywebview's `closing` event, and it returns only after `clean_stop` finished. A hard kill falls back
to the goggles' own watchdog and keep-alive (no handler can run).
"""
import inspect

API_VERSION = 1

# Events Python -> JS: the host calls window.ggl.emit(name, payload) (shell.html). Payloads are JSON objects.
EVENTS = {
    'status':      "{'state': 'idle'|'starting'|'waiting'|'picture'|'stopping'|'ended'|'error', 'kind': SESSION_KINDS or None, 'text': str}",
    'stats':       "the sender's stats keys the console prints: shown, dropped, decode_us, lat_p50_ms, lat_p95_ms, send_fps, paused, health",
    'picture':     "{'capture': str, 'encoder': str, 'fps': int, 'shown': int}  (the launcher's on_picture)",
    'pose':        "{'yaw': float, 'pitch': float, 'roll': float, 'age_ms': float}  (stats['pose'], for the 360 indicator)",
    'goggles_log': "{'line': str}  (on_goggles_log)",
    'health':      "{'temp_c': float|None, 'battery_pct': int|None, 'state': 'ok'|'warn'|'stop'|'unknown', 'why': str}",
    'report_offer': "{'trigger': 'error'|'trouble'|'unclean', 'text': str}  (where the console prints OFFER_*)",
    'session_end': "{'kind': str, 'reason': str, 'clean': bool, 'text': str}",
    # u164-q Q2 (lead 33): once per 360 session when its page keeps drawing slowly (gui/stream.Events.slow_draw_line)
    'notice':      "{'kind': str, 'id': 'slow_draw'|'slow_refresh', 'n': int, 'gpu': str|None, 'text': str}  (English text; the "
                   "360 screen shows video360.slow_draw / video360.slow_draw_nogpu)",
    # u161-quality B1 item 2 (lead 28): the settings the session runs with, from its own run-log lines and plan
    'settings':    "{'path': 'receiver'|'bridge', 'preset': str|None, 'fps': int|None, 'mbit': float|None, "
                   "'vbv_frames': int|None, 'encoder': str|None, 'encoder_preset': str|None, 'capture': str|None, "
                   "'chain': 'gpu'|'copy'|None, "
                   "'change': None | {'why': 'step_down'|'step_up'|'idr_cap'|'bridge_fallback'|'bridge_slow', "
                   "'from': {'fps', 'mbit'}, 'to': {'fps', 'mbit'}}}  (gui/stream.Events.settings_line). "
                   "encoder_preset = the words the sender passes to the encoder (eyepiece_pc.encoder_words, review 29 "
                   "M1: 'p1 ull', 'veryfast low_delay_brc'), never the plan's raw words; preset on the bridge = the chip "
                   "its start passed ('' = Auto); chain = the picture stays on the screen's GPU or is copied",
}

SESSION_KINDS = ('picture', 'web360', 'play360', 'bridge', 'uninstall', 'restore_usb', 'n3_report')
STOP_REASONS = ('button', 'window', 'exception', 'signal', 'exit', 'ended')
WEB360_TARGETS = ('deovr', 'youtube')          # or an http(s) address, as `--web360=<address>`
REPORT_TRIGGERS = ('user', 'error', 'trouble', 'unclean')   # = orchestrator/feedback.TRIGGERS
REPORT_GROUPS = (1, 2, 3, 4, 5)                # = feedback.GROUPS; default ticked 1, 2, 3 (feedback.DEFAULT_TICKED)
SETTINGS_FILE = 'settings.json'                # eyepiece-pc/settings.py: %APPDATA%\ShramkoGogglesLink\settings.json (Windows); the window's choices: block `window`
DEOVR_COUNT_PATH = '/go/deovr?from=goggles-app&v={version}'   # lead 24 decision 1: one GET, not followed
SIM_LINK_KINDS = ('fly', 'more', 'sound')      # = gui/sim.LINKS keys (lane D); the page passes a kind, never a URL
COMMUNITY_KINDS = ('code', 'goggles_test', 'translation', 'bug_report', 'review', 'idea', 'help')   # no 'recommendation' (owner 04.12)
UPDATE_WHERE = ('banner', 'about')             # the Download buttons of the update notice (= utm_content)
COMMUNITY_FEED_URLS = (                        # lane D: the only network reads of the Community tab, in this order
    'https://raw.githubusercontent.com/AndriiShramko/shramko-goggles-link/update-feed/community.json',
    'https://cdn.jsdelivr.net/gh/AndriiShramko/shramko-goggles-link@update-feed/community.json',
)


def ok(**values):
    return {'ok': True, **values}


def fail(code, text):
    return {'ok': False, 'error': {'code': str(code), 'text': str(text)}}


class Session:
    """Lane A (gui/stream.py). The only owner of a live session and of the S1 exit path."""

    def run_session(self, kind, options):
        """Start one session of `kind` (SESSION_KINDS) with launcher options `options` (list of str, exactly what
        the console would get) in a worker thread, through the launcher's own path. Returns ok(kind=...) or
        fail('busy', ...) when a session runs, fail('refused', <launcher text>) when the launcher's own checks stop
        it before any goggles contact."""
        raise NotImplementedError

    def clean_stop(self, reason):
        """S1: the console's Ctrl+C stop for `reason` (STOP_REASONS). Idempotent; safe with no session. Returns
        ok(clean=bool, text=str) only after the goggles were asked to stop, stop_once() ran, the web360 browser was
        closed and the thread joined (bounded by the deadman timeouts). With no session: ok(clean=True,
        code='nothing_runs', text=...). `text` is shown in the window's language: code decides on `code`, never on it."""
        raise NotImplementedError

    def busy(self):
        """True while a session runs."""
        raise NotImplementedError


class HomeApi:
    """Lane A (gui/home.py)."""

    def start(self, opts):
        """Start / Start button. `opts` = {'preset': 'latency'|'fps'|'quality'|None, 'monitor': str|None,
        'goggles': bus name|None}. -> Session.run_session('picture', [...]). ok(kind='picture') | fail(...)."""
        raise NotImplementedError

    def stop(self):
        """Stop button. -> Session.clean_stop('button')."""
        raise NotImplementedError

    def status(self):
        """ok(state=str, kind=str|None, text=str, version=str) — the last 'status' event."""
        raise NotImplementedError

    def stats(self):
        """ok(stats={...}) — the last 'stats' event payload ({} before the first)."""
        raise NotImplementedError

    def environment(self):
        """ok(text=str) — shramko_goggles_link.environment_report() (Diagnostics)."""
        raise NotImplementedError

    def monitors(self):
        """ok(monitors=[{'id': str, 'name': str, 'width': int, 'height': int, 'refresh': int, 'adapter': str,
        'primary': bool}]) — the --list-monitors data, no goggles contact."""
        raise NotImplementedError

    def get_settings(self):
        """ok(settings={...}) from SETTINGS_FILE; missing file -> defaults."""
        raise NotImplementedError

    def set_settings(self, values):
        """Validate and store `values` (only known keys); ok(settings=...) | fail('invalid', ...).
        u161-quality B2 (lead to approve): {'manual': {'receiver': {fps, mbit, vbv_frames, keyframe_s, encoder,
        capture}, 'bridge': {fps, mbit, encoder, capture}}} (a group left out stays; a field left out of a sent group becomes Auto; None = Auto; only the values of
        gui/home.MANUAL_FIELDS) -> ok(manual={'values': {...}, 'on': bool}) | fail('invalid'|'busy'|'not_saved', text);
        {'manual': None} = Back to defaults (every autotune option None, no bridge value). Nothing is written when a
        value is refused."""
        raise NotImplementedError

    def quality_plan(self, preset):
        """u161-quality B1 item 1 (lead 28): what every Quality chip sets on this PC, data only (the page words it).
        `preset` = the chip shown as chosen ('' | None = Auto). Reads no goggles (Home's last listing gives the path);
        autotune.analyse() reads this PC's graphics cards and monitors on every call.
        ok(chosen=str, path='receiver'|'bridge', problem=str ('' or why the Goggles 3 plan could not be read),
        receiver={'' (Auto) | preset: {'preset', 'fps', 'mbit', 'vbv_frames', 'encoder', 'encoder_preset',
        'may_step': bool, 'measured': bool}} | None  (autotune.plan with the sender's ffmpeg, as the sender's start;
        measured = from this PC's `--tune-full` cache; encoder_preset = the words the sender passes to the encoder,
        eyepiece_pc.encoder_words),
        auto={'preset', 'why': 'option'|'settings'|'hybrid'|'one_gpu'|'default'} | None,
        bridge={'' | preset: {'fps', 'mbit', 'tries': [[fps, mbit], ...]}}, step={'fps', 'hot_c'} | None,
        screen={'width', 'height', 'refresh_hz', 'fit': ['shrink'] ['bars']} | None,
        named=bool | None (r2-m2: False = the bridge device has no USB name, no chip or manual flag reaches it; None on
        the receiver path), manual={'values': {'receiver': {...}, 'bridge': {...}}, 'on': bool, 'ranges': {'receiver':
        {field: [values]}, 'bridge': {...}}} (B2; the bridge rows already include the manual bridge values))
        | fail('invalid', ...). Never a delay number: none was measured per choice."""
        raise NotImplementedError

    def about(self):
        """ok(version=str, text=str, contributors=[str], links={...}) — notices.ABOUT, CONTRIBUTORS.md."""
        raise NotImplementedError

    def uninstall(self):
        """Remove the receiver button. -> Session.run_session('uninstall', ['--uninstall'])."""
        raise NotImplementedError

    def restore_usb(self):
        """Restore the USB driver. -> Session.run_session('restore_usb', ['--restore-usb'])."""
        raise NotImplementedError

    def open_logs(self):
        """Open the log folder in Explorer. ok()."""
        raise NotImplementedError


class GogglesApi:
    """Lane B (gui/goggles.py). Touches the goggles only through Session.run_session."""

    def devices(self):
        """ok(devices=[{'bus_name': str, 'model': str, 'code': str|None, 'path': 'receiver'|'bridge'|'refused',
        'supported': bool, 'experimental': bool, 'state': str}]) — winpnp.list_goggles + device_profiles; read-only."""
        raise NotImplementedError

    def select(self, bus_name):
        """Remember the device for the next session (= --goggles <bus_name>). ok(bus_name=...) | fail('unknown')."""
        raise NotImplementedError

    def watch_web360(self, target, fov):
        """Watch DeoVR 360 / YouTube 360 / an address: one click. target in WEB360_TARGETS or an http(s) address;
        fov in degrees or None (default of the sender). -> Session.run_session('web360', ['--web360=<target>',
        ...]) and, for deovr, one GET to DEOVR_COUNT_PATH (not followed, failure ignored)."""
        raise NotImplementedError

    def play360(self, path):
        """Play a local 360 file. -> Session.run_session('play360', ['--play360=<path>'])."""
        raise NotImplementedError

    def pose(self):
        """ok(yaw=float, pitch=float, roll=float, age_ms=float) | fail('no_pose', ...) — the last 'pose' event."""
        raise NotImplementedError

    def start_bridge(self, risk_ack):
        """Goggles 2 / Integra. fail('risk_not_accepted') unless risk_ack is True; else
        Session.run_session('bridge', ['--experimental-bridge'] + (['--goggles', bus] if chosen)). The launcher's
        bridge_path()/device_profiles.dispatch decide; this adds no path to the goggles."""
        raise NotImplementedError

    def n3_report(self, risk_ack):
        """N3 readiness report (read-only). fail('risk_not_accepted') unless risk_ack; else
        Session.run_session('n3_report', ['--experimental-n3-report'])."""
        raise NotImplementedError


class ReportApi:
    """Lane C (gui/report.py). A second front end to the console R/S keys over orchestrator/feedback.py."""

    def build(self, trigger):
        """Build a feedback.Report for `trigger` (REPORT_TRIGGERS) via the launcher's report_build().
        ok(ticked=[int], groups={n: title}, preview=str, sha256=str)."""
        raise NotImplementedError

    def toggle(self, group):
        """Tick/untick group 1..5 (Report.toggle); writes a new preview. ok(ticked=[...], preview=..., sha256=...)."""
        raise NotImplementedError

    def set_note(self, text, contact):
        """Note and e-mail (group 5). ok(ticked=..., preview=..., sha256=...)."""
        raise NotImplementedError

    def preview(self):
        """ok(preview=str, sha256=str, path=str) — byte for byte the preview file that Send would send."""
        raise NotImplementedError

    def send(self):
        """The one consent: send exactly the last preview (launcher report_send / feedback.send; queued when offline).
        ok(sent=bool, queued=bool, id=str|None, text=str) | fail(...)."""
        raise NotImplementedError


class SimApi:
    """Lane D (gui/sim.py). Never touches the goggles and never starts a picture itself (the screen's Start is Home's
    `home.start`). u163-simpose: `open('fly')` while a Goggles 3 picture runs opens the simulator in the program's
    head-tracking browser session (GogglesApi's private `_open_head_tracked`, the same route as the 360 tab); without
    one, the default browser as before."""

    def links(self):
        """ok(links={'fly': url, 'more': url, 'sound': url}) — the whitelist (SIM_LINK_KINDS); each carries the app's
        UTM (gui/links.py: utm_source=shramko_goggles_link, utm_medium=app, utm_campaign=gsfpv,
        utm_content=sim_<kind>, utm_term=v<version>)."""
        raise NotImplementedError

    def open(self, kind):
        """Open the whitelisted page `kind` (SIM_LINK_KINDS) in the default browser (webbrowser.open). Anything else
        -> fail('unknown', ...): the page never passes a URL. ok(kind=..., url=...) | fail('no_browser', ...)."""
        raise NotImplementedError

    def state(self):
        """ok(picture=bool, busy=bool, state=str|None) — whether a picture runs (Session + the last 'status'), so the
        screen offers Start first and the fly button only while the goggles show the PC (U3)."""
        raise NotImplementedError


class CommunityApi:
    """Lane D (gui/community.py). Read-only data; the one network read is COMMUNITY_FEED_URLS."""

    def feed(self):
        """The community data. GET COMMUNITY_FEED_URLS in order (3 s timeout each, 256 KB cap, https only), schema-
        validated, cached in the app's data folder; on any failure the cache, else the bundled snapshot. The fetch
        runs in a worker thread with a capped wait, so a dead network never holds the call long. ok(source=
        'published'|'cache'|'snapshot'|'none', generated=str, author={...}, board=[{name, login, url, date,
        items: [{date, kind, what, link}] (<= 3, newest first)}] (the honor board of the week: people with a
        contribution in the 7 days ending at `generated`, newest first, the same day alphabetical, <= 8), everyone=[{login, name, url, initials, badges: [{kind, n}], total, step}]
        (alphabetical, case-insensitive; step 'Supporter'|'Contributor'|'Core'|'' by the own total, never a place),
        join=[{action, how, link, screen}], links={...})."""
        raise NotImplementedError

    def open(self, url):
        """Open `url` in the default browser only if it is a link of the data last returned by feed() or one of the
        fixed GitHub links; anything else -> fail('unknown', ...). A link to our own sites opens with the app's UTM
        (gui/links.py, campaign 'community', content = the button). ok(url=<opened>) | fail('no_browser', ...)."""
        raise NotImplementedError

    def build_with_us(self, problem):
        """u161-ux S2 item 9: the Build it with us panel. ok(links={contributing, good_first, roadmap, start_here,
        ideas: url} (fixed GitHub links, opened through open()), prompt=str (the repository, AGENTS.md, the program
        version and `problem` without e-mail, paths, links or serials), version=str). Opens and sends nothing."""
        raise NotImplementedError


class UpdateApi:
    """Lane gui-andrey (gui/update.py). The console's update notice in the window: the same module, state file,
    daily stamp, jitter, ETag, feed URLs and validation (orchestrator/update_notice.py). Nothing goes to the owner's
    server; no request when the daily stamp is not due; `--no-update-check` = no file read and no request."""

    def state(self):
        """ok(current=str, latest=str, newer=bool, safety=bool, text=str, page=str, fixed=[str]) from the validated
        cached feed. `newer` only when latest > current and this PC is in the feed's rollout (as the console).
        text: 'Version X is available.', the safety line, 'You have the latest version.', or '' (no valid feed
        cached yet, or the check is switched off)."""
        raise NotImplementedError

    def open(self, where):
        """Open the download page (the launcher's PAGE) in the default browser with UTM campaign 'update', content
        `where` (UPDATE_WHERE). ok(url=...) | fail('unknown', ...) | fail('no_browser', ...)."""
        raise NotImplementedError


class Desktop:
    """The `js_api` object. Built by lane A's host with the lanes' handlers and lane A's Session. `sim` and
    `community` (lane D) default to the contract classes, which answer NotImplementedError like a missing lane."""

    def __init__(self, home, goggles, report, session, version='', sim=None, community=None, update=None):
        self.home = home
        self.goggles = goggles
        self.report = report
        self.sim = sim if sim is not None else SimApi()
        self.community = community if community is not None else CommunityApi()
        self.update = update if update is not None else UpdateApi()
        self._session = session
        self._version = version

    def api_version(self):
        return API_VERSION

    def version(self):
        return self._version

    def closing(self):
        """S1: bound by the host to pywebview's window `closing` event. Returns True (let the window close) only
        after Session.clean_stop('window') returned."""
        self._session.clean_stop('window')
        return True


NAMESPACES = {'home': HomeApi, 'goggles': GogglesApi, 'report': ReportApi, 'sim': SimApi, 'community': CommunityApi,
              'update': UpdateApi}


def public_methods(cls):
    """{name: signature string} of the methods JS may call on `cls`."""
    return {n: str(inspect.signature(f)) for n, f in inspect.getmembers(cls, inspect.isfunction)
            if not n.startswith('_')}
