"""Lane A: the one live session of the window process and the single exit path S1 (`Session.clean_stop`).

A session is the launcher's own path, `shramko_goggles_link.main()`, run in one worker thread with the options the
console would get (no flag is re-implemented, no launcher process is spawned). `LauncherCore` is the only place that
knows the launcher; `Session` drives any object with the same six methods, so tests use a fake core (no USB).

S1, one clean stop for every exit (plan section 1). Stop, the window close, an exception in the window thread,
SIGTERM and interpreter exit all call `Session.clean_stop(reason)`, which does what the console's Ctrl+C does:
  0. `core.begin_stop()`: from here the session thread starts no new deploy round and sends no adb query after a
     lost connection (the launcher's own `park_if_deadman_stopping` points raise KeyboardInterrupt instead).
  1. `core.request_stop()`: the dead-man stop request (deploy_goggles3.request_stop: the watchdog on the goggles
     stops at once), only while a receiver of this session runs, bounded like deadman's; sent first, as deadman
     sends it, so it never lands after the stop finished (a stale stop file for the next session).
  2. `core.interrupt(thread)`: KeyboardInterrupt into the session thread, as Ctrl+C raises it in the console's main
     thread; the launcher's own `finally` runs `stop_once()` (stop the receiver, SELinux back to enforcing,
     /vendor read-only) and `eyepiece_pc.web360_stop(args)`. Never sent once that `finally` has begun.
  3. join the session thread, bounded (JOIN_S covers stop_receiver's 5-11 s).
  4. joined: `core.stop_once()` exactly once from here (a no-op after the launcher's own stop; stop_receiver is
     safe to call again), then `core.web360_stop()` (safe twice). Not joined (a step hangs): nothing is called
     concurrently with the launcher's own stop; the goggles' watchdog and keep-alive time-out finish it.
The stop is idempotent: a second caller while it runs waits for the same result; with no session it returns at once.
A second start while a session runs or stops is refused with `busy` and starts nothing.
"""
import os
import re
import sys
import threading
import time
import traceback

from gui import i18n
from gui import jsapi as js

try:            # gui/texts.py comes with lane u161-ux (train 1.6.1); this branch alone does not have it yet
    from gui import texts
except ImportError:  # pragma: no cover - the same words as u161-ux's gui/texts.py (8aa890c) until that merge
    class texts:  # noqa: N801 - stands in for the module, same names
        CONSENT_CODE = 'goggles2_needs_consent'
        SWITCH_ON_HINT = 'Switch the goggles on (screen lit). The program goes on by itself once they answer.'
        AT_THE_MOMENT = (
            ('The goggles are connected but not answering yet', SWITCH_ON_HINT),   # Goggles 3
            ('Control handshake timed out', SWITCH_ON_HINT),                      # Integra / Goggles 2, engine
        )

JOIN_S = 25.0                 # stop_receiver takes 5-11 s (orchestrator/deadman.py); the join never waits longer
START_WAIT_S = 15.0           # run_session waits this long for the launcher's own checks (refused vs started)
REQUEST_BUDGET_S = 2.7        # = deadman.EXIT_BUDGET_S - 0.3: the dead-man request is given as long as there
REQUEST_TIMEOUT_S = 2.5       # = deadman.REQUEST_TIMEOUT_S: the one adb command

PROBLEM_TEXT = 'The session stopped with a problem.'
NOT_STARTED_TEXT = 'Nothing was started.'
BUSY_TEXT = 'A session is already running. Stop it first.'
STOPPING_BUSY_TEXT = 'The previous session is still stopping. Wait a moment and start again.'
STARTING_TEXT = 'Starting...'
STOPPING_TEXT = 'Stopping: the goggles go back to their own state...'
STOPPED_TEXT = 'Stopped. The goggles are back to their own state.'
# u164 I2: the Goggles 2 / Integra path reads no goggles state, so its stop never claims the goggles went back.
BRIDGE_STOPPING_TEXT = 'Stopping...'
BRIDGE_STOPPED_TEXT = 'Stopped.'


def stop_texts(kind):
    """(stopping, stopped) for this kind of session."""
    return (BRIDGE_STOPPING_TEXT, BRIDGE_STOPPED_TEXT) if kind == 'bridge' else (STOPPING_TEXT, STOPPED_TEXT)
NOTHING_RUNS = 'Nothing is running.'
# review 28 R1-1: the answer's `text` is shown (translated); code decides on this code, never on the text
NOTHING_RUNS_CODE = 'nothing_runs'
STOP_LATE_TEXT = ('The stop did not finish in time. The goggles return to their own state by themselves within '
                  'about 20 s; switch them off and on if the picture stays.')
ENDED_TEXT = 'The session ended.'
# FA2-2a (G8 A2, lead 26): the program's exit never ends the process while a session thread still runs.
CLOSING_TEXT = 'The program is closing: nothing new is started.'
EXIT_WAIT_TEXT = ('Stopping: the goggles finish their current step safely, then the program closes. '
                  'Keep the cable in.')
EXIT_WAIT_SLICE_S = 0.5
WAITING_TEXT = 'Waiting for the goggles...'
PICTURE_TEXT = 'The goggles are showing your screen.'

# U4 (plan section 13): every session 'status' event also says which step runs. step = plain words, step_id = stable
# id, step_n of steps_total, since = time.monotonic() when the step began (HomeApi.status() adds `now` for elapsed).
# `state` and `text` keep their stage-1 meaning: text is the state's own sentence below, not the step.
STATE_TEXT = {'starting': STARTING_TEXT, 'waiting': WAITING_TEXT, 'picture': PICTURE_TEXT, 'stopping': STOPPING_TEXT}
STEPS = {                     # step_id: (state, step_n, steps_total, plain words)
    'starting': ('starting', 0, 5, 'Starting'),
    'looking': ('waiting', 1, 5, 'Looking for the goggles'),
    'service': ('waiting', 2, 5, 'Switching the goggles to service mode'),
    'install': ('waiting', 3, 5, 'Installing the receiver in the goggles'),
    'picture': ('waiting', 4, 5, 'Starting the picture'),
    'confirmed': ('picture', 5, 5, 'Picture confirmed'),
    'switch_on': ('waiting', 1, 5, 'Waiting for the goggles to answer'),    # texts.AT_THE_MOMENT (u161-ux item 4)
    'request': ('stopping', 1, 3, 'Asking the goggles to stop'),
    'receiver': ('stopping', 2, 3, 'Stopping the receiver'),
    'selinux': ('stopping', 3, 3, 'Returning the goggles to their own state'),
}
STOP_STEPS = ('request', 'receiver', 'selinux')
# The calm line stage 3b's progress block shows once a step runs longer than its usual time (its default 20 s; no
# per-step `usual_s` is sent: none was measured). Owner's U4 words for the start; the stop's from STOP_LATE_TEXT.
FIRST_START_HINT = 'The first start can take up to ~40 s.'
STOP_HINT = 'If this takes long, the goggles return to their own state by themselves within about 20 s.'
STEP_HINT = {'looking': 'Switch the goggles on and connect them to this PC with a USB cable.',
             'service': FIRST_START_HINT, 'install': FIRST_START_HINT, 'picture': FIRST_START_HINT,
             'request': STOP_HINT, 'receiver': STOP_HINT, 'selinux': STOP_HINT, 'switch_on': texts.SWITCH_ON_HINT}
