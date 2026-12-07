"""Lane t3-a stage 4: `--web360` wired into the sender (eyepiece_pc), with a fake Web360Session.

- `parse_args` takes `--web360[=deovr|youtube|URL]`, `--web360-fov`, `--web360-hook` and refuses a wrong start,
  `--play360` together, a view out of range and a PC without Chrome or Edge;
- the session starts once, at the first picture in the goggles, reads the newest stats' pose, gets the streamed
  monitor and the options, and is stopped on every exit path of `run()` (normal end, Ctrl+C, StreamError,
  SystemExit), kept over a lost connection (the launcher reconnects with the same args) and never opened twice;
- a closed browser window: one line, the stream goes on.
No browser, no adb, no USB, no goggles: the receiver loop is replaced by fakes in this process.
"""
from types import SimpleNamespace

import pytest

import eyepiece_pc as ep_pc


class FakeSession:
    instances = []

    def __init__(self, target, pose, monitor=None, view_deg=70.0, say=print, **kw):
        self.target, self.pose, self.monitor, self.view_deg, self.say, self.kw = target, pose, monitor, view_deg, say, kw
        self.starts = self.stops = 0
        self.alive = False
        self.start_result = True
        FakeSession.instances.append(self)

    def start(self):
        self.starts += 1
        self.alive = self.start_result
        return self.start_result

    def stop(self, timeout=15.0):
        self.stops += 1
        self.alive = False


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    import web360.browser
    FakeSession.instances.clear()
    monkeypatch.setattr(ep_pc, 'WEB360_FACTORY', FakeSession)
    monkeypatch.setattr(web360.browser, 'find_browser', lambda: 'C:/fake/chrome.exe')
    yield
    ep_pc._web360_close_all()


# ---- options -----------------------------------------------------------------------------------------------------

def test_bare_flag_is_deovr_with_head_pose_and_defaults():
    a = ep_pc.parse_args(['--web360'])
    assert (a.web360, a.web360_fov, a.web360_hook, a.headtrack) == ('deovr', 70.0, 'on', True)
    b = ep_pc.parse_args(['--web360=youtube', '--web360-fov=90', '--web360-hook=off'])
    assert (b.web360, b.web360_fov, b.web360_hook, b.headtrack) == ('youtube', 90.0, 'off', True)
    c = ep_pc.parse_args(['--web360=https://deovr.com/00ypyv'])
    assert c.web360 == 'https://deovr.com/00ypyv'
    d = ep_pc.parse_args([])
    assert (d.web360, d.headtrack) == (None, False)


def test_view_limits_match_the_session():
    from web360 import session
    assert (ep_pc.WEB360_VIEW_MIN, ep_pc.WEB360_VIEW_MAX) == session.VIEW_LIMITS
    assert ep_pc.WEB360_VIEW_DEFAULT == session.DEFAULT_VIEW_DEG


@pytest.mark.parametrize('argv, words', [
    (['--web360=not a site'], 'must be deovr, youtube or a web address'),
    (['--web360='], 'needs deovr, youtube or a web address'),
    (['--web360', '--play360=a.mp4'], 'cannot run together'),
    (['--web360', '--web360-fov=500'], '--web360-fov must be between 20 and 120'),
    (['--web360', '--web360-hook=maybe'], 'invalid choice'),
])
def test_wrong_values_are_refused_with_one_line(argv, words, capsys):
    with pytest.raises(SystemExit):
        ep_pc.parse_args(argv)
    assert words in capsys.readouterr().err.splitlines()[-1]


def test_no_chrome_or_edge_is_refused(monkeypatch, capsys):
    import web360.browser
    monkeypatch.setattr(web360.browser, 'find_browser', lambda: None)
    with pytest.raises(SystemExit):
        ep_pc.parse_args(['--web360=youtube'])
    assert 'needs Google Chrome or Microsoft Edge' in capsys.readouterr().err.splitlines()[-1]
    assert ep_pc.parse_args([]).web360 is None          # without the flag no browser is needed


# ---- session life in run() ---------------------------------------------------------------------------------------

def _args(**k):
    a = ep_pc.parse_args(['--web360=youtube', '--web360-fov=80', '--web360-hook=off'])
    a.events = []
    a.on_picture = lambda *x: a.events.append('picture')
    a.on_stats = lambda line: a.events.append('stats')
    a.on_stop = lambda: a.events.append('on_stop')
    a.web360_monitor = {'left': -1920, 'top': 0, 'width': 1920, 'height': 1080}
    for name, value in k.items():
        setattr(a, name, value)
    return a


