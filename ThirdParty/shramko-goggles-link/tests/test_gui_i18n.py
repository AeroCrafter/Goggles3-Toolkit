"""u161-i18n (train 1.6.1): the program window in every language, with a language picker.

(a) every visible string of the window's pages is keyed (text nodes, title / placeholder / aria-label / alt, and the
    sentences the pages' scripts show); the English in the HTML is word for word the English of en.json;
(b, pages) every key the pages use exists in en.json;
(c) every language file: a JSON object of strings, its name in `language.name`, no unknown keys, the English
    placeholders;
(d) fallback: chosen -> Windows UI language -> English; a key a language lacks shows English, never the key;
(e) the picker lists the files present.
No goggles, no adb, no USB, no launcher: pure files, a temp settings folder and the real shell.html in headless Edge over
a fake window.pywebview.api.
"""
import html.parser
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from gui import host, i18n
from gui import home as home_mod

REPO = Path(__file__).resolve().parent.parent
UI = REPO / 'gui' / 'ui'
PAGES = [UI / 'shell.html'] + sorted((UI / 'screens').glob('*.html'))
EN = json.loads((UI / 'i18n' / 'en.json').read_text(encoding='utf-8'))
ATTRS = ('title', 'placeholder', 'aria-label', 'alt')
# brand names and signs stay as they are (lane rules)
KEEP = re.compile(r'^(?:[^A-Za-z]*|Shramko Goggles Link|Goggles Link|GitHub|Andrii Shramko|YouTube 360|DJI Goggles Integra)$')
LIT = re.compile(r"'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"")
# script literals that are not words on the screen: the report's note and its first line go to the developer in
# English (report payload); data values from Python; CSS
JS_KEEP = {'use strict', 'Problem', 'Idea', 'Idea: ', 'Problem: ', 'On the ', 'Home', ' screen.', ' Last error: ',
           'service mode', 'Andrii Shramko', 'DJI Goggles Integra', 'spin lg', 'Enter', 'Escape', '<!DOCTYPE html><body>'}


def norm(s):
    return ' '.join(s.split())


class Page(html.parser.HTMLParser):
    """Text nodes with their element's data-i18n, attributes, and the sentence-like literals of the scripts."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.raw, self.head = [], None, False
        self.texts, self.attrs, self.lits, self.keys = [], [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'head':
            self.head = True
        if tag in ('script', 'style'):
            self.raw = tag if a.get('type') != 'application/json' else 'data'
        for k, v in a.items():
            if k in ATTRS and v and v.strip() and not self.head:
                self.attrs.append((k, v, a.get('data-i18n-' + k)))
            if k == 'data-i18n' or k.startswith('data-i18n-'):
                self.keys.append(v)
        if tag not in ('br', 'img', 'input', 'meta', 'link', 'hr', 'source'):
            self.stack.append((tag, a.get('data-i18n')))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.raw = None
        if tag == 'head':
            self.head = False
        while self.stack and self.stack.pop()[0] != tag:
            pass

    def handle_data(self, data):
        if self.raw == 'script':
            for line in data.split('\n'):
                if line.strip().startswith('//'):
                    continue
                self.keys += re.findall(r"ggl\.t\('([^']+)'", line)
                self.keys += re.findall(r"'((?:shell|home|goggles)\.[a-z0-9_]+)'", line)
                for m in LIT.finditer(line):
                    v = m.group(1) if m.group(1) is not None else m.group(2)
                    if re.search(r'[A-Za-z]{2}', v) and (' ' in v.strip() or re.match(r'[A-Z][a-z]', v)) \
                            and not re.match(r'^[#.\[]|^https?:|icons\.svg|^translate\(', v) \
                            and not re.match(r'^[a-z0-9_]+(\.[a-z0-9_]+)+$', v) and v not in JS_KEEP:
                        self.lits.append(v)
            return
        if self.raw or self.head or not data.strip():
            return
        self.texts.append((norm(data), self.stack[-1][1] if self.stack else None))


def parse(path):
    p = Page()
    p.feed(path.read_text(encoding='utf-8'))
    p.close()
    return p


# ---- (a) every visible string is keyed, and the English is the English of en.json ----------------------------------
@pytest.mark.parametrize('path', PAGES, ids=lambda p: p.name)
def test_a_every_visible_string_is_keyed(path):
    p = parse(path)
    bare = [t for t, k in p.texts if not k and not KEEP.match(t)]
    assert not bare, '%s: text without data-i18n: %s' % (path.name, bare[:8])
    wrong = [(k, t, EN.get(k)) for t, k in p.texts if k and norm(EN.get(k, '')) != t]
    assert not wrong, '%s: inline English differs from en.json: %s' % (path.name, wrong[:5])
    attrs = [(a, v) for a, v, k in p.attrs if not KEEP.match(v.strip()) and (not k or norm(EN.get(k, '')) != norm(v))]
    assert not attrs, '%s: attribute not keyed (or not the en.json text): %s' % (path.name, attrs[:8])
    assert not p.lits, '%s: script sentences not keyed (use ggl.t): %s' % (path.name, p.lits[:8])


# ---- (b) for the pages: every key they use exists in en.json -------------------------------------------------------
def test_b_every_key_the_pages_use_is_in_en_json():
    used = set()
    for path in PAGES:
        used.update(parse(path).keys)
    assert len(used) > 200
    missing = sorted(k for k in used if k not in EN)
    assert not missing, missing


# ---- (b) for Python: every message gui/*.py sends to the window is keyed and its English is en.json's ----------------
def py_messages():
    """{key: english} of every `tr('py.x', ENGLISH, ...)` in gui/*.py and the _KNOWN sentences of texts.py and stream.py."""
    import ast
    import importlib
    found = {}
    for path in sorted((REPO / 'gui').glob('*.py')):
        if path.name in ('stream.py', '__init__.py'):
            continue
        mod = importlib.import_module('gui.' + path.stem)
        for n in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            f = n.func if isinstance(n, ast.Call) else None
            if not (isinstance(f, (ast.Name, ast.Attribute)) and getattr(f, 'id', getattr(f, 'attr', '')) == 'tr'):
                continue
            if not (n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)):
                continue          # texts.localize passes the key it looked up
            key = n.args[0].value
            english = eval(compile(ast.Expression(n.args[1]), path.name, 'eval'), vars(mod))
            assert found.setdefault(key, english) == english, 'key %s has two English texts' % key
    from gui import texts
    from gui import stream
    for known in (texts._KNOWN, stream._KNOWN):         # 1c: the fixed sentences of gui/texts.py and gui/stream.py
        for english, key in known.items():
            assert found.setdefault(key, english) == english, key
    return found


def test_b_every_python_message_is_keyed_with_the_same_english():
    msgs = py_messages()
    assert len(msgs) >= 80, len(msgs)
    bad = {k: (v, EN.get(k)) for k, v in msgs.items() if EN.get(k) != v}
    assert not bad, bad
    assert not [k for k in EN if k.startswith('py.') and k not in msgs], 'en.json has py keys nobody uses'


def test_b_python_messages_follow_the_language(tmp_path, monkeypatch):
    from gui import texts
    (tmp_path / 'xx.json').write_text(json.dumps({'language.name': 'Xx', 'py.home.two': 'XX two',
                                                   'py.home.ready': '{name} xx-ok',
                                                   'py.texts.generic': 'XX generic'}), encoding='utf-8')
    assert i18n.tr('py.home.two', 'Two.', lang='xx', lang_dir=tmp_path) == 'XX two'
    assert i18n.tr('py.home.ready', '{name} connected.', lang='xx', lang_dir=tmp_path, name='G3') == 'G3 xx-ok'
    assert i18n.tr('py.home.nogoggles', 'English stays.', lang='xx', lang_dir=tmp_path) == 'English stays.'
    monkeypatch.setattr(i18n, 'LANG_DIR', tmp_path)
    monkeypatch.setattr(i18n, 'current', lambda: 'xx')
    assert texts.localize(texts.GENERIC) == 'XX generic'
    assert texts.localize('a launcher line') == 'a launcher line'
    assert home_mod.TWO_TEXT and i18n.tr('py.home.two', home_mod.TWO_TEXT) == 'XX two'
    monkeypatch.setattr(i18n, 'current', lambda: 'en')
    assert texts.localize(texts.GENERIC) == texts.GENERIC


# ---- (c) language files ---------------------------------------------------------------------------------------------
def table_problems(code, data, en=EN):
    """Problems of one language table against English (empty list = fine)."""
    if not i18n.CODE.match(code):
        return ['file name %r is not a language code (xx or xx-YY)' % code]
    if not isinstance(data, dict):
        return ['not a JSON object']
    out = []
    if not isinstance(data.get(i18n.NAME_KEY), str) or not data.get(i18n.NAME_KEY).strip():
        out.append('no %s (the language in its own name)' % i18n.NAME_KEY)
    for k, v in data.items():
        if k not in en:
            out.append('unknown key %s' % k)
        elif not isinstance(v, str):
            out.append('%s: not a string' % k)
        elif sorted(i18n.PLACEHOLDER.findall(v)) != sorted(i18n.PLACEHOLDER.findall(en[k])):
            out.append('%s: placeholders %s, English has %s' % (k, i18n.PLACEHOLDER.findall(v),
                                                                  i18n.PLACEHOLDER.findall(en[k])))
    return out


@pytest.mark.parametrize('path', sorted((UI / 'i18n').glob('*.json')), ids=lambda p: p.name)
def test_c_each_language_file_is_valid(path):
    data = json.loads(path.read_text(encoding='utf-8'))       # valid JSON, or the test fails here
    assert table_problems(path.stem, data) == []


def test_c_polish_home_tab_is_not_the_start_button():
    """Lead decision (review 28 r1): the Polish Home tab is "Główna"; "Start" is the button's word only."""
    pl = json.loads((UI / 'i18n' / 'pl.json').read_text(encoding='utf-8'))
    assert pl['shell.home'] == 'Główna' and pl['shell.home'] != pl['shell.start']


def test_c_the_check_catches_bad_tables():
    """Control: the check above is not blind."""
    assert table_problems('xx', {'language.name': 'X', 'shell.step_of': 'Krok {n}'})          # lost {total}
    assert table_problems('xx', {'language.name': 'X', 'shell.nope': 'a'})                     # unknown key
    assert table_problems('xx', {'shell.home': 'Dom'})                                         # no name
    assert table_problems('xx', ['a'])
    assert table_problems('Polish', {'language.name': 'X'})
    assert table_problems('pt-BR', {'language.name': 'Português', 'shell.step_of': 'Passo {n} de {total}'}) == []


def test_c_en_json_is_the_source():
    assert EN[i18n.NAME_KEY] == 'English'
    assert all(isinstance(v, str) and v.strip() for v in EN.values())
    assert EN['shell.step_of'] == 'Step {n} of {total}' and EN['shell.start'] == 'Start'


# ---- (d) fallback ---------------------------------------------------------------------------------------------------
@pytest.fixture
def langs(tmp_path):
    d = tmp_path / 'i18n'
    d.mkdir()
    (d / 'en.json').write_text(json.dumps({'language.name': 'English', 'a': 'Hello {name}', 'b': 'Bye'}), encoding='utf-8')
    (d / 'pl.json').write_text(json.dumps({'language.name': 'Polski', 'a': 'Cześć {name}'}), encoding='utf-8')
    (d / 'pt-BR.json').write_text(json.dumps({'language.name': 'Português (Brasil)'}), encoding='utf-8')
    (d / 'zh-Hans.json').write_text(json.dumps({'language.name': '简体中文'}), encoding='utf-8')
    (d / 'notes.txt').write_text('x', encoding='utf-8')
    (d / 'Not a code.json').write_text('{}', encoding='utf-8')
    return d


def test_d_chosen_then_windows_then_english(langs):
    assert i18n.resolve('pl', system='de_DE', lang_dir=langs) == 'pl'
    assert i18n.resolve('', system='pl_PL', lang_dir=langs) == 'pl'
    assert i18n.resolve('fr', system='pt_BR', lang_dir=langs) == 'pt-BR'           # chosen file gone: Windows
    assert i18n.resolve('', system='zh_CN', lang_dir=langs) == 'zh-Hans'
    assert i18n.resolve('', system='de_DE', lang_dir=langs) == 'en'
    assert i18n.resolve(None, system='', lang_dir=langs) == 'en'


def test_d_a_missing_key_shows_english_never_the_key(langs):
    assert i18n.t('a', 'pl', langs, name='Ola') == 'Cześć Ola'
    assert i18n.t('b', 'pl', langs) == 'Bye'
    assert i18n.t('b', 'fr', langs) == 'Bye'
    assert i18n.t('nope', 'pl', langs) == ''


def test_d_a_translation_with_other_placeholders_shows_english(langs):
    """Review 28 R1-3: a translated value is used only with exactly the English placeholders."""
    (langs / 'de.json').write_text(json.dumps({'language.name': 'Deutsch', 'a': 'Hallo', 'b': 'Tschüss {x}'}),
                                   encoding='utf-8')
    assert i18n.t('a', 'de', langs, name='Ola') == 'Hello Ola'                   # lost {name}: English
    assert i18n.t('b', 'de', langs) == 'Bye'                                     # an extra {x}: English
    assert i18n.tr('a', 'Hello {name}', lang='de', lang_dir=langs, name='Ola') == 'Hello Ola'
    assert i18n.tr('a', 'Hello {name}', lang='pl', lang_dir=langs, name='Ola') == 'Cześć Ola'


def test_d_tests_stay_english_on_a_polish_windows(monkeypatch):
    """Lead (review 28 r1): tests do not depend on the PC's Windows language. A Polish Windows is faked at the API the
    loader reads (GetUserDefaultUILanguage = 0x0415); with conftest's pin an English-pinned check still passes, and
    the same fake without the pin gives Polish (the fake works)."""
    import ctypes
    import types
    from gui import goggles, stream
    k32 = types.SimpleNamespace(GetUserDefaultUILanguage=lambda: 0x0415)
    monkeypatch.setattr(ctypes, 'windll', types.SimpleNamespace(kernel32=k32), raising=False)
    assert i18n.current() == 'en'
    assert stream.shown(stream.STOPPED_TEXT) == stream.STOPPED_TEXT
    assert i18n.tr('py.goggles.stopped', goggles.STOPPED_TEXT) == goggles.STOPPED_TEXT
    monkeypatch.setattr(i18n, '_system', None)          # unpinned: the loader reads the (fake) Windows language
    assert i18n.windows_ui_language() == 'pl_PL' and i18n.current() == 'pl'


def test_d_windows_ui_language_is_read_once():
    first = i18n.windows_ui_language()
    assert isinstance(first, str) and i18n.windows_ui_language() is first


class _Session:
    def busy(self):
        return True


def test_d_the_choice_is_saved_and_may_change_during_a_stream(tmp_path, program_settings_file):
    # R1-9: the program's settings file (eyepiece-pc/settings.py), in tmp_path on every OS (conftest)
    api = home_mod.HomeApi(_Session(), host.Bus())
    r = api.get_settings()
    assert r['ok'] and r['settings'] == {'language': '', 'preset': '', 'match_display': True} and {'code': 'en', 'name': 'English'} in r['languages']
    r = api.set_settings({'language': 'en'})                  # a session runs: the language may still change
    assert r['ok'] and r['settings'] == {'language': 'en', 'preset': '', 'match_display': True} and r['language'] == 'en'
    saved = json.loads(program_settings_file.read_text(encoding='utf-8'))
    assert saved['window'] == {'language': 'en'} and saved['schema'] == 1, saved
    assert not (tmp_path / 'settings.json').exists()
    assert api.set_settings({'language': 'xx'})['error']['code'] == 'invalid'
    assert api.set_settings({'language': 'en', 'preset': 'fps'})['error']['code'] == 'busy'


# ---- (e) the picker lists the files present ---------------------------------------------------------------------------
def test_e_picker_list_is_the_files_present(langs):
    assert i18n.languages(langs) == [{'code': 'en', 'name': 'English'}, {'code': 'pl', 'name': 'Polski'},
                                     {'code': 'pt-BR', 'name': 'Português (Brasil)'}, {'code': 'zh-Hans', 'name': '简体中文'}]
    assert [x['code'] for x in i18n.languages()] == i18n.codes() and i18n.codes()[0] == 'en'
    assert set(i18n.codes()) == {p.stem for p in (UI / 'i18n').glob('*.json')}


# ---- (d, e) in the real window: headless Edge -------------------------------------------------------------------------
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'


def test_window_language_fallback_and_switch(tmp_path):
    _window_run(tmp_path, 0)


def test_r15_a_late_api_still_applies_the_language(tmp_path):
    """R1-5: the API comes after 1.8 s (the old 1.5 s race lost the language for the session): same result."""
    _window_run(tmp_path, 1800)


def test_r16_one_language_shows_no_picker(tmp_path):
    out = _window_run(tmp_path, 0, one_lang=True)
    assert out['a']['pickHidden'] is True, out['a']


def _window_run(tmp_path, late_ms, one_lang=False):
    if not os.path.exists(EDGE):
        pytest.skip('Edge not on this PC')
    ui = tmp_path / 'ui'
    shutil.copytree(UI, ui)
    shutil.copy(Path(__file__).resolve().parent / 'u161_i18n_fake_api.js', ui / 'fake.js')
    # 'xx': a partial table; shell.goggles and shell.close are missing (English per key)
    (ui / 'i18n' / 'xx.json').write_text(json.dumps({'language.name': 'Xxlang', 'shell.home': 'XHOME',
                                                    'faq.which_goggles_work': 'XQ', 'shell.pill_ready': 'XREADY',
                                                    'shell.could_not_start_error': 'XLOST',   # lost {error}
                                                    'shell.could_not_stop_error': 'XSTOP {error}'}),
                                         encoding='utf-8')
    shell = (ui / 'shell.html').read_text(encoding='utf-8')
    assert '<script>\n(function(){' in shell
    (ui / 'shell.html').write_text(shell.replace('<script>\n(function(){', '<script>window.LATE_MS = %d; window.ONE_LANG = %d;</script>'
                                                 '<script src="fake.js"></script>\n<script>\n'
                                                 '(function(){' % (late_ms, one_lang), 1), encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        r = subprocess.run([EDGE, '--headless=new', '--disable-gpu', '--user-data-dir=' + str(tmp_path / 'edge'),
                            '--virtual-time-budget=8000', '--dump-dom',
                            'http://127.0.0.1:%d/shell.html' % srv.server_address[1]],
                           capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    finally:
        srv.shutdown()
    m = re.search(r'<pre id="i18n-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-400:] + r.stderr[-400:]
    out = json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&'))
    a, b = out['a'], out['b']
    if one_lang:
        return out
    assert a['pickHidden'] is False, a
    assert (a['home'], a['faq'], a['pill'], a['lang']) == ('XHOME', 'XQ', 'XREADY', 'xx'), a
    assert (a['goggles'], a['close']) == ('Goggles', 'Close'), a           # missing in xx: English, not the key
    assert (a['tLost'], a['tFits']) == ('Could not start: E1', 'XSTOP E2'), a   # R1-3: placeholders as English
    assert a['options'] == ['en:English', 'xx:Xxlang'] and a['pick'] == 'xx', a
    assert a['keysShown'] == [] and b['keysShown'] == [], out
    assert (b['home'], b['faq'], b['pill'], b['lang'], b['pick']) == ('Home', 'Which goggles work?', 'Ready', 'en', 'en'), b
    assert out['saved'] == [{'language': 'en'}], out
    return out


def test_b_stream_texts_follow_the_language(monkeypatch):
    from gui import stream
    monkeypatch.setattr(i18n, 'current', lambda: 'en')
    monkeypatch.setattr(stream, 'LANG_TTL_S', -1)
    assert stream.shown(stream.BUSY_TEXT) == stream.BUSY_TEXT and stream.shown('a launcher line') == 'a launcher line'
    monkeypatch.setattr(i18n, 'table', lambda lang, d=None: {'py.stream.busy': 'XX busy'})
    monkeypatch.setattr(i18n, 'current', lambda: 'xx')
    monkeypatch.setattr(stream, 'LANG_TTL_S', -1)
    assert stream.shown(stream.BUSY_TEXT) == 'XX busy'
    assert stream.shown('a launcher line') == 'a launcher line'
    assert stream.shown(stream.STOPPED_TEXT) == stream.STOPPED_TEXT       # key missing in the language: English


def test_inline_english_table_equals_en_json():
    """R1-4: shell.html carries en.json inline (the words that need no fetch); scripts/sync_shell_i18n.py writes it."""
    src = (UI / 'shell.html').read_text(encoding='utf-8')
    m = re.search(r'<script type="application/json" id="i18n-en">(.*?)</script>', src, re.S)
    assert m, 'no inline English table in shell.html'
    inline = json.loads(m.group(1))
    assert inline == json.loads((UI / 'i18n' / 'en.json').read_text(encoding='utf-8')),         'run python scripts/sync_shell_i18n.py'
    assert '<' not in m.group(1)


def test_r17_report_prefill_stays_english_in_polish(monkeypatch):
    """R1-7: a Polish window shows the translated error, but the payload also carries the English (text_en) the
    report prefill uses; an English window's payload is unchanged (no text_en)."""
    from gui import stream, texts
    monkeypatch.setattr(stream, '_language', lambda: 'pl')
    pair = stream.shown_pair(stream.STOP_LATE_TEXT)
    assert pair['text'] != stream.STOP_LATE_TEXT and pair['text_en'] == stream.STOP_LATE_TEXT, pair
    got = texts.window_payload('session_end', dict(pair, clean=False, kind='picture'))
    assert got['text'] == pair['text'] and got['text_en'] == stream.STOP_LATE_TEXT, got
    # a launcher line stays as it is: no text_en
    assert 'text_en' not in texts.window_payload('status', {'state': 'error', 'text': 'a launcher line'})
    monkeypatch.setattr(stream, '_language', lambda: 'en')
    assert stream.shown_pair(stream.STOP_LATE_TEXT) == {'text': stream.STOP_LATE_TEXT}
    assert 'text_en' not in texts.window_payload('status', {'state': 'error', 'text': stream.STOP_LATE_TEXT})
    src = (UI / 'shell.html').read_text(encoding='utf-8')
    assert "lastError = p.text_en || p.text || lastError" in src and "lastError = p.text_en || p.text; });" in src


def test_r19_one_settings_file_and_the_autotune_keeps_the_language(tmp_path):
    """R1-9: the language lives in the program's settings.json (block `window`); a later update by the autotune
    (load -> change -> save of the same module) does not drop it, and the quality options do not drop the language."""
    import settings
    p = tmp_path / 'settings.json'
    i18n.save('pl', base=tmp_path)
    assert settings.update(lambda d: d['tuning_cache'].update({'k': 1}), p) is True
    assert i18n.saved(base=tmp_path) == 'pl'
    data = json.loads(p.read_text(encoding='utf-8'))
    assert data['schema'] == 1 and data['tuning_cache'] == {'k': 1} and data['window'] == {'language': 'pl'}
    i18n.save('', base=tmp_path)
    assert i18n.saved(base=tmp_path) == '' and json.loads(p.read_text(encoding='utf-8'))['tuning_cache'] == {'k': 1}