# what to do now (the "at the moment" hint), not a "taking long" line: shown after 1 s, not the block's default 20 s
STEP_USUAL_S = {'switch_on': 1}
# The launcher's own milestone lines (say() / log_only(), leading spaces stripped) that begin a step. The other
# steps come from the hooks: looking = instance guard, service = stream_rounds begins (reach_service_mode),
# confirmed = on_picture, request / receiver = the window's stop (S1 steps 1 and 2).
LINE_STEPS = (
    ('Waiting for the goggles', 'looking'),              # AbsentWait; also after a lost cable
    ('Goggles found on USB', 'service'),
    ('The goggles are back on USB', 'service'),
    ('Service mode is on. Installing the receiver', 'install'),
    ('Receiver is running. Starting the picture', 'picture'),
    ('bridge stopped', 'selinux'),                       # deploy_goggles3.stop_receiver, then restore_enforcing
)
# F3 / U5 (lead 26, G8 B): the Goggles 2 / Integra session ('bridge', orchestrator/bridge_goggles2.py) has no service
# mode, receiver or SELinux step; its own lines say where it is. Same step ids where the meaning is the same (looking,
# confirmed, the window's stop steps request / receiver), so the stop logic above is shared.
BRIDGE_KIND = 'bridge'
BRIDGE_WAIT_HINT = 'On the goggles open More > DJI Virtual Flight and keep that screen.'
# Train 1.6.1 (lane u161-f1, owner 05.12: "the window acted as if it works, the goggles kept the DJI Virtual Flight
# screen"): the bridge only knows that it SENDS; no packet of the goggles says "displayed". So no 'confirmed' step and
# never PICTURE_TEXT on this path: 'sending' (state 'picture', so Stop works) with BRIDGE_SENDING_TEXT, and after
# BRIDGE_CHECK_S the same step with BRIDGE_CHECK_HINT added ('sending_check'); nothing can take that hint back.
BRIDGE_SENDING_TEXT = 'Sending the picture to the goggles…'
BRIDGE_CHECK_HINT = 'If the goggles still show the Virtual Flight screen, press Stop and Start again.'
BRIDGE_CHECK_S = 5.0
BRIDGE_STEPS = {
    'starting': ('starting', 0, 3, 'Starting'),
    'encoder_test': ('starting', 0, 3, 'Testing the video encoder on this PC'),   # stage C prewarm, before USB
    'looking': ('waiting', 1, 3, 'Waiting for DJI Virtual Flight on the goggles'),
    'usb': ('waiting', 1, 3, 'Waiting for the goggles on USB'),
    'answered': ('waiting', 2, 3, 'Starting the picture'),
    'sending': ('picture', 3, 3, 'Sending the picture to the goggles'),
    'sending_check': ('picture', 3, 3, 'Sending the picture to the goggles'),
    'switch_on': ('waiting', 1, 3, 'Waiting for the goggles to answer'),    # texts.AT_THE_MOMENT
    'request': ('stopping', 1, 2, 'Stopping the picture'),
    'receiver': ('stopping', 2, 2, 'Closing the link to the goggles'),
}
BRIDGE_STEP_TEXT = {'sending': BRIDGE_SENDING_TEXT, 'sending_check': BRIDGE_SENDING_TEXT,
                    'request': BRIDGE_STOPPING_TEXT, 'receiver': BRIDGE_STOPPING_TEXT}   # the hint is shown once (u164 I1)
BRIDGE_STEP_HINT = {'looking': BRIDGE_WAIT_HINT, 'usb': STEP_HINT['looking'], 'sending': BRIDGE_CHECK_HINT,
                    'sending_check': BRIDGE_CHECK_HINT, 'switch_on': texts.SWITCH_ON_HINT}
BRIDGE_USUAL_S = {'looking': 1,   # what to do now, not a "taking long" line: shown after 1 s, not 20 s
                  'sending': int(BRIDGE_CHECK_S), 'sending_check': int(BRIDGE_CHECK_S), 'switch_on': 1}
BRIDGE_LINE_STEPS = (            # bridge_goggles2 say() / log_only() lines (leading spaces stripped)
    ('Testing the video encoder on this PC', 'encoder_test'),   # bridge_goggles2.PREWARM_TEXT (stage C)
    ('Waiting for the goggles on USB', 'usb'),           # wait_for_device, Reporter.on_waiting before the 1st session
    ('Still waiting for the goggles on USB', 'usb'),
    ('The goggles left USB', 'usb'),                     # LOST_TEXT
    ('The USB link ended', 'looking'),                   # the link failed, the device may still be on USB (R5)
    ('The goggles are back on USB', 'looking'),          # BACK_TEXT
    ('On the goggles, open More > DJI Virtual Flight', 'looking'),   # VIRTUAL_FLIGHT_HINT
    ('Still waiting for More > DJI Virtual Flight', 'looking'),
    ("[bridge] {'event': 'ready'", 'answered'),          # the identity answered E3T ZV900 / ZV901
    ('The picture is back', 'sending'),                  # sent again after a reconnect; not seen on the goggles
    ('Stopped. Nothing more is sent to the goggles', 'receiver'),   # STOP_TEXT (the run ended)
    ('Stopped after ', 'receiver'),                      # SECONDS_STOP_TEXT
)
# Train 1.6.1 lane u161-i18n 1c: the sentences the window SHOWS, each with its key in gui/ui/i18n/en.json (test (b) checks
# them). Only the shown fields go through shown(); log lines, step ids and the text the launcher matches stay English.
_KNOWN = {BUSY_TEXT: 'busy', STOPPING_BUSY_TEXT: 'stopping_busy', STARTING_TEXT: 'starting', STOPPING_TEXT: 'stopping',
          STOPPED_TEXT: 'stopped', BRIDGE_STOPPING_TEXT: 'stopping_bridge', BRIDGE_STOPPED_TEXT: 'stopped_bridge',
          NOTHING_RUNS: 'nothing_runs', STOP_LATE_TEXT: 'stop_late', ENDED_TEXT: 'ended',
          CLOSING_TEXT: 'closing', EXIT_WAIT_TEXT: 'exit_wait', WAITING_TEXT: 'waiting', PICTURE_TEXT: 'picture',
          FIRST_START_HINT: 'first_start', STOP_HINT: 'stop_hint', STEP_HINT['looking']: 'looking_hint',
          BRIDGE_WAIT_HINT: 'bridge_wait', BRIDGE_SENDING_TEXT: 'sending', BRIDGE_CHECK_HINT: 'check',
          PROBLEM_TEXT: 'problem',
          NOT_STARTED_TEXT: 'nothing_started'}
