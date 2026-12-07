#!/bin/sh
# install_plugin.sh — persistent "analog plugin" installer for DJI Goggles 3 (fw1600).
#
# Installs the ODJI payload into /system/odji and injects it into the init-launched
# stock dji_glasses UI by adding setenv lines to /system/etc/init/dji_glasses.rc.
# Requires: goggles in ADB mode, root, /system writable (verity disabled + remount).
#
# Usage:
#   tools/flash/install_plugin.sh --disable-verity   # run once, then power-cycle goggles
#   tools/flash/install_plugin.sh                    # install payload + rc patch
#   tools/flash/install_plugin.sh --verify           # check installation state
set -eu
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
ADB="${ADB:-adb}"
SYS_ODJI=/system/odji
RC=/system/etc/init/dji_glasses.rc
PRE="$ROOT/ThirdParty/OpenDJI/prebuilt"

say() { printf '%s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

"$ADB" devices | grep -q "e3t_zv902" || die "goggles not in ADB mode"
"$ADB" shell 'id' | grep -q "uid=0" || die "no root shell"

case "${1:-}" in
  --disable-verity)
    say "Disabling dm-verity (requires one reboot afterwards)..."
    "$ADB" disable-verity || die "adb disable-verity failed"
    say "OK. Now power-cycle the goggles, re-enable ADB, then run this script without arguments."
    exit 0
    ;;
  --verify)
    "$ADB" shell "ls -l $SYS_ODJI/libodji_loader.so $SYS_ODJI/mods/mod_analog_switch.so 2>/dev/null; grep -n ODJI $RC 2>/dev/null" || true
    "$ADB" shell 'getprop dji.glasses_service; pidof dji_glasses' || true
    exit 0
    ;;
esac

# 1) is /system writable?
if ! "$ADB" shell "touch $RC.tmp 2>/dev/null && rm -f $RC.tmp" >/dev/null 2>&1; then
  say "system not writable; trying adb remount..."
  "$ADB" remount >/dev/null 2>&1 || true
  "$ADB" shell "mount -o rw,remount /system" >/dev/null 2>&1 || true
  "$ADB" shell "touch $RC.tmp 2>/dev/null && rm -f $RC.tmp" >/dev/null 2>&1 \
    || die "system remains read-only; run --disable-verity, power-cycle, re-enable ADB, then retry"
fi

say "Installing payload to $SYS_ODJI ..."
"$ADB" shell "mkdir -p $SYS_ODJI/mods"
for f in libodji_loader.so s2_usb3_ctl s2_sdr_daemon die_probe s2_ap_hook_g3.bin; do
  "$ADB" push "$PRE/$f" "$SYS_ODJI/$f" >/dev/null || die "push $f failed"
done
for f in "$PRE"/mod_*.so; do
  "$ADB" push "$f" "$SYS_ODJI/mods/" >/dev/null || die "push $(basename "$f") failed"
done
"$ADB" shell "chmod 755 $SYS_ODJI/s2_usb3_ctl $SYS_ODJI/s2_sdr_daemon $SYS_ODJI/die_probe; chmod 644 $SYS_ODJI/libodji_loader.so $SYS_ODJI/mods/*.so"

# 2) patch dji_glasses.rc (idempotent; keep a backup)
say "Patching $RC ..."
"$ADB" shell "
  cp -n $RC $RC.orig 2>/dev/null || true
  grep -q 'ODJI_MODS_DIR' $RC || cat >> $RC <<'RC'

on property:dji.glasses_service=1
    setenv ODJI_MODS_DIR /system/odji/mods
    setenv LD_PRELOAD /system/odji/libodji_loader.so /system/odji/mods/mod_display_hook.so
RC
"
"$ADB" shell "chmod 644 $RC"

say "Installed. Power-cycle the goggles: stock UI will start with the ODJI mods."
say "Verify after reboot with: tools/flash/install_plugin.sh --verify"
