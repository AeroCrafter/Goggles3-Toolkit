"""Train 1.6.1, lane u161-f1 stage B: the Integra bridge path's ffmpeg command, the F1 test switches and the
Goggles 2 consent (contract C1). Fakes only: no USB, no goggles, no launcher, no ffmpeg run.

- bridge_command: ddagrab in one -filter_complex graph (perf stage-a fix 1); NVENC keyframes: 3 IDRs in the first
  0.3 s, -g = fps (1 s intra-refresh wave), a safety IDR every 30 s; buffer <= 400 000 / 384 000 bits; mode 160 = the
  1.6.0 command unchanged; the engine's process_factory runs the edited command (what was checked is what runs);
- SHRAMKO_BRIDGE_ENC / SHRAMKO_BRIDGE_F1: defaults new / off, a wrong value stops before anything is opened;
- F1 restart: the first streaming session ends once 3 s after its first frame (the engine's retried USB error);
  settle was removed in stage C (tests/test_bridge_161_f1c.py: a 'settle' value stops the run);
- C1: an identity "E3T ZV900" without the consent is refused after the identity request alone, with the code
  goggles2_needs_consent (event + run-log line); ZV901 (Integra) never needs it.
"""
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
CONSENT_TEXT = ('These are DJI Goggles 2 (experimental): open the Goggles screen and confirm the risk box first.')
DDA = 'ddagrab=output_idx=0:framerate=100:draw_mouse=1'
FIT = ('hwdownload,format=bgra,scale=1920:1080:force_original_aspect_ratio=decrease:flags=fast_bilinear:'
       'out_color_matrix=bt601,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=nv12')
# goggles-bridge f153064 engine.encoder_command for the window default (ddagrab, NVENC, 100 fps, 32 Mbps)
OLD = (['ffmpeg.exe', '-hide_banner', '-nostdin', '-loglevel', 'info', '-f', 'lavfi', '-i', DDA, '-vf', FIT,
        '-an', '-c:v', 'h264_nvenc', '-preset', 'p1', '-tune', 'ull', '-rc', 'cbr', '-zerolatency', '1', '-delay', '0',
        '-profile:v', 'high', '-b:v', '32000000', '-maxrate', '32000000', '-bufsize', '400000', '-bf', '0',
        '-g', '300', '-level:v', '5.1', '-flush_packets', '1', '-aud', '1', '-forced-idr', '1',
        '-multipass', 'qres', '-intra-refresh', '1', '-single-slice-intra-refresh', '0',
        '-force_key_frames', 'expr:not(mod(n,300))+lt(n,300)*not(mod(n,10))',
        '-bsf:v', 'filter_units=remove_types=12', '-thread_queue_size', '1', '-f', 'avi', 'pipe:1'])
NEW_KF = 'expr:lt(n,30)*not(mod(n,10))+not(mod(n,3000))'


def new_of(old, kf=NEW_KF, g='100', bufsize='400000'):
    i = old.index('-f')
    out = old[:i] + ['-filter_complex', old[i + 3] + ',' + old[i + 5] + '[v]', '-map', '[v]'] + old[i + 6:]
    out[out.index('-g') + 1] = g
    out[out.index('-force_key_frames') + 1] = kf
    out[out.index('-bufsize') + 1] = bufsize
    return out


S100 = types.SimpleNamespace(windows=True, fps=100, bitrate_mbps=32, capture='ddagrab', encoder='nvenc')


# ---- the command ---------------------------------------------------------------------------------------------

def test_new_command_is_one_graph_with_the_keyframe_policy():
    new = bridge.bridge_command(OLD, S100)
    assert new == new_of(OLD)
    assert ['-f', 'lavfi'] != new[5:7] and new[5:9] == ['-filter_complex', DDA + ',' + FIT + '[v]', '-map', '[v]']
    assert bridge.bridge_command(OLD, S100, '160') == OLD                 # the 1.6.0 command for the live A/B


