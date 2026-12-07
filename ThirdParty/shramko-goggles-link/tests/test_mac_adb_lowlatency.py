"""PR #13 parts (kot-ezhva) on top of #64: Homebrew adb lookup and --low-latency, macOS only.
No adb, USB, screen capture or goggles access: subprocess and the platform are stubbed."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'eyepiece-pc'))
import deploy_goggles3 as deploy  # noqa: E402
import eyepiece_pc as sender  # noqa: E402


def _tried(monkeypatch, platform, works):
    tried = []

    def run(cmd, **kwargs):
        tried.append(cmd[0])
        if cmd[0] != works:
            raise OSError('not here')
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(sys, 'platform', platform)
    monkeypatch.delenv('SHRAMKO_ADB', raising=False)
    monkeypatch.setattr(deploy, 'bundled_exe', lambda name: None)
    monkeypatch.setattr(deploy.subprocess, 'run', run)
    return tried


@pytest.mark.parametrize('path', ['/opt/homebrew/bin/adb', '/usr/local/bin/adb'])
def test_mac_finds_homebrew_adb_without_path(monkeypatch, path):
    tried = _tried(monkeypatch, 'darwin', path)
    assert deploy.find_adb() == path
    assert 'adb' not in tried


def test_windows_candidates_unchanged(monkeypatch):
    tried = _tried(monkeypatch, 'win32', 'adb')
    assert deploy.find_adb() == 'adb'
    assert tried == [r'C:\dev\_tools\platform-tools\adb.exe', 'adb']


def _helper(tmp_path, monkeypatch):
    helper = tmp_path / 'sgl-capture'
    helper.write_text('unused')
    helper.chmod(0o700)
    monkeypatch.setenv('SHRAMKO_SCK', str(helper))
    monkeypatch.setattr(sender, 'IS_MAC', True)


def test_low_latency_reaches_the_helper(tmp_path, monkeypatch):
    _helper(tmp_path, monkeypatch)
    assert sender.native_command(60, 20, 0, 1, low_latency=True)[-1] == '--lowlatency'
    assert '--lowlatency' not in sender.native_command(60, 20, 0, 1)


def test_low_latency_flag_is_macos_only(monkeypatch):
    monkeypatch.delenv('SHRAMKO_LOW_LATENCY', raising=False)
    monkeypatch.setattr(sender, 'IS_MAC', True)
    assert sender.parse_args(['--low-latency']).low_latency is True
    assert sender.parse_args([]).low_latency is False
    monkeypatch.setattr(sender, 'IS_MAC', False)
    with pytest.raises(SystemExit):
        sender.parse_args(['--low-latency'])
    assert not hasattr(sender.parse_args([]), 'low_latency')


def test_low_latency_from_environment(monkeypatch):
    monkeypatch.setattr(sender, 'IS_MAC', True)
    monkeypatch.setenv('SHRAMKO_LOW_LATENCY', '1')
    assert sender.parse_args([]).low_latency is True
    monkeypatch.setenv('SHRAMKO_LOW_LATENCY', '0')
    assert sender.parse_args([]).low_latency is False
    assert os.environ['SHRAMKO_LOW_LATENCY'] == '0'
