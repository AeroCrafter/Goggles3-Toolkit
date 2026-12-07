"""Lane u161-f1, review 28 round 2 fixes (R3-R6, D1): the reviewer's adversary tests
(`C:/dev/ggl-wt/review-28/test_u161-f1_adversary_r2.py`) adapted, plus the cases each fix adds. Fakes only: the
real gui/stream.Session with a fake core; run_bridge / choose_settings with a fake prewarm runner and the pinned
goggles-bridge's real check_encoder. No launcher, no goggles, no adb, no USB, no ffmpeg run."""
import re
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'orchestrator')]

import bridge_goggles2 as bridge  # noqa: E402
from gui import stream  # noqa: E402

PLAN = ('Goggles 2 / Integra (by USB layout): picture at 100 fps, 32 Mbps, ddagrab + nvenc. Reads the identity '
        'first; only ZV900 / ZV901 get the picture.')
READY_ROW = "[bridge] {'event': 'ready', 'model': 'DJI Goggles Integra', 'identity': 'E3T ZV901 AC SIM'}"
USB_WAIT = ('Waiting for the goggles on USB. Switch them on and connect the USB data cable (not a charge-only one). '
            'Close DJI Assistant 2.')
# FFmpeg (N-113238) with the bridge's -filter_complex form and a capture filter it does not have
NO_DDAGRAB = ("[AVFilterGraph @ 000001c2696f7700] No such filter: 'ddagrab'\n"
              "Failed to set value 'ddagrab=output_idx=0:framerate=100:draw_mouse=1,hwdownload,format=bgra[v]' for "
              "option 'filter_complex': Filter not found\nError parsing global options: Filter not found\n")
# the NVENC session refusal seen live 03.12 with gfxcapture on a hybrid Intel + NVIDIA laptop (bridge.NVENC_REFUSED)
NVENC_REFUSED = ('[h264_nvenc @ 0000020a] OpenEncodeSessionEx failed: no encode device (1): (no details)\n'
                 '[h264_nvenc @ 0000020a] No capable devices found\n'
                 'Error while opening encoder - maybe incorrect parameters such as bit_rate, rate, width or height\n')


@pytest.fixture(autouse=True)
def _no_switches(monkeypatch):
    for name in (bridge.ENC_ENV, bridge.F1_ENV, bridge.PREWARM_ENV):
        monkeypatch.delenv(name, raising=False)


# -- R3: the window's steps around the encoder test ------------------------------------------------------------------
class Core:
    """A bridge session as the launcher runs it in the window: the instance guard first (checks_passed), then
    bridge_path() -> run_bridge's lines."""

    def __init__(self, lines):
        self.lines = lines

    def run(self, options, events):
        events.checks_passed()
        for line in self.lines:
            events.line(line)
        return 0, ''

    def begin_stop(self):
        pass

    def request_stop(self):
        return 'sent'

    def interrupt(self, th):
        pass

    def stop_once(self):
        pass

    def web360_stop(self):
        pass


def _steps_of(lines, monkeypatch):
    monkeypatch.setattr(stream.Events, 'timer', lambda s, fn: types.SimpleNamespace(daemon=False, start=lambda: None))
    seen = []
    session = stream.Session(Core(lines), emit=lambda n, p: seen.append((n, dict(p))), join_s=2.0)
    session.run_session('bridge', [])
    deadline = time.monotonic() + 5
    while session._thread is not None and time.monotonic() < deadline:
        time.sleep(0.01)
    return [p for n, p in seen if n == 'status' and p.get('step_id')]


def _before_answer(statuses):
    out = []
    for p in statuses:
        if p['step_id'] == 'answered':
            break
        out.append((p['step_id'], p['step_n']))
    return out


def test_r3_encoder_test_comes_before_the_virtual_flight_wait(monkeypatch):
    """Adversary b1: instance guard -> PREWARM_TEXT -> plan -> Virtual Flight hint -> answer. The window shows the
    encoder test as step 0 and only then the wait for Virtual Flight (with its hint); the number never goes back."""
    st = _steps_of([bridge.PREWARM_TEXT, PLAN, bridge.VIRTUAL_FLIGHT_HINT.splitlines()[0], READY_ROW,
                    bridge.READY_TEXT], monkeypatch)
    before = _before_answer(st)
    assert before == [('starting', 0), ('encoder_test', 0), ('looking', 1)], before
    test = next(p for p in st if p['step_id'] == 'encoder_test')
    assert test['state'] == 'starting' and test['step'] == 'Testing the video encoder on this PC'
    looking = next(p for p in st if p['step_id'] == 'looking')
    assert looking['hint'] == stream.BRIDGE_WAIT_HINT and looking['usual_s'] == 1
    assert [p['step_id'] for p in st][-1] == 'sending'


