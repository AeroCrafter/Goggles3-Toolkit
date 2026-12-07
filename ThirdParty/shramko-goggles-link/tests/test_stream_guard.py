"""Stage 3 of lane t1-b: no frame pile-up (late-frame drop rule and pile-up guard).

Virtual clock, fake AU source: 100 fps, IDR every 100 frames, 5 ms encode delay.
"""
import threading
import time

import eyepiece_pc as ep_pc

FPS = 100
PERIOD = 1.0 / FPS
ENCODE = 0.005


def capture(i):
    return i * PERIOD


def run_sender(arrivals, send_cost=0.004, end=8.0):
    """Single-threaded sender over (arrival_t, frame index) events. Returns [(send_t, index)]."""
    fq = ep_pc.FreshQueue(FPS, 1)
    sent = []
    pending = sorted(arrivals)
    k = 0
    now = 0.0
    while now < end:
        while k < len(pending) and pending[k][0] <= now:
            t, i = pending[k]
            fq.put(i, i % 100 == 0, t)
            k += 1
        got = fq.pick(now)
        if got is not None:
            sent.append((now, got[0]))
            now += send_cost
        elif k < len(pending):
            now = pending[k][0]
        else:
            break
    return sent, fq


def test_stall_then_flush_sends_no_late_frame():
    # frames captured in [3 s, 5 s) are stuck, then come out of the pipe all at once at 5 s
    arrivals = []
    for i in range(800):
        c = capture(i)
        arrivals.append((5.0 if 3.0 <= c < 5.0 else c + ENCODE, i))
    sent, fq = run_sender(arrivals)
    limit = ep_pc.FRESH_PERIODS * PERIOD
    for t, i in sent:
        assert t - capture(i) <= limit + ENCODE + 1e-9, (t, i)
    assert fq.dropped >= 190
    after = [i for t, i in sent if t >= 5.0]
    assert after[0] % 100 == 0          # first picture after the drop is an IDR
    assert after == list(range(after[0], after[0] + len(after)))  # then an unbroken chain


def test_slow_socket_drops_late_frames_and_waits_for_idr():
    arrivals = [(capture(i) + ENCODE, i) for i in range(400)]
    sent, fq = run_sender(arrivals, send_cost=0.004, end=1.2)
    assert fq.dropped == 0                       # normal pace: nothing dropped
    sent, fq = run_sender(arrivals, send_cost=0.025, end=3.0)   # socket slower than 100 fps
    assert fq.dropped > 0
    for t, i in sent:
        if i % 100:                              # every non-IDR picture is fresh
            assert t - capture(i) <= ep_pc.FRESH_PERIODS * PERIOD + ENCODE + 1e-9


def test_need_restart_without_idr():
    fq = ep_pc.FreshQueue(FPS, 1)
    for i in range(5):
        fq.put(i, False, 0.0)
    assert fq.pick(1.0) is None and fq.need_idr
    assert not fq.need_restart(2.5)
    assert fq.need_restart(3.1)


def test_guard_fires_once_on_drain_after_stall():
    # 0-3 s normal; stall 3-5 s; then the backlog drains at 125 fps until caught up (t = 13 s).
    guard = ep_pc.PileUpGuard()
    fires = []
    restart_at = None
    for i in range(2000):
        c = capture(i)
        if restart_at is not None:
            if c < restart_at + 0.5:
                continue               # killed with the old pipeline
            t = c + ENCODE
        elif c < 3.0:
            t = c + ENCODE
        else:
            t = max(c + ENCODE, 5.0 + (i - 300) / 125.0)
        if guard.count(t):
            fires.append(t)
            restart_at = t
    assert len(fires) == 1, fires
    assert 12.0 <= fires[0] <= 13.0


def test_guard_quiet_at_normal_rate():
    guard = ep_pc.PileUpGuard()
    assert not any(guard.count(capture(i) + ENCODE) for i in range(3000))


def test_ffmpeg_does_not_duplicate_frames():
    cmd = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1)
    k = cmd.index('-fps_mode')
    assert cmd[k + 1] == 'vfr'      # no duplicates; passthrough flooded stderr (train-1 D1)
    assert any('ddagrab=' in c and 'framerate=100' in c for c in cmd)


def test_fresh_queue_get_times_out_while_pictures_keep_coming_but_cannot_go_out():
    """get(timeout) returns None in time even while new pictures keep arriving that cannot go out
    (waiting for an IDR, or paused): the timeout counts from the call (it used to restart with every put).
    The feeder stops by itself after 3 s, so the old get() fails the test (returns after ~3.3 s) instead of
    blocking the run."""
    q = ep_pc.FreshQueue(100, 1)
    q.need_idr, q.idr_wait_since = True, time.monotonic()        # waiting for an IDR (or paused)
    done = threading.Event()

    def feed():
        for n in range(300):                                     # 3 s at most
            if done.is_set():
                return
            q.put(('p', n), False)
            time.sleep(0.01)
    threading.Thread(target=feed, daemon=True).start()
    t0 = time.monotonic()
    try:
        assert q.get(0.3) is None
    finally:
        done.set()
    assert time.monotonic() - t0 < 1.0                            # the timeout counts from the call
