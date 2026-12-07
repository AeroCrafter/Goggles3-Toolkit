"""Minimal RFC 6455 websocket client and a Chrome DevTools Protocol (CDP) client on top of it.

Standard library only: the frozen build has no websocket library. Client side only, plain ws:// on 127.0.0.1.
Frames: text, binary, ping/pong, close, fragmentation on receive; every frame we send is masked (RFC 6455 5.3).
"""
import base64
import hashlib
import json
import os
import queue
import socket
import struct
import threading
import time
import urllib.parse
import urllib.request

OP_CONT, OP_TEXT, OP_BINARY, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA
_GUID = b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
MAX_MESSAGE = 1 << 28


class WebSocketError(Exception):
    pass


class ConnectionClosed(WebSocketError):
    pass


def encode_frame(opcode, payload=b'', mask=True, fin=True, mask_key=None):
    """One frame as bytes. Client frames must be masked; `mask_key` (4 bytes) is for tests only."""
    if isinstance(payload, str):
        payload = payload.encode('utf-8')
    n = len(payload)
    head = bytearray([(0x80 if fin else 0) | opcode])
    flag = 0x80 if mask else 0
    if n < 126:
        head.append(flag | n)
    elif n < 65536:
        head.append(flag | 126)
        head += struct.pack('>H', n)
    else:
        head.append(flag | 127)
        head += struct.pack('>Q', n)
    if mask:
        key = mask_key if mask_key is not None else os.urandom(4)
        head += key
        payload = apply_mask(payload, key)
    return bytes(head) + payload


