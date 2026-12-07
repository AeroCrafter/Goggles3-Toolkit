"""--world's options without numpy/OpenCV (CI has neither): off by default, the refusals, and the macOS
defaults where an explicit value always wins. world_screen is replaced by a stand-in."""
import sys
from types import ModuleType, SimpleNamespace

import pytest

import eyepiece_pc


@pytest.fixture
def mac(monkeypatch):
    fake = ModuleType('world_screen')
    fake.WorldScreen = lambda **k: SimpleNamespace(**k)
    monkeypatch.setitem(sys.modules, 'world_screen', fake)
    monkeypatch.setattr(eyepiece_pc, 'IS_MAC', True)
    monkeypatch.setattr(eyepiece_pc, 'IS_LINUX', False)


def _refused(argv, capsys):
    with pytest.raises(SystemExit):
        eyepiece_pc.parse_args(argv)
    return capsys.readouterr().err


def test_world_is_off_by_default():
    a = eyepiece_pc.parse_args([])
    assert a.world_screen is None and not a.world


@pytest.mark.parametrize('extra, flag', [
    (['--pan'], '--pan'), (['--play360', 'v.mp4'], '--play360'), (['--web360'], '--web360'),
    (['--capture', 'sck'], '--capture sck'), (['--zoom', '1.5'], '--zoom'), (['--region', '1920x1080+0+0'], '--region'),
])
def test_world_refuses_what_it_would_ignore(mac, capsys, extra, flag):
    assert '--world cannot be used with %s' % flag in _refused(['--world'] + extra, capsys)


def test_world_is_refused_on_windows(mac, monkeypatch, capsys):
    monkeypatch.setattr(eyepiece_pc, 'IS_MAC', False)
    assert 'not available on Windows' in _refused(['--world'], capsys)


def test_mac_defaults_and_explicit_values_win(mac):
    a = eyepiece_pc.parse_args(['--world', '--world-size', '70'])
    assert a.world_screen.size == 70
    assert (a.encoder, a.fps, a.x264_threads, a.mbit, a.framing) == ('libx264', 100, 6, 80, 'flv')
    b = eyepiece_pc.parse_args(['--world', '--mbit', '40', '--x264-threads', '1', '--framing=annexb'])
    assert (b.x264_threads, b.mbit, b.framing) == (1, 40, 'annexb')
    c = eyepiece_pc.parse_args(['--world', '--encoder', 'h264_videotoolbox', '--fps', '50'])
    assert (c.encoder, c.fps, c.x264_threads, c.mbit) == ('h264_videotoolbox', 50, 1, 40)


def test_world_keeps_a_bare_match_display(mac):
    assert eyepiece_pc.parse_args(['--world', '--match-display']).match_display is True
    assert eyepiece_pc.parse_args(['--world']).match_display is False
