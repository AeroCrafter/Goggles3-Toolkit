"""Lane t2-w-wiring, fix round 1 (review and adversary of 0990e90, HOLD).

M1: an unknown --monitor stops the launcher before any goggles step (list, exit 2, "nothing was started").
Probe dir: --latprobe-dir is write-checked and --latprobe N is capped before the goggles.
m2: meta.json carries the fps the stream runs at, not the CLI's 0.
m3: under an explicit --fps the plan (and so its step policy) carries the fps that really runs.
m4: the sender's --display N without --monitor captures display N as before; without both the primary.

Launcher main() runs in-process with every device step replaced (rig of test_launcher_passes_tuning);
the sender runs against the fake receiver and fake encoder of test_step_down. No adb, USB or goggles."""
import json
import os
import sys
import time
from types import SimpleNamespace

import autotune
import eyepiece_pc as e
import shramko_goggles_link as sl
from test_launcher_passes_tuning import DEVICE_STEPS, rig  # noqa: F401 - the fixture
from test_sender_wiring import _analysis, _args
from test_step_down import FAKE, FakePlan, Receiver, fake_autotune

GOGGLES = ('reach_service_mode', 'deploy', 'eyepiece_pc.run', 'instance_guard', 'Adb', 'find_adb')


# ---- M1: unknown --monitor in the launcher --------------------------------------------------------

def _unknown_monitor(rig):  # noqa: F811
    a = _analysis()                                   # fake DXGI: two monitors, none named "DELL U2419X"
    rig.monkeypatch.setattr(autotune, 'analyse', lambda *x, **k: a)

    def during(args):                                 # what the real sender does first in _run()
        rig.deploy.SESSION['receiver_started'] = True
        e.resolve_monitor(args, log=lambda s: None)
    rig.during_run = during


def test_unknown_monitor_is_refused_before_any_goggles_step(rig):  # noqa: F811
    _unknown_monitor(rig)
    assert rig.main('--monitor', 'DELL U2419X') == 2
    touched = [c for c in rig.calls if c in GOGGLES]
    assert touched == [], 'goggles were set up for a typo: %s' % touched
    text = '\n'.join(rig.out)
    assert 'DELL U2419X' in text and 'Monitors:' in text and 'nothing was started' in text, rig.out


def test_unknown_monitor_with_probe_is_refused_before_any_goggles_step(rig):  # noqa: F811
    _unknown_monitor(rig)
    code = rig.main('--monitor', 'DELL U2419X', '--latprobe', '5', '--latprobe-dir', str(rig.tmp))
    assert code == 2
    assert [c for c in rig.calls if c in GOGGLES] == []


def test_known_monitor_goes_on_to_the_session(rig):  # noqa: F811
    _unknown_monitor(rig)
    rig.main('--monitor', '1')
    assert 'eyepiece_pc.run' in rig.calls and rig.runs[0].monitor == '1'


def test_no_monitor_list_leaves_the_decision_to_the_sender(rig):  # noqa: F811
    def broken(*a, **k):
        raise OSError('DXGI failed')
    rig.monkeypatch.setattr(autotune, 'analyse', broken)
    rig.main('--monitor', 'DELL U2419X')
    assert 'eyepiece_pc.run' in rig.calls, rig.calls
    rig.monkeypatch.setattr(autotune, 'analyse', lambda *a, **k: {'monitors': []})
    rig.main('--monitor', 'DELL U2419X')
    assert rig.calls.count('eyepiece_pc.run') == 2, rig.calls


# ---- probe dir and N ------------------------------------------------------------------------------

def test_unwritable_probe_dir_stops_before_any_device_step(rig):  # noqa: F811
    import builtins
    probe = rig.tmp / 'probe'
    probe.mkdir()
    real_open, real_os_open = builtins.open, os.open

    def denied(path):
        if str(path).startswith(str(probe)):
            raise PermissionError(13, 'Access is denied', str(path))

    def fake_open(path, *a, **k):                     # a read-only folder: no file can be made in it
        denied(path)
        return real_open(path, *a, **k)

    def fake_os_open(path, *a, **k):
        denied(path)
        return real_os_open(path, *a, **k)
    rig.monkeypatch.setattr(builtins, 'open', fake_open)
    rig.monkeypatch.setattr(os, 'open', fake_os_open)
    code = rig.main('--latprobe', '5', '--latprobe-dir', str(probe))
    assert isinstance(code, str) and 'cannot be written' in code and 'nothing was started' in code, code
    assert [c for c in rig.calls if c in DEVICE_STEPS] == []


def test_probe_dir_check_leaves_no_file_and_keeps_foreign_files(tmp_path):
    (tmp_path / 'frames.csv').write_text('old', encoding='utf-8')
    assert sl.run_dir_unwritable(str(tmp_path)) == ''
    assert sorted(p.name for p in tmp_path.iterdir()) == ['frames.csv']
    assert (tmp_path / 'frames.csv').read_text(encoding='utf-8') == 'old'


