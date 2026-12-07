"""Lane C screen (Report a problem) under the owner's UI rules U2-U4 (review-24/gui-train-plan.md section 13),
checked on the file without a browser and without a window: icons and labels, one step at a time (one sentence +
Build first; the form, the report and Send only after Build; one result sentence after Send), the offer banner only
on an offer event, Copy + GitHub only after a failed send, Build and Send through the shared progress, nothing
external, no HTML strings. Helpers come from lane A's tests/test_gui_ui_rules.py (same parser)."""
import re

from test_gui_ui_rules import SCREENS, STATES, has_icon, parse, scripts, symbols

REPORT = SCREENS / 'report.html'
STAGES = ('start', 'built', 'done')
ALLOWED_URLS = {'http://www.w3.org/2000/svg'}


def _root():
    return parse(REPORT)


def _by_id(root, ident):
    return next(n for n in root.iter() if n.attrs.get('id') == ident)


def _stage_of(node):
    """The stages a node shows in: stage() shows a [data-stage] block only in the stages it lists."""
    words = [set(n.attrs['data-stage'].split()) for n in node.chain() if 'data-stage' in n.attrs]
    return set(STAGES).intersection(*words) if words else set(STAGES)


def _hidden(node):
    return any('hidden' in n.attrs for n in node.chain())


def _buttons_at_start(root):
    return sorted(n.attrs.get('id') for n in root.iter() if n.tag == 'button' and not _hidden(n))


# ---- U2 icons ---------------------------------------------------------------------------------------------------

def test_every_button_summary_and_choice_has_an_icon_and_a_label():
    seen = 0
    for n in _root().iter():
        if not (n.tag in ('button', 'summary') or 'chip' in n.cls()):
            continue
        seen += 1
        what = (n.tag, n.attrs.get('id') or n.text().strip())
        assert has_icon(n), what
        if not n.text().strip():
            assert n.attrs.get('aria-label') and n.attrs.get('title'), what
    assert seen >= 9


def test_icons_set_by_the_script_exist_and_come_from_one_list():
    js = scripts(REPORT)
    m = re.search(r'const IC = \{([^}]*)\};', js)
    names = set(re.findall(r":\s*'([a-z0-9]+)'", m.group(1)))
    assert names and names <= set(symbols()), names - set(symbols())
    assert not re.search(r"setIcon\((?:[^,()]|\([^()]*\))*,\s*[^)]*'", js)
    assert js.count('setIcon(') >= 2


# ---- U3 one step at a time --------------------------------------------------------------------------------------

def test_the_screen_starts_with_one_sentence_and_one_build_button():
    root = _root()
    blocks = [n for n in root.iter() if 'data-stage' in n.attrs]
    for b in blocks:
        assert set(b.attrs['data-stage'].split()) <= set(STAGES), b.attrs
        assert ('hidden' in b.attrs) == ('start' not in b.attrs['data-stage'].split()), b.attrs
    assert _buttons_at_start(root) == ['rp-build']
    start = [b for b in blocks if 'start' in b.attrs['data-stage'].split()]
    assert len(start) == 1 and [n.tag for n in start[0].iter() if n.tag == 'b'] == ['b']
    assert 'Build the report' in _by_id(root, 'rp-build').text()
    # no window-state blocks here, and any data-when would have to name known states
    for n in root.iter():
        if 'data-when' in n.attrs:
            assert set(n.attrs['data-when'].split()) <= set(STATES)
    js = scripts(REPORT)
    assert "el.hidden = el.dataset.stage.split(' ').indexOf(s) < 0;" in js
    assert js.rstrip().endswith("stage('start');\n})();") or "  stage('start');\n})();" in js
    # nothing is built before the click: the only build call sits in open(), reached only through ggl.act
    ready = js[js.index('ggl.ready.then('):]
    assert 'open(' not in ready.replace('() => open(t)', '')
    assert js.count('api.report.build(') == 1 and js.count('ggl.act(btn, () => open(t)') == 1


