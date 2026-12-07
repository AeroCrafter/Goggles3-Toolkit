"""D11: a Windows administrator prompt that timed out is not reported as declined.

Pure functions only: no prompt is shown, no process is started.
"""
import os
import sys

import winpnp

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shramko_goggles_link as L  # noqa: E402


def test_quick_no_is_declined():
    assert winpnp.elevation_failure(winpnp.ERROR_CANCELLED, 5.0) == winpnp.ELEVATION_DECLINED


def test_cancel_after_the_prompt_timeout_is_no_answer():
    assert winpnp.elevation_failure(winpnp.ERROR_CANCELLED, 121.0) == winpnp.ELEVATION_NO_ANSWER
    assert winpnp.elevation_failure(1460, 3.0) == winpnp.ELEVATION_NO_ANSWER


def test_other_error_is_failed():
    assert winpnp.elevation_failure(2, 0.1) == winpnp.ELEVATION_FAILED


def test_messages_tell_the_cases_apart():
    what = 'the driver was not set up'
    texts = {c: L.elevation_message(c, what) for c in (winpnp.ELEVATION_DECLINED, winpnp.ELEVATION_NO_ANSWER,
                                                       winpnp.ELEVATION_UNFINISHED, winpnp.ELEVATION_FAILED)}
    assert len(set(texts.values())) == 4
    assert all(what in t for t in texts.values())
    assert 'declined' in texts[winpnp.ELEVATION_DECLINED]
    assert 'declined' not in texts[winpnp.ELEVATION_NO_ANSWER]
    assert 'no answer' in texts[winpnp.ELEVATION_NO_ANSWER]


def test_wait_line_says_what_to_click_and_how_long():
    line = L.ELEVATION_WAIT_LINE
    assert '\n' not in line
    assert 'click Yes' in line
    assert '2 minutes' in line
