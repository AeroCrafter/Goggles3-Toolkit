"""The owner's UI rules U1-U4 (review-24/gui-train-plan.md section 13), checked on the window's files without a
browser and without a window: icons, labels, state-driven blocks of Home, numbers only while the picture runs,
nothing external, no HTML string injection, the progress component's contract."""
import json
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / 'gui' / 'ui'
SHELL = UI / 'shell.html'
SCREENS = UI / 'screens'
HOME = SCREENS / 'home.html'
LANE_A = [SHELL] + [SCREENS / f for f in ('home.html', 'picture.html', 'diagnostics.html', 'faq.html', 'about.html')]
STATES = ('checking', 'nogoggles', 'ready', 'starting', 'waiting', 'picture', 'stopping', 'ended', 'error')
ICONS = ('home', 'goggles', 'video360', 'report', 'more', 'play', 'stop', 'cancel', 'check', 'warn', 'error', 'info',
         'usb', 'monitor', 'latency', 'fps', 'dropped', 'temp', 'battery', 'logs', 'help', 'external', 'settings',
         'refresh')
VOID = {'meta', 'link', 'img', 'br', 'hr', 'input', 'wbr', 'area', 'base', 'col', 'embed', 'source', 'track'}
SVG_NS = '{http://www.w3.org/2000/svg}'


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.children, self.data = tag, dict(attrs), parent, [], []

    def iter(self):
        yield self
        for c in self.children:
            yield from c.iter()

    def cls(self):
        return (self.attrs.get('class') or '').split()

    def chain(self):
        n = self
        while n is not None:
            yield n
            n = n.parent

    def text(self):
        if self.tag in ('svg', 'script', 'style'):
            return ''
        return ''.join(self.data) + ''.join(c.text() for c in self.children)


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.cur = Node('#root', {}, None)

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.children.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.data.append(data)


def parse(path):
    t = Tree()
    t.feed(path.read_text(encoding='utf-8'))
    t.close()
    return t.root


def shown_in(node, state):
    """CSS of the shell: an element shows in `state` only if it and every ancestor with data-when list the state."""
    return all(state in n.attrs['data-when'].split() for n in node.chain() if 'data-when' in n.attrs)


def has_icon(node):
    return any(n.tag == 'svg' and 'i' in n.cls() and any(u.tag == 'use' for u in n.iter()) for n in node.iter())


def symbols():
    tree = ET.parse(UI / 'icons.svg')
    return {s.get('id'): s for s in tree.getroot().iter(SVG_NS + 'symbol')}


def scripts(path):
    src = re.sub(r'<!--.*?-->', '', path.read_text(encoding='utf-8'), flags=re.S)
    return '\n'.join(re.findall(r'<script>(.*?)</script>', src, flags=re.S))


# ---- U2 icons ---------------------------------------------------------------------------------------------------

def test_the_sprite_has_every_icon_of_the_plan_drawn_on_the_24px_grid_in_currentcolor():
    syms = symbols()
    assert not set(ICONS) - set(syms), 'missing icons'
    root = ET.parse(UI / 'icons.svg').getroot()
    assert not list(root.iter(SVG_NS + 'script')) and not list(root.iter(SVG_NS + 'image'))
    for name, s in syms.items():
        assert s.get('viewBox') == '0 0 24 24', name
        assert s.get('stroke') == 'currentColor' and s.get('fill') == 'none', name
        for e in s.iter():
            assert e.get('fill') in (None, 'none', 'currentColor'), name
            assert e.get('stroke') in (None, 'currentColor'), name
            assert not any(k.endswith('href') for k in e.attrib), name


def test_every_use_names_an_existing_symbol():
    syms = symbols()
    uses = 0
    for path in [SHELL] + sorted(SCREENS.glob('*.html')):
        for n in parse(path).iter():
            if n.tag == 'use':
                uses += 1
                m = re.fullmatch(r'icons\.svg#([A-Za-z0-9_-]+)', n.attrs.get('href') or '')
                assert m and m.group(1) in syms, (path.name, n.attrs)
    assert uses >= 40
    # the shell's state pill switches its icon by name: every name it can set exists
    pill = re.search(r'const PILL = \{(.*?)\};', scripts(SHELL), flags=re.S).group(1)
    names = set(re.findall(r"\[\s*'[^']*',\s*'([a-z0-9]+)',", pill))
    assert names and names <= set(syms), names - set(syms)


@pytest.mark.parametrize('path', LANE_A, ids=lambda p: p.name)
def test_every_nav_item_button_and_tile_has_an_icon_and_a_label(path):
    for n in parse(path).iter():
        if not (n.tag in ('button', 'summary') or 'data-nav' in n.attrs or 'stat' in n.cls()):
            continue
        what = (path.name, n.tag, n.attrs.get('id') or n.attrs.get('data-nav') or n.text().strip())
        assert has_icon(n), what
        if not n.text().strip():
            assert n.attrs.get('aria-label') and n.attrs.get('title'), what


