"""goggles-bridge in the installer (lead 22, stage b3; owner's decision 2026-12-04 replaces D7).

Fakes only: tmp goggles_bridge trees with their own manifests; PyInstaller is not run, no built file is run,
nothing reaches USB, adb or the goggles. The spec's goggles-bridge block is executed on its own.

- the spec takes goggles-bridge through bridge_goggles2.bundle_datas (the loader's verified_sources): a changed,
  missing or extra file stops the build; only the manifest's files (and the manifest) go in, under goggles-bridge/;
  their importable imports become hidden imports;
- bundle_line: one --selfcheck line of the frozen program, PASS or FAIL; None from source;
- find_ffmpeg of the frozen program takes the bundled ffmpeg.exe, also over SHRAMKO_FFMPEG;
- a run without --experimental-bridge imports neither bridge_goggles2 nor goggles_bridge (frozen or not).
"""
import hashlib
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
sys.path.insert(0, str(ROOT))

import _paths  # noqa: E402
import bridge_goggles2 as bridge  # noqa: E402

SPEC = ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec'
PACKAGE = {
    'goggles_bridge/__init__.py': 'from . import engine\n',
    'goggles_bridge/engine.py': 'import json\nfrom ctypes import wintypes\nMAX_FRAME_BYTES = 56000\n',
    'goggles_bridge/app/__init__.py': 'import t4c_not_installed_gui\nfrom ..engine import MAX_FRAME_BYTES\n',
}


