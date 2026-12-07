"""Build community.json for the Community tab (train GUI, lane D) and write the snapshot bundled in the build.

Input: CONTRIBUTORS.md (sections -> kinds; PR / issue numbers and commits -> links; the date of each line from
`git blame` when the line has none) + optional docs/community/extras.json (public reviews; sending a link is not a contribution:
{"schema": 1, "items": [{"name", "login", "link", "date", "kind", "what"}]}). Output: schema 1 of
docs/wip/train-gui/lane-d.md, validated by gui/community.validate, deterministic (same input -> same bytes, sorted).

    python tools/community/build_feed.py              # writes gui/ui/community/snapshot.json
    python tools/community/build_feed.py --out F      # writes F
    python tools/community/build_feed.py --check      # exit 1 when the snapshot differs from a fresh build

Reads only local files and the local git history; no network.
"""
import argparse
import datetime
import json
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gui import community as cm  # noqa: E402
from gui import jsapi as js  # noqa: E402

CONTRIB = ROOT / 'CONTRIBUTORS.md'
EXTRAS = ROOT / 'docs' / 'community' / 'extras.json'
SNAPSHOT = cm.SNAPSHOT
REPO = cm.REPO

# CONTRIBUTORS.md section title (lower case, from the start) -> kind; None = not counted (the maintainer is the
# author card; "In progress" has not landed yet).
SECTIONS = ((r'maintainer', None), (r'code on main', 'code'), (r'in the .*release', 'code'),
            (r'translations', 'translation'), (r'in progress', None), (r'testing and reports', 'bug_report'))
PERSON = re.compile(r'\[@([A-Za-z0-9-]+)\]\(https://github\.com/[A-Za-z0-9-]+/?\)')
NAMED = re.compile(r'^-\s+(?:\*\*)?([^\[\]()*@]+?)(?:\*\*)?\s+\(\[@([A-Za-z0-9-]+)\]')
LIVE = re.compile(r'\b(?:tested live|ran it\b[^.;]*\blive|live runs?)\b', re.I)
EXTRA_WHAT = {'review': 'A review'}

JOIN = [
    {'action': 'Test on your goggles', 'screen': 'report', 'link': '',
     'how': 'Run it on your goggles, then send what happened from this window: Report a problem.'},
    {'action': 'Translate', 'link': REPO + '/tree/main/docs/i18n',
     'how': 'Translate the README into your language.'},
    {'action': 'Report a bug', 'link': REPO + '/issues/new/choose',
     'how': 'Open an issue and attach the log the program saved.'},
    {'action': 'Write or film a review', 'link': REPO + '/discussions',
     'how': 'Post it anywhere public and share the link in Discussions.'},
    {'action': 'Help someone', 'link': REPO + '/discussions',
     'how': 'Answer questions in GitHub Discussions or in Discord chats about the project.'},
]


def section_kind(title):
    t = title.strip().lower()
    for pat, kind in SECTIONS:
        if re.match(pat, t):
            return kind
    return None


def line_kinds(section, text):
    """Kinds one CONTRIBUTORS.md line counts for (the first is the board entry's kind)."""
    w = text.lower()
    if section == 'translation':
        return ['translation']
    if section == 'bug_report':
        if re.search(r'\blogs?\b', w):
            return ['bug_report']
        if re.search(r'\bworks\b|\bon firmware\b|\btested\b', w):
            return ['goggles_test']
        return ['bug_report']
    if w.startswith('tested'):
        return ['goggles_test']
    if re.match(r'(?:the )?(?:\S+ )?(?:report|logs)\b', w):
        return ['bug_report']
    return ['code', 'goggles_test'] if LIVE.search(text) else ['code']


def summary(text):
    """The first clause of a line's description, without markdown."""
    s = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text).replace('`', '').replace('**', '')
    s = re.sub(r'\s*\([^()]*\)', '', s)                     # parentheticals: PR numbers, commits, asides
    head, sep, rest = s.partition(': ')
    if sep and (len(head.split()) == 1 or head.lower() == 'code'):
        s = rest                                            # "code: the ...", "`mac/README.md`: the note ..."
    cut = len(s)
    for mark in (': ', '; ', ', and '):
        j = s.find(mark)
        if 0 < j < cut:
            cut = j
    s = s[:cut].strip().rstrip('.,;:')
    return s[:1].upper() + s[1:]


def link_for(text, login):
    m = re.search(r'(?:PR|pull request)\s+#(\d+)', text)
    if m:
        return '%s/pull/%s' % (REPO, m.group(1))
    m = re.search(r'(?<![\w/])#(\d+)\b', text)
    if m:
        return '%s/issues/%s' % (REPO, m.group(1))
    m = re.search(r'`([0-9a-f]{7,40})`', text)
    if m:
        return '%s/commit/%s' % (REPO, m.group(1))
    return 'https://github.com/' + login


def parse_contributors(text):
    """[(line number, kinds, [login], {login: name}, description)] of the counted lines."""
    out, kind = [], None
    for no, line in enumerate(text.splitlines(), 1):
        m = re.match(r'^##\s+(.*)', line)
        if m:
            kind = section_kind(m.group(1))
            continue
        if kind is None or not line.startswith('- '):
            continue
        head, sep, tail = line.partition(' — ')
        if not sep or 'listed under' in tail:
            continue
        logins = list(dict.fromkeys(PERSON.findall(head)))
        if not logins:
            continue
        named = NAMED.match(line)
        names = {named.group(2): named.group(1).strip()} if named else {}
        out.append((no, line_kinds(kind, tail), logins, names, tail))
    return out


