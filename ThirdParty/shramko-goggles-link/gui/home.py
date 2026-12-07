"""Lane A: `home.*` of the JS API (gui/jsapi.HomeApi). Home: one Start/Stop, live numbers, state.

Every session goes through `Session.run_session` (gui/stream.py); Stop is `Session.clean_stop('button')` (S1).
`start(opts)` builds exactly the options the console gets for the same choice: `--preset X --monitor M
--goggles NAME`, over the options the program was started with (`--gui --preset fps` keeps `--preset fps` unless
Home picks another preset). Picture / Diagnostics / About / settings (stage A4) answer `not_ready` until they land.
"""
import os
import subprocess
import sys
import threading
import time

from gui import i18n
from gui import jsapi as js
from gui import texts

PRESETS = ('latency', 'fps', 'quality')
VALUE_OPTIONS = {'preset': '--preset', 'monitor': '--monitor', 'goggles': '--goggles'}
NOT_READY = 'This part of the window comes in the next step.'

# U3/U4 device check before any session (stage 3a): 'nogoggles' / 'ready' status events while Home is idle.
DEVICE_EVERY_S = 2.0          # task limit: the PnP listing at most every 2 s, and only while no session runs
IDLE_STATES = ('idle', 'nogoggles', 'ready')   # an 'ended' / 'error' result stays on Home until the next Start
RESULT_STATES = ('ended', 'error')            # R1: listed too (DeviceWatch.seen), but no status replaces the result
NOGOGGLES_TEXT = 'Connect the DJI Goggles 3 to this PC with a USB cable and switch them on.'
READY_TEXT = '%s connected.'
TWO_TEXT = 'Two or more goggles are connected: choose one on the Goggles screen.'
# U5 (lead 26, G8 B: the Integra showed as "e3t connected." and Start failed with the console's refusal): a device the
# launcher sends to the bridge path (device_profiles.dispatch with the flag = 'bridge', as gui/goggles.py's Integra
# row) gets its model, what to do on the goggles and a way to the Goggles screen, where its own Start and risk box are.
BRIDGE_DEVICE = 'DJI Goggles 2 (experimental)'
BRIDGE_HINT = ('On the goggles open More > DJI Virtual Flight and keep that screen, then start them on the Goggles '
               'screen.')
BRIDGE_SCREEN = 'goggles'
# u161-ux S1 items 1 and 3 (owner 05.12): the Integra is supported. Home's and the Simulator tab's Start run the same
# bridge session the Goggles screen starts (gui/goggles.start_bridge), with no risk box; Virtual Flight is a short
# "before Start" line, not a refusal (only the bridge's own "no answer to the simulator-mode request" says it is
# closed). A Goggles 2 keeps the Goggles screen with its risk box (gui/goggles.RISK_CODES).
INTEGRA_DEVICE = 'DJI Goggles Integra'
# u161-ux S2 item 4: only the steps that really matter, per detected model (gui/texts.py, diag-a.md section 9)
from gui.texts import BEFORE_START_BRIDGE as BEFORE_START_VF  # noqa: E402
from gui.texts import BEFORE_START_G3  # noqa: E402
STEP_KEYS = ('step', 'step_id', 'step_n', 'steps_total', 'since', 'device', 'path')


def goggles_on_usb(bus_name=None):
    """(state, text, device) from the PnP listing the launcher itself uses before service mode (winpnp.list_goggles:
    SetupAPI enumeration, read-only; no adb, no USB write). Raises where there is no listing (not Windows).
    A Goggles 2 / Integra (by its USB name, or the Integra's e3t-<serial> with the Goggles 2 / Integra USB layout)
    gives ('ready', BRIDGE_HINT, BRIDGE_DEVICE, 'bridge'). `bus_name`: the device `--goggles <name>` takes (R2)."""
    import shramko_goggles_link  # noqa: F401 - puts orchestrator/ on sys.path
    import device_profiles
    import winpnp
    try:
        nodes = winpnp.list_goggles(bus_name=bus_name) if bus_name else winpnp.list_goggles()
    except device_profiles.TwoGoggles:
        return 'ready', i18n.tr('py.home.two', TWO_TEXT), None
    if not nodes:
        return 'nogoggles', i18n.tr('py.home.nogoggles', NOGOGGLES_TEXT), None
    bus = winpnp.goggles_name(nodes)
    layout = {n['mi']: winpnp.iface_tag(n) for n in nodes if n.get('mi') is not None}
    code, verdict = device_profiles.classify_usb(bus, layout) if (bus or layout) else (None, 'unknown')
    if device_profiles.dispatch(code, verdict, experimental=True) == 'bridge':
        from gui.goggles import bridge_risk
        # review 28 M1: the full USB name (with the serial) names THIS device for the Goggles 2 marks (with_marks)
        full = next((n.get('bus_name') for n in nodes if n.get('mi') is None and n.get('bus_name')), '') or ''
        if bridge_risk(code):
            return 'ready', i18n.tr('py.home.bridge_hint', BRIDGE_HINT), BRIDGE_DEVICE, 'bridge', {'risk': True, 'bus_name': full}
        return 'ready', i18n.tr('py.home.ready', READY_TEXT.replace('%s', '{name}'), name=INTEGRA_DEVICE), INTEGRA_DEVICE, 'bridge', {'risk': False, 'bus_name': full,
                                                                               'before': texts.localize(BEFORE_START_VF)}
    name =device_profiles.lookup(code).name if code else (bus or 'DJI goggles')   # the model name ('DJI Goggles 3')
    return 'ready', i18n.tr('py.home.ready', READY_TEXT.replace('%s', '{name}'), name=name), name


