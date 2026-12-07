"""t3-d d1.3: the launcher's report wiring. Triggers (a) error exit, (b) troubled run, (c) key during / before a
stream, (d) unclean last run; run.state on every exit path; the key thread (ADV-19 B1); offers only after main()
returned (ADV-19 B3); defaults {1,2,3} (lead decision 4); a new preview file per change (ADV-19 M6).

Fakes only: main() is replaced or driven with every device step faked; the transport is a fake `feedback._post`;
no goggles, no adb, the launcher is not started as a program."""
import builtins
import gzip
import inspect
import io
import json
import sys
import threading
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc', ROOT / 'tests'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import feedback  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402

STATS = ('send  40.1 fps avg |   3.9 Mbit/s | keys 2 | late-dropped 0 | shown %d dropped 0 decode 4525us | '
         'send 40.1 fps | lat p50 3.2 p95 230.4 ms | shown 40.0 fps | paused False | health unknown')
LOG_TEXT = '\n'.join([
    'Shramko Goggles Link 1.5.0',
    'Windows 10 Pro 19045, Python 3.13',
    'Receiver is running. Starting the picture...',
    'picture confirmed: ddagrab + h264_nvenc at 100 fps',
    STATS % 120, STATS % 1320,
]) + '\n'
ANSWER = (200, b'{"id": "abcd-1234", "deleteKey": "k"}')


def _forbidden_input(*a):
    raise AssertionError('input() called')


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    log = tmp_path / 'ShramkoGogglesLink' / 'logs' / 'run-20261204-120000.log'
    log.parent.mkdir(parents=True)
    log.write_text(LOG_TEXT, encoding='utf-8')
    fh = open(log, 'a', encoding='utf-8')
    console = io.StringIO()
    monkeypatch.setattr(sl, 'FB', {'phase': 'setup', 'state': None, 'prev': None, 'keys': None, 'sampler': None,
                                   'samples': [], 'report': None, 'play360': False})
    monkeypatch.setattr(feedback, 'PHASE', 'setup')
    monkeypatch.setitem(sl.LOG, 'path', log)
    monkeypatch.setitem(sl.LOG, 'fh', fh)
    monkeypatch.setitem(sl.LOG, 'console', console)
    e = types.SimpleNamespace(log=log, console=console, out=[], opened=[], posts=[], keys=[], events=[],
                              tmp=tmp_path)

    def say(text='', mark=True):
        e.out.append(text)
        fh.write(str(text) + '\n')               # the Tee: what say prints is in the run log
        fh.flush()
    monkeypatch.setattr(sl, 'say', say)
    monkeypatch.setattr(sl, '_open_file', e.opened.append)
    monkeypatch.setattr(sl, '_stop_bundled_adb', lambda: e.events.append('stop_bundled_adb'))
    monkeypatch.setattr(sl, '_owns_console', lambda: True)
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: True)
    monkeypatch.setattr(builtins, 'input', _forbidden_input)
    monkeypatch.setattr(sl, 'REPORT_URL', 'http://127.0.0.1:9/api/app-report')
    class Resp:                                          # the wire: feedback._post builds the request, gzip included
        status = ANSWER[0]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return ANSWER[1]

    class Opener:
        def open(self, req, timeout=None):
            e.posts.append(req.data)
            e.headers = dict(req.header_items())
            return Resp()
    monkeypatch.setattr(feedback.urllib.request, 'build_opener', lambda *a: Opener())
    monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py'])

    def key():
        e.events.append('key')
        return e.keys.pop(0) if e.keys else '\r'
    monkeypatch.setattr(sl, '_offer_key', key)
    rs = feedback.RunState()
    rs.running(log)
    sl.FB['state'] = rs
    yield e
    fh.close()


def _main_raises(exc, e, verdict='stop: the receiver ended (BLIND_OK)'):
    def main():
        try:
            raise exc
        finally:
            e.events.append('stop_once')
            sl.say(verdict)
    return main


def test_error_exit_offers_report(env, monkeypatch):
    monkeypatch.setattr(sl, 'main', _main_raises(sl.Fatal('the setup failed'), env))
    assert sl.run() == 1
    assert sl.OFFER_ERROR in env.out
    assert not any('send that file' in t for t in env.out)              # the offer replaces today's line
    assert env.posts == [] and env.opened == []
    assert feedback.RunState().read() == ('trouble', str(env.log))