for _pre, _tbl in (('step.g3.', STEPS), ('step.br.', BRIDGE_STEPS)):
    for _sid, _row in _tbl.items():
        _KNOWN.setdefault(_row[3], _pre + _sid)
_KNOWN = {_k: 'py.stream.' + _v for _k, _v in _KNOWN.items()}


_LANG = [0.0, 'en']        # [when read, language]: the language is looked up at most twice a second (disk), not per text
LANG_TTL_S = 0.5


def _language():
    now = time.monotonic()
    if now - _LANG[0] > LANG_TTL_S or _LANG[0] == 0.0:
        _LANG[1], _LANG[0] = i18n.current(), now
    return _LANG[1]


def shown(text):
    """A fixed sentence of this file in the window's language; any other text (launcher lines, errors) comes back
    unchanged. Called only where the text leaves for the page, never on what the code matches."""
    key = _KNOWN.get(text) if isinstance(text, str) else None
    if key:
        return i18n.tr(key, text, lang=_language())
    return texts.localize(text) if hasattr(texts, 'localize') else text


def shown_pair(text):
    """{'text': the shown sentence} plus 'text_en': the English, only when the two differ. The page keeps text_en for
    the report prefill (the report payload stays English: review 28 R1-7)."""
    out = {'text': shown(text)}
    if isinstance(text, str) and out['text'] != text:
        out['text_en'] = text
    return out


BRIDGE_READY = 'READY: the first frame was sent to the goggles'     # bridge_goggles2.READY_TEXT
BRIDGE_SENT = re.compile(r'\[bridge\] sent (\d+(?:\.\d+)?) fps\b')  # Reporter.on_stats, logged every 6th stats row
BRIDGE_PLAN = re.compile(r': picture at (\d+) fps, \d+ Mbps, (\w+) \+ (\w+)\.')   # the plan line before the run
TAP_BUF = 4096                # LineTap keeps at most this much of an unfinished line
# u161-quality B1 item 2: the 'settings' event from the session's own run-log lines (never guessed numbers)
TUNING_LINE = re.compile(r'Automatic tuning: (\w+) preset, (\d+) fps ([\d.]+) Mbit/s, first try (\w+) \(')  # autotune.plan
STEP_LINE = re.compile(r'(autotune step-down|autotune step-up|picture of \d+ bytes over [^:;]*): (\d+) fps ([\d.]+) '
                       r'Mbit/s -> (\d+) fps ([\d.]+) Mbit/s, restarting')            # eyepiece_pc session(): a plan step
CAP_LINE = re.compile(r'picture of \d+ bytes over [^:;]*; bitrate ([\d.]+) -> ([\d.]+) Mbit/s, restarting')  # no plan
STEP_WHY = {'autotune step-down': 'step_down', 'autotune step-up': 'step_up'}            # else 'idr_cap'
BRIDGE_NUMBERS = re.compile(r': picture at (\d+) fps, (\d+) Mbps, (\w+) \+ (\w+)\.')   # BRIDGE_PLAN with its Mbps
PREWARM_TEXTS = {   # = bridge_goggles2.PREWARM_FALLBACK_TEXT, PREWARM_SLOW_TEXT (tests check they are equal)
    'bridge_fallback': 'The encoder could not run at %d fps, %d Mbps on this PC; using %d fps, %d Mbps.',
    'bridge_slow': 'The encoder test at %d fps, %d Mbps did not finish in time on this PC; using %d fps, %d Mbps.'}
PREWARM_LINES = {why: re.compile(re.escape(t).replace('%d', r'(\d+)')) for why, t in PREWARM_TEXTS.items()}
# m4 (review 29): the sender's chain line (eyepiece_pc._stream_one): the capture and whether the picture stays on the
# screen's GPU ('gpu') or is copied to the encoder ('copy')
CHAIN_LINE = re.compile(r"Streaming with .+ \((\w+)(, on the screen's GPU, no copy)?\), \d+ frames per second\.")
# u164-q Q2: the web360 session's slow-draw line (web360.session.SLOW_DRAW_LINE) -> ONE 'notice' event per session
# {kind, id 'slow_draw', n, gpu (None = unknown), text (English)}; the 360 screen words it in the window's language
# (video360.slow_draw / video360.slow_draw_nogpu). Not a dialog, not a status: the picture state stays as it is.
SLOW_REFRESH = re.compile(r"web360: this screen runs at (\d+) Hz, so the 360 page")     # Q2b: the refresh is the limit
SLOW_DRAW = re.compile(r"web360: the 360 page draws only (\d+) pictures per second on (.+?), so the picture")
SLOW_GPU_UNKNOWN = "this PC's graphics"     # = web360.session.SLOW_GPU_UNKNOWN (tests check they are equal)
SETTINGS_KEYS = ('preset', 'fps', 'mbit', 'vbv_frames', 'vbv_ms', 'vbv_cut', 'encoder', 'encoder_preset', 'capture',
                 'chain')

STATS_KEYS = ('shown', 'dropped', 'decode_us', 'lat_p50_ms', 'lat_p95_ms', 'send_fps', 'paused', 'health')
POSE_EVERY_S = 0.2            # the 'pose' event: at most this often, only when the sender read a new head pose
GOGGLES_ENV = 'SHRAMKO_GOGGLES'   # the launcher's --goggles: set by main(), cleared around every window session


def _jsonable(v):
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return round(v, 2)
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    return str(v)


def stats_payload(stats, line=''):
    """The 'stats' event: the sender's stats keys the console prints (gui/jsapi.EVENTS), plus the console line."""
    out = {k: _jsonable(stats.get(k)) for k in STATS_KEYS}
    out['line'] = str(line)
    return out


def picture_payload(capture, encoder, fps, stats):
    return {'capture': str(capture), 'encoder': str(encoder), 'fps': int(fps or 0),
            'shown': int((stats or {}).get('shown') or 0)}


def pose_payload(stats, now):
    """The 'pose' event from the sender's stats (eyepiece_pc: stats['pose'] = {'yaw','pitch','roll'} in degrees,
    stats['pose_t'] = its monotonic read time), or None when there is no pose. age_ms = now - pose_t."""
    pose = (stats or {}).get('pose')
    if not isinstance(pose, dict):
        return None
    try:
        out = {k: round(float(pose[k]), 2) for k in ('yaw', 'pitch', 'roll')}
        t = stats.get('pose_t')
        out['age_ms'] = round(max(0.0, (now - float(t)) * 1000.0), 1) if t is not None else 0.0
        return out
    except (KeyError, TypeError, ValueError):
        return None