def listing_payload(result):
    """goggles_on_usb()'s (state, text, device[, path]) as a status payload; 'path': 'bridge' only for a Goggles 2 /
    Integra (Home shows BRIDGE_HINT and the Goggles button)."""
    state, text, device, *path = result
    payload = {'state': state, 'kind': None, 'text': text, 'device': device}
    if path and path[0]:
        payload['path'] = path[0]
        if len(path) > 1 and isinstance(path[1], dict):
            payload.update(path[1])   # S1: 'risk' (Goggles 2: the Goggles screen's box), 'before' (Integra)
    elif state == 'ready' and device:
        payload['before'] = texts.localize(BEFORE_START_G3)   # u161-ux S2 item 4: one named Goggles 3 (or receiver) device
    return payload


def with_marks(bus, payload):
    """Review 28 M1/A2: the one decision for every Start but the Goggles screen's own: a bridge device the window
    knows answered as a Goggles 2 (gui/goggles.Goggles2Marks, by its USB name) is a Goggles 2 here too: Home shows
    the way to the risk box instead of Start, and HomeApi.start (the bar, Home, the Simulator tab) starts nothing."""
    if not isinstance(payload, dict) or payload.get('path') != 'bridge' or payload.get('risk') is not False:
        return payload
    from gui.goggles import ANSWERED_G2_MODEL, marks_for
    if not marks_for(bus).covers(payload.get('bus_name')):
        return payload
    out = {k: v for k, v in payload.items() if k != 'before'}
    out.update(risk=True, device=ANSWERED_G2_MODEL, text=texts.localize(texts.CONSENT_TEXT))
    return out


class DeviceWatch:
    """Before any session Home shows 'nogoggles' (what to plug in) or 'ready' (the device and Start). check() reads
    the listing only while no session runs and Home's last state is idle-like, and emits {'state', 'kind': None,
    'text', 'device'} through Session.emit_idle when it differs from the last status (so right after 'idle')."""

    def __init__(self, session, bus, every_s=DEVICE_EVERY_S, lister=None):
        self.session, self.bus, self.every_s = session, bus, every_s
        self.lister = lister or goggles_on_usb
        self.stopped = threading.Event()
        self.reads = 0                # listings done (tests: none while a session runs)
        self.seen = {}                # the last listing's payload (HomeApi.start: a bridge device is not started)

    def check(self):
        if self.session.busy():
            return None
        last = self.bus.last.get('status') or {'state': 'idle'}
        result = last.get('state') in RESULT_STATES
        if last.get('state') not in IDLE_STATES and not result:
            return None
        try:
            self.reads += 1
            payload = self.read()
        except Exception:  # noqa: BLE001 - no listing here: Home keeps its state
            return None
        self.seen = payload
        if payload.get('state') == 'nogoggles':
            from gui.goggles import marks_for
            marks_for(self.bus).keep(())   # review 28 m4: nothing on USB, so no device keeps a Goggles 2 mark
        if result:
            return None               # R1: the device is known again, the result sentence stays until the next Start
        if all(last.get(k) == v for k, v in payload.items()) and last.get('path') == payload.get('path'):
            return None
        return payload if self.session.emit_idle('status', payload) else None

    def read(self):
        """One fresh listing as a status payload (HomeApi.start reads it too, R1)."""
        return with_marks(self.bus, listing_payload(self.lister()))

    def run(self):
        self.check()
        while not self.stopped.wait(self.every_s):
            self.check()

    def start(self):
        threading.Thread(target=self.run, name='ggl-devices', daemon=True).start()
        return self

    def stop(self):
        self.stopped.set()


def set_option(options, flag, value):
    """`options` with `flag value` replaced (or appended); both the `--flag value` and `--flag=value` forms."""
    out, i = [], 0
    while i < len(options):
        a = options[i]
        if a == flag:
            i += 2
            continue
        if a.startswith(flag + '='):
            i += 1
            continue
        out.append(a)
        i += 1
    return out + [flag, str(value)]


# A1 (review 26): `--gui --experimental-bridge` hands the flag to the window as a base option; Home's Start never runs
# the bridge (only the Goggles screen's start_bridge(risk_ack=True) does), so the bridge's own options leave Home's base.
BRIDGE_ONLY = ('--experimental-bridge', '--bridge-probe')          # = device_profiles.BRIDGE_FLAG, BRIDGE_ONLY_FLAGS
BRIDGE_ONLY_VALUES = ('--bridge-bitrate-mbps', '--bridge-seconds')  # bridge_goggles2.VALUE_OPTIONS named for it
# contract C1: the Goggles 2 consent comes only from the Goggles screen's start_bridge(True), never from Home's base
GOGGLES2_CONSENT = '--goggles2-consent'                             # = shramko_goggles_link.GOGGLES2_CONSENT_FLAG


def home_base(options):
    """The program's start options without the bridge's own flags and values (both `--x v` and `--x=v`)."""
    out, i, opts = [], 0, [str(a) for a in options or ()]
    while i < len(opts):
        a = opts[i]
        name = a.split('=', 1)[0]
        if name in BRIDGE_ONLY or name in BRIDGE_ONLY_VALUES or name == GOGGLES2_CONSENT:
            i += 2 if (a == name and name in BRIDGE_ONLY_VALUES) else 1
            continue
        out.append(a)
        i += 1
    return out


# u161-quality B1 item 3: the Quality chips drive the bridge (DJI Goggles 2 / Integra) too. Only values the bridge
# already runs: its default 100 fps 32 Mbit/s and its encoder-test fallbacks 60 fps 24 and 16 Mbit/s
# (bridge_goggles2.FPS_CHOICES, BITRATE_CHOICES, prewarm_candidates). The bridge's encoder test still tries the chip's
# numbers first and falls back at run time. Auto passes nothing (the bridge's own default).
BRIDGE_CHIPS = {'latency': (100, 32), 'fps': (100, 24), 'quality': (60, 24)}
BRIDGE_DEFAULT = (100, 32)            # upstream engine: min(32, fps x 8 x 50,000 / 1e6) at 100 fps
BRIDGE_FALLBACK_FPS, BRIDGE_FALLBACK_MBPS = 60, 16   # = bridge_goggles2.PREWARM_FALLBACK_FPS / _MBPS
BRIDGE_FRAME_BYTES = 50_000           # upstream MAX_AVERAGE_FRAME_BYTES: Mbit/s <= fps x 8 x this / 1e6


