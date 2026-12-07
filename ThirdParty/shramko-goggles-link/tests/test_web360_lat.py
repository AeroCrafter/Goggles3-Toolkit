"""Lane t3-a latency stage L1 (code part): hop-by-hop stamps of a web360 session and the test-only pose step.

No browser, no adb, no goggles, no real keyboard: a fake CDP and adapter, a fake 100 Hz pose source that writes the
sender's stats as `reader_loop` does, a `latency.FrameJoin` fed with fake PONGs and EP_FRAMEs, a stub Caps Lock LED.

- every hop of `lat: pose->pc | pump | page | draw p50/p95 | cap->send | send->push` is a measured number when its
  source exists, `?` when not (never an estimate); `lat_chain()` gives the sum and the missing hops (for L3);
- the 100 Hz pose goes to the run dir; FS_LEFT logs page focus, visibility and the foreground window;
- `SHRAMKO_WEB360_POSE_STEP` absent: the head pose goes untouched; set: a square wave of at most 5 degrees, each
  edge toggles the LED once and is stamped; the LED is put back at the end, also after an exception.
"""
import os
import queue
import threading
import time
import types

import pytest

import eyepiece_pc as ep_pc
import latency
from web360 import session

ENV = 'SHRAMKO_WEB360_POSE_STEP'
OFF_US = 7_000_000_000      # goggles clock minus PC clock in the fake


def _us():
    return time.perf_counter_ns() // 1000


class FakeCDP:
    dead = False

    def __init__(self):
        self.events = queue.Queue()
        self.page = {'d': [20.0, 30.0, 40.0], 'pg': [1.0, 2.0, 3.0], 'fi': 16.7}
        self.focus = {'f': False, 'v': 'hidden'}

    def evaluate(self, expr, timeout=30.0, **_k):
        if 'readyState' in expr:
            return {'site': 'youtube', 'fs': True}
        if '__gglLat.take' in expr:
            return dict(self.page, now=time.time() * 1000.0, href='x')
        if 'hasFocus' in expr:
            return self.focus
        return None

    def send(self, *_a, **_k):
        return {}

    def inflight(self):
        return (0, 0.0)


class FakeAdapter:
    def __init__(self, cdp):
        self.cdp = cdp
        self.log = []       # (site yaw, the page script's extra)

    def set(self, sy, sp, sr=0.0, extra=''):
        self.log.append((sy, extra))

    def close(self):
        pass


class PoseSource:
    """100 Hz like reader_loop: pose k has yaw 10 + k/100, t_dev_us = PC receive time + OFF_US - 3 ms."""

    def __init__(self, stats):
        self.stats, self.k = stats, 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.is_set():
            self.k += 1
            s, now = self.stats, time.perf_counter()
            s['pose'] = {'t_dev_us': int(now * 1e6) + OFF_US - 3000, 'yaw': 10.0 + self.k / 100.0,
                         'pitch': 1.0, 'roll': 0.0, 'active': 1}
            s['pose_pt'] = now
            s['pose_seq'] = s.get('pose_seq', 0) + 1
            s['pose_event'].set()
            time.sleep(0.01)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        self._t.join(2)


class FakeLed:
    def __init__(self, on=False):
        self.on, self.calls = on, 0

    def state(self):
        return self.on

    def toggle(self):
        self.calls += 1
        self.on = not self.on
        return True


def _join_with_frames():
    """A FrameJoin with a trusted clock fit (RTT 200 us) and 50 frames: capture->send 40 ms, send->push 9 ms."""
    j = latency.FrameJoin()
    t = _us() - 30_000_000
    for i in range(25):
        tp = t + i * 1_000_000
        j.pong(tp, tp + 100 + OFF_US, tp + 200)
    now = _us()
    for k in range(50):
        ts = now - 1_000_000 + k * 10_000
        j.sent(k, ts, ts - 40_000)
        j.frame({'pts': k, 't_recv': ts + OFF_US + 4_000, 't_shown': ts + OFF_US + 9_000})
    return j


