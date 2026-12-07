"""Stage 1 of web360: websocket frame codec, CDP over a local fake server, and (skipped without Chrome or Edge)
a headless browser on about:blank. The browser uses only a temporary profile under U:/Temp/goggles-video/web360-tests/
(else the system temp folder) and every test closes it; nothing here touches goggles or the network."""
import base64
import hashlib
import json
import os
import shutil
import socket
import tempfile
import threading
import time

import pytest

from web360 import browser as wb
from web360 import cdp_ws


def _reader(data):
    buf = bytearray(data)

    def recv_exactly(n):
        if len(buf) < n:
            raise cdp_ws.ConnectionClosed('eof')
        out = bytes(buf[:n])
        del buf[:n]
        return out
    return recv_exactly


# ---- frame codec (always run) ----

def test_rfc6455_masked_hello_example():
    f = cdp_ws.encode_frame(cdp_ws.OP_TEXT, 'Hello', mask=True, mask_key=bytes.fromhex('37fa213d'))
    assert f == bytes.fromhex('818537fa213d7f9f4d5158')
    assert cdp_ws.read_frame(_reader(f)) == (True, cdp_ws.OP_TEXT, b'Hello')


def test_unmasked_hello_and_client_frames_are_masked_by_default():
    assert cdp_ws.read_frame(_reader(bytes.fromhex('810548656c6c6f'))) == (True, 1, b'Hello')
    f = cdp_ws.encode_frame(cdp_ws.OP_TEXT, 'x')
    assert f[1] & 0x80


@pytest.mark.parametrize('n', [0, 1, 125, 126, 127, 65535, 65536, 200000])
def test_length_forms_roundtrip(n):
    payload = os.urandom(n)
    for mask in (True, False):
        f = cdp_ws.encode_frame(cdp_ws.OP_BINARY, payload, mask=mask)
        assert cdp_ws.read_frame(_reader(f)) == (True, cdp_ws.OP_BINARY, payload)
    f = cdp_ws.encode_frame(cdp_ws.OP_BINARY, payload, mask=False)
    assert f[1] == (n if n < 126 else 126 if n < 65536 else 127)


def test_utf8_payload_and_control_frame_limits():
    s = 'zażółć 日本語'
    f = cdp_ws.encode_frame(cdp_ws.OP_TEXT, s)
    assert cdp_ws.read_frame(_reader(f))[2].decode('utf-8') == s
    bad = cdp_ws.encode_frame(cdp_ws.OP_PING, b'x' * 126, mask=False)
    with pytest.raises(cdp_ws.WebSocketError):
        cdp_ws.read_frame(_reader(bad))
    with pytest.raises(cdp_ws.WebSocketError):
        cdp_ws.read_frame(_reader(bytes([0xC1, 0])))  # reserved bit


def test_apply_mask_is_an_involution():
    key = b'\x01\x02\x03\x04'
    d = os.urandom(1001)
    assert cdp_ws.apply_mask(cdp_ws.apply_mask(d, key), key) == d


# ---- websocket + CDP against a local fake server (always run) ----

class _FakeServer:
    """Accepts one ws client, answers CDP commands by id (Runtime.evaluate of 'N' gives N), sends a ping first,
    a fragmented event, then closes on a close frame."""

    def __init__(self):
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.got_pong = threading.Event()
        self.masked_ok = True
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def run(self):
        c, _ = self.srv.accept()
        data = b''
        while b'\r\n\r\n' not in data:
            data += c.recv(4096)
        key = [ln.split(b':', 1)[1].strip() for ln in data.split(b'\r\n') if ln.lower().startswith(b'sec-websocket-key')][0]
        acc = base64.b64encode(hashlib.sha1(key + cdp_ws._GUID).digest())
        c.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                  b'Sec-WebSocket-Accept: ' + acc + b'\r\n\r\n')
        c.sendall(cdp_ws.encode_frame(cdp_ws.OP_PING, b'hi', mask=False))
        ev = json.dumps({'method': 'Test.event', 'params': {'a': 1}}).encode()
        c.sendall(cdp_ws.encode_frame(cdp_ws.OP_TEXT, ev[:5], mask=False, fin=False)
                  + cdp_ws.encode_frame(cdp_ws.OP_CONT, ev[5:], mask=False))

        def rx(n):
            b = b''
            while len(b) < n:
                ch = c.recv(n - len(b))
                if not ch:
                    raise cdp_ws.ConnectionClosed('eof')
                b += ch
            return b
        try:
            while True:
                b1 = rx(2)
                if not b1[1] & 0x80:
                    self.masked_ok = False
                rx_back = b1 + b''
                fin, op, payload = cdp_ws.read_frame(_reader(rx_back + self._rest(rx, b1)))
                if op == cdp_ws.OP_PONG:
                    self.got_pong.set()
                elif op == cdp_ws.OP_CLOSE:
                    c.sendall(cdp_ws.encode_frame(cdp_ws.OP_CLOSE, payload[:2], mask=False))
                    break
                elif op == cdp_ws.OP_TEXT:
                    m = json.loads(payload)
                    if m['method'] == 'Runtime.evaluate':
                        r = {'id': m['id'], 'result': {'result': {'value': eval(m['params']['expression'], {})}}}
                    else:
                        r = {'id': m['id'], 'error': {'code': -32601, 'message': 'nope'}}
                    c.sendall(cdp_ws.encode_frame(cdp_ws.OP_TEXT, json.dumps(r), mask=False))
        except cdp_ws.ConnectionClosed:
            pass
        finally:
            c.close()
            self.srv.close()

    @staticmethod
    def _rest(rx, b1):
        n = b1[1] & 0x7F
        extra = b''
        if n == 126:
            extra = rx(2)
            n = int.from_bytes(extra, 'big')
        elif n == 127:
            extra = rx(8)
            n = int.from_bytes(extra, 'big')
        return extra + rx(4) + rx(n)


