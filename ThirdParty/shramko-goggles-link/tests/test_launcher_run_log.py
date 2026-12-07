"""t3-d d1.3 part 2: the run log keeps every line of `on_stats` that is not an ordinary stats line (`picture
stopped:`, `picture back:`, restarts, capture restart, step-down); ordinary stats lines stay thinned to one in ten.
The keep-alive wiring of d0 (`deadman.stats_progress`) still sees every line, logged or not.

main() is driven with every device step faked (rig of test_launcher_131). Nothing is sent to goggles."""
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

STATS = ('send  40.1 fps avg |   3.9 Mbit/s | keys 2 | late-dropped 0 | shown %d dropped 0 decode 4525us | '
         'send 40.1 fps | lat p50 3.2 p95 230.4 ms | shown 40.0 fps | paused False | health unknown')
STATS_360 = ('360: clip.mp4 0:40/4:30 paused | yaw 3 pitch -10 | fov 90 | send  39.0 fps avg |  10.0 Mbit/s | '
             'keys 2 | late-dropped 0 | shown %d dropped 0 decode 3368us')
WEB360 = 'web360: deovr 3840p | view 70 | yaw 0 pitch -22 | pose 64 Hz | draw p95 49 ms #%d'
EVENTS = [
    'picture stopped: the goggles showed no new frame for 5 s while this PC kept sending, restarting the picture',
    'The goggles stopped showing the picture. Connecting once more to send them a fresh picture',
    'picture back: the goggles show the picture again',
    'Screen capture stopped ([fc#0 @ 0000024786871240] Terminating thread with error: Generic error)',
    'Restarting the screen capture (1 of 3)',
    'autotune step-down: 100 fps 30 Mbit/s -> 60 fps 20 Mbit/s, restarting the encoder in the same session',
    'autotune step-down failed (OSError: x); keeping the current numbers',
    'encoder stalled: no packet for 5 s, restarting the encoder',
]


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
    seen = []
    real_sp = deadman.stats_progress
    rig.monkeypatch.setattr(deadman, 'stats_progress', lambda line: (seen.append(line), real_sp(line))[1])
    _plain_start(rig, lambda args, log=None: run(args, log, ka))
    return fh.getvalue().splitlines(), seen


def _feed():
    lines, shown, ev = [], 100, iter(EVENTS)
    for k in range(32):
        shown += 40
        lines.append([STATS, STATS_360, WEB360][k % 3] % (shown if k % 3 < 2 else k))
        if k % 4 == 2:
            lines.append(next(ev))
    return lines


def test_event_lines_always_logged_stats_thinned(rig):  # noqa: F811
    fed = _feed()
    log, seen = _start(rig, lambda args, log, ka: [args.on_stats(ln) for ln in fed])
    events = [ln for ln in fed if not sl.plain_stats_line(ln)]
    assert len(events) == 8 and set(events) == set(EVENTS)
    for ev in events:
        assert ev in log, ev                                     # every event line reaches the run log
    expected_stats = [ln for n, ln in enumerate(fed, 1) if sl.plain_stats_line(ln) and n % 10 == 1]
    assert [ln for ln in log if sl.plain_stats_line(ln)] == expected_stats     # thinning unchanged: n = 1, 11, 21...
    assert len(expected_stats) < 6
    assert seen == fed                                            # the keep-alive sees every line, logged or not


def test_plain_stats_shapes():
    assert sl.plain_stats_line(STATS % 1) and sl.plain_stats_line(STATS_360 % 1) and sl.plain_stats_line(WEB360 % 1)
    for ev in EVENTS + ['web360: press play', 'user mark 14:03:12']:
        assert not sl.plain_stats_line(ev), ev
