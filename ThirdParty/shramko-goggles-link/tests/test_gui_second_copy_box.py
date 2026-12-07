"""Lane gui-a2-fix FA2-1 (G8 A2, lead 26): the refused second copy (windowed build, no console) said "closes by
itself" but lived > 5 min: its message box (gui.message -> MessageBoxW) was modal with no timeout. Now the second
copy's box closes by itself within SECOND_COPY_BOX_S (~10 s) and the copy starts nothing; a start error's box still
waits for OK. Fake user32 only: no real box, no window, no goggles."""
import ctypes
import os
import threading
import time
import types

import pytest

import gui
from gui import host

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='the message box is Windows only')


class FakeUser32:
    def __init__(self, timed=True):
        self.calls = []
        self.block = threading.Event()
        if timed:
            self.MessageBoxTimeoutW = self._timed

    def _timed(self, hwnd, text, title, flags, lang, ms):
        self.calls.append(('timeout', ms))
        return 32000                                # MB_TIMEDOUT

    def MessageBoxW(self, hwnd, text, title, flags):
        self.calls.append(('modal',))
        self.block.wait(5)                          # a box nobody clicks
        return 1


def _fake(monkeypatch, user32, code=3):
    k32 = types.SimpleNamespace(GetConsoleWindow=lambda: 0)     # the windowed build: no console
    monkeypatch.setattr(ctypes, 'windll', types.SimpleNamespace(kernel32=k32, user32=user32), raising=False)
    monkeypatch.setattr(gui, 'no_child_consoles', lambda: True)
    if code is not None:
        monkeypatch.setattr(host, 'main', lambda argv: code)


def test_second_copy_box_closes_by_itself(monkeypatch):
    u = FakeUser32()
    _fake(monkeypatch, u)
    t0 = time.monotonic()
    assert gui.launch([]) == 3
    assert time.monotonic() - t0 < 1.5
    assert len(u.calls) == 1 and u.calls[0][0] == 'timeout' and 0 < u.calls[0][1] <= 10000


def test_second_copy_without_the_timed_box_still_returns(monkeypatch):
    u = FakeUser32(timed=False)
    _fake(monkeypatch, u)
    monkeypatch.setattr(gui, 'SECOND_COPY_BOX_S', 0.3, raising=False)
    t0 = time.monotonic()
    assert gui.launch([]) == 3
    assert time.monotonic() - t0 < 2.5                 # not the 5 s the unclicked box would hold it
    u.block.set()


def test_a_start_error_box_still_waits_for_ok(monkeypatch):
    u = FakeUser32()
    u.block.set()
    _fake(monkeypatch, u, code=None)

    def boom(argv):
        raise RuntimeError('WebView2 missing')
    monkeypatch.setattr(host, 'main', boom)
    with pytest.raises(RuntimeError):
        gui.launch([])
    assert u.calls == [('modal',)]


def test_second_copy_starts_nothing(monkeypatch):
    import shramko_goggles_link as sl

    def refused(argv):
        raise SystemExit(sl.SECOND_COPY_RC)

    def no_build(*a, **k):
        raise AssertionError('a second copy builds no session, window or device watch')
    monkeypatch.setattr(sl, 'take_instance_guard', refused)
    monkeypatch.setattr(host, 'build', no_build)
    assert host.main([]) == 3