# ---- U1 app icon ------------------------------------------------------------------------------------------------

def test_the_app_icon_is_the_sidebar_logo_and_the_page_icon():
    root = parse(SHELL)
    assert (ROOT / 'packaging' / 'icon' / 'shramko-goggles-link.png').is_file()
    links = [n for n in root.iter() if n.tag == 'link' and n.attrs.get('rel') == 'icon']
    assert [n.attrs.get('href') for n in links] == ['shramko-goggles-link.png']
    brand = next(n for n in root.iter() if 'brand' in n.cls())
    assert [n.attrs.get('src') for n in brand.iter() if n.tag == 'img'] == ['shramko-goggles-link.png']


# ---- U3 show only what is usable now ----------------------------------------------------------------------------

def test_the_shell_hides_by_state_with_css_for_every_known_state():
    src = SHELL.read_text(encoding='utf-8')
    for s in STATES:
        assert f'body[data-state="{s}"] [data-when]:not([data-when~="{s}"])' in src, s
    js = scripts(SHELL)
    m = re.search(r'const STATES = \[([^\]]*)\]', js)
    assert m and tuple(re.findall(r"'([a-z]+)'", m.group(1))) == STATES
    assert 'document.body.dataset.state = s' in js
    assert '<body data-state="checking">' in src


def test_nav_shows_four_places_and_the_rest_under_more():
    root = parse(SHELL)
    side = next(n for n in root.iter() if n.attrs.get('id') == 'side')
    top = [c.attrs['data-nav'] for c in side.children if 'data-nav' in c.attrs]
    group = next(c for c in side.children if 'data-moregroup' in c.attrs)
    more = [c.attrs['data-nav'] for c in group.children if 'data-nav' in c.attrs]
    # lane D (lead 25): Simulator, Community; u161-ux S2 item 1: Report a problem is the bar's button, not a menu item
    main = ['home', 'goggles', 'video360', 'sim', 'community']
    assert top == main
    assert more == ['picture', 'diag', 'faq', 'about']
    assert 'hidden' in group.attrs
    assert any('data-more' in c.attrs and c.attrs.get('aria-expanded') == 'false' for c in side.children)
    m = json.loads((UI / 'manifest.json').read_text(encoding='utf-8'))
    assert [s['id'] for s in m['screens'] if s['nav'] == 'main'] == main
    assert sorted(s['id'] for s in m['screens'] if s['nav'] == 'more') == sorted(more)
    assert [s['id'] for s in m['screens'] if s['nav'] == 'bar'] == ['report']


def test_every_home_block_has_data_when_with_known_states_only():
    root = parse(HOME)
    blocks = [c for c in root.children if c.tag not in ('style', 'script')]
    assert len(blocks) >= 7
    for b in blocks:
        assert b.attrs.get('data-when'), (b.tag, b.attrs)
    for path in LANE_A:
        for n in parse(path).iter():
            if 'data-when' in n.attrs:
                words = n.attrs['data-when'].split()
                assert words and set(words) <= set(STATES), (path.name, n.attrs)
    for s in STATES:
        assert any(shown_in(b, s) for b in blocks), s


def _buttons(root, state):
    """Buttons a state shows; the update banner (#home-update, hidden until update.state() says newer, lane
    gui-andrey) is pinned by tests/test_gui_update.py."""
    return sorted(n.attrs.get('id') for n in root.iter() if n.tag == 'button' and shown_in(n, state)
                  and not any(a.attrs.get('id') == 'home-update' for a in n.chain()))


def _progress(root, state):
    return any(n.attrs.get('data-progress') == 'status' and shown_in(n, state) for n in root.iter())


def test_home_shows_exactly_what_each_state_allows():
    root = parse(HOME)
    assert _buttons(root, 'checking') == [] and _buttons(root, 'nogoggles') == []
    nog = ' '.join(c.text() for c in root.children if c.tag == 'div' and shown_in(c, 'nogoggles')
                   and 'hidden' not in c.attrs)
    assert 'Plug' in nog and 'turn them on' in nog
    assert _buttons(root, 'ready') == ['home-goggles', 'home-start']   # U5: one of them, by the device's path
    assert _buttons(root, 'starting') == _buttons(root, 'waiting') == ['home-cancel']
    assert _buttons(root, 'stopping') == []
    for s in ('starting', 'waiting', 'stopping'):
        assert _progress(root, s), s
    for s in ('checking', 'nogoggles', 'ready', 'picture', 'ended', 'error'):
        assert not _progress(root, s), s
    assert _buttons(root, 'picture') == ['home-stop']
    assert any(n.tag == 'summary' and shown_in(n, 'picture') for n in root.iter())
    assert _buttons(root, 'ended') == ['home-again', 'home-end-report']
    assert _buttons(root, 'error') == ['home-err-report', 'home-retry']
    # the result sentence of ended / error is one element each ("Stopped" once)
    for s, ident in (('ended', 'home-end-text'), ('error', 'home-err-text')):
        texts = [n for n in root.iter() if n.tag == 'b' and shown_in(n, s)]
        assert [n.attrs.get('id') for n in texts] == [ident], s


