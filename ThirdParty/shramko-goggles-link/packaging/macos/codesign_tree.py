"""Ad-hoc re-sign and verify every framework and Mach-O file of the macOS package folder (issue #153).

Why: PyInstaller signs each binary in its cache and copies only the binary into the onedir folder, so
`_internal/Python.framework` arrived in the 1.4.0 zip with a bundle signature that expects
`Versions/<v>/_CodeSignature/CodeResources`, and without that file. Gatekeeper then calls the framework
"damaged" after "Open Anyway". CI checked only the main program, so it went out unnoticed.

`sign`   seals the finished folder inside-out, ad hoc (`codesign --force --sign -`): loose libraries and
         programs first (deepest first), then each framework version (nested frameworks before the one
         that holds them), the main program last. No `--deep`: every item is signed by itself.
`verify` runs `codesign --verify --strict` on every one of them and on each framework folder (the path
         Gatekeeper checks), prints every failure, and exits 1 if any fails, if no Mach-O file was found,
         or if a framework named with --require is absent.

    python -X utf8 packaging/macos/codesign_tree.py sign   <folder> --main shramko-goggles-link
    python -X utf8 packaging/macos/codesign_tree.py verify <folder> --main shramko-goggles-link --require Python.framework

The real `codesign` runs only on macOS; the folder walk and the order are plain Python, tested on every OS
(tests/test_mac_codesign.py). Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import os
import struct
import subprocess
import sys

THIN_MAGICS = {b'\xfe\xed\xfa\xce', b'\xfe\xed\xfa\xcf', b'\xce\xfa\xed\xfe', b'\xcf\xfa\xed\xfe'}
FAT_MAGICS = {b'\xca\xfe\xba\xbe', b'\xca\xfe\xba\xbf'}

SIGN = ['codesign', '--force', '--sign', '-', '--timestamp=none']
VERIFY = ['codesign', '--verify', '--strict', '--verbose=2']


def is_macho(path):
    """True for a thin or universal Mach-O file. A Java class file shares the universal magic; its second
    word (class file version, 45 or more) tells them apart from a real arch count."""
    try:
        with open(path, 'rb') as f:
            head = f.read(8)
    except OSError:
        return False
    if head[:4] in THIN_MAGICS:
        return True
    if head[:4] in FAT_MAGICS and len(head) == 8:
        return 0 < struct.unpack('>I', head[4:8])[0] < 30
    return False


def _depth(path):
    return os.path.normpath(path).count(os.sep)


def _real_dir(path):
    return os.path.isdir(path) and not os.path.islink(path)


def framework_seals(fw):
    """(seal targets, main binaries) of one framework folder: each real `Versions/<v>` of a versioned
    framework, else the framework folder itself."""
    stem = os.path.basename(fw)[:-len('.framework')]
    versions = os.path.join(fw, 'Versions')
    if _real_dir(versions):
        targets = [os.path.join(versions, v) for v in sorted(os.listdir(versions))
                   if _real_dir(os.path.join(versions, v))]
    else:
        targets = [fw]
    return targets, [os.path.join(t, stem) for t in targets]


def plan(folder, main):
    """What to sign, in order: {'files', 'frameworks', 'seals', 'main'}. Symlinks are never followed or
    signed (the framework's `Current`, `Python`, `Resources` links and `_internal/Python` stay links)."""
    folder = os.path.abspath(folder)
    main_path = os.path.join(folder, main)
    if not os.path.isfile(main_path) or os.path.islink(main_path) or not is_macho(main_path):
        raise SystemExit(f'codesign_tree: main program {main_path} is missing or not a Mach-O file')
    frameworks, files = [], []
    for root, dirs, names in os.walk(folder, followlinks=False):
        for d in dirs:
            p = os.path.join(root, d)
            if d.endswith('.framework') and not os.path.islink(p):
                frameworks.append(p)
        for n in names:
            p = os.path.join(root, n)
            if not os.path.islink(p) and os.path.isfile(p) and is_macho(p):
                files.append(p)
    seals, bundle_mains = [], set()
    for fw in frameworks:
        targets, mains = framework_seals(fw)
        seals += targets
        bundle_mains.update(os.path.normcase(m) for m in mains)
    loose = [p for p in files
             if os.path.normcase(p) not in bundle_mains and os.path.normcase(p) != os.path.normcase(main_path)]
    deepest_first = lambda p: (-_depth(p), p)  # noqa: E731
    return {'files': sorted(loose, key=deepest_first), 'frameworks': sorted(frameworks, key=deepest_first),
            'seals': sorted(seals, key=deepest_first), 'main': main_path}


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, errors='replace')
    return r.returncode, (r.stdout + r.stderr).strip()


def sign(folder, main, run=_run, out=print):
    p = plan(folder, main)
    order = p['files'] + p['seals'] + [p['main']]
    if sys.platform == 'darwin' and run is _run:
        rc, text = run(['xattr', '-cr', os.path.abspath(folder)])   # Finder info / forks break --strict
        if rc:
            out(f'xattr -cr: exit {rc}: {text[-300:]}')
    for item in order:
        rc, text = run(SIGN + [item])
        if rc:
            out(f'SIGN FAILED {os.path.relpath(item, folder)}: {text[-600:]}')
            return 1
    out(f'codesign sign: {len(p["files"])} libraries/programs, {len(p["seals"])} framework version(s), '
        f'main program last; {len(order)} items, inside-out, ad hoc, no --deep')
    return 0


def verify(folder, main, require=(), run=_run, out=print):
    p = plan(folder, main)
    items = p['files'] + p['seals'] + p['frameworks'] + [p['main']]
    failed = []
    for item in items:
        rc, text = run(VERIFY + [item])
        if rc:
            failed.append(item)
            out(f'FAIL {os.path.relpath(item, folder)}: {text[-600:]}')
    names = sorted({os.path.basename(f) for f in p['frameworks']})
    missing = [r for r in require if r not in names]
    out(f'frameworks: {", ".join(os.path.relpath(f, folder) for f in p["frameworks"]) or "none"}')
    out(f'codesign --verify --strict: {len(items)} checked ({len(p["files"])} libraries/programs, '
        f'{len(p["seals"])} framework version(s), {len(p["frameworks"])} framework(s), main), '
        f'{len(failed)} failed')
    if missing:
        out(f'FAIL required framework(s) not found: {", ".join(missing)}')
    if not p['files'] and not p['frameworks']:
        out('FAIL nothing but the main program found: wrong folder?')
        return 1
    return 1 if failed or missing else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    ap.add_argument('mode', choices=('sign', 'verify'))
    ap.add_argument('folder')
    ap.add_argument('--main', required=True, help='main program, relative to the folder')
    ap.add_argument('--require', action='append', default=[], help='framework that must be present')
    a = ap.parse_args(argv)
    if sys.platform != 'darwin':
        print('codesign_tree: codesign exists only on macOS', file=sys.stderr)
        return 2
    if a.mode == 'sign':
        return sign(a.folder, a.main)
    return verify(a.folder, a.main, a.require)


if __name__ == '__main__':
    sys.exit(main())