def bridge_cap(fps):
    """The most Mbit/s the bridge takes at `fps` (upstream: fps x 8 x 50,000 / 1e6): 40 at 100 fps, 24 at 60."""
    return int(fps * 8 * BRIDGE_FRAME_BYTES / 1e6)


def bridge_numbers(preset, manual=None):
    """(fps, Mbit/s) a bridge start runs with. B2: a manual value wins; the chip fills what is left on Auto; a
    Mbit/s above what that fps carries (a chip's 32 under a manual 60 fps, a hand-edited file) gives way to the
    bridge's own default at that fps, min(32, cap)."""
    m = manual or {}
    chip_fps, chip_mbit = BRIDGE_CHIPS.get(preset or '', (None, None))
    fps = m.get('fps') or chip_fps or BRIDGE_DEFAULT[0]
    cap = bridge_cap(fps)
    mbit = next((v for v in (m.get('mbit'), chip_mbit) if v and v <= cap), None) or min(BRIDGE_DEFAULT[1], cap)
    return fps, mbit


def bridge_flags(preset, manual=None):
    """The bridge's flags for a chip and the manual bridge settings (B2): `--fps=` and `--bridge-bitrate-mbps=`
    when a chip or a manual fps / Mbit/s is set, `--encoder=` / `--capture=` when set by hand; [] for Auto with
    nothing set by hand (the bridge decides)."""
    if preset not in (None, '') and preset not in BRIDGE_CHIPS:
        raise ValueError('unknown preset %r' % (preset,))
    m = manual or {}
    out = []
    if preset or m.get('fps') or m.get('mbit'):
        fps, mbps = bridge_numbers(preset, m)
        out += ['--fps=%d' % fps, '--bridge-bitrate-mbps=%d' % mbps]
    if m.get('encoder'):
        out.append('--encoder=' + m['encoder'])
    if m.get('capture'):
        out.append('--capture=' + m['capture'])
    return out


# r2-m2 (review 29): a bridge device the USB list gives no name gets no chip / manual flags (rule A); the run log and
# the Quality screen (quality_plan 'named') say so instead of dropping the choice without a word
UNPINNED_LOG = ('Quality: these goggles give no USB name, so the Quality choice and the manual settings are not '
                'passed to them; the bridge starts with its own default.')


def log_unpinned():
    try:
        import shramko_goggles_link as sl
        sl.log_only(UNPINNED_LOG)
    except Exception:  # noqa: BLE001 - a log line never stops a start
        pass


def bridge_tries(fps, mbps):
    """The (fps, Mbit/s) the bridge's encoder test tries in order (bridge_goggles2.prewarm_candidates): the chosen
    numbers, then 60 fps (its default rate there when the chosen one is too high), then 60 fps 16 Mbit/s."""
    out = [(fps, mbps)]
    cap = int(BRIDGE_FALLBACK_FPS * 8 * BRIDGE_FRAME_BYTES / 1e6)
    if fps != BRIDGE_FALLBACK_FPS:
        out.append((BRIDGE_FALLBACK_FPS, mbps if mbps <= cap else min(BRIDGE_DEFAULT[1], cap)))
    if BRIDGE_FALLBACK_MBPS < min(m for _, m in out):
        out.append((BRIDGE_FALLBACK_FPS, BRIDGE_FALLBACK_MBPS))
    return [t for i, t in enumerate(out) if t not in out[:i]]


# B1 item 4: the chosen chip is kept in the window's block of the settings file (as the language), so a restart
# keeps it. '' = Auto. The autotune never reads this block (it reads `options`).
def saved_preset(base=None):
    v = i18n.read_settings(base).get('preset')
    return v if v in PRESETS else ''


MATCH_FLAG = '--match-display'      # = shramko_goggles_link.MATCH_DISPLAY_FLAG (train 1.6.2, u162-res)
NO_MATCH_FLAG = '--no-match-display'    # = shramko_goggles_link.NO_MATCH_DISPLAY_FLAG (1.6.4, u164-res)
MATCH_DEFAULT = True                # 1.6.4 (u164-res): on by default; the launcher applies the screen condition


def match_display_choice(base=None):
    """The saved choice of the toggle: True / False as the person set it, None = never set (the default applies).
    `save_match_display` is the only writer and writes only on a click, so a False is always somebody's OFF."""
    v = i18n.read_settings(base).get('match_display')
    return v if isinstance(v, bool) else None


def saved_match_display(base=None):
    """The Quality screen's toggle "Switch to 1920x1080 while streaming" (window block `match_display`) as shown:
    the saved choice, else the default (on since 1.6.4)."""
    v = match_display_choice(base)
    return MATCH_DEFAULT if v is None else v


def save_match_display(on, base=None):
    if not isinstance(on, bool):
        raise ValueError('match_display must be true or false')
    st = i18n._settings()

    def change(data):
        data['window'] = dict(data.get('window') or {}, match_display=on)
    if not st.update(change, i18n.settings_path(base)):
        raise OSError('the settings file could not be written')
    return saved_match_display(base)


def monitor_rows(analysis):
    """`home.monitors()` data from autotune's monitor list (the `--list-monitors` numbers)."""
    out = []
    for m in (analysis or {}).get('monitors') or ():
        out.append({'id': str(m.get('index')), 'name': str(m.get('label') or m.get('name') or ''),
                    'width': int(m.get('width') or 0), 'height': int(m.get('height') or 0),
                    'refresh': int(m.get('refresh_hz') or 0), 'adapter': str(m.get('adapter') or ''),
                    'primary': bool(m.get('primary'))})
    return out


