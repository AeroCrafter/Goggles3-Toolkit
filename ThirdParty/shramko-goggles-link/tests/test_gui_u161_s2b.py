"""u161-ux S2 (train 1.6.1), items 2, 3, 4, 7 (Goggles and 360 screens), 10: no command-line keys in the window, the
own-video label, the before-Start steps per detected model, settings visible but disabled while a session runs, and a
Goggles 2 that answered as one (refusal code goggles2_needs_consent) gets its risk box. No window, no goggles."""
import re
from html.parser import HTMLParser

import shramko_goggles_link as sl
from gui import home, host, texts
from gui import goggles as gg
from test_gui_goggles import FakeSession, integra_nodes
from test_gui_ui_rules import SCREENS, SHELL, UI, parse, scripts, shown_in

import device_profiles  # noqa: E402,I001
import winpnp  # noqa: E402

RUNNING = ('starting', 'waiting', 'picture', 'stopping')
REFUSAL = 'These are DJI Goggles 2 (experimental): open the Goggles screen and confirm the risk box first.'
LAUNCHER_TEXTS = (
    sl.BRIDGE_UNAVAILABLE_TEXT,
    "--play360 'C:/v/x.mp4' is not a file: nothing was started",
    "Unknown --monitor '3': nothing was started (see --list-monitors).",
    'Two DJI devices on USB - choose one with --goggles <name>',
    'No goggles on USB.\n  Looked for: one DJI Goggles 3 (no --goggles given)',
    'Encoder failed. For a steady picture start with --capture=ddagrab and restart.',
)


# ---- item 2: no command-line keys in the window ------------------------------------------------------------------

def test_the_launchers_key_texts_reach_the_window_in_window_words():
    for t in LAUNCHER_TEXTS:
        out = texts.window_text(t)
        assert out and not texts.KEY.search(out), (t, out)
    assert texts.window_text(sl.BRIDGE_UNAVAILABLE_TEXT).startswith('The Goggles 2 / Integra path is not available')
    assert 'choose them on the Goggles screen' in texts.window_text(LAUNCHER_TEXTS[3])
    assert texts.window_text(LAUNCHER_TEXTS[5]) == 'Encoder failed.'
    assert texts.window_text('Stopped.') == 'Stopped.' and texts.window_text(None) is None


def test_every_event_to_the_page_goes_through_the_window_words():
    bus, got = host.Bus(), []
    bus.sinks.append(lambda n, p: got.append((n, p)))
    for name in ('status', 'session_end', 'report_offer'):
        bus.emit(name, {'state': 'error', 'text': sl.BRIDGE_UNAVAILABLE_TEXT, 'hint': 'run with --cli', 'kind': None})
    for name, p in got:
        assert '--' not in p['text'] and '--' not in p.get('hint', ''), name
    assert '--' not in bus.last['status']['text']             # HomeApi.status() reads this one
    bus.emit('stats', {'line': 'x --y'})
    assert got[-1][1] == {'line': 'x --y'}                       # numbers and other events untouched


def test_no_window_file_shows_a_command_line_key():
    class Words(HTMLParser):
        def __init__(self):
            super().__init__()
            self.skip, self.words = 0, []

        def handle_starttag(self, tag, attrs):
            self.skip += tag in ('script', 'style')
            self.words += [v for k, v in attrs if k in ('placeholder', 'title', 'aria-label') and v]

        def handle_endtag(self, tag):
            self.skip -= tag in ('script', 'style')

        def handle_data(self, data):
            if not self.skip:
                self.words.append(data)
    for path in [SHELL] + sorted(SCREENS.glob('*.html')):
        w = Words()
        w.feed(path.read_text(encoding='utf-8'))
        assert not [x for x in w.words if texts.KEY.search(x)], path.name


# ---- item 3: the own-video player --------------------------------------------------------------------------------

def test_the_own_video_player_is_labelled_a_test_function_and_still_plays():
    root = parse(SCREENS / 'video360.html')
    label = next(n for n in root.iter() if n.attrs.get('id') == 'v-testfn')
    assert label.text().strip() == 'Test function: works with small files'
    card = label.parent
    ids = [n.attrs.get('id') for n in card.iter()]
    assert 'v-path' in ids and 'v-play' in ids
    play = next(n for n in card.iter() if n.attrs.get('id') == 'v-play')
    assert all(shown_in(play, s) for s in RUNNING)           # item 7: visible while a session runs
    assert any(a.tag == 'fieldset' and 'data-lock' in a.attrs for a in play.chain())


# ---- item 4: before Start, per detected model -----------------------------------------------------------------------

