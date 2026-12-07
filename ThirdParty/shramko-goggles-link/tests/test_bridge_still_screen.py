"""t4-c r2 R2 and minors: a still desktop on the bridge path.

Cause (goggles-bridge f153064, engine.py): NVENC defaults to gfxcapture, whose pacing filter sends no picture while
the screen is still; after SILENT_SECONDS = 5 the engine stops and starts the encoder and emits `capture_restart`,
and the next frame emits `streaming` again, which the Reporter took for a lost and found picture ("The picture is
back.", 11 times in 60 s in the Integra report of PR #73). The bridge path now asks for ddagrab unless --capture
is given; an explicit gfxcapture still restarts (upstream's engine), said once, no "The picture is back.".
Minors: a run ended by --bridge-seconds says "Stopped"; the summary counts the frames of all sessions."""
import types
from pathlib import Path

import pytest

import bridge_goggles2 as bridge

FLAG = '--experimental-bridge'


def fake_up(engine_cls, seen):
    def settings(dll, ffmpeg, **kw):
        seen.update(kw)
        return types.SimpleNamespace(windows=True, fps=kw.get('fps', 100), bitrate_mbps=kw.get('bitrate_mbps', 32),
                                     capture=kw.get('capture') or 'gfxcapture', encoder='nvenc')
    up = types.SimpleNamespace(root=Path('.'), usb=types.SimpleNamespace(UsbTransportError=type('UE', (Exception,), {})),
                               session=types.SimpleNamespace(SessionError=type('SE', (Exception,), {})))
    up.engine = types.SimpleNamespace(BridgeEngine=engine_cls, BridgeSettings=settings,
                                      encoder_command=lambda s: ['ffmpeg', '-c:v', 'h264_nvenc', '-bf', '0',
                                                                 '-bufsize', '100000'])
    return up


def dev():
    return dict(bus_name='E3T', instance_id='USB\\VID_2CA3&PID_0020\\SIM', port='Port_#0003.Hub_#0002',
                code=None, verdict='not_zv902', layout={4: 'ff/43/01'})


def run(tmp_path, argv, rows=()):
    seen, said = {}, []

    class Engine:
        def __init__(self, settings, log_path, **kw):
            self.on_event = kw['on_event']

        def run(self):
            for row in rows:
                self.on_event(dict(row))
    summary = bridge.run_bridge(dev(), [FLAG] + argv, said.append, lambda t: None, log_dir=tmp_path,
                                up=fake_up(Engine, seen), transport=lambda dll: pytest.fail('nothing opened'),
                                console_close=lambda on_close: (lambda: None))
    return seen, said, summary


def test_default_capture_on_the_bridge_path_is_ddagrab(tmp_path):
    seen, _, _ = run(tmp_path, ['--bridge-seconds=1'])
    assert seen['capture'] == 'ddagrab'


def test_explicit_gfxcapture_is_kept(tmp_path):
    seen, _, _ = run(tmp_path, ['--capture=gfxcapture', '--bridge-seconds=1'])
    assert seen['capture'] == 'gfxcapture'


STILL = [dict(event='connected', attempt=1), dict(event='ready', model='DJI Goggles Integra', identity='E3T ZV901'),
         dict(event='streaming', encoder_pid=1, gpu_realtime=False)]
for _ in range(11):                               # the report: 11 restarts in 60 s on a still desktop
    STILL += [dict(event='capture_restart'), dict(event='streaming', encoder_pid=2, gpu_realtime=False)]
STILL.append(dict(event='session_ended', frames=59, bytes=1000, discarded_bytes=0))


def test_capture_restarts_on_a_still_screen_are_not_a_lost_picture(tmp_path):
    _, said, summary = run(tmp_path, ['--capture=gfxcapture', '--bridge-seconds=60'], STILL)
    assert 'The picture is back.' not in said
    assert said.count(bridge.STILL_SCREEN_TEXT) == 1
    assert summary['capture_restarts'] == 11


def test_a_real_reconnect_still_says_the_picture_is_back():
    said = []
    r = bridge.Reporter(said.append, lambda t: None, clock=lambda: 0.0)
    for row in STILL[:3] + [dict(event='waiting', message='Waiting for powered goggles in Virtual Flight mode'),
                            dict(event='connected', attempt=2), dict(event='streaming', encoder_pid=3)]:
        r(row)
    assert said[-1] == 'The picture is back.'


def test_bridge_seconds_end_says_stopped(tmp_path):
    _, said, _ = run(tmp_path, ['--bridge-seconds=60'], STILL[:3])
    assert said[-1].strip().startswith('Stopped after 60 s') and 'Nothing more is sent' in said[-1]


def test_summary_counts_the_frames_of_every_session(tmp_path):
    rows = STILL[:3] + [dict(event='session_ended', frames=1527, bytes=10, discarded_bytes=0),
                        dict(event='connected', attempt=2), dict(event='streaming', encoder_pid=3),
                        dict(event='session_ended', frames=3484, bytes=20, discarded_bytes=0)]
    _, _, summary = run(tmp_path, ['--bridge-seconds=90'], rows)
    assert summary['frames'] == 1527 + 3484 and summary['bytes'] == 30