def test_no_console_keeps_the_old_line(env, monkeypatch):
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: False)
    monkeypatch.setattr(builtins, 'input', lambda *a: '')
    monkeypatch.setattr(sl, 'main', _main_raises(sl.Fatal('x'), env))
    assert sl.run() == 1
    assert any('send that file' in t for t in env.out) and sl.OFFER_ERROR not in env.out


@pytest.mark.parametrize('keys', [['\r'], ['r', '\r'], ['r', '4', '\x1b'], ['s', '\r']])
def test_nothing_sent_without_S(env, monkeypatch, keys):
    env.keys[:] = keys
    monkeypatch.setattr(sl, 'main', _main_raises(sl.Fatal('x'), env))
    sl.run()
    assert env.posts == []                                              # zero transport calls
    assert len(env.opened) == keys.count('r') + keys.count('4')


def test_preview_equals_sent(env, monkeypatch):
    env.keys[:] = ['r', 's']
    monkeypatch.setattr(sl, 'main', _main_raises(sl.Fatal('x'), env))
    sl.run()
    assert len(env.posts) == 1 and len(env.opened) == 1
    sent = gzip.decompress(env.posts[0])
    assert sent == Path(env.opened[0]).read_bytes()
    assert feedback.render_body(json.loads(sent.decode('utf-8'))) == sent
    assert feedback.sha256(sent) in env.console.getvalue()              # the SHA-256 S sends was on screen
    assert 'abcd-1234' in env.console.getvalue()


def test_toggle_opens_new_file(env, monkeypatch):
    env.keys[:] = ['r', '2', 's']
    monkeypatch.setattr(sl, 'main', _main_raises(sl.Fatal('x'), env))
    sl.run()
    assert len(env.opened) == 2 and env.opened[0] != env.opened[1]
    a, b = (json.loads(Path(p).read_text(encoding='utf-8')) for p in env.opened)
    assert a['groups'] == [1, 2, 3] and b['groups'] == [1, 3]
    assert gzip.decompress(env.posts[0]) == Path(env.opened[1]).read_bytes()   # S sends the last file


def test_defaults_follow_lead_decision_4(env, monkeypatch):
    sl.FB['samples'] = [{'t_s': 3.0, 'exe': 'Liftoff.exe', 'fullscreen': True, 'mode': '1920x1080@60',
                         'gpu_temp_c': 61, 'gpu_load_pct': 80}]
    env.keys[:] = ['r', '4', '\r']
    monkeypatch.setattr(sl, 'main', _main_raises(sl.Fatal('x'), env))
    sl.run()
    first, second = (Path(p).read_text(encoding='utf-8') for p in env.opened)
    body = json.loads(first)
    assert body['groups'] == [1, 2, 3]                                  # 4 and 5 never pre-ticked
    assert 'Liftoff' not in first and '1920x1080@60' in first          # modes are technical (G2)
    assert 'Liftoff' in env.console.getvalue()                          # the window names what group 4 holds
    assert 'Liftoff' not in env.log.read_text(encoding='utf-8')         # never in the run log (G1)
    assert json.loads(second)['diagnostics']['foreground'][0]['exe'] == 'Liftoff.exe'


def test_exit_offer_after_stop_verdict(env, monkeypatch):
    env.keys[:] = ['r', '\r']
    monkeypatch.setattr(sl, 'main', _main_raises(sl.Fatal('the picture stopped'), env))
    sl.run()
    o = env.out
    assert o.index('stop: the receiver ended (BLIND_OK)') < o.index('\nProblem: the picture stopped') \
        < o.index(sl.OFFER_ERROR)
    assert env.events.index('stop_once') < env.events.index('stop_bundled_adb') < env.events.index('key')
    assert feedback.PHASE == 'ended'


def test_offer_texts_say_nothing_about_the_goggles_state():
    for t in (sl.OFFER_ERROR, sl.OFFER_TROUBLE, sl.UNCLEAN_TAIL, *sl.UNCLEAN_LINE.values(), sl.TMP_REFUSED_LATER):
        assert not any(w in t.lower() for w in ('fine', 'normal', 'safe')), t


def test_run_state_on_every_exit_path(env, monkeypatch):
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: False)
    monkeypatch.setattr(builtins, 'input', lambda *a: '')
    for exc, kind in ((None, 'clean'), (KeyboardInterrupt(), 'clean'), (SystemExit(0), 'clean'),
                      (SystemExit(2), 'trouble'), (sl.Fatal('x'), 'trouble'), (ValueError('x'), 'trouble')):
        feedback.RunState().running(env.log)

        def main(exc=exc):
            if exc is not None:
                raise exc
        monkeypatch.setattr(sl, 'main', main)
        sl.run()
        assert feedback.RunState().read()[0] == kind, exc


