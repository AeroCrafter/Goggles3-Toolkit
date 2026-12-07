"""t3-d d0, request R-b1 part 2 of t3-b (#76): the launcher's keep-alive marks progress from a stats line only
when the goggles' `shown` counter grew, and during the sender's RETRY nothing but `shown` growth marks it.

main() is driven with every device step faked (rig of test_launcher_131) and the real deadman; a KeepAlive sits in
deadman._INSTALLED and is never started. Nothing is sent to goggles."""
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc', ROOT / 'tests'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import deadman  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
from test_launcher_131 import _plain_start, rig  # noqa: E402,F401 - rig is a fixture

REAL_SAY, REAL_LOG_ONLY = sl.say, sl.log_only


def _start(rig, run):  # noqa: F811
    ka = deadman.KeepAlive(touch=lambda: None, active=lambda: True)
    rig.monkeypatch.setitem(sys.modules, 'deadman', deadman)
    rig.monkeypatch.setattr(deadman, 'install', lambda *a, **k: None)
    rig.monkeypatch.setattr(deadman, '_INSTALLED', [ka])
    rig.monkeypatch.setattr(sl, 'say', REAL_SAY)
    rig.monkeypatch.setattr(sl, 'log_only', REAL_LOG_ONLY)
    fh, console = io.StringIO(), io.StringIO()
    rig.monkeypatch.setitem(sl.LOG, 'fh', fh)
    rig.monkeypatch.setitem(sl.LOG, 'console', console)
    _plain_start(rig, lambda args, log=None: run(args, log, ka))
    return fh.getvalue(), console.getvalue()


def test_stats_line_marks_only_when_shown_grew(rig):  # noqa: F811
    seen = {}

    def run(args, log, ka):
        ka.last = None
        args.on_stats('shown 100 dropped 0 | paused False')
        seen['a'] = ka.last is not None
        ka.last = None
        args.on_stats('shown 100 dropped 0 | paused False')
        seen['b'] = ka.last is None
        args.on_stats('shown 101 dropped 0 | paused False')
        seen['c'] = ka.last is not None
        ka.last = None
        args.on_stats('encoder stalled: 1')
        seen['d'] = ka.last is not None
        for k in range(2, 9):
            args.on_stats('encoder stalled: %d' % k)     # line 11 of the run

    log, console = _start(rig, run)
    assert seen == {'a': True, 'b': True, 'c': True, 'd': True}
    assert 'shown 101 dropped 0' in console and 'encoder stalled: 8' in console          # (e) the window
    assert 'shown 100 dropped 0' in log and 'encoder stalled: 8' in log                  # (e) every 10th: 1, 11
    assert 'encoder stalled: 7' in log      # d1.3: a line that is not an ordinary stats line is always logged


def test_in_retry_only_shown_growth_marks(rig):  # noqa: F811
    """R-b1 part 2 item 4: goggles log lines and the sender's log lines do not mark between
    `picture stopped:` and `picture back:`; afterwards they mark again."""
    seen = []

    def run(args, log, ka):
        args.on_stats('picture stopped: x')
        ka.last = None
        args.on_goggles_log('a goggles line')
        log('a line of the sender')
        seen.append(ka.last is None)
        args.on_stats('picture back: x')
        seen.append(ka.last is not None)
        ka.last = None
        args.on_goggles_log('a goggles line')
        seen.append(ka.last is not None)
        ka.last = None
        log('a line of the sender')
        seen.append(ka.last is not None)

    _start(rig, run)
    assert seen == [True, True, True, True]
