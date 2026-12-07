"""macOS package signing (issue #153): the finished folder is re-signed inside-out and every framework and
library is verified, so a framework without its seal (the 1.4.0 zip) fails the build.

Runs on every OS: a fake tree with Mach-O magic bytes and a fake `codesign` that, like the real one, wants
`Versions/<v>/_CodeSignature/CodeResources` for a framework that was signed as a bundle."""
import importlib
import os
import re
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'packaging', 'macos'))
ct = importlib.import_module('codesign_tree')

WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'macos.yml')
MACHO = b'\xcf\xfa\xed\xfe' + b'\x00' * 28
FAT2 = b'\xca\xfe\xba\xbe\x00\x00\x00\x02' + b'\x00' * 24
JAVA = b'\xca\xfe\xba\xbe\x00\x00\x00\x41' + b'\x00' * 24
MAIN = 'shramko-goggles-link'


def _put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def _link(target, path):
    try:
        os.symlink(target, path, target_is_directory=os.path.isdir(os.path.join(os.path.dirname(path), target)))
        return True
    except (OSError, NotImplementedError):
        return False


def _tree(tmp_path):
    """The onedir folder as PyInstaller leaves it: framework binaries signed, no _CodeSignature folders."""
    top = str(tmp_path / 'ShramkoGogglesLink')
    i = os.path.join(top, '_internal')
    _put(os.path.join(top, MAIN), MACHO)
    _put(os.path.join(i, 'libusb-1.0.dylib'), MACHO)
    _put(os.path.join(i, 'ffmpeg'), FAT2)
    _put(os.path.join(i, 'adb'), MACHO)
    _put(os.path.join(i, 'lib-dynload', '_ssl.cpython-313-darwin.so'), MACHO)
    _put(os.path.join(i, 'base_library.zip'), b'PK\x03\x04')
    _put(os.path.join(i, 'goggles-mods', 'dist', 'bridge'), b'\x7fELF' + b'\x00' * 12)
    _put(os.path.join(i, 'some.class'), JAVA)
    py = os.path.join(i, 'Python.framework')
    _put(os.path.join(py, 'Versions', '3.13', 'Python'), MACHO)
    _put(os.path.join(py, 'Versions', '3.13', 'Resources', 'Info.plist'), b'<plist/>')
    outer = os.path.join(i, 'Outer.framework', 'Versions', 'A')
    _put(os.path.join(outer, 'Outer'), MACHO)
    _put(os.path.join(outer, 'Helpers', 'tool'), MACHO)
    _put(os.path.join(outer, 'Frameworks', 'Inner.framework', 'Versions', 'A', 'Inner'), MACHO)
    links = (_link('3.13', os.path.join(py, 'Versions', 'Current'))
             and _link('Versions/Current/Python', os.path.join(py, 'Python'))
             and _link('Python.framework/Versions/3.13/Python', os.path.join(i, 'Python')))
    return top, links


class FakeCodesign:
    """Signing a framework version writes its seal; verifying a framework (or a version) without the seal
    fails with the message from #153. Everything else verifies."""

    def __init__(self):
        self.calls = []

    def __call__(self, cmd):
        self.calls.append(cmd)
        path = cmd[-1]
        if cmd[1] == '--force':
            if os.path.isdir(path):
                _put(os.path.join(path, '_CodeSignature', 'CodeResources'), b'sealed')
            return 0, ''
        if os.path.isdir(path):
            versions = [os.path.join(path, 'Versions', v) for v in os.listdir(os.path.join(path, 'Versions'))
                        if v != 'Current'] if path.endswith('.framework') else [path]
            for v in versions:
                if not os.path.isfile(os.path.join(v, '_CodeSignature', 'CodeResources')):
                    return 1, f'{path}: code has no resources but signature indicates they must be present'
        return 0, f'{path}: valid on disk'


def _rel(top, paths):
    return [os.path.relpath(p, top).replace(os.sep, '/') for p in paths]


def test_macho_detection(tmp_path):
    for name, data, want in (('a', MACHO, True), ('b', FAT2, True), ('c', JAVA, False),
                             ('d', b'\x7fELF\x00\x00\x00\x00', False), ('e', b'', False)):
        _put(str(tmp_path / name), data)
        assert ct.is_macho(str(tmp_path / name)) is want, name


