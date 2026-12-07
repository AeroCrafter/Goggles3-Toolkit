"""Links from the window to our own sites carry UTM tags, per button (lane gui-andrey, lead 26, 04.12).

The owner (04.12): every link to the simulator and to our pages must show in Google Analytics which button of this
program was pressed. GA4 runs on gsfpv.flyreelstudio.eu (and the drony-bydgoszcz site), so only these hosts get

    utm_source=shramko_goggles_link&utm_medium=app&utm_campaign=<area>&utm_content=<button>&utm_term=v<version>

Every other host (GitHub, review sites) is returned unchanged: there is no analytics there. The existing query is kept
byte for byte (only earlier utm_* parts are replaced), the fragment stays last. One place for the whole window: the
Simulator tab (gui/sim.py), the Community tab (gui/community.py) and the update banner (gui/update.py) call `tag`.
Not used for the console launcher's printed addresses, the report POST (orchestrator/feedback.py) or the DeoVR count
GET (gui/goggles.py): those are not page visits from a button.
"""
import re
import urllib.parse

TAGGED_HOSTS = ('gsfpv.flyreelstudio.eu', 'drony-bydgoszcz.flyreelstudio.eu')
SOURCE = 'shramko_goggles_link'
MEDIUM = 'app'
UTM_KEYS = ('utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term')
_WORD = re.compile(r'[^a-z0-9_.-]+')


def program_version():
    """The program's __version__ (the same source as About and the update check), or '' when it cannot be read."""
    try:
        import shramko_goggles_link as sl
        return str(sl.__version__)
    except Exception:  # noqa: BLE001
        return ''


def _word(value, default):
    w = _WORD.sub('_', str(value or '').strip().lower()).strip('_')
    return w[:40] or default


def tagged_host(url):
    """True when `url` is an https address on one of TAGGED_HOSTS (exact host, no user, no port)."""
    try:
        p = urllib.parse.urlsplit(url)
        port = p.port
    except (ValueError, TypeError, AttributeError):
        return False
    host = (p.hostname or '').lower()
    return p.scheme == 'https' and port is None and p.netloc.lower() == host and host in TAGGED_HOSTS


def tag(url, campaign, content, version=None):
    """`url` with the five UTM parameters when its host is one of TAGGED_HOSTS, else `url` unchanged."""
    if not isinstance(url, str) or not tagged_host(url):
        return url
    p = urllib.parse.urlsplit(url)
    version = program_version() if version is None else version
    keep = [part for part in p.query.split('&')
            if part and part.split('=', 1)[0].lower() not in UTM_KEYS]
    utm = {'utm_source': SOURCE, 'utm_medium': MEDIUM, 'utm_campaign': _word(campaign, 'app'),
           'utm_content': _word(content, 'button'), 'utm_term': 'v' + _word(version, 'unknown')}
    query = '&'.join(keep + ['%s=%s' % (k, urllib.parse.quote(utm[k], safe='')) for k in UTM_KEYS])
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path or '/', query, p.fragment))
