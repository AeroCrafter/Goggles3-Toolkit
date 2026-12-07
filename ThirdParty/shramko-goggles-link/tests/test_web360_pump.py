"""Lane t3-a latency stage L2: the web360 pose pump passes on every new pose of the goggles (100 a second).

No browser, no adb, no goggles: a fake CDP and adapter in this process, a fake 100 Hz pose source that writes the
sender's stats exactly as `reader_loop` does (pose, pose_t, pose_pt, pose_seq, then the event).

- Rate and age: with the session's monotonic clock replaced by a 15.625 ms one (Python 3.11 on Windows:
  GetTickCount64) and with a fine one, at least 98 sends a second and pose age at send p95 <= 2 ms. The old pump
  (`db77e2d`: rate gate on `time.monotonic` plus a 2 ms poll) gives ~64 and ~89 a second here.
- A stuck page: nothing queues; while the page has not answered no pose goes, then the newest one; the poses in
  between are counted as skipped.
- reader_loop numbers each pose and sets the event; the pump ends quietly on stop.
"""
import math
import queue
import socket
import threading
import time
import types

import pytest

import ep_protocol as ep
import eyepiece_pc as ep_pc
from web360 import session

TICK = 0.015625


def _coarse():
    return math.floor(time.perf_counter() / TICK) * TICK


class FakeCDP:
    dead = False

    def __init__(self):
        self.events = queue.Queue()
        self.stuck = False

    def evaluate(self, expr, timeout=30.0, **_k):
        if 'readyState' in expr:
            return {'site': 'youtube', 'fs': True}
        return None

    def send(self, *_a, **_k):
        return {}

    def inflight(self):
        return (session.MAX_INFLIGHT, 0.1) if self.stuck else (0, 0.0)


class FakeAdapter:
    def __init__(self, cdp):
        self.cdp = cdp
        self.log = []       # (perf_counter at send, site yaw = pose number)

    def set(self, sy, sp, sr=0.0, extra=''):
        self.log.append((time.perf_counter(), sy))

    def close(self):
        pass


class PoseSource:
    """100 Hz, on a fine schedule; pose number k has yaw k; `made[k]` = perf_counter when it was written."""

    def __init__(self, stats, mono, hz=100.0):
        self.stats, self.mono, self.hz = stats, mono, hz
        self.made = {}
        self.k = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        t0 = time.perf_counter()
        while not self._stop.is_set():
            self.k += 1
            k = self.k
            s = self.stats
            now = time.perf_counter()
            self.made[k] = now
            s['pose'] = {'t_dev_us': k * 10000, 'yaw': float(k), 'pitch': 0.0, 'roll': 0.0, 'active': 1}
            s['pose_t'] = self.mono()
            s['pose_pt'] = now
            s['pose_seq'] = s.get('pose_seq', 0) + 1
            ev = s.get('pose_event')
            if ev is not None:
                ev.set()
            nxt = t0 + k / self.hz
            while True:
                d = nxt - time.perf_counter()
                if d <= 0:
                    break
                time.sleep(d if d > 0.002 else 0)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        self._t.join(2)


def _session(monkeypatch, mono):
    fake_time = types.SimpleNamespace(monotonic=mono, perf_counter=time.perf_counter, time=time.time,
                                      sleep=time.sleep)
    monkeypatch.setattr(session, 'time', fake_time)
    stats = {'pose_event': threading.Event()}
    lines = []
    s = session.Web360Session('http://127.0.0.1:9/x', stats, say=lines.append, status_every=1e9)
    cdp = FakeCDP()
    s.cdp, s.adapter, s.site, s.fs, s.state = cdp, FakeAdapter(cdp), 'youtube', True, 'track'
    s.pose_map.site = lambda y, p, r: (y, p, r)
    return s, stats, lines


def _run(s, sec):
    errs = []
    t = threading.Thread(target=lambda: _guard(s._loop, errs), daemon=True)
    t.start()
    time.sleep(sec)
    s._stop.set()
    t.join(3)
    return t, errs


def _guard(fn, errs):
    try:
        fn()
    except Exception as e:      # noqa: BLE001 - reported by the test
        errs.append(repr(e))


