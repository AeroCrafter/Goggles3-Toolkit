#!/bin/sh
# verify_backup.sh — check ~/goggles-backup against manifest.json before flashing.
# Usage: tools/flash/verify_backup.sh [backup-dir]
set -eu
DIR="${1:-$HOME/goggles-backup}"
PYTHON="${PYTHON:-python3}"
"$PYTHON" - "$DIR" <<'PY'
import hashlib, json, os, sys, time
d = sys.argv[1]
man = json.load(open(os.path.join(d, "manifest.json")))
parts = man["partitions"]
t0 = time.time(); ok = 0; bad = []
for name, meta in parts.items():
    p = os.path.join(d, name + ".img")
    if not os.path.exists(p):
        print(f"{name}: MISSING"); bad.append(name); continue
    h = hashlib.sha256(); n = 0
    with open(p, "rb") as f:
        while True:
            b = f.read(1024 * 1024)
            if not b: break
            h.update(b); n += len(b)
    if n != meta["size"] or h.hexdigest() != meta["sha256"]:
        print(f"{name}: MISMATCH size {n}/{meta['size']} sha {h.hexdigest()[:16]}")
        bad.append(name)
    else:
        print(f"{name}: ok")
        ok += 1
print(f"\n{ok}/{len(parts)} ok, bad={bad}, elapsed={time.time()-t0:.1f}s")
print("note: *_2 entries are the other A/B slot, so their hashes differ by design.")
sys.exit(0 if not bad else 1)
PY
