"""Train GUI lane A, host: the fallback server binds 127.0.0.1 only, answers only under the per-run token and to a
local Host header, serves the shell (with the API shim) and the manifest, and calls only the contract's methods."""
import http.client
import json
import time

import pytest

import gui.jsapi as js
from gui import host


class Home(js.HomeApi):
    def status(self):
        return js.ok(state='idle', kind=None, text='Ready.', version='9.9.9')


@pytest.fixture
def srv():
    gone = []
    d = js.Desktop(Home(), js.GogglesApi(), js.ReportApi(), js.Session(), version='9.9.9')
    s = host.UiServer(api=d, on_gone=gone.append).start()
    s.gone_calls = gone
    yield s
    s.close()


def req(s, method, path, body=None, host_header=None):
    c = http.client.HTTPConnection('127.0.0.1', s.port, timeout=10)
    c.putrequest(method, path, skip_host=True)
    c.putheader('Host', host_header or '127.0.0.1:%d' % s.port)
    data = json.dumps(body).encode() if body is not None else b''
    if method == 'POST':
        c.putheader('Content-Type', 'application/json')
        c.putheader('Content-Length', str(len(data)))
    c.endheaders()
    if data:
        c.send(data)
    r = c.getresponse()
    out = r.status, r.read()
    c.close()
    return out


def test_binds_loopback_only_with_a_random_port_and_token(srv):
    assert srv.httpd.server_address[0] == '127.0.0.1' and srv.port > 0
    other = host.UiServer()
    try:
        assert other.token != srv.token and len(srv.token) >= 24
    finally:
        other.close()
    assert srv.url == 'http://127.0.0.1:%d/%s/' % (srv.port, srv.token)


@pytest.mark.parametrize('path', ['/', '/shell.html', '/manifest.json', '/wrong-token/', '/wrong-token/manifest.json',
                                  '/api/home/status', '/events'])
def test_no_or_wrong_token_is_403(srv, path):
    assert req(srv, 'GET', path)[0] == 403
    assert req(srv, 'POST', path, {'args': []})[0] == 403


def test_wrong_token_on_the_api_is_403(srv):
    wrong = ('y' if srv.token[0] == 'x' else 'x') + srv.token[1:]     # never the real token (was 'x' + rest: 1 in 64)
    assert wrong != srv.token
    assert req(srv, 'POST', '/%s/api/home/status' % wrong, {'args': []})[0] == 403


def test_foreign_host_header_is_403(srv):
    assert req(srv, 'GET', srv.base, host_header='evil.example:%d' % srv.port)[0] == 403


def test_shell_and_manifest_are_served_under_the_token(srv):
    code, body = req(srv, 'GET', srv.base)
    assert code == 200 and b'id="scr-home"' in body
    assert body.index(b'window.pywebview={api:api') < body.index(b"const ggl = window.ggl")   # shim first
    code, body = req(srv, 'GET', srv.base + 'manifest.json')
    assert code == 200 and len(json.loads(body)['screens']) == 10        # lane D (lead 25): + sim, community
    assert req(srv, 'GET', srv.base + '../host.py')[0] in (403, 404)
    assert req(srv, 'GET', srv.base + '..%2fhost.py')[0] == 404


def test_api_calls_only_contract_methods(srv):
    code, body = req(srv, 'POST', srv.base + 'api/home/status', {'args': []})
    assert code == 200 and json.loads(body)['value']['state'] == 'idle'
    code, body = req(srv, 'POST', srv.base + 'api/desktop/version', {'args': []})
    assert json.loads(body)['value'] == '9.9.9'
    for path in ('api/desktop/closing', 'api/home/_session', 'api/home/__init__', 'api/nope/start'):
        code, body = req(srv, 'POST', srv.base + path, {'args': []})
        assert '__error' in json.loads(body), path


def test_window_host_serves_files_without_api(srv):
    s = host.UiServer(api=None).start()
    try:
        code, body = req(s, 'GET', s.base)
        assert code == 200 and b'window.pywebview={api' not in body
        assert req(s, 'POST', s.base + 'api/home/status', {'args': []})[0] == 403
    finally:
        s.close()


def test_closed_page_ends_in_the_window_close_path(srv, monkeypatch):
    monkeypatch.setattr(host, 'BYE_GRACE_S', 0.2)
    assert req(srv, 'POST', srv.base + 'bye', {})[0] == 204
    deadline = time.monotonic() + 5
    while not srv.gone_calls and time.monotonic() < deadline:
        time.sleep(0.02)
    assert srv.gone_calls == ['the page was closed']


def test_u161_quality_b2_answers_are_strict_json_never_nan(srv, monkeypatch):
    """r1 A2: a NaN / Infinity in an answer must not reach the page (its r.json() rejects it, the screen goes blank)."""
    monkeypatch.setattr(srv, 'call', lambda *a, **k: {'value': {'mbit': float('nan'), 'x': float('inf')}})
    code, body = req(srv, 'POST', '/%s/api/home/status' % srv.token, {'args': []})
    assert code == 200 and b'NaN' not in body and b'Infinity' not in body, body
    # lead 29: a strict-JSON failure the page can show, never a dropped link (that reads as "the program is gone")
    assert json.loads(body) == {'ok': False, 'error': {'code': 'not_json',
                                                      'text': 'The answer had a number that is not a number.'}}
