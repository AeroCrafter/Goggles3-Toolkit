"""The shipped receiver is built from the pinned source plus the fixes patches."""
import hashlib
import re
from pathlib import Path

MODS = Path(__file__).resolve().parent.parent / "goggles-mods"
FIXES = MODS / "patches" / "natartos-f51ba1d-fixes"
DIST = MODS / "dist"


def _patches():
    found = sorted(FIXES.glob("*.patch"))
    assert found, "no patches in the fixes folder"
    return found


def test_every_patch_is_in_readme_and_build_script():
    readme = (FIXES / "README.md").read_text(encoding="utf-8")
    script = (MODS / "build.sh").read_text(encoding="utf-8")
    assert "patches/natartos-f51ba1d-fixes" in script
    assert "*.patch" in script
    assert "apply --check" in script
    for p in _patches():
        assert p.name in readme, p.name


def test_sha256sums_match_dist():
    lines = (DIST / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    listed = {}
    for line in lines:
        if line.strip():
            digest, name = line.split(None, 1)
            listed[name.lstrip("*").strip()] = digest
    files = {f.name for f in DIST.iterdir() if f.is_file() and f.name != "SHA256SUMS.txt"}
    assert set(listed) == files
    for name, digest in listed.items():
        assert hashlib.sha256((DIST / name).read_bytes()).hexdigest() == digest, name


def test_bridge_hash_equals_fixes_readme():
    readme = (FIXES / "README.md").read_text(encoding="utf-8")
    recorded = re.search(r"eyepiece_bridge.{0,200}?([0-9a-f]{64})", readme, re.S)
    recorded = recorded or re.search(r"SHA-256 `([0-9a-f]{64})`", readme)
    assert recorded, "no hash in the fixes README"
    sums = (DIST / "SHA256SUMS.txt").read_text(encoding="utf-8")
    m = re.search(r"([0-9a-f]{64}) \*eyepiece_bridge$", sums, re.M)
    assert m and m.group(1) == recorded.group(1)
