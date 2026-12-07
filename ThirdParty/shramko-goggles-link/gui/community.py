"""Community tab (train GUI, lane D): the author, the honor board, everyone who helped, how to join.

Read-only. The one network read is `community.json` from the `update-feed` branch (jsapi.COMMUNITY_FEED_URLS: the
published file, then the jsDelivr mirror): GET only, 3 s timeout each, at most 256 KB, redirects only to https. The
data is schema-validated (`validate`: unknown fields dropped, strings capped, URLs only https to github.com or a
review host the program knows), cached in the app's data folder; on any failure the cache, else the snapshot bundled
in the build (`gui/ui/community/snapshot.json`, written by tools/community/build_feed.py). The fetch runs in a worker
thread with a capped wait, so the call (and the window) never hangs on the network. Nothing here touches the goggles.
Schema and decisions: docs/wip/train-gui/lane-d.md.
"""
import datetime
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from gui import jsapi as js
from gui.i18n import tr
from gui import links as utm

TIMEOUT_S = 3.0                       # per source
MAX_BYTES = 256 * 1024
WAIT_CAP_S = 2 * TIMEOUT_S + 1.5      # both sources dead: the call returns within this (DNS is not under `timeout`)
TTL_S = 1800                          # a downloaded board is reused for this long in one process
CACHE_NAME = 'community.json'
SNAPSHOT = Path(__file__).resolve().parent / 'ui' / 'community' / 'snapshot.json'
REPO = 'https://github.com/AndriiShramko/shramko-goggles-link'
AUTHOR = {'name': 'Andrii Shramko', 'login': 'AndriiShramko', 'url': 'https://github.com/AndriiShramko',
          'about': 'Author of Shramko Goggles Link and ShramkoGSFPV'}
LINKS = {                             # fixed GitHub links of the Join block and the author card
    'author': AUTHOR['url'],
    'contributing': REPO + '/blob/main/CONTRIBUTING.md',
    'good_first': REPO + '/issues?q=is%3Aopen+label%3A%22good+first+issue%22',   # review 28 m6: what the door says
    'discussions': REPO + '/discussions',
    'author_linkedin': 'https://www.linkedin.com/in/andrii-shramko/',
    # u161-ux S2 item 9 (owner 05.12): the doors of the Build it with us panel (checked 05.12: D#18 "Roadmap: what
    # you can take next", D#55 "Start here: help with your AI agent, even if you are not a programmer", category Ideas)
    'roadmap': REPO + '/discussions/18',
    'start_here': REPO + '/discussions/55',
    'ideas': REPO + '/discussions/categories/ideas',
}
BUILD_DOORS = ('contributing', 'good_first', 'roadmap', 'start_here', 'ideas')   # the panel's buttons, in order
PROMPT = ("Help me improve the open-source program Shramko Goggles Link:\n{repo} . I am not a programmer. First read "
          "AGENTS.md (section 'Helping a first-time contributor') and follow it. My program version: {version}. What "
          "I want to fix or add: {problem}. Explain every step in plain words, never touch my goggles, and help me "
          "open a pull request.")