def _session(monkeypatch, *, step=None, run_dir=None, join=None, led=None):
    if step is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, step)
    if led is not None:
        from web360 import posestep
        monkeypatch.setattr(posestep, 'CapsLed', lambda: led)
        monkeypatch.setattr(posestep, 'HALF_S', 0.1)
    stats = {'pose_event': threading.Event()}
    if join is not None:
        stats['latency'], stats['lat_lock'] = join, threading.Lock()
    lines = []
    s = session.Web360Session('http://127.0.0.1:9/x', stats, say=lines.append, status_every=1e9, run_dir=run_dir)
    cdp = FakeCDP()
    s.cdp, s.adapter, s.site, s.fs, s.state = cdp, FakeAdapter(cdp), 'youtube', True, 'track'
    s.pose_map.site = lambda y, p, r: (y, p, r)
    return s, stats, lines


def _pump(s, stats, sec):
    with PoseSource(stats):
        t = threading.Thread(target=s._pump, daemon=True)
        t.start()
        time.sleep(sec)
        s._stop.set()
        t.join(3)
    assert not t.is_alive()


def test_all_hops_stamped_on_one_clock(monkeypatch, tmp_path):
    s, stats, _ = _session(monkeypatch, run_dir=str(tmp_path), join=_join_with_frames())
    _pump(s, stats, 0.5)
    s._pull()                   # measures the page clock offset; the page hop counts from the next pull
    s._pull()
    h = s.lat_hops()
    line, (total, missing) = s.lat_line(), s.lat_chain()
    print('\n' + line + '\nchain %.2f ms, missing %s' % (total, missing))
    assert '?' not in line and missing == [], line
    assert 2.5 <= h['pose->pc'] <= 8.0, h           # 3 ms in the fake + the pump's own receive stamp
    assert abs(h['_pose_err'] - 0.1) < 1e-6         # RTT_min / 2
    assert 0 <= h['pump'] < 15 and h['page'] == 3.0 and h['draw'] == (30.0, 40.0), h
    assert abs(h['cap->send'] - 40.0) < 0.01 and abs(h['send->push'] - 9.0) < 0.05, h
    assert abs(total - sum(h[k] for k in ('pose->pc', 'pump', 'page', 'cap->send', 'send->push')) - 40.0) < 0.02
    assert all('__gglLat.mark(' in extra for _y, extra in s.adapter.log)     # the page stamps each send
    rows = (tmp_path / session.POSE_LOG).read_text(encoding='utf-8').splitlines()
    assert rows[0] == 't_dev_us,t_pc_rx_us,t_pc_send_us,yaw,pitch,roll' and len(rows) >= 30, rows[:3]
    assert len(rows[1].split(',')) == 6


def test_unknown_hops_print_question_mark(monkeypatch, tmp_path):
    s, stats, _ = _session(monkeypatch)
    line, (total, missing) = s.lat_line(), s.lat_chain()
    assert line.startswith('web360 lat: pose->pc ? | pump ? | page ? | draw ? | cap->send ? | send->push ?'), line
    assert total == 0.0 and missing == list(session.LAT_HOPS)
    # a stream without a trusted clock fit: pose->pc and send->push stay unknown, cap->send needs no fit
    j = latency.FrameJoin()
    now = _us()
    for k in range(10):
        j.sent(k, now + k, now + k - 12_000)
        j.frame({'pts': k, 't_recv': 1, 't_shown': 2})
    s2, stats2, _ = _session(monkeypatch, join=j)
    _pump(s2, stats2, 0.2)
    h = s2.lat_hops()
    assert h['pose->pc'] is None and h['send->push'] is None and abs(h['cap->send'] - 12.0) < 0.01, h
    assert s2.lat_chain()[1] == ['pose->pc', 'page', 'draw', 'send->push']
    assert not os.listdir(tmp_path)                 # no run dir given: no pose file anywhere


def test_status_says_the_lat_line(monkeypatch):
    s, stats, lines = _session(monkeypatch)
    s.status_every = 0.05
    with PoseSource(stats):
        t = threading.Thread(target=s._loop, daemon=True)
        t.start()
        time.sleep(0.4)
        s._stop.set()
        t.join(3)
    assert any(x.startswith('web360 lat: pose->pc') for x in lines), lines[-3:]


