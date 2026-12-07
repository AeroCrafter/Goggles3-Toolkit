"""Train GUI lane A stage 3a, K1 (live report review-24/gui-a-live-report.md): a window session must keep the
goggles' keep-alive exactly like the console. deadman.progress() counted only the main thread; the window runs the
launcher's main() in its session thread, so the keep-alive stopped PROGRESS_S after install() and the goggles'
watchdog ended every window session (~90 s). Now install(owner=) names the thread whose progress counts: the main
thread for the console (call unchanged), the session thread for the window. Any other thread never counts."""
import threading
import time
import types

import pytest

import gui.jsapi as js
import shramko_goggles_link as sl
from gui import host, stream

import deadman  # noqa: E402,I001 - on sys.path once the launcher is imported
import eyepiece_pc  # noqa: E402
from test_gui_launcher_hook import real_launcher  # noqa: F401 - the fixture: the real main() with fakes


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(deadman, 'time', types.SimpleNamespace(monotonic=c))
    monkeypatch.setattr(deadman, 'STOPPING', threading.Event())
    return c


def _keepalive(monkeypatch, owner):
    touches = []
    ka = deadman.KeepAlive(lambda: touches.append(1), lambda: True, owner=owner)
    ka.progress()                                   # install() marks progress once
    monkeypatch.setattr(deadman, '_INSTALLED', [ka])
    return ka, touches


def _steps(clock, ka, n=10, every_s=10.0, mark=True):
    """n steps of every_s seconds (10 x 10 s = 100 s > PROGRESS_S); each step progress() (if mark) then tick()."""
    out = []
    for _ in range(n):
        clock.t += every_s
        if mark:
            deadman.progress()
        out.append(ka.tick())
    return out


def _in_thread(fn, name):
    box = {}
    th = threading.Thread(target=lambda: box.update(v=fn()), name=name)
    th.start()
    th.join(10)
    return box.get('v')


def test_session_thread_progress_keeps_the_keepalive_past_progress_s(clock, monkeypatch):
    assert 10 * 10.0 > deadman.PROGRESS_S
    box = {}
    gate = threading.Event()
    session = threading.Thread(target=lambda: (gate.wait(5), box.update(v=_steps(clock, box['ka']))),
                               name='ggl-session')
    box['ka'], touches = _keepalive(monkeypatch, owner=session)
    session.start()
    gate.set()
    session.join(10)
    assert box['v'] == [True] * 10 and len(touches) == 10


def test_side_thread_progress_never_feeds_the_keepalive(clock, monkeypatch):
    session = threading.Thread(target=lambda: None, name='ggl-session')
    ka, touches = _keepalive(monkeypatch, owner=session)
    ticks = _in_thread(lambda: _steps(clock, ka), 'ggl-pose')          # a side thread marks progress: ignored
    assert ticks[:4] == [True] * 4 and ticks[4:] == [False] * 6       # 40 s within PROGRESS_S, then silence
    clock.t += 1.0
    deadman.progress()                              # the main thread is not the window session's owner either
    assert ka.tick() is False


def test_console_owner_is_the_main_thread_as_before(clock, monkeypatch):
    ka, touches = _keepalive(monkeypatch, owner=None)
    assert _steps(clock, ka) == [True] * 10                             # main thread: counts (the console)
    assert _in_thread(lambda: _steps(clock, ka), 'side')[4:] == [False] * 6


# -- the launcher's install() call ----------------------------------------------------------------------------

def _record_install(monkeypatch):
    calls = []
    monkeypatch.setattr(deadman, 'install',
                        lambda *a, **k: calls.append((a, k, threading.current_thread())))
    return calls


def test_window_session_installs_the_deadman_with_its_own_thread_as_owner(real_launcher, monkeypatch):  # noqa: F811
    calls = _record_install(monkeypatch)
    bus = host.Bus()
    session = stream.Session(stream.LauncherCore(guard='held-by-window'), emit=bus.emit, join_s=10)
    assert session.run_session('picture', ['--preset', 'fps']) == js.ok(kind='picture')
    deadline = time.monotonic() + 10
    while 'stats' not in bus.last and time.monotonic() < deadline:
        time.sleep(0.01)
    assert session.clean_stop('button')['clean'] is True
    (args, kw, th), = calls
    assert th.name == 'ggl-session' and th is not threading.main_thread()
    assert kw['owner'] is th                        # the thread that runs main() feeds the keep-alive
    assert set(kw) == {'active', 'log', 'owner'} and kw['log'] is sl.log_only and len(args) == 1


def test_console_install_call_is_unchanged(real_launcher, monkeypatch):  # noqa: F811
    calls = _record_install(monkeypatch)
    monkeypatch.setattr(eyepiece_pc, 'run', lambda args, log=None: None)   # the stream ends at once
    sl.main(['--preset', 'fps'])
    (args, kw, th), = calls
    assert th is threading.main_thread()
    assert set(kw) == {'active', 'log'} and kw['log'] is sl.log_only and len(args) == 1   # no owner: as 1.5.0