NO_PROBLEM = 'describe it here'
PROBLEM_MAX = 300
# the problem line is the person's own words or a window error: nothing personal leaves in a copied prompt
_SCRUB = ((re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+'), '[e-mail]'),
          (re.compile(r'''(?i)\b[a-z]:[\\/][^\s"'<>|]*'''), '[path]'),
          (re.compile(r'''\\\\[^\s"'<>|]+'''), '[path]'),
          (re.compile(r'''(?<![\w.])/(?:home|Users|root|tmp|var|mnt|media|private|run)/[^\s"'<>|]*'''), '[path]'),
          (re.compile(r'(?i)\bhttps?://\S+'), '[link]'),
          (re.compile(r'\b(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9-]{10,}\b'), '[serial]'))
# u161-ux S2 item 9.4: the Join list always has this item (it opens the Build it with us panel)
AI_JOIN = {'action': 'Fix it with your AI', 'how': 'Saw a bug or have an idea? Fix it with your own AI assistant, '
           'no coding needed: Build it with us shows how.', 'link': '', 'screen': 'build'}
KNOWN_REVIEW_HOSTS = ('dev.to', 'facebook.com', 'flyreelstudio.eu', 'habr.com', 'instagram.com', 'linkedin.com',
                      'medium.com', 'news.ycombinator.com', 'reddit.com', 'tiktok.com', 'vimeo.com', 'x.com',
                      'youtu.be', 'youtube.com')
STEPS = ((10, 'Core'), (3, 'Contributor'), (1, 'Supporter'))     # by the person's own total; never a place
CAPS = {'name': 80, 'what': 160, 'how': 200, 'action': 60, 'about': 160, 'url': 300}
MAX_PEOPLE, MAX_LATEST, MAX_JOIN, MAX_HOSTS, MAX_COUNT = 1000, 20, 12, 50, 100000
BOARD_SIZE = 8                        # people on the honor board of the week
BOARD_ITEMS = 3                       # that week's contributions shown per person, newest first
WEEK_DAYS = 7                         # the board's week: these days ending at the feed's `generated` date
JOIN_SCREENS = ('report', 'build')   # a Join item may point to this tab of the window or the Build it with us panel
CAMPAIGN = 'community'                # utm_campaign of a link to our own sites opened from this tab (gui/links.py)
UNKNOWN_TEXT = 'This link is not offered here.'
NO_BROWSER_TEXT = 'Could not open the browser. Open {url} yourself.'

LOGIN_RE = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})')
DATE_RE = re.compile(r'\d{4}-\d{2}-\d{2}')
_CTRL = re.compile('[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]')


def data_dir(env=None):
    """The app's data folder (= orchestrator/feedback.base_dir): %LOCALAPPDATA%\\ShramkoGogglesLink."""
    env = os.environ if env is None else env
    return Path(env.get('LOCALAPPDATA') or Path.home()) / 'ShramkoGogglesLink'


# ---- validation -------------------------------------------------------------------------------------------------

def clean_text(v, cap):
    if not isinstance(v, str):
        return ''
    s = ' '.join(_CTRL.sub(' ', v).split())
    return s if len(s) <= cap else s[:cap - 1].rstrip() + '…'


def clean_date(v):
    if not isinstance(v, str) or not DATE_RE.fullmatch(v):
        return ''
    try:
        datetime.date.fromisoformat(v)
    except ValueError:
        return ''
    return v


def clean_login(v):
    return v if isinstance(v, str) and LOGIN_RE.fullmatch(v) else ''


def clean_count(v):
    if isinstance(v, bool) or not isinstance(v, int):
        return 0
    return max(0, min(MAX_COUNT, v))


def clean_url(v, hosts=()):
    """`v` if it is an https URL to github.com or to one of `hosts` (or a subdomain), with no user, port or odd
    characters; else ''."""
    if not isinstance(v, str) or not v or len(v) > CAPS['url'] or _CTRL.search(v) or '\\' in v \
            or any(c.isspace() for c in v):
        return ''
    try:
        p = urllib.parse.urlsplit(v)
        port = p.port
    except ValueError:
        return ''
    host = p.hostname or ''
    if p.scheme != 'https' or port is not None or p.netloc.lower() != host:
        return ''
    if host == 'github.com' or any(host == h or host.endswith('.' + h) for h in hosts):
        return v
    return ''


