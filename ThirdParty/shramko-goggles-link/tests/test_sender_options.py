"""t2-a stage 7b: the contract 9 options (--preset, --monitor, --list-monitors, --tune-full, --tuning-json)
and the contract 14 options (--latprobe, --latprobe-dir) of the sender.

Parsing is checked here with parse_args and never by starting the program. The probe run uses a fake
ffmpeg and a fake goggles (clock offset, PONG, EP_FRAME) from test_latency_stats; `run` is the product's.
"""
import csv
import sys
import time
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
import eyepiece_pc as e  # noqa: E402
from test_latency_stats import FAKE_FFMPEG, Goggles, flv_header, picture  # noqa: E402


def fake_autotune(seen):
    mod = types.ModuleType('autotune')

    def options(**k):
        seen.append(k)
        return SimpleNamespace(**k)
    mod.Options = options
    mod.analyse = lambda: {'monitors': [{'name': 'DISPLAY1'}]}
    mod.plan = lambda analysis, opts, **kw: SimpleNamespace(pipelines=[], fps=None, mbit=None, keyframe_s=None,
                                                      messages=['m1'])
    return mod


def test_defaults_are_off():
    a = e.parse_args([])
    assert a.preset is None and a.monitor is None and not a.list_monitors and not a.tune_full
    assert not a.tuning_json and a.latprobe == 0 and a.latprobe_dir is None


def test_contract_9_options_parse_and_reach_autotune_options(monkeypatch):
    a = e.parse_args(['--preset', 'quality', '--monitor', '1', '--tune-full'])
    assert (a.preset, a.monitor, a.tune_full) == ('quality', '1', True)
    seen = []
    monkeypatch.setitem(sys.modules, 'autotune', fake_autotune(seen))
    e.load_plan(a, lambda s: None)
    assert seen[0]['preset'] == 'quality' and seen[0]['monitor'] == '1' and seen[0]['tune_full'] is True, seen
    with pytest.raises(SystemExit):
        e.parse_args(['--preset', 'turbo'])
    assert e.parse_args(['--monitor', 'DISPLAY2']).monitor == 'DISPLAY2'


def test_list_monitors_and_tuning_json_without_autotune_exit_2(monkeypatch):
    monkeypatch.setitem(sys.modules, 'autotune', None)          # import fails
    for flag in ('--list-monitors', '--tuning-json'):
        out = []
        assert e.tuning_report(e.parse_args([flag]), out.append) == 2
        assert out == ['autotune not available']
    assert e.tuning_report(e.parse_args([]), print) is None
    monkeypatch.setitem(sys.modules, 'autotune', types.ModuleType('autotune'))   # no analyse/plan
    out = []
    assert e.tuning_report(e.parse_args(['--tuning-json']), out.append) == 2


def test_list_monitors_and_tuning_json_with_autotune(monkeypatch):
    seen = []
    monkeypatch.setitem(sys.modules, 'autotune', fake_autotune(seen))
    out = []
    assert e.tuning_report(e.parse_args(['--list-monitors']), out.append) == 0
    assert 'DISPLAY1' in out[0]
    out = []
    assert e.tuning_report(e.parse_args(['--tuning-json', '--preset', 'fps']), out.append) == 0
    import json
    doc = json.loads(out[0])
    assert set(doc) == {'analysis', 'options', 'plan', 'messages'} and doc['messages'] == ['m1']
    assert doc['options']['preset'] == 'fps'


def test_latprobe_options_go_together():
    a = e.parse_args(['--latprobe', '2.5', '--latprobe-dir', 'somewhere'])
    assert a.latprobe == 2.5 and a.latprobe_dir == 'somewhere'
    for argv in (['--latprobe', '2'], ['--latprobe-dir', 'x']):
        with pytest.raises(SystemExit):
            e.parse_args(argv)


