"""Adversary tests, review 20 part A of lane t3-a-web360 (head 4aa553b). Each test fails on 4aa553b because of the
path named in its docstring and passes once that path is closed.

Run: C:/dev/ggl-wt/venv313/Scripts/python.exe -X utf8 -m pytest -q -p no:cacheprovider
     C:/dev/ggl-wt/review-20/test_t3a_A_adversary_r1.py
Worktree: env GGL_WT (default C:/dev/ggl-wt/t3-a). A1 uses the lane's own headless fixture page (no visible window).
"""
import os
import sys
import time

WT = os.environ.get('GGL_WT', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (os.path.join(WT, 'eyepiece-pc'), os.path.join(WT, 'tests')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

from web360 import predict, sites  # noqa: E402
from test_web360_sites import _open, stand  # noqa: E402,F401  (stand is the lane's headless fixture)


def _need_direct(a, notice, info):
    """The A1 pair measures the DeoVR direct adapter (Debugger.enable). Rule for this file (lead 22): on a hosted
    runner (GITHUB_ACTIONS=true) whose headless Chrome gives another adapter, the test skips and names the adapter
    it got (CI run 47334490316: DeoVRGyro on windows-2022); everywhere else a missing direct adapter fails loudly."""
    if isinstance(a, sites.DeoVRDirect) and notice is None:
        return
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        pytest.skip('hosted runner: the stand gave the %s adapter (notice %r), not DeoVRDirect; the A1 pair runs on '
                    "the lead's PC" % (type(a).__name__, notice))
    assert isinstance(a, sites.DeoVRDirect) and notice is None, info


# ---- A1 (major): Debugger stays enabled for the whole DeoVR session; a `debugger;` statement in any script of the
# page then pauses the page for ever (nobody resumes): the player stops drawing, head turns move nothing.
# Path: sites.open_adapter -> DeoVRDirect.locate -> cdp.send('Debugger.enable') (sites.py:265), kept enabled while
# tracking; no Debugger.paused handler, no Debugger.setSkipAllPauses / resume anywhere in web360/.
def test_a1_debugger_statement_does_not_freeze_the_player(stand):  # noqa: F811
    c = _open(stand, 'deovr')
    a, notice, info = sites.open_adapter(c)
    try:
        _need_direct(a, notice, info)              # inside try: the finally closes the adapter
        c.evaluate("window.__advRaf=0;(function f(){window.__advRaf++;requestAnimationFrame(f)})();1")
        time.sleep(0.3)
        # what an anti-devtools snippet or a forgotten statement in a site/ad script does
        c.evaluate("setTimeout(()=>{debugger;},0);1")
        time.sleep(0.5)
        r0 = c.evaluate('window.__advRaf', timeout=3.0)
        time.sleep(0.5)
        r1 = c.evaluate('window.__advRaf', timeout=3.0)
        assert r1 - r0 >= 5, 'page frozen by a debugger statement: %s -> %s animation frames in 0.5 s' % (r0, r1)
    finally:
        try:
            c.send('Debugger.resume', timeout=3.0)
        except Exception:
            pass
        a.close()


def test_a1_control_same_measure_without_the_statement(stand):  # noqa: F811
    """Control (passes on 4aa553b): the same frame count advances when no `debugger;` runs, so A1's failure is the
    pause, not headless throttling."""
    c = _open(stand, 'deovr')
    a, notice, info = sites.open_adapter(c)
    try:
        _need_direct(a, notice, info)              # inside try: the finally closes the adapter
        c.evaluate("window.__advRaf=0;(function f(){window.__advRaf++;requestAnimationFrame(f)})();1")
        time.sleep(0.8)
        r0 = c.evaluate('window.__advRaf', timeout=3.0)
        time.sleep(0.5)
        r1 = c.evaluate('window.__advRaf', timeout=3.0)
        assert r1 - r0 >= 5, (r0, r1)
    finally:
        a.close()


def test_a1_pair_skips_only_on_a_hosted_runner(monkeypatch):
    """The rule of _need_direct without a browser: another adapter skips (naming it) only with GITHUB_ACTIONS=true;
    on the lead's PC the same answer fails loudly."""
    other = type('DeoVRGyro', (), {})()
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    with pytest.raises(pytest.skip.Exception, match='DeoVRGyro'):
        _need_direct(other, None, 'info')
    monkeypatch.delenv('GITHUB_ACTIONS')
    with pytest.raises(AssertionError):
        _need_direct(other, None, 'info')


# ---- A2 (major): the prediction keeps the lead of the poses before a goggles reboot for as long as the new
# device clock is below the old one. Path: run() keeps the browser over GogglesLost (eyepiece_pc.run, keep_web360),
# the session stays in 'track' so the pump never calls predict.reset(); after the reconnect t_dev_us starts low,
# PosePredictor.push drops every pose as "out of order" (pose_predict.py:34-35), and Predict.pose adds the OLD
# history's lead to every NEW raw pose (predict.py:216-221): a fixed offset (here 6 deg) with the head at rest.
def test_a2_backwards_device_time_never_keeps_the_old_lead():
    p = predict.Predict(60.0, say=lambda s: None)
    t = 50_000_000                       # 50 s of goggles uptime
    for i in range(10):                  # a steady 100 deg/s turn when the goggles drop
        p.pose(i * 1.0, 0.0, 0.0, t + i * 10_000, age_ms=1.0)
    t2 = 1_000_000                       # goggles restarted: their clock is at 1 s now
    out = [p.pose(30.0, 0.0, 0.0, t2 + i * 10_000, age_ms=1.0) for i in range(20)]   # head still at 30 deg
    worst = max(abs(y - 30.0) for y, _, _ in out[-10:])
    assert worst < 0.1, 'head at rest, sent yaw off by %.2f deg (lead of the poses before the reboot)' % worst


if __name__ == '__main__':
    sys.exit(pytest.main([__file__, '-q', '-p', 'no:cacheprovider']))