def test_probe_longer_than_the_cap_stops_before_any_device_step(rig):  # noqa: F811
    code = rig.main('--latprobe', '601', '--latprobe-dir', str(rig.tmp))
    assert isinstance(code, str) and '600' in code and 'nothing was started' in code, code
    assert [c for c in rig.calls if c in DEVICE_STEPS] == []
    assert sl.latprobe_options(['--latprobe', '600'], ['--latprobe=600', '--latprobe-dir=%s' % rig.tmp])[0] == 600


# ---- m2: meta.json fps ----------------------------------------------------------------------------

def _run_probe(monkeypatch, tmp_path, plan, fps=0):
    monkeypatch.setitem(sys.modules, 'autotune', fake_autotune(plan))
    monkeypatch.setattr(e, 'find_ffmpeg', lambda *a: 'ffmpeg')
    monkeypatch.setattr(e, 'working_pipelines', lambda *a, **k: iter([('ddagrab', 'h264_nvenc')]))
    monkeypatch.setattr(e, 'encoder_command', lambda *a, **k: [sys.executable, '-c', FAKE, str(a[2]), '1.0'])
    rx = Receiver()
    args = SimpleNamespace(source='test', mbit=40, display=0, keyframe_seconds=1, frames=1, fps=fps,
                           encoder=None, capture=None, ffmpeg=None, framing='annexb',
                           host='127.0.0.1', port=rx.port, headtrack=False, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lambda s: None, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None, quiet=True, on_stop=lambda: None,
                           latprobe=5, latprobe_dir=str(tmp_path))
    try:
        e.run(args, log=lambda s: None)
    finally:
        time.sleep(0.3)
        rx.stop.set()
    return json.loads((tmp_path / 'meta.json').read_text(encoding='utf-8'))


def test_meta_json_has_the_plans_fps_not_the_cli_zero(monkeypatch, tmp_path):
    meta = _run_probe(monkeypatch, tmp_path, FakePlan(50, 20))
    assert meta['fps'] == 50, meta
    assert meta['pid'] == os.getpid()


def test_update_meta_rewrites_only_on_change(tmp_path):
    w = e.RunDirWriter(tmp_path, dict(fps=0, mbit=40))
    try:
        w.update_meta(fps=100)
        assert json.loads((tmp_path / 'meta.json').read_text(encoding='utf-8'))['fps'] == 100
        (tmp_path / 'meta.json').write_text('{"marker": 1}', encoding='utf-8')
        w.update_meta(fps=100)                        # no change: not rewritten
        assert json.loads((tmp_path / 'meta.json').read_text(encoding='utf-8')) == {'marker': 1}
    finally:
        w.close()


# ---- m3: explicit --fps and the plan the step policy judges ---------------------------------------

def _plan(fps):
    return autotune.Plan(preset='fps', pipelines=[], fps=fps, mbit=20.0, vbv_frames=1, keyframe_s=1)


def test_explicit_fps_is_the_plans_fps_for_the_step_policy():
    args = SimpleNamespace(mbit=0, keyframe_seconds=0)
    assert e.apply_plan(args, _plan(50), 100, user_fps=100) == 100
    assert args.plan.fps == 100
    assert args.plan._policy() is not None and args.plan.step_up({}) is None   # policy made from 100: no step up


def test_without_explicit_fps_the_plan_is_kept():
    args = SimpleNamespace(mbit=0, keyframe_seconds=0)
    p = _plan(50)
    assert e.apply_plan(args, p, 0) == 50 and args.plan is p


# ---- m4: the sender's --display -------------------------------------------------------------------

def test_display_given_without_monitor_captures_that_display():
    a = _analysis()
    args = e.parse_args(['--display', '2'])
    assert args.monitor is None
    got = e.resolve_monitor(args, lambda s: None, analysis=a)
    assert got == 2 and not isinstance(got, e.DdaOutput)
    plan = SimpleNamespace(pipelines=[SimpleNamespace(capture='ddagrab', encoder='h264_nvenc', monitor=1)])
    args.display, args.plan = got, plan
    assert e.plan_display(args, 'ddagrab', 'h264_nvenc') == 2


def test_no_display_and_no_monitor_is_the_primary():
    a = _analysis()
    primary = autotune.ddagrab_target(autotune.resolve_monitor(a, None))['output_idx']
    assert e.resolve_monitor(e.parse_args([]), lambda s: None, analysis=a) == primary
    assert e.resolve_monitor(_args(), lambda s: None, analysis=a) == primary


def test_monitor_wins_over_display():
    a = _analysis()
    args = e.parse_args(['--display', '2', '--monitor', '1'])
    want = autotune.ddagrab_target(autotune.resolve_monitor(a, '1'))['output_idx']
    assert e.resolve_monitor(args, lambda s: None, analysis=a) == want
