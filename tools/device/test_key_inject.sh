#!/bin/sh
# test_key_inject.sh — determine whether the stock EW UI receives Android
# input/key.cmd or only the su-domain custom UI does.
# Usage: tools/device/test_key_inject.sh   (goggles must be in ADB mode)
set -eu
ADB="${ADB:-adb}"
"$ADB" devices -l | grep -q "e3t_zv902" || { echo "goggles not in ADB mode" >&2; exit 1; }
echo "== input keyevent BACK =="
"$ADB" shell input keyevent 4 2>&1 || echo "(input keyevent failed)"
sleep 1
echo "== input tap 960 540 =="
"$ADB" shell input tap 960 540 2>&1 || echo "(input tap failed)"
sleep 1
echo "== key.cmd back (custom UI bridge) =="
"$ADB" shell 'echo back > /data/local/tmp/odji/key.cmd' || true
sleep 1
echo "== recent MxUserInput trace =="
"$ADB" shell 'tail -c 200000 /blackbox/system/system.log | grep -E "MxUserInput|key code|KeyHandler|CursorEvent" | tail -25' || true
echo
echo "Interpretation: if no MxUserInput lines appear after the inputs, the stock EW UI"
echo "does NOT read the Android input dispatcher; use the flash-plugin stock injection +"
echo "RNDIS UDP control channel (or the custom su-domain UI with key.cmd)."
