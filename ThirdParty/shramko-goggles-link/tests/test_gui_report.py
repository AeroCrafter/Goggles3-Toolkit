"""Train GUI lane C: the Report a problem screen's Python side over orchestrator/feedback.py.
Fake session, the real launcher module with its logs in tmp, a local fake site (never the live one)."""
import gzip
import http.server
import json
import socket
import sys
import threading

import pytest

import feedback
import shramko_goggles_link as sl
from gui import jsapi as js
from gui import report as rp

LOG_TEXT = '\n'.join(['Shramko Goggles Link 1.5.0', 'Windows 10 Pro 19045, Python 3.13',
                      'Receiver is running. Starting the picture...',
                      'picture confirmed: ddagrab + h264_nvenc at 100 fps']) + '\n'


class Site:
    def __init__(self, code=201):
        self.bodies, site = [], self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get('Content-Length', 0)))
                site.bodies.append(gzip.decompress(raw) if self.headers.get('Content-Encoding') == 'gzip' else raw)
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({'ok': True, 'id': 'R-20261204-0001', 'deleteKey': 'k'}).encode()
                                 if code < 300 else b'{}')

        self.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.srv.daemon_threads = True
        self.url = 'http://127.0.0.1:%d/api/app-report' % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


class FakeSession:
    def __init__(self, options=()):
        self.last_options = list(options)
        self.sent = []
        self._emit_fn = lambda n, p: self.sent.append((n, p))
        self.running = False

    def busy(self):
        return self.running

    def emit(self, n, p):
        self._emit_fn(n, p)


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    log = tmp_path / 'ShramkoGogglesLink' / 'logs' / 'run-20261204-120000.log'
    log.parent.mkdir(parents=True)
    log.write_text(LOG_TEXT, encoding='utf-8')
    monkeypatch.setattr(sl, 'FB', {'phase': 'ended', 'state': None, 'prev': None, 'keys': None, 'sampler': None,
                                   'samples': [], 'report': None, 'play360': False})
    monkeypatch.setitem(sl.LOG, 'path', log)
    monkeypatch.setattr(sl, '_console', lambda *a, **k: None)
    monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py', '--gui'])
    sites = []

    def api(options=('--preset', 'quality'), url=None, code=201):
        if url is None:
            s = Site(code)
            sites.append(s)
            url = s.url
            api.site = s
        monkeypatch.setattr(sl, 'REPORT_URL', url)
        sess = FakeSession(options)
        emitted = []
        a = rp.ReportApi(sess, lambda n, p: emitted.append((n, p)), launcher=sl)
        a.session, a.emitted = sess, emitted
        return a
    yield api
    for s in sites:
        s.close()


def test_build_default_ticks_and_preview_is_the_file(env):
    a = env()
    r = a.build('user')
    assert r['ok'] and r['ticked'] == [1, 2, 3]
    assert set(r['groups']) == {1, 2, 3, 4, 5}
    p = a.preview()
    assert p['preview'].encode('utf-8') == open(p['path'], 'rb').read()
    assert p['sha256'] == feedback.sha256(open(p['path'], 'rb').read())
    assert r['preview'] == p['preview']


def test_every_change_writes_a_new_preview_file(env):
    a = env()
    paths = [a.build('user')['path']]
    paths.append(a.toggle(4)['path'])
    paths.append(a.set_note('Problem: it froze', 'me@example.com')['path'])
    assert len(set(paths)) == 3
    t = a.toggle(4)
    assert t['ticked'] == [1, 2, 3, 5] or 4 not in t['ticked']
    assert 'it froze' in a.preview()['preview']


def test_groups_4_and_5_never_preticked(env):
    assert env().build('user')['ticked'] == [1, 2, 3]


def test_report_records_the_session_options_not_the_window_args(env, monkeypatch):
    a = env(options=('--preset', 'quality'))
    seen = []
    real = sl.report_build

    def spy(*args, **kw):
        seen.append((list(sys.argv), kw.get('argv')))
        return real(*args, **kw)
    monkeypatch.setattr(sl, 'report_build', spy)
    body = json.loads(a.build('user')['preview'])
    argv = body['diagnostics']['run']['argv']
    assert '--gui' not in argv and 'quality' in argv
    # train merge: lane A's explicit options argument; sys.argv is never swapped around report_build()
    assert seen == [(['shramko_goggles_link.py', '--gui'], ['--preset', 'quality'])]
    assert sys.argv == ['shramko_goggles_link.py', '--gui']


def test_nothing_is_sent_without_send(env):
    a = env()
    a.build('user')
    a.toggle(4)
    a.set_note('Problem: x', '')
    a.preview()
    assert env.site.bodies == []


def test_send_posts_exactly_the_last_preview(env):
    a = env()
    a.build('user')
    a.set_note('Problem: froze', '')
    pv = a.preview()
    assert not env.site.bodies
    r = a.send()
    assert r['ok'] and r['sent'] and r['id'] == 'R-20261204-0001' and not r['queued']
    assert env.site.bodies == [open(pv['path'], 'rb').read()]


def test_body_passes_the_sites_parse_app_report(env):
    import importlib.util
    import os
    srv = 'C:/dev/shramko-drony-bydgoszcz/api/server.py'
    if not os.path.exists(srv):
        pytest.skip('site repo not on this machine')
    a = env()
    a.build('user')
    a.set_note('Problem: froze', 'me@example.com')
    a.send()
    spec = importlib.util.spec_from_file_location('site_server_copy', srv)
    try:
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as e:  # noqa: BLE001
        pytest.skip('site module not importable here: %r' % (e,))
    out = mod.parse_app_report(json.loads(env.site.bodies[0]))
    assert out


def test_dead_url_queues(env, tmp_path):
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    a = env(url='http://127.0.0.1:%d/api/app-report' % port)
    a.build('user')
    r = a.send()
    assert r['ok'] and r['queued'] and not r['sent']
    assert list(feedback.queue_dir().glob('q-*.json'))


def test_refused_gives_copy_and_issue_fallback(env):
    a = env(code=400)
    a.build('user')
    r = a.send()
    assert r['ok'] and not r['sent'] and not r['queued']
    assert r['issue_url'].startswith('https://github.com/') and r['copy_text']


def test_send_without_build_fails_plainly(env):
    r = env().send()
    assert not r['ok'] and r['error']['code'] == 'no_report'


def test_offer_error_trouble_unclean(env, monkeypatch):
    a = env()
    a.session.emit('session_end', {'kind': 'picture', 'reason': 'ended', 'clean': False, 'text': 'x'})
    assert ('report_offer', {'trigger': 'error', 'text': rp.OFFER_TEXT['error']}) in a.emitted
    b = env()
    monkeypatch.setattr(sl, 'trouble_reasons', lambda p: ['the picture stopped'])
    sl.FB['state'] = object()
    b.session.emit('session_end', {'kind': 'picture', 'reason': 'ended', 'clean': True, 'text': 'x'})
    t = [p for n, p in b.emitted if n == 'report_offer']
    assert t and t[0]['trigger'] == 'trouble' and 'the picture stopped' in t[0]['text']
    c = env()
    sl.FB['prev'] = ('unclean', sl.LOG['path'])
    c.session.emit('status', {'state': 'waiting', 'kind': 'picture', 'text': ''})
    c.session.emit('status', {'state': 'picture', 'kind': 'picture', 'text': ''})
    u = [p for n, p in c.emitted if n == 'report_offer']
    assert len(u) == 1 and u[0]['trigger'] == 'unclean'
    assert c.build('unclean')['ok']
    assert js.REPORT_TRIGGERS and 'unclean' in js.REPORT_TRIGGERS