def validate(data):
    """The cleaned schema-1 data, or None when it is not schema-1 community data at all (then the next source)."""
    if not isinstance(data, dict) or data.get('schema') != 1 or not isinstance(data.get('people'), list):
        return None
    hosts = set()
    if isinstance(data.get('review_hosts'), list):
        for h in data['review_hosts'][:MAX_HOSTS]:
            if isinstance(h, str) and h.lower() in KNOWN_REVIEW_HOSTS:
                hosts.add(h.lower())
    hosts = sorted(hosts)
    a = data.get('author') if isinstance(data.get('author'), dict) else {}
    author = {'name': clean_text(a.get('name'), CAPS['name']) or AUTHOR['name'],
              'login': clean_login(a.get('login')) or AUTHOR['login'],
              'url': clean_url(a.get('url')) or AUTHOR['url'],
              'about': clean_text(a.get('about'), CAPS['about']) or AUTHOR['about']}
    people = []
    for p in data['people'][:MAX_PEOPLE]:
        if not isinstance(p, dict):
            continue
        login, name = clean_login(p.get('login')), clean_text(p.get('name'), CAPS['name'])
        if not (login or name):
            continue
        kinds_in = p.get('kinds') if isinstance(p.get('kinds'), dict) else {}
        latest = []
        for e in (p.get('latest') if isinstance(p.get('latest'), list) else [])[:MAX_LATEST]:
            if not isinstance(e, dict) or not isinstance(e.get('kind'), str) or e['kind'] not in js.COMMUNITY_KINDS:
                continue
            date, what = clean_date(e.get('date')), clean_text(e.get('what'), CAPS['what'])
            if date and what:
                latest.append({'date': date, 'kind': e['kind'], 'what': what, 'link': clean_url(e.get('link'), hosts)})
        people.append({'login': login, 'name': name or login,
                       'url': clean_url(p.get('url'), hosts) or ('https://github.com/' + login if login else ''),
                       'kinds': {k: clean_count(kinds_in.get(k)) for k in js.COMMUNITY_KINDS},
                       'latest': latest})
    join = []
    for j in (data.get('join') if isinstance(data.get('join'), list) else [])[:MAX_JOIN]:
        if not isinstance(j, dict):
            continue
        action = clean_text(j.get('action'), CAPS['action'])
        if not action:
            continue
        item = {'action': action, 'how': clean_text(j.get('how'), CAPS['how']), 'link': clean_url(j.get('link'), hosts)}
        if isinstance(j.get('screen'), str) and j['screen'] in JOIN_SCREENS:
            item['screen'] = j['screen']
        join.append(item)
    return {'schema': 1, 'generated': clean_date(data.get('generated')), 'author': author, 'review_hosts': hosts,
            'people': people, 'join': join}


def dump(data):
    """The bytes of a community.json: same data -> same bytes (sorted keys, UTF-8, one trailing newline)."""
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + '\n').encode('utf-8')


def parse(body):
    """Validated data from the bytes of a community.json, or None."""
    if not isinstance(body, (bytes, bytearray)) or len(body) > MAX_BYTES:
        return None
    try:
        return validate(json.loads(bytes(body).decode('utf-8')))
    except Exception:  # noqa: BLE001  (bad JSON, bad UTF-8, nesting too deep)
        return None


# ---- what the screen shows ----------------------------------------------------------------------------------------

def step(total):
    for n, label in STEPS:
        if total >= n:
            return label
    return ''


def initials(name):
    parts = re.findall(r'[^\W_]+', name or '')
    if not parts:
        return '?'
    return (parts[0][:1] + parts[1][:1] if len(parts) > 1 else parts[0][:2]).upper()


def week_of(data):
    """(first, last) ISO dates of the honor board's week: the WEEK_DAYS days ending at the feed's `generated` date,
    inclusive (the feed is rebuilt weekly). No valid `generated`: the week ends at the newest contribution date.
    (None, None) when there is no date at all."""
    last = clean_date((data or {}).get('generated'))
    if not last:
        last = max((e['date'] for p in (data or {}).get('people', []) for e in p['latest']), default='')
    if not last:
        return None, None
    first = datetime.date.fromisoformat(last) - datetime.timedelta(days=WEEK_DAYS - 1)
    return first.isoformat(), last