def test_latprobe_run_ends_after_the_seconds_and_fills_the_run_dir(monkeypatch, tmp_path):
    pics = [picture(10 * k, k % 100 == 0) for k in range(900)]      # 9 s of pictures; the probe must cut at 2 s
    head = flv_header()
    src = tmp_path / 'out.flv'
    src.write_bytes(head + b''.join(pics))
    script = tmp_path / 'fake_ffmpeg.py'
    script.write_text(FAKE_FFMPEG)
    monkeypatch.setattr(e, 'find_ffmpeg', lambda *a: 'ffmpeg')
    monkeypatch.setattr(e, 'working_pipelines', lambda *a, **k: iter([('ddagrab', 'h264_qsv')]))
    monkeypatch.setattr(e, 'encoder_command', lambda *a, **k: [sys.executable, str(script), str(src),
                                                                 str(len(head)), str(len(pics[0]))])
    monkeypatch.setattr(e, 'FRESH_PERIODS', 1000)
    monkeypatch.setattr(e, 'PING_S', 0.1, raising=False)
    rx = Goggles()
    run_dir = tmp_path / 'run'
    stops, lines = [], []
    args = e.parse_args(['--source', 'test', '--port', str(rx.port), '--opentrack-port', '0', '--quiet',
                         '--idle-minutes', '0', '--blind-seconds', '1000000',
                         '--latprobe', '2', '--latprobe-dir', str(run_dir)])
    args.on_stats = lines.append
    args.on_stop = lambda: stops.append(1)
    t0 = time.monotonic()
    total = e.run(args, log=lambda s: None)
    took = time.monotonic() - t0
    assert 1.8 <= took < 6, took
    assert stops == [1]
    assert total['sessions'] == 1 and total['sent'] > 100, total

    def rows(name):
        with open(run_dir / (name + '.csv'), newline='') as fh:
            return list(csv.reader(fh))[1:]
    sends, pongs, frames = rows('sends'), rows('pongs'), rows('frames')
    assert len(sends) == total['sent'] and len(sends) > 100
    assert len(pongs) >= 5 and len(frames) > 50, (len(pongs), len(frames))
    assert (run_dir / 'meta.json').exists()
    # the run dir goes through latprobe's own loader and analyzer (review a3-r1 finding 1)
    res = analyze_run_dir(run_dir)
    assert res['reported'] > 50, res['reported']
    assert res['B']['n'] > 50 and -5 < res['B']['p50'] < 100, res['B']


def test_monitor_option_is_the_captured_ddagrab_output(monkeypatch, tmp_path):
    """--monitor 2 -> the ffmpeg command of the session grabs ddagrab output_idx=2 (review a3-r1 finding 3)."""
    pics = [picture(10 * k, k % 100 == 0) for k in range(300)]
    head = flv_header()
    src = tmp_path / 'out.flv'
    src.write_bytes(head + b''.join(pics))
    script = tmp_path / 'fake_ffmpeg.py'
    script.write_text(FAKE_FFMPEG)
    real = e.encoder_command
    cmds = []

    def wrapped(*a, **k):
        cmds.append(real(*a, **k))
        return [sys.executable, str(script), str(src), str(len(head)), str(len(pics[0]))]
    monkeypatch.setitem(sys.modules, 'autotune', None)                # no plan: --monitor alone decides
    monkeypatch.setattr(e, 'find_ffmpeg', lambda *a: 'ffmpeg')
    monkeypatch.setattr(e, 'working_pipelines', lambda *a, **k: iter([('ddagrab', 'h264_qsv')]))
    monkeypatch.setattr(e, 'encoder_command', wrapped)
    monkeypatch.setattr(e, 'FRESH_PERIODS', 1000)
    rx = Goggles()
    args = e.parse_args(['--port', str(rx.port), '--opentrack-port', '0', '--quiet', '--idle-minutes', '0',
                         '--blind-seconds', '1000000', '--monitor', '2',
                         '--latprobe', '1', '--latprobe-dir', str(tmp_path / 'run')])
    args.on_stats = lambda s: None
    e.run(args, log=lambda s: None)
    grabs = [a for c in cmds for a in c if 'ddagrab=' in a]
    assert grabs and all('output_idx=2:' in g for g in grabs), grabs