def test_r3_encoder_test_after_the_usb_wait_keeps_the_step_number(monkeypatch):
    """The goggles were not on USB at Start: the launcher's wait_for_device says its line (step 1) before run_bridge
    tests the encoder. The test then shows as part of that wait (step 1), never as step 0 again."""
    st = _steps_of([USB_WAIT, bridge.PREWARM_TEXT, PLAN, READY_ROW, bridge.READY_TEXT], monkeypatch)
    before = _before_answer(st)
    assert before == [('starting', 0), ('usb', 1), ('encoder_test', 1), ('looking', 1)], before


def test_r3_prewarm_off_waits_after_the_plan_line(monkeypatch):
    """SHRAMKO_BRIDGE_PREWARM=off (A/B only): no encoder test line; the plan line begins the wait."""
    st = _steps_of([PLAN, READY_ROW, bridge.READY_TEXT], monkeypatch)
    assert [(p['step_id'], p['step_n']) for p in st] == [('starting', 0), ('looking', 1), ('answered', 2),
                                                         ('sending', 3)]


# -- run_bridge: the prewarm, simulated ------------------------------------------------------------------------------
def _up():
    # like the needs_upstream tests: skip without a goggles-bridge checkout (CI fetches it at the pin)
    if not (bridge.upstream_root() / 'goggles_bridge' / 'engine.py').is_file():
        pytest.skip('goggles-bridge not fetched (scripts/fetch_upstreams.ps1)')
    up = bridge.load_upstream()
    up.engine.default_windows_encoder = lambda *a, **k: 'nvenc'
    return up


def _run(tmp_path, prewarm_run, argv=(), console_close=None):
    dev = dict(bus_name='e3t', port='Port_#0003.Hub_#0002', instance_id='USB\\VID_2CA3&PID_0020\\SIM', code=None,
               verdict='not_zv902')
    opened, said = [], []

    def transport(dll):
        opened.append(dll)
        raise AssertionError('the goggles were opened in a test whose prewarm never passes')
    try:
        bridge.run_bridge(dev, list(argv) + ['--bridge-seconds=1'], lambda t='': said.append(t), said.append,
                          ffmpeg='ffmpeg.exe', log_dir=tmp_path, up=_up(), transport=transport,
                          process_factory=lambda *a, **k: None, prewarm_run=prewarm_run,
                          console_close=console_close)
    except bridge.BridgeError as e:
        return str(e), opened, said
    raise AssertionError('the run did not end with the prewarm failure')


def failing(stderr, rc=1):
    calls = []

    def run(cmd, **kw):
        calls.append([str(c) for c in cmd])
        return types.SimpleNamespace(returncode=rc, stderr=stderr, stdout='')
    run.calls = calls
    return run


def test_r4_missing_capture_filter_keeps_the_session_action(tmp_path):
    """Adversary b3: an FFmpeg without ddagrab (default capture). Upstream's line says 'or try --capture ddagrab' (the
    capture that just failed); the error gives NO_CAPTURE_TEXT as the session did, after one try (fps cannot help)."""
    run = failing(NO_DDAGRAB)
    text, opened, _ = _run(tmp_path, run)
    assert not opened
    assert bridge.NO_CAPTURE_TEXT % ('ddagrab', 'gfxcapture') in text and 'try --capture ddagrab' not in text, text
    assert len(run.calls) == 1 and '(tried 100 fps 32 Mbps)' in text, (len(run.calls), text)


def test_r4_hybrid_laptop_refusal_keeps_the_ddagrab_action(tmp_path):
    """Adversary b3b: --capture=gfxcapture on a hybrid Intel + NVIDIA laptop, NVENC refuses: HYBRID_GPU_TEXT
    ('--capture=ddagrab'), not upstream's generic driver line."""
    run = failing(NVENC_REFUSED)
    text, opened, _ = _run(tmp_path, run, argv=['--capture=gfxcapture'])
    assert not opened
    assert '--capture=ddagrab' in text and 'Check the NVIDIA driver' not in text, text
    assert len(run.calls) == 1


