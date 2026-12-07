"""feedback.send / queue_flush against a local fake site (stdlib http.server); the live site is never used."""
import gzip
import hashlib
import http.server
import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest

import feedback as fb

DATA = Path(__file__).parent / 'data' / 'feedback'


class Site:
    def __init__(self, mode='ok'):
        self.mode, self.bodies, self.headers = mode, [], []
        site = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get('Content-Length', 0)))
                site.headers.append(dict(self.headers))
                site.bodies.append(gzip.decompress(raw) if self.headers.get('Content-Encoding') == 'gzip' else raw)
                if site.mode == 'slow':
                    time.sleep(3)
                code, out = {'ok': (201, json.dumps({'ok': True, 'id': 'R-20261204-0001', 'deleteKey': 'k1'})),
                             'garbage': (200, '<html>portal</html>'), 'busy': (429, '{}'), 'bad': (400, '{}'),
                             'big': (413, '{}'), 'down5': (503, 'x'), 'slow': (200, '{}')}[site.mode]
                try:
                    self.send_response(code)
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(out.encode())
                except OSError:
                    pass

        self.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.srv.daemon_threads = True
        self.url = 'http://127.0.0.1:%d/api/app-report' % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def site():
    made = []

    def make(mode='ok'):
        s = Site(mode)
        made.append(s)
        return s
    yield make
    for s in made:
        s.close()


def closed_url():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return 'http://127.0.0.1:%d/api/app-report' % port


def preview(tmp_path, trigger='error'):
    b = fb.collect(DATA / 'issue87-run.txt', trigger, release='1.5.0',
                   ctx=fb.Ctx(users=('vorna',), salt=b's' * 16))
    return fb.Report(b, base=tmp_path).write_preview()


def queued(tmp_path):
    return sorted((tmp_path / 'reports' / 'queue').glob('q-*.json'))


def test_preview_equals_sent(tmp_path, site):
    s = site('ok')
    p = preview(tmp_path)
    logs = []
    r = fb.send(p, release='1.5.0', url=s.url, test=True, base=tmp_path, log=logs.append)
    assert r.status == 'sent' and r.report_id == 'R-20261204-0001' and 'R-20261204-0001' in r.text
    assert s.bodies[0] == p.read_bytes()                              # byte for byte
    assert fb.render_body(json.loads(s.bodies[0])) == p.read_bytes()  # re-rendered body == file bytes
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    assert r.sha256 == digest and any(digest in ln for ln in logs)
    h = {k.lower(): v for k, v in s.headers[0].items()}
    assert h['x-drony-test'] == '1' and h['user-agent'] == 'ShramkoGogglesLink/1.5.0'
    assert not {'cookie', 'authorization'} & set(h)
    sent = json.loads((tmp_path / 'reports' / 'sent.json').read_text())
    assert sent[-1]['id'] == 'R-20261204-0001' and sent[-1]['deleteKey'] == 'k1' and sent[-1]['sha256'] == digest
    assert queued(tmp_path) == []


def test_no_test_header_unless_asked(tmp_path, site):
    s = site('ok')
    fb.send(preview(tmp_path), release='1.5.0', url=s.url, base=tmp_path)
    assert 'x-drony-test' not in {k.lower() for k in s.headers[0]}


@pytest.mark.parametrize('mode,status,kept', [('busy', 'busy', 1), ('bad', 'refused', 0), ('big', 'refused', 0),
                                              ('down5', 'queued', 1), ('garbage', 'error', 0)])   # R20-R3
def test_answers(tmp_path, site, mode, status, kept):
    s = site(mode)
    r = fb.send(preview(tmp_path), release='1.5.0', url=s.url, base=tmp_path)
    assert r.status == status and len(queued(tmp_path)) == kept
    if status in ('refused', 'error'):
        assert 'saved here' in r.text and r.path.endswith('.txt')


@pytest.mark.parametrize('code,status,kept', [(c, 'refused', 0) for c in (400, 401, 403, 404, 405, 410, 413, 415, 422)]
                         + [(c, 'busy' if c == 429 else 'queued', 1) for c in (408, 425, 429, 500, 502, 503)])
def test_final_and_retryable_answers_r20(tmp_path, monkeypatch, code, status, kept):
    """R20-N1: a client error a retry cannot cure is final (dropped, one log line); 408, 425, 429, 5xx are queued."""
    monkeypatch.setattr(fb, '_post', lambda *a, **k: (code, b'{}'))
    logs = []
    r = fb.send(preview(tmp_path), release='1.5.0', url='http://127.0.0.1:9/api/app-report', base=tmp_path,
                log=logs.append)
    assert r.status == status and len(queued(tmp_path)) == kept
    if status == 'refused':
        assert sum('not retried' in ln for ln in logs) == 1