def test_monitor_name_and_plan_monitor_resolve_or_say_so():
    mons = lambda: {'monitors': [{'name': '\\\\.\\DISPLAY1', 'index': 0, 'output_index': 0},  # noqa: E731
                                 {'name': '\\\\.\\DISPLAY3', 'index': 1, 'output_index': 1}]}
    logs = []
    a = SimpleNamespace(monitor='display3', display=0)
    assert e.resolve_monitor(a, logs.append, analyse=mons) == 1 and logs == []
    a = SimpleNamespace(monitor='HDMI-9', display=0)
    with pytest.raises(SystemExit) as ex:            # lane t2-w request 1: unknown name = list + exit 2
        e.resolve_monitor(a, logs.append, analyse=mons)
    assert ex.value.code == 2 and 'HDMI-9' in logs[0] and 'DISPLAY3' in logs[0], logs

    def broken():
        raise RuntimeError('no autotune')
    logs.clear()
    assert e.resolve_monitor(SimpleNamespace(monitor='X', display=1), logs.append, analyse=broken) == 1
    assert len(logs) == 1 and 'not found' in logs[0], logs
    # no --monitor: the plan pipeline that runs gives the screen
    plan = SimpleNamespace(pipelines=[SimpleNamespace(capture='ddagrab', encoder='h264_nvenc', monitor=2),
                                      SimpleNamespace(capture='ddagrab', encoder='h264_qsv', monitor=1)])
    a = SimpleNamespace(monitor=None, display=0, plan=plan)
    assert e.plan_display(a, 'ddagrab', 'h264_qsv') == 1 and e.plan_display(a, 'gdigrab', 'libx264') == 0
    a.monitor = '0'
    a.display = e.resolve_monitor(a, analyse=mons)
    assert e.plan_display(a, 'ddagrab', 'h264_qsv') == 0


def analyze_run_dir(run_dir):
    sys.path.insert(0, str(ROOT / 'tools' / 'latprobe'))
    import analyze
    return analyze.analyze_data([], analyze.load(run_dir, 'sends.csv'), [], analyze.load(run_dir, 'frames.csv'),
                                analyze.load(run_dir, 'pongs.csv'))


def test_run_dir_has_latprobe_column_meanings(tmp_path):
    """sends.pts = send time, frames keyed by it with t_pc_arrival; B = send -> goggles receive."""
    off = 7_000_000_000
    w = e.RunDirWriter(tmp_path, {})
    for k in range(40):
        t = 1_000_000 + k * 50_000
        w.pong(t, t + 1000 + off, t + 2000)                       # 2 ms round trip, symmetric
    for k in range(50):
        t_send = 5_000_000 + k * 10_000
        wire_pts = t_send - 40_000                                # captured 40 ms before the send
        w.sent(wire_pts, t_send, 900, k == 0)
        w.frame(dict(pts=wire_pts, t_recv=t_send + 5_000 + off, t_shown=t_send + 17_000 + off, decode_us=900,
                     convert_us=100, queue_depth=1, dropped=0), t_send + 18_000)
    w.frame(dict(pts=123, t_recv=0, t_shown=0, decode_us=0, convert_us=0, queue_depth=0, dropped=0), 1)
    w.close()
    with open(tmp_path / 'sends.csv', newline='') as fh:
        head, first = list(csv.reader(fh))[:2]
    assert head == ['i', 'pts', 't_read', 'bytes', 'key'] and first[1:3] == ['5000000', '4960000'], first
    with open(tmp_path / 'frames.csv', newline='') as fh:
        rows = list(csv.reader(fh))
    assert rows[0][-1] == 't_pc_arrival' and len(rows[0]) == 8 and len(rows) == 51, rows[:2]
    res = analyze_run_dir(tmp_path)
    assert res['reported'] == 50
    assert abs(res['B']['p50'] - 5.0) < 1.5, res['B']             # 45 if the capture time stood in for the send
