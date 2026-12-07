"""Review t5a-s5 round 1, minor findings fixed before the merge (lane t5-a, 360 player).

m4/m5: a PC (or a build) where the player cannot render is refused before the goggles, with the real reason.
m6: a player that dies again and again ends the run the normal way after PLAYER360_MAX_DEATHS.
m1: a read-time pts (and a render time moved up past it) is never a trusted latency number.
m2: an access unit dropped for the 1 MiB cap still uses its frame, so later pts stay the right render times.
m3 and texts: FAQ end of video, refusal promise, --predict360-ms range.
No adb, USB or goggles: the launcher runs in-process with every device step replaced (`rig`).
"""
import inspect
import io
import os
import sys
import time
from types import SimpleNamespace

import pytest

import eyepiece_pc as ep_pc
import shramko_goggles_link as sl
from annexb import PtsClock
from test_launcher_passes_tuning import DEVICE_STEPS, rig  # noqa: F401 - the fixture
from test_t2w_fix1 import GOGGLES
from vr360 import decode as d
from vr360 import gl_view
from vr360.backend import RenderPts

sys.path.insert(0, os.path.dirname(__file__))
import vr360_gl_children as children  # noqa: E402 - the functions the check process runs (m8)
from test_vr360_review1 import BASE  # noqa: E402 - a probe text of a 10 s file, '%s' = the projection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _good_clip(rig):  # noqa: F811
    clip = rig.tmp / 'pano.mp4'
    clip.write_bytes(b'x')
    info = d.parse_probe(str(clip), BASE % 'equirectangular')
    rig.monkeypatch.setattr(d, 'probe', lambda path, ffmpeg: info)
    rig.monkeypatch.setattr(ep_pc, 'find_ffmpeg', lambda explicit=None: 'ffmpeg')
    return clip


def _refused_before_goggles(rig, code, words):  # noqa: F811
    text = '\n'.join(([code] if isinstance(code, str) else []) + rig.out)
    assert code == 2 or isinstance(code, str), (code, rig.out)
    for w in words:
        assert w in text, rig.out
    assert 'nothing was started' in text, rig.out
    assert 'could not encode the screen' not in text, rig.out
    touched = [c for c in rig.calls if c in DEVICE_STEPS or c in GOGGLES]
    assert touched == [], 'a device step ran: %s' % touched
    assert not rig.runs


# ---- m4/m5: no moderngl, no OpenGL 3.3, no answer: refused before the goggles ----------------------------------

def test_no_moderngl_is_refused_before_the_goggles(rig):  # noqa: F811
    clip = _good_clip(rig)
    rig.monkeypatch.setattr(sl, 'PLAY360_GL_CHECK', children.no_moderngl)   # m8: the check runs in a child
    _refused_before_goggles(rig, rig.main(str(clip)), ['moderngl'])


def test_no_opengl_33_is_refused_before_the_goggles(rig):  # noqa: F811
    clip = _good_clip(rig)
    rig.monkeypatch.setattr(sl, 'PLAY360_GL_CHECK', children.gl_11)
    _refused_before_goggles(rig, rig.main(str(clip)), ['OpenGL 3.3', 'got 1.1'])


def test_a_driver_that_does_not_answer_is_refused_within_the_limit(rig):  # noqa: F811
    clip = _good_clip(rig)
    rig.monkeypatch.setattr(sl, 'PLAY360_GL_CHECK', children.hog_gil)
    rig.monkeypatch.setattr(sl, 'PLAY360_GL_TIMEOUT_S', 1.0)
    t0 = time.monotonic()
    code = rig.main(str(clip))
    assert time.monotonic() - t0 < 5.0
    _refused_before_goggles(rig, code, ['did not create a context within 1 s'])


def test_the_gl_check_releases_its_context_and_keeps_the_discrete_hint_local(monkeypatch):
    released, seen_hint = [], []

    class Ctx:
        info = {'GL_RENDERER': 'Fake RTX'}

        def release(self):
            released.append(True)

    def create(require):
        seen_hint.append(os.environ.get('SHIM_MCCOMPAT'))
        return Ctx()
    monkeypatch.setitem(sys.modules, 'moderngl', SimpleNamespace(create_standalone_context=create))
    monkeypatch.delenv('SHIM_MCCOMPAT', raising=False)
    assert gl_view.check_gl() == 'Fake RTX'
    assert released == [True]
    assert 'SHIM_MCCOMPAT' not in os.environ
    if os.name == 'nt':
        assert seen_hint == ['0x800000001']       # the first context picks the player's (discrete) adapter


def test_the_screen_session_never_runs_the_gl_check(rig):  # noqa: F811
    calls = []
    rig.monkeypatch.setattr(sl, 'play360_gl_ready', lambda timeout=None: calls.append(1))
    rig.main('--once')
    assert calls == []
    assert rig.runs, rig.out


def test_a_good_pc_reaches_the_sender_and_a_player_failure_has_its_own_text(rig):  # noqa: F811
    clip = _good_clip(rig)
    calls = []
    rig.monkeypatch.setattr(sl, 'play360_gl_ready', lambda timeout=None: calls.append(1) or 'fake GL')

    def fail(args):
        raise ep_pc.StreamError('360 player stopped: boom')
    rig.during_run = fail
    with pytest.raises(sl.Fatal) as e:
        rig.main(str(clip), '--once')
    assert calls == [1] and rig.runs, rig.out
    text = str(e.value)
    assert 'The 360 player stopped on this PC' in text, text
    assert 'could not encode the screen' not in text, text


