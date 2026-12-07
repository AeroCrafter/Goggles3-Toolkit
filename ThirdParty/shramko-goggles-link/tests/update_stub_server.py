"""A local stand-in for the update feed hosts (lane d stage 2 tests). Never touches the network.

`StubServer()` starts `http.server` on 127.0.0.1, port 0, in a daemon thread. Paths:
  /ok/latest.json     200 + ETag with `body` (default: fixtures/normal.json); 304 when If-None-Match matches
  /e500/latest.json   500
  /e429/latest.json   429
  /e404/latest.json   404
  /stall/latest.json  waits 10 s before answering (released at once by close())
  /big/latest.json    200 with a 5 KB body
  /redirect/latest.json  302 to /ok/latest.json
Every request is recorded in `requests` as dict(path=, headers=[(name, value), ...]).
"""
import http.server
import threading
from pathlib import Path

FIX = Path(__file__).resolve().parent / 'update_feed_fixtures'
STALL_S = 10

# The 'garbage.bin' fixture is built here, not stored: gate G6 refuses new binary files in a change.
# A UTF-16 BOM, the start of a feed, then bytes that are not UTF-8 and not JSON.
GARBAGE = b'\xff\xfe{"schema": 1' + bytes((i * 151 + 0xA1) % 256 for i in range(300))


def fixture_bytes(name):
    """Bytes of a feed fixture by name; 'garbage.bin' is generated (see GARBAGE)."""
    return GARBAGE if name == 'garbage.bin' else (FIX / name).read_bytes()


class StubServer:
    def __init__(self, body=None, etag='"feed-v1"'):
        self.body = body if body is not None else (FIX / 'normal.json').read_bytes()
        self.etag = etag
        self.requests = []
        self._release = threading.Event()
        stub = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.0'

            def log_message(self, *args):
                pass

            def _send(self, code, body=b'', headers=()):
                self.send_response(code)
                for k, v in headers:
                    self.send_header(k, v)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def do_GET(self):  # noqa: N802 - http.server naming
                stub.requests.append({'path': self.path, 'headers': list(self.headers.items())})
                kind = self.path.split('/')[1] if self.path.count('/') >= 2 else ''
                if kind == 'ok':
                    if stub.etag and self.headers.get('If-None-Match') == stub.etag:
                        self._send(304, headers=[('ETag', stub.etag)])
                    else:
                        self._send(200, stub.body, [('Content-Type', 'application/json'), ('ETag', stub.etag)])
                elif kind == 'e500':
                    self._send(500, b'oops')
                elif kind == 'e429':
                    self._send(429, b'slow down', [('Retry-After', '60')])
                elif kind == 'e404':
                    self._send(404, b'no')
                elif kind == 'stall':
                    stub._release.wait(STALL_S)
                    try:
                        self._send(200, stub.body)
                    except OSError:
                        pass
                elif kind == 'big':
                    self._send(200, b'{"schema": 1, "pad": "' + b'x' * 5100 + b'"}', [('ETag', '"big"')])
                elif kind == 'redirect':
                    self._send(302, headers=[('Location', '/ok/latest.json')])
                else:
                    self._send(404)

        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.httpd.daemon_threads = True
        self.base = 'http://127.0.0.1:%d' % self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()

    def url(self, kind):
        return '%s/%s/latest.json' % (self.base, kind)

    def close(self):
        self._release.set()
        self.httpd.shutdown()
        self.httpd.server_close()
