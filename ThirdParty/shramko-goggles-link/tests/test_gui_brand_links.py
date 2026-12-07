"""Lane gui-andrey (lead 26, 04.12): the owner's words in the 1.6.0 window.

Item 1: the brand says "by Shramko Team" (header, About); the window title stays "Shramko Goggles Link".
Item 2: every window link to our own sites carries the five UTM parameters, per button (gui/links.py).
No window, no goggles, no network: files are read as text, browsers are recording fakes.
"""
import json
import re
import urllib.parse
from pathlib import Path

import pytest

import gui.community as cm
import gui.jsapi as js
import gui.links as links
import gui.sim as sim
import shramko_goggles_link as sl

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / 'gui' / 'ui'
UTM = ('utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term')


def utm_of(url):
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    return {k: v for k, v in q.items() if k.startswith('utm_')}


def test_the_header_says_by_shramko_team():
    shell = (UI / 'shell.html').read_text(encoding='utf-8')
    assert '<small data-i18n="shell.by_shramko_team">by Shramko Team</small>' in shell   # u161-i18n: keyed
    assert '<b>Goggles Link</b>' in shell


def test_about_names_the_team_under_the_program_name():
    about = (UI / 'screens' / 'about.html').read_text(encoding='utf-8')
    assert 'by Shramko Team: Andrii Shramko and the community' in about
    assert about.index('<b>Shramko Goggles Link</b>') < about.index('by Shramko Team: Andrii Shramko')


def test_the_window_title_stays_the_program_name():
    host = (ROOT / 'gui' / 'host.py').read_text(encoding='utf-8')
    assert "webview.create_window('Shramko Goggles Link'," in host


def test_no_user_text_says_by_shramko_without_team():
    files = list(UI.rglob('*.html')) + list((ROOT / 'packaging').rglob('*.txt')) \
        + list((ROOT / 'packaging').rglob('*.iss')) + list((ROOT / 'packaging').rglob('*.nsi'))
    for path in files:
        text = path.read_text(encoding='utf-8', errors='replace')
        for m in re.finditer(r'\bby Shramko\b(?! Team)(?! Goggles Link)', text):
            line = text[:m.start()].count('\n') + 1
            raise AssertionError('%s:%d says "by Shramko" without "Team"' % (path.name, line))


# ---- item 2: UTM on every link to our own sites -------------------------------------------------------------------

@pytest.mark.parametrize('host', links.TAGGED_HOSTS)
def test_our_hosts_get_the_five_parameters_with_one_question_mark(host):
    url = links.tag('https://%s/en/x/' % host, 'help', 'faq_safety', version='1.6.0')
    assert url == ('https://%s/en/x/?utm_source=shramko_goggles_link&utm_medium=app&utm_campaign=help'
                   '&utm_content=faq_safety&utm_term=v1.6.0' % host)
    assert url.count('?') == 1


def test_an_existing_query_and_fragment_stay_correct_and_old_utm_is_replaced():
    url = links.tag('https://gsfpv.flyreelstudio.eu/en/fly/?scan=a%20b&utm_source=x&utm_term=old#top',
                    'gsfpv', 'sim_fly', version='1.6.0')
    p = urllib.parse.urlsplit(url)
    assert p.query.startswith('scan=a%20b&utm_source=shramko_goggles_link&') and p.fragment == 'top'
    assert url.endswith('#top') and url.count('?') == 1 and url.count('#') == 1
    assert {k: len(v) for k, v in utm_of(url).items()} == dict.fromkeys(UTM, 1)
    assert links.tag('https://gsfpv.flyreelstudio.eu', 'a', 'b', version='1.6.0').startswith(
        'https://gsfpv.flyreelstudio.eu/?utm_source=')


@pytest.mark.parametrize('url', [
    'https://github.com/AndriiShramko/shramko-goggles-link/discussions',
    'https://www.youtube.com/watch?v=1', 'http://gsfpv.flyreelstudio.eu/en/', 'https://flyreelstudio.eu/',
    'https://gsfpv.flyreelstudio.eu.evil.example/', 'https://user@gsfpv.flyreelstudio.eu/',
    'https://gsfpv.flyreelstudio.eu:8443/', 'https://evil.example/?next=https://gsfpv.flyreelstudio.eu/', '', None])
def test_other_hosts_and_odd_addresses_stay_unchanged(url):
    assert links.tag(url, 'community', 'board', version='1.6.0') == url


def test_the_version_is_the_programs_own():
    assert links.program_version() == sl.__version__
    assert utm_of(links.tag('https://gsfpv.flyreelstudio.eu/', 'a', 'b'))['utm_term'] == ['v' + sl.__version__]


def test_the_simulator_buttons_open_tagged_pages():
    opened = []
    a = sim.SimApi(None, None, opener=lambda u: opened.append(u) or True)
    for kind in js.SIM_LINK_KINDS:
        r = a.open(kind)
        assert r['ok'] and r['url'] == opened[-1]
        assert utm_of(opened[-1]) == {'utm_source': ['shramko_goggles_link'], 'utm_medium': ['app'],
                                      'utm_campaign': ['gsfpv'], 'utm_content': ['sim_' + kind],
                                      'utm_term': ['v' + sl.__version__]}


def test_community_links_to_our_sites_open_tagged_per_button_and_github_untouched(tmp_path):
    ours = 'https://gsfpv.flyreelstudio.eu/en/blog/review/'
    gh = 'https://github.com/AndriiShramko/shramko-goggles-link/pull/7'
    join_link = 'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/'
    feed = {'schema': 1, 'generated': '2026-12-04', 'review_hosts': ['flyreelstudio.eu'],
            'people': [{'login': 'alice', 'kinds': {'review': 1, 'code': 1},
                        'latest': [{'date': '2026-12-03', 'kind': 'review', 'what': 'A review', 'link': ours},
                                   {'date': '2026-12-02', 'kind': 'code', 'what': 'A fix', 'link': gh}]}],
            'join': [{'action': 'Read the page', 'how': 'x', 'link': join_link}]}
    snap = tmp_path / 'snap.json'
    snap.write_text(json.dumps(feed), encoding='utf-8')
    opened = []
    a = cm.CommunityApi(None, None, get=lambda *a: (_ for _ in ()).throw(TimeoutError()), cache_dir=tmp_path,
                        snapshot=snap, opener=lambda u: opened.append(u) or True)
    assert a.feed()['source'] == 'snapshot'
    r = a.open(ours)
    assert r['ok'] and r['url'] == opened[-1] and opened[-1].startswith(ours + '?')
    assert utm_of(opened[-1])['utm_campaign'] == ['community'] and utm_of(opened[-1])['utm_content'] == ['board']
    assert a.open(join_link)['ok'] and utm_of(opened[-1])['utm_content'] == ['join_read_the_page']
    assert a.open(gh) == js.ok(url=gh) and opened[-1] == gh
    assert a.open(cm.LINKS['discussions']) == js.ok(url=cm.LINKS['discussions'])
    assert a.open(opened[0])['error']['code'] == 'unknown'          # a tagged address is not a link of the data


def test_every_window_module_that_names_our_sites_tags_them():
    """A literal address of our sites in a window module is either tagged through gui/links.py or one of the two
    named exceptions (the DeoVR count GET of gui/goggles.py is counted on the server; gui/links.py itself)."""
    for path in sorted((ROOT / 'gui').glob('*.py')):
        if path.name in ('links.py', 'goggles.py'):
            continue
        src = path.read_text(encoding='utf-8')
        if any(h in src for h in links.TAGGED_HOSTS):
            assert 'from gui import links' in src and 'utm.tag(' in src, path.name
