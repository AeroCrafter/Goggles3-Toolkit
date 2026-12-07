#!/bin/sh
# Restore the stock init-managed goggles UI (stop the ODJI inject loop first).
ADB="${ADB:-adb}"
"$ADB" shell '
  PID=$(cat /data/local/tmp/odji/odji_inject.pid 2>/dev/null)
  [ -n "$PID" ] && kill -9 "$PID" 2>/dev/null
  sleep 1
  p=$(pidof dji_glasses); [ -n "$p" ] && kill -9 "$p" 2>/dev/null
  rm -f /data/local/tmp/odji/analog-on /data/local/tmp/odji/sdr-view-off \
        /data/local/tmp/odji/analog-switch-safe /data/local/tmp/odji/analog-switch-dump
  setprop dji.glasses_service 1
  sleep 3
  echo "stock ui=$(pidof dji_glasses) svc=$(getprop init.svc.dji_glasses)"
'