def test_form_report_and_send_appear_only_after_build():
    root = _root()
    for ident in ('rp-text', 'rp-contact', 'rp-diag', 'rp-pre', 'rp-send', 'rp-kind'):
        assert _stage_of(_by_id(root, ident)) == {'built'}, ident
    assert _by_id(root, 'rp-box').tag == 'details' and 'open' not in _by_id(root, 'rp-box').attrs
    js = scripts(REPORT)
    body = js[js.index('async function open('):]
    body = body[:body.index('\n  }\n')]
    assert body.index('api.report.build(t)') < body.index("stage('built')")
    assert "stage('start'); line('rp-bmsg'" in body                        # a failed build: one sentence + Build


def test_send_ends_in_one_sentence_and_the_fallback_only_after_a_failed_send():
    root = _root()
    done = [n for n in root.iter() if n.attrs.get('data-stage') == 'done']
    assert len(done) == 1
    assert [n.attrs.get('id') for n in done[0].iter() if n.tag == 'b'] == ['rp-donetext']
    # u161-ux S2 item 9.3: Build it with us (the problem line in the prompt), then Build a new report
    assert [n.attrs.get('id') for n in done[0].iter() if n.tag == 'button'] == ['rp-build-us', 'rp-again']
    fb = _by_id(root, 'rp-fallback')
    assert 'hidden' in fb.attrs and _stage_of(fb) == {'built'}
    assert sorted(n.attrs.get('id') for n in fb.iter() if n.tag == 'button') == ['rp-copy', 'rp-issue']
    js = scripts(REPORT)
    send = js[js.index('async function send('):]
    send = send[:send.index('\n  }\n')]
    assert js.count("$('rp-fallback').hidden = false") == 1
    ok = send.index('if (r.sent || r.queued) {')
    assert ok < send.index("stage('done')") < send.index('} else {') < send.index("$('rp-fallback').hidden = false")


def test_the_offer_banner_shows_only_after_an_offer_event():
    root = _root()
    banner = _by_id(root, 'rp-offer')
    assert 'hidden' in banner.attrs and 'data-stage' not in banner.attrs
    assert 'See the report' in _by_id(root, 'rp-offer-go').text()
    js = scripts(REPORT)
    assert js.count("$('rp-offer').hidden = false") == 1
    handler = js[js.index("ggl.on('report_offer'"):]
    handler = handler[:handler.index('}, true);')]
    assert "$('rp-offer').hidden = false" in handler
    assert "build(e.currentTarget, (offer && offer.trigger) || 'user')" in js


# ---- U4 progress ------------------------------------------------------------------------------------------------

def test_build_and_send_go_through_the_shared_progress():
    root = _root()
    js = scripts(REPORT)
    # u161-i18n: the texts are keyed
    assert "ggl.act(btn, () => open(t), {progress: $('rp-bprog'), text: ggl.t('report.building_the_report')})" in js
    assert "ggl.act(e.currentTarget, send, {progress: $('rp-sprog'), text: ggl.t('report.sending_the_report')})" in js
    for ident in ('rp-bprog', 'rp-sprog'):
        n = _by_id(root, ident)
        assert 'hidden' in n.attrs and not n.children and not ''.join(n.data).strip(), ident
    # every click that reaches Python goes through ggl.act (build: rp-build, rp-again, rp-offer-go; send: rp-send)
    assert js.count('build(e.currentTarget') == 3
    assert 'api.report.send()' in js[js.index('async function send('):]


# ---- nothing external, no HTML strings --------------------------------------------------------------------------

def test_no_external_url_and_no_html_strings():
    src = REPORT.read_text(encoding='utf-8')
    assert set(re.findall(r'https?://[^\s"\'<>)]+', src)) <= ALLOWED_URLS
    for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
        assert word not in src, word