def test_before_start_steps_follow_the_detected_model():
    g3 = home.listing_payload(('ready', 'DJI Goggles 3 connected.', 'DJI Goggles 3'))
    assert g3['before'] == texts.BEFORE_START_G3 == 'Before Start: switch the goggles on (screen lit) and connect the cable.'
    integra = home.listing_payload(('ready', 'DJI Goggles Integra connected.', 'DJI Goggles Integra', 'bridge',
                                    {'risk': False, 'before': home.BEFORE_START_VF}))
    for step in ('switch the goggles on', 'data cable', 'DJI Assistant 2', 'closed', 'More > DJI Virtual Flight'):
        assert step in integra['before'], step
    assert 'before' not in home.listing_payload(('nogoggles', home.NOGOGGLES_TEXT, None))
    assert 'before' not in home.listing_payload(('ready', home.TWO_TEXT, None))
    src = scripts(SCREENS / 'home.html')
    assert "const hint = boxed ? (p.text || '') : (p.before || '');" in src
    assert "if (s === 'picture') $('home-pic-hint').hidden = p.kind !== 'bridge';" in src
    hint = next(n for n in parse(SCREENS / 'home.html').iter() if n.attrs.get('id') == 'home-pic-hint')
    assert hint.text().strip() == texts.BRIDGE_PICTURE_HINT and shown_in(hint, 'picture')


def test_the_moment_hints_name_real_launcher_lines():
    src = (UI.parents[1] / 'shramko_goggles_link.py').read_text(encoding='utf-8')
    assert texts.AT_THE_MOMENT[0][0] in src
    assert all(h == texts.SWITCH_ON_HINT for _, h in texts.AT_THE_MOMENT)
    assert texts.SWITCH_ON_HINT.startswith('Switch the goggles on')


# ---- item 7: the Goggles screen keeps its table and boxes visible while a session runs ---------------------------

def test_the_goggles_table_and_boxes_stay_visible_and_locked_while_running():
    root = parse(SCREENS / 'goggles.html')
    for ident in ('gg-rows', 'gg-refresh', 'gg-risk', 'gg-bridge', 'gg-n3ack', 'gg-n3'):
        n = next(x for x in root.iter() if x.attrs.get('id') == ident)
        assert all(shown_in(n, s) for s in RUNNING), ident
        assert any(a.tag == 'fieldset' and 'data-lock' in a.attrs for a in n.chain()), ident
    src = scripts(SCREENS / 'goggles.html')
    assert "if (IDLE.indexOf(ggl.state) >= 0) choose(tr, d.selected ? '' : d.bus_name);" in src


# ---- item 10: a Goggles 2 that answered as one gets its risk box ------------------------------------------------------

def test_the_refusal_code_reaches_the_page_with_the_windows_sentence():
    bus, got = host.Bus(), []
    bus.sinks.append(lambda n, p: got.append((n, p)))
    bus.emit('session_end', {'kind': 'bridge', 'clean': False, 'text': REFUSAL})
    bus.emit('status', {'state': 'error', 'kind': None, 'text': 'x', 'code': texts.CONSENT_CODE})
    bus.emit('status', {'state': 'error', 'kind': None, 'text': 'Problem: goggles2_needs_consent'})
    for _, p in got:
        assert p['code'] == texts.CONSENT_CODE
        assert p['text'] == ('These goggles answered as DJI Goggles 2 (experimental). Read the risk box and confirm '
                             'to continue.')
    bus.emit('session_end', {'kind': 'bridge', 'clean': False, 'text': 'The USB link ended.'})
    assert 'code' not in got[-1][1]


def test_after_the_refusal_the_device_gets_the_risk_box_and_its_start_the_consent(monkeypatch):
    nodes = integra_nodes()                                  # USB name e3t-<serial>: no model in the name
    session, bus = FakeSession(), host.Bus()
    api = gg.GogglesApi(session, bus.emit, pnp=lambda: winpnp.dji_devices(nodes), opener=lambda u: True)
    monkeypatch.setattr(gg, '_log', lambda text: None)
    row = api.devices()['devices'][0]
    assert row['path'] == 'bridge' and row['risk'] is False   # S1: treated as an Integra
    assert api.start_bridge(False)['ok']
    assert gg.CONSENT_FLAG not in session.calls[-1][1]
    bus.emit('session_end', {'kind': 'bridge', 'clean': False, 'text': REFUSAL})   # the bridge said: Goggles 2
    row = api.devices()['devices'][0]
    assert row['risk'] is True and row['experimental'] is True and row['model'] == gg.ANSWERED_G2_MODEL
    n = len(session.calls)
    assert api.start_bridge(False)['error']['code'] == 'risk_not_accepted' and len(session.calls) == n
    assert api.start_bridge(True)['ok']
    assert session.calls[-1] == ('bridge', [device_profiles.BRIDGE_FLAG, gg.CONSENT_FLAG])


def test_the_goggles_screen_opens_with_the_risk_box_on_the_refusal():
    src = scripts(SCREENS / 'goggles.html')
    assert f"const CONSENT = '{texts.CONSENT_CODE}';" in src
    fn = src.split('function needsConsent(p){', 1)[1].split('\n  }', 1)[0]
    assert 'if (!p || p.code !== CONSENT) return false;' in fn and "ggl.go('goggles');" in fn
    assert "$('gg-risk').checked = false;" in fn and "say('gg-msg', p.text, false, IC.exp)" in fn
    assert "ggl.on('state', ev => { if (ev.state === 'error' || ev.state === 'ended') needsConsent(ev.status); });" in src
    assert 'if (needsConsent(p)) {' in src
    assert re.search(r"'gg-bridge'\)\.addEventListener\('click'[^;]*\n?[^;]*start_bridge\(\$\('gg-risk'\)\.checked === true\)",
                     src)
