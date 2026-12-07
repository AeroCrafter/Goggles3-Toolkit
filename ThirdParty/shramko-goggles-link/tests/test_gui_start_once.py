"""Lane gui-a2-fix FA2-2b (G8 A2, lead 26): with the fallback host a second session started 15 s after a Stop, with no
click. The fallback's API runs a start (home.start, uninstall, restore_usb, web360, 360 file, bridge, N3) only for a
POST that carries the page's current one-use click token, and never delivers one call id twice: a replayed or
re-sent POST, a fetch re-sent after Stop, and a POST that did not come from the page's own call start nothing."""
import json
import re

import pytest

import gui.jsapi as js
from gui import host
from test_gui_host import req


class CountHome(js.HomeApi):
    def __init__(self):
        self.starts = []
        self.stops = 0

    def start(self, opts):
        self.starts.append(opts)
        return js.ok(kind='picture')

    def stop(self):
        self.stops += 1
        return js.ok(clean=True, text='Stopped.')

    def status(self):
        return js.ok(state='ended', kind=None, text='Stopped.')


class CountGoggles(js.GogglesApi):
    def __init__(self):
        self.calls = []

    def watch_web360(self, target, fov):
        self.calls.append('web360')
        return js.ok(kind='web360')

    def start_bridge(self, risk_ack):
        self.calls.append('bridge')
        return js.ok(kind='bridge')


@pytest.fixture
def page():
    home, gg = CountHome(), CountGoggles()
    d = js.Desktop(home, gg, js.ReportApi(), js.Session(), version='9.9.9')
    s = host.UiServer(api=d).start()
    code, body = req(s, 'GET', s.base)
    assert code == 200
    m = re.search(rb'let tok=("[^"]+")', body)
    s.page_tok = json.loads(m.group(1)) if m else None     # the tests below assert what a missing token means
    yield s, home, gg
    s.close()


def post(s, method, body):
    code, raw = req(s, 'POST', s.base + 'api/' + method, body)
    assert code == 200
    return json.loads(raw)


def test_a_replayed_start_post_starts_nothing(page):
    s, home, _ = page
    body = {'args': [{'preset': None, 'goggles': None}], 'id': 'pg1.1', 'tok': s.page_tok}
    first = post(s, 'home/start', body)
    assert first['value'] == js.ok(kind='picture') and len(home.starts) == 1
    again = post(s, 'home/start', body)                       # the same POST delivered again (replay / retry)
    assert len(home.starts) == 1 and again['value'] == first['value']
    post(s, 'home/stop', {'args': [], 'id': 'pg1.2'})          # Stop, then the old fetch is re-sent
    resent = post(s, 'home/start', dict(body, id='pg1.3'))    # a new id, the used token
    assert resent['value']['ok'] is False and resent['value']['error']['code'] == 'stale'
    assert len(home.starts) == 1 and home.stops == 1


def test_a_start_post_without_the_page_token_starts_nothing(page):
    s, home, gg = page
    for method, args in (('home/start', [{}]), ('goggles/watch_web360', ['deovr', None]),
                         ('goggles/start_bridge', [True])):
        out = post(s, method, {'args': args})                 # e.g. a scripted POST, no id, no token
        assert out['value']['ok'] is False and out['value']['error']['code'] == 'stale'
        out = post(s, method, {'args': args, 'id': 'x.' + method, 'tok': 'not-the-token'})
        assert out['value']['error']['code'] == 'stale'
    assert home.starts == [] and gg.calls == []


def test_each_click_gets_a_new_token_and_starts_once(page):
    s, home, gg = page
    a = post(s, 'home/start', {'args': [{}], 'id': 'pg.1', 'tok': s.page_tok})
    assert a['tok'] and a['tok'] != s.page_tok                  # the page's next click uses this one
    b = post(s, 'goggles/watch_web360', {'args': ['deovr', None], 'id': 'pg.2', 'tok': a['tok']})
    assert b['value'] == js.ok(kind='web360')
    assert len(home.starts) == 1 and gg.calls == ['web360']


def test_reads_need_no_token_and_a_stale_answer_lets_the_next_click_work(page):
    s, home, _ = page
    assert post(s, 'home/status', {'args': []})['value']['state'] == 'ended'
    stale = post(s, 'home/start', {'args': [{}], 'id': 'tab2.1', 'tok': 'old'})   # a second tab with an old token
    assert stale['value']['error']['code'] == 'stale' and stale['tok']
    ok = post(s, 'home/start', {'args': [{}], 'id': 'tab2.2', 'tok': stale['tok']})
    assert ok['value'] == js.ok(kind='picture') and len(home.starts) == 1


def test_the_shim_sends_an_id_and_the_token_for_starts():
    assert "id:PG+'.'+(++seq)" in host.SHIM and 'b.tok=tok' in host.SHIM and 'if(r&&r.tok)tok=r.tok' in host.SHIM
    for m in ('home.start', 'goggles.watch_web360', 'goggles.play360', 'goggles.start_bridge', 'goggles.n3_report',
              'home.uninstall', 'home.restore_usb'):
        assert m in host.START_METHODS
