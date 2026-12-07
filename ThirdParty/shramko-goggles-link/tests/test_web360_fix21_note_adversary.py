"""Review 21 (lead 21), lane t3-a-web360 after integration and minors: adversary tests of the state file that
display_startup now reads at EVERY launcher start (head 7e6d6f1). Each test fails on the head for the reason it names.
Run: GGL_WT=C:/dev/ggl-wt/t3-a python -X utf8 -m pytest C:/dev/ggl-wt/review-21/test_t3a_int_adversary.py -q
No real display call: every backend here is a fake; pid_alive only opens a process handle for reading."""
import json
import os
import sys

import pytest

WT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # copied by fix 21 item 4: this worktree
sys.path.insert(0, os.path.join(WT, 'eyepiece-pc'))
sys.path.insert(0, os.path.join(WT, 'orchestrator'))

from web360 import display  # noqa: E402

NATIVE = display.Mode(2560, 1440, 60, 32)
OURS = display.Mode(1920, 1080, 60, 32)


class FakeBackend:
    """The monitor offers NATIVE and OURS; it shows OURS now; its registry mode is OURS too."""

    def __init__(self):
        self.mode = OURS
        self.sets = []
        self.resets = 0

    def current(self, name):
        return self.mode

    def modes(self, name):
        return [NATIVE, OURS]

    def reset(self, name):
        self.resets += 1
        self.mode = OURS

    def set(self, name, mode):
        self.sets.append(tuple(mode))
        self.mode = display.Mode(*mode)
        return 0


def _note(tmp_path, **over):
    st = dict(monitor='\\\\.\\DISPLAY1', before=list(NATIVE), set=list(OURS), time=1.0, pid=4242, started=777)
    st.update(over)
    p = tmp_path / 'web360-display.json'
    p.write_text(json.dumps(st), encoding='utf-8')
    return str(p)


@pytest.mark.parametrize('started', ['x', [1, 2], {'a': 1}])
def test_note_with_a_bad_start_time_is_dropped_not_raised(tmp_path, started):
    # restore_stale: switcher_alive(st, ...) runs OUTSIDE the try that checks the note; int(st['started']) raises.
    # display_startup then prints "Display mode check skipped (...)" at every start and the note is never dropped.
    path = _note(tmp_path, started=started)
    lines = []
    try:
        out = display.restore_stale(FakeBackend(), path, say=lines.append, alive=lambda p: True, pid=1,
                                    started=lambda p: 777)
    except Exception as e:  # noqa: BLE001
        pytest.fail('a bad value in the note raised out of restore_stale: %r' % (e,))
    assert out is False


def test_note_with_a_pid_out_of_range_is_dropped_not_raised(tmp_path):
    # pre-existing (pid_alive was outside the try before this round too): the real pid_alive gets an int that
    # does not fit a DWORD; ctypes raises before OpenProcess.
    if sys.platform != 'win32':
        pytest.skip('Windows pid_alive only')
    path = _note(tmp_path, pid=2 ** 40)
    try:
        display.restore_stale(FakeBackend(), path, say=lambda s: None, pid=1, started=lambda p: 777)
    except Exception as e:  # noqa: BLE001
        pytest.fail('a pid out of range in the note raised out of restore_stale: %r' % (e,))


def test_put_back_never_sets_a_mode_the_monitor_does_not_offer(tmp_path):
    # restore_stale -> _put_back: the registry reset gives OURS, so `before` from the note goes straight to
    # backend.set(); it is never compared with backend.modes(name).
    bogus = [7680, 4320, 240, 32]
    path = _note(tmp_path, before=bogus)
    be = FakeBackend()
    display.restore_stale(be, path, say=lambda s: None, alive=lambda p: False, pid=1, started=lambda p: 1)
    offered = {tuple(m)[:3] for m in be.modes('x')}
    bad = [m for m in be.sets if tuple(m)[:3] not in offered]
    assert not bad, 'a mode from the note that the monitor does not offer went to the display call: %r' % (bad,)


# ---- added by fix 21 item 4: one line, once; a valid note still restores ----

@pytest.mark.parametrize('over', [dict(started=True), dict(pid=-5), dict(pid='12'), dict(set=[1920, 1080]),
                                  dict(before=[0, 0, 0, 0]), dict(monitor=7)])
def test_a_damaged_note_is_dropped_with_one_line_once_and_nothing_changes(tmp_path, over):
    path = _note(tmp_path, **over)
    be, lines = FakeBackend(), []
    for _ in range(3):                                   # three starts
        assert display.restore_stale(be, path, say=lines.append, alive=lambda p: True, pid=1,
                                     started=lambda p: 777) is False
    assert len(lines) == 1 and 'damaged' in lines[0], lines
    assert be.sets == [] and be.resets == 0 and not os.path.exists(path)


def test_a_valid_note_of_a_dead_switcher_still_puts_the_mode_back(tmp_path):
    path = _note(tmp_path)
    be, lines = FakeBackend(), []
    be.reset = lambda name: None                        # the registry mode is ours: `before` is set explicitly
    assert display.restore_stale(be, path, say=lines.append, alive=lambda p: False, pid=1, started=lambda p: 1)
    assert be.sets == [tuple(NATIVE)] and len(lines) == 1 and 'is back at 2560x1440' in lines[0], lines
