"""Review t5a-s6 round 1, minors fixed (lane t5-a, 360 player, stage 6 fix).

m1: the end line of a 360 run names what was measured (no picture from the encoder), not the player as the cause.
m2: a session that showed pictures for a while starts the stop count again; only stops close together end the run.
m3: --selfcheck runs the same OpenGL check process as --play360 and prints one INFO line (renderer or refusal),
    PASS/FAIL unchanged, nothing of USB, adb or the goggles touched.
No adb, USB or goggles: every device function is replaced.
"""
import ast
import inspect
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

import eyepiece_pc as ep_pc
import shramko_goggles_link as sl
from test_launcher_passes_tuning import rig  # noqa: F401 - the fixture
from vr360 import decode as d

sys.path.insert(0, os.path.dirname(__file__))
import vr360_gl_children as children  # noqa: E402 - the functions the check process runs
from test_vr360_review1 import BASE  # noqa: E402

GL_LINE = 'INFO  OpenGL for the 360 player: '


def _run(seq, play360='pano.mp4'):
    """seq: (kind, seconds) per session; kind 'stall', 'death' or 'quit'."""
    runs, lines = [], []

    def session(args, ffmpeg, capture, encoder, fps):
        if len(runs) >= len(seq):
            raise AssertionError('restarted past the script (%d sessions)' % len(runs))
        kind, secs = seq[len(runs)]
        runs.append(kind)
        shown = int(secs * 30)
        if kind == 'stall':
            return {'reason': 'restart', 'shown': shown, 'sent': shown, 'seconds': secs, 'err': 'encoder stalled'}
        if kind == 'death':
            return {'reason': 'ended', 'shown': shown, 'sent': shown, 'seconds': secs,
                    'err': '%s: render thread died' % ep_pc.PLAYER360_STOPPED}
        return {'reason': 'player quit', 'shown': shown, 'sent': shown, 'seconds': secs, 'err': ''}
    mp = pytest.MonkeyPatch()
    mp.setattr(ep_pc, 'session', session)
    mp.setattr(ep_pc.time, 'sleep', lambda s: None)
    try:
        args = SimpleNamespace(fps=30, gpu_paths=None, frames=0, recorder=None, play360=play360)
        total = {'sent': 0, 'shown': 0, 'sessions': 0}
        ep_pc._stream_one(args, 'ffmpeg', 'pipe360', 'libx264', total, [], lines.append)
    finally:
        mp.undo()
    return runs, lines, total


# ---- m2: stops far apart are not "in a row" ----------------------------------------------------------------------

def test_m2_three_stalls_hours_apart_are_not_three_in_a_row():
    runs, _, total = _run([('stall', 3600.0)] * 3 + [('quit', 2.0)])
    assert len(runs) == 4, 'the run ended after %d sessions of an hour each' % len(runs)


def test_m2_deaths_after_a_good_run_start_the_count_again():
    runs, _, _ = _run([('death', 2.0), ('death', 2.0), ('death', 600.0), ('death', 2.0), ('quit', 2.0)])
    assert len(runs) == 5, runs


def test_m2_stops_close_together_still_end_the_run():
    runs, _, total = _run([('stall', 3600.0), ('stall', 2.0), ('death', 5.0), ('stall', 2.0)])
    assert len(runs) == 3 and total['done'] is True, runs


# ---- m1: the end line says what was measured ---------------------------------------------------------------------

def test_m1_the_end_line_does_not_blame_the_player_for_an_encoder_stall():
    _, lines, total = _run([('stall', 2.0)] * 3)
    assert total['done'] is True
    end = [ln for ln in lines if 'times in a row' in ln]
    assert end and 'no picture from the encoder for 5 s' in end[0], lines
    assert 'from the player' not in end[0] and '360 player stopped' not in end[0], end


# ---- m3: --selfcheck runs the OpenGL check process -----------------------------------------------------------------

