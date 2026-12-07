"""Lane u164-hz (lead 34, desktop G8 of 1.6.4 candidate 3): a desktop stream captures at the screen's refresh rate
when that rate is proven and below the target, as the --web360 sessions do since lead 20.

Evidence: 1.6.4 switched a 3840x2160@30 desktop to 1920x1080@60; the desktop stream still asked 100 fps, sent 64-76/s
and the autotune swung "step-down 100 -> 50 (low send fps 64.4/95 ...)" / "step-up 50 -> 100 (60 s stable)", 7 and 9
encoder restarts in 5 minutes; the 360 sessions on the same screen captured at 60 and dropped 0.

H1: the rule (`capture_rate`). H2: the autotune fed the send windows of a 60 Hz capture keeps 60 and steps up no
higher than 60; a 165 Hz screen keeps 100 and the old step-down. Fakes only: no display mode change, no ffmpeg, no
goggles. Not confirmed on goggles.
"""
import inspect
import re
from types import SimpleNamespace

import pytest

import autotune
import eyepiece_pc as ep_pc

MON = ep_pc.DdaOutput(0, name='\\\\.\\DISPLAY1')


def _mode(monkeypatch, hz, size=(1920, 1080)):
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: None if hz is None else (size[0], size[1], hz))


def _desktop(fps=100, web360=None):
    plan = autotune.Plan(preset='latency', pipelines=[SimpleNamespace(encoder='h264_nvenc')], fps=fps, mbit=30.0,
                         vbv_frames=0, keyframe_s=1)
    return SimpleNamespace(source='desktop', web360=web360, plan=plan, mbit=30.0, keyframe_seconds=1)


def _rate(monkeypatch, hz, capture='ddagrab', fps=100, args=None):
    _mode(monkeypatch, hz)
    args = args or _desktop(fps)
    lines = []
    return ep_pc.capture_rate(args, capture, MON, fps, log=lines.append), args, lines


# --- H1: the rule ---------------------------------------------------------------------------------------------------

def test_desktop_at_60_hz_captures_at_60_and_the_plan_follows(monkeypatch):
    fps, args, lines = _rate(monkeypatch, 60)
    assert fps == 60 and args.plan.fps == 60
    assert args.refresh_lowered == (100, 60)
    assert lines == ["capture at the desktop's 60 Hz instead of 100 fps (fewer repeated pictures)"]


@pytest.mark.parametrize('hz,want', [(50, 50), (59, 60), (60, 60), (61, 60)])
def test_desktop_at_a_proven_rate_below_the_target_is_lowered(monkeypatch, hz, want):
    assert _rate(monkeypatch, hz)[0] == want


def test_desktop_at_30_hz_keeps_the_requested_rate_but_web360_lowers(monkeypatch):
    """Review 34 M2 (lead): no next-AUD cut at 30 on the plain desktop; --web360 keeps 30/50/60/100."""
    fps, args, lines = _rate(monkeypatch, 30)
    assert fps == 100 and args.plan.fps == 100 and not lines and args.refresh_lowered is None
    assert _rate(monkeypatch, 30, args=_desktop(100, web360=object()))[0] == 30


@pytest.mark.parametrize('hz', [100, 120, 144, 165, 240])
def test_screens_at_100_hz_and_faster_keep_100(monkeypatch, hz):
    fps, args, lines = _rate(monkeypatch, hz)
    assert fps == 100 and args.plan.fps == 100 and not lines and args.refresh_lowered is None


@pytest.mark.parametrize('hz', [75, 90, 24, 0, None])
def test_unproven_or_unread_refresh_keeps_todays_rate(monkeypatch, hz):
    fps, args, lines = _rate(monkeypatch, hz)
    assert fps == 100 and args.plan.fps == 100 and not lines


@pytest.mark.parametrize('capture', ['gdigrab', 'gfxcapture', 'pipe360', 'avfoundation', 'x11grab', 'native'])
def test_other_grabbers_keep_their_rate(monkeypatch, capture):
    fps, args, lines = _rate(monkeypatch, 60, capture=capture)
    assert fps == 100 and args.plan.fps == 100 and not lines


def test_the_test_picture_keeps_its_rate(monkeypatch):
    args = _desktop()
    args.source = 'test'
    assert _rate(monkeypatch, 60, args=args)[0] == 100


