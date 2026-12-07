#!/bin/sh
# install_plugin.sh — persistent "analog plugin" installer for DJI Goggles 3 (fw1600).
#
# Installs the ODJI payload into /system/odji and injects it into the init-launched
# stock dji_glasses UI by executing the wrapper /system/odji/odji_ui.sh (which sets
# LD_PRELOAD/ODJI_MODS_DIR and execs the real binary).  The wrapper avoids the
# invalid "setenv inside on property:" form and keeps the rc edit to one line.
#
# Requires: goggles in ADB mode, root, /system writable (verity disabled + remount).
#
# Usage:
#   tools/flash/install_plugin.sh --disable-verity   # run once, then power-cycle goggles
#   tools/flash/install_plugin.sh                    # install payload + rc patch
#   tools/flash/install_plugin.sh --verify           # check installation state
#
# Known limitation: the Sparrow2 AP hook is volatile.  This script persists the
# UI mods / stock ANALOG row only; after a cold boot the SDR bringup still has
# to be run separately (see docs/FLASH-PLUGIN-REVIEW.md).
set -eu
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
ADB="${ADB:-adb}"
SYS_ODJI=/system/odji
RC=/system/etc/init/dji_glasses.rc
PRE="$ROOT/ThirdParty/OpenDJI/prebuilt"

say() { printf '%s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

"$ADB" devices -l | grep -q "e3t_zv902" || die "goggles not in ADB mode"
"$ADB" shell 'id' | grep -q "uid=0" || die "no root shell"

case "${1:-}" in
  --disable-verity)
    say "Disabling dm-verity (requires one reboot afterwards)..."
    "$ADB" disable-verity || die "adb disable-verity failed"
    say "OK. Now power-cycle the goggles, re-enable ADB, then run this script without arguments."
    exit 0
    ;;
  --verify)
    "$ADB" shell "ls -l $SYS_ODJI/odji_ui.sh $SYS_ODJI/libodji_loader.so $SYS_ODJI/mod_display_hook.so $SYS_ODJI/mods/mod_analog_switch.so 2>/dev/null; grep -n 'odji_ui.sh\|ODJI' $RC 2>/dev/null" || true
    "$ADB" shell 'getprop dji.glasses_service; pidof dji_glasses' || true
    exit 0
    ;;
esac

# 1) is /system writable?
"$ADB" shell "test -f $RC" || die "$RC not found on this firmware; update the script before flashing"
if ! "$ADB" shell "touch $RC.tmp 2>/dev/null && rm -f $RC.tmp" >/dev/null 2>&1; then
  say "system not writable; trying adb remount..."
  "$ADB" remount >/dev/null 2>&1 || true
  "$ADB" shell "touch $RC.tmp 2>/dev/null && rm -f $RC.tmp" >/dev/null 2>&1 \
    || die "system remains read-only; run --disable-verity, power-cycle, re-enable ADB, then retry"
fi

say "Installing payload to $SYS_ODJI ..."
"$ADB" shell "mkdir -p $SYS_ODJI/mods"
for f in libodji_loader.so mod_display_hook.so s2_usb3_ctl s2_sdr_daemon die_probe s2_ap_hook_g3.bin; do
  "$ADB" push "$PRE/$f" "$SYS_ODJI/$f" >/dev/null || die "push $f failed"
done
for f in "$PRE"/mod_*.so; do
  case "$(basename "$f")" in
    mod_display_hook.so) continue ;;   # preloaded separately; do not load twice
  esac
  "$ADB" push "$f" "$SYS_ODJI/mods/" >/dev/null || die "push $(basename "$f") failed"
done
"$ADB" shell "chmod 755 $SYS_ODJI/s2_usb3_ctl $SYS_ODJI/s2_sdr_daemon $SYS_ODJI/die_probe; chmod 644 $SYS_ODJI/libodji_loader.so $SYS_ODJI/mod_display_hook.so $SYS_ODJI/mods/*.so"

# 2) wrapper (sets env, execs the real stock binary with the service args)
say "Installing wrapper $SYS_ODJI/odji_ui.sh ..."
WRAPPER="$(mktemp "${TMPDIR:-/tmp}/odji_ui.XXXXXX")"
cat > "$WRAPPER" <<'WRAP'
#!/system/bin/sh
export ODJI_MODS_DIR=/system/odji/mods
export LD_PRELOAD="/system/odji/libodji_loader.so /system/odji/mod_display_hook.so"
exec /system/bin/dji_glasses "$@"
WRAP
"$ADB" push "$WRAPPER" "$SYS_ODJI/odji_ui.sh" >/dev/null || die "push wrapper failed"
rm -f "$WRAPPER"
"$ADB" shell "chmod 755 $SYS_ODJI/odji_ui.sh"

# 3) patch the service exec line (idempotent; keep a backup)
say "Patching $RC ..."
"$ADB" shell "
  cp -n $RC $RC.orig 2>/dev/null || true
  if grep -q '^service dji_glasses /system/odji/odji_ui.sh' $RC; then
    echo 'already patched'
  elif grep -q '^service dji_glasses /system/bin/dji_glasses' $RC; then
    sed -i 's#^service dji_glasses /system/bin/dji_glasses#service dji_glasses /system/odji/odji_ui.sh#' $RC
    echo 'patched'
  else
    echo 'service dji_glasses line not found; aborting rc edit' >&2
    exit 4
  fi
" || die "rc patch failed (service line not found?)"
"$ADB" shell "chmod 644 $RC"

say "Installed. Power-cycle the goggles: the stock UI will start through the ODJI wrapper."
say "Verify after reboot with: tools/flash/install_plugin.sh --verify"
say "Note: the S2 AP hook is still volatile; run the SDR bringup separately for analog."