def test_r4_no_hint_never_names_the_failed_capture(tmp_path):
    """A 'Filter not found' for another filter (no hint applies): upstream's 'or try --capture ddagrab' is cut while
    ddagrab is what failed; the fps fallbacks still run (the failure may depend on them)."""
    run = failing('No such filter: hwdownload\nFilter not found\n')
    text, opened, _ = _run(tmp_path, run)
    assert not opened and 'try --capture ddagrab' not in text and 'has no ddagrab capture' in text, text
    assert len(run.calls) > 1


# -- R5: the error names only logs that exist ------------------------------------------------------------------------
def _named_logs(text):
    return [p.strip() for p in re.findall(r'Encoder log: (.+)', text)]


def test_r5_ffmpeg_that_cannot_start_names_no_log(tmp_path):
    """Adversary b3c: the ffmpeg file cannot start (missing, blocked by antivirus): no stderr, no log written, so
    the error names no log (it said 'Encoder log: <...prewarm-3.log>', a file that does not exist)."""
    def run(cmd, **kw):
        raise FileNotFoundError(2, 'The system cannot find the file specified')
    text, opened, _ = _run(tmp_path, run)
    assert not opened and 'FFmpeg did not start' in text, text
    assert _named_logs(text) == [], text


def test_r5_names_the_last_log_that_was_written(tmp_path):
    """Try 1 printed an error (its log exists), the later tries printed nothing: the error names try 1's log."""
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return types.SimpleNamespace(returncode=1, stderr='first try said this\n' if len(calls) == 1 else '',
                                     stdout='')
    text, opened, _ = _run(tmp_path, run)
    named = _named_logs(text)
    assert len(calls) > 1 and len(named) == 1 and named[0].endswith('.prewarm-1.log'), text
    assert Path(named[0]).read_text(encoding='utf-8') == 'first try said this\n'