def _fake_run(monkeypatch, end, pictures=2):
    """`_run` replaced: `pictures` sessions confirm a picture (new stats each), one stats line, then `end`."""
    seen = []

    def fake(args, log=print):
        for n in range(pictures):
            stats = {'shown': 40, 'pose': {'yaw': float(n), 'pitch': 0.0, 'roll': 0.0}}
            args.on_picture('ddagrab', 'h264_nvenc', 100, stats)
            seen.append(stats)
        args.on_stats('send 100 fps')
        if isinstance(end, BaseException):
            raise end
        return dict(sent=1, shown=1, sessions=pictures)
    monkeypatch.setattr(ep_pc, '_run', fake)
    return seen


@pytest.mark.parametrize('end', [None, KeyboardInterrupt(), ep_pc.StreamError('no encoder'), SystemExit(2)],
                         ids=['normal', 'ctrl-c', 'stream-error', 'system-exit'])
def test_one_session_started_at_the_picture_and_stopped_on_each_end(monkeypatch, end):
    seen = _fake_run(monkeypatch, end)
    args = _args()
    lines = []
    if end is None:
        ep_pc.run(args, log=lines.append)
    else:
        with pytest.raises(type(end)):
            ep_pc.run(args, log=lines.append)
    assert len(FakeSession.instances) == 1
    s = FakeSession.instances[0]
    assert (s.starts, s.stops) == (1, 1)
    kw = dict(s.kw)
    ev, meta = kw.pop('pose_event'), kw.pop('pose_meta')     # L2: the pump wakes on each pose of reader_loop
    lat, run_dir = kw.pop('lat_meta'), kw.pop('run_dir')     # L1: the stream's FrameJoin, the latprobe run dir
    assert kw.pop('predict_ms') is None                         # L3: None = predict.PREDICT_DEFAULT
    assert kw.pop('stream_stats')() is seen[-1]                 # u164-q Q2: the newest stats (send_fps, paused)
    kw.pop('refresh_hz')                                        # u164-q Q2b: reads the monitor's refresh (callable)
    assert lat()[0] is seen[-1].get('latency') and run_dir is None
    assert (s.target, s.monitor, s.view_deg, kw) == ('youtube', args.web360_monitor, 80.0, {'direct': False})
    assert hasattr(ev, 'wait') and seen[-1].get('pose_event') is ev and meta()[0] == seen[-1].get('pose_seq')
    assert s.say == lines.append
    assert s.pose() is seen[-1]['pose']                  # the newest session's pose, not the first one's
    assert args.events == ['picture', 'picture', 'stats', 'on_stop']   # the launcher's hooks still run
    assert ep_pc._WEB360_OPEN == []


def test_hook_on_passes_direct():
    args = ep_pc.parse_args(['--web360'])
    ep_pc.web360_prepare(args)
    args.on_picture('ddagrab', 'x', 100, {'shown': 40, 'pose': None})
    kw = {k: v for k, v in FakeSession.instances[0].kw.items()
          if not k.startswith('pose_') and k not in ('lat_meta', 'run_dir', 'predict_ms', 'stream_stats', 'refresh_hz')}
    assert kw == {'direct': True} and FakeSession.instances[0].target == 'deovr'
    ep_pc.web360_stop(args)


def test_browser_closes_after_the_goggles_stop_hook(monkeypatch):
    _fake_run(monkeypatch, None)
    args = _args()
    order = []
    args.on_stop = lambda: order.append(('on_stop', FakeSession.instances[0].stops))
    ep_pc.run(args)
    assert order == [('on_stop', 0)] and FakeSession.instances[0].stops == 1


def test_lost_connection_keeps_the_browser_and_the_reconnect_opens_no_second(monkeypatch):
    args = _args()
    _fake_run(monkeypatch, ep_pc.GogglesLost('closed'))
    with pytest.raises(ep_pc.GogglesLost):
        ep_pc.run(args)
    s = FakeSession.instances[0]
    assert (s.starts, s.stops, s.alive) == (1, 0, True)
    seen = _fake_run(monkeypatch, None)              # the launcher's next round, same args
    ep_pc.run(args)
    assert len(FakeSession.instances) == 1 and (s.starts, s.stops) == (1, 1)
    assert s.pose() is seen[-1]['pose']
    assert args.events.count('on_stop') == 2


