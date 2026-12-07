"""Review t5a-s5 round 2, open items fixed before the release (lane t5-a, 360 player, stage 6).

m8: the early OpenGL check runs in a child process; a check that hangs while holding the GIL is ended within the
    limit and gives the refusal, before the instance guard, adb, USB or the goggles.
m9: in a 360 run an encoder stall (the player gave no pictures) counts like a player death: three in a row end
    the session the normal way.
m10: the FAQ says what a damaged file really does.
m5 (build side): the spec stops the build when moderngl or glcontext are not collected.
No adb, USB or goggles: the launcher runs in-process with every device step replaced (`rig`).
"""
import ast
import multiprocessing
import os
import sys
import time
from types import SimpleNamespace

import pytest

import eyepiece_pc as ep_pc
import shramko_goggles_link as sl
from test_launcher_passes_tuning import DEVICE_STEPS, rig  # noqa: F401 - the fixture
from test_t2w_fix1 import GOGGLES
from vr360 import decode as d
from vr360 import gl_view

sys.path.insert(0, os.path.dirname(__file__))
import vr360_gl_children as children  # noqa: E402 - the functions the check process runs
from test_vr360_review1 import BASE  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join(ROOT, 'packaging', 'ShramkoGogglesLink-Setup.spec')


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
    touched = [c for c in rig.calls if c in DEVICE_STEPS or c in GOGGLES]
    assert touched == [], 'a device step ran: %s' % touched
    assert not rig.runs


# ---- m8: the check runs in a child process with a real limit -----------------------------------------------------

def test_a_check_that_hangs_holding_the_gil_is_ended_within_the_limit(rig):  # noqa: F811
    clip = _good_clip(rig)
    rig.monkeypatch.setattr(gl_view, 'check_gl', children.hog_gil)                  # the old in-thread check
    rig.monkeypatch.setattr(sl, 'PLAY360_GL_CHECK', children.hog_gil, raising=False)  # the check process
    rig.monkeypatch.setattr(sl, 'PLAY360_GL_TIMEOUT_S', 1.0)
    t0 = time.monotonic()
    code = rig.main(str(clip))
    took = time.monotonic() - t0
    assert took < 5.0, 'the hanging check held the program for %.1f s (limit 1 s)' % took
    _refused_before_goggles(rig, code, ['did not create a context within 1 s'])
    assert not [p for p in multiprocessing.active_children() if p.name == 'gl-check'], 'check process left'


def test_the_check_process_answers_with_the_renderer_and_the_refusal_lines(monkeypatch):
    monkeypatch.setattr(sl, 'PLAY360_GL_CHECK', children.fake_gl)
    assert sl.play360_gl_ready(timeout=30) == 'Fake GL'
    monkeypatch.setattr(sl, 'PLAY360_GL_CHECK', children.no_moderngl)
    with pytest.raises(gl_view.GLUnavailable, match='moderngl'):
        sl.play360_gl_ready(timeout=30)
    monkeypatch.setattr(sl, 'PLAY360_GL_CHECK', children.gl_11)
    with pytest.raises(gl_view.GLUnavailable, match='got 1.1'):
        sl.play360_gl_ready(timeout=30)
    monkeypatch.setattr(sl, 'PLAY360_GL_CHECK', children.crash)
    with pytest.raises(gl_view.GLUnavailable, match='ended without an answer'):
        sl.play360_gl_ready(timeout=30)


def test_freeze_support_comes_first_in_main_so_the_frozen_check_never_starts_the_launcher():
    tree = ast.parse(open(sl.__file__, encoding='utf-8').read())
    block = [n for n in tree.body if isinstance(n, ast.If) and 'name' in ast.unparse(n.test)][-1]
    calls = [ast.unparse(n) for n in block.body]
    assert calls[:2] == ['import multiprocessing', 'multiprocessing.freeze_support()'], calls


# ---- m9: a hung player counts like a death ----------------------------------------------------------------------

def _stall_session(seq, runs):
    def session(args, ffmpeg, capture, encoder, fps):
        if len(runs) >= len(seq):
            raise AssertionError('restarted without a limit (%d sessions)' % len(runs))
        runs.append(seq[len(runs)])
        if runs[-1] == 'stall':
            return {'reason': 'restart', 'shown': 40, 'sent': 40, 'seconds': 2.0, 'err': 'encoder stalled'}
        return {'reason': 'probe done', 'shown': 40, 'sent': 40, 'seconds': 2.0, 'err': ''}
    return session


def test_a_hung_360_player_ends_the_run_after_three_stalls(monkeypatch):
    runs, lines = [], []
    monkeypatch.setattr(ep_pc, 'session', _stall_session(['stall'] * 6, runs))
    monkeypatch.setattr(ep_pc.time, 'sleep', lambda s: None)
    args = SimpleNamespace(fps=30, gpu_paths=None, frames=0, recorder=None, play360='pano.mp4')
    total = {'sent': 0, 'shown': 0, 'sessions': 0}
    assert ep_pc._stream_one(args, 'ffmpeg', 'pipe360', 'libx264', total, [], lines.append) is False
    assert len(runs) == 3 and total['done'] is True
    assert any('stopped 3 times in a row (last: no picture from the encoder' in ln for ln in lines), lines


def test_a_screen_session_stall_is_still_a_plain_restart(monkeypatch):
    runs = []
    monkeypatch.setattr(ep_pc, 'session', _stall_session(['stall'] * 4 + ['done'], runs))
    monkeypatch.setattr(ep_pc.time, 'sleep', lambda s: None)
    args = SimpleNamespace(fps=30, gpu_paths=None, frames=0, recorder=None, play360=None)
    total = {'sent': 0, 'shown': 0, 'sessions': 0}
    assert ep_pc._stream_one(args, 'ffmpeg', 'ddagrab', 'libx264', total, [], lambda s: None) is False
    assert len(runs) == 5 and not total.get('player_deaths')


# ---- m10: FAQ ---------------------------------------------------------------------------------------------------

def test_faq_says_what_a_damaged_file_does():
    faq = open(os.path.join(ROOT, 'docs', 'FAQ.md'), encoding='utf-8').read()
    assert 'stops the session the usual way' not in faq
    assert 'after three such stops in a row the session ends' in faq


# ---- m5 build side: the spec refuses a build without moderngl ----------------------------------------------------

def _run_spec_check(collected):
    text = open(SPEC, encoding='utf-8').read()
    start = text.index("hiddenimports += collect_submodules('moderngl')")
    end = text.find('# --- goggles-bridge (begin) ---', start)   # int pr73: that block has its own test
    end = end if end > 0 else text.index('a = Analysis(')
    scope = {'hiddenimports': [], 'collect_submodules': lambda pkg: list(collected.get(pkg, []))}
    exec(compile(text[start:end], SPEC, 'exec'), scope)  # noqa: S102 - our own spec, the check lines only
    return scope['hiddenimports']


def test_the_build_stops_when_moderngl_or_glcontext_are_not_collected():
    good = {'moderngl': ['moderngl', 'moderngl.mgl'], 'glcontext': ['glcontext', 'glcontext.empty', 'glcontext.wgl']}
    assert 'glcontext.wgl' in _run_spec_check(good)
    with pytest.raises(SystemExit, match='moderngl, moderngl.mgl, glcontext, glcontext.wgl not collected'):
        _run_spec_check({})
    with pytest.raises(SystemExit, match='glcontext.wgl not collected'):
        _run_spec_check({'moderngl': good['moderngl'], 'glcontext': ['glcontext']})