def test_another_os_reads_no_mode_and_keeps_its_rate(monkeypatch):
    monkeypatch.setattr(ep_pc.sys, 'platform', 'darwin')
    assert ep_pc.display_mode(MON) is None
    assert ep_pc.capture_rate(_desktop(), 'ddagrab', MON, 100, log=lambda m: None) == 100


def test_never_raised_and_a_faster_desktop_gets_its_rate_back(monkeypatch):
    assert _rate(monkeypatch, 60, fps=50)[0] == 50
    fps, args, _ = _rate(monkeypatch, 60)
    fps, args, _ = _rate(monkeypatch, 165, fps=fps, args=args)
    assert fps == 100 and args.plan.fps == 100


def test_the_monitor_is_switched_before_any_session_reads_its_rate():
    """u164-res switches the monitor in `_run`; `session()` reads the rate, and does so before the step policy is
    made from the plan's fps (`session_start`), so the policy's base is the lowered rate."""
    run = inspect.getsource(ep_pc._run)
    first_stream = re.search(r'\b_stream\(', run).start()
    assert run.index('web360_display_switch(args') < run.index('match_display_switch(args') < first_stream
    sess = inspect.getsource(ep_pc.session)
    assert sess.index('fps = capture_rate(') < sess.index("tell_plan(args, 'session_start'")


# --- H2: the autotune judges the rate that runs ---------------------------------------------------------------------

class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _session(monkeypatch, hz):
    """A desktop session as `session()` starts it: capture_rate, then the step policy's session events."""
    args = _desktop()
    _mode(monkeypatch, hz)
    fps = ep_pc.capture_rate(args, 'ddagrab', MON, 100, log=lambda m: None)
    clock = Clock()
    policy = args.plan._policy()           # what `session_start` makes first: StepPolicy(plan.fps, ...)
    policy.clock, policy.temps = clock, (lambda: {})
    ep_pc.tell_plan(args, 'session_start', 'desktop')
    clock.t += 2.0
    ep_pc.tell_plan(args, 'picture_confirmed')
    return args, fps, clock, {'sent': 0}


def _windows(args, fps, clock, state, rates, log):
    """Feed one 3 s send window per rate, as the session's stats loop does; apply a step as the session does.
    -> [(old fps, new fps)] of the steps taken."""
    steps = []
    for rate in rates:
        clock.t += autotune.STEP_WINDOW_S
        state['sent'] += int(round(rate * autotune.STEP_WINDOW_S))
        stats = {'send_fps': float(rate), 'sent_prev': state['sent'], 'paused': False, 'idr_over_cap': 0}
        new = ep_pc.ask_step_down(args.plan, stats, log)
        if new is None:
            new = ep_pc.ask_step_up(args.plan, stats, log, 0)
        if new is not None:
            old = fps
            fps = ep_pc.capture_rate(args, 'ddagrab', MON, ep_pc.apply_plan(args, new, fps), log)
            steps.append((old, fps))
    return fps, steps


def test_a_60_hz_capture_sending_60_never_steps_down(monkeypatch):
    args, fps, clock, state = _session(monkeypatch, 60)
    assert fps == 60 and args.plan.policy.base_fps == 100      # review 34 M1: the ladder's top is the requested rate
    lines = []
    fps, steps = _windows(args, fps, clock, state, [59.6, 60.0, 60.4] * 34, lines.append)    # ~5 minutes
    assert steps == [] and fps == 60, lines


def test_at_60_hz_a_step_up_goes_back_to_60_never_to_100(monkeypatch):
    args, fps, clock, state = _session(monkeypatch, 60)
    lines = []
    fps, steps = _windows(args, fps, clock, state, [40.0] * 12, lines.append)       # a heavy game: below 57
    assert steps == [(60, 50)], lines
    fps, steps = _windows(args, fps, clock, state, [50.0] * 24, lines.append)       # 72 s steady at 50
    assert steps == [(50, 60)] and fps == 60 and args.plan.fps == 60, lines


def test_a_165_hz_screen_keeps_100_and_the_old_step_down(monkeypatch):
    args, fps, clock, state = _session(monkeypatch, 165)
    assert fps == 100 and args.plan.policy.base_fps == 100
    lines = []
    fps, steps = _windows(args, fps, clock, state, [99.0, 100.0] * 20, lines.append)
    assert steps == [] and fps == 100
    fps, steps = _windows(args, fps, clock, state, [64.4] * 4, lines.append)
    assert steps == [(100, 50)]
    assert 'low send fps 64.4/95' in args.plan.messages[-1]
