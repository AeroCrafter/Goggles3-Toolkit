"""t3-d d0, request R-e1 (t3-e item 1, issue #7; lead decision 5 of t3-00-common.md).

--selfcheck with a DJI device of another model (verdict not_zv902): a FOUND line that names it and says this version
works with DJI Goggles 3 only, no PASS line for it, the last line `selfcheck: UNSUPPORTED MODEL`, rc 1. PnP data
only: the USB link is not opened for it. Goggles 3 and no device: unchanged. selfcheck() runs in-process with every
tool and PnP list faked; the launcher is not started as a program."""
import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc', ROOT / 'tests'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import deploy_goggles3 as dg  # noqa: E402
import eyepiece_pc  # noqa: E402
import fake_pnp  # noqa: E402
import goggles_usb  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import winpnp  # noqa: E402

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='the USB part of --selfcheck runs on Windows only')

N3 = fake_pnp.stock_mode('5&AAAA&0&1', 'GogglesN3-1ABCDEF', 'N3')
G3 = fake_pnp.stock_mode('5&BBBB&0&2', 'Goggles3-753XN9N702FSPF', 'G3')


def _selfcheck(monkeypatch, capsys, tmp_path, nodes):
    opened = []
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setitem(winpnp.SELECT, 'bus_name', None)
    monkeypatch.setitem(winpnp.SELECT, 'port', None)
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: nodes)
    monkeypatch.setattr(eyepiece_pc, 'find_ffmpeg', lambda: 'ffmpeg-simulated')
    monkeypatch.setattr(sl.subprocess, 'run', lambda *a, **k: types.SimpleNamespace(stdout='libx264\nadb 1.0.41\n'))
    monkeypatch.setattr(dg, 'find_adb', lambda: 'adb-simulated')
    monkeypatch.setattr(dg, 'MODS', [])
    for m in ('natartos_loader.so', 'eyepiece_bridge', 'inject.sh'):
        (tmp_path / m).write_text('x')
    monkeypatch.setattr(dg, 'DIST', tmp_path)
    monkeypatch.setattr(sl, 'play360_gl_ready', lambda timeout=None: 'ok (simulated)')
    monkeypatch.setattr(goggles_usb, 'libusb0_dlls', lambda: [])

    class Goggles:
        driver = 'simulated'

        @classmethod
        def open(cls):
            opened.append(1)
            return cls()

    monkeypatch.setattr(goggles_usb, 'Goggles', Goggles)
    rc = sl.selfcheck()
    lines = capsys.readouterr().out.splitlines()
    return rc, lines, opened


def test_refused_model_is_found_never_passes(monkeypatch, capsys, tmp_path):
    rc, lines, opened = _selfcheck(monkeypatch, capsys, tmp_path, N3)
    assert rc == 1
    assert lines[-1] == 'selfcheck: UNSUPPORTED MODEL'
    assert ('FOUND  DJI Goggles N3 on USB: this version works with DJI Goggles 3 only; nothing was sent to it'
            in lines)
    assert not any(t.startswith('PASS  goggles') or t.startswith('PASS  USB link') for t in lines)
    assert not any('selfcheck: PASS' in t for t in lines)
    assert opened == []                                   # PnP data only: the USB link was not opened


def test_goggles_3_unchanged(monkeypatch, capsys, tmp_path):
    rc, lines, opened = _selfcheck(monkeypatch, capsys, tmp_path, G3)
    assert rc == 0 and lines[-1] == 'selfcheck: PASS'
    assert 'PASS  goggles on USB, mode: stock' in lines
    assert not any(t.startswith('FOUND') for t in lines)
    assert opened == [1]


def test_no_device_unchanged(monkeypatch, capsys, tmp_path):
    rc, lines, opened = _selfcheck(monkeypatch, capsys, tmp_path, [])
    assert rc == 0 and lines[-1] == 'selfcheck: PASS'
    assert not any(t.startswith(('FOUND', 'PASS  goggles')) for t in lines)
    assert opened == []


def test_goggles_3_beside_a_refused_model_is_still_the_one_checked(monkeypatch, capsys, tmp_path):
    rc, lines, opened = _selfcheck(monkeypatch, capsys, tmp_path, N3 + G3)
    assert rc == 0 and lines[-1] == 'selfcheck: PASS'
    assert any(t.startswith('FOUND  DJI Goggles N3 on USB') for t in lines)
    assert 'PASS  goggles on USB, mode: stock' in lines
