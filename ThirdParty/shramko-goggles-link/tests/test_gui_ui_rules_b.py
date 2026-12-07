"""Lane B screens (Goggles, 360 video) under the owner's UI rules U2-U4 (review-24/gui-train-plan.md section 13),
checked on the files without a browser and without a window: icons and labels, blocks by window state and by the
row in use, numbers only while the picture runs, every action through the shared progress, nothing external, no
HTML strings. Helpers come from lane A's tests/test_gui_ui_rules.py (same parser, same CSS rule)."""
import re

import pytest

from test_gui_ui_rules import SCREENS, STATES, has_icon, parse, scripts, shown_in, symbols

GOGGLES = SCREENS / 'goggles.html'
VIDEO = SCREENS / 'video360.html'
B = [GOGGLES, VIDEO]
RUN = ('starting', 'waiting', 'picture', 'stopping')
ALLOWED_URLS = {'http://www.w3.org/2000/svg'}
STARTS = r'api\.(?:goggles\.(?:start_bridge|n3_report|watch_web360|play360)|home\.stop)\('


def _hidden(node):
    """Hidden by the static `hidden` attribute (the script shows it only for its row or its session)."""
    return any('hidden' in n.attrs for n in node.chain())


def _locked(n, state):
    """u161-ux S2 item 7 (owner 05.12): a control in fieldset[data-lock] stays visible while a session runs, but the
    shell disables the fieldset then: shown, not usable."""
    return state in ('starting', 'waiting', 'picture', 'stopping') and any(
        a.tag == 'fieldset' and 'data-lock' in a.attrs for a in n.chain())


def _buttons(root, state, with_script=False):
    return sorted(n.attrs.get('id') for n in root.iter()
                  if n.tag == 'button' and shown_in(n, state) and (with_script or not _hidden(n))
                  and not _locked(n, state))


def _by_id(root, ident):
    return next(n for n in root.iter() if n.attrs.get('id') == ident)


def _text_shown(root, state):
    return ' '.join(''.join(n.data) for n in root.iter()
                    if n.tag not in ('script', 'style') and shown_in(n, state) and not _hidden(n))


# ---- U2 icons ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('path', B, ids=lambda p: p.name)
def test_every_button_summary_and_tile_has_an_icon_and_a_label(path):
    seen = 0
    for n in parse(path).iter():
        if not (n.tag in ('button', 'summary') or 'stat' in n.cls()):
            continue
        seen += 1
        what = (path.name, n.tag, n.attrs.get('id') or n.text().strip())
        assert has_icon(n), what
        if not n.text().strip():
            assert n.attrs.get('aria-label') and n.attrs.get('title'), what
    assert seen >= 5


@pytest.mark.parametrize('path', B, ids=lambda p: p.name)
def test_icons_set_by_the_script_exist_and_come_from_one_list(path):
    js = scripts(path)
    m = re.search(r'const IC = \{([^}]*)\};', js)
    names = set(re.findall(r":\s*'([a-z0-9]+)'", m.group(1)))
    assert names and names <= set(symbols()), names - set(symbols())
    # no icon name outside IC: icon(name) / setIcon(el, name) never get a string literal as the name
    assert not re.search(r"\bicon\(\s*'", js)
    assert not re.search(r"setIcon\((?:[^,()]|\([^()]*\))*,\s*[^)]*'", js)
    assert js.count('setIcon(') >= 3


# ---- U3 show only what is usable now ----------------------------------------------------------------------------

@pytest.mark.parametrize('path', B, ids=lambda p: p.name)
def test_every_block_has_data_when_with_known_states_only(path):
    root = parse(path)
    blocks = [c for c in root.children if c.tag == 'div']
    assert len(blocks) >= 4
    for b in blocks:
        if 'data-lock' in ' '.join(' '.join(x.attrs) for x in b.iter()):
            continue     # u161-ux S2 item 7: a block with locked settings shows in every state (disabled while running)
        assert b.attrs.get('data-when'), (path.name, b.attrs)
    for n in root.iter():
        if 'data-when' in n.attrs:
            words = n.attrs['data-when'].split()
            assert words and set(words) <= set(STATES), (path.name, n.attrs)
    for s in STATES:
        assert any(shown_in(b, s) and not _hidden(b) for b in blocks), s


