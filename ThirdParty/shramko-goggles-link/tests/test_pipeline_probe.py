"""t2-a stage 1: scripts/pipeline_probe.py parses ffmpeg -debug_ts `latency(...)` lines. No devices, no capture."""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, 'tests', 'fixtures', 'debugts', 'pipeline_probe')
_spec = importlib.util.spec_from_file_location('pipeline_probe', os.path.join(ROOT, 'scripts', 'pipeline_probe.py'))
pp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pp)

LAVFI = ['ffmpeg', '-f', 'lavfi', '-i', 'ddagrab=output_idx=0', '-vf', 'hwdownload']
GRAPH = ['ffmpeg', '-filter_complex', 'ddagrab=output_idx=0,hwdownload', '-f', 'null', '-']


def _read(name):
    with open(os.path.join(FIX, name), encoding='utf-8') as f:
        return f.read()


def test_sample_gives_per_stage_p50():
    st = pp.parse_debug_ts(_read('debugts_sample.txt'))
    assert len(st['decode-filter']) >= 100          # the latency(...) lines were not dropped
    p50 = pp.percentile(st['decode-filter'], 50)
    assert 97 <= p50 <= 102, p50
    assert 80 <= pp.percentile(st['demux-decode'], 50) <= 90
    assert pp.percentile(st['decode-filter'], 95) >= p50
    assert pp.missing_stages(st, LAVFI) == []


def test_no_latency_lines_is_no_stage_data():
    st = pp.parse_debug_ts(_read('debugts_no_latency.txt'))
    assert st == {}
    summ = pp.summarize(st)
    assert all(v == pp.NO_DATA for v in summ.values())
    assert 'p95' not in ' '.join(summ.values())
    assert pp.missing_stages(st, LAVFI) == ['demux-decode', 'decode-filter']
    assert pp.missing_stages(st, GRAPH) == ['filter-encode/encode']


def test_exit_code_nonzero_when_expected_stages_absent():
    res = {'stderr': _read('debugts_no_latency.txt'), 'au': 100, 'bytes': 1000, 'cpu_s': 1.0, 'temps': [55.0]}
    short, text, code = pp.report(LAVFI, 10, res)
    assert code == 1 and 'MISSING' in text and 'no stage data' in short
    res['stderr'] = _read('debugts_sample.txt')
    short, text, code = pp.report(LAVFI, 10, res)
    assert code == 0 and 'p50' in short and 'GPU 55..55 C' in short


def test_graph_shape_expects_encode_stage():
    # a source-filter graph prints only `encode` (measured in t2-a stage 2); the lavfi stages are not expected
    assert pp.missing_stages({'encode': [4.5, 9.8]}, GRAPH) == []
    assert pp.missing_stages({'filter': [1.0]}, GRAPH) == ['filter-encode/encode']
    res = {'stderr': '', 'au': 10, 'bytes': 100, 'cpu_s': 1.0, 'temps': []}
    assert 'capture->filter: not measured' in pp.report(GRAPH, 1, res)[1]


def test_run_command_with_fake_ffmpeg(tmp_path):
    fake = tmp_path / 'fake.py'
    fake.write_text(
        'import sys, time\n'
        'for i in range(20):\n'
        '    sys.stderr.write("1 [vost#0:0/x @ 0] muxer <- pts:%d latency(total:50ms, demux-decode: 10ms/20%%, '
        'decode-filter: 20.5ms/40%%)\\n" % i)\n'
        '    sys.stderr.flush()\n'
        '    sys.stdout.buffer.write(b"\\x00\\x00\\x00\\x01\\x09\\xf0\\x00\\x00\\x00\\x01\\x65"); sys.stdout.buffer.flush()\n'
        '    time.sleep(0.02)\n'
        'time.sleep(5)\n', encoding='utf-8')
    cmd = ['ffmpeg-fake', '-i', 'x']
    res = pp.run_command([sys.executable, str(fake)], 1.5, sample_temp=False)
    assert res['au'] == 20
    short, text, code = pp.report(cmd, 1.5, res)
    assert code == 0 and 'decode-filter  p50 20.5' in text
