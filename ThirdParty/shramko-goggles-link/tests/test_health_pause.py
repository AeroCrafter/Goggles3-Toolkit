"""Stage 7 health pause and stage 9 stop hook."""
import shutil
import subprocess
import types

import eyepiece_pc
import pytest
from health import UNKNOWN_BANNER, HealthMonitor, drawtext_font, make_pause_frame, pause_frame_command


def scripted(states):
    it = iter(states)
    return lambda: {'state': next(it), 'why': 'temp 70 C'}


def test_pause_and_resume_after_60s_ok():
    logs = []
    m = HealthMonitor(scripted(['ok', 'stop', 'ok', 'ok', 'ok', 'ok', 'ok', 'ok', 'ok', 'ok']), log=logs.append)
    t = 0
    seen = []
    for _ in range(10):
        m.poll(t)
        seen.append((t, m.paused))
        t += 10
    # stop at t=10; ok starts at t=20; 60 s of ok reached at t=80
    assert dict(seen)[0] is False
    assert dict(seen)[10] is True
    assert dict(seen)[70] is True
    assert dict(seen)[80] is False
    assert m.health == 'ok'


def test_stop_again_resets_the_count():
    m = HealthMonitor(scripted(['stop', 'ok', 'ok', 'stop', 'ok', 'ok']), log=lambda s: None)
    for t in (0, 10, 20, 30, 40, 50):
        m.poll(t)
    assert m.paused and m.ok_since == 40


def test_unknown_banner_once_no_pause():
    logs = []
    m = HealthMonitor(scripted(['unknown'] * 4), log=logs.append)
    for t in (0, 10, 20, 30):
        m.poll(t)
    assert not m.paused
    assert m.health == 'unknown'
    assert sum(UNKNOWN_BANNER in line for line in logs) == 1


G3_HEALTH_OUT = ('TZ /sys/class/thermal/thermal_zone*  \n'
                 'TRIP \n'
                 'PS /sys/class/power_supply/*  \n'
                 'Filesystem            1K-blocks  Used Available Use% Mounted on\n'
                 '/dev/block/mmcblk0p15    141024 50016     91008  36% /vendor\n')


def test_goggles3_firmware_says_once_no_heat_and_no_battery_pause():
    """D7: this Goggles 3 firmware has empty /sys/class/thermal and /sys/class/power_supply
    (G8 05-thermal-ls.txt). The user is told once, plainly, that neither pause exists."""
    import deploy_goggles3
    logs = []
    m = HealthMonitor(lambda: deploy_goggles3.parse_health(G3_HEALTH_OUT), log=logs.append)
    for t in (0, 10, 20, 30):
        m.poll(t)
    assert not m.paused and m.health == 'unknown'
    assert len(logs) == 1
    line = logs[0]
    assert 'no heat or battery pause' in line.lower()
    assert line.lower().count('temperature not readable') <= 1     # no doubled wording
    assert 'take breaks' in line.lower()


def test_broken_probe_is_unknown_not_ok():
    def boom():
        raise RuntimeError('adb gone')
    m = HealthMonitor(boom, log=lambda s: None)
    m.poll(0)
    assert m.health == 'unknown' and not m.paused


def test_warn_logs_once():
    logs = []
    m = HealthMonitor(scripted(['warn', 'warn', 'ok', 'warn']), log=logs.append)
    for t in (0, 10, 20, 30):
        m.poll(t)
    assert sum('warning' in line for line in logs) == 2 and not m.paused


@pytest.mark.parametrize('state', ['warn', 'unknown', 'stop', 'ok'])
def test_stats_line_carries_health(state):
    # contract 2: warn -> on_stats field, unknown -> stats health='unknown'; the launcher sees only the line
    m = HealthMonitor(scripted([state]), log=lambda s: None)
    m.poll(0)
    stats = {'send_fps': 30.0, 'paused': m.paused and 'health', 'health': m.health}
    w = {'lat_p50_ms': 20.0, 'lat_p95_ms': 30.0, 'shown_fps': 29.9}
    assert eyepiece_pc.stats_tail(stats, w).endswith(f' | health {state}')


