"""Lane u164-smooth (lead 33, 06.12): 360 sessions stay at 100 fps.

Laptop run 2 (1.6.3) stepped every 360 session from 100 to 50 fps ~5 s after start, judged on the two 3-s
windows of the browser launch (W1 send 65.1 / 66.5). S1 warm-up (no fps step before the picture is confirmed,
15 s after the session start, after a browser launch or a full-screen change; 4 low windows for 360), S2 the
reason in the step line, S3 bitrate before fps for 360. A fake clock drives the plan the way the session does:
`step_down` / `step_up` once a second, a stats window every 3 s (`sent_prev`, `send_fps`)."""
from types import SimpleNamespace

import pytest

import autotune
import eyepiece_pc as ep
from capture_base import Pipeline


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def _call(plan, name, *a):
    # getattr: on the base code the events do not exist and the run is judged on its steps alone
    fn = getattr(plan, name, None)
    if fn is not None:
        fn(*a)


def drive(seconds, fps_of, kind='desktop', confirm_at=1, holds=(), fps=100, mbit=50, encoder='h264_qsv',
          temp=None, start=True):
    """-> (changes [(t, fps, mbit, message)], final plan). `fps_of(t, target)` = the window's send rate."""
    clock = Clock()
    plan = autotune.Plan(preset='fps', pipelines=[Pipeline('ddagrab', encoder=encoder)], fps=fps, mbit=mbit,
                         vbv_frames=2, keyframe_s=1)
    temps = (lambda: {}) if temp is None else (lambda: {'NVIDIA GeForce RTX 3070 Laptop GPU': temp})
    plan.policy = autotune.StepPolicy(fps, mbit, encoder=encoder, temps=temps, clock=clock)
    if start:
        _call(plan, 'session_start', kind)
    stats = {'sent': 0, 'paused': False}
    changes = []
    for s in range(1, seconds + 1):
        clock.t = float(s)
        if s == confirm_at:
            _call(plan, 'picture_confirmed')
        if s in holds:
            _call(plan, 'hold_steps')
        if s % 3 == 0:
            stats['sent_prev'] = s
            stats['send_fps'] = fps_of(s, plan.fps)
        new = plan.step_down(stats) or plan.step_up(stats)
        if new is not None:
            plan = new
            changes.append((s, plan.fps, plan.mbit, plan.messages[-1]))
    return changes, plan


def _steps(changes):
    return [c[:3] for c in changes]


def run2_w1(t, target):
    # laptop run 2, W1: the browser launch windows 65.1 and 66.5 fps, then the PC holds 100
    return {3: 65.1, 6: 66.5}.get(t, target)


# ---- S1 warm-up ----------------------------------------------------------------------------------------------------

def test_s1_run2_browser_launch_windows_do_not_step_a_web360_session():
    changes, plan = drive(120, run2_w1, kind='web360', confirm_at=1, holds=(2,))
    assert changes == [] and plan.fps == 100


def test_s1_desktop_low_from_the_start_steps_after_the_warm_up_with_two_windows():
    changes, _ = drive(40, lambda t, f: 80.0 if f == 100 else f)
    # windows that began before 15 s (ends 3..17) are not judged; 18 and 21 low -> the step at 21
    assert _steps(changes) == [(21, 50, 50)]


def test_s1_no_step_before_the_picture_is_confirmed():
    changes, _ = drive(60, lambda t, f: 80.0 if f == 100 else f, confirm_at=30)
    # confirmed at 30: the window ending 33 began at 30 (judged), 33 and 36 low -> step at 36
    assert _steps(changes) == [(36, 50, 50)]


def test_s1_web360_needs_four_low_windows_desktop_two():
    low_3 = lambda t, f: 80.0 if 30 <= t <= 36 else f        # windows 30, 33, 36: three low
    assert drive(80, low_3, kind='web360')[0] == []
    assert drive(80, low_3, kind='play360')[0] == []
    assert _steps(drive(80, low_3, kind='desktop')[0]) == [(33, 50, 50)]
    low_4 = lambda t, f: 80.0 if 30 <= t <= 39 else f        # four low windows
    assert _steps(drive(80, low_4, kind='web360')[0]) == [(39, 100, 37.5)]


def test_s1_browser_launch_or_full_screen_change_holds_15_s():
    low = lambda t, f: 80.0 if 39 <= t <= 50 else f           # windows 39, 42, 45, 48: four low
    assert _steps(drive(80, low, kind='web360')[0]) == [(48, 100, 37.5)]
    # a full-screen change at 40: windows that began before 55 are not judged, the run of low ones restarts
    assert drive(80, low, kind='web360', holds=(40,))[0] == []


