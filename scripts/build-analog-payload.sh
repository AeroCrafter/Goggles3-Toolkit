#!/usr/bin/env bash
# build-analog-payload.sh — rebuild the device-side analog payload from the
# vendored MIT sources in ThirdParty/OpenDJI.
#
# Toolchains (all optional at runtime; prebuilt/ already ships working binaries):
#   * clang        — Apple clang can compile for arm-none-eabi and aarch64-linux-gnu
#                    because the payload is freestanding (-nostdlib).
#   * rust-lld     — ships with the Rust toolchain; used as the cross linker.
#   * Android NDK  — only for the LD_PRELOAD UI mods (bionic). Set ANDROID_NDK,
#                    or pass NDK=/path/to/android-ndk-r27c.
#
# Outputs to ThirdParty/OpenDJI/prebuilt/ (loader + mods) and
# ThirdParty/OpenDJI/sdr/ (hook/ctl/daemon, where s2_ap_bringup.py looks).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENDOR="$ROOT/ThirdParty/OpenDJI"
PRE="$VENDOR/prebuilt"
SDR="$VENDOR/sdr"
mkdir -p "$PRE"

LLD="${RUST_LLD:-$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/lib/rustlib/aarch64-apple-darwin/bin/rust-lld}"
if [ ! -x "$LLD" ]; then
    LLD="$(find "$HOME/.rustup" -name rust-lld -type f 2>/dev/null | head -1 || true)"
fi
[ -x "$LLD" ] || { echo "rust-lld not found (set RUST_LLD=/path/to/rust-lld)" >&2; exit 1; }
RUST_LIB="$(dirname "$(dirname "$(dirname "$LLD")")")/../.."
# rust-lld links libLLVM.dylib next to the toolchain's lib dir.
export DYLD_LIBRARY_PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/lib:${DYLD_LIBRARY_PATH:-}"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "== Cortex-M7 Sparrow2 AP hook (arm-none-eabi) =="
CFLAGS_ARM="--target=arm-none-eabi -mcpu=cortex-m7 -mthumb -Os -ffreestanding -fno-builtin -nostdlib -Wall -Wextra"
clang $CFLAGS_ARM -DTARGET_G3_1400 -c "$SDR/s2_ap_hook.c" -o "$WORK/hook_g3.o"
"$LLD" -flavor gnu -T "$SDR/s2_ap_hook.ld" -o "$WORK/hook_g3.elf" "$WORK/hook_g3.o"
"$ROOT/recon/venv/bin/python" - "$WORK/hook_g3.elf" "$WORK/s2_ap_hook_g3.bin" <<'PY'
import sys, lief
elf = lief.parse(sys.argv[1])
sec = next(s for s in elf.sections if s.name == ".text")
open(sys.argv[2], "wb").write(bytes(sec.content))
print(f"   s2_ap_hook_g3.bin: {sec.size} bytes (entry {elf.entrypoint:#x})")
PY

echo "== E3T Linux aarch64 freestanding tools =="
CFLAGS_A64="--target=aarch64-linux-gnu -mcpu=cortex-a53 -fno-stack-protector -ffreestanding -fno-builtin -nostdlib -nostdinc"
clang $CFLAGS_A64 -O2 -Wall -Wextra -c "$SDR/s2_usb3_ctl.c" -o "$WORK/ctl.o"
"$LLD" -flavor gnu -static -o "$WORK/s2_usb3_ctl" "$WORK/ctl.o"

CFLAGS_A64_HDR="${CFLAGS_A64/ -nostdinc/}"
clang $CFLAGS_A64_HDR -O3 -Wall -Wextra -static -c "$SDR/s2_sdr_daemon.c" -o "$WORK/daemon.o"
clang $CFLAGS_A64_HDR -O3 -Wall -Wextra -static -c "$SDR/fm_cvbs_demod.c" -o "$WORK/fm.o"
"$LLD" -flavor gnu -static -o "$WORK/s2_sdr_daemon" "$WORK/daemon.o" "$WORK/fm.o"

# Synthetic CVBS self-test (host-verifiable on-device video path; no VTX needed)
clang $CFLAGS_A64_HDR -O2 -Wall -Wextra -static -I "$SDR" -c "$ROOT/tools/analog/selftest_cvbs.c" -o "$WORK/selftest.o"
"$LLD" -flavor gnu -static -o "$WORK/s2_cvbs_selftest" "$WORK/selftest.o" "$WORK/fm.o"

