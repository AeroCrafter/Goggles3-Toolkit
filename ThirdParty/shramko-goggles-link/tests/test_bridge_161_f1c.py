"""Train 1.6.1, lane u161-f1 stage C: the encoder is warmed with the session's exact command before the goggles are
contacted (owner 05.12: find the cause, no crutches; review-27/f1/stage-a.md "По журналам Андрея (lead 28)").
Fakes only: no USB, no goggles, no launcher, no ffmpeg run (the fake prewarm runner stands in for subprocess.run).

- the prewarm (upstream's check_encoder with bridge_command of the one-frame command) runs before the engine is built
  and before anything is opened; its command is the session's command with a one-frame output;
- an encoder failure falls back to 60 fps, then 60 fps at 16 Mbps (P-20); none passing: a clear error naming the
  encoder with the tail of its log, before anything is opened;
- SHRAMKO_BRIDGE_PREWARM=off: the old order (no test encode); a wrong value stops the run; F1 'settle' is gone;
- the live A/B rows: session_in_process + prewarm after 'starting', encoder_spawn, first_frames (20 frames).
"""
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT))

import bridge_goggles2 as bridge  # noqa: E402
import duml  # noqa: E402

FLAG = '--experimental-bridge'
BUS, PORT = 'e3t', 'Port_#0003.Hub_#0002'
STDERR = ('[h264_nvenc @ 000001] OpenEncodeSessionEx failed: unsupported device (2): (no details)\n'
          '[h264_nvenc @ 000001] No capable devices found\n'
          'Error while opening encoder - maybe incorrect parameters such as bit_rate, rate, width or height\n')


def cmd_of(s, frames=0):
    """The shape of goggles-bridge's encoder_command (ddagrab + NVENC; frames=1: one frame to null)."""
    return (['ffmpeg.exe', '-hide_banner', '-nostdin', '-loglevel', 'error' if frames else 'info',
             '-f', 'lavfi', '-i', 'ddagrab=output_idx=0:framerate=%d:draw_mouse=1' % s.fps,
             '-vf', 'hwdownload,format=bgra,format=nv12', '-an', '-c:v', 'h264_nvenc', '-preset', 'p1',
             '-b:v', str(s.bitrate_mbps * 1_000_000), '-maxrate', str(s.bitrate_mbps * 1_000_000),
             '-bufsize', '400000', '-bf', '0', '-g', str(3 * s.fps), '-force_key_frames', 'expr:upstream',
             '-thread_queue_size', '1']
            + (['-frames:v', str(frames), '-f', 'null', '-'] if frames else ['-f', 'avi', 'pipe:1']))


def fake_settings(dll, ffmpeg, fps=100, bitrate_mbps=None, capture=None, encoder=None):
    limit = fps * 8 * 50_000 // 1_000_000             # goggles-bridge: 50 000 B average frame (40 / 24 Mbps)
    bitrate_mbps = min(32, limit) if bitrate_mbps is None else bitrate_mbps
    if bitrate_mbps > limit:
        raise ValueError('At %d fps, use at most %d Mbps' % (fps, limit))
    return types.SimpleNamespace(windows=True, fps=fps, bitrate_mbps=bitrate_mbps, capture=capture or 'ddagrab',
                                 encoder=encoder or 'nvenc')


def fake_check_encoder(s, run=subprocess.run):
    """goggles-bridge f153064 check_encoder, Windows branch."""
    try:
        result = run(cmd_of(s, frames=1), capture_output=True, text=True, errors='replace', timeout=30,
                     creationflags=0)
    except subprocess.TimeoutExpired:
        return 'No frame was captured within 30 seconds'
    if result.returncode == 0:
        return None
    return ('FFmpeg test encode failed. Check the NVIDIA driver and --display index.\n  '
            + '\n  '.join(result.stderr.strip().splitlines()[:8]))


def fps_of(cmd):
    return int(re.search(r'framerate=(\d+)', ' '.join(cmd)).group(1))


def mbps_of(cmd):
    return int(cmd[cmd.index('-b:v') + 1]) // 1_000_000


def dev():
    return dict(bus_name=BUS, port=PORT, instance_id='USB\\VID_2CA3&PID_0020\\SIM', code=None, verdict='not_zv902')