def test_trouble_offer_after_a_stopped_run(env, monkeypatch):
    with open(env.log, 'a', encoding='utf-8') as f:
        f.write('picture stopped: the goggles showed no new frame for 5 s while this PC kept sending\n')
    monkeypatch.setattr(sl, 'main', _main_raises(KeyboardInterrupt(), env))
    assert sl.run() == 0
    assert any(t.startswith('This run had trouble (the picture stopped)') for t in env.out)
    assert feedback.RunState().read() == ('trouble', str(env.log))
    assert env.posts == []


def test_clean_run_offers_nothing(env, monkeypatch):
    monkeypatch.setattr(sl, 'main', _main_raises(KeyboardInterrupt(), env))
    assert sl.run() == 0
    assert 'key' not in env.events and feedback.RunState().read()[0] == 'clean'


def test_trouble_reasons_from_real_line_shapes(env):
    lines = [STATS % 100, 'restarting the pipeline', 'restarting the encoder', STATS % 200,
             'encoder stalled: no packet for 5 s', 'Restarting the screen capture (1 of 3)',
             'The connection to the goggles ended (cable).', 'Receiver is running. Starting the picture...',
             'autotune step-down failed (OSError: x); keeping the current numbers',
             'The receiver on the goggles did not end: switch the goggles off and on']
    env.log.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    r = sl.trouble_reasons(env.log)
    # R20-D1: the receiver line in the log is not a reason; only this run's own stop verdict is
    assert r == ['4 restarts', 'the connection was lost', 'a step-down failed']
    sl.FB['receiver_left'] = True
    assert sl.trouble_reasons(env.log)[-1] == 'the receiver did not end'


def test_unclean_previous_run_offered_once(env, monkeypatch):
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: False)
    monkeypatch.setattr(feedback, 'queue_flush_async', lambda **k: None)
    old = env.log                                       # the fixture left `running <old>`: the window was closed
    for n in (2, 3):
        new = old.with_name('run-%d.log' % n)
        new.write_text('x\n', encoding='utf-8')
        monkeypatch.setitem(sl.LOG, 'path', new)
        sl.feedback_start()
        feedback.RunState().clean()                     # this run ended cleanly
    lines = [t for t in env.out if t.startswith(sl.UNCLEAN_LINE['unclean'])]
    assert len(lines) == 1 and sl.FB['prev'] == ('unclean', str(old))
    src = inspect.getsource(sl.main)
    assert src.index('show_start_notice()') < src.index('feedback_start()')


FLUSH_POST_S = 3.0       # the queued report's POST takes this long in the two tests below
START_BOUND_S = 2.0      # start must return sooner; 1.0 s failed once on a hosted Windows runner (1.49 s, 05.12)


def _start_with_slow_flush(monkeypatch, synchronous=False):
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: False)
    feedback._queue_add(b'{"page": "goggles-app"}', False, None, time.time())
    monkeypatch.setattr(feedback, '_post', lambda *a, **k: time.sleep(FLUSH_POST_S) or ANSWER)
    threads, real = [], feedback.queue_flush_async

    def flush(**k):
        threads.append(real(**k))
        if synchronous:
            threads[-1].join(10)                         # what a flush on the start path would cost
    monkeypatch.setattr(feedback, 'queue_flush_async', flush)
    t0 = time.monotonic()
    sl.feedback_start()
    took = time.monotonic() - t0
    for t in threads:
        t.join(10)                                       # no flush thread leaks into the next test
    return took, threads


def test_queue_flush_does_not_delay_start(env, monkeypatch):
    took, threads = _start_with_slow_flush(monkeypatch)
    assert took < START_BOUND_S and len(threads) == 1, took


def test_queue_flush_bound_still_catches_a_flush_that_blocks_start(env, monkeypatch):
    """Control for the bound above: a flush that waited on the start path (the real delay) fails it."""
    took, threads = _start_with_slow_flush(monkeypatch, synchronous=True)
    assert len(threads) == 1 and took >= START_BOUND_S, took


