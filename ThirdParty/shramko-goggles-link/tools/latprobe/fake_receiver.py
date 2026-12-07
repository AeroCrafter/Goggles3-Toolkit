"""Fake goggles receiver for latprobe: answers EP_PING with EP_PONG on its own clock (QPC + offset)
and every EP_VIDEO with an EP_FRAME after a fixed per-frame delay. Loopback only, no device.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import socket
import struct
import threading
import time

import _lp_paths  # noqa: F401
import ep_protocol as ep

OFFSET_US = 123_456_789


def qpc_us():
    return time.perf_counter_ns() // 1000


class FakeBridge(threading.Thread):
    def __init__(self, offset_us=OFFSET_US, decode_us=2500, shown_delay_us=3000, clock=qpc_us):
        super().__init__(daemon=True)
        self.offset_us, self.decode_us, self.shown_delay_us = offset_us, decode_us, shown_delay_us
        self.clock = clock
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]

    def now(self):
        return self.clock() + self.offset_us

    def run(self):
        try:
            c, _ = self.srv.accept()
        except OSError:
            return
        rd = ep.Reader()
        while True:
            try:
                d = c.recv(1 << 20)
            except OSError:
                return
            if not d:
                return
            for t, _f, p in rd.feed(d):
                if t == ep.EP_PING:
                    c.sendall(ep.header(ep.EP_PONG, 16) + p[:8] + struct.pack('<Q', self.now()))
                elif t == ep.EP_VIDEO:
                    pts = struct.unpack_from('<Q', p)[0]
                    tr = self.now()
                    body = ep._FRAME.pack(pts, tr, tr + self.shown_delay_us, self.decode_us, 0, 0, 0)
                    c.sendall(ep.header(ep.EP_FRAME, len(body)) + body)

    def close(self):
        try:
            self.srv.close()
        except OSError:
            pass