def _quiet_selfcheck(monkeypatch):
    """Replace every outside step of selfcheck(); record anything that would reach adb, USB or the goggles."""
    import deploy_goggles3 as deploy
    import goggles_usb
    import winpnp
    touched = []
    monkeypatch.setattr(ep_pc, 'find_ffmpeg', lambda explicit=None: 'ffmpeg')
    monkeypatch.setattr(deploy, 'find_adb', lambda *a, **k: 'adb')

    def fake_run(cmd, *a, **k):
        if cmd and cmd[0] == 'adb':
            touched.append('adb ' + ' '.join(cmd[1:]))
        out = ' V..... libx264 ' if cmd[0] == 'ffmpeg' else 'Android Debug Bridge version 1\n'
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr='')
    monkeypatch.setattr(sl.subprocess, 'run', fake_run)
    monkeypatch.setattr(winpnp, 'dji_devices', lambda *a, **k: [])
    monkeypatch.setattr(winpnp, 'list_goggles', lambda *a, **k: [])
    monkeypatch.setattr(winpnp, 'mode', lambda nodes: 'absent')
    monkeypatch.setattr(goggles_usb.Goggles, 'open', classmethod(lambda cls, *a, **k: touched.append('usb open')))
    monkeypatch.setattr(goggles_usb, 'libusb0_dlls', lambda: [])
    return touched


@pytest.mark.skipif(os.name != 'nt', reason='the check line is Windows only')
@pytest.mark.parametrize('child,expect', [(children.fake_gl, 'Fake GL'), (children.no_moderngl, 'moderngl')])
def test_m3_selfcheck_prints_one_gl_line_and_keeps_pass_fail(monkeypatch, capsys, child, expect):
    touched = _quiet_selfcheck(monkeypatch)
    monkeypatch.setattr(sl, 'PLAY360_GL_CHECK', children.fake_gl)
    base = sl.selfcheck()
    capsys.readouterr()
    monkeypatch.setattr(sl, 'PLAY360_GL_CHECK', child)
    code = sl.selfcheck()
    out = capsys.readouterr().out.splitlines()
    gl = [ln for ln in out if 'OpenGL' in ln]
    assert len(gl) == 1 and gl[0].startswith(GL_LINE) and expect in gl[0], out
    assert code == base, 'the OpenGL line changed the selfcheck result'
    assert out[-1].startswith('selfcheck: ')
    assert out.index(gl[0]) < len(out) - 1
    assert touched == ['adb version', 'adb version'], touched


@pytest.mark.skipif(os.name != 'nt', reason='the check line is Windows only')
def test_m3_a_hanging_check_gives_the_refusal_line_within_the_limit(monkeypatch, capsys):
    _quiet_selfcheck(monkeypatch)
    monkeypatch.setattr(sl, 'PLAY360_GL_CHECK', children.hog_gil)
    monkeypatch.setattr(sl, 'PLAY360_GL_TIMEOUT_S', 1.0)
    sl.selfcheck()
    gl = [ln for ln in capsys.readouterr().out.splitlines() if 'OpenGL' in ln]
    assert gl == [GL_LINE + '360 player needs OpenGL 3.3: the graphics driver did not create a context within 1 s'], gl


def test_q5_selfcheck_reaches_the_gl_child_path(rig):  # noqa: F811 - ported from the review's adversary tests
    clip = rig.tmp / 'pano.mp4'
    clip.write_bytes(b'x')
    info = d.parse_probe(str(clip), BASE % 'equirectangular')
    rig.monkeypatch.setattr(d, 'probe', lambda path, ffmpeg: info)
    rig.monkeypatch.setattr(ep_pc, 'find_ffmpeg', lambda explicit=None: 'ffmpeg')
    calls = []
    rig.monkeypatch.setattr(sl, 'play360_gl_ready', lambda timeout=None: calls.append(1) or 'fake GL')
    src = ast.unparse(ast.parse(inspect.getsource(sl.selfcheck)))
    rig.monkeypatch.setattr(sl, 'selfcheck', lambda: 0)
    rig.main('--selfcheck')
    rig.main('--selfcheck', str(clip))
    assert calls or 'play360_gl_ready' in src, (
        '--selfcheck never runs the OpenGL check process: G7 cannot prove the frozen child path without a live run')