def view(data):
    """(author, board, everyone, join) of validated data.

    board = the honor board of the week (owner 04.12: not daily, the people who stood out this week): every person
    with a contribution dated in `week_of(data)`, one row each {name, login, url, date (their newest that week),
    items: up to BOARD_ITEMS of that week's contributions, newest first}; people by their newest date, newest
    first, the same day alphabetical; at most BOARD_SIZE people. No ranks, no places.
    everyone = alphabetical by shown name, case-insensitive, with badges per kind and the step label."""
    data = data or {'author': dict(AUTHOR), 'people': [], 'join': []}
    first, last = week_of(data)
    board, everyone = [], []
    for p in data['people']:
        badges = [{'kind': k, 'n': n} for k, n in p['kinds'].items() if n]
        total = sum(b['n'] for b in badges)
        if not total:
            continue        # e.g. only a 'recommendation' in an old feed (owner 04.12: a sent link is not a contribution)
        everyone.append({'login': p['login'], 'name': p['name'], 'url': p['url'], 'initials': initials(p['name']),
                         'badges': badges, 'total': total, 'step': step(total)})
        week = [dict(e) for e in p['latest'] if first and first <= e['date'] <= last]
        if week:
            week.sort(key=lambda e: (e['kind'], e['what']))
            week.sort(key=lambda e: e['date'], reverse=True)   # stable: newest first, the same day by kind
            board.append({'name': p['name'], 'login': p['login'], 'url': p['url'], 'date': week[0]['date'],
                          'items': week[:BOARD_ITEMS]})
    everyone.sort(key=lambda p: (p['name'].casefold(), p['login'].casefold()))
    board.sort(key=lambda b: (b['name'].casefold(), b['login'].casefold()))
    board.sort(key=lambda b: b['date'], reverse=True)          # stable: newest first, same day alphabetical
    join = list(data['join'])
    if not any(j.get('screen') == 'build' for j in join):
        join.insert(min(1, len(join)), dict(AI_JOIN))
    return data['author'], board[:BOARD_SIZE], everyone, join


def scrub_problem(text):
    """The problem line for the prompt: no e-mail, paths, links or serial-like ids, one line, PROBLEM_MAX chars."""
    t = _CTRL.sub(' ', str(text or ''))
    for rx, rep in _SCRUB:
        t = rx.sub(rep, t)
    t = ' '.join(t.split())[:PROBLEM_MAX].strip()
    return t or NO_PROBLEM


def build_prompt(version, problem=''):
    """The ready prompt of the Build it with us panel: the repository, AGENTS.md, the version, the problem."""
    return PROMPT.format(repo=REPO, version=_CTRL.sub('', str(version or 'unknown'))[:40] or 'unknown',
                         problem=scrub_problem(problem))


# ---- the network read -------------------------------------------------------------------------------------------

class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not str(newurl).lower().startswith('https://'):
            return None                                    # urllib then raises HTTPError: the next source
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_get(url, timeout=TIMEOUT_S, cap=MAX_BYTES):
    """One GET of `url`; the body bytes, or an exception (timeout, HTTP error, larger than `cap`)."""
    opener = urllib.request.build_opener(_HttpsOnlyRedirect)
    req = urllib.request.Request(url, method='GET', headers={'User-Agent': 'ShramkoGogglesLink',
                                                             'Accept': 'application/json'})
    with opener.open(req, timeout=timeout) as r:
        body = r.read(cap + 1)
    if len(body) > cap:
        raise ValueError('larger than %d bytes' % cap)
    return body


def fetch_published(get=http_get, urls=js.COMMUNITY_FEED_URLS):
    """The first valid data of `urls` in order, or None."""
    for url in urls:
        try:
            data = parse(get(url, TIMEOUT_S, MAX_BYTES))
        except Exception:  # noqa: BLE001
            data = None
        if data is not None:
            return data
    return None


def read_file(path):
    try:
        p = Path(path)
        if p.stat().st_size > MAX_BYTES:
            return None
        return parse(p.read_bytes())
    except Exception:  # noqa: BLE001
        return None


