"""feedback: bundle groups and defaults (lead decision 4, ADV-19 B2), signature, preview files (ADV-19 M6), RunState,
import without side effects. Corpus: tests/data/feedback (synthetic user names)."""
import gzip
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import feedback as fb

DATA = Path(__file__).parent / 'data' / 'feedback'
ROOT = Path(__file__).resolve().parent.parent


def ctx():
    return fb.Ctx(users=('Pylvon', 'vorna'), hosts=('SYNTH-PC01',), salt=b's' * 16)


def bundle(name='issue87-run.txt', trigger='error', **kw):
    return fb.collect(DATA / name, trigger, release='1.5.0', argv=['--fps=60'], exit_class='error', ctx=ctx(), **kw)


def test_collect_error_log():
    b = bundle()
    assert b.problem.startswith('Setting up the receiver in the goggles failed: push ~\\AppData\\Local\\Temp\\_MEI')
    assert b.groups[3]['goggles']['firmware'] == '01.00.1600'
    assert len(b.signature) == 16 and int(b.signature, 16) >= 0
    assert b.signature == fb.signature('error', b.problem)            # the site can recompute it
    assert fb.default_message(b).startswith('error exit: Setting up the receiver')
    assert any('MI_04' in ln for ln in b.groups[2]['usb'])
    assert b.groups[1]['run'] == {'version': '1.5.0', 'build': '', 'argv': ['--fps=60'], 'exit': 'error'}
    text = json.dumps(b.groups, ensure_ascii=False)
    assert 'vorna' not in text.lower() and 'Users\\' not in text


def test_same_failure_same_signature_across_people():
    assert bundle('issue85-run.txt').signature == bundle('issue87-run.txt').signature
    assert bundle('issue85-run.txt', trigger='user').signature != bundle('issue85-run.txt').signature


def test_collect_never_raises_on_missing_log_or_bad_facts():
    b = fb.collect(DATA / 'absent.txt', 'nonsense', release='1.5.0', facts={'x': object(), 'ram_gb': 16},
                   timeline=[{'t': 1, 'fps': 99.0, 'obj': object()}, object()], foreground=[None], ctx=ctx())
    assert b.trigger == 'user' and b.groups[1]['runLog'] == [] and b.groups[2]['pc']['ram_gb'] == 16
    assert b.groups[4]['foreground'][0]['exe'] == '<other>'


def test_defaults_follow_lead_decision_4(tmp_path):
    b = bundle(trigger='trouble', foreground=[{'t': '14:01:07', 'exe': r'C:\Games\Liftoff\Liftoff.exe',
                                               'fullscreen': True}])
    r = fb.Report(b, base=tmp_path)
    assert r.ticked == {1, 2, 3} == set(fb.DEFAULT_TICKED)
    body = r.body()
    assert 'foreground' not in body['diagnostics'] and body['note'] == '' and body['contact'] == ''
    assert b'Liftoff.exe' not in r.render()                          # the sampled name is in no pre-ticked group
    assert 'Liftoff.exe' in ' '.join(r.console_lines())             # shown with its value, unticked
    assert any(ln.startswith(' [ ] 4') for ln in r.console_lines())
    r.toggle(4)
    assert r.body()['diagnostics']['foreground'] == [{'t': '14:01:07', 'exe': 'Liftoff.exe', 'fullscreen': True}]


def test_note_and_email_only_in_group_5(tmp_path):
    r = fb.Report(bundle(), base=tmp_path)
    r.set_note('It froze when Liftoff started', 'pilot@example.com')
    assert 5 in r.ticked and r.body()['contact'] == 'pilot@example.com'
    assert r.body()['message'] == 'It froze when Liftoff started'
    r.toggle(5)
    assert b'pilot@example.com' not in r.render() and b'It froze' not in r.render()


def test_toggle_opens_new_file(tmp_path):
    r = fb.Report(bundle(), base=tmp_path)
    p1 = r.write_preview()
    first = p1.read_bytes()
    r.toggle(2)
    p2 = r.write_preview()
    assert p1 != p2 and p1.read_bytes() == first and p2.read_bytes() != first
    assert p2.parent == tmp_path / 'reports' and p2.name.endswith('-2.txt')
    body = json.loads(p2.read_bytes())
    assert body['groups'] == [1, 3] and 'pc' not in body['diagnostics']
    for k in ('trigger', 'signature', 'release', 'message', 'groups', 'diagnostics', 'page'):
        assert k in body                                              # every field of the body is in the file


def test_fit_keeps_wire_and_inflated_limits():
    body = {'page': fb.PAGE, 'diagnostics': {'runLog': [os.urandom(450).hex() for _ in range(30000)]}}
    data = fb.fit(body)
    assert len(data) <= fb.BODY_MAX and len(gzip.compress(data, 6)) <= fb.WIRE_MAX
    assert 'lines left out of the report' in data.decode()


def test_cleanup_previews(tmp_path):
    d = tmp_path / 'reports'
    d.mkdir()
    old, new = d / 'report-1-1.txt', d / 'report-2-1.txt'
    old.write_text('x')
    new.write_text('y')
    os.utime(old, (time.time() - 15 * 86400,) * 2)
    assert fb.cleanup_previews(tmp_path) == 1 and not old.exists() and new.exists()


def test_run_state(tmp_path):
    log = tmp_path / 'run-1.log'
    log.write_text('x')
    s = fb.RunState(tmp_path)
    assert s.previous() is None
    s.running(log)
    assert s.read() == ('running', str(log)) and s.previous() == ('unclean', str(log))
    s.mark_offered(log)
    assert s.previous() is None                                       # once per log
    s.trouble(log)
    assert s.previous() is None
    log2 = tmp_path / 'run-2.log'
    log2.write_text('y')
    s.trouble(log2)
    assert s.previous() == ('trouble', str(log2))
    s.clean()
    assert s.read() == ('clean', None) and s.previous() is None
    (tmp_path / 'run.state').write_text('garbage here')
    assert s.read() == (None, None) and s.previous() is None
    s.running(tmp_path / 'gone.log')
    assert s.previous() is None
    assert not [p for p in tmp_path.iterdir() if p.name.endswith('.tmp')]


def test_import_has_no_side_effects():
    code = ('import sys, threading; sys.path.insert(0, %r); n = threading.active_count(); import feedback; '
            'print(threading.active_count() == n, "shramko_goggles_link" in sys.modules, "msvcrt" in sys.modules)'
            % str(ROOT / 'orchestrator'))
    out = subprocess.run([sys.executable, '-X', 'utf8', '-c', code], capture_output=True, text=True,
                         stdin=subprocess.DEVNULL, timeout=60).stdout.split()
    assert out == ['True', 'False', 'False']
