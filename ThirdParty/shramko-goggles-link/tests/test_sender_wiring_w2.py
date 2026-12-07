"""Lane t2-w-wiring stage W2: requests 5-7 of review-t2/wave-bb-cb-result.md.

5: the plan's `encoder_preset[encoder]` and `vbv_frames` reach the encoder command.
6: when the plan does not step down, `plan.step_up(stats)` is asked in the same tick ("autotune step-up").
7: `RunDirWriter` meta.json has `pid` and `session_id`; frames.csv is readable before close; sent.h264.

Fake autotune, fake ffmpeg and fake receiver as in test_step_down; no real encoder, screen or goggles."""
import json
import os
import sys
import time
from types import SimpleNamespace

import autotune
import eyepiece_pc as e
from test_step_down import FAKE, FakePlan, Receiver, fake_autotune, stream_fps


def _opt(cmd, name):
    return cmd[cmd.index(name) + 1]


# ---- request 5 ------------------------------------------------------------------------------------

def test_nvenc_latency_preset_and_vbv_of_one_frame():
    cmd = e.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 1, encoder='h264_nvenc',
                            encoder_preset=autotune.ENCODER_PRESET['latency']['h264_nvenc'], vbv_frames=1)
    assert _opt(cmd, '-preset') == 'p1' and _opt(cmd, '-tune') == 'ull'
    assert _opt(cmd, '-bufsize') == str(1 * 30_000_000 // 100)


def test_nvenc_quality_preset_and_vbv_of_two_frames_at_50():
    cmd = e.encoder_command('ffmpeg', 'desktop', 50, 50, 0, 1, encoder='h264_nvenc',
                            encoder_preset=autotune.ENCODER_PRESET['quality']['h264_nvenc'], vbv_frames=2)
    assert _opt(cmd, '-preset') == 'p4' and _opt(cmd, '-tune') == 'ull'
    assert _opt(cmd, '-bufsize') == str(2 * 50_000_000 // 50)
    assert _opt(cmd, '-b:v') == '50000000'


def test_qsv_latency_keeps_low_delay_brc_and_defaults_stay():
    cmd = e.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 1, encoder='h264_qsv',
                            encoder_preset='low_delay_brc', vbv_frames=1)
    assert _opt(cmd, '-low_delay_brc') == '1' and _opt(cmd, '-preset') == 'veryfast'
    assert _opt(cmd, '-bufsize') == '300000'
    plain = e.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 1, encoder='h264_nvenc')
    # u164-vbv: the default buffer is 250 ms of the bitrate (was 2 pictures, 600000)
    assert _opt(plain, '-preset') == 'p1' and _opt(plain, '-bufsize') == '7500000'


def test_plan_encoder_numbers():
    plan = SimpleNamespace(encoder_preset={'h264_nvenc': 'p4'}, vbv_frames=1, vbv_frames_set=True)
    assert e.plan_encoder_numbers(plan, 'h264_nvenc') == ('p4', 1)
    assert e.plan_encoder_numbers(plan, 'libx264') == ('', 1)
    plan.vbv_frames_set = False          # u164-vbv: a preset's pictures -> 0, the encoder's 250 ms default
    assert e.plan_encoder_numbers(plan, 'h264_nvenc') == ('p4', 0)
    assert e.plan_encoder_numbers(None, 'h264_nvenc') == ('', 0)


# ---- session harness (requests 5 and 6) -----------------------------------------------------------

def run_session(monkeypatch, plan, pairs, life, fps=0):
    """`life(fps)` -> seconds the fake encoder lives at that fps. Returns total, rx, args, lines, kwargs."""
    calls = []

    def command(*a, **k):
        calls.append(dict(k, fps=a[2]))
        return [sys.executable, '-c', FAKE, str(a[2]), str(life(a[2]))]

    monkeypatch.setitem(sys.modules, 'autotune', fake_autotune(plan))
    monkeypatch.setattr(e, 'find_ffmpeg', lambda *a: 'ffmpeg')
    monkeypatch.setattr(e, 'working_pipelines', lambda *a, **k: iter(pairs))
    monkeypatch.setattr(e, 'encoder_command', command)
    rx = Receiver()
    lines = []
    args = SimpleNamespace(source='test', mbit=40, display=0, keyframe_seconds=1, frames=1, fps=fps,
                           encoder=None, capture=None, ffmpeg=None, framing='annexb',
                           host='127.0.0.1', port=rx.port, headtrack=False, opentrack_port=0,
                           blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                           on_picture=lambda *a: None, quiet=True, on_stop=lambda: None)
    total = e.run(args, log=lambda s: None)
    time.sleep(0.3)
    rx.stop.set()
    return total, rx, args, lines, calls


