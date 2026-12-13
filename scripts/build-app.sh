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

# --- G3 internal-SDR analog payload (vendored MIT OpenDJI + native DUML helper) ---
analog="$app/Contents/Resources/analog"
mkdir -p "$analog/sdr" "$analog/prebuilt" "$analog/themes" "$analog/device"
install -m 755 "$bin/g3-duml-adb" "$analog/g3-duml-adb"
install -m 755 ThirdParty/OpenDJI/prebuilt/die_probe "$analog/prebuilt/die_probe"
install -m 755 ThirdParty/OpenDJI/prebuilt/s2_usb3_ctl "$analog/prebuilt/s2_usb3_ctl"
install -m 755 ThirdParty/OpenDJI/prebuilt/s2_sdr_daemon "$analog/prebuilt/s2_sdr_daemon"
install -m 644 ThirdParty/OpenDJI/prebuilt/libodji_loader.so "$analog/prebuilt/"
install -m 644 ThirdParty/OpenDJI/prebuilt/libodji_pathfix.so "$analog/prebuilt/"
install -m 755 tools/device/selinux_permissive.py "$analog/device/"
install -m 755 tools/device/odji_inject.sh "$analog/device/"

# --- 商店（fivasystem.top） "Analog RX" plugin payload (persistent visor runtime, see NOTICE) ---
plugin="$analog/plugin"
mkdir -p "$plugin"
rsync -a --delete ThirdParty/AnalogRX-Plugin/ "$plugin/"
chmod 755 "$plugin/scripts/device_install.sh" "$plugin/payload/opkg"

# --- Shramko Goggles Link (AGPL-3.0) reverse-cast pipeline (PC screen -> goggles) ---
shramko="$app/Contents/Resources/shramko"
mkdir -p "$shramko"
rsync -a --delete --exclude .git --exclude .venv \
    ThirdParty/shramko-goggles-link/ "$shramko/"
# Ship the pyusb venv too: resolve .venv/bin/python symlinks with -L, otherwise
# codesign rejects the app bundle ("invalid destination for symbolic link").
if [ -d ThirdParty/shramko-goggles-link/.venv ]; then
    rsync -aL --delete ThirdParty/shramko-goggles-link/.venv/ "$shramko/.venv/"
fi
install -m 644 ThirdParty/OpenDJI/prebuilt/mod_*.so "$analog/prebuilt/"
install -m 755 Packaging/gps_keeper.sh "$analog/gps_keeper.sh"
install -m 644 ThirdParty/OpenDJI/prebuilt/s2_ap_hook_g3.bin "$analog/prebuilt/"
install -m 644 ThirdParty/OpenDJI/sdr/s2_ap_bringup.py "$analog/sdr/"
install -m 644 ThirdParty/OpenDJI/sdr/sparrow2_lk_dump.py "$analog/sdr/"
install -m 644 ThirdParty/OpenDJI/prebuilt/s2_ap_hook_g3.bin "$analog/sdr/"
install -m 755 ThirdParty/OpenDJI/prebuilt/s2_usb3_ctl "$analog/sdr/"
cp -R ThirdParty/OpenDJI/mods/mods/analog-menu/themes/. "$analog/themes/"
install -m 644 ThirdParty/OpenDJI/LICENSE "$analog/OpenDJI-LICENSE"
install -m 644 ThirdParty/OpenDJI/VENDOR-NOTES.md "$analog/OpenDJI-VENDOR-NOTES.md"
adb_src="$(command -v adb || true)"
if [[ -z "$adb_src" ]]; then
    for candidate in /opt/homebrew/bin/adb /usr/local/bin/adb "$HOME/Library/Android/sdk/platform-tools/adb"; do
        if [[ -x "$candidate" ]]; then adb_src="$candidate"; break; fi
    done
fi
if [[ -n "$adb_src" ]]; then
    adb_real="$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$adb_src")"
    if lipo -thin arm64 "$adb_real" -output "$analog/adb" 2>/dev/null; then :; else
        install -m 755 "$adb_real" "$analog/adb"
    fi
    chmod 755 "$analog/adb"
    if [[ -f "$(dirname "$adb_real")/NOTICE.txt" ]]; then
        install -m 644 "$(dirname "$adb_real")/NOTICE.txt" "$analog/adb-NOTICE.txt"
    fi
else
    echo "warning: adb not found; the analog installer will report missing resources" >&2
fi

plutil -lint "$app/Contents/Info.plist"
codesign --force --sign - "$app/Contents/MacOS/g3-usb-receiver"
codesign --force --sign - "$app/Contents/MacOS/g3-video-decoder"
codesign --force --sign - "$analog/g3-duml-adb"
[[ -f "$analog/adb" ]] && codesign --force --sign - "$analog/adb"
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
