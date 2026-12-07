"""Train GUI lane A stage 3: the lead's live check 24 (review-24/gui-a-live-report.md) and plan section 12.

K1  the window runs the launcher's main() in its session thread: that thread's progress feeds the goggles'
    keep-alive (fake clock, > 45 s); a hung session thread stops feeding it even while other threads log; the
    console's install() call and its main-thread rule are unchanged.
K2  the browser fallback's API shim lands in a real <script>, before the shell's own script, outside any comment;
    a page that never polls ends the program like a closed window.
K3  no event goes to the window after it is closed; pywebview's 'disposed WebView2' record is dropped.
S12 pose event, N3 question through the window hook, SHRAMKO_GOGGLES per session, Home's key buttons and the
    chosen device, one log per session, report_build(argv=...).
No stream, no USB, no adb, no goggles.
"""
import logging
import os
import sys
import threading
import time
import types
from html.parser import HTMLParser
from pathlib import Path

import pytest

import gui.jsapi as js
import shramko_goggles_link as sl
from gui import host, stream
from test_gui_host import Home, req  # noqa: F401 - the host test's helpers
from test_gui_launcher_hook import FakeAdb, real_launcher  # noqa: F401 - fixture reused

import deadman  # noqa: E402,I001
import eyepiece_pc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REAL_INSTALL = deadman.install
REAL_START_LOG = sl.start_log
REAL_N3_MODE = sl.n3_report_mode


@pytest.fixture
def launcher(real_launcher):  # noqa: F811 - test_gui_launcher_hook's fixture: the real main(), every device step faked
    return real_launcher


def _wait(cond, s=10.0):
    end = time.monotonic() + s
    while not cond() and time.monotonic() < end:
        time.sleep(0.01)
    return cond()


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(deadman, 'time', types.SimpleNamespace(monotonic=lambda: now[0], sleep=time.sleep))
    monkeypatch.setattr(deadman, '_INSTALLED', [])
    deadman.reset_stats_progress()
    yield now
    for ka in list(deadman._INSTALLED):
        ka.stopped.set()


# -- K1 -----------------------------------------------------------------------------------------------------------

def test_k1_window_session_thread_feeds_the_keepalive_and_a_hung_one_does_not(launcher,clock, monkeypatch):
    rec, _seen = launcher
    owners = []

    def install(adb, active, log=print, **k):
        owners.append((threading.current_thread(), k.get('owner')))
        return REAL_INSTALL(adb, active, log=lambda *a, **kk: None, request_stop=lambda adb, timeout: None,
                            keep_alive=lambda adb: None, **k)

    monkeypatch.setattr(deadman, 'install', install)
    ticks, hung = [], threading.Event()

    def run(args, log=None):
        args.on_picture('ddagrab', 'h264_nvenc', 100, {'shown': 1, 'dropped': 0})
        ka = deadman._INSTALLED[0]
        for i in range(24):                         # 120 s of fake time, one stats line every 5 s
            clock[0] += 5.0
            args.on_stats('send 100.0 fps avg | shown %d dropped 0' % (i + 2))
            ticks.append(ka.tick())
        hung.set()
        while True:                                 # the session thread hangs (until the stop's Ctrl+C)
            time.sleep(0.005)

    monkeypatch.setattr(eyepiece_pc, 'run', run)
    session = stream.Session(stream.LauncherCore(guard='held-by-window'), emit=host.Bus().emit, join_s=10)
    assert session.run_session('picture', []) == js.ok(kind='picture')
    assert hung.wait(10)
    assert len(ticks) == 24 and all(ticks)          # > 45 s: kept alive by the session thread's own progress
    th = session._thread
    assert owners == [(th, th)] and th is not threading.main_thread()
    ka = deadman._INSTALLED[0]
    late = []
    for _ in range(12):                             # hung: the main thread and a helper thread still log
        clock[0] += 5.0
        deadman.progress()
        helper = threading.Thread(target=deadman.progress)
        helper.start()
        helper.join()
        late.append(ka.tick())
    assert late == [True] * 9 + [False] * 3         # no keep-alive 45 s after the session thread's last progress
    assert session.clean_stop('button')['clean'] is True
    assert rec.count('request_stop') == 1 and rec.count('stop_receiver') == 1


