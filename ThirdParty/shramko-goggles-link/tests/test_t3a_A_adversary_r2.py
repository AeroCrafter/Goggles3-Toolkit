"""Adversary tests, review 20 round 2, lane t3-a-web360 part A (diff 4aa553b..8eefb7e). Pure Python: no browser,
no goggles, no launcher. Run: venv313 python -X utf8 -m pytest -q <this file>  (GGL_WT selects the worktree)."""
import os
import sys

WT = os.environ.get('GGL_WT', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (os.path.join(WT, 'eyepiece-pc'), os.path.join(WT, 'tests')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from web360 import browser as wb  # noqa: E402
from web360 import predict  # noqa: E402

P = r'C:\Users\x\AppData\Local\ShramkoGogglesLink\web360-profile'


# n1 (minor, PC safety): when the WHOLE argument is quoted (list2cmdline, shortcuts), a space inside the quotes is
# part of the path, not its end. Explorer's copy of our folder is "web360-profile - Copy"; a browser started on it
# is not ours, yet the matcher says it is, and close()/end_left_behind/stop() would `taskkill /T /F` it.
def test_n1_quoted_argument_with_a_longer_path_is_not_ours():
    m = wb.cmdline_has_profile
    assert not m('"chrome.exe" "--user-data-dir=%s - Copy" --no-first-run' % P, P)
    assert not m('"chrome.exe" "--user-data-dir=%s old"' % P, P)


def test_n1_control_exact_quoted_forms_still_match():
    m = wb.cmdline_has_profile
    # t3-ci: the matcher compares with os.path.abspath(profile); a Windows path is not absolute elsewhere
    P = globals()['P'] if os.name == 'nt' else '/home/x/.local/share/ShramkoGogglesLink/web360-profile'
    assert m('"chrome.exe" "--user-data-dir=%s" --no-first-run' % P, P)
    assert m('"chrome.exe" --user-data-dir="%s" --type=renderer' % P, P)


def _turn(p, t0, n, yaw0=0.0, rate=100.0):
    return [p.pose(yaw0 + rate * i * 0.01, 0.0, 0.0, t0 + i * 10_000, age_ms=1.0)[0] for i in range(n)]


# Measurement (passes): restart after the goggles' clock goes back, head turning 100 deg/s, 100 Hz, horizon 60 ms.
# The largest frame-to-frame step of the SENT yaw after the restart is raw step + full lead, the same step a
# session start or any >100 ms gap already gives (pre-existing behaviour, not brought by the fix).
def test_restart_jump_size_at_100_deg_s():
    p = predict.Predict(60.0, say=lambda s: None)
    _turn(p, 50_000_000, 20)
    out = _turn(p, 1_000_000, 20, yaw0=30.0)
    steps = [b - a for a, b in zip(out, out[1:])]
    big = max(steps)
    print('restart: raw step 1.0 deg/frame, largest sent step %.2f deg at frame %d' % (big, steps.index(big) + 1))
    # lead 21 minors item 4: the lead ramps in over RAMP_US (was: the whole 6 deg lead at the first predicted pose)
    assert big < 2.0, big
    assert big <= 1.0 + 100.0 * 0.060 * 10000 / predict.RAMP_US + 0.01    # one raw step plus one ramp share
