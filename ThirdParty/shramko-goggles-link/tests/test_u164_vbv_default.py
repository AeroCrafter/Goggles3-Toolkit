"""Lane u164-vbv (lead 34, 06.12): the encoder buffer is 250 ms of the bitrate by default, never over the goggles'
1 MiB rule, the tester's `--vbv-ms` wins inside it, and every encoder start (autotune steps) sizes it again from the
bitrate of that start. No real encoder, screen, adb or goggles."""
import itertools
import json
import sys
import time
from types import SimpleNamespace

import pytest

import autotune
import eyepiece_pc as e
from test_step_down import FAKE, FakePlan, Receiver, fake_autotune

BUFFERED = ('h264_nvenc', 'h264_qsv', 'h264_amf', 'libx264', 'h264_videotoolbox')
WINDOWS = ('h264_nvenc', 'h264_qsv', 'libx264')
MEASURED = WINDOWS           # M2 (review 34): AMF and VideoToolbox keep the 1.6.3 buffer, see test_u164_vbv_fix.py


def _opt(cmd, name):
    return cmd[cmd.index(name) + 1]


def _bufsize(encoder, fps, mbit, **kw):
    return int(_opt(e._encoder_args(encoder, fps, mbit, 1, **kw), '-bufsize'))


# ---- (a) the default -------------------------------------------------------------------------------------

@pytest.mark.parametrize('encoder', MEASURED)
@pytest.mark.parametrize('fps', (50, 100))
def test_default_is_250_ms_of_the_bitrate_at_30_mbit(encoder, fps):
    assert _bufsize(encoder, fps, 30) == 7_500_000           # 250 ms of 30 Mbit/s, whatever the frame rate


@pytest.mark.parametrize('encoder', WINDOWS)
def test_default_reaches_the_ffmpeg_line(encoder):
    cmd = e.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 1, encoder=encoder)
    assert _opt(cmd, '-bufsize') == '7500000'
    assert _opt(cmd, '-maxrate') == _opt(cmd, '-b:v') == '30000000'    # bitrate unchanged


def test_a_presets_pictures_do_not_size_the_buffer_the_users_do():
    preset = SimpleNamespace(encoder_preset={'h264_nvenc': 'p4'}, vbv_frames=2)
    assert e.plan_encoder_numbers(preset, 'h264_nvenc') == ('p4', 0)          # 0 = the 250 ms default
    chosen = SimpleNamespace(encoder_preset={}, vbv_frames=1, vbv_frames_set=True)
    assert e.plan_encoder_numbers(chosen, 'h264_qsv') == ('', 1)
    assert _bufsize('h264_qsv', 100, 30, vbv_frames=1) == 300_000            # the user's 1 picture stays


def test_autotune_plan_marks_only_a_chosen_buffer(tmp_path):
    cache = {'entries': {}}
    assert autotune.plan({}, autotune.Options(), cache=cache, ffmpeg='').vbv_frames_set is False
    assert autotune.plan({}, autotune.Options(preset='latency'), cache=cache, ffmpeg='').vbv_frames_set is False
    assert autotune.plan({}, autotune.Options(vbv_frames=1), cache=cache, ffmpeg='').vbv_frames_set is True
    f = tmp_path / 'settings.json'                  # the window's manual buffer lands in settings.json
    f.write_text(json.dumps({'schema': 1, 'options': {'vbv_frames': 1}}), encoding='utf-8')
    p = autotune.plan({}, autotune.Options(), cache_file=f, ffmpeg='')
    assert (p.vbv_frames, p.vbv_frames_set) == (1, True)


# ---- (b) never over the goggles' rule ----------------------------------------------------------------------