class Events:
    """What the core reports from inside the session thread; turned into gui/jsapi.EVENTS pushes. Never raises."""

    timer = staticmethod(threading.Timer)   # the bridge's BRIDGE_CHECK_S hint (tests put a fake here)

    def __init__(self, session, kind):
        self._s, self.kind = session, kind
        self.checked = threading.Event()   # the launcher's own checks passed (it reached the instance guard)
        self.step_id = self.since = None
        self._slock = threading.Lock()
        self._gen = 0                # +1 per new step: a delayed check belongs to the step it was armed for
        self._closed = False         # the session ended (Session._ended / _stop): no status of it reaches the window
        self.end_code = None         # a code for the window on session_end / the end status (C1 consent refusal)
        bridge = kind == BRIDGE_KIND
        self._steps = BRIDGE_STEPS if bridge else STEPS
        self._hints = BRIDGE_STEP_HINT if bridge else STEP_HINT
        self._usual = BRIDGE_USUAL_S if bridge else STEP_USUAL_S
        self._lines = BRIDGE_LINE_STEPS if bridge else LINE_STEPS
        self._texts = BRIDGE_STEP_TEXT if bridge else {}
        self._plan = None            # bridge: (capture, encoder, fps) from its plan line, for the 'picture' event
        self._now = dict.fromkeys(SETTINGS_KEYS)   # u161-quality B1 item 2: the 'settings' event's numbers
        self._change = None
        self._buffer_for = None      # u164-hz F2: (plan, encoder) of the first picture: a bitrate step re-sizes the buffer
        self._slow_said = False      # u164-q Q2: the slow-draw notice went out (once per session)

    def _emit(self, name, payload):
        try:
            self._s._emit(name, payload)
        except Exception:  # noqa: BLE001 - the window never breaks the stream
            pass

    def status(self, step_id):
        """U4: one 'status' event for a new step (the same step again sends nothing; once the stop began, a start
        step never comes back). Old keys: state, kind, text (the state's sentence); new: step, step_id, step_n,
        steps_total, since."""
        self._status(step_id)

    def _status(self, step_id, armed=None, hint=None):
        """status(); `armed` = the step generation a delayed check was armed for: it emits only while that very
        step still runs (checked under the same lock as the session's end, so it never follows the end)."""
        if step_id not in self._steps:
            if not (self._steps is BRIDGE_STEPS and step_id == 'service'):
                return                # e.g. a Goggles 3 line in a bridge session: it has no such step
            self._goggles3()          # R4: the launcher took the Goggles 3 path (bridge_path() False): its steps
        state, n, total, words = self._steps[step_id]
        with self._slock:
            if self._closed:
                return                # review 28 R1: the session ended; its last word (an error) stays
            if armed is not None and (armed != self._gen or self.step_id != 'sending'
                                      or getattr(self._s, '_events', self) is not self):
                return                # another step, or another session's Events, came first
            if step_id == self.step_id or (self.step_id in STOP_STEPS and step_id not in STOP_STEPS):
                return
            if step_id == 'encoder_test' and self.step_id in self._steps:   # R3: after the USB wait it is part of
                n = max(n, self._steps[self.step_id][1])                    # that wait: the number never goes back
            self._gen += 1
            gen = self._gen
            self.step_id, self.since = step_id, round(time.monotonic(), 3)
            payload = {'state': state, 'kind': self.kind, 'step': shown(words),
                       **shown_pair(self._texts.get(step_id) or STATE_TEXT[state]),
                       'step_id': step_id, 'step_n': n, 'steps_total': total, 'since': self.since, 'now': self.since}
            if hint or step_id in self._hints:
                payload['hint'] = shown(hint or self._hints[step_id])
            if step_id in self._usual:
                payload['usual_s'] = self._usual[step_id]
            self._emit('status', payload)
        if step_id == 'sending':
            self._arm_check(gen)

    def _arm_check(self, gen):
        """BRIDGE_CHECK_S after 'sending': the same step with the Stop + Start hint, only if this session is still
        live and still in the 'sending' step of generation `gen` (review 28 R1)."""
        def check():
            self._status('sending_check', armed=gen)
        try:
            t = self.timer(BRIDGE_CHECK_S, check)
            t.daemon = True
            t.start()
        except Exception:  # noqa: BLE001 - the window never breaks the stream
            pass

    def line(self, text):
        """A line of the session's run log (LineTap): a launcher milestone begins its step. Never raises."""
        try:
            s = str(text).strip()
            if texts.CONSENT_CODE in s:
                self.end_code = texts.CONSENT_CODE     # the bridge's refused row (C1): the end carries the code
            try:                                       # u161-quality: numbers only, no step or text changes here;
                self.settings_line(s)                  # B (review 29): its failure never skips the line's own step
            except Exception:  # noqa: BLE001
                pass
            if self.slow_draw_line(s):
                return
            if self._steps is BRIDGE_STEPS and self._bridge_line(s):
                return
            for part, hint in texts.AT_THE_MOMENT:      # anywhere in the line: the engine's row carries it inside
                if part in s:
                    self._status('switch_on', hint=hint)
                    return
            for prefix, step_id in self._lines:
                if s.startswith(prefix):
                    self.status(step_id)
                    return
        except Exception:  # noqa: BLE001
            pass

    def slow_draw_line(self, s):
        """u164-q Q2: True for the session's slow-draw line; the first one while the session runs becomes the
        'notice' event. Never raises."""
        try:
            m = SLOW_DRAW.search(s)
            r = None if m else SLOW_REFRESH.search(s)
            if not m and not r:
                return False
            with self._slock:
                if self._closed or self._slow_said:
                    return True
                self._slow_said = True
            if r:
                self._emit('notice', {'kind': self.kind, 'id': 'slow_refresh', 'n': int(r.group(1)), 'gpu': None,
                                      'text': s[r.start():].split(': ', 1)[1]})
                return True
            gpu = m.group(2).strip()
            self._emit('notice', {'kind': self.kind, 'id': 'slow_draw', 'n': int(m.group(1)),
                                  'gpu': None if gpu == SLOW_GPU_UNKNOWN else gpu,
                                  'text': s[m.start():].split(': ', 1)[1]})
            return True
        except Exception:  # noqa: BLE001
            return False

    def close(self):
        """The session's end is about to be shown: from here no status of this session reaches the window."""
        with self._slock:
            self._closed = True

    def _goggles3(self):
        self._steps, self._hints, self._usual, self._lines, self._texts = (STEPS, STEP_HINT, STEP_USUAL_S,
                                                                            LINE_STEPS, {})

    def _bridge_line(self, s):
        """The bridge's numbers and picture: its fps line -> 'stats' (send_fps), its plan line -> remembered for the
        'picture' event, READY -> 'picture' + 'sending' (never 'confirmed': the PC only knows that it sends). True
        when the line was one of these."""
        m = BRIDGE_SENT.match(s)
        if m:
            self.stats(s, {'send_fps': float(m.group(1))})
            return True
        m = BRIDGE_PLAN.search(s)
        if m:
            self._plan = (m.group(2), m.group(3), int(m.group(1)))
            self.status('looking')    # R3: said after the encoder test, before the goggles: now the wait begins
            return True
        if s.startswith(BRIDGE_READY):
            capture, encoder, fps = self._plan or ('', '', 0)
            # R3: the bridge counts no shown frames: 'shown' None (Details shows a dash, not "0 frames shown")
            self._emit('picture', dict(picture_payload(capture, encoder, fps, {}), shown=None))
            self.status('sending')
            return True
        return False

    def _settings(self, change=False, **values):
        if isinstance(change, dict) and change.get('why') == 'idr_cap':
            self._cap_steps = getattr(self, '_cap_steps', 0) + 1      # review 34 m2: the encoder's cut shrinks per event
        if self._buffer_for is not None and 'mbit' in values and 'vbv_ms' not in values:
            try:        # u164-hz F2: a step to another bitrate gets another buffer (the 1 MiB cut depends on it)
                from gui.home import _buffer
                values['vbv_ms'], values['vbv_cut'] = _buffer(*self._buffer_for, mbit=values['mbit'],
                                                                cap_steps=getattr(self, '_cap_steps', 0))
            except Exception:  # noqa: BLE001 - the window never breaks the stream
                pass
        self._now.update(values)
        if change is not False:
            self._change = change
        payload = dict(self._now, path='bridge' if self._steps is BRIDGE_STEPS else 'receiver', change=self._change)
        self._emit('settings', payload)

    def settings_line(self, s):
        """u161-quality B1 item 2: a run-log line that names the session's numbers -> one 'settings' event. The plan
        line (a new round starts from it: the last change is cleared), a plan step or the 1 MiB picture cap (with
        its reason), the bridge's plan line (with Mbps) and its encoder-test fallback, the sender's chain line. True
        when it was one; never raises (B, review 29: False on a number it cannot read)."""
        try:
            return self._settings_line(s)
        except Exception:  # noqa: BLE001
            return False

    def bridge_chip(self, opts):
        """m4 (review 29): the Quality chip a bridge start passed (gui/home.bridge_flags in its options), '' = Auto
        (none passed: the bridge's own numbers). Shown with the bridge's 'settings' event; never raises."""
        try:
            from gui.home import BRIDGE_CHIPS, bridge_flags
            opts = [str(o) for o in opts or ()]
            self._now['preset'] = next((p for p in BRIDGE_CHIPS if all(f in opts for f in bridge_flags(p))), '')
        except Exception:  # noqa: BLE001
            pass

    def _settings_line(self, s):
        m = CHAIN_LINE.search(s)
        if m:
            self._settings(capture=m.group(1), chain='gpu' if m.group(2) else 'copy')
            return True
        m = TUNING_LINE.search(s)
        if m:
            self._settings(None, preset=m.group(1), fps=int(m.group(2)), mbit=float(m.group(3)), encoder=m.group(4))
            return True
        m = STEP_LINE.search(s)
        if m:
            why = STEP_WHY.get(m.group(1), 'idr_cap')
            old, new = (int(m.group(2)), float(m.group(3))), (int(m.group(4)), float(m.group(5)))
            self._settings({'why': why, 'from': {'fps': old[0], 'mbit': old[1]}, 'to': {'fps': new[0], 'mbit': new[1]}},
                           fps=new[0], mbit=new[1])
            return True
        m = CAP_LINE.search(s)
        if m:
            fps = self._now.get('fps')
            old, new = float(m.group(1)), float(m.group(2))
            self._settings({'why': 'idr_cap', 'from': {'fps': fps, 'mbit': old}, 'to': {'fps': fps, 'mbit': new}},
                           mbit=new)
            return True
        m = BRIDGE_NUMBERS.search(s)
        if m:
            self._settings(fps=int(m.group(1)), mbit=float(m.group(2)), capture=m.group(3), encoder=m.group(4))
            return True
        for why, rx in PREWARM_LINES.items():
            m = rx.search(s)
            if m:
                a, b, c, d = (int(x) for x in m.groups())
                self._settings({'why': why, 'from': {'fps': a, 'mbit': float(b)}, 'to': {'fps': c, 'mbit': float(d)}},
                               fps=c, mbit=float(d))
                return True
        return False

    def plan_settings(self, plan, capture, encoder, fps, mbit=None):
        """The first picture (Goggles 3): the encoder that opened and the plan's buffer and encoder preset for it
        (eyepiece_pc.plan_encoder_numbers: `plan.encoder_preset[encoder]`, `plan.vbv_frames`). `encoder_preset` is
        what the sender really passes (eyepiece_pc.encoder_words, M1); `mbit` the encoder's own (`args.mbit`, m1:
        after the sender's 1 MiB cap step it is lower than the plan's), else the plan's. Never raises."""
        try:
            values = {'capture': str(capture), 'encoder': str(encoder)}
            if fps:
                values['fps'] = int(fps)
            if plan is not None:
                from gui.home import encoder_words
                self._buffer_for = (plan, str(encoder))     # _settings sizes the buffer at the final mbit
                values.update(preset=getattr(plan, 'preset', None) or self._now.get('preset'),
                              vbv_frames=int(getattr(plan, 'vbv_frames', 0) or 0) or None,
                              encoder_preset=encoder_words(str(encoder), str(
                                  (getattr(plan, 'encoder_preset', None) or {}).get(encoder) or '')))
                if getattr(plan, 'mbit', None):
                    values['mbit'] = float(plan.mbit)
            if isinstance(mbit, (int, float)) and not isinstance(mbit, bool) and mbit > 0:
                values['mbit'] = float(mbit)
            if plan is not None:
                from gui.home import _buffer
                values['vbv_ms'], values['vbv_cut'] = _buffer(plan, str(encoder), values.get('mbit'))
            self._settings(**values)
        except Exception:  # noqa: BLE001 - the window never breaks the stream
            pass

    def checks_passed(self):
        self.checked.set()
        if self._steps is not BRIDGE_STEPS:   # review 28 R3: a bridge session waits after the encoder test (plan line)
            self.status('looking')

    def stats(self, line, stats):
        if stats:
            self._emit('stats', stats_payload(stats, line))

    def picture(self, capture, encoder, fps, stats):
        self._emit('picture', picture_payload(capture, encoder, fps, stats))
        self.status('confirmed')

    def goggles_log(self, line):
        self._emit('goggles_log', {'line': str(line)})

    def pose(self, payload):
        self._emit('pose', payload)


