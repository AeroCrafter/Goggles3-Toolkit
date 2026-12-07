"""Linux-only options are refused at option parsing, before anything is deployed to the goggles (PR #52 intake).

--capture x11grab (also through SHRAMKO_CAPTURE) outside Linux; --pan on Linux without pyzmq.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for sub in ('orchestrator', 'eyepiece-pc'):
    p = str(ROOT / sub)
    if p not in sys.path:
        sys.path.insert(0, p)

import eyepiece_pc as ep_pc  # noqa: E402


def test_x11grab_capture_refused_outside_linux(monkeypatch):
    monkeypatch.setattr(ep_pc, 'IS_LINUX', False)
    monkeypatch.delenv('SHRAMKO_CAPTURE', raising=False)
    with pytest.raises(SystemExit):
        ep_pc.parse_args(['--capture', 'x11grab'])


def test_x11grab_from_environment_refused_outside_linux(monkeypatch):
    monkeypatch.setattr(ep_pc, 'IS_LINUX', False)
    monkeypatch.setenv('SHRAMKO_CAPTURE', 'x11grab')
    with pytest.raises(SystemExit):
        ep_pc.parse_args([])


def test_x11grab_capture_accepted_on_linux(monkeypatch):
    monkeypatch.setattr(ep_pc, 'IS_LINUX', True)
    monkeypatch.delenv('SHRAMKO_CAPTURE', raising=False)
    assert ep_pc.parse_args(['--capture', 'x11grab']).capture == 'x11grab'


def test_pan_without_pyzmq_refused_before_deploy(monkeypatch, capsys):
    monkeypatch.setattr(ep_pc, 'IS_LINUX', True)
    monkeypatch.setitem(sys.modules, 'zmq', None)
    with pytest.raises(SystemExit):
        ep_pc.parse_args(['--pan'])
    assert 'pyzmq' in capsys.readouterr().err


def test_no_pan_never_imports_zmq(monkeypatch):
    monkeypatch.setattr(ep_pc, 'IS_LINUX', True)
    monkeypatch.setitem(sys.modules, 'zmq', None)
    assert ep_pc.parse_args([]).pan is False


@pytest.mark.parametrize('linux', [False])
def test_pan_outside_linux_does_not_import_zmq(monkeypatch, capsys, linux):
    monkeypatch.setattr(ep_pc, 'IS_LINUX', linux)
    monkeypatch.setitem(sys.modules, 'zmq', None)
    with pytest.raises(SystemExit):
        ep_pc.parse_args(['--pan'])
    err = capsys.readouterr().err
    assert 'only available on Linux' in err and 'pyzmq' not in err
