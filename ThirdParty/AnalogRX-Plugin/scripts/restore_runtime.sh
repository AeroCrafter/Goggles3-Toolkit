#!/system/bin/sh
# restore_runtime.sh — rebuild /blackbox/system/visor from the ipk payload,
# including the directory skeleton opkg needs before the first package lands.
set -u
PKG=/data/local/tmp/visor-offline
R=/blackbox/system/visor
LOG=$PKG/restore.log
: > "$LOG"
exec >> "$LOG" 2>&1
echo "=== restore $(date) ==="

FP=$(getprop ro.build.version.incremental)
echo "incremental=$FP"
[ "$FP" = "38460" ] || { echo "ABORT: build $FP"; echo "RESULT: FAILED"; exit 2; }

pkill -9 pluginloaderd 2>/dev/null
pkill -9 pluginloader-bulk 2>/dev/null
pkill -9 pluginloader-log-tcp 2>/dev/null
sleep 1

# /blackbox/system/visor/run 可能是 tmpfs/bind 挂载点，先卸载再清空
for i in 1 2 3; do
  umount "$R/run" 2>/dev/null
  umount -l "$R/run" 2>/dev/null
  [ -d "$R/run" ] || break
  rm -rf "$R/run" 2>/dev/null || break
  sleep 1
done
rm -rf "$R" 2>/dev/null
mkdir -p "$R"

# 骨架目录（opkg 装第一个包之前就需要）
mkdir -p "$R"/bin "$R"/sbin "$R"/libexec "$R"/lib "$R"/etc "$R"/etc/keys "$R"/share "$R"/include \
         "$R"/run \
         "$R"/var/log "$R"/var/state/enabled "$R"/var/recovery \
         "$R"/var/opkg/info "$R"/var/opkg/lists "$R"/var/opkg/cache "$R"/var/opkg/tmp \
         "$R"/var/install/inbox "$R"/var/install/processing "$R"/var/install/archive \
         "$R"/var/install/quarantine "$R"/var/install/receipts "$R"/var/security
chmod 0755 "$R" "$R"/bin "$R"/sbin "$R"/libexec "$R"/lib "$R"/etc
chmod 0700 "$R"/etc/keys "$R"/var/install "$R"/var/install/inbox "$R"/var/install/processing \
           "$R"/var/install/archive "$R"/var/install/quarantine "$R"/run
echo "skeleton ready"

OPKG="$PKG/opkg"
CONF="$PKG/opkg.conf"
chmod 755 "$OPKG"

echo "--- install core"
"$OPKG" -f "$CONF" install --force-reinstall --force-overwrite "$PKG/ipk/pluginloader-core_0.3.239_aarch64.ipk"
echo "core rc=$?"

echo "--- install standard set"
"$OPKG" -f "$CONF" install --force-reinstall --force-overwrite \
  "$PKG/ipk/pluginloader-bulk_0.2.22_aarch64.ipk" \
  "$PKG/ipk/pluginloader-goggles-ui_0.3.192_aarch64.ipk" \
  "$PKG/ipk/pluginloader-log-tcp_0.1.11_aarch64.ipk" \
  "$PKG/ipk/pluginloader-standard_0.3.239_aarch64.ipk"
echo "standard rc=$?"

echo "--- install analog-video"
"$OPKG" -f "$CONF" install --force-reinstall --force-overwrite "$PKG/ipk/pluginloader-analog-video_0.3.119_aarch64.ipk"
echo "analog rc=$?"

echo "--- originals"
cp -a "$PKG/originals/dji_glasses" "$PKG/originals/dji_upgrade" "$R/var/originals/" 2>/dev/null
mkdir -p "$R/var/originals"
cp -a "$PKG/originals/dji_glasses" "$PKG/originals/dji_upgrade" "$R/var/originals/" 2>/dev/null

echo "--- markers (mode 000)"
mkdir -p "$R/var/state/enabled"
for p in goggles-ui analog-video bulk log-tcp; do : > "$R/var/state/enabled/$p"; done
chmod 000 "$R"/var/state/enabled/goggles-ui "$R"/var/state/enabled/analog-video \
          "$R"/var/state/enabled/bulk "$R"/var/state/enabled/log-tcp

echo "--- preload plans"
mkdir -p "$R/run/preload"
printf '%s\n%s\n' \
  "$R/lib/core/components/goggles-ui/libgoggles_ui.so" \
  "$R/lib/plugins/analog-video/libanalog_video.so" > "$R/run/preload/dji-glasses.list"
printf 'bulk\nlog-tcp\n' > "$R/run/preload/modules.list"
chmod 600 "$R/run/preload/dji-glasses.list" "$R/run/preload/modules.list"

echo "--- inventory"
ls -la "$R/var/state/enabled"
ls -la "$R/lib/plugins/analog-video" 2>/dev/null
echo "=== restore done $(date) ==="
echo "RESULT: OK"
