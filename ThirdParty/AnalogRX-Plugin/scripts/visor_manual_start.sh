#!/system/bin/sh
# visor_manual_start.sh — bring the Visor runtime up by hand after a boot that
# did not adopt the GUI (unit B, visor core 0.3.239 / analog-video 0.3.119).
# Needs SELinux permissive (the boot-prep normally leaves it permissive).
ROOT=/blackbox/system/visor
LOG=/data/local/tmp/visor_manual_start.log
: > "$LOG"
exec >> "$LOG" 2>&1
echo "=== manual start $(date) mode=$(cat /sys/fs/selinux/enforce 2>&1) ==="

# 1. preload plan must contain goggles-ui before analog-video
printf '%s\n%s\n' \
  "$ROOT/lib/core/components/goggles-ui/libgoggles_ui.so" \
  "$ROOT/lib/plugins/analog-video/libanalog_video.so" \
  > "$ROOT/run/preload/dji-glasses.list"
printf 'bulk\nlog-tcp\n' > "$ROOT/run/preload/modules.list"
chmod 600 "$ROOT/run/preload/dji-glasses.list" "$ROOT/run/preload/modules.list"

# 2. lifecycle plans
"$ROOT/libexec/pluginloader-lifecycle" reconcile
"$ROOT/libexec/pluginloader-lifecycle" prepare-boot

# 3. bind-mount the shim into /vendor (service wrapper needs it at startup)
"$ROOT/libexec/pluginloader-shim-manager" mount

# 4. daemon
if ! pidof pluginloaderd >/dev/null 2>&1; then
  setsid "$ROOT/sbin/pluginloaderd" >/data/local/tmp/pluginloaderd.log 2>&1 < /dev/null &
  sleep 2
fi
pidof pluginloaderd

# 5. adopt the GUI
"$ROOT/libexec/pluginloader-service-manager" restart dji-glasses
sleep 3
tail -6 "$ROOT/var/log/preload-shim.log"
echo "=== done $(date) ==="