def save_preset(preset, base=None):
    if preset not in ('',) + PRESETS:
        raise ValueError('unknown preset %r' % (preset,))
    st = i18n._settings()

    def change(data):
        data['window'] = dict(data.get('window') or {}, preset=preset)
    if not st.update(change, i18n.settings_path(base)):
        raise OSError('the settings file could not be written')
    return saved_preset(base)


# u161-quality B2 (owner 05.12: advanced users type the settings by hand, warned that a wrong value can break the
# picture): only the stage A section 4 fields, only their safe values, no free text. Goggles 3: the autotune's
# `options` block of the settings file (the sender reads it at every start; its command line wins). The bridge: the
# window block, passed as its own flags at a start under the chip's pin rule (A). Never offered: the bridge's frame cap
# (56,000 bytes) or VBV (the one value that can leave the goggles black until a power cycle), size, B-frames, refs,
# profile, x264 threads, flv, the IDR cap, NVENC presets. Monitor: not here (a saved number goes stale with the
# screens and the sender then stops; Home passes the monitor per start).
MANUAL_FIELDS = {
    'receiver': {'fps': (50, 100), 'mbit': (20, 22.5, 25, 30, 35, 40, 45, 50, 55, 60), 'vbv_frames': (1, 2),
                 'keyframe_s': (1, 2, 3), 'encoder': ('h264_nvenc', 'h264_amf', 'h264_qsv', 'libx264'),
                 'capture': ('ddagrab', 'gdigrab')},
    'bridge': {'fps': (60, 100), 'mbit': (8, 10, 12, 16, 20, 24, 30, 32, 40), 'encoder': ('nvenc', 'amf'),
               'capture': ('ddagrab', 'gfxcapture')},
}
BRIDGE_WINDOW_KEYS = {k: 'bridge_' + k for k in MANUAL_FIELDS['bridge']}
IDR_BITS = 8 * (1 << 20)       # autotune.MAX_IDR_BYTES: Mbit/s x buffer / fps above it = keyframes the goggles drop
X264_FPS = 50                  # autotune.SOFTWARE_FPS: x264 runs at 50 fps


def _offered(value, allowed):
    return value is not None and not isinstance(value, bool) and isinstance(value, (int, float, str)) \
        and value in allowed


def pc_encoders(analysis=None, autotune=None):
    """The Goggles 3 encoders this PC has (autotune.candidates: its graphics cards, then x264), None if unknown."""
    try:
        if autotune is None:
            import shramko_goggles_link  # noqa: F401 - puts eyepiece-pc/ on sys.path
            import autotune
        out = []
        for p in autotune.candidates(analysis if analysis is not None else autotune.analyse()):
            if p.encoder not in out:
                out.append(p.encoder)
        return out or None
    except Exception:  # noqa: BLE001 - unknown: the fixed list
        return None


def manual_ranges(encoders=None):
    """{'receiver': {field: [values]}, 'bridge': {...}}: what the page offers; encoders cut to this PC's when known."""
    out = {g: {k: list(v) for k, v in f.items()} for g, f in MANUAL_FIELDS.items()}
    if encoders:
        out['receiver']['encoder'] = [e for e in out['receiver']['encoder'] if e in encoders]
        out['bridge']['encoder'] = [e for e in out['bridge']['encoder'] if 'h264_' + e in encoders]
    return out


def manual_values(base=None):
    """{'receiver': {field: value|None}, 'bridge': {field: value|None}} as stored. The receiver's as the sender reads
    them (also values written by hand); the bridge's only when the bridge takes them."""
    data = i18n._settings().load(i18n.settings_path(base))
    opts, window = data.get('options') or {}, data.get('window') or {}
    bridge = {}
    for k, allowed in MANUAL_FIELDS['bridge'].items():
        v = window.get(BRIDGE_WINDOW_KEYS[k])
        bridge[k] = v if _offered(v, allowed) else None
    return {'receiver': {k: opts.get(k) for k in MANUAL_FIELDS['receiver']}, 'bridge': bridge}


def saved_bridge_manual(base=None):
    try:
        return manual_values(base)['bridge']
    except Exception:  # noqa: BLE001 - unreadable: nothing set by hand
        return {}


def manual_state(base=None):
    v = manual_values(base)
    return {'values': v, 'on': any(x is not None for g in v.values() for x in g.values())}


