"""latprobe analysis on a committed small run dir (first 200 AUs of the recon fake run 20261201-133813,
fake receiver clock offset +123 456 789 us, fixed 3 ms receive->push, 2.5 ms decode).

Expected numbers come from the prototype's own analysis of the same files (U:/Temp/goggles-video/
recon-1201/L4b/latprobe.py): A p50 359.62, p95 459.96, p99 497.71 ms.
"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'latprobe'))

from analyze import analyze_run, summary_line  # noqa: E402
from marker import counter_bits, read_counter  # noqa: E402

FIXTURE = os.path.join(ROOT, 'tests', 'fixtures', 'latprobe', 'run-small')


def run(tmp_path):
    d = tmp_path / 'run'
    shutil.copytree(FIXTURE, d)
    return analyze_run(d)


def test_segment_a_percentiles(tmp_path):
    res, text = run(tmp_path)
    a = res['A']
    assert a['n'] == 199
    assert abs(a['p50'] - 359.62) <= 0.1
    assert abs(a['p95'] - 459.96) <= 0.1
    assert abs(a['p99'] - 497.71) <= 0.1
    assert (tmp_path / 'run' / 'summary.txt').read_text(encoding='utf-8') == text


def test_goggles_segments_use_the_clock_fit(tmp_path):
    res, _ = run(tmp_path)
    assert abs(res['C']['p50'] - 3.0) <= 0.1 and abs(res['C']['p95'] - 3.0) <= 0.1
    assert abs(res['B']['p50'] - 0.40) <= 0.1 and abs(res['B']['p95'] - 0.80) <= 0.1
    assert abs(res['TOTAL']['p50'] - 363.14) <= 0.1
    assert res['fit'].n_used == 5


def test_summary_line_and_repeats(tmp_path):
    res, _ = run(tmp_path)
    line = summary_line(res)
    assert line.startswith('A p50/p95/p99 359.6/460.0/497.7 ms, send fps ')
    assert 'repeats 91,' in line     # 91 repeated captures in the prototype's histogram
    assert res['skips'] > 0


def test_marker_counter_roundtrip():
    for k in (1, 5, 4095, 4096, 4097):
        lum = [255, 0] + [255 if b else 0 for b in counter_bits(k)]
        assert read_counter(lum)[0] == k % 4096
    assert read_counter([100, 90] + [0] * 12)[0] == -1       # references too close: unreadable