CONSENT_REFUSED_PART = 'open the Goggles screen and confirm the risk box'   # bridge_goggles2.GOGGLES2_CONSENT_TEXT


def end_extra(events, text):
    """Keys the end events add (u161-ux request b): `code` of the C1 consent refusal, from the bridge's refused row
    (Events.end_code) or, when only the end text came, from its refusal sentence. Empty for every other end."""
    code = getattr(events, 'end_code', None)
    if not code and CONSENT_REFUSED_PART in str(text or ''):
        code = texts.CONSENT_CODE
    return {'code': code} if code else {}


class Session(js.Session):
    """The only owner of a live session in this process and of the S1 exit path."""

    def __init__(self, core, emit=None, join_s=JOIN_S, start_wait_s=START_WAIT_S):
        self._core = core
        self._emit_fn = emit
        self._join_s, self._start_wait_s = join_s, start_wait_s
        self._lock = threading.Lock()
        self._thread = None
        self._kind = None
        self._events = None
        self._stop_evt = None         # set while (and after, until the next start) a stop of this session runs
        self._end = None              # (code, text) of the session thread
        self.last_options = []        # the options of the latest session (lane C records them in a report)
        self.stops = 0               # how many times the S1 sequence ran (tests; one per session)
        self._closing = False         # FA2-2a: the program is ending; run_session starts nothing from here

    def emit(self, name, payload):
        """Push one gui/jsapi.EVENTS event to the window (the same `emit` lanes B and C get); never raises."""
        if self._emit_fn is not None:
            try:
                self._emit_fn(name, payload)
            except Exception:  # noqa: BLE001
                pass

    _emit = emit

    def emit_idle(self, name, payload):
        """Emit only while no session runs or stops (Home's device check, U3); True when emitted. Under the session
        lock, so a Start that begins meanwhile sends its 'starting' after this event, never before it."""
        with self._lock:
            if self._thread is not None:
                return False
            self._emit(name, payload)
            return True

    # -- the contract ---------------------------------------------------------------------------------------
    def busy(self):
        with self._lock:
            return self._thread is not None

    def run_session(self, kind, options):
        if kind not in js.SESSION_KINDS:
            return js.fail('unknown_kind', 'Unknown session kind %r.' % (kind,))
        opts = [str(o) for o in (options or [])]
        if any(o in ('--gui', '--cli') for o in opts):
            return js.fail('refused', '--gui and --cli are not session options: nothing was started')
        with self._lock:
            if self._closing:
                return js.fail('closing', shown(CLOSING_TEXT))
            if self._thread is not None:
                return js.fail('busy', shown(STOPPING_BUSY_TEXT if self._stop_evt is not None else BUSY_TEXT))
            events = Events(self, kind)
            if kind == 'bridge':
                events.bridge_chip(opts)   # m4 (review 29): the bridge's 'settings' event names the chip it started
            self.last_options = list(opts)
            th = threading.Thread(target=self._worker, args=(kind, opts, events), name='ggl-session', daemon=True)
            self._thread, self._kind, self._events, self._stop_evt, self._end = th, kind, events, None, None
            events.status('starting')   # before the thread runs: its first step ('looking') always comes after this
            th.start()
        done = threading.Event()
        threading.Thread(target=lambda: (th.join(), done.set()), daemon=True).start()
        waited = 0.0
        while waited < self._start_wait_s and not events.checked.is_set() and not done.is_set():
            events.checked.wait(0.05)
            waited += 0.05
        if done.is_set() and not events.checked.is_set():
            code, text = self._end or (1, '')
            return js.fail('refused', shown(text or NOT_STARTED_TEXT))
        return js.ok(kind=kind)

    def clean_stop(self, reason):
        with self._lock:
            th, kind = self._thread, self._kind
            if th is None:
                return js.ok(clean=True, code=NOTHING_RUNS_CODE, text=shown(NOTHING_RUNS))
            if self._stop_evt is not None:
                evt, owner = self._stop_evt, False
            else:
                evt, owner = threading.Event(), True
                evt.result = None
                self._stop_evt = evt
        if not owner:
            evt.wait(self._join_s + REQUEST_BUDGET_S + 5)
            return evt.result or js.ok(clean=False, text=shown(STOP_LATE_TEXT))
        result = js.ok(clean=False, text=shown(STOP_LATE_TEXT))
        try:
            result = self._stop(th, kind, reason)
        finally:
            with self._lock:
                if self._thread is th and (not th.is_alive() or self._end is not None):
                    self._thread = None        # ready for the next Start; a hung thread keeps it busy until it ends
                evt.result = result
                evt.set()                      # under the lock: _ended sees this stop either running or given up
        return result

    # -- the program's exit (FA2-2a) ---------------------------------------------------------------------------
    def close_for_exit(self):
        """The program is ending: from here run_session refuses. Under the session lock, so a start either made its
        thread before this (and the exit's clean_stop sees it) or starts nothing."""
        with self._lock:
            self._closing = True

    def wait_ended(self, slice_s=EXIT_WAIT_SLICE_S):
        """Block until no session thread of this process is alive. Every exit calls it after clean_stop: a stop
        that gave up (STOP_LATE: a launcher step, e.g. an adb call inside a deploy step, has not reached its own
        safe point) is never followed by a process exit that kills that thread mid-step (rule 5: a killed run
        leaves permissive, /vendor rw). No upper bound: the launcher's own steps end by their own time-outs; while
        it waits the window shows 'stopping' with EXIT_WAIT_TEXT. Returns True when it had to wait."""
        told = False
        while True:
            with self._lock:
                th, kind = self._thread, self._kind
            if th is None or not th.is_alive() or th is threading.current_thread():
                return told
            if not told:
                told = True
                self._emit('status', {'state': 'stopping', 'kind': kind, 'text': shown(EXIT_WAIT_TEXT),
                                      'step': shown(EXIT_WAIT_TEXT)})
            th.join(slice_s)

    # -- internals ------------------------------------------------------------------------------------------
    def _call(self, fn, *a):
        try:
            return fn(*a)
        except Exception as e:  # noqa: BLE001 - a stop step never stops the next one
            return 'failed: %s' % (str(e)[:200],)

    def _stop(self, th, kind, reason):
        self.stops += 1
        ev = self._events
        if ev is not None:
            ev.status('request')                        # U4 stop step 1
        else:
            self._emit('status', {'state': 'stopping', 'kind': kind, 'text': shown(stop_texts(kind)[0])})
        begin = getattr(self._core, 'begin_stop', None)
        if begin is not None:
            self._call(begin)                           # 0. no new round, no adb query after a lost connection
        self._call(self._core.request_stop)             # 1. dead-man stop request (only while ours runs)
        if ev is not None:
            ev.status('receiver')                       # U4 stop step 2; 'bridge stopped' in the log = step 3
        if th.is_alive():
            self._call(self._core.interrupt, th)        # 2. = console Ctrl+C
        th.join(self._join_s)                           # 3. the launcher's own finally: stop_once, web360_stop
        joined = not th.is_alive()
        if joined:                                      # 4. never concurrently with the launcher's own stop
            self._call(self._core.stop_once)
            self._call(self._core.web360_stop)
        code, text = self._end or (0, '')
        clean = joined and not code
        out = stop_texts(kind)[1] if clean else (text or STOP_LATE_TEXT)
        if ev is not None:
            ev.close()                                  # nothing of this session follows its end (review 28 R1)
        extra = end_extra(ev, out)
        self._emit('session_end', dict({'kind': kind, 'reason': str(reason), 'clean': clean, **shown_pair(out)}, **extra))
        # 'ended' (not 'idle'): the result stays on Home until the next Start (home.IDLE_STATES; G8 A, lead 26)
        self._emit('status', dict({'state': 'ended' if clean else 'error', 'kind': None, **shown_pair(out)}, **extra))
        return js.ok(clean=clean, text=shown(out))

    def _worker(self, kind, options, events):
        code, text = 1, ''
        try:
            try:
                code, text = self._core.run(options, events)
            except KeyboardInterrupt:
                code, text = 0, stop_texts(kind)[1]
            except Exception as e:  # noqa: BLE001 - a session never takes the window down
                code, text = 1, 'Unexpected problem: %s' % (e,)
                try:
                    sys.stderr.write(traceback.format_exc())
                except Exception:  # noqa: BLE001
                    pass
        except KeyboardInterrupt:      # the stop's Ctrl+C landed in a handler above
            code, text = 0, stop_texts(kind)[1]
        finally:
            self._ended(kind, code, text, events)

    def _ended(self, kind, code, text, events=None):
        with self._lock:
            self._end = (code, text)
            # a stop that gave up (STOP_LATE: clean_stop returned while this thread ran on) left the end to us
            stopping = self._stop_evt is not None and not self._stop_evt.is_set()
            if not stopping and self._thread is threading.current_thread():
                self._thread = None
        if not stopping:                 # ended by itself (an error, --once, Back) or after a stop that gave up
            if events is not None:
                events.close()           # its pending 5-s check never follows this end (review 28 R1)
            clean = not code
            out = text or (ENDED_TEXT if clean else PROBLEM_TEXT)
            extra = end_extra(events, out)
            self._emit('session_end', dict({'kind': kind, 'reason': 'ended', 'clean': clean, **shown_pair(out)}, **extra))
            self._emit('status', dict({'state': 'ended' if clean else 'error', 'kind': None, **shown_pair(out)}, **extra))


