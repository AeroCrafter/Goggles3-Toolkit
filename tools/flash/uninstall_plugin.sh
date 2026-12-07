#!/bin/sh
# uninstall_plugin.sh — revert the persistent plugin install (rc backup + /system/odji).
set -eu
ADB="${ADB:-adb}"
RC=/system/etc/init/dji_glasses.rc
"$ADB" devices -l | grep -q "e3t_zv902" || { echo "goggles not in ADB mode" >&2; exit 1; }
"$ADB" remount >/dev/null 2>&1 || "$ADB" shell 'mount -o rw,remount /system' >/dev/null 2>&1 || true
if "$ADB" shell "test -f $RC.orig"; then
  "$ADB" shell "cp $RC.orig $RC && chmod 644 $RC && echo restored dji_glasses.rc"
else
  echo "no $RC.orig backup; leaving rc untouched" >&2
fi
"$ADB" shell "rm -rf /system/odji && echo removed /system/odji"
echo "Power-cycle the goggles to return to the pure stock UI."
