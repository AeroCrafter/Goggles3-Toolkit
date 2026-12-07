#!/bin/sh
# verify_plugin.sh — post-flash checks for the persistent ODJI plugin.
set -u
ADB="${ADB:-adb}"
"$ADB" devices -l | grep -q "e3t_zv902" || { echo "goggles not in ADB mode" >&2; exit 1; }
echo "== verity/boot =="
"$ADB" shell 'getprop ro.boot.veritymode; getprop ro.boottime.init; mount | grep -E " /system "'
echo "== plugin files =="
"$ADB" shell 'ls -l /system/odji/odji_ui.sh /system/odji/libodji_loader.so /system/odji/mod_display_hook.so 2>&1; ls -l /system/odji/mods/ 2>&1 | head'
echo "== rc patch =="
"$ADB" shell 'grep -n "odji_ui.sh\|service dji_glasses" /system/etc/init/dji_glasses.rc 2>&1'
echo "== UI service =="
"$ADB" shell 'getprop init.svc.dji_glasses; getprop dji.glasses_service; pidof dji_glasses'
echo "== loader logs (custom UI dir or pathfix dir) =="
"$ADB" shell 'for d in /data/local/tmp/odji /data/dji/odji; do echo "-- $d"; tail -20 $d/loader.log 2>/dev/null; done'
echo "== analog flags =="
"$ADB" shell 'for d in /data/local/tmp/odji /data/dji/odji; do ls -la $d/analog-switch-on $d/analog-on 2>/dev/null; done'
echo "== dji_sys SDR country =="
"$ADB" shell 'tail -c 400000 /blackbox/system/system.log | grep "IDS: sdr_country_code" | tail -3'
