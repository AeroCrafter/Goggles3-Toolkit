#!/bin/bash
# prepare-downloads.sh — stage the two public download files under dist/downloads/.
#
#   dist/downloads/AnalogRX-macOS.dmg     (built by scripts/package-dmg.sh)
#   dist/downloads/AnalogRX-Windows.exe   (Analog RX for Windows)
#   dist/downloads/SHA256SUMS             (sha256 for both files)
#
# Usage:
#   bash scripts/package-dmg.sh
#   bash scripts/prepare-downloads.sh [path-to-AnalogRX-Windows.exe]
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

win_src="${1:-$root/dist/preview/AnalogRX-Windows.exe}"
dmg_src="$root/dist/AnalogRX-macOS.dmg"
out="$root/dist/downloads"

[[ -f "$dmg_src" ]] || { echo "error: $dmg_src not built yet (run scripts/package-dmg.sh)" >&2; exit 1; }
[[ -f "$win_src" ]] || { echo "error: Analog RX for Windows not found: $win_src (pass it as the first argument)" >&2; exit 1; }

mkdir -p "$out"
cp -f "$dmg_src" "$out/AnalogRX-macOS.dmg"
cp -f "$win_src" "$out/AnalogRX-Windows.exe"

# Reference build with the Analog RX title and heading.
known_win="7b6240568f603619ba685e836f8a42c81e22a4b0ba1579071900f2f61e4ab6b4"
got_win="$(shasum -a 256 "$out/AnalogRX-Windows.exe" | cut -d' ' -f1)"
if [[ "$got_win" != "$known_win" ]]; then
    echo "warning: Analog RX for Windows differs from the reference build:" >&2
    echo "  expected $known_win" >&2
    echo "  actual   $got_win" >&2
fi

(
    cd "$out"
    shasum -a 256 AnalogRX-macOS.dmg AnalogRX-Windows.exe > SHA256SUMS
)

printf 'staged downloads in %s\n' "$out"
ls -lh "$out"
echo
cat "$out/SHA256SUMS"
