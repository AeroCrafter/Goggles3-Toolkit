"""The window's words for what the launcher says (lane u161-ux S2, train 1.6.1).

Item 2 (owner): the window never tells people to run command-line keys ("Run with ...", `--...`). The launcher keeps
its console texts (the console and the run log need them; README's developer section lists the keys); every event to
the page goes through `window_payload()` in `gui/host.Bus.emit`, which rewrites the known texts into window words and
drops any other sentence that still names a key.

Item 10 (lead 27): the bridge (lane u161-f1) refuses a device whose identity answer says Goggles 2 without the risk-box
consent, with the code `goggles2_needs_consent`. Any status / session_end that carries that code (as `code`, or in its
text, or the refusal sentence itself) leaves here with `code: CONSENT_CODE` and CONSENT_TEXT; the Goggles screen then
shows the risk box for that device (gui/goggles.py remembers it) and its Start adds `--goggles2-consent`.

Item 4: the words the window shows before Start and at the moment the program sees a wrong state. The two "at the
moment" hints need gui/stream.py (lane u161-f1) to map the launcher's log lines AT_THE_MOMENT to a step with the hint.
"""
import re

from gui import i18n

KEY = re.compile(r'(?<![\w-])--[a-z][a-z0-9-]*(?:=\S+)?')
GENERIC = 'The program stopped here. The run log has the details: Report a problem attaches it.'
RULES = (
    (re.compile(r'choose one with --goggles <name>'), 'choose them on the Goggles screen'),
    (re.compile(r'\s*\(no --goggles given\)'), ''),
    (re.compile(r'--experimental-bridge is not available in this build\.'),
     'The Goggles 2 / Integra path is not available in this build.'),
    (re.compile(r"--play360 ('[^']*'|\"[^\"]*\"|\S+) is not a file"), r'The video \1 is not a file'),
    (re.compile(r'Unknown --monitor (\S+): nothing was started \(see --list-monitors\)\.'),
     r'Unknown monitor \1: nothing was started.'),
    (re.compile(r'\s*\([^()]*--[a-z][^()]*\)'), ''),          # a bracket that names a key goes
)
TEXT_KEYS = ('text', 'hint', 'step', 'before')
TEXT_EVENTS = ('status', 'session_end', 'report_offer')

CONSENT_CODE = 'goggles2_needs_consent'
CONSENT_TEXT = ('These goggles answered as DJI Goggles 2 (experimental). Read the risk box and confirm to '
                'continue.')
# the refusal sentence of u161-f1's spec ("... open the Goggles screen and confirm the risk box first.")
CONSENT_SENTENCE = re.compile(r'(?i)DJI Goggles 2 \(experimental\):? open the Goggles screen and confirm the risk box')
# review 28 M1/A2: a Goggles 2 (by its USB name, or one that answered as a Goggles 2) starts only behind the Goggles
# screen's risk box; every other Start (the bar, Home, the Simulator tab) says so and starts nothing
BOX_START_TEXT = ('DJI Goggles 2 start only on the Goggles screen: read the risk box there, tick it and press '
                  '"Start Goggles 2". Nothing was started.')

# item 4: before Start, per detected model (diag-a.md section 9, "Minimal steps that really matter")
BEFORE_START_G3 = 'Before Start: switch the goggles on (screen lit) and connect the cable.'
BEFORE_START_BRIDGE = ('Before Start: switch the goggles on, connect a data cable (DJI Assistant 2 installed for its '
                       'USB driver, and closed), then on the goggles open More > DJI Virtual Flight.')
SWITCH_ON_HINT = 'Switch the goggles on (screen lit). The program goes on by itself once they answer.'
BRIDGE_PICTURE_HINT = 'If the goggles still show the Virtual Flight screen, press Stop and Start again.'
# for u161-f1 (gui/stream.py): launcher / bridge log lines -> the window's hint at that moment
AT_THE_MOMENT = (
    ('The goggles are connected but not answering yet', SWITCH_ON_HINT),      # Goggles 3, shramko_goggles_link.py
    ('Control handshake timed out', SWITCH_ON_HINT),                         # Integra / Goggles 2, bridge engine
)

# the fixed sentences above that reach the page, each with its key in gui/ui/i18n/en.json (test (b) checks them)
_KNOWN = {GENERIC: 'py.texts.generic', CONSENT_TEXT: 'py.texts.consent', BOX_START_TEXT: 'py.texts.box_start',
          BEFORE_START_G3: 'py.texts.before_g3', BEFORE_START_BRIDGE: 'py.texts.before_bridge',
          SWITCH_ON_HINT: 'py.texts.switch_on', BRIDGE_PICTURE_HINT: 'py.texts.bridge_picture'}


def localize(text):
    """A fixed window sentence of this file in the window's language; any other text comes back unchanged (launcher
    log lines and report payloads stay English). Called where the sentence leaves for the page."""
    key = _KNOWN.get(text) if isinstance(text, str) else None
    return i18n.tr(key, text) if key else text


def window_text(text):
    """`text` without command-line keys: the known launcher texts in window words, any other sentence that names a
    key dropped (GENERIC when nothing is left). Text without `--` comes back unchanged."""
    if not isinstance(text, str) or '--' not in text:
        return text
    out = []
    for line in text.split('\n'):
        t = line
        for rx, rep in RULES:
            t = rx.sub(rep, t)
        if KEY.search(t):
            lead, kept = t[:len(t) - len(t.lstrip())], []
            for s in re.split(r'(?<=[.!?:])\s+', t.strip()):
                if not KEY.search(s):
                    kept.append(s)
                elif kept and kept[-1].endswith(':'):
                    # review 28 m5: no bare colon left: a one-word head ("Hint:") goes with its sentence, a longer
                    # one ends with a full stop ("Could not start.")
                    head = kept.pop()
                    if len(head.split()) > 1:
                        kept.append(head[:-1].rstrip() + '.')
            t = lead + ' '.join(kept) if kept else ''
        if t.strip() or not line.strip():
            out.append(t.rstrip())
    t = '\n'.join(out).strip()
    return t or GENERIC


def needs_consent(payload):
    """True when a status / session_end payload is the bridge's Goggles 2 consent refusal."""
    if not isinstance(payload, dict):
        return False
    if payload.get('code') == CONSENT_CODE:
        return True
    text = payload.get('text')
    return isinstance(text, str) and (CONSENT_CODE in text or bool(CONSENT_SENTENCE.search(text)))


def window_payload(name, payload):
    """The payload the page gets: texts without keys; the consent refusal with its code and the window's sentence.
    Never raises; other events and non-dict payloads come back as they are."""
    try:
        if name not in TEXT_EVENTS or not isinstance(payload, dict):
            return payload
        out = dict(payload)
        for k in TEXT_KEYS + ('text_en',):
            if isinstance(out.get(k), str):
                out[k] = window_text(out[k])
        if name in ('status', 'session_end') and needs_consent(payload):
            out['code'] = CONSENT_CODE
            out['text'] = CONSENT_TEXT
            out['text_en'] = CONSENT_TEXT
        if isinstance(out.get('text'), str):
            out.setdefault('text_en', out['text'])       # the English for the report prefill (review 28 R1-7)
        for k in TEXT_KEYS:
            if isinstance(out.get(k), str):
                out[k] = localize(out[k])
        if out.get('text_en') == out.get('text'):
            out.pop('text_en', None)                      # nothing differs: English payloads stay as they were
        return out
    except Exception:  # noqa: BLE001 - a text rule never stops an event
        return payload