def test_fs_left_logs_focus_visibility_foreground(monkeypatch):
    s, _stats, _ = _session(monkeypatch)
    monkeypatch.setattr(session, 'foreground_window', lambda: "'Notepad' (Notepad)")
    line = s._fs_left_facts()
    assert line == "web360 log: full screen left: page focus False, visibility hidden, foreground window " \
                   "'Notepad' (Notepad)", line


def test_switch_absent_leaves_the_pose_untouched(monkeypatch):
    s, stats, lines = _session(monkeypatch)
    assert s.step is None and not any('TEST MODE' in x for x in lines)
    _pump(s, stats, 0.3)
    yaws = [y for y, _e in s.adapter.log]
    assert len(yaws) >= 20 and all(y > 10.0 for y in yaws) and yaws == sorted(yaws), yaws[:5]
    for bad in ('', 'abc', '0', '-2'):
        monkeypatch.setenv(ENV, bad)
        said = []
        assert session.Web360Session('about:blank', {}, say=said.append).step is None
        assert not any('TEST MODE' in x for x in said)
    # no other way to switch it on: no option, no config key anywhere in the product's source
    root = os.path.dirname(os.path.dirname(os.path.abspath(ep_pc.__file__)))
    hits = []
    for d, _dirs, files in os.walk(root):
        if any(p in d for p in ('.git', 'tests', 'docs', 'node_modules', 'installer-out')):
            continue
        for f in files:
            if f.endswith(('.py', '.json', '.ini', '.toml', '.cfg', '.bat', '.cmd', '.ps1')):
                p = os.path.join(d, f)
                with open(p, encoding='utf-8', errors='replace') as fh:
                    txt = fh.read()
                if 'POSE_STEP' in txt or 'pose-step' in txt or 'pose_step' in txt:
                    hits.append(os.path.relpath(p, root))
    assert sorted(hits) == [os.path.join('eyepiece-pc', 'web360', 'posestep.py')], hits


def test_step_square_wave_led_balanced(monkeypatch):
    led = FakeLed(on=True)
    s, stats, lines = _session(monkeypatch, step='9', led=led)
    assert s.step is not None and s.step.deg == 5.0                  # clamped to 5 degrees
    assert sum('TEST MODE' in x for x in lines) == 1
    _pump(s, stats, 0.75)
    yaws = [y for y, _e in s.adapter.log]
    edges = s.step.edges
    flips = sum(1 for a, b in zip(yaws, yaws[1:]) if a != b)
    print('\nstep: %d sends, %d edges, %d LED calls, LED back on: %s' % (len(yaws), len(edges), led.calls, led.on))
    assert set(yaws) == {0.0, 5.0} and len(edges) >= 5 and flips == len(edges), (set(yaws), len(edges), flips)
    assert sum(x.startswith('web360 step: edge ') for x in lines) == len(edges)
    assert all(b[0] > a[0] for a, b in zip(edges, edges[1:]))
    assert led.on is True and led.calls % 2 == 0, (led.on, led.calls)   # balanced, as it was


def test_led_restored_after_an_exception(monkeypatch):
    led = FakeLed(on=False)
    s, _stats, _ = _session(monkeypatch, step='3', led=led)
    s.step.pose()
    s.step.pose(s.step.t0 + 0.15)
    s.step.edge()                       # one edge: LED on
    assert led.on is True

    def boom():
        raise RuntimeError('page gone')
    monkeypatch.setattr(s, '_pump_run', boom)
    with pytest.raises(RuntimeError):
        s._pump()
    assert led.on is False and led.calls == 2 and s.step.closed
    s.step.close()
    assert led.calls == 2               # a second close does nothing


def test_link_gives_the_session_the_stream_join_and_run_dir(monkeypatch):
    got = {}

    class Fake:
        def __init__(self, target, pose, **kw):
            got.update(kw)

        def start(self):
            return True

        def stop(self, timeout=15.0):
            pass

    monkeypatch.setattr(ep_pc, 'WEB360_FACTORY', Fake)
    args = types.SimpleNamespace(web360='deovr', latprobe_dir='U:/run')
    link = ep_pc.Web360Link(args, log=lambda *_a: None)
    j, lock = latency.FrameJoin(), threading.Lock()
    link.picture({'latency': j, 'lat_lock': lock})
    try:
        assert got['run_dir'] == 'U:/run' and got['lat_meta']() == (j, lock)
    finally:
        link.stop()