@pytest.mark.parametrize('reason', ['health', 'idle'])
def test_stats_paused_is_bool_and_line_names_reason(reason):
    # contract 4: stats['paused'] is a bool; the reason travels in stats['pause_reason']
    stats = {'send_fps': 30.0, 'paused': True, 'pause_reason': reason}
    w = {'lat_p50_ms': 20.0, 'lat_p95_ms': 30.0, 'shown_fps': 29.9}
    assert f' | paused {reason}' in eyepiece_pc.stats_tail(stats, w)
    src = open(eyepiece_pc.__file__, encoding='utf-8').read()
    assert "stats['paused'] = 'health'" not in src and "stats['pause_reason']" in src


def test_stats_line_without_monitor_has_no_health():
    stats = {'send_fps': 30.0, 'paused': False}
    w = {'lat_p50_ms': 20.0, 'lat_p95_ms': 30.0, 'shown_fps': 29.9}
    assert 'health' not in eyepiece_pc.stats_tail(stats, w)


def test_pause_frame_command_and_fallback():
    cmd = pause_frame_command('ffmpeg')
    assert 'drawtext' in ' '.join(cmd) and '1920x1080' in ' '.join(cmd)
    assert 'drawtext' not in ' '.join(pause_frame_command('ffmpeg', with_text=False))
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        ok = 'drawtext' not in ' '.join(cmd)
        return types.SimpleNamespace(returncode=0 if ok else 1, stdout=b'\x00\x00\x00\x01\x65x' if ok else b'')
    assert make_pause_frame('ffmpeg', run=fake_run) == b'\x00\x00\x00\x01\x65x'
    assert len(calls) == 2


def test_stop_hook_called_once_on_exception(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError('session blew up')
    monkeypatch.setattr(eyepiece_pc, '_run', boom)
    count = []
    args = types.SimpleNamespace(on_stop=lambda: count.append(1))
    with pytest.raises(RuntimeError):
        eyepiece_pc.run(args, log=lambda s: None)
    assert count == [1]


def test_stop_hook_called_once_on_return(monkeypatch):
    monkeypatch.setattr(eyepiece_pc, '_run', lambda a, l: 'done')
    count = []
    args = types.SimpleNamespace(on_stop=lambda: count.append(1))
    assert eyepiece_pc.run(args, log=lambda s: None) == 'done'
    assert count == [1]


def test_drawtext_font_names_a_windows_font_file(tmp_path):
    seg = tmp_path / 'segoeui.ttf'
    seg.write_bytes(b'')
    want = "fontfile='%s':" % str(seg).replace('\\', '/').replace(':', '\\:')
    assert drawtext_font(str(tmp_path)) == want
    assert '\\' not in want.replace('\\:', '')            # only the colons are escaped
    (tmp_path / 'arial.ttf').write_bytes(b'')
    assert drawtext_font(str(tmp_path)).endswith("arial.ttf':")
    assert drawtext_font(str(tmp_path / 'none')) == ''     # no font file: fontconfig as before
    assert drawtext_font(nt=False) == ''                   # not Windows: fontconfig as before


def test_pause_frame_command_uses_the_font_file():
    vf = pause_frame_command('ffmpeg')[pause_frame_command('ffmpeg').index('-vf') + 1]
    assert vf.startswith('drawtext=' + drawtext_font() + "text='Paused\\: goggles")


def test_real_ffmpeg_draws_the_pause_text():
    """The pause picture keeps its text with a real ffmpeg. Without a font file the gyan.dev Windows
    build of FFmpeg 8.1.1 crashes in drawtext (fontconfig without fonts.conf), and only the fallback
    without text was left."""
    ff = shutil.which('ffmpeg')
    if ff is None:
        pytest.skip('no ffmpeg')
    if ' drawtext ' not in subprocess.run([ff, '-hide_banner', '-filters'], capture_output=True, text=True,
                                          timeout=20).stdout:
        pytest.skip('this ffmpeg has no drawtext')
    r = subprocess.run(pause_frame_command(ff, width=320, height=240), capture_output=True, timeout=60)
    assert r.returncode == 0 and r.stdout.startswith(b'\x00\x00\x00\x01'), (r.returncode, r.stderr[-300:])
