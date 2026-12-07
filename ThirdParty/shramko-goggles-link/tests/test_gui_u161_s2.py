"""u161-ux S2 (train 1.6.1), items 1, 6-9: the bar of every screen (Start/Stop of the one session, Report a problem,
Build it with us), the clickable red status line, Quality instead of Picture, settings visible but disabled while a
stream runs, the Build it with us panel and its prompt. Checked on the window's files and the Python API, without a
window and without goggles (the owner's words: C:/dev/ggl-wt/review-27/ux/s2-additions.md)."""
import json
import re
import urllib.parse

import pytest

from gui import community
from gui import jsapi as js
from test_gui_ui_rules import HOME, SCREENS, SHELL, STATES, UI, parse, scripts, shown_in

RUNNING = ('starting', 'waiting', 'picture', 'stopping')
REPO = 'https://github.com/AndriiShramko/shramko-goggles-link'


def _by_id(root, ident):
    return next(n for n in root.iter() if n.attrs.get('id') == ident)


def _manifest():
    return json.loads((UI / 'manifest.json').read_text(encoding='utf-8'))


# ---- item 8: one bar on every screen ------------------------------------------------------------------------------

def test_the_bar_sits_above_every_screen_and_shows_in_every_state():
    root = parse(SHELL)
    main = next(n for n in root.iter() if n.tag == 'main')
    kids = [c for c in main.children]
    bar = _by_id(root, 'topbar')
    assert kids[0] is bar                                   # first in <main>: above whatever screen is on
    assert all(c.tag == 'section' for c in kids[1:]) and len(kids[1:]) == len(_manifest()['screens'])
    for ident in ('bar-run', 'bar-report', 'bar-build'):
        b = _by_id(root, ident)
        assert b.tag == 'button' and any(a is bar for a in b.chain())
        assert all(shown_in(b, s) for s in STATES), ident    # no data-when: never hidden by the window state
    assert 'data-report' in _by_id(root, 'bar-report').attrs and 'data-build' in _by_id(root, 'bar-build').attrs
    assert _by_id(root, 'bar-report').text().strip() == 'Report a problem'
    assert _by_id(root, 'bar-build').text().strip() == 'Build it with us'


def test_the_bar_start_stop_follows_the_session_and_uses_homes_one_path():
    src = scripts(SHELL)
    assert "const RUNNING = ['starting', 'waiting', 'picture', 'stopping'];" in src
    # Start when idle, Stop when running, disabled with a spinner while starting / stopping
    assert "b.dataset.run = running ? 'stop' : 'start';" in src
    assert "const wait = s === 'checking' || s === 'starting' || s === 'stopping';" in src
    # u161-ux S2 r1/r2 (review 28 A1, B1): plus the guard, which only delays a Start (never a shown Stop)
    assert "b.disabled = pending || wait || s === 'nogoggles' || (!running && now() < guardUntil);" in src
    assert 'runButton(s);' in src.split('function setState', 1)[1].split('ggl.emit(', 1)[0]
    # one press = one call: the pending guard, then ggl.start / ggl.stop, which are Home's start and stop
    click = src.split("$('bar-run').addEventListener('click'", 1)[1].split('});', 1)[0]
    assert 'if (pending || b.disabled) return;' in click and 'if (!stop && now() < guardUntil) return;' in click
    assert 'pending = true' in click
    assert "(stop ? ggl.stop(b) : ggl.start(b))" in click
    start = src.split('ggl.start = function(btn){', 1)[1].split('};', 1)[0]
    assert start.count('ggl.act(btn') == 1 and start.count('api.home.start(') == 1
    assert "api.home.start({preset: ggl.prefs.preset || null, goggles: g})" in start
    assert "ggl.stop = function(btn){ return ggl.act(btn, () => ggl.ready.then(api => api.home.stop())); };" in src
    home = scripts(HOME)
    assert 'api.home.start(' not in home and 'api.home.stop(' not in home     # Home has no second start path
    assert home.count('ggl.start(btn)') == 1 and home.count('ggl.stop(btn)') == 1


# ---- item 1: Report a problem, the clickable red line ---------------------------------------------------------------

def test_report_is_the_bar_button_not_a_menu_item():
    root = parse(SHELL)
    side = _by_id(root, 'side')
    assert not [n for n in side.iter() if n.attrs.get('data-nav') == 'report']
    report = next(s for s in _manifest()['screens'] if s['id'] == 'report')
    assert report['nav'] == 'bar'


