"""Platform tables of eyepiece_pc (PR #52 intake): what the module builds at import time for Windows, Linux
and macOS. Each platform is imported in a fresh Python with sys.platform replaced, so the module-level
branches run as they would there. Nothing here starts ffmpeg, USB or adb."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PROBE = r'''
import json, sys
# The standard library is imported under the REAL platform first: shutil and subprocess pick their
# Windows-only internals (_winapi) by sys.platform, which does not exist on Linux (PR #52 report).
# Only the module-level branches of eyepiece_pc then see the faked platform.
import argparse, os, re, shutil, socket, struct, subprocess, threading, time, pathlib  # noqa: F401,E401
sys.platform = sys.argv[1]
sys.path[:0] = [sys.argv[2], sys.argv[3]]
import eyepiece_pc as m
print(json.dumps(dict(encoders=m.ENCODERS, captures=m.CAPTURES, ffmpeg=[c for c in m.FFMPEG_CANDIDATES[2:]])))
'''


def _tables(platform):
    out = subprocess.run([sys.executable, '-X', 'utf8', '-c', PROBE, platform,
                          str(REPO / 'orchestrator'), str(REPO / 'eyepiece-pc')],
                         capture_output=True, text=True, timeout=60, cwd=str(REPO))
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_windows_tables_unchanged_and_no_posix_ffmpeg_paths():
    t = _tables('win32')
    assert t['encoders'] == ['h264_nvenc', 'h264_amf', 'h264_qsv', 'libx264']
    assert t['captures'] == ['ddagrab', 'gdigrab']
    # '/usr/local/bin/ffmpeg' on Windows is the root of the current drive, writable by ordinary users
    assert t['ffmpeg'] == [r'C:\Program Files\Shutter Encoder\Library\ffmpeg.exe', r'C:\ffmpeg\bin\ffmpeg.exe']


def test_linux_tables():
    t = _tables('linux')
    assert t['encoders'] == ['h264_nvenc', 'h264_vaapi', 'h264_qsv', 'libx264']
    assert t['captures'] == ['x11grab']
    assert t['ffmpeg'] == ['/usr/bin/ffmpeg']


def test_mac_tables():
    t = _tables('darwin')
    assert t['encoders'] == ['h264_videotoolbox', 'libx264']
    assert t['captures'] == ['avfoundation']
    assert t['ffmpeg'] == ['/opt/homebrew/bin/ffmpeg', '/usr/local/bin/ffmpeg']


@pytest.mark.parametrize('platform', ('win32', 'darwin'))
def test_no_windows_or_linux_paths_leak_into_other_systems(platform):
    t = _tables(platform)
    assert '/usr/bin/ffmpeg' not in t['ffmpeg']
    if platform != 'win32':
        assert not any(c.startswith('C:') for c in t['ffmpeg'])