def test_cdp_against_fake_server_ping_fragments_errors_close():
    s = _FakeServer()
    c = cdp_ws.CDP('ws://127.0.0.1:%d/devtools/page/x' % s.port)
    try:
        assert s.got_pong.wait(3)  # ping answered by the reader thread
        assert c.evaluate('1+1') == 2
        ev = c.wait_event('Test.event', 3)  # arrived as two fragments
        assert ev['params'] == {'a': 1}
        with pytest.raises(cdp_ws.CDPError):
            c.send('No.such', timeout=3)
        ids = [c.send_nowait('Runtime.evaluate', {'expression': '3'}) for _ in range(5)]
        assert ids == sorted(set(ids))
        assert c.evaluate('40+2') == 42  # still in step after fire-and-forget replies were dropped
    finally:
        c.close()
    s.t.join(3)
    assert s.masked_ok
    assert c.dead


def test_handshake_with_wrong_accept_is_refused():
    srv = socket.socket()
    srv.bind(('127.0.0.1', 0))
    srv.listen(1)

    def run():
        c, _ = srv.accept()
        c.recv(4096)
        c.sendall(b'HTTP/1.1 101 Switching Protocols\r\nSec-WebSocket-Accept: AAAA\r\n\r\n')
        time.sleep(0.5)
        c.close()
    threading.Thread(target=run, daemon=True).start()
    with pytest.raises(cdp_ws.WebSocketError):
        cdp_ws.WebSocket('ws://127.0.0.1:%d/' % srv.getsockname()[1])
    srv.close()


# ---- real headless browser (skipped when no Chrome or Edge) ----

_EXE = wb.find_browser()
needs_browser = pytest.mark.skipif(_EXE is None, reason='no Chrome or Edge found')
# t3-ci: --web360 runs on Windows only (eyepiece_pc.WEB360_OS); finding our browser's process tree by its profile
# argument is checked there (Linux CI found no pid of a headless Chrome it had started)
windows_tree = pytest.mark.skipif(os.name != 'nt', reason='our browser process tree by profile: Windows only')
_TEST_ROOT = 'U:/Temp/goggles-video/web360-tests'


@pytest.fixture
def profile():
    root = _TEST_ROOT if os.path.isdir('U:/Temp') else tempfile.gettempdir()
    os.makedirs(root, exist_ok=True)
    d = tempfile.mkdtemp(prefix='p-', dir=root)
    yield d
    shutil.rmtree(d, ignore_errors=True)


@windows_tree
@needs_browser
def test_browser_launch_evaluate_burst_and_clean_close(profile):
    b = wb.Browser.launch(profile, headless=True)
    try:
        assert b.port and b.port > 0
        ours = b.pids()
        assert ours  # we can see our own process tree by profile folder
        c = b.connect_page()
        try:
            assert c.evaluate('1+1') == 2
            t0 = time.perf_counter()
            for i in range(1000):
                c.send_nowait('Runtime.evaluate', {'expression': 'window.__n=%d' % i})
            assert c.evaluate('window.__n') == 999  # same socket, in order: all 1000 were run
            dt = time.perf_counter() - t0
            print('1000 fire-and-forget evaluates + final read: %.3f s' % dt)
            assert dt < 2.0
        finally:
            c.close()
    finally:
        b.close()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and wb.process_ids_with_profile(profile):
        time.sleep(0.2)
    assert wb.process_ids_with_profile(profile) == []
    assert b.proc.poll() is not None
    b.close()  # second close is harmless


@windows_tree
@needs_browser
def test_close_when_browser_ignores_us_still_leaves_nothing(profile):
    b = wb.Browser.launch(profile, headless=True)
    pids = b.pids()
    assert pids
    b.port = 1  # cannot reach the debugging port: the fallback (kill our own tree) must clean up
    b.close(timeout=3.0)
    assert wb.process_ids_with_profile(profile) == []
