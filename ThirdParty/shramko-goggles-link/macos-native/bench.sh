#!/bin/bash
# Measure the capture helper with different encoder settings (no goggles needed). Each line shows
# pictures per second out, how many came from the screen and how many were repeats of a still screen,
# how long the encoder takes, and the size of a picture.
#   bash macos-native/bench.sh            still screen
#   bash macos-native/bench.sh            again while a video plays in a large window
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BIN="$(mktemp -d)/sgl-capture"
bash "$HERE/build.sh" "$BIN" >/dev/null
run() {   # label, then the options
  local label="$1"; shift
  "$BIN" --fps 100 --seconds 4 --label "$label" ${@+"$@"} 2>&1 >/dev/null | grep RESULT || echo "RESULT $label  (failed)"
}
run "A default           "
run "B clock timestamps  " --pts-real
run "C low-latency mode  " --lowlatency
run "D baseline profile  " --profile baseline
run "E main profile      " --profile main
run "F 15 Mbit/s         " --bitrate 15000000
run "G no repeats        " --no-repeat
