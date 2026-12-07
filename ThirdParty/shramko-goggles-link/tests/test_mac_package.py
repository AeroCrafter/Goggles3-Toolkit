"""macOS package beta (train M, lane m-a): names, pins, workflow rules, entry --version/--selfcheck.

Runs on every OS; imports and text only, no device, no download (fetch is fed a fake opener)."""
import hashlib
import importlib
import io
import os
import re
import sys
import zipfile

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
MACPKG = os.path.join(ROOT, 'packaging', 'macos')
sys.path.insert(0, MACPKG)

pkgmeta = importlib.import_module('pkgmeta')
fetch_deps = importlib.import_module('fetch_deps')
entry = importlib.import_module('entry')

WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'macos.yml')


def test_package_name_from_version_and_arch():
    assert pkgmeta.package_name('1.4.0', 'arm64') == 'ShramkoGogglesLink-macOS-1.4.0-arm64.zip'
    assert pkgmeta.package_name('2.10.3', 'x86_64') == 'ShramkoGogglesLink-macOS-2.10.3-x86_64.zip'


@pytest.mark.parametrize('bad', ['1.4', '1.4.0-rc1', '1.4.0rc2', '01.4.0', '1.4.0.7', ' 1.4.0', 1.4, None])
def test_package_name_refuses_non_xyz_versions(bad):
    with pytest.raises(ValueError):
        pkgmeta.package_name(bad, 'arm64')


@pytest.mark.parametrize('arch', ['universal2', 'amd64', 'aarch64', ''])
def test_package_name_refuses_unknown_arch(arch):
    with pytest.raises(ValueError):
        pkgmeta.package_name('1.4.0', arch)


def test_core_version_is_the_launchers():
    with open(os.path.join(ROOT, 'shramko_goggles_link.py'), encoding='utf-8') as f:
        want = re.search(r"^__version__ = '([^']*)'", f.read(), re.M).group(1)
    assert pkgmeta.core_version() == want


def test_lock_pins_ffmpeg_and_adb_for_each_arch():
    for arch in pkgmeta.ARCHES:
        deps = {d['name']: d for d in pkgmeta.deps_for(arch)}
        assert set(deps) == {'ffmpeg', 'adb'}
        for d in deps.values():
            assert re.fullmatch(r'[0-9a-f]{64}', d['sha256'])
            assert d['url'].startswith('https://')
            assert 'latest' not in d['url']          # a moving URL is not a pin


@pytest.mark.parametrize('line', [
    'ffmpeg arm64 http://x/f.zip ' + 'a' * 64 + ' ffmpeg',           # not https
    'ffmpeg arm64 https://x/f.zip ' + 'a' * 63 + ' ffmpeg',          # short sha
    'ffmpeg arm64 https://x/f.zip ' + 'A' * 64 + ' ffmpeg',          # upper case
    'ffmpeg ppc https://x/f.zip ' + 'a' * 64 + ' ffmpeg',            # unknown arch
    'ffmpeg arm64 https://x/f.zip ' + 'a' * 64,                      # missing member
])
def test_lock_refuses_bad_lines(tmp_path, line):
    p = tmp_path / 'deps.lock'
    p.write_text(line + '\n', encoding='utf-8')
    with pytest.raises(ValueError):
        pkgmeta.parse_lock(str(p))


def _zip_with(member, data):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr(member, data)
    return buf.getvalue()


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def test_fetch_checks_sha_then_extracts(tmp_path):
    blob = _zip_with('platform-tools/adb', b'#!adb')
    dep = dict(name='adb', arch='any', url='https://example.invalid/pt.zip',
               sha256=hashlib.sha256(blob).hexdigest(), member='platform-tools/adb')
    out = fetch_deps.fetch(dep, str(tmp_path), opener=lambda url, timeout: _Resp(blob))
    assert open(out, 'rb').read() == b'#!adb'
    if os.name == 'posix':
        assert os.stat(out).st_mode & 0o111


def test_fetch_refuses_a_sha_mismatch_and_extracts_nothing(tmp_path):
    blob = _zip_with('ffmpeg', b'tampered')
    dep = dict(name='ffmpeg', arch='arm64', url='https://example.invalid/f.zip', sha256='0' * 64, member='ffmpeg')
    with pytest.raises(SystemExit, match='SHA-256 mismatch'):
        fetch_deps.fetch(dep, str(tmp_path), opener=lambda url, timeout: _Resp(blob))
    assert not (tmp_path / 'ffmpeg').exists() and not (tmp_path / 'ffmpeg.zip').exists()


def _workflow():
    with open(WORKFLOW, encoding='utf-8') as f:
        return f.read()


