#!/bin/bash
# Compile the native capture helper (ScreenCaptureKit + VideoToolbox). Needs the Swift compiler from
# Apple's Command Line Tools (xcode-select --install) or Xcode. Usage: build.sh [output path]
# The helper is optional: without it the app uses its ffmpeg pipelines.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-$HERE/sgl-capture}"

xcrun -f swiftc >/dev/null 2>&1 || { echo "no Swift compiler (run: xcode-select --install)"; exit 1; }
SDK="$(xcrun --sdk macosx --show-sdk-path 2>/dev/null || true)"
if [ -z "$SDK" ] || [ ! -d "$SDK" ]; then
  echo "the macOS SDK was not found. Apple's developer tools look incomplete or out of date:"
  echo "  developer tools folder: $(xcode-select -p 2>/dev/null || echo none)"
  echo "  fix: install the Command Line Tools update in System Settings > General > Software Update,"
  echo "       or reinstall the Command Line Tools as Apple describes: https://developer.apple.com/documentation/xcode/installing-the-command-line-tools/"
  exit 1
fi

# Built for macOS 13 and newer, so an app built on a recent system also runs on older Macs.
# (On macOS 12 and older the helper does not start and the app uses its ffmpeg pipelines.)
TARGET="$(uname -m)-apple-macos13.0"
echo "swiftc: $(xcrun swiftc --version 2>&1 | head -1)"
echo "sdk:    $SDK"
xcrun swiftc -O -sdk "$SDK" -target "$TARGET" -o "$OUT" "$HERE/sgl-capture.swift"
chmod 755 "$OUT"
echo "built $OUT"
