# PyInstaller spec of the macOS package (train M, lane m-a, beta). Built only on GitHub macOS runners
# by .github/workflows/macos.yml:
#   pyinstaller --noconfirm --clean --distpath build/dist --workpath build/work packaging/macos/ShramkoGogglesLink-mac.spec
# Inputs (environment): SHRAMKO_MAC_DEPS = folder with ffmpeg, adb, libusb-1.0.dylib (fetch_deps.py + the
# workflow's libusb step); SHRAMKO_COMMIT = short commit. Output: build/dist/ShramkoGogglesLink/ (onedir,
# console program shramko-goggles-link). PyInstaller signs every binary ad hoc (arm64 needs a signature).
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
import os
import sys

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'packaging', 'macos'))
import pkgmeta  # noqa: E402

DEPS = os.environ.get('SHRAMKO_MAC_DEPS') or os.path.join(ROOT, 'build', 'macos-deps')
COMMIT = os.environ.get('SHRAMKO_COMMIT') or 'local'
CORE = pkgmeta.core_version(ROOT)
PKG = CORE                      # beta: the package carries the core version

for _name in ('ffmpeg', 'adb', 'libusb-1.0.dylib'):
    if not os.path.isfile(os.path.join(DEPS, _name)):
        raise SystemExit(f'build stopped: {_name} missing in {DEPS} (run fetch_deps.py and the libusb step)')

INFO_DIR = os.path.join(ROOT, 'build', 'macos-info')
os.makedirs(INFO_DIR, exist_ok=True)
with open(os.path.join(INFO_DIR, 'build_info.txt'), 'w', encoding='utf-8') as _f:
    _f.write(f'{PKG} {CORE} {COMMIT}\n')

# In-repo modules mac/goggles_link_mac.py reaches, some imported inside functions.
hiddenimports = ['goggles_link_mac', '_paths', 'goggles_usb', 'deploy_goggles3', 'duml', 'deadman',
                 'device_profiles', 'notices', 'winpnp', 'eyepiece_pc', 'ep_protocol', 'annexb', 'flvdemux',
                 'latency', 'health', 'capture_base', 'capture_win', 'settings', 'autotune', 'gpu_probe',
                 'vr360', 'vr360.backend', 'pkgmeta']
hiddenimports += collect_submodules('usb')

a = Analysis(
    [os.path.join(ROOT, 'packaging', 'macos', 'entry.py')],
    pathex=[os.path.join(ROOT, 'orchestrator'), os.path.join(ROOT, 'eyepiece-pc'), os.path.join(ROOT, 'mac'),
            os.path.join(ROOT, 'packaging', 'macos')],
    binaries=[(os.path.join(DEPS, 'ffmpeg'), '.'), (os.path.join(DEPS, 'adb'), '.'),
              (os.path.join(DEPS, 'libusb-1.0.dylib'), '.')],
    datas=[(os.path.join(ROOT, 'goggles-mods', 'dist'), 'goggles-mods/dist'),
           (os.path.join(ROOT, 'packaging', 'licenses'), 'licenses'),
           (os.path.join(INFO_DIR, 'build_info.txt'), '.')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='shramko-goggles-link',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='ShramkoGogglesLink')
