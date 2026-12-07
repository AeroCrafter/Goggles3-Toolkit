"""Lane u164-q Q3c: the testers' `--keyframe-interval=SECONDS` and `--vbv-ms=MS`.

Defaults unchanged (not given = the plan's 1 s keyframe and 2-picture buffer); given, they reach the ffmpeg line of
h264_qsv, h264_nvenc, h264_amf and libx264; out of range stops before anything starts; the launcher passes them on
like `--encoder=`. No real encoder, screen, adb or goggles."""
import sys
import time
from types import SimpleNamespace

import pytest

import eyepiece_pc as e
import shramko_goggles_link as sl
from test_step_down import FAKE, FakePlan, Receiver, fake_autotune

ENCODERS = ('h264_qsv', 'h264_nvenc', 'h264_amf', 'libx264')


def _opt(cmd, name):
    return cmd[cmd.index(name) + 1]


def _gop(cmd, encoder):
    """Every place the GOP length appears in the ffmpeg line of `encoder`."""
    out = {'g': _opt(cmd, '-g'), 'force': _opt(cmd, '-force_key_frames')}
    if encoder == 'h264_amf':
        out['header'] = _opt(cmd, '-header_spacing')
    if encoder == 'libx264':
        params = dict(kv.split('=') for kv in _opt(cmd, '-x264-params').split(':'))
        out['keyint'], out['min'] = params['keyint'], params['min-keyint']
    return out


@pytest.mark.parametrize('encoder', ENCODERS)
def test_defaults_unchanged(encoder):
    cmd = e.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 1, encoder=encoder, vbv_frames=2)
    assert _opt(cmd, '-bufsize') == str(2 * 30_000_000 // 100)
    assert set(_gop(cmd, encoder).values()) <= {'100', 'expr:not(mod(n,100))'}


@pytest.mark.parametrize('encoder', ENCODERS)
def test_keyframe_interval_sets_the_gop_everywhere(encoder):
    long = _gop(e.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 4.0, encoder=encoder), encoder)
    assert set(long.values()) == {'400', 'expr:not(mod(n,400))'}, long
    half = _gop(e.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 0.5, encoder=encoder), encoder)
    assert set(half.values()) == {'50', 'expr:not(mod(n,50))'}, half
    odd = _gop(e.encoder_command('ffmpeg', 'desktop', 50, 30, 0, 0.75, encoder=encoder), encoder)
    assert odd['g'] == '38'      # 37.5 pictures rounded; never a float in the ffmpeg line


@pytest.mark.parametrize('encoder', ENCODERS)
def test_vbv_ms_sizes_the_buffer_and_wins_over_the_plan(encoder):
    cmd = e.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 1, encoder=encoder, vbv_frames=1, vbv_ms=250)
    assert _opt(cmd, '-bufsize') == '7500000'        # 250 ms of 30 Mbit/s, not 1 picture (300000)
    assert _opt(cmd, '-maxrate') == _opt(cmd, '-b:v') == '30000000'
    tiny = e.encoder_command('ffmpeg', 'desktop', 100, 10, 0, 1, encoder=encoder, vbv_ms=10)
    assert _opt(tiny, '-bufsize') == '200000'         # the old floor stays (10 ms of 10 Mbit/s = 100000)


def _parse(*extra):
    return e.parse_args(['--source', 'test', '--keyframe-seconds', '1', '--quiet', *extra])


def test_parse_defaults_and_values():
    a = _parse()
    assert (a.keyframe_interval, a.vbv_ms, a.keyframe_seconds) == (None, None, 1)
    a = _parse('--keyframe-interval=4', '--vbv-ms=250')
    assert (a.keyframe_interval, a.vbv_ms, a.keyframe_seconds) == (4.0, 250.0, 4.0)
    a = _parse('--keyframe-interval', '0.5', '--vbv-ms', '10')
    assert (a.keyframe_seconds, a.vbv_ms) == (0.5, 10.0)


@pytest.mark.parametrize('arg,word', [('--keyframe-interval=0.4', '--keyframe-interval must be 0.5 to 10'),
                                      ('--keyframe-interval=10.5', '--keyframe-interval must be 0.5 to 10'),
                                      ('--keyframe-interval=nan', '--keyframe-interval must be 0.5 to 10'),
                                      ('--keyframe-interval=x', 'invalid float value'),
                                      ('--vbv-ms=5', '--vbv-ms must be 10 to 1000'),
                                      ('--vbv-ms=1001', '--vbv-ms must be 10 to 1000'),
                                      ('--vbv-ms=inf', '--vbv-ms must be 10 to 1000')])
def test_parse_refuses_out_of_range(arg, word, capsys):
    with pytest.raises(SystemExit):
        _parse(arg)
    assert word in capsys.readouterr().err


