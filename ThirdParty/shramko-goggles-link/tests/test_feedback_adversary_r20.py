"""Adversary tests, review 20 round 1, lane t3-d-feedback stage d1 at 9542c29.

Each test FAILS on 9542c29 because of the path in its docstring and passes once that path is closed.
Fakes only: no launcher start, no adb, no network (the transport is a fake `feedback._post`).
Copied from C:/dev/ggl-wt/review-20/test_t3d_d1_adversary_r1.py (lead 20); ROOT is this worktree unless T3D_ROOT is set.
"""
import builtins
import io
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("T3D_ROOT", Path(__file__).resolve().parents[1]))
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import feedback  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402

STATS = ('send  40.1 fps avg |   3.9 Mbit/s | keys 2 | late-dropped 0 | shown %d dropped 0 decode 4525us | '
         'send 40.1 fps | lat p50 3.2 p95 230.4 ms | shown 40.0 fps | paused False | health unknown')


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    log = tmp_path / 'ShramkoGogglesLink' / 'logs' / 'run-20261204-130000.log'
    log.parent.mkdir(parents=True)
    log.write_text('Shramko Goggles Link 1.5.0\nReceiver is running. Starting the picture...\n'
                   + STATS % 120 + '\n', encoding='utf-8')
    fh = open(log, 'a', encoding='utf-8')
    out = []

    def say(text='', mark=True):           # as the real Tee: what say prints is in the run log
        out.append(text)
        fh.write(str(text) + '\n')
        fh.flush()
    monkeypatch.setattr(sl, 'FB', {'phase': 'setup', 'state': None, 'prev': None, 'keys': None, 'sampler': None,
                                   'samples': [], 'report': None, 'play360': False})
    monkeypatch.setitem(sl.LOG, 'path', log)
    monkeypatch.setitem(sl.LOG, 'fh', fh)
    monkeypatch.setitem(sl.LOG, 'console', io.StringIO())
    monkeypatch.setattr(sl, 'say', say)
    monkeypatch.setattr(sl, '_open_file', lambda p: None)
    monkeypatch.setattr(sl, '_stop_bundled_adb', lambda: None)
    monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py'])
    rs = feedback.RunState()
    rs.running(log)
    sl.FB['state'] = rs
    yield log, out, fh
    fh.close()


def test_own_unclean_line_is_not_receiver_trouble(env):
    """R20-D1 (major). feedback_start says UNCLEAN_LINE['unclean'] ('The last run did not end cleanly.') through say(),
    and say() is Tee'd into THIS run's log (start_log: sys.stdout = Tee(sys.stdout, fh)). trouble_reasons() then
    matches 'did not end' in that line and reports 'the receiver did not end' for a clean run: a false statement
    about the goggles' state in the (b) offer, run.state `trouble`, and 'The last run had trouble.' next start."""
    log, out, fh = env
    sl.say(sl.UNCLEAN_LINE['unclean'] + sl.UNCLEAN_TAIL)     # what feedback_start prints after an unclean run
    fh.write(STATS % 1320 + '\n')
    fh.flush()
    assert sl.trouble_reasons(log) == []


def test_415_is_final_like_400_and_413(tmp_path, monkeypatch):
    """R20-N1 (major, site contract). send_bytes() treats only 400 and 413 as final; 415 falls to 'queued', so the
    same refused bytes are re-posted by queue_flush at every start for 14 days."""
    monkeypatch.setattr(feedback, '_post', lambda *a, **k: (415, b'{"error": "unsupported"}'))
    res = feedback.send_bytes(b'{"page": "goggles-app"}', release='1.5.0', url='http://127.0.0.1:9/api/app-report',
                              base=tmp_path)
    assert res.status == 'refused'
    assert not list(feedback.queue_dir(tmp_path).glob('q-*.json')) if feedback.queue_dir(tmp_path).exists() else True


def test_second_ctrl_c_after_the_stop_does_not_escape_run(env, monkeypatch):
    """R20-S1 (minor). After main() returned, run() now parses the whole log (trouble_reasons -> read_log_lines,
    timeline.build). It catches Exception only: a second Ctrl+C there escapes run() with a traceback, feedback_end
    never runs, run.state stays `running`, and the next start says 'did not end cleanly' (and by R20-D1 the run
    after that reports 'the receiver did not end'). The goggles were already stopped (stop_once ran in main)."""
    log, out, fh = env
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: False)

    def main():
        raise KeyboardInterrupt                       # the first Ctrl+C: the stream stopped

    def second_ctrl_c(path):
        raise KeyboardInterrupt                       # the impatient second Ctrl+C while the log is parsed
    monkeypatch.setattr(sl, 'main', main)
    monkeypatch.setattr(feedback, 'read_log_lines', second_ctrl_c)
    try:
        code = sl.run()
    except KeyboardInterrupt:
        pytest.fail('KeyboardInterrupt escaped run() after the stop; run.state=%r' % (feedback.RunState().read(),))
    assert code == 0
    assert feedback.RunState().read()[0] != 'running'


def test_failed_preview_does_not_close_the_window_at_once(env, monkeypatch):
    """R20-R2 (minor). Error exit in an own console with the offer: R -> write_preview -> _atomic_write raises
    OSError (disk full). report_offer logs it and returns; run() skips its 'Press Enter to close' because `offer`
    is True, so the window closes at once and the Problem line and the log path vanish."""
    log, out, fh = env
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: True)
    monkeypatch.setattr(sl, '_owns_console', lambda: True)
    keys, waits = ['r', '\r'], []

    def key():
        waits.append('key')
        return keys.pop(0) if keys else '\r'
    monkeypatch.setattr(sl, '_offer_key', key)
    monkeypatch.setattr(builtins, 'input', lambda *a: waits.append('input') or '')

    def main():
        raise sl.Fatal('the setup failed')

    def disk_full(path, data):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(sl, 'main', main)
    monkeypatch.setattr(feedback, '_atomic_write', disk_full)
    assert sl.run() == 1
    assert len(waits) >= 2, 'after the failed preview nothing waited for the person: %r' % waits