def validate_manual(manual, encoders=None):
    """The checked {'receiver': {...}, 'bridge': {...}} (a group left out stays as stored; None = Auto), or ValueError
    with the window's text. `encoders`: a callable giving this PC's Goggles 3 encoders (None = unknown)."""
    if not isinstance(manual, dict) or not manual or set(manual) - set(MANUAL_FIELDS):
        raise ValueError(i18n.tr('py.home.manual_shape', 'These manual settings are not in this version.'))
    out = {}
    for group, values in manual.items():
        fields = MANUAL_FIELDS[group]
        if not isinstance(values, dict) or set(values) - set(fields):
            raise ValueError(i18n.tr('py.home.manual_shape', 'These manual settings are not in this version.'))
        clean = {}
        for k in fields:
            v = values.get(k)
            if v is not None and not _offered(v, fields[k]):
                raise ValueError(i18n.tr('py.home.manual_value', 'This value is not one the window offers: {value}.',
                                         value=v))
            clean[k] = v
        out[group] = clean
    rec = out.get('receiver')
    if rec:
        if rec['encoder'] is not None and encoders is not None:
            have = encoders()
            if have is not None and rec['encoder'] not in have:
                raise ValueError(i18n.tr('py.home.manual_no_encoder', 'This PC has no {name} encoder.',
                                         name=rec['encoder']))
        if rec['encoder'] == 'libx264' and rec['fps'] not in (None, X264_FPS):
            raise ValueError(i18n.tr('py.home.manual_x264_fps', 'The processor encoder (x264) runs at 50 fps: choose '
                                                                '50 fps or Auto.'))
        # stage A section 4: Mbit/s x buffer / fps over 1 MiB drops keyframes (worst case: Auto = 60 Mbit/s, 50 fps)
        mbit, fps, vbv = rec['mbit'] or 60, rec['fps'] or X264_FPS, rec['vbv_frames'] or 2
        if mbit * 1_000_000 * vbv / fps > IDR_BITS:
            raise ValueError(i18n.tr('py.home.manual_vbv', 'This picture buffer is over 1 MiB a picture at this '
                                                           'bitrate: the goggles would drop keyframes.'))
    br = out.get('bridge')
    if br and br['encoder'] is not None and encoders is not None:
        have = encoders()
        if have is not None and 'h264_' + br['encoder'] not in have:
            raise ValueError(i18n.tr('py.home.manual_no_encoder', 'This PC has no {name} encoder.', name=br['encoder']))
    if br and br['mbit'] is not None and br['mbit'] > bridge_cap(br['fps'] or BRIDGE_FALLBACK_FPS):
        raise ValueError(i18n.tr('py.home.manual_bridge_mbit', 'Above {cap} Mbit/s DJI Goggles 2 / Integra need '
                                                               '100 fps chosen here.',
                                 cap=bridge_cap(BRIDGE_FALLBACK_FPS)))
    return out


def save_manual(clean, base=None):
    """Write checked values: the receiver's into the autotune's `options`, the bridge's into the window block."""
    def change(data):
        if 'receiver' in clean:
            data['options'] = dict(data.get('options') or {}, **clean['receiver'])
        if 'bridge' in clean:
            window = {k: v for k, v in (data.get('window') or {}).items() if k not in BRIDGE_WINDOW_KEYS.values()}
            window.update({BRIDGE_WINDOW_KEYS[k]: v for k, v in clean['bridge'].items() if v is not None})
            data['window'] = window
    if not i18n._settings().update(change, i18n.settings_path(base)):
        raise OSError('the settings file could not be written')


def reset_manual(base=None):
    """Back to defaults: every autotune option -> None (also preset and monitor set by hand), no bridge value."""
    st = i18n._settings()

    def change(data):
        data['options'] = {k: None for k in st.OPTION_KEYS}
        data['window'] = {k: v for k, v in (data.get('window') or {}).items() if k not in BRIDGE_WINDOW_KEYS.values()}
    if not st.update(change, i18n.settings_path(base)):
        raise OSError('the settings file could not be written')


# B1 item 1: what every Quality chip sets on this PC, as data (the page words it with ggl.t). Goggles 3: the same
# autotune.plan() call the sender makes at its start (eyepiece_pc.load_plan): no probe, no measurement, no device
# contact. Bridge: its own numbers above. No delay number per choice: none was measured (stage A section 5).
PLAN_FLAGS = {'monitor': '--monitor', 'fps': '--fps', 'encoder': '--encoder', 'capture': '--capture'}
GOGGLES_SIZE = (1920, 1080)          # the goggles' picture (eyepiece_pc WIDTH x HEIGHT, the bridge's scale)


def option_value(options, flag):
    """The last value of `flag` in `options` (`--flag v` or `--flag=v`), else None."""
    out, opts = None, [str(a) for a in options or ()]
    for i, a in enumerate(opts):
        if a == flag and i + 1 < len(opts):
            out = opts[i + 1]
        elif a.startswith(flag + '='):
            out = a[len(flag) + 1:]
    return out


def encoder_words(encoder, plan_words):
    """M1 (review 29): the words the sender really passes to `encoder` for the plan's `encoder_preset` entry
    (eyepiece_pc.encoder_words, the helper its `_encoder_args` uses), never the plan's raw words."""
    import shramko_goggles_link  # noqa: F401 - puts eyepiece-pc/ on sys.path
    import eyepiece_pc
    return eyepiece_pc.encoder_words(encoder, plan_words or '')


def _buffer_ms(plan, encoder, mbit=None):
    return _buffer(plan, encoder, mbit)[0]


def _buffer(plan, encoder, mbit=None, cap_steps=0):
    """(ms, cut) of the buffer the encoder really uses (eyepiece_pc.buffer_in_use, the sender's `vbv_size`)."""
    import eyepiece_pc
    return eyepiece_pc.buffer_in_use(plan, encoder, mbit, cap_steps)


def plan_row(plan, hybrid_note=False):
    """One chip's row from an autotune Plan: the numbers the sender starts with (first encoder of its order).
    `measured`: the plan comes from this PC's tuning cache (`--tune-full`), not the fixed table (m5)."""
    enc = plan.pipelines[0].encoder if plan.pipelines else None
    ms, cut = _buffer(plan, enc)         # m: what the encoder really uses; the window shows it, not the pictures
    return {'preset': plan.preset, 'fps': int(plan.fps), 'mbit': plan.mbit, 'vbv_frames': int(plan.vbv_frames),
            'vbv_ms': ms, 'vbv_cut': cut,     # u164-hz F2: after the goggles' 1 MiB cut (50 Mbit/s: ~151 ms)
            'encoder': enc,
            'encoder_preset': encoder_words(enc, (plan.encoder_preset or {}).get(enc, '')) if enc else '',
            'may_step': bool(hybrid_note), 'measured': getattr(plan, 'source', 'static') == 'cache'}