def test_the_plan_does_not_overwrite_the_testers_keyframe():
    plan = SimpleNamespace(keyframe_s=1, mbit=30, fps=100)
    a = _parse('--keyframe-interval=4')
    e.apply_plan(a, plan, 100)
    assert a.keyframe_seconds == 4.0
    b = _parse()
    b.keyframe_seconds = 3
    e.apply_plan(b, plan, 100)
    assert b.keyframe_seconds == 1                   # without the option the plan still sets it


def test_tester_line():
    a = SimpleNamespace(keyframe_interval=None, vbv_ms=None, mbit=30)
    assert e.tester_encoder_line(a, 100) is None
    a.keyframe_interval, a.vbv_ms = 4.0, 250.0
    line = e.tester_encoder_line(a, 100, 'h264_qsv')
    assert 'a keyframe every 4 s (every 400 pictures at 100 fps' in line and '--vbv-ms=250' in line
    # u164-vbv V3: the size itself is the encoder buffer line, said at every encoder start
    buf = e.encoder_buffer_line(a.mbit, 100, 'h264_qsv', vbv_ms=a.vbv_ms)
    assert '7500000 bits' in buf and '1 MiB' not in buf                    # 937500 bytes fit
    assert '1 MiB' in e.encoder_buffer_line(a.mbit, 100, 'h264_qsv', vbv_ms=300.0)   # 1125000 bytes are cut


def _run_session(monkeypatch, **extra):
    calls = []

    def command(*a, **k):
        calls.append(dict(k, keyframe_s=a[5]))
        return [sys.executable, '-c', FAKE, str(a[2]), '1.0']

    plan = FakePlan(100, 30)
    monkeypatch.setitem(sys.modules, 'autotune', fake_autotune(plan))
    monkeypatch.setattr(e, 'find_ffmpeg', lambda *a: 'ffmpeg')
    monkeypatch.setattr(e, 'working_pipelines', lambda *a, **k: iter([('ddagrab', 'h264_nvenc')]))
    monkeypatch.setattr(e, 'encoder_command', command)
    rx = Receiver()
    lines = []
    args = SimpleNamespace(source='test', mbit=40, display=0, keyframe_seconds=1, frames=1, fps=0,
                           encoder=None, capture=None, ffmpeg=None, framing='annexb',
                           host='127.0.0.1', port=rx.port, headtrack=False, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None, quiet=True, on_stop=lambda: None, **extra)
    e.run(args, log=lambda s: None)
    time.sleep(0.3)
    rx.stop.set()
    return calls, lines


def test_session_passes_both_options_to_the_encoder_command(monkeypatch):
    calls, lines = _run_session(monkeypatch, keyframe_interval=4.0, vbv_ms=250.0)
    assert calls and calls[0]['vbv_ms'] == 250.0 and calls[0]['keyframe_s'] == 4.0, calls
    assert any(x.startswith('tester options: a keyframe every 4 s') for x in lines), lines


def test_session_without_the_options_keeps_the_plan(monkeypatch):
    calls, lines = _run_session(monkeypatch)
    assert calls and calls[0]['vbv_ms'] == 0 and calls[0]['keyframe_s'] == 1, calls
    assert not any(x.startswith('tester options') for x in lines)


# ---- launcher pass-through (as `--encoder=` is passed today) ------------------------------------------

def test_launcher_passes_both_forms_on():
    out = sl.stream_options(['--keyframe-interval=4', '--vbv-ms', '250', '--encoder=h264_qsv'])
    assert '--keyframe-interval=4' in out and '--vbv-ms=250' in out and '--encoder=h264_qsv' in out
    assert sl.check_argv(['--keyframe-interval=4', '--vbv-ms', '250']) is None


def test_launcher_refuses_twice_and_empty():
    with pytest.raises(SystemExit, match='given twice'):
        sl.stream_options(['--vbv-ms=100', '--vbv-ms=200'])
    with pytest.raises(SystemExit, match='needs a value'):
        sl.stream_options(['--keyframe-interval'])


def test_launcher_refuses_out_of_range_before_anything(monkeypatch):
    said = []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
    argv = ['--keyframe-interval=20']
    with pytest.raises(SystemExit):
        sl.sender_args(argv, sl.stream_options(argv))
    assert said and 'keyframe-interval must be 0.5 to 10 seconds: nothing was started' in said[-1], said
    argv = ['--keyframe-interval=4', '--vbv-ms=250']
    parsed = sl.sender_args(argv, sl.stream_options(argv))
    assert (parsed.keyframe_seconds, parsed.vbv_ms) == (4.0, 250.0)


def test_launcher_not_with_the_bridge():
    assert set(sl.ENCODER_TEST_FLAGS) <= set(sl.NOT_WITH_BRIDGE)