def test_sign_is_inside_out_without_deep(tmp_path):
    top, links = _tree(tmp_path)
    fake, lines = FakeCodesign(), []
    assert ct.sign(top, MAIN, run=fake, out=lines.append) == 0
    order = _rel(top, [c[-1] for c in fake.calls])
    assert all('--deep' not in c for c in fake.calls)
    assert all(c[:5] == ['codesign', '--force', '--sign', '-', '--timestamp=none'] for c in fake.calls)
    assert order[-1] == MAIN
    seals = [o for o in order if o.endswith(('Versions/3.13', 'Versions/A'))]
    files = [o for o in order if o not in seals and o != MAIN]
    assert order == files + seals + [MAIN]
    assert set(files) == {'_internal/libusb-1.0.dylib', '_internal/ffmpeg', '_internal/adb',
                          '_internal/lib-dynload/_ssl.cpython-313-darwin.so', '_internal/Outer.framework/Versions/A/Helpers/tool'}
    assert seals.index('_internal/Outer.framework/Versions/A/Frameworks/Inner.framework/Versions/A') < \
        seals.index('_internal/Outer.framework/Versions/A')
    assert '_internal/Python.framework/Versions/3.13' in seals
    if links:
        assert '_internal/Python' not in order and '_internal/Python.framework/Versions/Current' not in order
    assert 'inside-out' in lines[-1]


def test_verify_fails_on_the_unsealed_package_and_passes_after_the_sign(tmp_path):
    top, _ = _tree(tmp_path)
    lines = []
    assert ct.verify(top, MAIN, ['Python.framework'], run=FakeCodesign(), out=lines.append) == 1
    fails = [ln for ln in lines if ln.startswith('FAIL ')]
    assert any('Python.framework' in ln and 'no resources' in ln for ln in fails)
    assert ct.sign(top, MAIN, run=FakeCodesign(), out=lambda s: None) == 0
    lines = []
    fake = FakeCodesign()
    assert ct.verify(top, MAIN, ['Python.framework'], run=fake, out=lines.append) == 0
    checked = _rel(top, [c[-1] for c in fake.calls])
    for need in ('_internal/Python.framework', '_internal/Python.framework/Versions/3.13', MAIN,
                 '_internal/libusb-1.0.dylib', '_internal/lib-dynload/_ssl.cpython-313-darwin.so'):
        assert need in checked, need
    assert all(c[:4] == ['codesign', '--verify', '--strict', '--verbose=2'] for c in fake.calls)
    assert re.search(r', 0 failed$', lines[-1])


def test_verify_refuses_a_vacuous_or_wrong_folder(tmp_path):
    top, _ = _tree(tmp_path)
    ct.sign(top, MAIN, run=FakeCodesign(), out=lambda s: None)
    lines = []
    assert ct.verify(top, MAIN, ['Missing.framework'], run=FakeCodesign(), out=lines.append) == 1
    assert any('Missing.framework' in ln for ln in lines)
    bare = tmp_path / 'bare'
    _put(str(bare / MAIN), MACHO)
    assert ct.verify(str(bare), MAIN, run=FakeCodesign(), out=lambda s: None) == 1
    with pytest.raises(SystemExit):
        ct.plan(str(tmp_path / 'nowhere'), MAIN)


def test_sign_stops_on_the_first_failure(tmp_path):
    top, _ = _tree(tmp_path)
    lines = []
    assert ct.sign(top, MAIN, run=lambda cmd: (1, 'boom'), out=lines.append) == 1
    assert lines and lines[0].startswith('SIGN FAILED')


def _code_lines():
    with open(WORKFLOW, encoding='utf-8') as f:
        return [ln.split('#', 1)[0] for ln in f.read().splitlines()]


def test_workflow_signs_before_the_zip_verifies_after_it_and_runs_the_negative_control():
    code = '\n'.join(_code_lines())
    sign = code.index('codesign_tree.py sign build/dist/ShramkoGogglesLink')
    zip_ = code.index('ditto -c -k --keepParent')
    unzip = code.index('ditto -x -k')
    verify = code.index('codesign_tree.py verify build/unzipped/ShramkoGogglesLink')
    neg = code.index('codesign_tree.py verify build/neg/ShramkoGogglesLink')
    selfcheck = code.index('"$P" --selfcheck')
    assert sign < zip_ < unzip < verify < neg < selfcheck
    assert '--deep' not in code
    assert code.count('--require Python.framework') >= 3
    assert "-name _CodeSignature -prune -exec rm -rf {} +" in code
    assert 'test "$rc" = 1' in code
    assert 'tests/test_mac_codesign.py' in code