def sender_ffmpeg():
    """m5 (review 29): the ffmpeg the sender resolves (eyepiece_pc.find_ffmpeg, the bundled one first), so the plan
    shown here reads the same tuning-cache entry the sender reads. None when there is none."""
    try:
        import shramko_goggles_link  # noqa: F401 - puts eyepiece-pc/ on sys.path
        import eyepiece_pc
        return eyepiece_pc.find_ffmpeg(None)
    except (SystemExit, Exception):  # noqa: BLE001 - no ffmpeg: autotune.plan's own lookup, as the sender's
        return None


def screen_fit(width, height):
    """Item 5 codes: 'shrink' = larger than the goggles' 1920x1080 (every picture is shrunk), 'bars' = not 16:9."""
    w, h = GOGGLES_SIZE
    out = []
    if width > w or height > h:
        out.append('shrink')
    if width * h != height * w:
        out.append('bars')
    return out


def bridge_plan(manual=None):
    """{'' (Auto) | preset: {'fps', 'mbit', 'tries': [[fps, mbit], ...][, 'encoder']}}: what the bridge starts with
    (B2: with the manual bridge settings, bridge_numbers) and its encoder test order (bridge_tries)."""
    m = manual or {}
    out = {}
    for p in ('',) + PRESETS:
        f, mb = bridge_numbers(p, m)
        out[p] = {'fps': f, 'mbit': mb, 'tries': [list(t) for t in bridge_tries(f, mb)]}
        if m.get('encoder'):
            out[p]['encoder'] = m['encoder']
    return out


def receiver_plan(base=(), analysis=None, autotune=None):
    """Goggles 3: {'receiver': {'' | preset: row}, 'auto': {'preset', 'why'}, 'step': {'fps', 'hot_c'}, 'screen': {...}}.
    why: 'option' (the program was started with --preset), 'settings' (a preset in the settings file's options),
    'hybrid' (Intel draws the screen, a second GPU without one: autotune.default_preset), 'one_gpu' (one GPU draws the
    screen and runs games), 'default'."""
    if autotune is None:
        import shramko_goggles_link  # noqa: F401 - puts eyepiece-pc/ on sys.path
        import autotune
    if analysis is None:
        analysis = autotune.analyse()
    kw = {}
    for key, flag in PLAN_FLAGS.items():
        v = option_value(base, flag)
        if v not in (None, ''):
            try:
                kw[key] = int(v) if key == 'fps' else v
            except ValueError:
                continue             # the sender refuses a bad --fps itself
    t = autotune.topology(analysis, kw.get('monitor'))
    owner_enc = autotune.ENCODER_OF.get((t['owner'] or {}).get('vendor'))
    ffmpeg = sender_ffmpeg()
    fkw = {'ffmpeg': ffmpeg} if ffmpeg else {}      # = eyepiece_pc.load_plan's call: the same cache key
    rows = {}
    for preset in ('',) + PRESETS:
        p = autotune.plan(analysis, autotune.Options(preset=preset or option_value(base, '--preset'), **kw), **fkw)
        enc = p.pipelines[0].encoder if p.pipelines else None
        # the plan's own note (autotune.plan, "Quality encodes on a GPU without a monitor"): may step to 50 fps
        rows[preset] = plan_row(p, p.preset == 'quality' and p.source == 'static' and t['hybrid'] and enc is not None
                                and enc != owner_enc)
    if option_value(base, '--preset'):
        why = 'option'
    elif autotune.options_from_settings(autotune.Options(**kw))[0].preset in PRESETS:
        why = 'settings'
    elif t['hybrid']:
        why = 'hybrid'
    elif t['owner'] is not None and t['owner'] is t['game']:
        why = 'one_gpu'
    else:
        why = 'default'
    m = t['monitor']
    screen = None
    if m and m.get('width') and m.get('height'):
        screen = {'width': int(m['width']), 'height': int(m['height']), 'refresh_hz': m.get('refresh_hz'),
                  'fit': screen_fit(int(m['width']), int(m['height']))}
    return {'receiver': rows, 'auto': {'preset': rows['']['preset'], 'why': why},
            'step': {'fps': autotune.STEP_LOW_FPS, 'hot_c': autotune.STEP_HOT_C}, 'screen': screen,
            'encoders': pc_encoders(analysis, autotune)}        # B2: this PC's encoders (quality_plan takes it out)


def start_options(opts, base_options=()):
    """The launcher options for Home's Start: base options of this program run, then Home's choices."""
    opts = opts or {}
    if not isinstance(opts, dict):
        raise ValueError('start options must be an object')
    out = [str(a) for a in base_options]
    unknown = sorted(set(opts) - set(VALUE_OPTIONS))
    if unknown:
        raise ValueError('unknown start option %s' % unknown[0])
    preset = opts.get('preset')
    if preset not in (None, '') and preset not in PRESETS:
        raise ValueError('unknown preset %r' % (preset,))
    for key in ('preset', 'monitor', 'goggles'):
        v = opts.get(key)
        if v in (None, ''):
            continue
        v = str(v).strip()
        if not v or v.startswith('-') or '\n' in v:
            raise ValueError('bad value for %s' % key)
        out = set_option(out, VALUE_OPTIONS[key], v)
    return out


