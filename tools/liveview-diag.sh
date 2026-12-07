#!/bin/sh
# Run the bundled USB LiveView receiver manually (10 s) and print its diagnostics.
# Requires the goggles connected in stock USB mode with OTG wired connection on.
cd "$(dirname "$0")/.." || exit 1
APP="dist/Goggles3 Toolkit.app/Contents/MacOS/g3-usb-receiver"
[ -x "$APP" ] || { echo "app bundle not built: $APP"; exit 1; }
echo "== g3-usb-receiver --stream (10 s) =="
timeout 10 "$APP" --stream >/tmp/g3liveview.h264 2>/tmp/g3liveview.err
rc=$?
echo "exit=$rc  h264_bytes=$(stat -f%z /tmp/g3liveview.h264 2>/dev/null || echo 0)"
cat /tmp/g3liveview.err
exit $rc