def write_tree(base, files):
    for name, text in files.items():
        p = Path(base, name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8', newline='\n')


def make_manifest(path, files):
    lines = ['# test'] + ['%s  %s' % (hashlib.sha256(t.encode()).hexdigest(), n) for n, t in files.items()]
    Path(path).write_text('\n'.join(lines) + '\n', encoding='ascii')
    return Path(path)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    root = tmp_path / 'gb'
    write_tree(root, PACKAGE)
    manifest = make_manifest(tmp_path / 'm.sha256', PACKAGE)
    monkeypatch.setattr(bridge, 'MANIFEST', manifest)
    monkeypatch.setenv(bridge.UPSTREAM_ENV, str(root))
    monkeypatch.setattr(sys, 'path', list(sys.path))
    return root, manifest


def run_spec_block():
    text = SPEC.read_text(encoding='utf-8')
    block = text[text.index('# --- goggles-bridge (begin) ---'):text.index('# --- goggles-bridge (end) ---')]
    scope = {'os': os, 'ROOT': str(ROOT), 'hiddenimports': []}
    exec(compile(block, str(SPEC), 'exec'), scope)  # noqa: S102 - our own spec, the goggles-bridge block only
    return scope


# ---- 1, 3: the spec -----------------------------------------------------------------------------------------

def test_spec_bundles_only_the_manifest_files_under_goggles_bridge(tree):
    root, manifest = tree
    (root / 'goggles_bridge' / '__pycache__').mkdir()
    (root / 'goggles_bridge' / '__pycache__' / 'engine.cpython-313.pyc').write_bytes(b'x')
    (root / 'README.md').write_text('not in the manifest')
    scope = run_spec_block()
    want = sorted([(str(root / n), str(Path('goggles-bridge', n).parent)) for n in PACKAGE]
                  + [(str(manifest), 'goggles-bridge')])
    assert sorted(scope['BRIDGE_DATAS']) == want
    assert {'json', 'ctypes', 'ctypes.wintypes'} <= set(scope['hiddenimports'])
    assert not [n for n in scope['hiddenimports'] if n.startswith(('goggles_bridge', 't4c_not_installed'))]


@pytest.mark.parametrize('damage', ['changed', 'missing', 'extra'])
def test_spec_refuses_to_build_when_a_file_differs(tree, damage):
    root, _ = tree
    if damage == 'changed':
        (root / 'goggles_bridge' / 'engine.py').write_text('MAX_FRAME_BYTES = 65000\n')
    elif damage == 'missing':
        (root / 'goggles_bridge' / 'app' / '__init__.py').unlink()
    else:
        (root / 'goggles_bridge' / 'extra.py').write_text('')
    with pytest.raises(SystemExit) as e:
        run_spec_block()
    assert str(e.value).startswith('build stopped: ') and damage + ': goggles_bridge/' in str(e.value)


def test_spec_refuses_when_goggles_bridge_is_not_fetched(tree, monkeypatch, tmp_path):
    monkeypatch.setenv(bridge.UPSTREAM_ENV, str(tmp_path / 'nothing'))
    with pytest.raises(SystemExit, match='not fetched'):
        run_spec_block()


def test_spec_uses_the_loaders_own_check(tree, monkeypatch):
    def refuse(root, manifest=None):
        raise bridge.BridgeError('the loader check ran')
    monkeypatch.setattr(bridge, 'verified_sources', refuse)
    with pytest.raises(SystemExit, match='the loader check ran'):
        run_spec_block()


def test_spec_wires_the_bundle_into_the_build():
    text = SPEC.read_text(encoding='utf-8')
    assert "'licenses')] + BRIDGE_DATAS," in text
    assert "'bridge_goggles2'" in text[text.index('hiddenimports = ['):text.index("collect_submodules('usb')")]


# ---- 6: bundle_line --------------------------------------------------------------------------------------------

def frozen_bundle(tree, monkeypatch, tmp_path):
    root, manifest = tree
    meipass = tmp_path / 'meipass'
    write_tree(meipass / bridge.BUNDLE_DIR, PACKAGE)
    (meipass / bridge.BUNDLE_DIR / bridge.MANIFEST_NAME).write_bytes(manifest.read_bytes())
    monkeypatch.setattr(sys, '_MEIPASS', str(meipass), raising=False)
    monkeypatch.setattr(_paths, 'frozen', lambda: True)
    return meipass


def test_bundle_line_passes_on_the_bundled_copy(tree, monkeypatch, tmp_path):
    assert bridge.bundle_line() is None                              # source run: no line
    frozen_bundle(tree, monkeypatch, tmp_path)
    line = bridge.bundle_line()
    assert line == 'PASS  goggles-bridge in this build: 3 files match the manifest of f153064'


def test_bundle_line_fails_in_one_line_on_a_changed_bundle(tree, monkeypatch, tmp_path):
    meipass = frozen_bundle(tree, monkeypatch, tmp_path)
    (meipass / bridge.BUNDLE_DIR / 'goggles_bridge' / 'engine.py').write_text('changed\n')
    line = bridge.bundle_line()
    assert line.startswith('FAIL  goggles-bridge in this build does not match its manifest: ')
    assert '\n' not in line and 'changed: goggles_bridge/engine.py' in line
    (meipass / bridge.BUNDLE_DIR / bridge.MANIFEST_NAME).unlink()
    assert bridge.bundle_line().startswith('FAIL  ')


# ---- 4: ffmpeg of the frozen program ---------------------------------------------------------------------------

def test_frozen_find_ffmpeg_takes_the_bundled_one(monkeypatch, tmp_path):
    meipass = tmp_path / 'meipass'
    meipass.mkdir()
    (meipass / 'ffmpeg.exe').write_bytes(b'x')
    other = tmp_path / 'other' / 'ffmpeg.exe'
    other.parent.mkdir()
    other.write_bytes(b'x')
    monkeypatch.setenv('SHRAMKO_FFMPEG', str(other))
    assert bridge.find_ffmpeg() == str(other)                       # source run: as before
    monkeypatch.setattr(sys, '_MEIPASS', str(meipass), raising=False)
    monkeypatch.setattr(_paths, 'frozen', lambda: True)
    assert bridge.find_ffmpeg() == str(meipass / 'ffmpeg.exe')


# ---- 5: no flag, no bridge import ------------------------------------------------------------------------------

class Stop(Exception):
    pass


@pytest.mark.parametrize('is_frozen', [False, True])
def test_a_run_without_the_flag_imports_no_bridge_code(monkeypatch, is_frozen):
    import shramko_goggles_link as sl
    for name in list(sys.modules):
        if name == 'bridge_goggles2' or name.split('.')[0] == 'goggles_bridge':
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(_paths, 'frozen', lambda: is_frozen)
    for name in ('start_log', 'take_instance_guard', 'show_start_notice', 'quick_edit_off'):
        monkeypatch.setattr(sl, name, lambda *a, **k: None)
    monkeypatch.setattr(sl, 'update_check_at_start', lambda argv: None)
    monkeypatch.setattr(sl, 'say', lambda text='': None)
    monkeypatch.setattr(sl, 'log_only', lambda text: None)

    def stop():
        raise Stop('before adb on the 1.3.1 path')
    monkeypatch.setattr(sl, 'environment_report', stop)
    monkeypatch.setattr(sys, 'argv', ['sgl'])
    monkeypatch.setattr(sl, 'window_default', lambda: False)   # lead 25: no options = the window on Windows
    with pytest.raises(Stop):
        sl.main()
    assert 'bridge_goggles2' not in sys.modules
    assert not [n for n in sys.modules if n.split('.')[0] == 'goggles_bridge']