def blame_dates(path=CONTRIB, root=ROOT):
    """{line number: 'YYYY-MM-DD'} from `git blame` (committer date, UTC); uncommitted lines are left out."""
    try:
        out = subprocess.run(['git', '-C', str(root), 'blame', '--line-porcelain', '--', str(Path(path).name)],
                             capture_output=True, text=True, encoding='utf-8', check=True).stdout
    except Exception:  # noqa: BLE001
        return {}
    dates, sha, no, ctime = {}, None, None, None
    for line in out.splitlines():
        m = re.match(r'^([0-9a-f]{40}) \d+ (\d+)', line)
        if m:
            sha, no, ctime = m.group(1), int(m.group(2)), None
        elif line.startswith('committer-time '):
            ctime = int(line.split()[1])
        elif line.startswith('\t') and no is not None:
            if sha and set(sha) != {'0'} and ctime is not None:
                dates[no] = datetime.datetime.fromtimestamp(ctime, datetime.timezone.utc).date().isoformat()
            no = None
    return dates


def head_date(root=ROOT):
    try:
        t = subprocess.run(['git', '-C', str(root), 'log', '-1', '--format=%ct'], capture_output=True, text=True,
                           check=True).stdout.strip()
        return datetime.datetime.fromtimestamp(int(t), datetime.timezone.utc).date().isoformat()
    except Exception:  # noqa: BLE001
        return '2026-01-01'


def build(contrib_text, extras=None, dates=None, fallback='2026-01-01', generated=None):
    """The community.json data (a dict) of the inputs; pure. `generated` = the day the feed is built (the weekly
    rebuild passes today, a release passes its date): the window's honor board shows the 7 days ending there, so a
    quiet week shows 'Nobody yet this week'. None (tests, --check): the newest contribution date."""
    dates = dates or {}
    people = {}

    def person(login, name, url):
        key = (login or name).casefold()
        p = people.setdefault(key, {'login': login, 'name': name or login, 'url': url,
                                    'kinds': {k: 0 for k in js.COMMUNITY_KINDS}, 'latest': []})
        if name and p['name'] == p['login']:
            p['name'] = name
        return p

    for no, kinds, logins, names, tail in parse_contributors(contrib_text):
        date, what = dates.get(no) or fallback, cm.clean_text(summary(tail), cm.CAPS['what'])
        for login in logins:
            p = person(login, cm.clean_text(names.get(login, ''), cm.CAPS['name']), 'https://github.com/' + login)
            for k in kinds:
                p['kinds'][k] += 1
            p['latest'].append({'date': date, 'kind': kinds[0], 'what': what, 'link': link_for(tail, login)})
    hosts = set()
    for item in (extras or {}).get('items', []) if isinstance(extras, dict) else []:
        if not isinstance(item, dict) or item.get('kind') not in js.COMMUNITY_KINDS:
            continue
        link = item.get('link') if isinstance(item.get('link'), str) else ''
        host = (urllib.parse.urlsplit(link).hostname or '') if link else ''
        known = next((h for h in cm.KNOWN_REVIEW_HOSTS if host == h or host.endswith('.' + h)), None)
        link = cm.clean_url(link, (known,) if known else ())
        if known and link:
            hosts.add(known)
        login, name = cm.clean_login(item.get('login')), cm.clean_text(item.get('name'), cm.CAPS['name'])
        date = cm.clean_date(item.get('date'))
        if not (login or name) or not date:
            continue
        p = person(login, name, ('https://github.com/' + login) if login else link)
        p['kinds'][item['kind']] += 1
        what = cm.clean_text(item.get('what'), cm.CAPS['what']) or EXTRA_WHAT.get(item['kind'], 'Help')
        p['latest'].append({'date': date, 'kind': item['kind'], 'what': what, 'link': link})
    for p in people.values():
        p['latest'].sort(key=lambda e: (e['kind'], e['what'], e['link']))
        p['latest'].sort(key=lambda e: e['date'], reverse=True)
        p['latest'] = p['latest'][:cm.MAX_LATEST]
    ordered = sorted(people.values(), key=lambda p: (p['name'].casefold(), p['login'].casefold()))
    all_dates = [e['date'] for p in ordered for e in p['latest']]
    return {'schema': 1, 'generated': generated or (max(all_dates) if all_dates else fallback), 'author': dict(cm.AUTHOR),
            'review_hosts': sorted(hosts), 'people': ordered, 'join': [dict(j) for j in JOIN]}


def build_repo(contrib=CONTRIB, extras_path=EXTRAS, root=ROOT, generated=None):
    """The bytes of community.json from the repo's files."""
    extras = json.loads(Path(extras_path).read_text(encoding='utf-8')) if Path(extras_path).is_file() else None
    data = build(Path(contrib).read_text(encoding='utf-8'), extras, blame_dates(contrib, root), head_date(root), generated)
    clean = cm.validate(data)
    if clean != data:
        raise SystemExit('build_feed: the built data does not survive community.validate unchanged')
    return cm.dump(data)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', default=str(SNAPSHOT))
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--date', default=None, help='YYYY-MM-DD the feed is built (weekly rebuild: today UTC; '
                    'release: its date); without it the newest contribution date')
    a = ap.parse_args(argv)
    if a.date is not None and cm.clean_date(a.date) != a.date:
        ap.error('--date must be YYYY-MM-DD')
    body = build_repo(generated=a.date)
    out = Path(a.out)
    if a.check:
        def content(b):          # the build day is not content: a snapshot built with --date still checks
            d = json.loads(b)
            d.pop('generated', None)
            return d
        same = out.is_file() and content(out.read_bytes()) == content(body)
        print('snapshot up to date' if same else 'snapshot differs from a fresh build')
        return 0 if same else 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(body)
    print('wrote %s: %d people, %d bytes' % (out, len(json.loads(body)['people']), len(body)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