class HomeApi(js.HomeApi):

    def __init__(self, session, bus, base_options=(), version=''):
        self._session, self._bus = session, bus
        self._base = home_base(base_options)     # A1: never the bridge's flag (only start_bridge(risk_ack=True))
        self._version = version
        self._devices = None          # the DeviceWatch, or host.build's callable giving program.devices (private:
                                      # pywebview exposes public attributes to the page)

    def _start_payload(self, opts):
        """The listing payload of the device this Start would take, from a FRESH read-only listing (R1: never the
        watch's snapshot, which a session leaves behind): the table's choice (`--goggles`, R2) by name, else what
        the watch lists. No watch (unit tests without host.build) or no listing: {}."""
        watch = self._devices() if callable(self._devices) else self._devices
        if watch is None:
            return {}
        chosen = str((opts or {}).get('goggles') or '').strip() if isinstance(opts, dict) else ''
        try:
            if chosen:
                payload = listing_payload(goggles_on_usb(chosen))
            else:
                read = getattr(watch, 'read', None)
                payload = read() if read is not None else getattr(watch, 'seen', None)
            return with_marks(self._bus, payload or {})
        except Exception:  # noqa: BLE001 - no listing here: the launcher's own gate decides, as before
            return {}

    def _start_path(self, opts):
        """'bridge' when the device this Start would take is a Goggles 2 / Integra, else None (see _start_payload)."""
        return self._start_payload(opts).get('path')

    def start(self, opts):
        try:
            options = start_options(opts, self._base)
        except ValueError as e:
            return js.fail('invalid', str(e))
        payload = self._start_payload(opts)
        if payload.get('path') == 'bridge':
            if payload.get('risk') is not False:
                # U5: a Goggles 2 (or a bridge device of unknown risk, or one that answered as a Goggles 2: review 28
                # M1/A2) starts on the Goggles screen, behind its risk box (start_bridge(risk_ack)). Nothing is
                # started here; the answer names the button to press there.
                return dict(js.fail('bridge', texts.localize(texts.BOX_START_TEXT)), screen=BRIDGE_SCREEN)
            # S1 item 1: an Integra starts here, the same session as the Goggles screen's start_bridge: only the
            # bridge flag and the table's choice (A1: Home's base options never reach the bridge)
            import shramko_goggles_link  # noqa: F401 - puts orchestrator/ on sys.path
            import device_profiles
            chosen =str((opts or {}).get('goggles') or '').strip()
            # B1 item 3 + A (review 29, lead): the chip's flags only together with `--goggles <bus name>` of this
            # bridge device (the table's choice, else the bus name the fresh listing gave it); no name, no chip
            # flags, so a device the launcher finds at launch (a Goggles 3) never gets the chip's --fps
            # B2: the manual bridge settings come along under the same rule (manual values win over the chip)
            chips = bridge_flags((opts or {}).get('preset'), saved_bridge_manual())
            pin = chosen or str(payload.get('bus_name') or '').strip()
            if not pin:
                if chips:
                    log_unpinned()         # r2-m2: said in the run log (and on the Quality screen), not dropped silently
                chips = []
            name = chosen or (pin if chips else '')
            return self._session.run_session('bridge', [device_profiles.BRIDGE_FLAG]
                                             + (['--goggles', name] if name else []) + chips)
        # u164-res: a saved choice is passed as its flag; never set = no flag, so the launcher's default (on: switches a
        # screen larger than 1920x1080 or not 16:9, a 1920x1080 screen gets the no-resize chain) applies, as in the console
        choice = match_display_choice()
        if choice is not None and MATCH_FLAG not in options and NO_MATCH_FLAG not in options:
            options = options + [MATCH_FLAG if choice else NO_MATCH_FLAG]
        return self._session.run_session('picture', options)

    def stop(self):
        return self._session.clean_stop('button')

    def status(self):
        last = self._bus.last.get('status') or {'state': 'idle', 'kind': None, 'text': 'Ready.'}
        extra = {k: last[k] for k in STEP_KEYS if k in last}       # U4 step fields / the checked device
        return js.ok(state=last.get('state'), kind=last.get('kind'), text=last.get('text', ''),
                     version=self._version, busy=self._session.busy(), now=round(time.monotonic(), 3), **extra)

    def stats(self):
        return js.ok(stats=self._bus.last.get('stats') or {})

    def environment(self):
        try:
            import shramko_goggles_link as sl
            return js.ok(text=sl.environment_report())
        except Exception as e:  # noqa: BLE001
            return js.fail('failed', i18n.tr('py.home.diag_failed', 'The diagnostics could not be read: {error}', error=e))

    def monitors(self):
        # u162-res: the --list-monitors data from autotune.analyse(), no goggles contact
        try:
            import shramko_goggles_link  # noqa: F401 - puts eyepiece-pc/ on sys.path
            import autotune
            return js.ok(monitors=monitor_rows(autotune.analyse()))
        except Exception as e:  # noqa: BLE001 - an answer, never an exception out of the API
            return js.fail('failed', i18n.tr('py.home.monitors_failed', 'The screens could not be read: {error}', error=e))

    def get_settings(self):
        # u161-i18n: the one setting so far is the window's language; `language` = the one in use (the saved
        # choice, else the Windows UI language, else English), `languages` = the picker's list (files present)
        # u161-quality B1 item 4: `preset` = the saved Quality chip ('' = Auto)
        try:
            chosen = i18n.saved()
            return js.ok(settings={'language': chosen, 'preset': saved_preset(), 'match_display': saved_match_display()},
                         language=i18n.resolve(chosen),
                         languages=i18n.languages())
        except Exception:  # noqa: BLE001 - the window then stays in English
            return js.ok(settings={'language': '', 'preset': '', 'match_display': MATCH_DEFAULT}, language=i18n.SOURCE,
                         languages=[])

    def set_settings(self, values):
        # B1 item 4: the Quality chip, only while no session runs (the chips are locked then: review 28 A3)
        if isinstance(values, dict) and values and set(values) == {'preset'}:
            if self._session.busy():
                return js.fail('busy', i18n.tr('py.home.settings_busy', 'Settings cannot change while a session runs. Press Stop first.'))
            preset = values.get('preset')
            if preset is None:
                preset = ''
            if preset not in ('',) + PRESETS:
                return js.fail('invalid', i18n.tr('py.home.preset_unknown', 'This quality choice is not in this version.'))
            try:
                save_preset(preset)
            except Exception as e:  # noqa: BLE001 - an answer, never an exception out of the API
                return js.fail('not_saved', i18n.tr('py.home.preset_not_saved', 'The quality choice could not be saved: {error}', error=e))
            return self.get_settings()
        # u162-res: the Quality screen's toggle, only while no session runs
        if isinstance(values, dict) and values and set(values) == {'match_display'}:
            if self._session.busy():
                return js.fail('busy', i18n.tr('py.home.settings_busy', 'Settings cannot change while a session runs. Press Stop first.'))
            if not isinstance(values.get('match_display'), bool):
                return js.fail('invalid', i18n.tr('py.home.match_invalid', 'This choice is not in this version.'))
            try:
                save_match_display(values['match_display'])
            except Exception as e:  # noqa: BLE001 - an answer, never an exception out of the API
                return js.fail('not_saved', i18n.tr('py.home.match_not_saved', 'The choice could not be saved: {error}', error=e))
            return self.get_settings()
        # u161-quality B2: the manual settings ({'manual': {'receiver': {...}, 'bridge': {...}}}; {'manual': None} =
        # Back to defaults), checked here before anything is written; only while no session runs
        if isinstance(values, dict) and values and set(values) == {'manual'}:
            if self._session.busy():
                return js.fail('busy', i18n.tr('py.home.settings_busy', 'Settings cannot change while a session runs. Press Stop first.'))
            try:
                clean = None if values['manual'] is None else validate_manual(values['manual'], pc_encoders)
            except ValueError as e:
                return js.fail('invalid', str(e))          # only a refused value is 'invalid'
            except Exception as e:  # noqa: BLE001
                return js.fail('not_saved', i18n.tr('py.home.manual_not_saved', 'The manual settings could not be saved: {error}', error=e))
            try:
                if values['manual'] is None:
                    reset_manual()
                else:
                    save_manual(clean)
            except Exception as e:  # noqa: BLE001 - an answer, never an exception out of the API
                return js.fail('not_saved', i18n.tr('py.home.manual_not_saved', 'The manual settings could not be saved: {error}', error=e))
            try:
                return js.ok(manual=manual_state())
            except Exception as e:  # noqa: BLE001
                return js.fail('not_saved', i18n.tr('py.home.manual_not_saved', 'The manual settings could not be saved: {error}', error=e))
        # u161-i18n: the language is only words, so it may change during a stream (the lock below is for the picture)
        if isinstance(values, dict) and values and set(values) == {'language'}:
            code = values.get('language')
            if not (code == '' or (isinstance(code, str) and code in i18n.codes())):
                return js.fail('invalid', i18n.tr('py.home.lang_unknown', 'This language is not in this version.'))
            try:
                i18n.save(code)
            except Exception as e:  # noqa: BLE001 - any save problem is an answer, never an exception out of the API
                return js.fail('not_saved', i18n.tr('py.home.lang_not_saved', 'The language could not be saved: {error}', error=e))
            return self.get_settings()
        if self._session.busy():   # review 28 A3: a setting the window shows locked is refused here too
            return js.fail('busy', i18n.tr('py.home.settings_busy', 'Settings cannot change while a session runs. Press Stop first.'))
        return js.fail('not_ready', i18n.tr('py.home.not_ready', NOT_READY))

    def quality_plan(self, preset):
        """B1 item 1 (gui/jsapi.HomeApi.quality_plan): every chip's numbers on this PC, data only. Reads no goggles
        (the path comes from the DeviceWatch's last listing, no new one); autotune.analyse() reads this PC's graphics
        cards and monitors on every call (n2)."""
        if preset is None:
            preset = ''
        if preset not in ('',) + PRESETS:
            return js.fail('invalid', i18n.tr('py.home.preset_unknown', 'This quality choice is not in this version.'))
        watch = self._devices() if callable(self._devices) else self._devices
        seen = getattr(watch, 'seen', None) or {}
        try:
            manual = manual_state()
        except Exception:  # noqa: BLE001 - unreadable file: nothing set by hand (the sender reads it the same way)
            manual = {'values': {'receiver': {}, 'bridge': {}}, 'on': False}
        path = 'bridge' if seen.get('path') == 'bridge' else 'receiver'
        # r2-m2: named False = the bridge device has no USB name, so no chip / manual flag reaches it
        out = {'chosen': preset, 'path': path, 'named': bool(seen.get('bus_name')) if path == 'bridge' else None,
               'bridge': bridge_plan(manual['values']['bridge']), 'receiver': None, 'auto': None, 'step': None,
               'screen': None, 'problem': ''}
        encoders = None
        try:
            plan = dict(receiver_plan(self._base))
            encoders = plan.pop('encoders', None)
            out.update(plan)
        except Exception as e:  # noqa: BLE001 - an answer, never an exception out of the API
            out['problem'] = i18n.tr('py.home.plan_failed', 'The settings of this PC could not be read: {error}', error=e)
        out['manual'] = dict(manual, ranges=manual_ranges(encoders))     # B2: stored values, on, what is offered
        return js.ok(**out)

    def about(self):
        try:
            import notices
            import shramko_goggles_link as sl
            text = sl.notice(notices.ABOUT) if hasattr(sl, 'notice') else notices.ABOUT
        except Exception:  # noqa: BLE001
            text = ''
        return js.ok(version=self._version, text=text or '', contributors=[], links={})

    def uninstall(self):
        return self._session.run_session('uninstall', ['--uninstall'])

    def restore_usb(self):
        return self._session.run_session('restore_usb', ['--restore-usb'])

    def open_logs(self):
        try:
            import feedback
            folder = str(feedback.base_dir())
            if os.name == 'nt':
                os.startfile(folder)  # noqa: S606 - Explorer on the program's own folder
            else:
                subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', folder])
            return js.ok(path=folder)
        except Exception as e:  # noqa: BLE001
            return js.fail('failed', i18n.tr('py.home.log_folder_failed', 'The log folder could not be opened: {error}', error=e))
