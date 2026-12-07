"""TN000 #159 F1: a slow capture during a legitimate keyframe wait or pause never restarts the pipeline;
a real stall still does.

The GOP is counted in pictures, so a capture slower than the session fps stretches the keyframe wait in
wall time. Since get() returns on its deadline, the send loop reaches need_restart() during that wait.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import eyepiece_pc as ep_pc
from test_resume_after_pause import DARK, Pause, Receiver

FAKE = str(Path(__file__).resolve().parent / 'fake_ffmpeg_gop.py')
NO_KEY = 'no keyframe after'


# ---- FreshQueue.need_restart ---------------------------------------------------------------------------

def test_slow_capture_keyframe_wait_is_not_a_stall():
    q = ep_pc.FreshQueue(60, 1)                      # GOP 60 pictures; the capture delivers 15 per second
    q.wait_for_key(1.0)                              # a pause ended (or a late picture was dropped)
    t, n = 1.0, 0
    while n < 59:                                    # the rest of the GOP: 59 P pictures, about 4 s
        n += 1
        t = 1.0 + n / 15
        q.put(n, False, t)
        assert not q.need_restart(t), (n, t)
        assert not q.need_restart(t + 0.05), (n, t)  # the loop's own ticks between pictures
    q.put(60, True, 1.0 + 60 / 15)
    assert q.pick(1.0 + 60 / 15) == (60, True) and not q.need_idr


def test_no_keyframe_for_two_gops_of_pictures_restarts():
    q = ep_pc.FreshQueue(60, 1)
    q.wait_for_key(1.0)
    for n in range(1, 121):                          # 2 GOPs of pictures at full rate, no keyframe
        t = 1.0 + n / 60
        q.put(n, False, t)
        assert not q.need_restart(t), (n, t)
    q.put(121, False, 1.0 + 121 / 60)
    assert q.need_restart(1.0 + 121 / 60 + 0.01)
    slow = ep_pc.FreshQueue(60, 1)                   # a slow capture with no keyframe: same, later in time
    slow.wait_for_key(1.0)
    for n in range(1, 122):
        slow.put(n, False, 1.0 + n / 15)
    assert slow.need_restart(1.0 + 121 / 15 + 0.01)


def test_a_silent_encoder_during_the_wait_restarts():
    q = ep_pc.FreshQueue(60, 1)
    q.wait_for_key(1.0)
    for n in range(1, 11):
        q.put(n, False, 1.0 + n / 60)                # then nothing more
    last = 1.0 + 10 / 60
    assert not q.need_restart(3.1)                   # waited 2.1 s, silent 1.93 s
    assert q.need_restart(last + 2.01)


def test_a_pause_restarts_the_wait():
    q = ep_pc.FreshQueue(60, 1)
    for k in range(10):                              # paused for 4.5 s: wait_for_key on every tick
        q.wait_for_key(0.5 * k)
        assert not q.need_restart(0.5 * k + 0.49)


# ---- the send loop ---------------------------------------------------------------------------------------

def _session(monkeypatch, rate, gop, fps, pause, life_s):
    monkeypatch.setattr(ep_pc, 'encoder_command', lambda *a, **k: [sys.executable, FAKE, str(rate), str(gop)])
    rx = Receiver(life_s)
    lines = []
    args = SimpleNamespace(source='desktop', mbit=40, display=0, keyframe_seconds=1, frames=0,
                           host='127.0.0.1', port=rx.port, headtrack=False, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None, health_monitor=pause, pause_frame=DARK)
    r = ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', fps)
    return r, lines, rx


def test_slow_capture_resume_after_pause_keeps_the_session(monkeypatch):
    """15 of 60 fps, a keyframe every 4 s of wall time; a 0.5 s health pause: the same session goes on
    and the first picture after the pause is the next keyframe."""
    pause = Pause(0.5, 1.0)
    r, lines, rx = _session(monkeypatch, rate=15, gop=60, fps=60, pause=pause, life_s=6.0)
    assert not any(NO_KEY in ln for ln in lines), [ln for ln in lines if 'restart' in ln]
    assert r['reason'] != 'restart', r['reason']
    after = [k for t, k in rx.msgs if pause.ended_at is not None and t > pause.ended_at]
    assert after and after[0] == 'key', after[:3]


def test_no_keyframe_after_a_pause_still_restarts(monkeypatch):
    """A real stall: pictures keep coming at full rate but no keyframe follows the pause."""
    pause = Pause(0.5, 1.0)
    r, lines, rx = _session(monkeypatch, rate=60, gop=10 ** 6, fps=60, pause=pause, life_s=6.0)
    assert any(NO_KEY in ln for ln in lines), lines[-5:]
    assert r['reason'] == 'restart', r