def default_script(engine, r):
    on = engine.kw['on_event']
    on(engine.log('starting'))
    try:
        engine.kw['transport_factory']('sim.dll')
    except Exception:  # noqa: BLE001 - the simulated open fails after it was recorded
        pass
    on(engine.log('ready', model='ZV901', identity='E3T ZV901 sim'))
    engine.kw['process_factory'](r.up.engine.encoder_command(engine.settings), stdout=subprocess.PIPE)
    for k in range(25):
        r.on_frame[0](40_000 if k == 0 else 3_000, k == 0, True)
    on(engine.log('session_ended', frames=25, bytes=115_000))
    on(engine.log('stopped'))


def run(tmp_path, monkeypatch, rc=None, env=None, argv=(), script=default_script):
    """run_bridge on the fakes; `rc` maps (fps, Mbps) of a prewarm to its exit code or 'timeout' (default 0)."""
    for k in ('SHRAMKO_BRIDGE_ENC', 'SHRAMKO_BRIDGE_F1', 'SHRAMKO_BRIDGE_PREWARM'):
        monkeypatch.delenv(k, raising=False)
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    r = types.SimpleNamespace(order=[], logged=[], said=[], started=[], engines=[], prewarms=[], on_frame=[])
    up = types.SimpleNamespace(root=Path('.'), usb=types.SimpleNamespace(UsbTransportError=type('UE', (Exception,), {})),
                               session=types.SimpleNamespace(SessionError=type('SE', (Exception,), {})))

    class Engine:
        def __init__(self, settings, log_path, **kw):
            r.order.append('engine built')
            r.engines.append(self)
            self.settings, self.kw, self.rows = settings, kw, []

        def log(self, event, **fields):               # EventLog: the row is written, then returned
            row = dict(seconds=0.0, event=event, **fields)
            self.rows.append(row)
            return row

        def run(self):
            script(self, r)
    up.engine = types.SimpleNamespace(BridgeEngine=Engine, BridgeSettings=fake_settings, encoder_command=cmd_of,
                                      check_encoder=fake_check_encoder)
    r.up = up
    real_factory = bridge.transport_factory

    def factory(*a, **kw):
        r.on_frame.append(kw.get('on_frame'))
        return real_factory(*a, **kw)
    monkeypatch.setattr(bridge, 'transport_factory', factory)

    def prewarm_run(cmd, **kw):
        key = (fps_of(cmd), mbps_of(cmd))
        r.order.append(('prewarm',) + key)
        r.prewarms.append((cmd, kw))
        code = (rc or {}).get(key, 0)
        if code == 'timeout':
            raise subprocess.TimeoutExpired(cmd, kw['timeout'], stderr='waiting for a desktop frame')
        return subprocess.CompletedProcess(cmd, code, '', '' if code == 0 else STDERR)

    def open_inner(dll):
        r.order.append('goggles open')
        raise up.usb.UsbTransportError('simulated: no goggles')

    def popen(cmd, **kw):
        r.order.append('encoder start')
        r.started.append(cmd)
        return types.SimpleNamespace(pid=1)
    bridge.run_bridge(dev(), [FLAG] + list(argv), lambda t='': r.said.append(t), r.logged.append, log_dir=tmp_path,
                      up=up, transport=open_inner, process_factory=popen,
                      console_close=lambda on_close: (lambda: None), prewarm_run=prewarm_run)
    return r


def core(cmd):
    """The command without its output part and log level: what the prewarm and the session share."""
    out = list(cmd)
    out[out.index('-loglevel') + 1] = '*'
    return out[:out.index('-frames:v')] if '-frames:v' in out else out[:-3]


# ---- the order: prewarm, then the engine, then the goggles ----------------------------------------------------

def test_prewarm_runs_before_the_engine_and_before_anything_is_opened(tmp_path, monkeypatch):
    r = run(tmp_path, monkeypatch)
    assert r.order[:3] == [('prewarm', 100, 32), 'engine built', 'goggles open']
    assert r.order.count(('prewarm', 100, 32)) == 1
    cmd, kw = r.prewarms[0]
    assert kw['timeout'] == bridge.PREWARM_TIMEOUT_S == 20
    assert cmd[-5:] == ['-frames:v', '1', '-f', 'null', '-']
    assert core(cmd) == core(r.started[0])            # the exact command of the session (edited by bridge_command)
    assert '-filter_complex' in cmd and cmd[cmd.index('-force_key_frames') + 1] == bridge.keyframe_expr(100)
    assert r.said[0] == bridge.PREWARM_TEXT
    assert any(re.match(r'bridge path: encoder test 1 passed in \d+ ms at 100 fps, 32 Mbps \(NVIDIA NVENC', t)
               for t in r.logged)