def write_cache(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_bytes(dump(data))
    os.replace(tmp, path)


class CommunityApi(js.CommunityApi):
    """`CommunityApi(session, emit)`, built by gui/host.py lane_handler. Tests inject `get` (the GET), `cache_dir`,
    `snapshot`, `opener` (webbrowser.open), `clock` and `wait_cap_s`."""

    def __init__(self, session, emit, get=None, cache_dir=None, snapshot=None, opener=None, clock=None,
                 wait_cap_s=WAIT_CAP_S):
        self._session, self._emit = session, emit
        self._get = get or http_get
        self._cache = Path(cache_dir if cache_dir is not None else data_dir()) / CACHE_NAME
        self._snapshot = Path(snapshot) if snapshot is not None else SNAPSHOT
        self._open = opener or webbrowser.open
        self._clock = clock or time.monotonic
        self._wait_cap_s = wait_cap_s
        self._lock = threading.Lock()
        self._worker = None               # (thread, box) of the running download; a slow one is reused, not doubled
        self._fresh = None                # (data, clock) of the last download
        self._allowed = {url: name for name, url in LINKS.items()}   # url -> the button (utm_content)

    def _download(self, box):
        try:
            box['data'] = fetch_published(self._get)
        except Exception:  # noqa: BLE001
            box['data'] = None

    def feed(self):
        with self._lock:
            fresh = self._fresh if self._fresh is not None and self._clock() - self._fresh[1] < TTL_S else None
            if fresh is None and self._worker is None:
                box = {}
                th = threading.Thread(target=self._download, args=(box,), name='ggl-community-feed', daemon=True)
                self._worker = (th, box)
                th.start()
            th, box = self._worker if fresh is None else (None, None)
        if fresh is not None:                       # _show takes the lock itself: never call it holding the lock
            return self._show(fresh[0], 'published')
        th.join(self._wait_cap_s)
        done = not th.is_alive()
        with self._lock:
            if done and self._worker is not None and self._worker[0] is th:
                self._worker = None
        data = box.get('data') if done else None
        if data is not None:
            with self._lock:
                self._fresh = (data, self._clock())
            try:
                write_cache(self._cache, data)
            except Exception:  # noqa: BLE001
                pass
            return self._show(data, 'published')
        for source, path in (('cache', self._cache), ('snapshot', self._snapshot)):
            data = read_file(path)
            if data is not None:
                return self._show(data, source)
        return self._show(None, 'none')

    def _show(self, data, source):
        author, board, everyone, join = view(data)
        # Every link the screen may open, with the button it sits on: a link to our own sites opens with UTM
        # campaign 'community' and that button as utm_content (gui/links.py); other hosts open unchanged.
        allowed = {url: name for name, url in LINKS.items()}
        allowed.setdefault(author['url'], 'author')
        for p in everyone:
            allowed.setdefault(p['url'], 'person')
        for p in (data or {}).get('people', []):
            for e in p['latest']:
                allowed.setdefault(e['link'], 'board')
        for j in join:
            allowed.setdefault(j['link'], 'join_' + j['action'])
        allowed.pop('', None)
        with self._lock:
            self._allowed = allowed
        return js.ok(source=source, generated=(data or {}).get('generated', ''), author=author, board=board,
                     everyone=everyone, join=join, links=dict(LINKS))

    def build_with_us(self, problem):
        return js.ok(links={k: LINKS[k] for k in BUILD_DOORS},
                     prompt=build_prompt(utm.program_version(), problem), version=utm.program_version())

    def open(self, url):
        with self._lock:
            button = self._allowed.get(url) if isinstance(url, str) else None
        if button is None:
            return js.fail('unknown', tr('py.link.unknown', UNKNOWN_TEXT))
        url = utm.tag(url, CAMPAIGN, button)
        try:
            opened = self._open(url)
        except Exception:  # noqa: BLE001
            opened = False
        if opened is False:
            return js.fail('no_browser', tr('py.community.no_browser', NO_BROWSER_TEXT, url=url))
        return js.ok(url=url)
