#!/bin/bash
# No goggles needed: checks the Mac can grab + encode a stream the goggles should accept.
cd "$(dirname "$0")/.."
PY=./.venv/bin/python; [ -x "$PY" ] || PY=python3
echo "== test pattern, Apple encoder ==";  $PY eyepiece-pc/selftest.py --encoder h264_videotoolbox
echo "== test pattern, x264 ==";           $PY eyepiece-pc/selftest.py --encoder libx264 --fps 60
echo "== real screen grab ==";             $PY eyepiece-pc/selftest.py --source desktop --capture avfoundation