def test_a_failed_prewarm_falls_back_to_60_fps_then_16_mbps(tmp_path, monkeypatch):
    r = run(tmp_path, monkeypatch, rc={(100, 32): 1, (60, 24): 1})
    assert [o for o in r.order if isinstance(o, tuple)] == [('prewarm', 100, 32), ('prewarm', 100, 32),  # R6
                                                           ('prewarm', 60, 24), ('prewarm', 60, 16)]
    assert r.order.index('engine built') == 4 and r.order.index('goggles open') == 5
    s = r.engines[0].settings
    assert (s.fps, s.bitrate_mbps) == (60, 16)
    assert mbps_of(r.started[0]) == 16 and fps_of(r.started[0]) == 60
    assert r.started[0][r.started[0].index('-force_key_frames') + 1] == bridge.keyframe_expr(60)
    assert ('The encoder could not run at 100 fps, 32 Mbps on this PC; using 60 fps, 16 Mbps.') in r.said
    assert any(': picture at 60 fps, 16 Mbps' in t for t in r.said)            # the plan line names what runs
    row = next(x for x in r.engines[0].rows if x['event'] == 'prewarm')
    assert row['result'] == 'fallback' and (row['fps'], row['bitrate_mbps']) == (60, 16)
    assert [t['ok'] for t in row['tries']] == [False, False, False, True]


def test_60_fps_passing_stops_the_fallback_there(tmp_path, monkeypatch):
    r = run(tmp_path, monkeypatch, rc={(100, 32): 1})
    assert [o for o in r.order if isinstance(o, tuple)] == [('prewarm', 100, 32), ('prewarm', 100, 32),  # R6
                                                           ('prewarm', 60, 24)]
    assert 'The encoder could not run at 100 fps, 32 Mbps on this PC; using 60 fps, 24 Mbps.' in r.said


def test_no_encode_passing_is_a_clear_error_before_anything_is_opened(tmp_path, monkeypatch):
    with pytest.raises(bridge.BridgeError) as e:
        run(tmp_path, monkeypatch, rc={(100, 32): 'timeout', (60, 24): 1, (60, 16): 1})
    text = str(e.value)
    assert text.startswith('The video encoder (NVIDIA NVENC) could not encode on this PC (tried 100 fps 32 Mbps, '
                           '60 fps 24 Mbps, 60 fps 16 Mbps). Nothing was sent to the goggles.')
    assert 'No capable devices found' in text and 'Error while opening encoder' in text   # the tail of its log
    assert 'prewarm-4.log' in text                                            # R6: 100 fps twice, then 60, 60/16
    logs = sorted(p.name for p in tmp_path.glob('*.prewarm-*.log'))
    assert len(logs) == 4 and 'No capable devices found' in (tmp_path / logs[3]).read_text(encoding='utf-8')


def test_a_timed_out_prewarm_is_a_failure_with_its_own_time(tmp_path):
    up = types.SimpleNamespace(engine=types.SimpleNamespace(check_encoder=fake_check_encoder))
    s = fake_settings('x.dll', 'ffmpeg.exe')

    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw['timeout'], stderr=b'no frame yet')
    t = bridge.prewarm_encoder(up, s, 'new', run=slow, log_file=tmp_path / 'p.log')
    assert not t['ok'] and t['problem'] == 'No frame was encoded within 20 s' and t['tail'] == ['no frame yet']


# ---- the switches --------------------------------------------------------------------------------------------

def test_prewarm_off_keeps_the_old_order(tmp_path, monkeypatch):
    r = run(tmp_path, monkeypatch, env={'SHRAMKO_BRIDGE_PREWARM': 'off'})
    assert r.prewarms == [] and r.order[:2] == ['engine built', 'goggles open']
    assert any('SHRAMKO_BRIDGE_PREWARM=off (test switch)' in t for t in r.logged)
    assert next(x for x in r.engines[0].rows if x['event'] == 'prewarm')['result'] == 'off'


@pytest.mark.parametrize('env', [{'SHRAMKO_BRIDGE_PREWARM': 'maybe'}, {'SHRAMKO_BRIDGE_F1': 'settle'},
                                 {'SHRAMKO_BRIDGE_F1': 'settle,restart'}])
def test_a_wrong_switch_or_the_removed_settle_stops_before_anything(tmp_path, monkeypatch, env):
    order = []
    monkeypatch.setattr(bridge, 'prewarm_encoder', lambda *a, **kw: order.append('prewarm'))
    with pytest.raises(bridge.BridgeError):
        run(tmp_path, monkeypatch, env=env)
    assert order == []
    assert bridge.prewarm_on({}) is True and bridge.prewarm_on({'SHRAMKO_BRIDGE_PREWARM': 'OFF'}) is False