def apply_mask(data, key):
    """XOR with the repeating 4-byte key (fast path through big integers)."""
    n = len(data)
    if n == 0:
        return b''
    full = (key * (n // 4 + 1))[:n]
    return (int.from_bytes(data, 'big') ^ int.from_bytes(full, 'big')).to_bytes(n, 'big')


def read_frame(recv_exactly):
    """Parse one frame; `recv_exactly(n)` returns exactly n bytes or raises. -> (fin, opcode, payload)."""
    b0, b1 = recv_exactly(2)
    if b0 & 0x70:
        raise WebSocketError('reserved bits set')
    fin, opcode = bool(b0 & 0x80), b0 & 0x0F
    n = b1 & 0x7F
    if n == 126:
        n = struct.unpack('>H', recv_exactly(2))[0]
    elif n == 127:
        n = struct.unpack('>Q', recv_exactly(8))[0]
    if n > MAX_MESSAGE:
        raise WebSocketError('frame too large')
    key = recv_exactly(4) if b1 & 0x80 else None
    payload = recv_exactly(n) if n else b''
    if key:
        payload = apply_mask(payload, key)
    if opcode >= 0x8 and (not fin or n > 125):
        raise WebSocketError('bad control frame')
    return fin, opcode, payload


class WebSocket:
    """Blocking client. recv() is meant for one reader thread; send*() is thread safe."""

    def __init__(self, url, timeout=10.0):
        u = urllib.parse.urlsplit(url)
        if u.scheme != 'ws' or not u.hostname:
            raise WebSocketError('only ws:// URLs are supported')
        self.sock = socket.create_connection((u.hostname, u.port or 80), timeout=timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._send_lock = threading.Lock()
        self.closed = False
        self._buf = bytearray()
        key = base64.b64encode(os.urandom(16)).decode()
        path = (u.path or '/') + ('?' + u.query if u.query else '')
        host = u.hostname + (':%d' % u.port if u.port else '')
        req = ('GET %s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
               'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n' % (path, host, key))
        self.sock.sendall(req.encode('ascii'))
        head = b''
        while b'\r\n\r\n' not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise WebSocketError('handshake: connection closed')
            head += chunk
            if len(head) > 65536:
                raise WebSocketError('handshake: reply too long')
        head, _, rest = head.partition(b'\r\n\r\n')
        self._buf += rest
        lines = head.decode('latin-1').split('\r\n')
        if ' 101 ' not in lines[0] + ' ':
            raise WebSocketError('handshake refused: ' + lines[0])
        hdr = {k.strip().lower(): v.strip() for k, v in (ln.split(':', 1) for ln in lines[1:] if ':' in ln)}
        want = base64.b64encode(hashlib.sha1(key.encode() + _GUID).digest()).decode()
        if hdr.get('sec-websocket-accept') != want:
            raise WebSocketError('handshake: bad Sec-WebSocket-Accept')
        self.sock.settimeout(None)

    def _recv_exactly(self, n):
        while len(self._buf) < n:
            try:
                chunk = self.sock.recv(max(65536, n - len(self._buf)))
            except OSError as e:
                raise ConnectionClosed(str(e))
            if not chunk:
                raise ConnectionClosed('peer closed')
            self._buf += chunk
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _send_raw(self, data):
        with self._send_lock:
            if self.closed:
                raise ConnectionClosed('closed')
            try:
                self.sock.sendall(data)
            except OSError as e:
                raise ConnectionClosed(str(e))

    def send_text(self, text):
        self._send_raw(encode_frame(OP_TEXT, text))

    def send_binary(self, data):
        self._send_raw(encode_frame(OP_BINARY, data))

    def ping(self, data=b''):
        self._send_raw(encode_frame(OP_PING, data))

    def recv(self):
        """Next complete data message: str for text, bytes for binary. Answers ping, ends on close."""
        parts, kind = [], None
        while True:
            fin, op, payload = read_frame(self._recv_exactly)
            if op == OP_PING:
                try:
                    self._send_raw(encode_frame(OP_PONG, payload))
                except ConnectionClosed:
                    pass
            elif op == OP_PONG:
                pass
            elif op == OP_CLOSE:
                try:
                    self._send_raw(encode_frame(OP_CLOSE, payload[:2]))
                except ConnectionClosed:
                    pass
                self._shutdown()
                raise ConnectionClosed('close frame')
            elif op in (OP_TEXT, OP_BINARY):
                if kind is not None:
                    raise WebSocketError('new message inside a fragmented one')
                kind = op
                parts = [payload]
                if fin:
                    break
            elif op == OP_CONT:
                if kind is None:
                    raise WebSocketError('continuation without start')
                parts.append(payload)
                if fin:
                    break
            else:
                raise WebSocketError('unknown opcode %d' % op)
        data = b''.join(parts)
        return data.decode('utf-8') if kind == OP_TEXT else data

    def _shutdown(self):
        self.closed = True
        try:
            self.sock.close()
        except OSError:
            pass

    def close(self):
        if not self.closed:
            try:
                self._send_raw(encode_frame(OP_CLOSE, struct.pack('>H', 1000)))
            except ConnectionClosed:
                pass
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self._shutdown()


class CDPError(Exception):
    pass


class CDP:
    """CDP session on one websocket (a page target or the browser). Replies by id, events on a queue."""

    def __init__(self, ws_url, timeout=10.0):
        self.ws = WebSocket(ws_url, timeout=timeout)
        self._id = 0
        self._id_lock = threading.Lock()
        self._pending = {}
        self._out = {}          # send_nowait id -> perf_counter at send, until the browser answers
        self.events = queue.Queue()
        self.listeners = []
        self.dead = False
        self._t = threading.Thread(target=self._rx, name='cdp-rx', daemon=True)
        self._t.start()

    def _rx(self):
        try:
            while True:
                msg = self.ws.recv()
                if not isinstance(msg, str):
                    continue
                m = json.loads(msg)
                if 'id' in m:
                    self._out.pop(m['id'], None)
                    slot = self._pending.pop(m['id'], None)
                    if slot:
                        slot[1] = m
                        slot[0].set()
                else:
                    self.events.put(m)
                    for fn in list(self.listeners):
                        try:
                            fn(m)
                        except Exception:
                            pass
        except Exception:
            pass
        finally:
            self.dead = True
            for slot in list(self._pending.values()):
                slot[0].set()

    def _next_id(self):
        with self._id_lock:
            self._id += 1
            return self._id

    def send(self, method, params=None, timeout=30.0, session_id=None):
        """Send a command and wait for its reply; returns `result`, raises CDPError on an error reply."""
        if self.dead:
            raise CDPError('%s: connection closed' % method)
        i = self._next_id()
        slot = [threading.Event(), None]
        self._pending[i] = slot
        try:
            self.ws.send_text(self._body(i, method, params, session_id))
        except Exception as e:      # a reset socket: every CDP failure is a CDPError (the session reconnects)
            self._pending.pop(i, None)
            raise CDPError('%s: connection closed (%s)' % (method, e)) from e
        if not slot[0].wait(timeout):
            self._pending.pop(i, None)
            raise CDPError('%s: no reply in %.1f s' % (method, timeout))
        m = slot[1]
        if m is None:
            raise CDPError('%s: connection closed' % method)
        if 'error' in m:
            raise CDPError('%s: %s' % (method, m['error']))
        return m.get('result', {})

    def send_nowait(self, method, params=None, session_id=None):
        """Fire and forget: the reply (if any) is dropped. Returns the command id. `inflight()` counts the ones
        the browser has not answered yet (a slow or stuck page)."""
        i = self._next_id()
        self._out[i] = time.perf_counter()
        try:
            self.ws.send_text(self._body(i, method, params, session_id))
        except Exception:
            self._out.pop(i, None)
            raise
        return i

    def inflight(self):
        """(count, age in s of the oldest) of send_nowait commands without an answer yet."""
        out = list(self._out.values())
        return len(out), (time.perf_counter() - min(out)) if out else 0.0

    @staticmethod
    def _body(i, method, params, session_id):
        d = {'id': i, 'method': method, 'params': params or {}}
        if session_id:
            d['sessionId'] = session_id
        return json.dumps(d, separators=(',', ':'))

    def evaluate(self, expression, await_promise=False, timeout=30.0):
        r = self.send('Runtime.evaluate', {'expression': expression, 'returnByValue': True,
                                           'awaitPromise': await_promise}, timeout=timeout)
        if 'exceptionDetails' in r:
            raise CDPError('evaluate: ' + json.dumps(r['exceptionDetails'])[:600])
        return r.get('result', {}).get('value')

    def wait_event(self, method, timeout=10.0):
        """Next queued event with this method (other events are dropped)."""
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                raise CDPError('event %s: timeout' % method)
            try:
                m = self.events.get(timeout=left)
            except queue.Empty:
                raise CDPError('event %s: timeout' % method)
            if m.get('method') == method:
                return m

    def close(self):
        self.ws.close()
        self._t.join(2.0)


def http_json(port, path, timeout=3.0):
    with urllib.request.urlopen('http://127.0.0.1:%d%s' % (port, path), timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def connect_page(port, timeout=10.0):
    """CDP session on the first page target of the browser listening on `port`."""
    pages = [t for t in http_json(port, '/json/list') if t.get('type') == 'page' and t.get('webSocketDebuggerUrl')]
    if not pages:
        raise CDPError('no page target')
    return CDP(pages[0]['webSocketDebuggerUrl'], timeout=timeout)


def connect_browser(port, timeout=10.0):
    """CDP session on the browser target itself (Browser.close and similar)."""
    return CDP(http_json(port, '/json/version')['webSocketDebuggerUrl'], timeout=timeout)
