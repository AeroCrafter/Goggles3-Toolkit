"""The window's languages (lane u161-i18n, train 1.6.1).

The tables live in gui/ui/i18n/<code>.json, next to the pages that use them: the window's own server serves them and the
build's `gui/ui` block bundles them, so a new language is one JSON file and no code (docs/i18n/TRANSLATE-THE-WINDOW.md).
Each table is one flat object {key: text}; `language.name` is the language's name in itself ("Polski"). English
(en.json) is the source: every key the window uses is there; another table may lack keys (the window shows English for
those), never adds keys, and keeps every `{placeholder}` of the English text.

Which language: the choice saved in the program's settings (SETTINGS_FILE, key 'language'), else the Windows UI
language (GetUserDefaultUILanguage, read once), else English. Nothing here touches USB, adb or the goggles.
"""
import json
import locale
import re
import threading
from pathlib import Path

LANG_DIR = Path(__file__).resolve().parent.parent / 'ui' / 'i18n'
SOURCE = 'en'
CODE = re.compile(r'^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$')
PLACEHOLDER = re.compile(r'\{(\w+)\}')
NAME_KEY = 'language.name'
SETTINGS_FILE = 'settings.json'          # = gui/jsapi.SETTINGS_FILE, in feedback.base_dir()
# Windows names a few languages by region; the window's files by script (zh-Hans) or by the language alone
ALIASES = {'zh-CN': 'zh-Hans', 'zh-SG': 'zh-Hans', 'zh-TW': 'zh-Hant', 'zh-HK': 'zh-Hant', 'zh-MO': 'zh-Hant',
           'nb-NO': 'no', 'nn-NO': 'no'}

_lock = threading.Lock()
_system = None


def codes(lang_dir=None):
    """The language codes of the files present, sorted, English first."""
    d = Path(lang_dir or LANG_DIR)
    found = sorted(p.stem for p in d.glob('*.json') if CODE.match(p.stem)) if d.is_dir() else []
    return sorted(found, key=lambda c: (c != SOURCE, c.lower()))


def table(code, lang_dir=None):
    """The {key: text} of one language; {} for a missing or broken file (the window then shows English)."""
    if not isinstance(code, str) or not CODE.match(code):
        return {}
    try:
        data = json.loads((Path(lang_dir or LANG_DIR) / (code + '.json')).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(data, dict) else {}


def languages(lang_dir=None):
    """[{'code', 'name'}] for the picker: one entry per file present, the name in its own language."""
    return [{'code': c, 'name': table(c, lang_dir).get(NAME_KEY) or c} for c in codes(lang_dir)]


def match(tag, available):
    """The available code for a Windows / BCP 47 tag ('pl_PL', 'pt-BR', 'zh-TW'), or None."""
    if not isinstance(tag, str) or not tag:
        return None
    t = tag.replace('_', '-').split('.')[0]
    parts = t.split('-')
    region = parts[0].lower() + ('-' + parts[1].upper() if len(parts) > 1 else '')
    low = {c.lower(): c for c in available}
    for cand in (t, region, ALIASES.get(region, ''), parts[0].lower()):
        if cand and cand.lower() in low:
            return low[cand.lower()]
    return None


def windows_ui_language():
    """The Windows UI language as 'pl_PL' ('' when unknown or not Windows), read once per process."""
    global _system
    with _lock:
        if _system is None:
            _system = ''
            try:
                import ctypes
                lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
                _system = locale.windows_locale.get(int(lid), '')
            except Exception:  # noqa: BLE001 - no Windows API: English
                _system = ''
        return _system


def resolve(chosen, system=None, lang_dir=None):
    """The language the window uses: `chosen` if its file is present, else the Windows UI language, else English."""
    available = codes(lang_dir)
    if isinstance(chosen, str) and chosen in available:
        return chosen
    sys_tag = windows_ui_language() if system is None else system
    return match(sys_tag, available) or SOURCE


def _settings():
    """eyepiece-pc/settings.py, the program's one settings file (schema 1): imported the way the launcher and the
    build provide it (top-level module; `shramko_goggles_link` puts the folder on sys.path)."""
    try:
        import settings
    except ImportError:
        import shramko_goggles_link  # noqa: F401 - puts eyepiece-pc/ on sys.path
        import settings
    return settings


def settings_path(base=None):
    """The settings file: the program's (settings.json in %APPDATA%/ShramkoGogglesLink on Windows), or `base`/settings.json."""
    if base is not None:
        return Path(base) / SETTINGS_FILE
    return _settings().settings_path()


def read_settings(base=None):
    """The window's block of the settings file ({} when missing or broken)."""
    try:
        window = _settings().load(settings_path(base)).get('window')
    except Exception:  # noqa: BLE001 - never stops a message: English
        return {}
    return window if isinstance(window, dict) else {}


def saved(base=None):
    v = read_settings(base).get('language')
    return v if isinstance(v, str) and CODE.match(v) else ''


def save(code, base=None):
    """Store the window's language ('' = follow Windows) in the settings file's `window` block; other keys stay."""
    if code and not (isinstance(code, str) and CODE.match(code)):
        raise ValueError('unknown language %r' % (code,))
    st = _settings()

    def change(data):
        data['window'] = dict(data.get('window') or {}, language=code or '')
    if not st.update(change, settings_path(base)):
        raise OSError('the settings file could not be written')
    return read_settings(base)


def fits(text, english):
    """True when a translated value has exactly the placeholders of its English text (review 28 R1-3): a value that
    lost `{url}` would drop the address, an extra `{x}` would show braces; such a value is not used."""
    return set(PLACEHOLDER.findall(text)) == set(PLACEHOLDER.findall(english))


def t(key, lang=None, lang_dir=None, **values):
    """The text of `key` in `lang` (English for a key that language lacks or whose placeholders differ from the
    English), placeholders filled; '' for an unknown key (never the key itself)."""
    english = table(SOURCE, lang_dir).get(key, '')
    text = table(lang, lang_dir).get(key) if lang and lang != SOURCE else None
    if not text or not fits(text, english):
        text = english
    return PLACEHOLDER.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)


def current():
    """The language the window is in now: the saved choice, else Windows, else English."""
    try:
        return resolve(saved())
    except Exception:  # noqa: BLE001 - a settings problem never stops a message: English
        return SOURCE


def tr(key, english, lang=None, lang_dir=None, **values):
    """A message the Python side sends to the window. `english` is the source text kept in the code (word for word, the
    same as en.json's `key`; tests/test_gui_i18n.py checks it); another language's table may replace it. Placeholders
    are `{name}`; the values come as already formatted text."""
    lang = lang or current()
    text = table(lang, lang_dir).get(key) if lang != SOURCE else None
    if not text or not fits(text, english):
        text = english                  # R1-3: a value without the English placeholders is never shown
    return PLACEHOLDER.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)