# -- the real core: the launcher in this process ------------------------------------------------------------

class LineTap:
    """The session's run-log file with a reader: every write goes to the file unchanged (its errors too); each
    complete line also goes to on_line, which never breaks a write."""

    def __init__(self, fh, on_line):
        self.fh, self.on_line = fh, on_line
        self._buf = ''
        self._lock = threading.Lock()

    def write(self, s):
        n = self.fh.write(s)
        try:
            with self._lock:
                *lines, rest = (self._buf + str(s)).split('\n')
                self._buf = rest[-TAP_BUF:]
            for ln in lines:
                self.on_line(ln)
        except Exception:  # noqa: BLE001
            pass
        return n

    def flush(self):
        return self.fh.flush()

    def close(self):
        return self.fh.close()

    def __getattr__(self, name):
        return getattr(self.fh, name)


OPTIONS_LINE = 'window session: %s; options: %s'


def options_text(options):
    """The session's launcher options as one command-line string (Windows quoting), '(none)' when empty."""
    import subprocess
    return subprocess.list2cmdline([str(o) for o in options or ()]) or '(none)'


def _flush():
    """A Python call and a loop: CPython raises a pending async exception at these points."""
    for _ in range(3):
        pass


def _interrupt_thread(th):
    import ctypes
    ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(th.ident), ctypes.py_object(KeyboardInterrupt))


