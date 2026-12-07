#!/bin/bash
# Build the goggles-side Eyepiece receiver from natartos PR #5 sources using the
# Android NDK clang on Windows. Output: dist/ (loader + overlay hook + bridge).
#
#   SRC  = optional: your own natartos source tree (built as is, no patches).
#          Default: a clean copy of the pinned commit f51ba1d plus every
#          patches/natartos-f51ba1d-fixes/*.patch, applied in name order.
#   NDK  = Android NDK r26d for Windows (the committed dist/ is known for r26d only)
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
UPSTREAM="${UPSTREAM:-/c/dev/_upstream/natartos}"
PIN=f51ba1de3c288e4bd931928750f281b464577c9e
FIXES="$HERE/patches/natartos-f51ba1d-fixes"
if [ -z "${SRC:-}" ]; then
  [ "$(git -C "$UPSTREAM" rev-parse "$PIN^{commit}" 2>/dev/null)" = "$PIN" ] || { echo "build: $UPSTREAM has no commit $PIN (run scripts/fetch_upstreams.ps1)" >&2; exit 1; }
  SRC="$(mktemp -d)"
  trap 'rm -rf "$SRC"' EXIT
  git init -q "$SRC"
  git -c core.autocrlf=false -C "$UPSTREAM" archive --format=tar "$PIN" | tar -x -C "$SRC"
  echo "== patches on clean $PIN =="
  for p in "$FIXES"/*.patch; do
    git -C "$SRC" apply --check "$p" || { echo "build: patch $(basename "$p") does not apply to $PIN; nothing built" >&2; exit 1; }
    git -C "$SRC" apply "$p"
    echo "applied $(basename "$p")"
  done
else
  echo "== SRC override: $SRC (no patches applied) =="
fi
NDKBIN="${NDKBIN:-/c/dev/_tools/android-ndk-r26d/toolchains/llvm/prebuilt/windows-x86_64/bin}"
OUT="${OUT:-$HERE/dist}"
CLANG="$NDKBIN/aarch64-linux-android28-clang.cmd"
STRIP="$NDKBIN/llvm-strip.exe"
mkdir -p "$OUT"

MOD_CFLAGS="-shared -fPIC -O2 -fno-builtin -nostdlib -I$SRC/include -I$SRC/mods"
BR="$SRC/mods/eyepiece/bridge"

echo "== loader =="
"$CLANG" $MOD_CFLAGS -Wl,-soname,natartos_loader.so -o "$OUT/natartos_loader.so" "$SRC/src/natartos_loader.c"

echo "== hook_overlay =="
"$CLANG" $MOD_CFLAGS -Wl,-soname,hook_overlay.so -o "$OUT/hook_overlay.so" "$SRC/mods/overlay/mod.c"

echo "== hook_menu =="
"$CLANG" $MOD_CFLAGS -Wl,-soname,hook_menu.so -o "$OUT/hook_menu.so" "$SRC/mods/menu/mod.c"

echo "== mod_zuim_eyepiece =="
"$CLANG" $MOD_CFLAGS -Wl,-soname,mod_zuim_eyepiece.so -o "$OUT/mod_zuim_eyepiece.so" "$SRC/mods/eyepiece/mod.c"

echo "== eyepiece_bridge =="
"$CLANG" -O2 -Wall -Wextra -Wno-unused-parameter -std=gnu11 \
  -ffunction-sections -fdata-sections -Wl,--gc-sections \
  -o "$OUT/eyepiece_bridge" \
  "$BR/eyepiece_bridge.c" "$BR/swdec.c" "$BR/hwdec.c" "$BR/dispout.c" \
  "$BR/yuv2fb.c" "$BR/fbout.c" "$BR/fbtext.c" "$BR/headtrack.c" \
  -ldl -lm
"$STRIP" "$OUT/eyepiece_bridge" 2>/dev/null || true

echo "== dist =="
ls -la "$OUT"
cd "$OUT" && ls | grep -v "^SHA256SUMS.txt$" | xargs sha256sum | tee SHA256SUMS.txt