def test_flush_drops_a_final_answer_r20(tmp_path, monkeypatch):
    """R20-N1: a queued item the site answers 415 is dropped by the flush, not re-sent at every start."""
    monkeypatch.setattr(fb, '_post', lambda *a, **k: (503, b''))
    fb.send(preview(tmp_path), release='1.5.0', url='http://127.0.0.1:9/api/app-report', base=tmp_path)
    assert len(queued(tmp_path)) == 1
    monkeypatch.setattr(fb, '_post', lambda *a, **k: (415, b'{"error": "unsupported"}'))
    res = fb.queue_flush(release='1.5.0', url='http://127.0.0.1:9/api/app-report', base=tmp_path)
    assert [r.status for r in res] == ['refused'] and queued(tmp_path) == []


def test_2xx_without_id_is_not_resent_r20(tmp_path, monkeypatch):
    """R20-R3: a 2xx without a valid id is kept as the file ('error'), never queued for a second POST."""
    monkeypatch.setattr(fb, '_post', lambda *a, **k: (201, b'{"ok": true}'))
    r = fb.send(preview(tmp_path), release='1.5.0', url='http://127.0.0.1:9/api/app-report', base=tmp_path)
    assert r.status == 'error' and queued(tmp_path) == [] and r.path.endswith('.txt')


def test_site_down_is_quick_and_queued(tmp_path):
    t = time.monotonic()
    r = fb.send(preview(tmp_path), release='1.5.0', url=closed_url(), base=tmp_path)
    assert r.status == 'queued' and len(queued(tmp_path)) == 1 and time.monotonic() - t < 10


def test_slow_site_bounded(tmp_path, site):
    s = site('slow')
    t = time.monotonic()
    r = fb.send(preview(tmp_path), release='1.5.0', url=s.url, base=tmp_path, deadline_s=1.0)
    assert time.monotonic() - t < 2.5 and r.status == 'queued'


def test_queue_max_3_and_flush(tmp_path, site):
    for i in range(5):
        fb._queue_add(b'{"page": "goggles-app", "n": %d}' % i, i == 4, tmp_path, time.time() + i)
    items = queued(tmp_path)
    assert len(items) == 3 and items[-1].stem.endswith('-test')
    os.utime(items[0], (time.time() - 15 * 86400,) * 2)              # 14 days: dropped, not sent
    s = site('ok')
    got = []
    res = fb.queue_flush(release='1.5.0', url=s.url, base=tmp_path, on_sent=got.append)
    assert [r.status for r in res] == ['sent', 'sent'] and got == ['R-20261204-0001'] * 2
    assert [json.loads(b)['n'] for b in s.bodies] == [3, 4] and queued(tmp_path) == []
    assert 'x-drony-test' not in {k.lower() for k in s.headers[0]}
    assert {k.lower(): v for k, v in s.headers[1].items()}['x-drony-test'] == '1'


def test_flush_keeps_on_429_and_drops_on_400(tmp_path, site):
    fb.send_bytes(b'{"page": "goggles-app"}', release='1.5.0', url=closed_url(), base=tmp_path)
    assert fb.queue_flush(release='1.5.0', url=site('busy').url, base=tmp_path)[0].status == 'busy'
    assert len(queued(tmp_path)) == 1
    assert fb.queue_flush(release='1.5.0', url=site('bad').url, base=tmp_path)[0].status == 'refused'
    assert queued(tmp_path) == []


def test_queue_flush_does_not_delay_start(tmp_path, site):
    fb._queue_add(b'{"page": "goggles-app"}', False, tmp_path, time.time())
    s = site('slow')
    t = time.monotonic()
    th = fb.queue_flush_async(release='1.5.0', url=s.url, base=tmp_path, deadline_s=2.0)
    assert time.monotonic() - t < 0.5 and th.daemon
    th.join(5)
    assert not th.is_alive() and len(queued(tmp_path)) == 1


def test_edited_preview_that_is_not_a_report_is_not_sent(tmp_path, site):
    s = site('ok')
    p = tmp_path / 'report-x-1.txt'
    p.write_text('hello')
    assert fb.send(p, release='1.5.0', url=s.url, base=tmp_path).status == 'refused' and s.bodies == []


def test_live_site_never_used_from_tests(tmp_path, monkeypatch):
    monkeypatch.setattr(fb, '_post', lambda *a, **k: pytest.fail('network used'))
    r = fb.send_bytes(b'{}', release='1.5.0', url=fb.ENDPOINT, base=tmp_path)
    assert r.status == 'error' and queued(tmp_path) == []


def test_never_raises(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError('x')
    monkeypatch.setattr(fb, '_post_bounded', boom)
    assert fb.send_bytes(b'{}', release='1.5.0', url='http://127.0.0.1:9/x', base=tmp_path).status == 'error'
    assert fb.send(tmp_path / 'missing.txt', release='1.5.0').status == 'refused'
    monkeypatch.setattr(fb, 'queue_dir', boom)
    assert fb.queue_flush(release='1.5.0', url='http://127.0.0.1:9/x') == []