def test_k1_console_keepalive_counts_only_the_main_thread(clock):
    ka = deadman.KeepAlive(lambda: None, lambda: True)          # install() of every console entry point: owner None
    deadman._INSTALLED[:] = [ka]
    deadman.progress()
    clock[0] += 40.0
    other = threading.Thread(target=deadman.progress)
    other.start()
    other.join()
    clock[0] += 10.0
    assert ka.owner is None and ka.tick() is False               # another thread's progress does not count
    deadman.progress()
    assert ka.tick() is True                                     # the main thread's does


def test_k1_console_main_installs_the_deadman_exactly_as_before(launcher,monkeypatch):
    calls = []
    monkeypatch.setattr(deadman, 'install', lambda *a, **k: calls.append((len(a), sorted(k))))

    def run(args, log=None):
        raise KeyboardInterrupt                                  # the console's Ctrl+C right away

    monkeypatch.setattr(eyepiece_pc, 'run', run)
    with pytest.raises(KeyboardInterrupt):
        sl.main(['--preset', 'fps'])
    assert calls == [(1, ['active', 'log'])]                     # no owner: the main thread, as before K1


# -- K2 -----------------------------------------------------------------------------------------------------------

class Scripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts, self.comments, self._in = [], [], False

    def handle_starttag(self, tag, attrs):
        if tag == 'script' and dict(attrs).get('type') != 'application/json':   # a data block is not a script
            self._in = True
            self.scripts.append('')

    def handle_endtag(self, tag):
        if tag == 'script':
            self._in = False

    def handle_data(self, data):
        if self._in:
            self.scripts[-1] += data

    def handle_comment(self, data):
        self.comments.append(data)


@pytest.fixture
def fallback():
    gone = []
    d = js.Desktop(Home(), js.GogglesApi(), js.ReportApi(), js.Session(), version='9.9.9')
    s = host.UiServer(api=d, on_gone=gone.append).start()
    s.gone_calls = gone
    yield s
    s.close()


def test_k2_shim_is_the_first_real_script_outside_any_comment(fallback):
    code, body = req(fallback, 'GET', fallback.base)
    assert code == 200
    p = Scripts()
    p.feed(body.decode('utf-8'))
    assert 'window.pywebview={api:api,fallback:true}' in p.scripts[0]
    assert 'const ggl = window.ggl' in p.scripts[1]              # the shell's own script runs after the shim
    assert not any('pywebview={api' in c for c in p.comments)
    shell = (ROOT / 'gui' / 'ui' / 'shell.html').read_bytes()
    assert b'<script>' in shell[:shell.index(b'-->')]            # the trap of live check 24 is still in the shell
    assert body.index(b'-->') < body.index(b'window.pywebview={api') < body.index(b'</head>')


def test_k2_inject_shim_without_a_script_or_head_still_announces_the_api():
    out = host.inject_shim(b'<p>no head</p>', '<script>x</script>')
    assert out.endswith(b'<script>x</script>')
    assert "dispatchEvent(new Event('pywebviewready'))" in host.SHIM


def test_k2_a_page_that_never_polls_ends_the_program(monkeypatch):
    gone = []
    s = host.UiServer(api=object(), on_gone=gone.append, first_poll_s=0.3).start()
    try:
        assert _wait(lambda: gone, 5) and gone[0].startswith('the page did not open')
    finally:
        s.close()


def test_k2_a_polling_page_is_not_ended_by_the_first_poll_deadline(fallback, monkeypatch):
    monkeypatch.setattr(host, 'POLL_S', 0.05)
    fallback.first_poll_s = 0.5
    assert req(fallback, 'GET', fallback.base + 'events?after=0')[0] == 200
    time.sleep(1.2)
    assert fallback.gone_calls == []


# -- K3 -----------------------------------------------------------------------------------------------------------

class FakeWindow:
    def __init__(self, fail=False):
        self.calls, self.fail, self.destroyed = [], fail, False

    def evaluate_js(self, script):
        self.calls.append(script)
        if self.fail:
            raise RuntimeError('ObjectDisposedException')

    def destroy(self):
        self.destroyed = True


