"""Review fix21b (lead 21), lane t3-a-web360, head 484dc52. Adversary test for question 3 (copied by fix D6 item 2;
ROOT from this file's own worktree, not GGL_WT).

m1: a damaged state note that the program cannot delete (read-only file) is "dropped with one line" at every start:
`_drop_state` swallows the OSError, so the next start reads the same note and prints DAMAGED_LINE again, for ever.
Fails on the head for that reason (two starts -> two lines).
"""
import json
import os
import stat
import sys

WT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(WT, 'eyepiece-pc'))

from web360 import display  # noqa: E402


class _NoDisplay:
    """Any display call is a failure: a damaged note never reaches the monitor."""

    def __getattr__(self, name):
        raise AssertionError('display call %s on a damaged note' % name)


def test_read_only_damaged_note_does_not_print_at_every_start(tmp_path):
    path = str(tmp_path / 'web360-display.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'monitor': '\\\\.\\DISPLAY1', 'set': [1920, 1080, 60, 32], 'before': [2560, 1440, 144, 32],
                   'pid': 2 ** 40, 'started': 1}, f)
    os.chmod(path, stat.S_IREAD)
    try:
        lines = []
        for _ in range(3):                      # three program starts
            display.restore_stale(_NoDisplay(), path=path, say=lines.append, alive=lambda p: False, pid=4)
        damaged = [x for x in lines if 'damaged' in x]
        assert len(damaged) <= 1, 'a read-only damaged note prints at every start: %d lines in 3 starts' % len(damaged)
    finally:
        if os.path.exists(path):
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