clang $CFLAGS_A64 -O2 -Wall -fno-builtin -c "$SDR/die-usb/die_probe.c" -o "$WORK/die_probe.o"
"$LLD" -flavor gnu -static --build-id=none -z noseparate-code -z max-page-size=4096 \
    -o "$WORK/die_probe" "$WORK/die_probe.o"

cp "$WORK/s2_ap_hook_g3.bin" "$SDR/s2_ap_hook_g3.bin"
cp "$WORK/s2_usb3_ctl" "$SDR/s2_usb3_ctl"
cp "$WORK/s2_sdr_daemon" "$SDR/s2_sdr_daemon"
cp "$WORK/s2_ap_hook_g3.bin" "$WORK/s2_usb3_ctl" "$WORK/s2_sdr_daemon" "$WORK/die_probe" "$WORK/s2_cvbs_selftest" "$PRE/"
chmod 755 "$PRE/s2_usb3_ctl" "$PRE/s2_sdr_daemon" "$PRE/die_probe"

echo "== Android aarch64 UI mods (bionic) =="
NDK="${NDK:-${ANDROID_NDK:-/tmp/android-ndk-r27c}}"
CC=""
if [ -d "$NDK" ]; then
    CC="$(ls -d "$NDK"/toolchains/llvm/prebuilt/*/bin/aarch64-linux-android28-clang 2>/dev/null | head -1 || true)"
fi
if [ -z "$CC" ]; then
    echo "   NDK not found — keeping prebuilt mods in $PRE"
else
    MODS_SRC="$VENDOR/mods"
    for spec in \
        "loader/loader.c:libodji_loader.so:-I$MODS_SRC" \
        "mods/menu-inject/menu_inject.c:mod_menu_inject.so:-I$MODS_SRC -DODJI_LOADER" \
        "mods/analog-menu/analog_menu.c:mod_analog_menu.so:-I$MODS_SRC" \
        "mods/sdr-view/sdr_view.c:mod_sdr_view.so:-I$MODS_SRC" \
        "mods/input-guard/input_guard.c:mod_input_guard.so:-I$MODS_SRC" \
        "mods/display-hook/display_hook.c:mod_display_hook.so:-I$MODS_SRC" \
        "mods/analog-switch/analog_switch.c:mod_analog_switch.so:-I$MODS_SRC -DODJI_LOADER" \
        "mods/selftest/selftest.c:mod_selftest.so:-I$MODS_SRC" \
        "mods/probe/probe.c:mod_probe.so:-I$MODS_SRC" \
        "mods/screencap/screencap.c:mod_screencap.so:-I$MODS_SRC" \
        "mods/keylog/keylog.c:mod_keylog.so:-I$MODS_SRC" \
        "mods/pushhook/pushhook.c:mod_pushhook.so:-I$MODS_SRC" \
        "mods/analog-overlay/analog_overlay.c:mod_analog_overlay.so:-I$MODS_SRC" \
        "mods/findds/findds.c:mod_findds.so:-I$MODS_SRC" \
        "mods/analog-ui/analog_ui.c:mod_analog_ui.so:-I$MODS_SRC" \
        "mods/switchopen/switchopen.c:mod_switchopen.so:-I$MODS_SRC" \
        "mods/mute/mute.c:mod_mute.so:-I$MODS_SRC" \
        "mods/lut/lut.c:mod_lut.so:-I$MODS_SRC" \
        "mods/keylog2/keylog2.c:mod_keylog2.so:-I$MODS_SRC" \
        "mods/capwatch/capwatch.c:mod_capwatch.so:-I$MODS_SRC" \
        "mods/mute2/mute2.c:mod_mute2.so:-I$MODS_SRC" \
        "mods/dsscan/dsscan.c:mod_dsscan.so:-I$MODS_SRC" \
        "mods/actprobe/actprobe.c:mod_actprobe.so:-I$MODS_SRC" \
        "mods/analog-row/analog_row.c:mod_analog_row.so:-I$MODS_SRC"; do
        src="${spec%%:*}"; rest="${spec#*:}"; out="${rest%%:*}"; extra="${rest#*:}"
        "$CC" -O2 -Wall -Wextra -fPIC -fvisibility=hidden $extra -shared \
            -o "$PRE/$out" "$MODS_SRC/$src"
        echo "   $out"
    done
fi

echo
echo "payload ready:"
ls -l "$PRE" | sed 's/^/  /'
