"""Fixes of review 20 round 1 (lane t3-d, stage d1): R20-D1, R20-S1, R20-R2, R20-R4, R20-R5.

Fakes only: no launcher start, no adb, no network.
"""
import io
import sys
import types

import pytest

import feedback
import shramko_goggles_link as sl

STATS = ('send  40.1 fps avg |   3.9 Mbit/s | keys 2 | late-dropped 0 | shown %d dropped 0 decode 4525us | '
         'send 40.1 fps | lat p50 3.2 p95 230.4 ms | shown 40.0 fps | paused False | health unknown')
DEPLOY = types.SimpleNamespace(BRIDGE_LEFT='The receiver on the goggles did not end: switch them off and on.',
                               BUTTONS_HELD='The receiver on the goggles did not end, so the buttons stay held.')


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    log = tmp_path / 'ShramkoGogglesLink' / 'logs' / 'run-20261204-140000.log'
    log.parent.mkdir(parents=True)
    log.write_text('Shramko Goggles Link 1.5.0\nReceiver is running. Starting the picture...\n'
                   + STATS % 120 + '\n', encoding='utf-8')
    fh = open(log, 'a', encoding='utf-8')
    out = []

    def say(text='', mark=True):
        out.append(text)
        fh.write(str(text) + '\n')
        fh.flush()
    monkeypatch.setattr(sl, 'FB', {'phase': 'setup', 'state': None, 'prev': None, 'keys': None, 'sampler': None,
                                   'samples': [], 'report': None, 'play360': False, 'receiver_left': False})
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


# ---------------------------------------------------------------- R20-D1

def test_receiver_reason_only_from_this_runs_stop_verdict(env):
    """The exact stop verdict through stop_warn is the only source of 'the receiver did not end'."""
    log, out, fh = env
    assert sl.trouble_reasons(log) == []
    sl.stop_warn(DEPLOY, 'Restoring SELinux failed: RECOVERY ...')           # another warning: not the verdict
    assert sl.trouble_reasons(log) == []
    sl.stop_warn(DEPLOY, DEPLOY.BRIDGE_LEFT)
    assert out[-1] == DEPLOY.BRIDGE_LEFT                                      # still shown to the person
    assert sl.trouble_reasons(log) == ['the receiver did not end']


@pytest.mark.parametrize('line', [
    'The receiver on the goggles did not end: switch the goggles off and on to end it.',   # quoted earlier log
    'An earlier receiver in the goggles did not end, so this run stopped before /vendor was opened',
    'Log: C:\\Users\\x\\did not end\\autotune step-down failed\\run.log',                  # a path
    'Update: 1.5.1 fixes "the receiver did not end" and "autotune step-down failed" lines',  # an update notice
    'Window: The connection to the goggles ended - Notepad',                                # a title
])
def test_no_goggles_claim_from_a_text_match(env, line):
    log, out, fh = env
    sl.say(line)
    fh.write(STATS % 900 + '\n')
    fh.flush()
    assert sl.trouble_reasons(log) == []


def test_step_down_failed_still_found_as_a_sender_line(env):
    log, out, fh = env
    fh.write('autotune step-down failed (OSError: x); keeping the current numbers\n')
    fh.flush()
    assert sl.trouble_reasons(log) == ['a step-down failed']


def test_bundle_events_do_not_carry_the_unclean_notice(env):
    """The report message must not quote 'The last run did not end cleanly' as an event of this run."""
    log, out, fh = env
    sl.say(sl.UNCLEAN_LINE['unclean'] + sl.UNCLEAN_TAIL)
    b = feedback.collect(log, 'trouble', release='1.5.0')
    assert not any('did not end' in ev for ev in b.groups[1]['events'])
    assert 'did not end' not in feedback.default_message(b)
    fh.write(DEPLOY.BRIDGE_LEFT + '\n')
    fh.flush()
    b = feedback.collect(log, 'trouble', release='1.5.0')
    assert any('did not end' in ev for ev in b.groups[1]['events'])


# ---------------------------------------------------------------- R20-S1, R20-R2

def _ctrl_c(*a, **k):
    raise KeyboardInterrupt