class WindowHooks:
    """The window's side of the launcher's hook object (`shramko_goggles_link.Hooks`, lead decision 1): passed as
    `main(options, hooks)`, so no launcher function and no `sys.argv` is swapped. One per session.
      instance_guard: marks "the launcher's own checks passed" and reuses the one-copy guard the window process
                      took at start (takes it only when the window has none).
      stream:         keeps `args`, `adb`, `deploy` for the stop, chains the window's pushes after the console's own
                      on_stats / on_picture / on_goggles_log, runs the launcher's stream_rounds with these hooks.
      park:           after Stop began: KeyboardInterrupt (= console Ctrl+C), so no new round and no adb query."""

    def __init__(self, core, launcher, events):
        self.core, self.sl, self.events = core, launcher, events

    def instance_guard(self, argv):
        self.core._tap_log(self.events)  # main()'s start_log() ran just before: its milestone lines become steps
        # FA2-3 (G8 A2, lead 26): the run log says what this session was started with (the table's --goggles etc.)
        self.core._log(OPTIONS_LINE % (self.events.kind, options_text(argv)))
        self.events.checks_passed()
        if self.core.guard is None:
            self.core.guard = self.sl.take_instance_guard(argv)
        return self.core.guard

    def stream(self, argv, adb, args, deploy, eyepiece_pc):
        core = self.core
        core.args, core.adb, core.deploy, core._ep = args, adb, deploy, eyepiece_pc
        core._chain(args, self.events)
        self.events.status('service')    # stream_rounds begins with reach_service_mode
        with core._plock:
            core.phase = 'stream'
        try:
            return self.sl.stream_rounds(argv, adb, args, deploy, eyepiece_pc, hooks=self)
        finally:
            with core._plock:
                core.phase = 'stop'      # main()'s finally (stop_once, web360_stop) runs next: never interrupted
            _flush()                     # a Ctrl+C sent just before lands here, not inside that finally

    def park(self):
        if self.core.stopping.is_set() and self.core.phase in ('setup', 'stream'):
            self.core.requested.wait(REQUEST_BUDGET_S + 0.5)   # the dead-man request first, then the launcher's stop
            raise KeyboardInterrupt      # the window's stop began: no new round, no adb query (as Ctrl+C)
        self.sl.park_if_deadman_stopping()

    def ask(self, prompt):
        """A question main() would put to the console (today only the N3 report's consent, `input()` there). The
        window asked before the start: GogglesApi.n3_report(risk_ack) starts the 'n3_report' session only after the
        person accepted the consent text the window shows (gui/jsapi.py), so that session answers 'y'. Any other
        question answers '' (= no, stop): a session never waits on a console nobody sees."""
        answer = 'y' if self.events.kind == 'n3_report' else ''
        self.core._log('window answer to the question %r: %r' % (str(prompt)[:80], answer))
        return answer


