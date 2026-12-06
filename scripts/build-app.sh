#!/bin/bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
swift build -c release
bin="$(swift build -c release --show-bin-path)"

dist="$root/dist"
mkdir -p "$dist"
stage="$(mktemp -d "$dist/.goggles3.XXXXXXXX")"
trap 'rm -rf "$stage"' EXIT
app="$stage/Goggles3 Toolkit.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"

install -m 755 "$bin/Goggles3Toolkit" "$app/Contents/MacOS/Goggles3Toolkit"
install -m 755 "$bin/g3-usb-receiver" "$app/Contents/MacOS/g3-usb-receiver"
bash scripts/build-decoder.sh "$app/Contents/MacOS/g3-video-decoder" "$app/Contents/Resources/FFmpeg"
install -m 644 Packaging/Info.plist "$app/Contents/Info.plist"
install -m 644 ThirdParty/Goggle3LiveView.LICENSE "$app/Contents/Resources/Goggle3LiveView.LICENSE"

plutil -lint "$app/Contents/Info.plist"
codesign --force --sign - "$app/Contents/MacOS/g3-usb-receiver"
codesign --force --sign - "$app/Contents/MacOS/g3-video-decoder"
codesign --force --sign - "$app"
codesign --verify --strict --deep "$app"

destination="$dist/Goggles3 Toolkit.app"
if [[ -e "$destination" ]]; then
    mv "$destination" "$stage/previous.app"
fi
if ! mv "$app" "$destination"; then
    if [[ -e "$stage/previous.app" ]]; then
        mv "$stage/previous.app" "$destination"
    fi
    exit 1
fi
printf '%s\n' "$destination"