def test_s1_temperature_rule_is_not_held():
    changes, _ = drive(10, lambda t, f: f, encoder='h264_nvenc', temp=88)
    assert _steps(changes) == [(3, 50, 50)] and 'temperature 88 C' in changes[0][3]


def test_s1_without_session_events_the_old_rule_stays():
    # tests and callers that never call session_start keep the stage 6 rule: 2 windows, no warm-up
    changes, _ = drive(20, lambda t, f: 80.0 if f == 100 else f, start=False, confirm_at=0)
    assert _steps(changes) == [(6, 50, 50)]


def test_s1_the_sender_tells_the_plan_and_a_plan_without_events_is_fine():
    calls = []
    plan = SimpleNamespace(session_start=lambda kind: calls.append(('start', kind)),
                           picture_confirmed=lambda: calls.append('picture'), hold_steps=lambda: calls.append('hold'))
    ep.tell_plan(SimpleNamespace(plan=plan), 'session_start', 'web360')
    ep.tell_plan(SimpleNamespace(plan=plan), 'picture_confirmed')
    ep.tell_plan(SimpleNamespace(plan=SimpleNamespace()), 'hold_steps')        # test_step_down's FakePlan
    ep.tell_plan(SimpleNamespace(), 'hold_steps')                               # no plan
    ep.tell_plan(SimpleNamespace(plan=SimpleNamespace(hold_steps=lambda: 1 / 0)), 'hold_steps')   # never raises
    assert calls == [('start', 'web360'), 'picture']


def test_s1_s2_the_session_tells_the_plan_its_start_and_prints_the_reason(monkeypatch):
    from test_step_down import FakePlan, run_with
    events = []
    why = 'low send fps 70.0/95 over 2 windows of 3 s; fps 100 to 50'

    class Plan(FakePlan):
        def session_start(self, kind):
            events.append(('start', kind))

        def picture_confirmed(self):
            events.append('picture')

        def step_down(self, stats):
            new = FakePlan.step_down(self, stats)
            if new is not None:
                new.messages = ['step-down: %s -> 50 fps 20.0 Mbit/s' % why]
            return new

    _, _, _, lines, _, _, _ = run_with(monkeypatch, Plan(100, 30, after_s=1.0), [('ddagrab', 'h264_nvenc')])
    assert events[0] == ('start', 'desktop')
    assert sum(ln.startswith('autotune step-down: 100 fps 30 Mbit/s -> 50 fps 20 Mbit/s') and
               ln.endswith('(reason: %s)' % why) for ln in lines) == 1, lines


def test_s1_browser_launch_and_full_screen_change_hold_the_plan(monkeypatch):
    calls = []

    class FakeSession:
        def __init__(self, *a, **k):
            self.alive, self.fs = True, False

        def start(self):
            return True

        def stop(self):
            self.alive = False

    monkeypatch.setattr(ep, 'WEB360_FACTORY', FakeSession)
    monkeypatch.setattr(ep, '_WEB360_OPEN', [])
    args = SimpleNamespace(web360='deovr', plan=SimpleNamespace(hold_steps=lambda: calls.append('hold')))
    link = ep.Web360Link(args, log=lambda line: None)
    link.picture({})
    assert calls == ['hold']                       # the browser launch
    link.check()
    assert calls == ['hold']                       # no full-screen change yet
    link.session.fs = True
    link.check()
    link.check()
    assert calls == ['hold', 'hold']               # full screen reached: one hold
    link.session.fs = False
    link.check()
    assert calls == ['hold', 'hold', 'hold']       # full screen left: one more
    link.stop()


# ---- S2 the reason in the step line -----------------------------------------------------------------------------------

def test_s2_reason_has_the_low_rate_the_windows_and_the_gpu_temperature():
    changes, plan = drive(40, lambda t, f: {18: 65.1, 21: 66.5}.get(t, f), encoder='h264_nvenc', temp=83)
    assert _steps(changes) == [(21, 50, 50)]
    msg = changes[0][3]
    assert msg == 'step-down: low send fps 65.8/95 over 2 windows of 3 s, GPU 83 C; fps 100 to 50 -> 50 fps 50.0 Mbit/s'
    line = ep.step_line('autotune step-down', 100, 50, 50, 50.0, plan)
    assert line == ('autotune step-down: 100 fps 50 Mbit/s -> 50 fps 50.0 Mbit/s, restarting the encoder in the same '
                    'connection (reason: low send fps 65.8/95 over 2 windows of 3 s, GPU 83 C; fps 100 to 50)')
    from gui import stream
    m = stream.STEP_LINE.search(line)               # the GUI's reader of the line still gets the numbers
    assert m and m.groups() == ('autotune step-down', '100', '50', '50', '50.0')