def test_report_opens_with_the_current_screen_and_the_last_error():
    src = scripts(SHELL)
    click = src.split("document.addEventListener('click', e => {", 1)[1]
    assert click.index("closest('[data-report]')") < click.index("closest('[data-nav]')")   # report first
    rep = src.split('ggl.report = function(){', 1)[1].split('\n  };', 1)[0]
    assert 'screen: labels[screenNow] || screenNow, error: lastError' in rep
    assert rep.index("ggl.go('report')") < rep.index("ggl.emit('report_open', ctx)")
    assert "if (s === 'error') lastError = p.text_en || p.text || lastError;" in src
    page = scripts(SCREENS / 'report.html')
    on = page.split("ggl.on('report_open'", 1)[1].split('});', 1)[0]
    assert "'On the ' + (ctx.screen || 'Home') + ' screen.'" in on and "' Last error: ' + ctx.error" in on
    assert "build($('rp-build'), ctx.error ? 'error' : 'user')" in on


def test_the_red_problem_line_is_clickable():
    src = scripts(SHELL)
    assert "$('statuspill').classList.toggle('clickable', bad);" in src
    assert "$('statuspill').addEventListener('click', () => { if (ggl.state === 'error') ggl.report(); });" in src
    assert '#statuspill.clickable{cursor:pointer' in SHELL.read_text(encoding='utf-8')


# ---- items 6, 7: Quality, settings visible but disabled ----------------------------------------------------------

def test_picture_is_called_quality_everywhere_the_person_reads_it():
    pic = next(s for s in _manifest()['screens'] if s['id'] == 'picture')
    assert pic['label'] == 'Quality'
    nav = next(n for n in parse(SHELL).iter() if n.attrs.get('data-nav') == 'picture')
    assert nav.text().strip() == 'Quality'
    root = parse(SCREENS / 'picture.html')
    assert [n.text() for n in root.iter() if n.tag == 'h1'] == ['Quality']
    words = ' '.join(n.text() for n in root.iter() if n.tag not in ('style', 'script'))
    assert 'Picture' not in words


def test_quality_choices_stay_visible_and_disabled_while_a_stream_runs():
    root = parse(SCREENS / 'picture.html')
    chips = [n for n in root.iter() if 'data-preset' in n.attrs]
    assert len(chips) == 4
    for c in chips:
        assert all(shown_in(c, s) for s in STATES)           # never hidden (owner: "the buttons must still be visible")
        assert any(a.tag == 'fieldset' and 'data-lock' in a.attrs for a in c.chain())
    note = next(n for n in root.iter() if 'locknote' in n.cls())
    assert note.text().strip() == 'Stop the stream to change these.'
    src = scripts(SHELL)
    assert "document.querySelectorAll('fieldset[data-lock]').forEach(f => { f.disabled = RUNNING.indexOf(s) >= 0; });" in src
    assert 'locks(s);' in src.split('function setState', 1)[1] and 'locks(ggl.state);' in src.split('go(id){', 1)[1].split('},', 1)[0]
    css = SHELL.read_text(encoding='utf-8')
    assert 'fieldset.lock[disabled] .locknote{display:flex}' in css and 'fieldset.lock .locknote{display:none' in css


# ---- item 9: Build it with us --------------------------------------------------------------------------------------

def test_the_panel_has_the_heading_the_line_three_doors_and_the_small_print():
    root = parse(SHELL)
    panel = _by_id(root, 'build')
    text = ' '.join(panel.text().split())
    assert 'Shramko Goggles Link is open source. Anyone can make it better' in text
    assert 'Fix it with your own AI assistant. The maintainer reviews every change twice' in text
    assert 'I write code' in text and "I don't code, but I have an AI (ChatGPT, Claude, Gemini, Copilot" in text
    assert 'I have an idea' in text
    assert "No obligation. Changes never reach other people's goggles without two safety reviews and a live test." in text
    doors = [n.attrs['data-door'] for n in panel.iter() if 'data-door' in n.attrs]
    assert doors == ['contributing', 'good_first', 'roadmap', 'start_here', 'ideas']
    assert tuple(doors) == community.BUILD_DOORS
    assert _by_id(root, 'build-copy').text().strip() == 'Copy prompt'
    src = scripts(SHELL)
    # every door through community.open (the browser); the window itself never navigates
    assert 'api.community.open(url)' in src and 'window.open' not in src and 'location.href' not in src