def test_goggles_screen_shows_per_state_only_what_can_be_used():
    root = parse(GOGGLES)
    assert _buttons(root, 'checking') == ['gg-refresh']
    for s in ('nogoggles', 'ready', 'ended', 'error'):
        assert _buttons(root, s) == ['gg-refresh'], s                    # boxes wait for a row
        reach = _buttons(root, s, with_script=True)
        assert {'gg-bridge', 'gg-n3', 'gg-home', 'gg-refresh'} <= set(reach), s
    assert 'gg-endreport' in _buttons(root, 'error', with_script=True)
    assert 'gg-endreport' not in _buttons(root, 'ready', with_script=True)
    for s in ('starting', 'waiting'):
        assert _buttons(root, s, with_script=True) == ['gg-cancel'], s
    assert _buttons(root, 'picture', with_script=True) == ['gg-stop']
    assert _buttons(root, 'stopping', with_script=True) == []
    # the risk box with its Start, the N3 box, the Goggles 3 pointer: hidden until their row is the row in use,
    # never in checking or while a session runs
    for box in ('gg-g3box', 'gg-nobox'):
        n = _by_id(root, box)
        assert 'hidden' in n.attrs and n.attrs['data-when'] == 'nogoggles ready ended error', box
    # u161-ux S2 item 7: the risk box and the N3 box stay visible (locked) while a session runs
    for box in ('gg-bridgebox', 'gg-n3box'):
        n = _by_id(root, box)
        assert 'hidden' in n.attrs and 'data-when' not in n.attrs, box
        assert all(_locked(b, 'picture') for b in n.iter() if b.tag == 'button'), box
    assert 'gg-bridge' in {b.attrs.get('id') for b in _by_id(root, 'gg-bridgebox').iter()}
    assert 'gg-risk' in {b.attrs.get('id') for b in _by_id(root, 'gg-bridgebox').iter()}
    assert 'gg-n3' in {b.attrs.get('id') for b in _by_id(root, 'gg-n3box').iter()}
    js = scripts(GOGGLES)
    assert "$('gg-bridgebox').hidden = !(cur && cur.path === 'bridge');" in js
    assert "$('gg-n3box').hidden = !(cur && cur.code === N3);" in js and "const N3 = 'zv300';" in js
    assert "cur = devs.find(d => d.selected) || (devs.length === 1 ? devs[0] : null);" in js
    # the Start stays disabled without the tick and while anything runs
    # u161-ux S1: the tick only for a Goggles 2 (risk); an Integra row (risk false) has no box
    assert "$('gg-bridge').disabled = (boxed && !$('gg-risk').checked) || !idle;" in js
    assert "const boxed = !(cur && cur.path === 'bridge' && cur.risk === false);" in js
    assert "$('gg-n3').disabled = !$('gg-n3ack').checked || !idle;" in js


def test_video360_screen_shows_per_state_only_what_can_be_used():
    root = parse(VIDEO)
    assert _buttons(root, 'checking', True) == [] and _buttons(root, 'nogoggles', True) == []
    assert 'Plug' in _text_shown(root, 'nogoggles')
    for s in ('ready', 'ended', 'error'):
        assert _buttons(root, s) == ['v-deovr', 'v-play', 'v-urlgo', 'v-yt'], s
    assert _buttons(root, 'error', True) == ['v-deovr', 'v-endreport', 'v-play', 'v-urlgo', 'v-yt']
    for s in ('starting', 'waiting'):
        assert _buttons(root, s, True) == ['v-cancel'], s
    # u161-ux S1: the site buttons also while a picture runs (switch on a Goggles 3, flat page without head tracking)
    assert _buttons(root, 'picture', True) == ['v-deovr', 'v-stop', 'v-urlgo', 'v-yt']
    assert _buttons(root, 'stopping', True) == []
    # the 360 session's own controls (head direction, field of view, Details) only while it runs
    for ident in ('v-posebox', 'v-yaw', 'v-pitch', 'v-fovtile', 'v-details'):
        n = _by_id(root, ident)
        assert [s for s in STATES if shown_in(n, s)] == ['picture'], ident
    js = scripts(VIDEO)
    assert "$('v-posebox').hidden = !mine; $('v-details').hidden = !mine;" in js
    assert "if (!p || p.yaw == null || ggl.state !== 'picture' || MINE.indexOf(kind) < 0) return;" in js