def test_lost_connection_in_the_real_restart_loop(monkeypatch):
    """`_stream_one` (the loop of the sender) with a fake `session`: a restart, then the goggles go away."""
    results = iter([dict(reason='restart', err='capture stopped', sent=10, shown=40),
                    dict(reason='lost', err='connection closed', sent=10, shown=40)])

    def fake_session(args, ffmpeg, capture, encoder, fps):
        args.on_picture(capture, encoder, fps, {'pose': {'yaw': 1.0, 'pitch': 2.0, 'roll': 0.0}})
        args.on_stats('send')
        return next(results)
    monkeypatch.setattr(ep_pc, 'session', fake_session)
    monkeypatch.setattr(ep_pc.time, 'sleep', lambda s: None)

    def fake_run(args, log=print):
        return ep_pc._stream_one(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', dict(sent=0, shown=0, sessions=0), [], log)
    monkeypatch.setattr(ep_pc, '_run', fake_run)
    args = _args(fps=100, frames=0, play360=None)
    with pytest.raises(ep_pc.GogglesLost):
        ep_pc.run(args, log=lambda line: None)
    assert len(FakeSession.instances) == 1
    s = FakeSession.instances[0]
    assert (s.starts, s.stops) == (1, 0)
    ep_pc.web360_stop(args)                          # the launcher's finally (or the sender's main)
    ep_pc.web360_stop(args)
    assert s.stops == 1


def test_sender_main_closes_the_browser_after_a_lost_connection(monkeypatch):
    _fake_run(monkeypatch, ep_pc.GogglesLost('closed'))
    monkeypatch.setattr(ep_pc, 'tuning_report', lambda args, out=print: None)
    with pytest.raises(ep_pc.GogglesLost):
        ep_pc.main(['--web360', '--quiet'])
    assert [(s.starts, s.stops) for s in FakeSession.instances] == [(1, 1)]


def test_closed_window_one_line_and_the_stream_goes_on(monkeypatch):
    args = _args()
    lines = []
    link = ep_pc.web360_prepare(args, lines.append)
    args.on_picture('ddagrab', 'x', 100, {'shown': 40, 'pose': None})
    s = FakeSession.instances[0]
    args.on_stats('a')
    assert lines == []
    s.alive = False                                  # the user closed the browser window
    args.on_stats('b')
    args.on_stats('c')
    link.closer.join(5)
    assert lines == ['web360: the browser window is closed; the goggles go on showing the screen as usual.']
    assert s.stops == 1
    args.on_picture('ddagrab', 'x', 100, {'shown': 40, 'pose': None})    # a later restart opens no new browser
    assert len(FakeSession.instances) == 1
    assert args.events == ['picture', 'stats', 'stats', 'stats', 'picture']


def test_no_browser_at_start_means_no_retry(monkeypatch):
    class NoBrowser(FakeSession):
        def start(self):
            self.starts += 1
            return False
    monkeypatch.setattr(ep_pc, 'WEB360_FACTORY', NoBrowser)
    args = _args()
    ep_pc.web360_prepare(args)
    args.on_picture('ddagrab', 'x', 100, {})
    args.on_picture('ddagrab', 'x', 100, {})
    assert [(s.starts, s.stops) for s in FakeSession.instances] == [(1, 1)]


def test_without_the_flag_nothing_is_wrapped(monkeypatch):
    _fake_run(monkeypatch, None)
    args = ep_pc.parse_args([])
    picture, stats = args.on_picture, args.on_stats
    args.on_picture = lambda *a: None
    ep_pc.run(args)
    assert FakeSession.instances == [] and getattr(args, 'web360_link', None) is None
    assert args.on_stats is stats and picture is not None


def test_monitor_rectangle_of_the_streamed_monitor():
    analysis = {'monitors': [
        {'index': 0, 'name': '\\\\.\\DISPLAY1', 'adapter_index': 0, 'output_index': 0, 'primary': True},
        {'index': 1, 'name': '\\\\.\\DISPLAY2', 'adapter_index': 1, 'output_index': 0, 'primary': False}],
        'adapters': [
            {'index': 0, 'outputs': [{'index': 0, 'left': 0, 'top': 0, 'width': 2560, 'height': 1440}]},
            {'index': 1, 'outputs': [{'index': 0, 'left': 2560, 'top': -200, 'width': 1920, 'height': 1080}]}]}
    a = SimpleNamespace(monitor=None, display=0, display_given=False)
    assert ep_pc.web360_monitor_rect(a, analysis) == {'left': 0, 'top': 0, 'width': 2560, 'height': 1440}
    a.monitor = '1'
    assert ep_pc.web360_monitor_rect(a, analysis) == {'left': 2560, 'top': -200, 'width': 1920, 'height': 1080}
    a.monitor = 'DISPLAY2'
    assert ep_pc.web360_monitor_rect(a, analysis)['left'] == 2560
    assert ep_pc.web360_monitor_rect(a, None) is None
    assert ep_pc.web360_monitor_rect(a, {'monitors': []}) is None