# ---- the live A/B rows ---------------------------------------------------------------------------------------

def test_ab_rows_in_the_jsonl_and_the_run_log(tmp_path, monkeypatch):
    r = run(tmp_path, monkeypatch)
    rows = r.engines[0].rows
    events = [x['event'] for x in rows]
    assert events == ['starting', 'session_in_process', 'prewarm', 'ready', 'encoder_spawn', 'first_frames',
                      'session_ended', 'stopped']
    sip = rows[1]
    pre = rows[2]
    assert sip['n'] >= 1 and sip['process_s'] >= 0
    assert pre['result'] == 'ok' and (pre['fps'], pre['bitrate_mbps']) == (100, 32) and pre['ms'] >= 0
    spawn = rows[4]
    assert spawn['spawn_in_process'] > pre['tries'][0]['spawn'] and spawn['ffmpeg'] == 'ffmpeg.exe'
    assert spawn['popen_ms'] >= 0 and spawn['since_ready_ms'] >= 0 and 'ffmpeg_age_s' in spawn
    ff = rows[5]
    assert ff['n'] == 20 and not ff['partial'] and len(ff['frames']) == 20
    assert ff['frames'][0][:3] == [40_000, 1, 1] and ff['frames'][1][:3] == [3_000, 0, 1]
    assert ff['frames'][0][3] >= 0
    assert any(t.startswith("[bridge] {'event': 'encoder_spawn'") for t in r.logged)
    r2 = run(tmp_path, monkeypatch)                    # the second Start in the same process
    assert r2.engines[0].rows[1]['n'] == sip['n'] + 1


def video_write(frame_bytes, key=False, seq=0):
    out, k = b'', 0
    while k < frame_bytes:
        chunk = min(bridge.V1_CHUNK, frame_bytes - k)
        header = [0] * 32
        header[bridge.VIDEO_LAST] = 1 if k + chunk == frame_bytes else 0
        body = ([0, 0, 0, 1, 0x65] + [0] * (chunk - 5)) if key and k == 0 else [0] * chunk
        out += duml.make_pkt(bridge.GOGGLES_1, 0x0B, 0x53, header + body, 0x00, seq + k)
        k += chunk
    return out


class Inner:
    def __init__(self):
        self.writes = []

    def write(self, data):
        self.writes.append(data)


def test_guard_reports_each_frame_with_its_keyframe_flag_and_whether_it_went_out():
    seen = []
    g = bridge.GuardedTransport(Inner(), stage=2, on_frame=lambda *f: seen.append(f))
    g.write(video_write(30_000, key=True))
    g.write(video_write(2_000))
    g.write(video_write(bridge.MAX_FRAME_BYTES + 500))           # dropped whole by the frame guard
    g.write(video_write(2_000))                                    # dropped: waiting for a keyframe
    g.write(video_write(30_000, key=True))
    assert seen == [(30_000, True, True), (2_000, False, True), (bridge.MAX_FRAME_BYTES + 500, False, False),
                    (2_000, False, False), (30_000, True, True)]


# ---- the real goggles-bridge (pinned, SHRAMKO_GOGGLES_BRIDGE): its check_encoder runs our command ---------------

UPSTREAM = (bridge.upstream_root() / 'goggles_bridge' / 'engine.py').is_file()


@pytest.mark.skipif(not UPSTREAM, reason='goggles-bridge not fetched (scripts/fetch_upstreams.ps1)')
def test_upstream_check_encoder_runs_the_session_command_with_one_frame():
    up = bridge.load_upstream()
    s = bridge.make_settings(up, bridge.parse_options([FLAG]), 'x.dll', 'ffmpeg.exe')
    seen = []

    def fake_run(cmd, **kw):
        seen.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 1 if len(seen) > 1 else 0, '', STDERR)
    ok = bridge.prewarm_encoder(up, s, 'new', run=fake_run)
    assert ok['ok'] and ok['problem'] is None
    cmd, kw = seen[0]
    assert cmd == bridge.bridge_command(up.engine.encoder_command(s, frames=1), s, 'new')
    assert core(cmd) == core(bridge.check_settings(up, s, 'new')) and kw['timeout'] == 20
    bad = bridge.prewarm_encoder(up, s, 'new', run=fake_run)
    assert not bad['ok'] and bad['problem'].startswith('FFmpeg test encode failed')
    assert bad['tail'][-1].startswith('Error while opening encoder')