def test_numbers_and_latency_show_only_while_the_picture_runs():
    root = parse(HOME)
    tiles = [n for n in root.iter() if 'stat' in n.cls()]
    assert len(tiles) >= 5
    for s in STATES:
        if s != 'picture':
            assert not any(shown_in(t, s) for t in tiles), s
    in_details = {t.attrs.get('id') or t.children[0].attrs.get('id') for t in tiles
                  if any(a.tag == 'details' for a in t.chain())}
    key = [t.children[0].attrs.get('id') for t in tiles if not any(a.tag == 'details' for a in t.chain())]
    assert key == ['hs-fps', 'hs-lat', 'hs-dropped'] and len(in_details) == len(tiles) - 3
    js = scripts(HOME)
    assert "if (!s || ggl.state !== 'picture') return;" in js       # late stats never refill hidden tiles
    assert js.count('clearNumbers()') >= 3                           # cleared on start, stop and session end


# ---- nothing external, no HTML strings --------------------------------------------------------------------------

ALLOWED_URLS = {'http://www.w3.org/2000/svg'}


@pytest.mark.parametrize('path', LANE_A + [UI / 'icons.svg', UI / 'manifest.json'], ids=lambda p: p.name)
def test_no_external_url_in_lane_a_files(path):
    src = path.read_text(encoding='utf-8')
    assert set(re.findall(r'https?://[^\s"\'<>)]+', src)) <= ALLOWED_URLS, path.name


def test_no_screen_loads_anything_from_outside():
    for path in [SHELL] + sorted(SCREENS.glob('*.html')):
        src = path.read_text(encoding='utf-8')
        bad = re.findall(r'''(?:src|href)\s*=\s*["']\s*(?:https?:)?//|url\(\s*["']?\s*(?:https?:)?//|@import|'''
                         r'''fetch\(\s*["'`]\s*(?:https?:)?//''', src, flags=re.I)
        assert not bad, (path.name, bad)


@pytest.mark.parametrize('path', LANE_A, ids=lambda p: p.name)
def test_no_html_string_injection(path):
    src = path.read_text(encoding='utf-8')
    for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
        assert word not in src, (path.name, word)


def test_the_screen_loader_parses_and_moves_every_node():
    js = scripts(SHELL)
    assert "new DOMParser().parseFromString('<!DOCTYPE html><body>' + await r.text(), 'text/html')" in js
    # the live childNodes list is copied before nodes are moved out of it (else every second node is lost)
    assert js.index('const nodes = Array.from(doc.body.childNodes);') < js.index('sec.replaceChildren(...nodes')
    assert "document.createElement('script')" in js and 'n.textContent = old.textContent' in js


# ---- U4 progress ------------------------------------------------------------------------------------------------

def test_the_progress_component_answers_a_click_at_once_and_counts_seconds():
    js = scripts(SHELL)
    m = re.search(r'const PRESS_MS = (\d+);', js)
    assert m and int(m.group(1)) <= 500
    act = js[js.index('ggl.act = function'):]
    act = act[:act.index('\n  };')]
    # pressed and disabled in the click's own turn, before any timer
    assert act.index('btn.disabled = true') < act.index('setTimeout(')
    assert "btn.classList.add('pressed')" in act and 'opts.progress' in act
    prog = js[js.index('ggl.progress = function'):js.index('ggl.act = function')]
    for key in ('d.step_n', 'd.steps_total', 'd.since', 'd.usual_s', 'd.hint'):
        assert key in prog, key
    assert "ggl.t('shell.step_of', {n: c.n, total: c.total})" in js and 'fmtSec(sec)' in js   # u161-i18n
    assert re.search(r"const HINT = '[^']+';", js)
    # the shell fills every status progress block from the 'status' event's step fields
    assert re.search(r"p\.step \|\| p\.text", js) and 'step_n: p.step_n' in js and 'since: p.since' in js
    # every action button of lane A's screens goes through ggl.act
    for path in LANE_A[1:]:
        s = scripts(path)
        # data reads on load are not buttons: about(), and u161-quality's quality_plan (the Quality screen's numbers)
        assert s.count('ggl.act(') >= (s.count("api.home.") - s.count('api.home.about()')
                                       - s.count('api.home.quality_plan(')), path.name
        # n1 (review 29): quality_plan is a data read only while it stays inside the Quality screen's load()
        if s.count('api.home.quality_plan('):
            load = s[s.index('function load(){'):]
            load = load[:load.index('\n  }\n')]
            assert path.name == 'picture.html' and load.count('api.home.quality_plan(') == s.count(
                'api.home.quality_plan('), path.name
