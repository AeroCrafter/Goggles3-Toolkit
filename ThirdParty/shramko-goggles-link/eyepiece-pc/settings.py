"""settings.json, schema 1 (T2 contract 9): the window's choices and the autotune cache in one file.

Where: Windows `%APPDATA%\\ShramkoGogglesLink\\settings.json`, macOS
`~/Library/Application Support/ShramkoGogglesLink/settings.json`, Linux `~/.config/shramko-goggles-link/settings.json`.

Shape (every key optional when read; missing ones take the defaults):

    {"schema": 1,
     "options": {"preset": "fps", "monitor": "1", "fps": null, "mbit": null, "vbv_frames": null,
                 "keyframe_s": null, "encoder": null, "capture": null},
     "tuning_cache": {"<cache key>": {"measurements": {...}, "mbit": 30}}}

Rules: written atomically (temp file in the same folder, flush + fsync, `os.replace`); a missing file is the
defaults without a word; an unreadable, corrupt or other-schema file is the defaults plus ONE log line and is
never raised; values of the wrong type are dropped one by one (a stale `preset` does not cost the cache);
command-line options beat the file (`merge_options`). No network, no device, no admin: plain file I/O.
"""
import json
import math
import os
import sys
import tempfile
from pathlib import Path

SCHEMA = 1
FILE_NAME = 'settings.json'
OLD_CACHE_NAME = 'tuning-cache.json'      # t2-b stage 4 wrote the cache here; read once, then settings.json
PRESETS = ('latency', 'fps', 'quality')
OPTION_KEYS = ('preset', 'monitor', 'fps', 'mbit', 'vbv_frames', 'keyframe_s', 'encoder', 'capture')
_NUMBERS = {'fps': int, 'mbit': float, 'vbv_frames': int, 'keyframe_s': int}


def settings_dir():
    if sys.platform == 'win32':
        return Path(os.environ.get('APPDATA') or Path.home()) / 'ShramkoGogglesLink'
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'ShramkoGogglesLink'
    return Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'shramko-goggles-link'


def settings_path():
    return settings_dir() / FILE_NAME


def defaults():
    return {'schema': SCHEMA, 'options': {k: None for k in OPTION_KEYS}, 'tuning_cache': {}}


def _clean_option(key, value):
    """The value if it has the right type for `key`, else None."""
    if value is None:
        return None
    if key == 'preset':
        return value if value in PRESETS else None
    if key in _NUMBERS:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0 or (isinstance(value, float) and not math.isfinite(value)):
            return None
        return _NUMBERS[key](value)
    if key == 'monitor' and isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return value if isinstance(value, str) and value else None


def _old_cache(path):
    """Entries of the stage 4 `tuning-cache.json` beside `path` (empty when absent or unreadable)."""
    try:
        with open(Path(path).with_name(OLD_CACHE_NAME), encoding='utf-8') as f:
            data = json.load(f)
        entries = data.get('entries') if isinstance(data, dict) and data.get('schema') == SCHEMA else None
        return dict(entries) if isinstance(entries, dict) else {}
    except (OSError, ValueError):
        return {}


def load(path=None, log=None):
    """The settings as a dict of the schema-1 shape. Never raises."""
    p = Path(path) if path else settings_path()
    out = defaults()
    try:
        with open(p, encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        out['tuning_cache'] = _old_cache(p)
        return out
    except (OSError, ValueError) as e:
        if log:
            log(f'settings: {p.name} could not be read ({type(e).__name__}); using the defaults')
        return out
    if not isinstance(data, dict) or data.get('schema') != SCHEMA:
        if log:
            schema = data.get('schema') if isinstance(data, dict) else type(data).__name__
            log(f'settings: {p.name} has schema {schema!r}, this version reads {SCHEMA}; using the defaults')
        return out
    opts = data.get('options') if isinstance(data.get('options'), dict) else {}
    for k in OPTION_KEYS:
        out['options'][k] = _clean_option(k, opts.get(k))
    cache = data.get('tuning_cache')
    out['tuning_cache'] = dict(cache) if isinstance(cache, dict) else {}
    window = data.get('window')                 # the window's own choices (gui/i18n: {'language': code}), kept as is
    if isinstance(window, dict):
        out['window'] = {str(k): v for k, v in window.items() if isinstance(v, (str, int, float, bool))}
    return out


def save(data, path=None):
    """Atomic write of `data` (schema forced to 1). Returns True, or False instead of raising."""
    p = Path(path) if path else settings_path()
    body = dict(data)
    body['schema'] = SCHEMA
    tmp = None
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=p.name + '.', suffix='.tmp', dir=str(p.parent))
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(body, f, indent=1, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        return True
    except (OSError, TypeError, ValueError):
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return False


def update(change, path=None, log=None):
    """load -> change(data) in place -> save; returns what `save` returned."""
    data = load(path, log)
    change(data)
    return save(data, path)


def merge_options(file_options, cli):
    """Option values with the command line first: a key the command line sets (not None) wins; the file fills
    the rest. `cli` is a dict or an object with attributes of the same names."""
    get = cli.get if isinstance(cli, dict) else (lambda k, d=None: getattr(cli, k, d))
    out = {}
    for k in OPTION_KEYS:
        v = get(k, None)
        out[k] = v if v is not None else (file_options or {}).get(k)
    return out
