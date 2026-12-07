"""Lane t3-d stage d1.2: the picture timeline parses run log lines as the sender writes them (contract C1)."""
import json
import re
from pathlib import Path

import pytest

import timeline as tl

DATA = Path(__file__).resolve().parent / 'data' / 'feedback'
ROOT = Path(__file__).resolve().parent.parent


def _run():
    return tl.build((DATA / 'timeline-run.txt').read_text(encoding='utf-8'))


def test_stats_line_of_the_sender_parses():
    """The exact format string of eyepiece_pc.py (stats head + stats_tail) is what the parser reads."""
    src = (ROOT / 'eyepiece-pc' / 'eyepiece_pc.py').read_text(encoding='utf-8')
    assert '"send %5.1f fps avg | %5.1f Mbit/s | keys %d | late-dropped %d | shown %d dropped %d"' in src
    assert '" | send %.1f fps | lat p50 %.1f p95 %.1f ms | shown %.1f fps | paused %s"' in src
    head = ("send %5.1f fps avg | %5.1f Mbit/s | keys %d | late-dropped %d | shown %d dropped %d decode %dus"
            % (7.25, 0.5, 3, 1, 99, 4, 1234))
    line = head + ' | measuring clock (3/20)' + (" | send %.1f fps | lat p50 %.1f p95 %.1f ms | shown %.1f fps | paused %s"
                                                 % (7.0, 3.1, 9.9, 6.5, 'idle')) + ' | health ok'
    st = tl.parse_stats(line)
    assert st['avg_fps'] == 7.2 or st['avg_fps'] == 7.3
    assert (st['shown'], st['dropped'], st['late_dropped'], st['keys'], st['decode_us']) == (99, 4, 1, 3, 1234)
    assert (st['send_fps'], st['shown_fps'], st['paused'], st['health']) == (7.0, 6.5, 'idle', 'ok')


def test_intervals_and_growth():
    t = _run()
    rows = t['intervals']
    assert len(rows) == 7
    assert [r['shown_growth'] for r in rows] == [120, 1124, 0, 0, 600, 0, 1200]
    assert rows[4]['counter_reset'] is True
    assert rows[3]['dropped'] == 2
    assert [r['t_s'] for r in rows[:3]] == [0.0, 30.0, 60.0]       # one logged stats line in ten = 30 s


def test_cut_and_malformed_lines_are_skipped_and_counted():
    assert _run()['skipped'] == 2
    t = tl.build(['send 1 fps avg', None, 42, b'\xff\xfe', 'send  x fps avg | | |', 'x' * 100000 + 'fps avg'])
    # 4 skipped: the cut stats line, None, 42, the bad numbers; the bytes line and the over-long line are
    # no stats line (the long one is cut to LINE_MAX first)
    assert t['intervals'] == [] and t['skipped'] == 4


def test_events_in_order():
    kinds = [(e['i'], e['kind']) for e in _run()['events']]
    assert kinds == [(0, 'picture_confirmed'), (2, 'mark'), (4, 'picture_stopped'), (4, 'retry'),
                     (4, 'picture_back'), (5, 'pause'), (6, 'resume'), (7, 'capture_restart'), (7, 'step')]
    mark = [e for e in _run()['events'] if e['kind'] == 'mark'][0]
    assert mark['text'] == 'user mark 14:03:12'


def test_summary_longest_without_shown_ignores_pause():
    s = _run()['summary']
    assert s['longest_no_shown_s'] == 60.0 and s['longest_no_shown_at_s'] == 60.0
    assert (s['picture_stopped'], s['picture_back'], s['restarts'], s['pauses'], s['marks']) == (1, 1, 1, 1, 1)
    assert s['shown_growth_total'] == 3044


def test_period_for_console_stream():
    t = tl.build((DATA / 'timeline-run.txt').read_text(encoding='utf-8'), period_s=tl.STATS_PERIOD_S)
    assert t['summary']['longest_no_shown_s'] == 6.0 and t['intervals'][1]['t_s'] == 3.0


def test_360_lines_without_the_file_name():
    t = tl.build((DATA / 'timeline-360.txt').read_text(encoding='utf-8'))
    kinds = [e['kind'] for e in t['events']]
    assert kinds.count('web360') == 3                      # the 3 s status lines are not events
    assert [e['text'] for e in t['events'] if e['kind'] == 'player360'] == ['360 player playing',
                                                                            '360 player paused']
    assert 'session360_stopped' in kinds
    assert [r['player360'] for r in t['intervals']] == [None, 'playing', 'paused']
    text = tl.render(t) + json.dumps(t)
    assert 'Anna' not in text and 'Holiday' not in text and '.mp4' not in text


def test_render_is_compact_and_keeps_event_rows():
    lines = ['send  40.0 fps avg |  10.0 Mbit/s | keys 1 | late-dropped 0 | shown %d dropped 0 decode 1us | '
             'send 40.0 fps | lat p50 3.0 p95 4.0 ms | shown 40.0 fps | paused False' % (i * 100) for i in range(1000)]
    lines.insert(500, 'user mark 10:00:00')
    out = tl.render(tl.build(lines), max_rows=40)
    assert out.count('\n') < 60 and 'user mark 10:00:00' in out and '  ...' in out
    assert out.startswith('picture timeline: 1000 stats lines')


@pytest.mark.parametrize('name', sorted(p.name for p in DATA.glob('timeline-*.txt')))
def test_corpus_has_no_user_name_or_serial(name):
    text = (DATA / name).read_text(encoding='utf-8')
    assert not re.search(r'Users[\\/]|serial|Goggles3-[0-9A-Z]{6,}', text, re.I)


def test_timeline_imports_no_sender_or_launcher():
    src = (ROOT / 'eyepiece-pc' / 'timeline.py').read_text(encoding='utf-8')
    imports = re.findall(r'^\s*(?:import|from)\s+(\w+)', src, re.M)
    assert imports == ['re']
    assert 'open(' not in src