def test_session_command_takes_the_plans_preset_and_vbv(monkeypatch):
    plan = FakePlan(100, 30)
    plan.encoder_preset, plan.vbv_frames, plan.vbv_frames_set = {'h264_nvenc': 'p1 ull'}, 1, True
    _total, _rx, _args, _lines, calls = run_session(monkeypatch, plan, [('ddagrab', 'h264_nvenc')],
                                                    lambda f: 1.0)
    assert calls and calls[0]['encoder_preset'] == 'p1 ull' and calls[0]['vbv_frames'] == 1, calls


# ---- request 6 ------------------------------------------------------------------------------------

class UpPlan(FakePlan):
    """No step down; step_up returns a 100 fps plan once, `after_up` s after the first ask."""

    def __init__(self, fps, mbit, after_up=None, ups=None):
        super().__init__(fps, mbit)
        self.after_up = after_up
        self.ups = ups if ups is not None else []

    def step_up(self, stats):
        self.ups.append(self.fps)
        if self.after_up is None:
            return None
        self.t0 = self.t0 or time.monotonic()
        if time.monotonic() - self.t0 < self.after_up:
            return None
        return UpPlan(100, 30, None, self.ups)


def test_step_up_restarts_at_100_in_the_same_connection(monkeypatch):
    plan = UpPlan(50, 20, after_up=0.2)
    total, rx, args, lines, calls = run_session(monkeypatch, plan, [('ddagrab', 'h264_nvenc')],
                                                lambda f: 1.5 if f == 100 else 12)
    assert len(rx.conns) == 1, len(rx.conns)
    assert stream_fps(bytes(rx.conns[0])) == [50, 100]
    assert [c['fps'] for c in calls] == [50, 100]
    assert args.mbit == 30 and args.plan.fps == 100
    assert sum('autotune step-up' in ln and '50 fps 20 Mbit/s -> 100 fps 30 Mbit/s' in ln
               for ln in lines) == 1, lines
    assert not total.get('step_downs'), total


def test_step_up_never_above_the_users_fps(monkeypatch):
    plan = UpPlan(50, 20, after_up=0.0)
    total, rx, args, lines, calls = run_session(monkeypatch, plan, [('ddagrab', 'h264_nvenc')],
                                                lambda f: 2.5, fps=50)
    assert plan.ups, 'step_up was never asked'
    assert stream_fps(bytes(rx.conns[0])) == [50]
    assert not any('autotune step-up' in ln for ln in lines), lines


def test_step_up_error_is_logged_and_ignored():
    class Bad:
        def step_up(self, stats):
            raise RuntimeError('boom')
    log = []
    assert e.ask_step_up(Bad(), {}, log.append) is None
    assert log and 'autotune step-up failed' in log[0]
    assert e.ask_step_up(SimpleNamespace(), {}, log.append) is None


# ---- request 7 ------------------------------------------------------------------------------------

def test_run_dir_meta_has_pid_and_session_id(tmp_path, monkeypatch):
    monkeypatch.setenv('GGL_LATPROBE_SESSION', 'abc-123')
    w = e.RunDirWriter(tmp_path, dict(fps=100))
    try:
        meta = json.loads((tmp_path / 'meta.json').read_text(encoding='utf-8'))
    finally:
        w.close()
    assert meta['pid'] == os.getpid() and meta['session_id'] == 'abc-123' and meta['fps'] == 100


def test_run_dir_session_id_null_without_env(tmp_path, monkeypatch):
    monkeypatch.delenv('GGL_LATPROBE_SESSION', raising=False)
    w = e.RunDirWriter(tmp_path, {})
    w.close()
    meta = json.loads((tmp_path / 'meta.json').read_text(encoding='utf-8'))
    assert 'session_id' in meta and meta['session_id'] is None and meta['pid'] == os.getpid()


def test_frames_csv_readable_before_close(tmp_path):
    """Reviewer's version (t2-w r1 m1): no au=, so on the pre-W2 writer it fails on the flush, not a TypeError."""
    w = e.RunDirWriter(tmp_path, {})
    try:
        w.sent(7000, 1234, 31, 1)
        w.frame(dict(pts=7000, t_recv=1, t_shown=2, decode_us=3, convert_us=4, queue_depth=0, dropped=0), 99)
        with open(tmp_path / 'frames.csv', encoding='utf-8') as fh:
            rows = fh.read().splitlines()
        assert len(rows) == 2 and rows[1].startswith('1234,'), rows
    finally:
        w.close()


def test_sent_h264_has_the_aus_as_sent(tmp_path):
    w = e.RunDirWriter(tmp_path, {})
    try:
        au = bytes([0, 0, 0, 1, 9, 16, 0, 0, 0, 1, 0x65]) + b'\x88' * 20
        w.sent(7000, 1234, len(au), 1, au=au)
    finally:
        w.close()
    assert (tmp_path / 'sent.h264').read_bytes() == au