# ---- m6: a player that keeps dying ends the run --------------------------------------------------------------------

def test_a_player_that_keeps_dying_ends_the_run_after_three(monkeypatch):
    runs, lines = [], []

    def session(args, ffmpeg, capture, encoder, fps):
        runs.append(1)
        if len(runs) > 6:
            raise AssertionError('the dying player was restarted without a limit')
        return {'reason': 'ended', 'shown': 40, 'sent': 40, 'seconds': 2.0,
                'err': '%s: render thread died' % ep_pc.PLAYER360_STOPPED}
    monkeypatch.setattr(ep_pc, 'session', session)
    monkeypatch.setattr(ep_pc.time, 'sleep', lambda s: None)
    args = SimpleNamespace(fps=30, gpu_paths=None, frames=0, recorder=None)
    total = {'sent': 0, 'shown': 0, 'sessions': 0}
    assert ep_pc._stream_one(args, 'ffmpeg', 'pipe360', 'libx264', total, [], lines.append) is False
    assert len(runs) == 3
    assert total['done'] is True
    assert any('stopped 3 times in a row' in ln for ln in lines), lines


def test_a_different_end_between_player_deaths_starts_the_count_again(monkeypatch):
    seq = ['player', 'player', 'other', 'player', 'player', 'player']
    runs = []

    def session(args, ffmpeg, capture, encoder, fps):
        kind = seq[len(runs)]
        runs.append(kind)
        err = '%s: x' % ep_pc.PLAYER360_STOPPED if kind == 'player' else 'ffmpeg ended'
        return {'reason': 'ended', 'shown': 40, 'sent': 40, 'seconds': 2.0, 'err': err}
    monkeypatch.setattr(ep_pc, 'session', session)
    monkeypatch.setattr(ep_pc.time, 'sleep', lambda s: None)
    args = SimpleNamespace(fps=30, gpu_paths=None, frames=0, recorder=None)
    total = {'sent': 0, 'shown': 0, 'sessions': 0}
    assert ep_pc._stream_one(args, 'ffmpeg', 'pipe360', 'libx264', total, [], lambda s: None) is False
    assert len(runs) == 6 and total['done'] is True


# ---- m1: read-time pts is not trusted ---------------------------------------------------------------------------

class _Times:
    def __init__(self, times):
        self.times = times

    def capture_time(self, n):
        return self.times.get(n)


def test_a_read_time_pts_and_the_render_times_moved_past_it_are_not_trusted():
    now = time.perf_counter_ns() // 1000
    rp = RenderPts(_Times({1: now - 2000, 2: now + 10_000_000}), PtsClock())
    p0, p1, p2 = rp.next(), rp.next(), rp.next()
    assert rp.fallbacks == 1
    assert p2 == now + 10_000_000
    assert (rp.trusted(p0), rp.trusted(p1), rp.trusted(p2)) == (False, False, True)


# ---- m2: an AU dropped for the 1 MiB cap still used its frame ---------------------------------------------------

def _au(nal_type, size=16):
    return b'\x00\x00\x00\x01\x09\xf0' + b'\x00\x00\x00\x01' + bytes([nal_type]) + b'\x11' * size


class _Queue:
    def __init__(self):
        self.items, self.pileup = [], False

    def put(self, item, key, now):
        self.items.append(item)

    def close(self):
        pass


def test_pts_after_an_over_cap_drop_are_the_render_times_of_their_own_frames():
    times = {n: 1_000_000 + n * 1000 for n in range(10)}
    rp = RenderPts(_Times(times), PtsClock())
    big = ep_pc.IDR_CAP_BYTES + 1000
    stream = _au(0x65) + _au(0x41) + _au(0x65, big) + _au(0x41) + _au(0x65) + _au(0x41)
    q, stats = _Queue(), {'filler_bytes': 0}
    ep_pc.encoder_reader(io.BytesIO(stream), q, SimpleNamespace(count=lambda now: False), stats, rp)
    assert stats.get('idr_over_cap') == 1 and stats.get('cap_dropped') == 1
    assert [pts for _au_, pts in q.items] == [times[0], times[1], times[4], times[5]]
    assert all(rp.trusted(pts) for _au_, pts in q.items)


# ---- m3 and texts -----------------------------------------------------------------------------------------------

def test_faq_and_help_say_the_end_of_video_the_early_checks_and_the_prediction_range():
    with open(os.path.join(ROOT, 'docs', 'FAQ.md'), encoding='utf-8') as f:
        faq = f.read()
    assert 'last picture stays in the goggles until you press Q, Esc or Ctrl+C' in faq
    assert 'OpenGL 3.3' in faq
    assert 'Other files are refused before anything is started' not in faq
    assert 'from 0 (off) to 200' in faq
    assert 'up to 200' in inspect.getsource(sl.usage)
    help_text = ep_pc.parse_args.__code__.co_consts
    assert any(isinstance(c, str) and '0 to 200' in c for c in help_text)