def test_workflow_actions_pinned_by_sha():
    uses = re.findall(r'^\s*-?\s*uses:\s*(\S+)', _workflow(), re.M)
    assert uses, 'no uses: lines found'
    for u in uses:
        assert re.fullmatch(r'[\w.-]+/[\w.-]+@[0-9a-f]{40}', u), u


def test_workflow_permissions_triggers_and_no_secrets():
    text = _workflow()
    code = '\n'.join(ln.split('#', 1)[0] for ln in text.splitlines())
    assert re.search(r'^permissions:\n  contents: read\s*$', code, re.M)
    assert 'pull_request_target' not in code
    assert 'secrets.' not in code
    assert not re.search(r'curl[^\n|]*\|\s*(ba|z)?sh', code)
    assert re.search(r'^  push:\n    branches: \[m-a-build-ci\]', code, re.M)


def test_spec_bundles_the_entry_tools_and_receiver():
    with open(os.path.join(MACPKG, 'ShramkoGogglesLink-mac.spec'), encoding='utf-8') as f:
        spec = f.read()
    for needle in ("'entry.py'", "'ffmpeg'", "'adb'", "'libusb-1.0.dylib'", "'goggles-mods', 'dist'",
                   "'licenses'", "'goggles_link_mac'"):
        assert needle in spec, needle


def test_version_line():
    assert entry.version_line(('1.4.0', '1.4.0', 'abc1234')) == \
        'Shramko Goggles Link macOS 1.4.0 (core 1.4.0, abc1234)'


def test_build_info_file_wins_over_source(tmp_path):
    (tmp_path / 'build_info.txt').write_text('1.4.0 1.4.0 abc1234\n', encoding='utf-8')
    assert entry.build_info(str(tmp_path)) == ('1.4.0', '1.4.0', 'abc1234')
    assert entry.build_info(str(tmp_path / 'none')) == (pkgmeta.core_version(), pkgmeta.core_version(), 'source')


def test_main_version_prints_and_touches_nothing(capsys, monkeypatch):
    monkeypatch.setattr(entry, 'setup_env', lambda: pytest.fail('--version must not set up tools'))
    assert entry.main(['--version']) == 0
    assert capsys.readouterr().out.strip() == entry.version_line()


def _ok():
    return 'ok'


def _boom():
    raise RuntimeError('broken')


def test_selfcheck_exit_codes():
    lines = []
    assert entry.selfcheck([('a', _ok)], lambda: [], log=lines.append) == 3
    assert entry.selfcheck([('a', _ok)], lambda: ['bus 1 address 2 product 0x0020'], log=lines.append) == 0
    assert entry.selfcheck([('a', _ok), ('b', _boom)], lambda: pytest.fail('no list after a failure'),
                           log=lines.append) == 1
    assert any(ln.startswith('FAIL b: broken') for ln in lines)


def test_main_delegates_to_the_confirmed_mac_entry(monkeypatch):
    seen = {}

    class Fake:
        @staticmethod
        def main():
            seen['argv'] = list(sys.argv[1:])

    monkeypatch.setitem(sys.modules, 'goggles_link_mac', Fake)
    monkeypatch.setattr(entry, 'setup_env', lambda: None)
    monkeypatch.setattr(entry, 'libusb_backend', lambda: object())
    monkeypatch.setattr(sys, 'argv', ['shramko-goggles-link'])
    assert entry.main(['--source', 'test']) == 0
    assert seen['argv'] == ['--source', 'test']


def test_main_stops_before_the_mac_entry_without_libusb(monkeypatch):
    monkeypatch.setitem(sys.modules, 'goggles_link_mac', None)        # importing it would raise
    monkeypatch.setattr(entry, 'setup_env', lambda: None)
    monkeypatch.setattr(entry, 'libusb_backend', lambda: None)
    with pytest.raises(SystemExit, match='libusb'):
        entry.main([])


def test_entry_sends_nothing_to_a_device_itself():
    """The entry adds only --version/--selfcheck; device work stays in goggles_link_mac and its guards."""
    import ast
    with open(os.path.join(MACPKG, 'entry.py'), encoding='utf-8') as f:
        tree = ast.parse(f.read())
    called = {n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, 'id', '')
              for n in ast.walk(tree) if isinstance(n, ast.Call)}
    for banned in ('enable', 'deploy', 'shell', 'push', 'ctrl_transfer', 'write', 'open_device', 'reach_service_mode'):
        assert banned not in called, banned
    strings = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    assert 'shell' not in strings and 'devices' not in strings     # no adb command but `adb version`
