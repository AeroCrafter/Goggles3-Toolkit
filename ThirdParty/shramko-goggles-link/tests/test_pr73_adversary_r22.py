"""Review r22 (lead 22) of PR #73 after the 1.4.0 merge and stages b1/b3: the holes found, each failing on 39708ec.

Fakes only: no USB, no adb, no ffmpeg run, no goggles-bridge code run, the launcher is not started.

- M1: the build listed the imports of upstream's own window program (goggles_bridge/app/: pywebview, winreg) as
  hidden imports; a GUI package in the build Python would enter every run of the installer, also without
  --experimental-bridge.
- m1: ddagrab is the bridge default now; an FFmpeg without ddagrab (or without the NVENC / AMF encoder) ended with
  a bare 'Capture ended. See <log>' and no line saying what to do.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))

import bridge_goggles2 as bridge  # noqa: E402


# ---- M1: upstream's window program stays out of the hidden imports --------------------------------------------

def test_gui_imports_of_upstream_are_not_hidden_imports():
    sources = {
        'goggles_bridge/__init__.py': b'',
        'goggles_bridge/engine.py': b'import json\nfrom ctypes import wintypes\n',
        'goggles_bridge/app/__init__.py': b'import webview\n',
        'goggles_bridge/app/backend.py': b'import winreg\nimport wave\nfrom ..engine import json\n',
    }
    names = bridge.upstream_imports(sources)
    assert {'json', 'ctypes', 'ctypes.wintypes'} <= set(names)
    assert not {'webview', 'winreg', 'wave'} & set(names)


def test_the_bridge_core_never_imports_the_window_program():
    # what is left out must not be needed: the files the loader imports name no goggles_bridge.app module
    up = bridge.upstream_root()
    core = [p for p in (up / 'goggles_bridge').glob('*.py')] if (up / 'goggles_bridge').is_dir() else []
    for p in core:
        text = p.read_text(encoding='utf-8', errors='replace')
        assert 'from .app' not in text and 'goggles_bridge.app' not in text and 'import app' not in text, p


# ---- m1: a clear line when the FFmpeg lacks the default capture or the encoder -------------------------------

def hint(tmp_path, text, capture):
    log = tmp_path / 'bridge-1.encoder-1.log'
    log.write_text(text, encoding='utf-8')
    return bridge.capture_ended_hint('Capture ended. See %s' % log, capture)


def test_ffmpeg_without_ddagrab_says_so_and_names_gfxcapture(tmp_path):
    out = hint(tmp_path, "[AVFilterGraph @ 000001] No such filter: 'ddagrab'\n"
                         "[in#0 @ 000002] Error opening input: Filter not found\n", 'ddagrab')
    assert 'no ddagrab capture' in out and '--capture=gfxcapture' in out


def test_ffmpeg_without_nvenc_says_so(tmp_path):
    out = hint(tmp_path, "[vost#0:0 @ 000001] Unknown encoder 'h264_nvenc'\n", 'ddagrab')
    assert 'no NVIDIA NVENC encoder' in out and '--encoder=amf' in out


def test_ddagrab_without_a_known_cause_still_adds_nothing(tmp_path):
    assert hint(tmp_path, 'Exiting normally, received signal 2.\n', 'ddagrab') == ''
    assert hint(tmp_path, '[h264_nvenc @ 01] OpenEncodeSessionEx failed: no encode device\n', 'ddagrab') == ''