@pytest.mark.parametrize('clock', ['coarse', 'fine'])
def test_pump_sends_every_pose(monkeypatch, clock):
    mono = _coarse if clock == 'coarse' else time.perf_counter
    s, stats, _ = _session(monkeypatch, mono)
    with PoseSource(stats, mono) as src:
        time.sleep(0.2)
        t, errs = _run(s, 3.3)
    log = s.adapter.log
    lo, hi = log[0][0] + 0.3, log[-1][0] - 0.05
    win = [(t_s, sy) for t_s, sy in log if lo <= t_s <= hi]
    rate = (len(win) - 1) / (win[-1][0] - win[0][0])
    ages = sorted((t_s - src.made[int(round(sy))]) * 1000.0 for t_s, sy in win)
    age95 = ages[int(math.ceil(0.95 * len(ages))) - 1]
    print('\n%s clock: %.1f sends/s, pose age at send p95 %.2f ms (n %d), skipped %s'
          % (clock, rate, age95, len(win), getattr(s, 'skipped', '?')))
    assert not errs and not t.is_alive(), errs
    assert rate >= 98.0 and age95 <= 2.0, '%s clock: %.1f sends/s, age p95 %.2f ms' % (clock, rate, age95)


def test_stuck_page_queues_nothing_and_the_newest_goes(monkeypatch):
    s, stats, _ = _session(monkeypatch, time.perf_counter)
    with PoseSource(stats, time.perf_counter) as src:
        t = threading.Thread(target=s._loop, daemon=True)
        t.start()
        time.sleep(0.3)
        s.adapter.cdp.stuck = True
        time.sleep(0.02)
        n_stuck = len(s.adapter.log)
        time.sleep(0.5)
        assert len(s.adapter.log) == n_stuck            # nothing went while the page did not answer
        held_k = src.k
        s.adapter.cdp.stuck = False
        time.sleep(0.05)
        s._stop.set()
        t.join(3)
    after = s.adapter.log[n_stuck:]
    assert after and int(after[0][1]) >= held_k         # the first after the stall is the newest, not an old one
    assert s.skipped >= 40 and s.held > 0, (s.skipped, s.held)
    print('\nstuck 0.5 s: %d poses skipped, first after it #%d (newest at release #%d)'
          % (s.skipped, int(after[0][1]), held_k))


def test_reader_loop_numbers_poses_and_wakes_the_pump():
    a, b = socket.socketpair()
    stats = {'pose_event': threading.Event()}
    stop = threading.Event()
    sent = []
    track = types.SimpleNamespace(send=sent.append)
    t = threading.Thread(target=ep_pc.reader_loop, args=(b, stats, track, stop, print), daemon=True)
    t.start()
    try:
        body = ep._POSE.pack(1234, 10.0, 2.0, 0.5, 1, 0, 0)
        a.sendall((ep.header(ep.EP_POSE, len(body)) + body) * 3)
        assert stats['pose_event'].wait(2.0)
        end = time.monotonic() + 2
        while stats.get('pose_seq', 0) < 3 and time.monotonic() < end:
            time.sleep(0.01)
        assert stats['pose_seq'] == 3 and abs(stats['pose']['yaw'] - 10.0) < 1e-6
        assert 0 <= time.perf_counter() - stats['pose_pt'] < 2.0 and len(sent) == 3
    finally:
        stop.set()
        a.close()
        t.join(2)
        b.close()


def test_pump_ends_quietly_on_stop(monkeypatch):
    errs = []
    old = threading.excepthook
    monkeypatch.setattr(threading, 'excepthook', lambda a: errs.append(repr(a.exc_value)))
    s, stats, _ = _session(monkeypatch, time.perf_counter)
    with PoseSource(stats, time.perf_counter):
        t, run_errs = _run(s, 0.3)
    s.stop(timeout=2)
    threading.excepthook = old
    names = [x.name for x in threading.enumerate()]
    assert not errs and not run_errs and not t.is_alive(), (errs, run_errs)
    assert 'web360-pose' not in names, names
