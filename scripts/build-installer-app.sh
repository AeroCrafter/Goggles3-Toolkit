#!/bin/bash
# build-installer-app.sh — build "Analog RX Installer.app" (macOS download artifact).
#
# The installer only needs the plugin payload + adb + the native DUML helper, so it
# ships without the video pipeline (much smaller than Goggles3 Toolkit.app).
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

swift build -c release --product AnalogRXInstaller
bin="$(swift build -c release --show-bin-path)"

dist="$root/dist"
mkdir -p "$dist"
stage="$(mktemp -d "$dist/.analogrx.XXXXXXXX")"
trap 'rm -rf "$stage"' EXIT

app="$stage/Analog RX Installer.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/analog/device" "$app/Contents/Resources/analog/plugin"

install -m 755 "$bin/AnalogRXInstaller" "$app/Contents/MacOS/AnalogRXInstaller"
install -m 644 Packaging/AnalogRX-Installer-Info.plist "$app/Contents/Info.plist"
install -m 644 Packaging/AnalogRX.icns "$app/Contents/Resources/AnalogRX.icns"
install -m 755 "$bin/g3-duml-adb" "$app/Contents/Resources/analog/g3-duml-adb"
install -m 755 tools/device/selinux_permissive.py "$app/Contents/Resources/analog/device/selinux_permissive.py"

# Plugin payload (same vendored tree the App installs; integrity is checked at runtime
# against manifest.sha256 before anything is pushed to the goggles).
rsync -a --delete ThirdParty/AnalogRX-Plugin/ "$app/Contents/Resources/analog/plugin/"
chmod 755 "$app/Contents/Resources/analog/plugin/scripts/device_install.sh" \
          "$app/Contents/Resources/analog/plugin/payload/opkg"

# adb (platform-tools, arm64 slice) — same resolution order as build-app.sh.
adb_src="$(command -v adb || true)"
if [[ -z "$adb_src" ]]; then
    for candidate in /opt/homebrew/bin/adb /usr/local/bin/adb "$HOME/Library/Android/sdk/platform-tools/adb"; do
        if [[ -x "$candidate" ]]; then adb_src="$candidate"; break; fi
    done
fi
if [[ -z "$adb_src" ]]; then
    echo "error: adb not found (brew install --cask android-platform-tools)" >&2
    exit 1
fi
adb_real="$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$adb_src")"
if ! lipo -thin arm64 "$adb_real" -output "$app/Contents/Resources/analog/adb" 2>/dev/null; then
    install -m 755 "$adb_real" "$app/Contents/Resources/analog/adb"
fi
chmod 755 "$app/Contents/Resources/analog/adb"
if [[ -f "$(dirname "$adb_real")/NOTICE.txt" ]]; then
    install -m 644 "$(dirname "$adb_real")/NOTICE.txt" "$app/Contents/Resources/analog/adb-NOTICE.txt"
fi

plutil -lint "$app/Contents/Info.plist"
codesign --force --sign - "$app/Contents/Resources/analog/g3-duml-adb"
codesign --force --sign - "$app/Contents/Resources/analog/adb"
codesign --force --sign - "$app"
codesign --verify --strict --deep "$app"

destination="$dist/Analog RX Installer.app"
rm -rf "$destination"
mv "$app" "$destination"
printf '%s\n' "$destination"
du -sh "$destination"