def test_property_no_buffer_over_the_rule():
    mbits = [5, 7.5, 10, 15, 20, 22.5, 25, 30, 35, 40, 45, 50, 55, 60, 70, 80, 90, 100, 110, 120]
    fpss = [30, 33, 50, 60, 72, 90, 100, 120]
    ms_given = [0, 10, 50, 100, 250, 400, 600, 1000]
    pictures = [0, 1, 2, 4, 10]
    largest = 0
    for enc, mbit, fps, ms, pics in itertools.product(BUFFERED, mbits, fpss, ms_given, pictures):
        size = _bufsize(enc, fps, mbit, vbv_frames=pics, vbv_ms=ms) // 8
        assert size <= autotune.MAX_IDR_BYTES, (enc, mbit, fps, ms, pics, size)
        largest = max(largest, size)
    assert largest == e.vbv_cap_bytes()                      # the cut is reached, never passed


def test_the_rule_is_the_goggles_1_mib_with_a_margin():
    assert e.IDR_CAP_BYTES == autotune.MAX_IDR_BYTES == 1 << 20     # one number for the sender and the plan
    assert e.vbv_cap_bytes() == int(autotune.MAX_IDR_BYTES * e.VBV_CAP_SHARE) < autotune.MAX_IDR_BYTES
    assert 7_500_000 // 8 <= e.vbv_cap_bytes()               # the measured 250 ms at 30 Mbit/s fits whole
    at50 = _bufsize('h264_nvenc', 100, 50)
    assert at50 == e.vbv_cap_bytes() * 8 and 140 <= at50 / 50_000 <= 160      # ~151 ms at 50 Mbit/s


# ---- (c) the tester's --vbv-ms wins inside the rule --------------------------------------------------------

@pytest.mark.parametrize('encoder', BUFFERED)
@pytest.mark.parametrize('ms,mbit,bits', [(100, 30, 3_000_000), (250, 30, 7_500_000), (50, 60, 3_000_000),
                                          (300, 20, 6_000_000), (10, 10, 200_000)])
def test_vbv_ms_wins_over_default_and_pictures(encoder, ms, mbit, bits):
    assert _bufsize(encoder, 100, mbit, vbv_ms=ms) == bits
    assert _bufsize(encoder, 100, mbit, vbv_frames=2, vbv_ms=ms) == bits


def test_vbv_ms_over_the_rule_is_cut():
    assert _bufsize('h264_qsv', 100, 30, vbv_ms=1000) == e.vbv_cap_bytes() * 8


def test_buffer_line_says_size_and_source():
    assert e.encoder_buffer_line(30, 100, 'h264_qsv') == \
        'encoder buffer 250 ms = 937500 bytes (7500000 bits) at 30 Mbit/s (default)'
    assert e.encoder_buffer_line(20, 100, 'h264_nvenc', vbv_ms=100).endswith('(--vbv-ms)')
    assert '(2 pictures chosen in the settings)' in e.encoder_buffer_line(30, 100, 'libx264', vbv_frames=2)
    cut = e.encoder_buffer_line(50, 100, 'h264_nvenc')
    assert cut.startswith('encoder buffer 151 ms = 943718 bytes') and '1 MiB' in cut and '(default, cut' in cut
    assert e.encoder_buffer_line(30, 100, 'h264_vaapi') is None


# ---- (d) a step sizes it again -----------------------------------------------------------------------------

def test_autotune_step_sizes_the_buffer_again(monkeypatch):
    real = e.encoder_command
    sizes = []

    def command(*a, **k):
        sizes.append((a[2], a[3], int(_opt(real(*a, **k), '-bufsize'))))
        return [sys.executable, '-c', FAKE, str(a[2]), '1.5' if a[2] == 50 else '12']

    plan = FakePlan(100, 30, after_s=2.0)           # steps to 50 fps 20 Mbit/s after 2 s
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
                           on_picture=lambda *a: None, quiet=True, on_stop=lambda: None)
    e.run(args, log=lambda s: None)
    time.sleep(0.3)
    rx.stop.set()
    assert sizes[:2] == [(100, 30, 7_500_000), (50, 20, 5_000_000)], sizes      # FakePlan's 1 picture ignored
    said = [x for x in lines if x.startswith('encoder buffer')]
    assert said[:2] == ['encoder buffer 250 ms = 937500 bytes (7500000 bits) at 30 Mbit/s (default)',
                        'encoder buffer 250 ms = 625000 bytes (5000000 bits) at 20 Mbit/s (default)'], lines