class LauncherCore:
    """`shramko_goggles_link.main(options, WindowHooks(...))` in the session thread: the console's own path with
    the window's hooks; nothing in the launcher module is replaced for the run."""

    def __init__(self, guard=None, launcher=None, eyepiece=None):
        self.guard = guard
        self._sl, self._ep = launcher, eyepiece
        self.args = self.adb = self.deploy = None
        self.phase = 'idle'           # idle | setup | stream | stop
        self.stopping = threading.Event()
        self.requested = threading.Event()   # the window's dead-man request ended (or none was due): park may stop
        self.requested.set()
        self.finished = False         # main() returned: its own finally (stop_once, web360_stop) has run
        self._plock = threading.Lock()   # phase changes and the Ctrl+C injection never interleave

    def begin_stop(self):
        self.requested.clear()        # Session._stop sends the dead-man request right after this
        self.stopping.set()

    def launcher(self):
        if self._sl is None:
            import shramko_goggles_link as sl
            self._sl = sl
        return self._sl

    def _chain(self, args, events):
        base_stats, base_pic = args.on_stats, args.on_picture
        base_log = getattr(args, 'on_goggles_log', None)
        held = {}

        def on_stats(line):
            base_stats(line)
            try:
                events.stats(line, held.get('stats'))
            except Exception:  # noqa: BLE001
                pass

        def on_picture(capture, encoder, fps, stats):
            base_pic(capture, encoder, fps, stats)
            held['stats'] = stats
            try:
                events.picture(capture, encoder, fps, stats)
            except Exception:  # noqa: BLE001
                pass
            events.plan_settings(getattr(args, 'plan', None), capture, encoder, fps,   # u161-quality B1 item 2
                                 getattr(args, 'mbit', None))                         # m1: the encoder's own
            if not held.get('pump'):
                held['pump'] = True
                threading.Thread(target=self._pose_pump, args=(held, events), name='ggl-pose', daemon=True).start()

        def on_goggles_log(line):
            if base_log is not None:
                base_log(line)
            try:
                events.goggles_log(line)
            except Exception:  # noqa: BLE001
                pass

        args.on_stats, args.on_picture, args.on_goggles_log = on_stats, on_picture, on_goggles_log

    def _pose_pump(self, held, events, every_s=None):
        """Section 12 item 1: the 'pose' event for the 360 indicator from the sender's stats dict (the one on_picture
        got; the sender updates it in place), at most every POSE_EVERY_S and only for a new pose (pose_seq). Ends
        with the stream (phase leaves 'setup' / 'stream'). Reads only; never raises."""
        last = None
        while self.phase in ('setup', 'stream') and not self.stopping.is_set():
            try:
                stats = held.get('stats') or {}
                seq = stats.get('pose_seq')
                if seq is not None and seq != last:
                    payload = pose_payload(stats, time.monotonic())
                    if payload is not None:
                        last = seq
                        events.pose(payload)
            except Exception:  # noqa: BLE001 - the indicator never breaks the stream
                pass
            time.sleep(POSE_EVERY_S if every_s is None else every_s)

    def _tap_log(self, events):
        """U4: the session's run log (main() opened it with start_log() just before the instance guard) gets a
        LineTap, so the launcher's own milestone lines (say() through the Tee, log_only(), the stop's lines) become
        status steps. Nothing in the launcher changes; _close_log closes the tap with the log. No log = no tap."""
        try:
            log = getattr(self.launcher(), 'LOG', None)
            fh = log.get('fh') if isinstance(log, dict) else None
            if fh is None or isinstance(fh, LineTap):
                return None
            tap = LineTap(fh, events.line)
            log['fh'] = tap
            for s in (sys.stdout, sys.stderr):
                if getattr(s, 'fh', None) is fh:
                    s.fh = tap
            return tap
        except Exception:  # noqa: BLE001 - steps are a display; the session goes on without them
            return None

    def _close_log(self, streams):
        """Section 12 item 5: one log per session. The launcher's start_log() opens a run log and wraps sys.stdout /
        sys.stderr in a Tee at every start; the window starts many sessions in one process, so after each session
        the streams go back to what they were before it and its log file is closed. LOG['path'] stays (lane C
        reports on the last session's log)."""
        sys.stdout, sys.stderr = streams
        log = getattr(self.launcher(), 'LOG', None)
        fh = log.get('fh') if isinstance(log, dict) else None
        if fh is not None:
            log.update(fh=None, console=None)
            try:
                fh.close()
            except Exception:  # noqa: BLE001
                pass

    def run(self, options, events):
        sl = self.launcher()
        hooks = WindowHooks(self, sl, events)
        self.args = self.adb = self.deploy = None
        self.stopping.clear()
        self.requested.set()
        self.finished = False
        self.phase = 'setup'
        code, text = 0, ''
        streams = (sys.stdout, sys.stderr)
        os.environ.pop(GOGGLES_ENV, None)    # section 12 item 3: only this session's --goggles reaches main()
        try:
            sl.main(list(options), hooks)
        except KeyboardInterrupt:
            code, text = 0, STOPPED_TEXT
        except SystemExit as e:
            if isinstance(e.code, int) or e.code is None:
                code = e.code or 0
            else:
                code, text = 1, str(e.code)
        except sl.Fatal as e:
            code, text = 1, str(e)
        except Exception as e:  # noqa: BLE001
            code, text = 1, 'Unexpected problem: %s' % (e,)
            self._log(traceback.format_exc())
        finally:
            self.phase = 'idle'
            self.finished = True
            os.environ.pop(GOGGLES_ENV, None)    # and it never targets a later session or a device-table read
        self._after(code)
        self._close_log(streams)
        return code, text

    def _log(self, text):
        try:
            self.launcher().log_only(text)
        except Exception:  # noqa: BLE001
            pass

    def _after(self, code):
        """What run() does after main() returned, minus the console's offers and Enter prompt (R20-S1)."""
        sl = self.launcher()
        for step in (lambda: sl.keys_stop(), lambda: sl.set_phase('ended'),
                     lambda: sl.feedback_end(code, sl.stop_trouble())):
            try:
                step()
            except BaseException:  # noqa: BLE001 - a late Ctrl+C or a feedback error never escapes
                pass

    # -- S1 steps -------------------------------------------------------------------------------------------
    def interrupt(self, th):
        with self._plock:             # never once main()'s finally may have begun (phase 'stop' / 'idle')
            if self.phase in ('setup', 'stream') and th.ident is not None:
                _interrupt_thread(th)

    def active(self):
        if self.deploy is None:
            return False
        import deadman
        return deadman.session_active(self.deploy.SESSION)

    def request_stop(self):
        try:
            return self._request_stop()
        finally:
            self.requested.set()

    def _request_stop(self):
        if self.adb is None or not self.active():
            return None
        result = {}

        def send():
            try:
                self.deploy.request_stop(self.adb, timeout=REQUEST_TIMEOUT_S)
                result['ok'] = True
            except Exception as e:  # noqa: BLE001 - the watchdog's time-out is the fallback
                result['err'] = str(e)[:200]

        th = threading.Thread(target=send, name='ggl-stop-request', daemon=True)
        th.start()
        th.join(REQUEST_BUDGET_S)
        self._log('window stop: dead-man stop request %s' % ('sent' if result.get('ok') else
                                                             'not taken (%s)' % result.get('err', 'no answer')))
        return 'sent' if result.get('ok') else 'failed'

    def stop_once(self):
        """The launcher's stop_once (args.on_stop) when main()'s own finally did not run it; after main() returned
        it already ran there, so on_stop is called once per session."""
        stop = getattr(self.args, 'on_stop', None) if self.args is not None else None
        if stop is not None and not self.finished:
            stop()

    def web360_stop(self):
        if self.args is not None and self._ep is not None:
            self._ep.web360_stop(self.args)
