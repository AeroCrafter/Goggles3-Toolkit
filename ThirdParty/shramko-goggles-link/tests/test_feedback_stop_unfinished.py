"""Review 20 round 2, R2-m2: a stop that ends with a RECOVERY line, or is cut by a Ctrl+C, is never recorded `clean`;
the reason is neutral ("the stop did not finish"), never "the receiver did not end".

Fakes only: no launcher start, no adb, no network.
"""
import io
import sys
import types

import pytest

import feedback
import notices
import shramko_goggles_link as sl

DEPLOY = types.SimpleNamespace(BRIDGE_LEFT='The receiver on the goggles did not end: switch them off and on.',
                               BUTTONS_HELD='The receiver on the goggles did not end, so the buttons stay held.')
RECOVERY_LINE = 'Stopping the receiver failed (boom). ' + (notices.RECOVERY or 'Power the goggles off and on.')


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    log = tmp_path / 'ShramkoGogglesLink' / 'logs' / 'run-20261204-150000.log'
    log.parent.mkdir(parents=True)
    log.write_text('Shramko Goggles Link 1.5.0\nReceiver is running. Starting the picture...\n', encoding='utf-8')
    out = []
    monkeypatch.setattr(sl, 'FB', dict(sl.FB, phase='setup', state=None, prev=None, keys=None, sampler=None,
                                       samples=[], report=None, receiver_left=False, stop_unfinished=False,
                                       stop_open=False, adb=None, end_state=None))
    monkeypatch.setitem(sl.LOG, 'path', log)
    monkeypatch.setitem(sl.LOG, 'console', io.StringIO())
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: out.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda *a, **k: None)
    monkeypatch.setattr(sl, '_stop_bundled_adb', lambda: None)
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: False)
    monkeypatch.setattr(sl, '_owns_console', lambda: False)
    monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py'])
    rs = feedback.RunState()
    rs.running(log)
    sl.FB['state'] = rs
    return log, out


def test_recovery_line_from_the_stop_marks_trouble(env, monkeypatch):
    log, out = env

    def main():
        sl.stop_warn(DEPLOY, RECOVERY_LINE)
    monkeypatch.setattr(sl, 'main', main)
    assert sl.run() == 0
    assert out[0] == RECOVERY_LINE                                   # the person still sees it, unchanged
    assert feedback.RunState().read()[0] == 'trouble'
    reasons = sl.trouble_reasons(log)
    assert 'the stop did not finish' in reasons and 'the receiver did not end' not in reasons


def test_ctrl_c_inside_the_checked_stop_marks_trouble(env, monkeypatch):
    """stop_once sets stop_open before stop_receiver and clears it only after it returned."""
    log, out = env

    def main():
        sl.FB['stop_open'] = True                                     # stop_receiver was entered ...
        raise KeyboardInterrupt                                       # ... and a second Ctrl+C cut it
    monkeypatch.setattr(sl, 'main', main)
    assert sl.run() == 0
    assert out == ['\nStopped.']                                      # what the person is told is unchanged
    assert feedback.RunState().read()[0] == 'trouble'
    assert sl.trouble_reasons(log) == ['the stop did not finish']


def test_finished_stop_and_other_warnings_stay_clean(env, monkeypatch):
    log, out = env

    def main():
        sl.FB['stop_open'] = True
        sl.stop_warn(DEPLOY, 'SELinux was already permissive before this run.')   # a warning, not RECOVERY
        sl.FB['stop_open'] = False                                    # stop_receiver returned
    monkeypatch.setattr(sl, 'main', main)
    assert sl.run() == 0
    assert feedback.RunState().read()[0] == 'clean'