def test_s2_qsv_has_no_temperature_and_bitrate_steps_say_so():
    changes, _ = drive(40, lambda t, f: 70.0 if t >= 18 else f, kind='web360')
    assert _steps(changes) == [(27, 100, 37.5)]
    assert changes[0][3] == ('step-down: low send fps 70.0/95 over 4 windows of 3 s; bitrate x0.75 -> 100 fps '
                             '37.5 Mbit/s')


def test_s2_step_reason_of_other_messages():
    p = SimpleNamespace(messages=['step-up: 60 s stable, GPU no reading -> 100 fps 50.0 Mbit/s'])
    assert ep.step_reason(p) == '60 s stable, GPU no reading'
    p = SimpleNamespace(messages=['step-down: picture over the 1 MiB cap, bitrate -10 % -> 45.0 Mbit/s'])
    assert ep.step_reason(p) == 'picture over the 1 MiB cap, bitrate -10 % -> 45.0 Mbit/s'
    assert ep.step_reason(SimpleNamespace(messages=[])) == '' and ep.step_reason(None) == ''
    assert ep.step_line('autotune step-up', 50, 30, 100, 30, None).endswith('in the same connection')


# ---- S3 bits before frames for 360 ----------------------------------------------------------------------------------

@pytest.mark.parametrize('kind, want', [
    ('desktop', [(100, 50), (50, 50), (50, 37.5)]),
    ('web360', [(100, 50), (100, 37.5), (50, 37.5)]),
    ('play360', [(100, 50), (100, 37.5), (50, 37.5)]),
])
def test_s3_step_order(kind, want):
    pol = autotune.StepPolicy(100, 50, encoder='h264_qsv', temps=lambda: {}, clock=Clock())
    _call(pol, 'session_start', kind)
    assert pol.steps() == want


def test_s3_web360_down_bits_then_frames_and_up_mirrors_it():
    # low at 100 fps until 60, then everything holds its target
    changes, plan = drive(260, lambda t, f: 70.0 if f == 100 and t < 60 else f, kind='web360')
    # down: 4 low windows after the warm-up, then 30 s apart; up: 60 s of good windows each, fps first
    assert _steps(changes) == [(27, 100, 37.5), (57, 50, 37.5), (120, 100, 37.5), (183, 100, 50)]
    assert plan.fps == 100 and plan.mbit == 50


def test_s3_desktop_order_unchanged():
    changes, _ = drive(260, lambda t, f: 70.0 if f == 100 and t < 60 else f, kind='desktop')
    assert _steps(changes)[:2] == [(21, 50, 50), (84, 100, 50)]


# ---- S4 the screen for 360 -------------------------------------------------------------------------------------------

from test_web360_display import D1, FHD_60, THIS_PC, FakeKernel32, FakeUser32, _wire, state  # noqa: E402,F401
from web360 import display as d  # noqa: E402

LAPTOP = [(1280, 720, 60), (1920, 1080, 60), (1920, 1080, 165), (2560, 1440, 60), (2560, 1440, 165)]  # d9ee5db
UW = [(1920, 1080, 60), (1920, 1080, 144), (2560, 1080, 60), (2560, 1080, 144)]


@pytest.mark.parametrize('cur, modes, want', [
    ((2560, 1440, 165), LAPTOP, (1920, 1080, 165)),         # the laptop of run 2: 1080p at its best refresh
    ((3840, 2160, 30), THIS_PC, (1920, 1080, 60)),          # this PC: as before
    ((1920, 1080, 60), FHD_60, None),                       # 1080p 60 Hz: stays
    ((2560, 1080, 144), UW, (1920, 1080, 144)),             # not 16:9: 1080p at its best refresh
    ((2560, 1440, 165), [(2560, 1440, 60)], None),          # no 1080p mode: stays, never only a lower refresh
    ((1366, 768, 60), [(1280, 720, 60), (1920, 1080, 60)], None),   # small, not 16:9: never a larger desktop
], ids=['laptop-1440p165', '4k30', '1080p60', 'ultrawide-144', 'no-1080p', 'small-not-16x9'])
def test_s4_choice(cur, modes, want):
    u = FakeUser32(m=(cur, modes + [cur]))
    b = d.Win32Display(u)
    m = d.choose(b.current('m'), b.modes('m'))
    assert (m and m[:3]) == want


def _sargs(**k):
    a = SimpleNamespace(web360='deovr', web360_display='auto', display=ep.DdaOutput(0, name=D1),
                        display_kernel32=FakeKernel32())
    a.__dict__.update(k)
    return a