def test_keyframes_three_idrs_in_0_3_s_then_every_30_s_at_60_and_100_fps():
    assert bridge.keyframe_expr(100) == NEW_KF
    assert bridge.keyframe_expr(60) == 'expr:lt(n,18)*not(mod(n,6))+not(mod(n,1800))'
    for fps in (60, 100):                         # evaluate the expression the way ffmpeg does, frame by frame
        idr = [n for n in range(0, 40 * fps) if (n < 3 * fps // 10 and n % (fps // 10) == 0) or n % (30 * fps) == 0]
        assert idr == [0, fps // 10, 2 * fps // 10, 30 * fps]


def test_amf_keeps_its_periodic_idrs_and_gfxcapture_keeps_its_input():
    amf = ['ffmpeg', '-f', 'lavfi', '-i', DDA, '-vf', FIT, '-an', '-c:v', 'h264_amf', '-bufsize', '400000', '-bf', '0',
           '-g', '300', '-header_spacing', '300', '-f', 'avi', 'pipe:1']
    out = bridge.bridge_command(amf, types.SimpleNamespace(fps=100))
    assert out[out.index('-g') + 1] == '300' and '-filter_complex' in out
    gfx = ['ffmpeg', '-f', 'lavfi', '-i', 'gfxcapture=monitor_idx=0', '-vf', 'select', '-c:v', 'h264_nvenc']
    assert bridge.bridge_command(gfx, S100) == gfx


def test_check_settings_checks_the_edited_command():
    up = types.SimpleNamespace(engine=types.SimpleNamespace(encoder_command=lambda s: list(OLD)))
    assert bridge.check_settings(up, S100) == new_of(OLD)
    assert bridge.check_settings(up, S100, '160') == OLD
    s60 = types.SimpleNamespace(windows=True, fps=60, bitrate_mbps=24, capture='ddagrab', encoder='nvenc')
    old60 = [c if c != '400000' else '448000' for c in OLD]
    cmd = bridge.check_settings(types.SimpleNamespace(engine=types.SimpleNamespace(encoder_command=lambda s: old60)),
                                s60)
    assert cmd[cmd.index('-bufsize') + 1] == '384000' and cmd[cmd.index('-g') + 1] == '60'


def test_switch_values_default_and_refuse():
    assert bridge.enc_mode({}) == 'new' and bridge.f1_modes({}) == frozenset()
    assert bridge.enc_mode({'SHRAMKO_BRIDGE_ENC': '160'}) == '160'
    assert bridge.f1_modes({'SHRAMKO_BRIDGE_F1': 'restart'}) == {'restart'}
    for env in ({'SHRAMKO_BRIDGE_ENC': 'fast'}, ):
        with pytest.raises(bridge.BridgeError):
            bridge.enc_mode(env)
    with pytest.raises(bridge.BridgeError):
        bridge.f1_modes({'SHRAMKO_BRIDGE_F1': 'restrat'})


# ---- run_bridge: the engine starts the edited command ---------------------------------------------------------

def fake_up(run, built, fps=100):
    up = types.SimpleNamespace(root=Path('.'), usb=types.SimpleNamespace(UsbTransportError=type('UE', (Exception,), {})),
                               session=types.SimpleNamespace(SessionError=type('SE', (Exception,), {})))

    class Engine:
        def __init__(self, settings, log_path, **kw):
            built.append(kw)
            self.settings, self.kw = settings, kw

        def run(self):
            run(self)

    def settings(dll, ffmpeg, **kw):
        built.append(kw)
        return types.SimpleNamespace(windows=True, fps=kw.get('fps', 100), bitrate_mbps=32, capture='ddagrab',
                                     encoder='nvenc')
    up.engine = types.SimpleNamespace(BridgeEngine=Engine, BridgeSettings=settings,
                                      encoder_command=lambda s: [c if c not in ('300', '400000') or s.fps == 100 else
                                                                 {'300': '180', '400000': '448000'}[c] for c in OLD])
    return up


def dev():
    return dict(bus_name=BUS, port=PORT, instance_id='USB\\VID_2CA3&PID_0020\\SIM', code=None, verdict='not_zv902')


def run_with(tmp_path, monkeypatch, env=None, argv=()):
    for k in ('SHRAMKO_BRIDGE_ENC', 'SHRAMKO_BRIDGE_F1'):
        monkeypatch.delenv(k, raising=False)
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    built, started, logged = [], [], []

    def run(engine):
        engine.kw['process_factory'](bridge_up.engine.encoder_command(engine.settings), stdout=subprocess.PIPE)
    bridge_up = fake_up(run, built)
    bridge.run_bridge(dev(), [FLAG] + list(argv), lambda t='': None, logged.append, log_dir=tmp_path, up=bridge_up,
                      transport=lambda dll: pytest.fail('nothing opened'),
                      process_factory=lambda cmd, **kw: started.append(cmd),
                      console_close=lambda on_close: (lambda: None))
    return started, logged, built


def test_the_engine_starts_the_new_command_by_default(tmp_path, monkeypatch):
    started, logged, _ = run_with(tmp_path, monkeypatch)
    assert started == [new_of(OLD)]
    assert any('encoder command new (SHRAMKO_BRIDGE_ENC), F1 switch off' in t for t in logged)


def test_switch_160_starts_the_old_command(tmp_path, monkeypatch):
    started, _, _ = run_with(tmp_path, monkeypatch, {'SHRAMKO_BRIDGE_ENC': '160'})
    assert started == [OLD]


def test_switch_new60_runs_60_fps_with_the_smaller_buffer(tmp_path, monkeypatch):
    started, _, built = run_with(tmp_path, monkeypatch, {'SHRAMKO_BRIDGE_ENC': 'new60'})
    assert built[0]['fps'] == 60
    cmd = started[0]
    assert cmd[cmd.index('-bufsize') + 1] == '384000' and cmd[cmd.index('-g') + 1] == '60'
    assert cmd[cmd.index('-force_key_frames') + 1] == 'expr:lt(n,18)*not(mod(n,6))+not(mod(n,1800))'


def test_a_wrong_switch_value_stops_before_anything_is_built(tmp_path, monkeypatch):
    with pytest.raises(bridge.BridgeError):
        run_with(tmp_path, monkeypatch, {'SHRAMKO_BRIDGE_F1': 'yes'})


# ---- F1 switches ---------------------------------------------------------------------------------------------

class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class Inner:
    def __init__(self):
        self.writes = []

    def write(self, data):
        self.writes.append(data)


class Retry(Exception):
    pass


def test_restart_ends_the_first_session_once_after_3_s():
    clock = Clock()
    f1 = bridge.F1Switch({'restart'}, Retry, lambda t: None, clock=clock)
    inner = Inner()
    t = f1.transport(inner)
    t.write(b'hb')                                      # before the first frame: never
    f1.on_event({'event': 'streaming'})
    clock.t = 2.9
    t.write(b'f1')
    clock.t = 3.0
    with pytest.raises(Retry):
        t.write(b'f2')                                  # nothing of it went out
    t.write(b'f3')
    assert inner.writes == [b'hb', b'f1', b'f3']
    inner2 = Inner()
    assert f1.transport(inner2) is inner2               # the next session is not wrapped: once per run
    f1.on_event({'event': 'streaming'})
    clock.t = 99
    assert not f1.restart_due()


def test_restart_ends_only_the_session_that_streamed_3_s_itself():
    """Review 28 R2 (adversary test_a2, adapted): session 1 streams and is lost after 1 s; session 2 opens 10 s later.
    Its handshake writes go out; only its own 3 s of frames end it, once; a stale wrapper never ends anything."""
    clock = Clock()
    f1 = bridge.F1Switch({'restart'}, Retry, lambda t: None, clock=clock)
    s1 = f1.transport(Inner())
    s1.write(b'frame')
    f1.on_event({'event': 'streaming'})                 # session 1's first frame at t = 0
    clock.t = 1.0
    s1.write(b'frame')                                  # then the link is lost (not by the switch)
    f1.on_event({'event': 'session_ended'})
    clock.t = 11.0
    inner2 = Inner()
    s2 = f1.transport(inner2)                           # the reconnect: the Virtual Flight handshake
    s2.write(b'hb')
    f1.on_event({'event': 'streaming'})                 # session 2's own first frame at t = 11
    clock.t = 13.9
    s2.write(b'f1')
    s1.write(b'stale')                                  # the old wrapper is not the current session: no restart
    assert not f1.restarted
    clock.t = 14.0
    with pytest.raises(Retry):
        s2.write(b'f2')
    s2.write(b'f3')
    assert inner2.writes == [b'hb', b'f1', b'f3']


def test_restart_clock_is_not_carried_into_a_new_transport_without_session_ended():
    clock = Clock()
    f1 = bridge.F1Switch({'restart'}, Retry, lambda t: None, clock=clock)
    f1.transport(Inner()).write(b'frame')
    f1.on_event({'event': 'streaming'})
    clock.t = 11.0
    s2 = f1.transport(Inner())                          # opened again with no session_ended row in between
    s2.write(b'hb')
    assert not f1.restarted


def test_restart_needs_reconnect_and_is_off_by_default():
    clock = Clock()
    for f1 in (bridge.F1Switch({'restart'}, Retry, lambda t: None, reconnect=False, clock=clock),
               bridge.F1Switch(frozenset(), Retry, lambda t: None, clock=clock)):
        inner = Inner()
        assert f1.transport(inner) is inner
        f1.on_event({'event': 'streaming'})
        clock.t += 10
        assert not f1.restart_due()


def test_settle_is_gone_stage_c():
    """Stage C removed settle (a sleep after the goggles' answer); the stage-C file tests the run refusing it."""
    assert bridge.F1_MODES == ('restart',)
    assert not hasattr(bridge.F1Switch, 'process_factory') and not hasattr(bridge, 'F1_SETTLE_S')


def test_reporter_says_the_test_restart_and_counts_no_lost_link():
    said = []
    r = bridge.Reporter(said.append, lambda t: None)
    r({'event': 'connected'})
    r({'event': 'waiting', 'message': 'Test switch SHRAMKO_BRIDGE_F1=restart: the first session restarts once'})
    assert said[-1] == 'Test switch SHRAMKO_BRIDGE_F1=restart: the first session restarts once.'
    assert r.summary['lost'] == 0 and not any('USB link ended' in s for s in said)


# ---- contract C1: Goggles 2 consent --------------------------------------------------------------------------

def reply(text, seq):
    body = bytes([0x3C, 0x2A, seq & 0xFF, seq >> 8, 0xC0, 0x00, 0xFF, 0x00]) + text
    return bytes(duml.frame(body))


class Link:
    def __init__(self, identity):
        self.identity, self.writes, self.pending, self.closed = identity, [], [], False

    def write(self, data):
        data = bytes(data)
        self.writes.append(data)
        if data[9:11] == b'\x00\xff':
            self.pending.append(reply(self.identity, data[6] | data[7] << 8))

    def read(self, timeout_ms=100):
        return self.pending.pop(0) if self.pending else b''

    def close(self):
        self.closed = True


def factory_for(identity, consent):
    up = types.SimpleNamespace(usb=types.SimpleNamespace(UsbTransportError=Retry))
    link, events = Link(identity), []
    f = bridge.transport_factory(up, BUS, PORT, lambda event, **fields: events.append(dict(event=event, **fields)),
                                 pnp=lambda: [dev()], open_inner=lambda dll: link, goggles2_consent=consent)
    return f, link, events


def test_goggles2_without_consent_is_refused_after_the_identity_alone():
    f, link, events = factory_for(b'E3T ZV900 AC', False)
    with pytest.raises(bridge.ConsentRefused) as e:
        f('x.dll')
    assert str(e.value) == CONSENT_TEXT and e.value.code == 'goggles2_needs_consent'
    assert isinstance(e.value, bridge.Refused) and isinstance(e.value, bridge.BridgeError)
    assert link.writes == [duml.identity_pkt(bridge.PROBE_SEQ)] and link.closed
    assert [ev for ev in events if ev['event'] == 'refused'] == [
        {'event': 'refused', 'code': 'goggles2_needs_consent', 'identity': 'E3T ZV900 AC'}]
    with pytest.raises(bridge.ConsentRefused):
        f('x.dll')                                      # refused for good, nothing opened again
    assert len(link.writes) == 1


def test_integra_never_needs_consent_and_goggles2_with_consent_streams():
    for identity, consent in ((b'E3T ZV901 AC', False), (b'E3T ZV900 AC', True)):
        f, link, events = factory_for(identity, consent)
        assert f('x.dll').stage == 2
        assert not [ev for ev in events if ev['event'] == 'refused']


def test_run_bridge_reads_the_consent_from_argv_or_the_keyword(tmp_path, monkeypatch):
    for k in ('SHRAMKO_BRIDGE_ENC', 'SHRAMKO_BRIDGE_F1'):
        monkeypatch.delenv(k, raising=False)

    def go(argv, **kw):
        logged = []

        def run(engine):
            engine.kw['transport_factory']('x.dll')
        bridge.run_bridge(dev(), [FLAG] + argv, lambda t='': None, logged.append, log_dir=tmp_path,
                          up=fake_up(run, []), transport=lambda dll: Link(b'E3T ZV900 AC'),
                          process_factory=lambda cmd, **k: None, console_close=lambda on_close: (lambda: None), **kw)
        return logged
    go(['--goggles2-consent'])
    go([], goggles2_consent=True)
    with pytest.raises(bridge.ConsentRefused):
        go([])
    logged = []
    with pytest.raises(bridge.ConsentRefused):
        bridge.run_bridge(dev(), [FLAG, '--goggles2-consent'], lambda t='': None, logged.append, log_dir=tmp_path,
                          up=fake_up(lambda e: e.kw['transport_factory']('x.dll'), []),
                          transport=lambda dll: Link(b'E3T ZV900 AC'), process_factory=lambda cmd, **k: None,
                          console_close=lambda on_close: (lambda: None), goggles2_consent=False)
    assert any("'code': 'goggles2_needs_consent'" in t for t in logged)      # the run-log line for the window


# ---- the real goggles-bridge (fetched, or SHRAMKO_GOGGLES_BRIDGE): golden lists --------------------------------

UPSTREAM = (bridge.upstream_root() / 'goggles_bridge' / 'engine.py').is_file()


@pytest.mark.skipif(not UPSTREAM, reason='goggles-bridge not fetched (scripts/fetch_upstreams.ps1)')
def test_golden_lists_on_the_pinned_goggles_bridge(monkeypatch):
    up = bridge.load_upstream()
    monkeypatch.setattr(up.engine, 'default_windows_encoder', lambda *a, **k: 'nvenc')
    s = bridge.make_settings(up, {}, 'driver.dll', 'ffmpeg.exe')
    old = [str(c) for c in up.engine.encoder_command(s)]
    assert old[1:] == OLD[1:]                           # the 1.6.0 command, as stage A measured it
    assert bridge.check_settings(up, s) == new_of(old)
    assert bridge.check_settings(up, s, '160') == old
    s60 = bridge.make_settings(up, {'fps': 60}, 'driver.dll', 'ffmpeg.exe')
    cmd = bridge.check_settings(up, s60)
    assert cmd[cmd.index('-b:v') + 1] == '24000000' and cmd[cmd.index('-bufsize') + 1] == '384000'
    assert cmd[cmd.index('-g') + 1] == '60' and cmd[cmd.index('-level:v') + 1] == '4.2'