@pytest.mark.parametrize('where', ['adb', 'offer_line', 'parse'])
def test_second_ctrl_c_anywhere_after_the_stop(env, monkeypatch, where):
    """The stop said the receiver did not end; a second Ctrl+C at any later step: no traceback, state `trouble`."""
    log, out, fh = env
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: True)
    monkeypatch.setattr(sl, '_owns_console', lambda: False)
    monkeypatch.setattr(sl, '_offer_key', lambda: '\r')

    def main():
        sl.stop_warn(DEPLOY, DEPLOY.BUTTONS_HELD)
        raise KeyboardInterrupt
    monkeypatch.setattr(sl, 'main', main)
    if where == 'adb':
        monkeypatch.setattr(sl, '_stop_bundled_adb', _ctrl_c)
    elif where == 'parse':
        monkeypatch.setattr(feedback, 'read_log_lines', _ctrl_c)
    else:
        real = sl.say
        monkeypatch.setattr(sl, 'say', lambda t='', mark=True: _ctrl_c() if 'trouble' in str(t) else real(t))
    assert sl.run() == 0
    assert feedback.RunState().read()[0] == 'trouble'


def test_clean_exit_does_not_wait(env, monkeypatch):
    """A clean stop: state `clean`, no key or input is waited for (the clean exit is not made blockable)."""
    log, out, fh = env
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: True)
    monkeypatch.setattr(sl, '_owns_console', lambda: True)
    monkeypatch.setattr(sl, '_offer_key', lambda: pytest.fail('waited for a key on a clean exit'))
    monkeypatch.setattr('builtins.input', lambda *a: pytest.fail('waited for Enter on a clean exit'))
    monkeypatch.setattr(sl, 'main', lambda: None)
    assert sl.run() == 0
    assert feedback.RunState().read()[0] == 'clean'


def test_failed_report_build_still_waits_for_a_key(env, monkeypatch):
    """R20-R2: any failure inside the offer (not only the preview write) leaves the window waiting."""
    log, out, fh = env
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: True)
    monkeypatch.setattr(sl, '_owns_console', lambda: True)
    keys, waits = ['r'], []
    monkeypatch.setattr(sl, '_offer_key', lambda: waits.append('key') or (keys.pop(0) if keys else '\r'))
    monkeypatch.setattr('builtins.input', lambda *a: waits.append('input') or '')

    def main():
        raise sl.Fatal('the setup failed')
    monkeypatch.setattr(sl, 'main', main)
    monkeypatch.setattr(sl, 'report_build', lambda *a, **k: 1 / 0)
    assert sl.run() == 1
    assert waits == ['key', 'input']


def test_enter_in_the_offer_closes_without_a_second_wait(env, monkeypatch):
    log, out, fh = env
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: True)
    monkeypatch.setattr(sl, '_owns_console', lambda: True)
    waits = []
    monkeypatch.setattr(sl, '_offer_key', lambda: waits.append('key') or '\r')
    monkeypatch.setattr('builtins.input', lambda *a: waits.append('input') or '')

    def main():
        raise sl.Fatal('the setup failed')
    monkeypatch.setattr(sl, 'main', main)
    assert sl.run() == 1
    assert waits == ['key']


# ---------------------------------------------------------------- R20-R4, R20-R5

def test_prev_log_is_the_run_before_this_one(env, tmp_path):
    """R20-R4: during and after this run run.state names this log; prevLog comes from the state read at start."""
    log, out, fh = env
    old = log.with_name('run-20261204-120000.log')
    old.write_text('Problem: the old run failed\n', encoding='utf-8')
    b = feedback.collect(log, 'trouble', release='1.5.0', run_state=sl.FB['state'], prev=('trouble', str(old)))
    assert b.groups[1]['prevLog'] == ['Problem: the old run failed']
    b = feedback.collect(log, 'trouble', release='1.5.0', run_state=sl.FB['state'])
    assert b.groups[1]['prevLog'] == []


def test_preview_of_the_previous_run_is_headed_so(env):
    """R20-R5: R before a stream with FB['prev'] shows the previous run's log; the heading says so."""
    log, out, fh = env
    old = log.with_name('run-20261204-120000.log')
    old.write_text('x\n', encoding='utf-8')
    sl.FB['prev'] = ('unclean', str(old))
    rep = sl.report_build('unclean', str(old), 'previous run')
    assert rep.console_lines()[0].startswith('Report of the previous run')
    rep = sl.report_build('user', log, 'running')
    assert rep.console_lines()[0].startswith('Report of this run')
