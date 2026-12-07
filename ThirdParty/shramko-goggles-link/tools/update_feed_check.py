"""Check a latest.json before it is committed to the feed.

    python tools/update_feed_check.py <file> [--published <url or file>]

Prints one line: "OK ..." and exit 0, or "REFUSED <field>: <reason>" and exit 1. It never changes anything.
With --published the file's `serial` must be above the published one and `latest` must not be lower.
Text rules are the client's own (orchestrator/update_notice.py), so what passes here passes in the program.
"""
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'orchestrator'))
import update_notice as un  # noqa: E402

MAX_PUBLISHED_BYTES = 4096
PUBLISH_LIMIT = 2048


def _bad(field, reason):
    return 'REFUSED %s: %s' % (field, reason)


def _published(src):
    """(serial, latest) of the feed already published; src is a URL or a file path."""
    if src.startswith('https://'):
        req = urllib.request.Request(src, headers={'User-Agent': un.USER_AGENT})
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - https only, checked above
            raw = r.read(MAX_PUBLISHED_BYTES + 1)
    else:
        with open(src, 'rb') as f:
            raw = f.read(MAX_PUBLISHED_BYTES + 1)
    obj = json.loads(raw.decode('utf-8'))
    return obj['serial'], obj['latest']


def check(raw, published=None):
    """Returns '' when the feed is fine, else one line naming the field."""
    if len(raw) >= PUBLISH_LIMIT:
        return _bad('file', 'size %d bytes, must be under %d' % (len(raw), PUBLISH_LIMIT))
    try:
        obj = json.loads(raw.decode('utf-8'))
    except Exception:  # noqa: BLE001 - bad UTF-8, bad JSON, deep nesting
        return _bad('file', 'not UTF-8 JSON')
    if not isinstance(obj, dict):
        return _bad('file', 'top level is not an object')
    if type(obj.get('schema')) is not int or obj['schema'] != 1:
        return _bad('schema', 'must be 1')
    if un.version_tuple(obj.get('latest')) is None:
        return _bad('latest', 'must look like 1.2.3')
    if type(obj.get('serial')) is not int or obj['serial'] < 1:
        return _bad('serial', 'must be a whole number from 1')
    if published is not None:
        pser, plat = published
        if obj['serial'] <= pser:
            return _bad('serial', '%d is not above the published %d' % (obj['serial'], pser))
        if un.version_tuple(plat) is not None and un.version_tuple(obj['latest']) < un.version_tuple(plat):
            return _bad('latest', '%s is below the published %s' % (obj['latest'], plat))
    r = obj.get('rollout_percent')
    if type(r) is not int or not 0 <= r <= 100:
        return _bad('rollout_percent', 'must be a whole number 0-100')
    if type(obj.get('safety', False)) is not bool:
        return _bad('safety', 'must be true or false')
    if 'date' in obj and un._clean_text(obj['date'], 20) is None:
        return _bad('date', 'not a plain short text')
    fixed = obj.get('fixed')
    if not isinstance(fixed, list) or not 1 <= len(fixed) <= un.MAX_FIXED_LINES:
        return _bad('fixed', 'must be a list of 1 to %d lines' % un.MAX_FIXED_LINES)
    for i, line in enumerate(fixed):
        if un._clean_text(line, un.MAX_LINE_CHARS) is None:
            return _bad('fixed[%d]' % i, 'empty, too long (over %d), or has a link, an escape or a '
                        'control character' % un.MAX_LINE_CHARS)
    h = obj.get('help')
    if h is not None:
        if not isinstance(h, dict):
            return _bad('help', 'must be an object')
        if un._clean_text(h.get('text'), un.MAX_HELP_TEXT_CHARS) is None:
            return _bad('help.text', 'empty, too long, or has a link, an escape or a control character')
        if un._clean_help_url(h.get('url')) is None:
            return _bad('help.url', 'must start with one of %s (with the slash)' % ', '.join(un.HELP_URL_PREFIXES))
        if un._clean_help(h) is None:
            return _bad('help', 'id, models, os or below is not valid')
    if un.validate_feed(obj) is None:      # catch-all: the client's own verdict
        return _bad('file', 'the client would refuse it')
    return ''


def main(argv):
    args = list(argv)
    published = None
    if '--published' in args:
        i = args.index('--published')
        if i + 1 >= len(args):
            print(_bad('--published', 'needs a URL or a file'))
            return 2
        try:
            published = _published(args[i + 1])
        except Exception as exc:  # noqa: BLE001
            print(_bad('--published', 'cannot read the published feed (%s)' % type(exc).__name__))
            return 2
        del args[i:i + 2]
    if len(args) != 1:
        print('usage: update_feed_check.py <file> [--published <url or file>]')
        return 2
    try:
        with open(args[0], 'rb') as f:
            raw = f.read(1 << 20)
    except OSError as exc:
        print(_bad('file', 'cannot read (%s)' % type(exc).__name__))
        return 2
    msg = check(raw, published)
    if msg:
        print(msg)
        return 1
    print('OK %s serial %d latest %s' % (args[0], json.loads(raw)['serial'], json.loads(raw)['latest']))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