def test_mark_during_stream_sends_no_adb(env, monkeypatch):
    """(c) through the real stream_rounds: a key during the stream writes `user mark HH:MM:SS` to the log and
    nothing else; before the stream R opens a preview of log lines; neither calls adb nor the transport."""
    logged, adb_calls = [], []
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: logged.append(text))
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False: sl.on_key('r'))
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)

    class Adb:
        def __getattr__(self, name):
            adb_calls.append(name)
            return lambda *a, **k: True

    def run(args, log=None):
        n = len(adb_calls)
        for ch in 'rS4':
            sl.on_key(ch)
        assert len(adb_calls) == n

    deploy = types.SimpleNamespace(deploy=lambda adb, **k: None, SelinuxWriteMismatch=RuntimeError,
                                   TmpRefused=RuntimeError, TMP_REFUSED_TEXT='')
    ep = types.SimpleNamespace(run=run, GogglesLost=OSError, PictureStopped=KeyError, StreamError=LookupError)
    sl.stream_rounds([], Adb(), types.SimpleNamespace(), deploy, ep)
    marks = [t for t in logged if t.startswith('user mark ')]
    assert len(marks) == 3 and all(len(t) == len('user mark 12:00:00') for t in marks)
    assert len(env.opened) == 1 and env.posts == [] and adb_calls == []
    diag = json.loads(Path(env.opened[0]).read_text(encoding='utf-8'))['diagnostics']
    assert set(diag['goggles']) == {'model', 'firmware'}                # log lines only, no goggles read


def test_sampler_starts_with_the_picture_and_stops_after_the_stop(env, monkeypatch):
    calls = []

    class Sampler:
        def start(self):
            calls.append('start')

        def stop(self, timeout=1.0):
            calls.append('stop')
            return True

        def snapshot(self):
            return [{'t_s': 1.0, 'exe': 'game.exe', 'fullscreen': True, 'mode': '', 'gpu_temp_c': None,
                     'gpu_load_pct': None}]
    monkeypatch.setitem(sys.modules, 'foreground', types.SimpleNamespace(Sampler=Sampler))
    sl.sampler_start()
    sl.sampler_start()                                   # a second picture (reconnect) keeps the one sampler
    sl.sampler_stop()
    assert calls == ['start', 'stop'] and sl.FB['samples'][0]['exe'] == 'game.exe'
    assert 'game.exe' not in env.log.read_text(encoding='utf-8')
    src = inspect.getsource(sl.main)
    assert src.index('sampler_start()') > src.index('def on_picture')
    assert src.index('stop_once()\n        sampler_stop()') > 0       # after the stop that gives the goggles back


class FakeKb:
    def __init__(self, keys):
        self.keys = list(keys)
        self.calls = []

    def kbhit(self):
        self.calls.append('kbhit')
        return bool(self.keys)

    def getwch(self):
        if not self.keys:
            raise AssertionError('getwch called with no key waiting')
        self.calls.append('getwch')
        return self.keys.pop(0)


def test_key_thread_never_blocks_in_getwch():
    got, kb = [], FakeKb('ab')
    k = sl.KeyReader(got.append, kb=kb, interrupt=lambda: got.append('INT'))
    assert k.start()
    time.sleep(0.5)
    t0 = time.monotonic()
    k.stop()
    assert time.monotonic() - t0 < 0.5 and not k.thread.is_alive()
    assert got == ['a', 'b'] and kb.calls.count('getwch') == 2 and kb.calls.count('kbhit') >= 4


def test_ctrl_c_char_interrupts_main(monkeypatch):
    monkeypatch.setattr(sl, 'FB', dict(sl.FB, phase='stream'))
    got = []
    k = sl.KeyReader(got.append, kb=FakeKb(['x', '\x03']), interrupt=lambda: got.append('INT'))
    k.start()
    time.sleep(0.4)
    k.stop()
    assert got == ['x', 'INT']
    # the real interrupt reaches the main thread as KeyboardInterrupt
    kb = FakeKb([])
    k = sl.KeyReader(lambda ch: None, kb=kb)
    t0 = time.monotonic()
    k.start()
    threading.Timer(0.3, lambda: kb.keys.append('\x03')).start()
    with pytest.raises(KeyboardInterrupt):
        while time.monotonic() - t0 < 5:
            time.sleep(0.05)
    k.stop()
    assert time.monotonic() - t0 < 2


def test_no_key_thread_without_console(monkeypatch):
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: False)
    k = sl.KeyReader(lambda ch: None)
    assert k.start() is False and k.thread is None


def test_360_player_keeps_its_keys(monkeypatch):
    monkeypatch.setattr(sl, 'FB', dict(sl.FB, phase='stream', play360=True))
    kb = FakeKb('x')
    k = sl.KeyReader(lambda ch: None, kb=kb, active=lambda: not (sl.FB['phase'] == 'stream' and sl.FB['play360']))
    k.start()
    time.sleep(0.3)
    k.stop()
    assert kb.keys == ['x'] and kb.calls == []