@pytest.mark.parametrize('path', B, ids=lambda p: p.name)
def test_numbers_only_while_the_picture_runs(path):
    root = parse(path)
    tiles = [n for n in root.iter() if 'stat' in n.cls()]
    for s in STATES:
        if s != 'picture':
            assert not any(shown_in(t, s) for t in tiles), s
            assert not re.search(r'\b(ms|fps|latency|p95|dropped|yaw|pitch)\b', _text_shown(root, s), flags=re.I), s


@pytest.mark.parametrize('path', B, ids=lambda p: p.name)
def test_the_end_is_one_sentence_and_the_next_action(path):
    root = parse(path)
    pre = 'gg' if path == GOGGLES else 'v'
    end = _by_id(root, pre + '-end')
    assert end.attrs['data-when'] == 'ended error' and 'hidden' in end.attrs
    assert [n.attrs.get('id') for n in end.iter() if n.tag == 'b'] == [pre + '-endtext']
    report = _by_id(root, pre + '-endreport')
    assert report.attrs.get('data-nav') == 'report' and any(n is end for n in report.chain())
    js = scripts(path)
    assert "const bad = p.clean === false || ggl.state === 'error';" in js
    assert "$('%s-endnext').hidden = !bad;" % pre in js


# ---- U4 progress ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('path', B, ids=lambda p: p.name)
def test_every_action_goes_through_the_shared_progress_until_the_status_takes_over(path):
    root = parse(path)
    js = scripts(path)
    calls = [m.start() for m in re.finditer(STARTS, js)]
    assert len(calls) >= 3
    for at in calls:
        before = js[max(0, at - 160):at]
        assert 'begin(' in before or 'ggl.act(' in before or 'function watch' in before, js[at - 160:at + 40]
    body = js[js.index('function begin('):]
    body = body[:body.index('\n  }\n')]
    assert 'ggl.act(btn' in body and 'progress: $(prog)' in body and 'keep: true' in body
    # progress until the status moves (u161-ux S1, video360: a flat page answer with a note does not wait for it)
    assert ('(r && r.ok && moves === m0) ? moved(r) : r' in body
            or '(r && r.ok && !r.note && moves === m0) ? moved(r) : r' in body)
    assert 'if (IDLE.indexOf(s) < 0) { moves++; if (wake) wake(); }' in js
    # the session card: the shell's status progress while starting, waiting and stopping only
    prog = [n for n in root.iter() if n.attrs.get('data-progress') == 'status']
    assert len(prog) == 1
    assert [s for s in STATES if shown_in(prog[0], s)] == ['starting', 'waiting', 'stopping']
    # each start's own progress block sits next to its button, empty and hidden until ggl.act fills it
    for ident in re.findall(r"begin\([^,]+, '([a-z0-9-]+)'", js):
        n = _by_id(root, ident)
        assert 'hidden' in n.attrs and not n.children and not ''.join(n.data).strip(), ident


# ---- nothing external, no HTML strings --------------------------------------------------------------------------

@pytest.mark.parametrize('path', B, ids=lambda p: p.name)
def test_no_external_url_and_no_html_strings(path):
    src = path.read_text(encoding='utf-8')
    assert set(re.findall(r'https?://[^\s"\'<>)]+', src)) <= ALLOWED_URLS
    for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
        assert word not in src, word