def test_k3_no_event_reaches_the_window_after_close():
    w = FakeWindow()
    sink = host.WindowSink(w)
    sink('status', {'state': 'idle'})
    sink.close()
    assert len(w.calls) == 1 and 'status' in w.calls[0]          # what was queued got through first
    sink('stats', {'shown': 1})
    time.sleep(0.1)
    assert len(w.calls) == 1


def test_k3_program_quit_closes_the_sinks_before_destroying_the_window():
    bus = host.Bus()
    w = FakeWindow()
    sink = host.WindowSink(w)
    bus.sinks.append(sink)
    order = []
    w.destroy = lambda: order.append(('destroy', sink.closed.is_set()))
    prog = host.Program(None, None, bus)
    prog.window = w
    prog.quit()
    assert order == [('destroy', True)]


def test_k3_disposed_webview_record_is_dropped_others_pass():
    class ObjectDisposedException(Exception):
        pass

    f = host.GoneWindowFilter()

    def rec(exc):
        r = logging.LogRecord('pywebview', logging.ERROR, __file__, 1, 'Error occurred in script', None, None)
        if exc is not None:
            r.exc_info = (type(exc), exc, None)
        return r

    assert f.filter(rec(ObjectDisposedException("Cannot access a disposed object. Object name: 'WebView2'."))) is False
    assert f.filter(rec(ValueError('other'))) is True and f.filter(rec(None)) is True


# -- section 12 -----------------------------------------------------------------------------------------------------

def test_s12_1_pose_payload_and_pump():
    assert stream.pose_payload({'pose': {'yaw': 10.123, 'pitch': -2.5, 'roll': 0}, 'pose_t': 99.9}, 100.0) == \
        {'yaw': 10.12, 'pitch': -2.5, 'roll': 0.0, 'age_ms': 100.0}
    assert stream.pose_payload({'shown': 3}, 1.0) is None
    got = []
    sess = types.SimpleNamespace(_emit=lambda name, p: got.append((name, p)))
    events = stream.Events(sess, 'web360')
    core = stream.LauncherCore()
    core.phase = 'stream'
    args = types.SimpleNamespace(on_stats=lambda line: None, on_picture=lambda *a: None)
    core._chain(args, events)
    stats = {'shown': 1}
    args.on_picture('ddagrab', 'h264_nvenc', 60, stats)            # the sender's dict, updated in place
    stats.update(pose={'yaw': 1.0, 'pitch': 2.0, 'roll': 3.0}, pose_t=time.monotonic(), pose_seq=1)
    assert _wait(lambda: any(n == 'pose' for n, _ in got), 3)
    time.sleep(3 * stream.POSE_EVERY_S)
    assert [n for n, _ in got].count('pose') == 1                  # same pose_seq: not sent again
    stats.update(pose={'yaw': 5.0, 'pitch': 2.0, 'roll': 3.0}, pose_seq=2)
    assert _wait(lambda: [n for n, _ in got].count('pose') == 2, 3)
    assert [p for n, p in got if n == 'pose'][-1]['yaw'] == 5.0
    core.phase = 'idle'                                             # the pump ends with the stream


def test_s12_2_n3_question_goes_to_the_window_hook(launcher,monkeypatch):
    got = []
    monkeypatch.setattr(sl, 'n3_report_mode', lambda **k: got.append(k) or 0)

    class H(sl.Hooks):
        def instance_guard(self, argv):
            return 'g'

    h = H()
    with pytest.raises(SystemExit):
        sl.main([sl.N3_REPORT_FLAG], h)
    with pytest.raises(SystemExit):
        sl.main([sl.N3_REPORT_FLAG])
    assert got == [{'ask': h.ask, 'offer': False}, {}]             # the console: n3_report_mode() as before
    import n3_report
    asks, offers = [], []
    monkeypatch.setattr(n3_report, 'usb_devices', lambda: [])
    monkeypatch.setattr(n3_report, 'run', lambda usb, make_adb, ask, say, version: (asks.append(ask), (0, 'p'))[1])
    monkeypatch.setattr(sl, 'LOG', {'path': 'run.log', 'fh': None, 'console': None})
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: True)
    monkeypatch.setattr(sl, 'report_offer', lambda *a: offers.append(a))
    fn = REAL_N3_MODE                                               # the real one (main() above used the patch)
    ask = stream.WindowHooks(types.SimpleNamespace(_log=lambda t: None), sl,
                             types.SimpleNamespace(kind='n3_report')).ask
    assert fn(ask=ask, offer=False) == 0 and asks == [ask] and offers == []
    assert fn() == 0 and asks[-1] is input and len(offers) == 1     # the console: input(), then its offer