def test_the_doors_are_the_projects_github_pages_and_open_through_the_safe_path(tmp_path):
    opened = []
    api = community.CommunityApi(None, None, cache_dir=tmp_path, opener=lambda u: opened.append(u) or True)
    r = api.build_with_us('')
    assert r['ok'] and set(r['links']) == set(community.BUILD_DOORS)
    for door, url in r['links'].items():
        p = urllib.parse.urlsplit(url)
        assert p.scheme == 'https' and p.netloc == 'github.com', door
        assert url.startswith(REPO + '/'), door
        assert api.open(url) == js.ok(url=url)             # GitHub: opened unchanged, no UTM
    assert r['links']['roadmap'].endswith('/discussions/18') and r['links']['start_here'].endswith('/discussions/55')
    assert r['links']['contributing'].endswith('/CONTRIBUTING.md')
    assert opened == [r['links'][d] for d in r['links']]
    assert api.open('https://example.com/')['ok'] is False


def test_the_prompt_has_the_repo_agents_md_and_the_version_and_nothing_personal(monkeypatch):
    monkeypatch.setattr(community.utm, 'program_version', lambda: '1.6.1')
    api = community.CommunityApi(None, None)
    blank = api.build_with_us('')['prompt']
    assert REPO in blank and 'AGENTS.md' in blank and "'Helping a first-time contributor'" in blank
    assert 'My program version: 1.6.1.' in blank and 'What I want to fix or add: describe it here.' in blank
    assert 'never touch my goggles' in blank and 'help me open a pull request' in blank
    problem = ('Picture froze. Log C:\\Users\\andri\\AppData\\Local\\ShramkoGogglesLink\\logs\\run.log, '
               '/home/anna/x.log, \\\\nas\\share\\v.mp4, mail me anna.k@example.org, goggles 753XN9N702FSPF '
               'e3t-ABC1234567 see https://example.com/a?b=1')
    p = api.build_with_us(problem)['prompt']
    assert 'Picture froze.' in p
    for leak in ('andri', 'anna', 'example', '753XN9N702FSPF', 'ABC1234567', 'nas\\share', 'AppData'):
        assert leak not in p, leak
    assert '[path]' in p and '[e-mail]' in p and '[serial]' in p
    assert len(community.scrub_problem('x' * 5000)) == community.PROBLEM_MAX


def test_after_a_sent_report_the_panel_is_offered_with_the_problem_line():
    root = parse(SCREENS / 'report.html')
    done = next(n for n in root.iter() if n.attrs.get('data-stage') == 'done')
    b = _by_id(root, 'rp-build-us')
    assert any(a is done for a in b.chain()) and 'data-build' in b.attrs
    assert 'Want to fix it yourself with your AI?' in done.text()
    src = scripts(SCREENS / 'report.html')
    assert "$('rp-build-us').dataset.problem = $('rp-text').value.trim();" in src
    # u161-ux S2 r1 (review 28 m3): without a report's note, the error the window shows
    assert ("if (bb) { ggl.build(bb.dataset.problem || (ggl.state === 'error' ? lastError : '')); return; }"
            in scripts(SHELL))


def test_the_community_join_list_has_the_fix_it_with_your_ai_item():
    for data in (None, community.validate({'schema': 1, 'join': [{'action': 'Translate', 'how': 'x', 'link': ''}]})):
        join = community.view(data)[3]
        ai = [j for j in join if j.get('screen') == 'build']
        assert len(ai) == 1 and ai[0]['action'] == 'Fix it with your AI'
    page = scripts(SCREENS / 'community.html')
    assert "} else if (j.screen === 'build') {" in page and "b.dataset.build = ''" in page


def test_the_build_method_is_part_of_the_contract():
    assert 'build_with_us' in js.public_methods(js.CommunityApi)
    assert re.search(r'def build_with_us\(self, problem\)', (UI.parent / 'community.py').read_text(encoding='utf-8'))


@pytest.mark.parametrize('state', RUNNING)
def test_a_running_state_keeps_the_report_and_build_buttons(state):
    root = parse(SHELL)
    assert shown_in(_by_id(root, 'bar-report'), state) and shown_in(_by_id(root, 'bar-build'), state)