def test_s4_laptop_switches_to_1080p165_and_back_keep_keeps_it(monkeypatch, state):  # noqa: F811
    u = FakeUser32(**{D1: ((2560, 1440, 165), LAPTOP)})
    monkeypatch.setattr(ep, 'DISPLAY_USER32', u)
    lines = []
    assert ep.web360_display_switch(_sargs(web360_display='keep'), lines.append) is False
    assert u.calls == [] and lines == []
    a = _sargs()
    assert ep.web360_display_switch(a, lines.append) is True
    assert u.calls == [(D1, (1920, 1080, 165), d.CDS_FULLSCREEN)]
    assert 'goes from 2560x1440 at 165 Hz to 1920x1080 at 165 Hz' in lines[0]
    ep.web360_stop(a)
    assert u.mon[D1]['cur'] == (2560, 1440, 165) and a.web360_display_hold.restores == 1


def test_s4_no_1080p_mode_one_true_line(monkeypatch, state):  # noqa: F811
    u = FakeUser32(**{D1: ((2560, 1440, 165), [(2560, 1440, 60)])})
    monkeypatch.setattr(ep, 'DISPLAY_USER32', u)
    lines = []
    assert ep.web360_display_switch(_sargs(), lines.append) is False
    assert u.calls == [] and lines == ['web360: the monitor %s runs 2560x1440 at 165 Hz and offers no 1920x1080 mode '
                                       'at 60 Hz or more; the mode stays.' % D1]
    u = FakeUser32(**{D1: ((1366, 768, 60), [(1280, 720, 60), (1920, 1080, 60)])})
    monkeypatch.setattr(ep, 'DISPLAY_USER32', u)
    assert ep.web360_display_switch(_sargs(), lines.append) is False
    assert u.calls == [] and len(lines) == 1               # a small panel: silent, as before


def test_s4_browser_window_follows_the_switched_mode(monkeypatch, state):  # noqa: F811
    import web360.browser
    from web360.session import monitor_args
    monkeypatch.setattr(web360.browser, 'find_browser', lambda: 'C:/fake/chrome.exe')
    u = FakeUser32(**{D1: ((2560, 1440, 165), LAPTOP)})
    seen = _wire(monkeypatch, u, ep.StreamError('x'))
    args = ep.parse_args(['--web360', '--quiet'])
    args.display_kernel32 = FakeKernel32()
    with pytest.raises(ep.StreamError):
        ep.run(args, log=lambda line: None)
    # probes and the browser's rectangle read the monitor list again after the switch
    assert seen['probe_mode'] == (1920, 1080, 165) and args.web360_monitor == (1920, 1080, 165)
    assert monitor_args((0, 0) + args.web360_monitor[:2])[1] == '--window-size=1920,1080'
    assert u.mon[D1]['cur'] == (2560, 1440, 165) and args.web360_display_hold.restores == 1


# ---- fix stage (lead 33): M1 heat step, M2 refresh floor, m re-arm limit -------------------------------------------

def test_m1_heat_step_lowers_fps_at_once_in_360_and_desktop_unchanged():
    web = drive(80, lambda t, f: f, kind='web360', encoder='h264_nvenc', temp=88)[0]
    assert _steps(web)[:1] == [(3, 50, 37.5)]
    assert _steps(drive(80, lambda t, f: f, kind='desktop', encoder='h264_nvenc', temp=88)[0])[:1] == [(3, 50, 50)]


@pytest.mark.parametrize('cur, modes, want', [
    ((2560, 1440, 144), [(1920, 1080, 60)], None),
    ((1920, 1200, 144), [(1920, 1080, 60), (1920, 1080, 144)], (1920, 1080, 144)),
    ((2560, 1080, 144), [(1920, 1080, 60)], None),
    ((2560, 1440, 165), LAPTOP, (1920, 1080, 165)),
], ids=['1440p144-fhd60', '1200p144-fhd144', 'uw144-fhd60', 'laptop165'])
def test_m2_refresh_floor(cur, modes, want):
    u = FakeUser32(m=(cur, modes + [cur]))
    b = d.Win32Display(u)
    m = d.choose(b.current('m'), b.modes('m'))
    assert (m and m[:3]) == want


def test_m_fullscreen_rearm_limited_to_once_per_60_s_and_idr_rule_acts():
    low = lambda t, f: 80.0
    # a page flapping every 10 s: without the limit the fps rule would never act
    changes, _ = drive(200, low, kind='web360', holds=tuple(range(20, 200, 10)))
    assert changes and changes[0][0] < 100
    # the 1 MiB rule acts during a hold
    clock = Clock()
    pol = autotune.StepPolicy(100, 50, clock=clock)
    pol.session_start('web360')
    pol.hold_for(15, limited=True)
    r = pol.down({'sent_prev': 1, 'send_fps': 100.0, 'idr_over_cap': 1}, 100, 50)
    assert r is not None and '1 MiB' in r[2]
