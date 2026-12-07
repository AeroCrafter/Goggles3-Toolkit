"""Lead 25 (train GUI adversary r2 minor): the windowed build has no console, so when no window opens the user
sees a message box: a second copy (rc 3) or a start error. Nothing else changes."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import gui  # noqa: E402
from gui import host  # noqa: E402


@pytest.fixture
def shown(monkeypatch):
    said = []
    monkeypatch.setattr(gui, 'message', lambda text, title='Shramko Goggles Link', **kw: said.append(text) or True)
    monkeypatch.setattr(gui, 'no_child_consoles', lambda: True)
    return said


def test_second_copy_says_it_in_a_box(shown, monkeypatch):
    monkeypatch.setattr(host, 'main', lambda argv: 3)
    assert gui.launch([]) == 3
    assert shown == [gui.ALREADY_RUNNING]


def test_start_error_says_it_and_still_raises(shown, monkeypatch):
    def boom(argv):
        raise RuntimeError('WebView2 missing')
    monkeypatch.setattr(host, 'main', boom)
    with pytest.raises(RuntimeError):
        gui.launch([])
    # u161-ux S2 r1 (review 28 m5): the console version is named, not its command-line key
    assert len(shown) == 1 and 'WebView2 missing' in shown[0] and 'console version' in shown[0]
    assert '--cli' not in shown[0]
    assert '\\ShramkoGogglesLink\\logs' in shown[0] and 'not touched' in shown[0]


def test_normal_end_shows_nothing(shown, monkeypatch):
    monkeypatch.setattr(host, 'main', lambda argv: 0)
    assert gui.launch([]) == 0
    assert shown == []


def test_message_is_silent_off_windows(monkeypatch):
    monkeypatch.setattr(os, 'name', 'posix')
    assert gui.message('x') is False