def test_s12_2_window_answers_yes_only_for_the_n3_session(monkeypatch):
    logged = []
    core = types.SimpleNamespace(_log=logged.append)
    assert stream.WindowHooks(core, sl, types.SimpleNamespace(kind='n3_report')).ask('Type Y: ') == 'y'
    assert stream.WindowHooks(core, sl, types.SimpleNamespace(kind='picture')).ask('Type Y: ') == ''
    assert len(logged) == 2


def test_s12_3_goggles_env_is_cleared_around_every_session(launcher,monkeypatch):
    seen_env = []

    def run(args, log=None):
        seen_env.append(os.environ.get('SHRAMKO_GOGGLES'))
        raise KeyboardInterrupt

    monkeypatch.setattr(eyepiece_pc, 'run', run)
    monkeypatch.setenv('SHRAMKO_GOGGLES', 'EARLIER-DEVICE')
    session = stream.Session(stream.LauncherCore(guard='g'), emit=host.Bus().emit, join_s=10)
    session.run_session('picture', [])
    assert _wait(lambda: not session.busy())
    assert seen_env == [None] and 'SHRAMKO_GOGGLES' not in os.environ


def test_s12_4_home_start_takes_the_chosen_device():
    # home.html is stage 3b's (lead 25): its key buttons and the Goggles-table device are tested there
    # (tests/test_gui_ui_rules.py on gui-a-ui); lane A keeps the API side.
    from gui import home
    assert home.start_options({'goggles': 'USB#1'}) == ['--goggles', 'USB#1']


def test_s12_5_one_log_per_session(launcher,monkeypatch, tmp_path):
    monkeypatch.setattr(sl, 'start_log', REAL_START_LOG)
    monkeypatch.setattr(sl, 'LOG', {'path': None, 'fh': None, 'console': None})
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setattr(sys, 'stdout', sys.stdout)
    monkeypatch.setattr(sys, 'stderr', sys.stderr)
    out0 = sys.stdout
    n = [0]

    def run(args, log=None):
        n[0] += 1
        print('gui-session-%d' % n[0])
        raise KeyboardInterrupt

    monkeypatch.setattr(eyepiece_pc, 'run', run)
    session = stream.Session(stream.LauncherCore(guard='g'), emit=host.Bus().emit, join_s=10)
    for i in range(2):
        if i:
            time.sleep(1.1)                         # run-%Y%m%d-%H%M%S.log: one name per second
        session.run_session('picture', [])
        assert _wait(lambda: not session.busy())
    logs = sorted((tmp_path / 'ShramkoGogglesLink' / 'logs').glob('run-*.log'))
    assert len(logs) == 2
    first, second = (p.read_text(encoding='utf-8') for p in logs)
    assert 'gui-session-1' in first and 'gui-session-2' not in first
    assert 'gui-session-2' in second and 'gui-session-1' not in second
    assert sys.stdout is out0 and sl.LOG['fh'] is None and sl.LOG['path'] == logs[1]


def test_s12_6_report_build_records_explicit_options_without_touching_sys_argv(monkeypatch):
    import feedback
    got = []
    monkeypatch.setattr(sl, 'FB', dict(sl.FB, samples=None, sampler=None))
    monkeypatch.setattr(feedback, 'collect', lambda *a, **k: got.append(k['argv']) or {})
    monkeypatch.setattr(feedback, 'Report', lambda bundle: bundle)
    argv = list(sys.argv)
    sl.report_build('user', 'no-such.log', 'running', argv=['--preset', 'fps'])
    sl.report_build('user', 'no-such.log', 'running')
    assert got == [['--preset', 'fps'], argv[1:]] and sys.argv == argv
    session = stream.Session(stream.LauncherCore(guard='g'))
    assert session.last_options == []
