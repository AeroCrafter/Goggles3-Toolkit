"""Fix 21 item 3: with `--web360-predict-ms 0` the session says once, at its start, that the raw pose goes to the site
(before, the line came only when P was pressed). No browser: the session is only constructed, as Web360Link does."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
from web360 import predict, session  # noqa: E402

OFF = 'off by --web360-predict-ms 0'


def _session(ms):
    lines = []
    s = session.Web360Session('deovr', {}, say=lines.append, headless=True, predict_ms=ms)
    return s, lines


def test_predict_0_says_the_raw_pose_once_at_the_start():
    s, lines = _session(0)
    assert sum(OFF in ln for ln in lines) == 1, lines            # at construction, before any status tick
    for _ in range(5):                                           # status ticks of the session
        s.predict.update(41.2, ['cap->send'], 16.7)
    assert sum(OFF in ln for ln in lines) == 1, lines
    assert s.predict.pose(10.0, 0.0, 0.0, 1_000_000, age_ms=1.0) == (10.0, 0.0, 0.0)


def test_p_still_says_it_and_other_modes_never_say_it_at_the_start():
    s, lines = _session(0)
    s.predict.toggle()
    assert sum(OFF in ln for ln in lines) == 2, lines
    for ms in ('auto', 60, None):
        _s, other = _session(ms)
        assert not any(OFF in ln for ln in other), (ms, other)
    assert predict.Predict(0, say=lines.append).on is False
