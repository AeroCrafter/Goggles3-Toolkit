"""Review 34, adversary of lane u164-hz (desktop streams capture at the screen's proven refresh).

Holes found by reading the lane head ad14878; each test states the right behaviour and FAILS on that head.
Fakes only: no display mode change, no ffmpeg, no goggles.

A1/A2 (regression against 1.6.3): the step policy's ladder is made once per run from the plan's fps at the first
session start, which the lane now lowers to 60 on a 60 Hz desktop. When the screen later runs faster (the user sets
144 Hz, a game switches the mode, a 144 Hz monitor left at 60 in Windows), a step-up ends at 60, never 100, for
the rest of the run; 1.6.3 stepped back to 100.
A3: `selftest.py --source desktop` on a 60 Hz screen now gets EP_STREAM 60, and its check demands ALLOWED_FPS.
A4: the running window's buffer after a keyframe over 1 MiB (the encoder's cut shrinks by STEP_DOWN per such
event, `cap_steps`) is not what the encoder uses.
A5: the tester line ("a keyframe every 1 s (every N pictures at F fps)") is made before the rate is lowered.
"""
import inspect
from types import SimpleNamespace

import autotune
import eyepiece_pc as ep_pc

MON = ep_pc.DdaOutput(0, name='\\\\.\\DISPLAY1')


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _mode(monkeypatch, hz):
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: (1920, 1080, hz))


def _desktop():
    plan = autotune.Plan(preset='latency', pipelines=[SimpleNamespace(encoder='h264_nvenc')], fps=100, mbit=30.0,
                         vbv_frames=0, keyframe_s=1)
    return SimpleNamespace(source='desktop', web360=None, plan=plan, mbit=30.0, keyframe_seconds=1)


def _start(args, clock, fps):
    """What `session()` does at its start: capture_rate, then the step policy's session events."""
    fps = ep_pc.capture_rate(args, 'ddagrab', MON, fps, log=lambda m: None)
    policy = args.plan._policy()
    policy.clock, policy.temps = clock, (lambda: {})
    ep_pc.tell_plan(args, 'session_start', 'desktop')
    clock.t += 2.0
    ep_pc.tell_plan(args, 'picture_confirmed')
    return fps


def _feed(args, fps, clock, state, rates, log):
    """One 3 s send window per entry (None = a healthy sender: sends what it captures); steps applied as the session
    applies them. -> (fps, [(old, new)])."""
    steps = []
    for rate in rates:
        clock.t += autotune.STEP_WINDOW_S
        r = float(fps if rate is None else rate)
        state['sent'] += int(round(r * autotune.STEP_WINDOW_S))
        stats = {'send_fps': r, 'sent_prev': state['sent'], 'paused': False, 'idr_over_cap': 0}
        new = ep_pc.ask_step_down(args.plan, stats, log)
        if new is None:
            new = ep_pc.ask_step_up(args.plan, stats, log, 0)
        if new is not None:
            old = fps
            fps = ep_pc.capture_rate(args, 'ddagrab', MON, ep_pc.apply_plan(args, new, fps), log)
            steps.append((old, fps))
    return fps, steps


def test_a1_screen_faster_after_the_start_steps_back_up_to_100(monkeypatch):
    """60 Hz at the start, 144 Hz at the next session (restart), then a step down and a step up: 1.6.3 gave 100."""
    args, clock, state, lines = _desktop(), Clock(), {'sent': 0}, []
    _mode(monkeypatch, 60)
    fps = _start(args, clock, 100)
    _mode(monkeypatch, 144)
    fps = _start(args, clock, fps)                  # _stream_one passes the last session's fps (r['fps'])
    assert fps == 100
    fps, _ = _feed(args, fps, clock, state, [None] * 10 + [64.4] * 4, lines.append)
    assert fps == 50, lines
    fps, steps = _feed(args, fps, clock, state, [None] * 40, lines.append)
    assert fps == 100, (steps, lines)


def test_a2_step_down_at_60_then_a_faster_screen_steps_back_up_to_100(monkeypatch):
    """A step down at 60 Hz clears `refresh_lowered`; the screen then runs 144 Hz: the run must find 100 again."""
    args, clock, state, lines = _desktop(), Clock(), {'sent': 0}, []
    _mode(monkeypatch, 60)
    fps = _start(args, clock, 100)
    fps, _ = _feed(args, fps, clock, state, [None] * 10 + [40.0] * 4, lines.append)
    assert fps == 50, lines
    _mode(monkeypatch, 144)
    fps = _start(args, clock, fps)
    fps, steps = _feed(args, fps, clock, state, [None] * 40, lines.append)
    assert fps == 100, (steps, lines)


def test_a3_selftest_accepts_a_stream_at_the_screens_proven_refresh():
    import selftest
    r = {'stream': {'w': 1920, 'h': 1080, 'codec': 0, 'fps': 60}, 'first_type': selftest.ep.EP_STREAM,
         'video': 300, 'keys': 3, 'key_mismatch': 0, 'malformed': 0}
    pr = {'width': 1920, 'height': 1080, 'has_b_frames': '0', 'refs': 1}
    out = selftest.checks(r, pr, {'fps': 60, 'sent': 300}, 300)
    assert out['STREAM fps is the fps the sender chose'], out


def test_a4_window_buffer_after_a_keyframe_over_1_mib_is_the_encoders():
    from gui import stream
    ev = stream.Events.__new__(stream.Events)
    ev._now, ev._change, ev._buffer_for, ev._steps = dict.fromkeys(stream.SETTINGS_KEYS), None, None, stream.STEPS
    sent = []
    ev._emit = lambda name, payload: sent.append(payload)
    plan = SimpleNamespace(preset='quality', fps=60, mbit=50.0, vbv_frames=2, vbv_frames_set=False,
                           pipelines=[SimpleNamespace(encoder='h264_nvenc')], encoder_preset={}, source='static')
    ev.plan_settings(plan, 'ddagrab', 'h264_nvenc', 60)
    ev._settings({'why': 'idr_cap'}, fps=60, mbit=45.0)       # plan step after a keyframe over 1 MiB: x0.9
    bits = ep_pc.vbv_size(45.0, 60, encoder='h264_nvenc', cap_steps=1)[0]     # what the encoder gets (M1)
    assert sent[-1]['vbv_ms'] == round(bits * 1000.0 / 45e6, 1), sent[-1]


def test_a5_tester_line_names_the_rate_the_encoder_gets():
    src = inspect.getsource(ep_pc.session)
    assert src.index('fps = capture_rate(') < src.index('tester_encoder_line(args, fps'), \
        'the tester line counts pictures at the requested fps, the encoder gets the lowered one'