# -- R6: a cold first failure is repeated at the same settings -------------------------------------------------------
def _choose(tmp_path, outcomes):
    """choose_settings with the pinned check_encoder; outcomes per ffmpeg start: 'ok', 'fail' or 'timeout'
    (the last one repeats). Returns (settings, row, said, [(fps, Mbps) per start])."""
    calls = []

    def run(cmd, **kw):
        cmd = [str(c) for c in cmd]
        fps = int(re.search(r'framerate=(\d+)', ' '.join(cmd)).group(1))
        calls.append((fps, int(cmd[cmd.index('-b:v') + 1]) // 1_000_000))
        what = outcomes[min(len(calls), len(outcomes)) - 1]
        if what == 'timeout':
            raise subprocess.TimeoutExpired(cmd, kw['timeout'], stderr='waiting for a desktop frame')
        return types.SimpleNamespace(returncode=0 if what == 'ok' else 1,
                                     stderr='' if what == 'ok' else NVENC_REFUSED, stdout='')
    said = []
    settings, row = bridge.choose_settings(_up(), bridge.parse_options([]), 'simulated.dll', 'ffmpeg.exe', 'new',
                                           said.append, said.append, tmp_path / 'bridge-x.jsonl', run=run)
    return settings, row, said, calls


def test_r6_one_cold_failure_keeps_the_session_settings(tmp_path):
    """Adversary b4: only the very first ffmpeg of the process fails (cold). The same settings are tried again and
    pass: the session runs at 100 fps, 32 Mbps and the window claims nothing about the PC."""
    settings, row, said, calls = _choose(tmp_path, ['fail', 'ok'])
    assert (settings.fps, settings.bitrate_mbps) == (100, 32)
    assert calls == [(100, 32), (100, 32)] and row['result'] == 'ok' and [t['ok'] for t in row['tries']] == [0, 1]
    assert not any(t.startswith('The encoder ') for t in said), said


def test_r6_two_failures_fall_back_and_say_could_not_run(tmp_path):
    """Both tries at the session's settings fail for a non-timeout reason: then 60 fps, and only then the sentence
    that the PC could not run 100 fps."""
    settings, row, said, calls = _choose(tmp_path, ['fail', 'fail', 'ok'])
    assert calls == [(100, 32), (100, 32), (60, 24)] and (settings.fps, settings.bitrate_mbps) == (60, 24)
    assert row['result'] == 'fallback'
    assert bridge.PREWARM_FALLBACK_TEXT % (100, 32, 60, 24) in said, said


def test_r6_a_timeout_never_claims_the_pc_cannot(tmp_path):
    """One of the two tries at the session's settings timed out: the fallback is said as a slow test, never as
    'could not run'."""
    for outcomes in (['timeout', 'fail', 'ok'], ['fail', 'timeout', 'ok']):
        settings, row, said, calls = _choose(tmp_path, outcomes)
        assert calls == [(100, 32), (100, 32), (60, 24)], (outcomes, calls)
        assert bridge.PREWARM_SLOW_TEXT % (100, 32, 60, 24) in said, said
        assert not any('could not run' in t for t in said), said


# -- D1: the console close handler covers the encoder test -----------------------------------------------------------
def _fake_close():
    state = dict(installed=0, removed=0, handlers=[])

    def console_close(on_close):
        state['installed'] += 1
        state['handlers'].append(on_close)

        def remove():
            state['removed'] += 1
        return remove
    return state, console_close


def test_d1_console_close_handler_is_active_during_every_encoder_test(tmp_path):
    """Adversary b2: the handler was installed only after the engine was built, so a console close / log-off /
    Ctrl+Break during the up to 4 test encodes met no handler of ours. Now it is active during each, and removed when
    the run ends with the test's error."""
    state, console_close = _fake_close()
    active = []

    def run(cmd, **kw):
        active.append(state['installed'] - state['removed'])
        return types.SimpleNamespace(returncode=1, stderr='x\n', stdout='')
    _run(tmp_path, run, console_close=console_close)
    assert len(active) == 4 and all(n == 1 for n in active), active
    assert state['installed'] == state['removed'] == 1, state


def _sleeper(spawned):
    """A stand-in for a test ffmpeg that hangs (a real child process, not ffmpeg): says one line, then sleeps."""
    def popen(cmd, **kw):
        p = subprocess.Popen([sys.executable, '-c', 'import sys, time; sys.stderr.write("cold\\n"); '
                              'sys.stderr.flush(); time.sleep(60)'], **kw)
        spawned.append(p)
        return p
    return popen


def test_d1_close_during_a_hung_encoder_test_ends_it_through_its_handle(tmp_path):
    """A console close while the test ffmpeg hangs: the handler ends that ffmpeg through its process handle, no
    further test starts, the run ends with PREWARM_STOPPED_TEXT and the handler returns before Windows' wait."""
    _up()                                    # skip here, not inside the thread, without a goggles-bridge checkout
    state, console_close = _fake_close()
    spawned = []
    procs = bridge.PrewarmProcs(popen=_sleeper(spawned))
    result = {}

    def go():
        try:
            result['text'] = _run(tmp_path, procs, console_close=console_close)[0]
        except BaseException as e:  # noqa: BLE001
            result['error'] = e
    th = threading.Thread(target=go, daemon=True)
    th.start()
    deadline = time.monotonic() + 15
    while not procs.live and time.monotonic() < deadline:
        time.sleep(0.02)
    assert procs.live, 'the test ffmpeg did not start'
    t0 = time.monotonic()
    state['handlers'][0]('the window was closed')      # what Windows calls on its own thread
    waited = time.monotonic() - t0
    th.join(15)
    try:
        assert result.get('text') == bridge.PREWARM_STOPPED_TEXT, result
        assert len(spawned) == 1 and spawned[0].poll() is not None, [p.poll() for p in spawned]
        assert waited < bridge.CLOSE_WAIT_S and state['installed'] == state['removed'] == 1, (waited, state)
    finally:
        for p in spawned:
            p.kill()


def test_d1_prewarm_procs_timeout_kills_the_child(tmp_path):
    """PrewarmProcs keeps subprocess.run's contract for check_encoder: on timeout the child is killed and
    TimeoutExpired carries its stderr; afterwards kill() refuses any new start."""
    spawned = []
    procs = bridge.PrewarmProcs(popen=_sleeper(spawned))
    with pytest.raises(subprocess.TimeoutExpired) as e:
        procs(['ffmpeg.exe'], capture_output=True, text=True, errors='replace', timeout=1.5)
    assert 'cold' in (e.value.stderr or '') and spawned[0].poll() is not None and procs.live == []
    procs.kill()
    with pytest.raises(OSError):
        procs(['ffmpeg.exe'], capture_output=True, text=True, timeout=1.5)
    assert len(spawned) == 1
