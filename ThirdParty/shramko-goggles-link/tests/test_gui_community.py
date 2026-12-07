"""Lane D: the Community tab (gui/community.py, tools/community/build_feed.py, gui/ui/screens/community.html).
No network (every GET is a fake), no browser (a recording opener), no window, no goggles."""
import json
import re
import sys
import threading
import time
from pathlib import Path

import pytest

from test_gui_ui_rules import SCREENS, has_icon, parse, scripts, symbols

import gui.community as cm
import gui.jsapi as js

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools' / 'community'))
import build_feed as bf  # noqa: E402

PAGE = SCREENS / 'community.html'
URLS = js.COMMUNITY_FEED_URLS


def data(people=None, **extra):
    d = {'schema': 1, 'generated': '2026-12-04', 'author': dict(cm.AUTHOR), 'review_hosts': [],
         'people': people if people is not None else [person('alice')], 'join': []}
    d.update(extra)
    return d


def person(login, name=None, date='2026-12-01', kind='code', n=1, link=''):
    return {'login': login, 'name': name or login, 'url': 'https://github.com/' + login,
            'kinds': {kind: n}, 'latest': [{'date': date, 'kind': kind, 'what': 'did ' + login, 'link': link}]}


class Get:
    """A fake GET: url -> bytes or an exception; records the calls."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, url, timeout, cap):
        self.calls.append((url, timeout, cap))
        a = self.answers.get(url, TimeoutError('timed out'))
        if isinstance(a, BaseException):
            raise a
        return a


def api(tmp_path, get, snapshot=None, **kw):
    opened = []
    a = cm.CommunityApi(None, None, get=get, cache_dir=tmp_path, opener=lambda u: opened.append(u) or True,
                        snapshot=snapshot if snapshot is not None else cm.SNAPSHOT, **kw)
    return a, opened


# ---- sources: published -> mirror -> cache -> snapshot ------------------------------------------------------------

def test_published_first_with_get_only_3s_and_the_size_cap_and_it_is_cached(tmp_path):
    get = Get({URLS[0]: cm.dump(data())})
    a, _ = api(tmp_path, get)
    r = a.feed()
    assert r['ok'] and r['source'] == 'published' and [p['login'] for p in r['everyone']] == ['alice']
    assert get.calls == [(URLS[0], 3.0, 256 * 1024)]
    assert cm.read_file(tmp_path / 'community.json') == cm.validate(data())


def test_the_mirror_when_the_published_file_fails(tmp_path):
    get = Get({URLS[0]: OSError('dns'), URLS[1]: cm.dump(data([person('bob')]))})
    r = api(tmp_path, get)[0].feed()
    assert r['source'] == 'published' and r['everyone'][0]['login'] == 'bob'
    assert [c[0] for c in get.calls] == list(URLS)
    assert URLS == ('https://raw.githubusercontent.com/AndriiShramko/shramko-goggles-link/update-feed/community.json',
                    'https://cdn.jsdelivr.net/gh/AndriiShramko/shramko-goggles-link@update-feed/community.json')


@pytest.mark.parametrize('bad', [b'not json', b'{"schema": 2, "people": []}', b'[]', b'\xff\xfe',
                                 b'{"schema": 1, "people": {}}', b'[' * 100000 + b']' * 100000,
                                 b' ' * (256 * 1024 + 1)],
                         ids=['not-json', 'schema-2', 'list', 'bad-utf8', 'people-dict', 'deep-nesting', 'too-big'])
def test_a_bad_published_file_falls_back_to_the_cache(tmp_path, bad):
    cm.write_cache(tmp_path / 'community.json', cm.validate(data([person('cached')])))
    r = api(tmp_path, Get({URLS[0]: bad, URLS[1]: bad}))[0].feed()
    assert r['source'] == 'cache' and r['everyone'][0]['login'] == 'cached'


def test_no_network_and_no_cache_gives_the_bundled_snapshot(tmp_path):
    (tmp_path / 'community.json').write_bytes(b'{broken')
    r = api(tmp_path, Get({}))[0].feed()
    snap = json.loads(cm.SNAPSHOT.read_text(encoding='utf-8'))
    assert r['source'] == 'snapshot' and len(r['everyone']) == len(snap['people']) >= 20


def test_nothing_at_all_still_answers_with_the_author(tmp_path):
    r = api(tmp_path, Get({}), snapshot=tmp_path / 'missing.json')[0].feed()
    assert r['ok'] and r['source'] == 'none' and r['board'] == r['everyone'] == []
    assert r["join"] == [cm.AI_JOIN]       # u161-ux S2 item 9.4: the Fix it with your AI item is always there
    assert r['author']['name'] == 'Andrii Shramko' and r['links']['discussions'].endswith('/discussions')


def test_a_hanging_network_never_holds_the_call_and_the_late_answer_is_used_next_time(tmp_path):
    gate = threading.Event()

    def get(url, timeout, cap):
        calls.append(url)
        gate.wait(5)
        return cm.dump(data([person('late')]))

    calls = []
    a, _ = api(tmp_path, get, wait_cap_s=0.2)
    t0 = time.monotonic()
    r = a.feed()
    assert time.monotonic() - t0 < 1.5 and r['source'] == 'snapshot'
    r2 = a.feed()                                   # the slow download is reused, not started twice
    assert r2['source'] == 'snapshot' and calls == [URLS[0]]
    gate.set()
    for _ in range(50):
        r3 = a.feed()
        if r3['source'] == 'published':
            break
        time.sleep(0.05)
    assert r3['source'] == 'published' and r3['everyone'][0]['login'] == 'late' and calls == [URLS[0]]


def test_a_downloaded_board_is_reused_for_the_ttl_then_fetched_again(tmp_path):
    now = [1000.0]
    get = Get({URLS[0]: cm.dump(data())})
    a, _ = api(tmp_path, get, clock=lambda: now[0])
    a.feed()
    a.feed()
    assert len(get.calls) == 1
    now[0] += cm.TTL_S + 1
    assert a.feed()['source'] == 'published' and len(get.calls) == 2


# ---- the GET itself (fake urllib opener) --------------------------------------------------------------------------

class FakeResp:
    def __init__(self, body):
        self.body = body

    def read(self, n):
        return self.body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_http_get_is_one_get_with_the_timeout_and_the_cap(monkeypatch):
    seen = {}

    class Opener:
        def open(self, req, timeout):
            seen.update(method=req.get_method(), timeout=timeout, url=req.full_url, data=req.data)
            return FakeResp(seen.get('body', b'{}'))

    handlers = []
    monkeypatch.setattr(cm.urllib.request, 'build_opener', lambda *h: handlers.extend(h) or Opener())
    assert cm.http_get(URLS[0]) == b'{}'
    assert seen == {'method': 'GET', 'timeout': 3.0, 'url': URLS[0], 'data': None}
    assert handlers == [cm._HttpsOnlyRedirect]
    seen['body'] = b'x' * (cm.MAX_BYTES + 1)
    with pytest.raises(ValueError):
        cm.http_get(URLS[0])
    h = cm._HttpsOnlyRedirect()
    req = cm.urllib.request.Request(URLS[0])
    assert h.redirect_request(req, None, 302, 'Found', {}, 'http://example.com/x') is None
    assert h.redirect_request(req, None, 302, 'Found', {}, 'https://cdn.example/x') is not None


# ---- validation -------------------------------------------------------------------------------------------------

def test_validation_drops_junk_caps_sizes_and_keeps_only_https_links_to_known_hosts():
    raw = data([
        {'login': 'ok-user', 'name': 'N\x00a\u202eme ' + 'x' * 200, 'url': 'http://github.com/ok-user', 'evil': 1,
         'kinds': {'code': 3, 'review': True, 'idea': -5, 'help': 10 ** 9, 'hack': 4, 'bug_report': '7'},
         'latest': [
             {'date': '2026-12-02', 'kind': 'code', 'what': 'w' * 500, 'link': 'https://github.com/x/y/pull/1', 'z': 1},
             {'date': '2026-13-40', 'kind': 'code', 'what': 'bad date', 'link': ''},
             {'date': '2026-12-02', 'kind': 'hack', 'what': 'bad kind', 'link': ''},
             {'date': '2026-12-01', 'kind': 'review', 'what': 'video', 'link': 'https://www.youtube.com/watch?v=1'},
             {'date': '2026-12-01', 'kind': 'review', 'what': 'evil', 'link': 'https://evil.example/x'},
             {'date': '2026-12-01', 'kind': 'review', 'what': 'js', 'link': 'javascript:alert(1)'},
             {'date': '2026-12-01', 'kind': 'review', 'what': 'user', 'link': 'https://github.com@evil.example/'},
             {'date': '2026-12-01', 'kind': 'review', 'what': 'port', 'link': 'https://github.com:8443/x'},
             {'date': '2026-12-01', 'kind': 'review', 'what': 'space', 'link': 'https://github.com/a b'},
         ]},
        {'login': 'bad login!', 'name': ''},
        {'name': 'Reviewer Without GitHub', 'url': 'https://youtu.be/abc', 'kinds': {'review': 1}},
        'not a dict',
    ], review_hosts=['youtube.com', 'youtu.be', 'evil.example', 5], unknown_top=1)
    v = cm.validate(raw)
    assert set(v) == {'schema', 'generated', 'author', 'review_hosts', 'people', 'join'}
    assert v['review_hosts'] == ['youtu.be', 'youtube.com']
    assert [p['login'] for p in v['people']] == ['ok-user', '']
    p = v['people'][0]
    assert set(p) == {'login', 'name', 'url', 'kinds', 'latest'} and len(p['name']) == 80 and '\x00' not in p['name']
    assert '\u202e' not in p['name'] and p['url'] == 'https://github.com/ok-user'      # http refused -> profile
    assert p['kinds'] == {'code': 3, 'goggles_test': 0, 'translation': 0, 'bug_report': 0, 'review': 0,
                          'idea': 0, 'help': cm.MAX_COUNT}
    links = {e['what'][:5]: e['link'] for e in p['latest']}
    assert len(p['latest']) == 7 and len(p['latest'][0]['what']) == 160 and p['latest'][0]['what'].endswith('…')
    assert links['video'] == 'https://www.youtube.com/watch?v=1'
    assert links['evil'] == links['js'] == links['user'] == links['port'] == links['space'] == ''
    assert v['people'][1]['name'] == 'Reviewer Without GitHub' and v['people'][1]['url'] == 'https://youtu.be/abc'
    assert cm.validate(v) == v                                          # cleaning is stable


@pytest.mark.parametrize('bad', [None, [], 'x', {'schema': 2, 'people': []}, {'schema': '1', 'people': []},
                                 {'schema': 1}, {'schema': 1, 'people': 'x'}])
def test_not_schema_1_community_data_is_refused_whole(bad):
    assert cm.validate(bad) is None


def test_validation_caps_the_counts_of_lists():
    many = [person('u%d' % i) for i in range(cm.MAX_PEOPLE + 5)]
    many[0]['latest'] = many[0]['latest'] * (cm.MAX_LATEST + 5)
    v = cm.validate(data(many, join=[{'action': 'a%d' % i, 'how': '', 'link': ''} for i in range(30)]))
    assert len(v['people']) == cm.MAX_PEOPLE and len(v['people'][0]['latest']) == cm.MAX_LATEST
    assert len(v['join']) == cm.MAX_JOIN


def test_join_screen_only_report():
    v = cm.validate(data(join=[{'action': 'Test', 'how': 'h', 'link': '', 'screen': 'report'},
                               {'action': 'X', 'how': 'h', 'link': '', 'screen': 'home'}]))
    assert v['join'][0]['screen'] == 'report' and 'screen' not in v['join'][1]


# ---- what the screen gets: board, everyone, steps -----------------------------------------------------------------

def test_the_board_is_this_weeks_people_and_everyone_is_alphabetical_with_steps():
    people = [person('zed', 'zed', '2026-11-01'), person('Bob', 'Bob', '2026-12-03', n=3),
              person('alice', 'alice', '2026-12-03', n=10), person('carol', 'Carol', '2026-12-04', n=2)]
    people += [person('p%d' % i, 'P%d' % i, '2026-10-%02d' % (i + 1)) for i in range(9)]
    author, board, everyone, join = cm.view(cm.validate(data(people)))          # generated 2026-12-04
    assert [b['login'] for b in board] == ['carol', 'alice', 'Bob']   # same day alphabetical; zed, p*: other weeks
    assert board[0] == {'name': 'Carol', 'login': 'carol', 'url': 'https://github.com/carol', 'date': '2026-12-04',
                        'items': [{'date': '2026-12-04', 'kind': 'code', 'what': 'did carol', 'link': ''}]}
    names = [p['name'] for p in everyone]
    assert names == sorted(names, key=str.casefold) and names[:4] == ['alice', 'Bob', 'Carol', 'P0']
    steps = {p['login']: p['step'] for p in everyone}
    assert (steps['alice'], steps['Bob'], steps['carol'], steps['zed']) == ('Core', 'Contributor', 'Supporter', 'Supporter')
    assert [cm.step(n) for n in (0, 1, 2, 3, 9, 10, 99)] == ['', 'Supporter', 'Supporter', 'Contributor',
                                                             'Contributor', 'Core', 'Core']
    assert all('place' not in p and 'rank' not in p for p in everyone)
    assert everyone[0]['badges'] == [{'kind': 'code', 'n': 10}] and everyone[0]['initials'] == 'AL'
    assert cm.initials('Vyacheslav Venglovsky') == 'VV' and cm.initials('deanpayne-rgb') == 'DR'


def test_sending_a_link_is_not_a_contribution_and_an_old_feed_with_it_still_loads():
    """Lane gui-andrey item 5 (owner 04.12): the `recommendation` kind is gone; an old published feed that still
    has it is accepted whole, the kind ignored (no badge, no board entry, not in the total)."""
    assert 'recommendation' not in js.COMMUNITY_KINDS
    old = person('alice', date='2026-12-03', kind='code', n=2)
    old['kinds']['recommendation'] = 5
    old['latest'].append({'date': '2026-12-04', 'kind': 'recommendation', 'what': 'Told a friend', 'link': ''})
    v = cm.validate(data([old]))
    assert v is not None and 'recommendation' not in v['people'][0]['kinds']
    assert [e['kind'] for e in v['people'][0]['latest']] == ['code']
    _, board, everyone, _ = cm.view(v)
    assert everyone[0]['total'] == 2 and everyone[0]['badges'] == [{'kind': 'code', 'n': 2}]
    assert [e['kind'] for e in board[0]['items']] == ['code']
    d = bf.build('', {'schema': 1, 'items': [{'name': 'Fan', 'link': '', 'date': '2026-12-05',
                                              'kind': 'recommendation', 'what': 'Shared it'}]}, dates={}, fallback='2026-12-01')
    assert d['people'] == [] and 'recommendation' not in bf.EXTRA_WHAT
    assert all(j['action'] != 'Tell a friend' for j in bf.JOIN)


def test_the_join_block_says_share_with_friends_without_a_board_promise():
    root = parse(PAGE)
    share = next(n for n in root.iter() if n.attrs.get('id') == 'c-share')
    assert ' '.join(share.text().split()) == 'Like it? Tell your friends who fly with DJI goggles.'
    assert not any(n.tag in ('button', 'a') or 'data-link' in n.attrs for n in share.iter())
    assert not any(a.attrs.get('class') == 'note' for a in share.chain())          # not under the board promise
    src = PAGE.read_text(encoding='utf-8')
    assert src.index('id="c-join"') < src.index('id="c-share"')
    assert src.index('Anything that helps puts you on the board.') < src.index('id="c-share"')
    code = scripts(PAGE)
    assert "help: [ggl.t('community.helped_people'), 'help']" in code and 'recommendation' not in code   # u161-i18n


def entries(*days, kind='code'):
    return [{'date': d, 'kind': kind, 'what': 'item ' + d, 'link': ''} for d in days]


def test_the_week_is_seven_days_ending_at_generated_inclusive():
    p = person('alice')
    p['latest'] = entries('2026-12-05', '2026-12-04', '2026-11-28', '2026-11-27')
    q = person('bob')
    q['latest'] = entries('2026-11-27')
    _, board, everyone, _ = cm.view(cm.validate(data([p, q])))
    assert cm.week_of(cm.validate(data([p]))) == ('2026-11-28', '2026-12-04')
    assert [b['login'] for b in board] == ['alice'] and len(everyone) == 2       # bob only outside the week
    assert [e['date'] for e in board[0]['items']] == ['2026-12-04', '2026-11-28']   # a future date is not this week


def test_one_row_per_person_with_up_to_three_newest_items_and_at_most_board_size_people():
    p = person('alice')
    p['latest'] = entries('2026-12-01', '2026-12-04', '2026-11-30', '2026-12-02', '2026-12-03')
    others = [person('u%02d' % i, date='2026-12-0%d' % (1 + i % 3)) for i in range(12)]
    _, board, _, _ = cm.view(cm.validate(data([p] + others)))
    assert len(board) == cm.BOARD_SIZE == 8 and len({b['login'] for b in board}) == 8
    assert board[0]['login'] == 'alice' and board[0]['date'] == '2026-12-04'
    assert [e['date'] for e in board[0]['items']] == ['2026-12-04', '2026-12-03', '2026-12-02'] == \
        [e['date'] for e in board[0]['items'][:cm.BOARD_ITEMS]]
    dates = [b['date'] for b in board]
    assert dates == sorted(dates, reverse=True)
    for d in set(dates):                                                         # the same day: alphabetical
        same = [b['name'].casefold() for b in board if b['date'] == d]
        assert same == sorted(same)
    assert all(set(b) == {'name', 'login', 'url', 'date', 'items'} for b in board)   # no rank, no place


def test_without_a_generated_date_the_week_ends_at_the_newest_contribution():
    p, q = person('alice', date='2026-09-10'), person('bob', date='2026-09-02')
    d = cm.validate(data([p, q], generated='not a date'))
    assert d['generated'] == '' and cm.week_of(d) == ('2026-09-04', '2026-09-10')
    assert [b['login'] for b in cm.view(d)[1]] == ['alice']
    assert cm.week_of(cm.validate(data([]))) == ('2026-11-28', '2026-12-04') and cm.view(None)[1] == []


def test_open_takes_only_links_of_the_shown_data_or_the_fixed_ones(tmp_path):
    link = 'https://github.com/AndriiShramko/shramko-goggles-link/pull/7'
    a, opened = api(tmp_path, Get({URLS[0]: cm.dump(data([person('alice', link=link)]))}))
    assert a.open(link)['error']['code'] == 'unknown' and opened == []          # nothing shown yet
    assert a.open(cm.LINKS['discussions'])['ok']
    a.feed()
    for url in (link, 'https://github.com/alice', cm.AUTHOR['url']):
        assert a.open(url) == js.ok(url=url)
    for bad in ('https://github.com/someone-else', 'https://evil.example/', None, ['x'], {'u': 1}, ''):
        assert a.open(bad)['error']['code'] == 'unknown'
    assert opened == [cm.LINKS['discussions'], link, 'https://github.com/alice', cm.AUTHOR['url']]
    b = cm.CommunityApi(None, None, get=Get({}), cache_dir=tmp_path, opener=lambda u: False)
    assert b.open(cm.LINKS['author'])['error']['code'] == 'no_browser'


# ---- build_feed ---------------------------------------------------------------------------------------------------

SAMPLE = """# Contributors
## Maintainer
- **Andrii Shramko** ([@AndriiShramko](https://github.com/AndriiShramko)) — author.
## Code on main
- [@dev1](https://github.com/dev1) — the thing (PR #8): details. Tested live in Goggles 3.
- Real Name ([@dev2](https://github.com/dev2)) — `mac/x.py`: no handshake (`abc1234`).
## In the 1.4.0 release
- [@rep](https://github.com/rep) — the report in #76: three simulators.
- [@tst](https://github.com/tst) — tested on an Integra (comment on pull request #73).
- [@tr](https://github.com/tr) (`d19d55f`) — the README translations listed under Translations below.
## Translations
- [@tr](https://github.com/tr) — the README in French, `docs/i18n/README.fr.md` (PR #101).
## In progress (not merged yet)
- **macOS:** [@wip](https://github.com/wip) (PR #13: helper)
## Testing and reports
- [@a1](https://github.com/a1), [@a2](https://github.com/a2) — reports from the first days.
- [@w](https://github.com/w) — Goggles 3 firmware 01.00.1300 works (1.2.0 on Windows).
- [@m](https://github.com/m) — N3 logs (#2) that showed it.
"""


def test_build_feed_maps_sections_to_kinds_and_numbers_to_links():
    d = bf.build(SAMPLE, {'schema': 1, 'items': [
        {'name': 'A Reviewer', 'link': 'https://www.youtube.com/watch?v=9', 'date': '2026-12-05', 'kind': 'review'},
        {'name': 'Bad Host', 'link': 'https://evil.example/', 'date': '2026-12-05', 'kind': 'review'}]},
        dates={5: '2026-11-02'}, fallback='2026-11-01')                # line 5 = @dev1's line
    assert cm.validate(d) == d and d['review_hosts'] == ['youtube.com'] and d['generated'] == '2026-12-05'
    by = {p['login'] or p['name']: p for p in d['people']}
    assert 'AndriiShramko' not in by and 'wip' not in by
    kinds = {k: {n: c for n, c in p['kinds'].items() if c} for k, p in by.items()}
    assert kinds['dev1'] == {'code': 1, 'goggles_test': 1} and kinds['dev2'] == {'code': 1}
    assert kinds['rep'] == {'bug_report': 1} and kinds['tst'] == {'goggles_test': 1}
    assert kinds['tr'] == {'translation': 1}                     # the "listed under" line is not counted twice
    assert kinds['a1'] == kinds['a2'] == {'bug_report': 1} and kinds['w'] == {'goggles_test': 1}
    assert kinds['m'] == {'bug_report': 1} and kinds['A Reviewer'] == {'review': 1}
    assert by['dev2']['name'] == 'Real Name' and by['dev1']['latest'][0]['date'] == '2026-11-02'
    link = {k: p['latest'][0]['link'] for k, p in by.items()}
    repo = cm.REPO
    assert link['dev1'] == repo + '/pull/8' and link['dev2'] == repo + '/commit/abc1234'
    assert link['rep'] == repo + '/issues/76' and link['tst'] == repo + '/pull/73' and link['m'] == repo + '/issues/2'
    assert link['a1'] == 'https://github.com/a1' and link['Bad Host'] == ''
    what = {k: p['latest'][0]['what'] for k, p in by.items()}
    assert what['dev1'] == 'The thing' and what['dev2'] == 'No handshake' and what['tst'] == 'Tested on an Integra'
    assert [p['name'] for p in d['people']] == sorted((p['name'] for p in d['people']), key=str.casefold)


def test_build_feed_is_deterministic_on_the_real_contributors_and_the_snapshot_is_valid():
    one, two = bf.build_repo(), bf.build_repo()
    assert one == two and one.endswith(b'\n')
    built = json.loads(one)
    assert cm.validate(built) == built and len(built['people']) >= 20
    snap = json.loads(cm.SNAPSHOT.read_text(encoding='utf-8'))
    assert cm.validate(snap) == snap and cm.dump(snap) == cm.SNAPSHOT.read_bytes()
    text = (ROOT / 'CONTRIBUTORS.md').read_text(encoding='utf-8')
    for p in snap['people']:
        assert '[@%s](' % p['login'] in text, p['login']             # nobody invented
    assert {j['action'] for j in snap['join']} == {'Test on your goggles', 'Translate', 'Report a bug',
                                                    'Write or film a review', 'Help someone'}
    assert all('recommendation' not in p['kinds'] for p in snap['people'])
    help_ = next(j for j in snap['join'] if j['action'] == 'Help someone')
    assert help_ == {'action': 'Help someone', 'link': cm.LINKS['discussions'],
                     'how': 'Answer questions in GitHub Discussions or in Discord chats about the project.'}
    assert json.loads((ROOT / 'docs' / 'community' / 'extras.json').read_text(encoding='utf-8')) == {
        'schema': 1, 'items': []}


# ---- the screen ---------------------------------------------------------------------------------------------------

def test_the_screen_order_texts_and_photo():
    root = parse(PAGE)
    heads = [' '.join(n.text().split()) for n in root.iter() if n.tag in ('h3',)]
    assert heads == ['Honor board of the week', 'Everyone who helped', 'Join us — no programming needed']
    assert 'Nobody yet this week: be the first.' in root.text()
    cards = [n for n in root.children if 'card' in n.cls()]
    assert 'author' in cards[0].cls()
    img = next(n for n in cards[0].iter() if n.tag == 'img')
    assert img.attrs['src'] == 'community/andrii-shramko.webp' and img.attrs.get('alt') == 'Andrii Shramko'
    from gui import host
    assert host.ASSET_FILES['community/andrii-shramko.webp'][:2] == (('docs', 'assets'), 'andrii-shramko.webp')
    assert host.asset_file(('docs', 'assets'), 'andrii-shramko.webp') == ROOT / 'docs' / 'assets' / 'andrii-shramko.webp'
    assert not (ROOT / 'gui' / 'ui' / 'community' / 'andrii-shramko.webp').exists()   # G6: no second copy of the binary
    text = ' '.join(root.text().split())
    for words in ('Author of Shramko Goggles Link and ShramkoGSFPV', 'Anything that helps puts you on the board',
                  'Good first issues', 'Discussions', 'How to contribute', 'Supporter', 'Contributor', 'Core'):
        assert words in text, words
    assert not any('data-when' in n.attrs for n in root.iter())       # usable in every state


def test_the_screen_icons_labels_and_no_remote_content():
    syms = symbols()
    root = parse(PAGE)
    for n in root.iter():
        if n.tag in ('button', 'summary'):
            assert has_icon(n) and n.text().strip(), n.attrs
        if n.tag == 'use':
            assert re.fullmatch(r'icons\.svg#([a-z0-9]+)', n.attrs['href']).group(1) in syms
    src = PAGE.read_text(encoding='utf-8')
    code = scripts(PAGE)
    names = set(re.findall(r"'([a-z0-9]+)'\]", re.search(r'const KIND = \{(.*?)\};', code, re.S).group(1)))
    names |= set(re.findall(r"'([a-z0-9]+)'", re.search(r'const IC = \{(.*?)\};', code).group(1)))
    assert names <= set(syms), names - set(syms)
    assert set(re.findall(r'\b([a-z_]+): \[', re.search(r'const KIND = \{(.*?)\};', code, re.S).group(1))) == set(
        js.COMMUNITY_KINDS)
    assert not re.search(r'https?:', re.sub(r'<!--.*?-->', '', src, flags=re.S))
    for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'window.open', 'location',
                 '<a ', 'fetch(', 'XMLHttpRequest'):
        assert word not in src, word
    # links go through community.open behind ggl.act; icon-only buttons get title + aria-label; the load shows progress
    assert 'ggl.act(btn, () => api.community.open(url))' in code
    assert "b.title = label; b.setAttribute('aria-label', label);" in code
    assert 'api.community.feed()' in code and "prog.show({text: ggl.t('community.loading_the_community_board')})" in code
    assert 'setTimeout(() => prog.show' in code and ', 500)' in code


def test_spec_bundles_the_lane_d_modules():
    spec = (ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    block = spec[spec.index('# --- lane D: gui modules/datas ---'):spec.index('# --- end lane D ---')]
    assert "hiddenimports += ['gui.sim', 'gui.community']" in block
    assert "(os.path.join(ROOT, 'gui', 'ui'), 'gui/ui')" in spec           # snapshot + photo ride with gui/ui


def test_the_feed_date_is_the_build_day_so_a_quiet_week_shows_nobody():
    """Review M1 (lead 26): `generated` was the newest contribution date, so a board three weeks old still read as
    'this week'. The weekly rebuild passes its own day; the week then has nobody in it."""
    d = bf.build(SAMPLE, None, dates={5: '2026-11-02'}, fallback='2026-11-01', generated='2026-12-20')
    d = cm.validate(d)
    assert d['generated'] == '2026-12-20' and cm.week_of(d) == ('2026-12-14', '2026-12-20')
    author, board, everyone, join = cm.view(d)
    assert board == [] and everyone


def test_build_feed_date_flag_and_check_ignores_the_build_day(tmp_path):
    out = tmp_path / 'community.json'
    assert bf.main(['--out', str(out), '--date', '2027-01-04']) == 0
    assert json.loads(out.read_text(encoding='utf-8'))['generated'] == '2027-01-04'
    assert bf.main(['--out', str(out), '--check']) == 0           # the day is not content
    with pytest.raises(SystemExit):
        bf.main(['--out', str(out), '--date', '04.01.2027'])


def test_a_person_with_only_a_sent_link_in_an_old_feed_is_not_listed():
    """Owner 04.12: sending a link is not a contribution; an old feed's 'recommendation'-only person drops out."""
    old = person('bob', kind='recommendation', date='2026-12-03')
    author, board, everyone, join = cm.view(cm.validate(data([person('alice'), old])))
    assert [e['login'] for e in everyone] == ['alice']
    assert 'bob' not in [b['login'] for b in board]


def test_the_forgotten_someone_note_with_contact_links(tmp_path):
    root = parse(PAGE)
    text = ' '.join(n.text() for n in root.iter() if n.attrs.get('id') == 'c-forgot')
    assert 'Did I forget someone?' in text and 'sorry in advance' in text and "I'll add you" in text.replace('&#39;', "'")
    btns = {n.attrs['data-link']: n for n in root.iter() if n.tag == 'button' and n.attrs.get('id') in ('c-author-li', 'c-disc2')}
    assert set(btns) == {'author_linkedin', 'discussions'}
    assert 'Write to Andrii on LinkedIn' in btns['author_linkedin'].text() and 'GitHub Discussions' in btns['discussions'].text()
    assert 'mailto:' not in PAGE.read_text(encoding='utf-8') and '@' not in PAGE.read_text(encoding='utf-8')
    a, opened = api(tmp_path, Get({}))
    assert a.open(cm.LINKS['author_linkedin'])['ok'] and opened == [cm.LINKS['author_linkedin']]
    assert a.open('https://www.linkedin.com/in/someone-else/')['error']['code'] == 'unknown'
