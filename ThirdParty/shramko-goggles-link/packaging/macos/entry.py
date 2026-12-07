"""Entry of the macOS package (train M, lane m-a, beta of 2026-12-04).

    shramko-goggles-link --version     Shramko Goggles Link macOS <pkg> (core <core>, <commit>)
    shramko-goggles-link --selfcheck   no device is opened or changed; exit 0 = all OK and a DJI device
                                       is on USB, 3 = all OK and no DJI device, 1 = a check failed
    shramko-goggles-link [args]        mac/goggles_link_mac.py main() unchanged (the code people run
                                       from source and confirmed on Goggles 3)

Goggles-3-only refusal is in the shared layers that main() calls (lane status, stage A2):
goggles_usb.Goggles.enable() sends the enable plan only to a link classified zv902, Adb.find_goggles()
binds only e3t_zv902, deploy_goggles3.deploy() starts with model_gate(). This file adds nothing that
talks to a device beyond reading the USB device list in --selfcheck.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import os
import subprocess
import sys

FROZEN = bool(getattr(sys, 'frozen', False))
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
BASE = getattr(sys, '_MEIPASS', ROOT) if FROZEN else ROOT
BUILD_INFO = 'build_info.txt'          # written by the spec at build time: "<pkg version> <core version> <commit>"
DJI_VID = 0x2CA3

if not FROZEN:
    for _p in (os.path.join(ROOT, 'orchestrator'), os.path.join(ROOT, 'eyepiece-pc'), os.path.join(ROOT, 'mac'), HERE):
        if _p not in sys.path:
            sys.path.insert(0, _p)


def build_info(base=BASE):
    """(package version, core version, commit). Frozen: from build_info.txt; source tree: the launcher's
    __version__ and 'source'."""
    path = os.path.join(base, BUILD_INFO)
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            parts = f.read().split()
        if len(parts) == 3:
            return tuple(parts)
        raise SystemExit(f'{BUILD_INFO} is damaged: {parts!r}')
    import pkgmeta
    v = pkgmeta.core_version()
    return v, v, 'source'


def version_line(info=None):
    pkg, core, commit = info or build_info()
    return f'Shramko Goggles Link macOS {pkg} (core {core}, {commit})'


def tool(name):
    """Bundled tool path when frozen, else None (the source tree keeps its own search)."""
    return os.path.join(BASE, name) if FROZEN else None


def setup_env():
    """Point the shared code at the bundled ffmpeg and adb (it looks at SHRAMKO_FFMPEG / SHRAMKO_ADB);
    a value the user set is kept."""
    for env, name in (('SHRAMKO_FFMPEG', 'ffmpeg'), ('SHRAMKO_ADB', 'adb')):
        path = tool(name)
        if path and not os.environ.get(env):
            os.environ[env] = path


def libusb_backend():
    """PyUSB libusb1 backend on the bundled dylib (frozen) or the system one (source). PyUSB keeps the
    loaded library, so goggles_usb's later default lookups get the same one. None if it does not load."""
    import usb.backend.libusb1 as libusb1
    lib = tool('libusb-1.0.dylib')
    if lib:
        return libusb1.get_backend(find_library=lambda _name: lib)
    return libusb1.get_backend()


def _out(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
    if r.returncode:
        raise RuntimeError(f'{os.path.basename(cmd[0])} exited {r.returncode}: {(r.stderr or r.stdout)[-300:]}')
    return r.stdout


def check_ffmpeg():
    exe = os.environ.get('SHRAMKO_FFMPEG') or 'ffmpeg'
    first = _out([exe, '-hide_banner', '-version']).splitlines()[0]
    enc = _out([exe, '-hide_banner', '-encoders'])
    dev = _out([exe, '-hide_banner', '-devices'])
    missing = [n for n, text in (('libx264', enc), ('h264_videotoolbox', enc), ('avfoundation', dev))
               if n not in text]
    if missing:
        raise RuntimeError('ffmpeg lacks ' + ', '.join(missing))
    return first


def check_adb():
    exe = os.environ.get('SHRAMKO_ADB') or 'adb'
    return _out([exe, 'version']).splitlines()[0]          # prints the version; does not start the server


def check_receiver():
    import deploy_goggles3
    return '%d files match SHA256SUMS.txt' % len(deploy_goggles3.verify_dist())


def check_libusb():
    if libusb_backend() is None:
        raise RuntimeError('libusb-1.0 did not load')
    return 'libusb-1.0 loaded'


CHECKS = (('ffmpeg', check_ffmpeg), ('adb', check_adb), ('receiver files', check_receiver),
          ('libusb', check_libusb))


def dji_devices():
    """Bus/address of every DJI USB device: the device list only, nothing is opened or sent."""
    import usb.core
    be = libusb_backend()
    found = usb.core.find(find_all=True, idVendor=DJI_VID, backend=be) or []
    return ['bus %s address %s product 0x%04x' % (d.bus, d.address, d.idProduct) for d in found]


def selfcheck(checks=CHECKS, devices=dji_devices, log=print):
    """1 if a check failed, else 3 with no DJI device on USB, else 0."""
    log(version_line())
    failed = 0
    for name, fn in checks:
        try:
            log(f'OK   {name}: {fn()}')
        except Exception as e:  # noqa: BLE001  (every failure is a line, then exit 1)
            failed += 1
            log(f'FAIL {name}: {e}')
    if failed:
        log(f'self-check: {failed} check(s) failed')
        return 1
    try:
        found = devices()
    except Exception as e:  # noqa: BLE001
        log(f'FAIL USB device list: {e}')
        return 1
    for d in found:
        log(f'DJI device on USB: {d} (not opened)')
    if not found:
        log('self-check: all OK, no DJI device on USB (exit 3)')
        return 3
    log('self-check: all OK')
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if '--version' in argv:
        print(version_line(), flush=True)
        return 0
    setup_env()
    if '--selfcheck' in argv:
        return selfcheck()
    if libusb_backend() is None:
        raise SystemExit('libusb-1.0 did not load; the package is damaged, download it again')
    import goggles_link_mac
    sys.argv = [sys.argv[0], *argv]
    return goggles_link_mac.main() or 0


if __name__ == '__main__':
    sys.exit(main())
