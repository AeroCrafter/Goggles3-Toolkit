#!/usr/bin/env bash
# Linux setup: ffmpeg, adb, libusb, pyusb, and a udev rule so no root is needed.
set -e
cd "$(dirname "$0")/.."
if command -v apt-get >/dev/null; then sudo apt-get install -y ffmpeg adb libusb-1.0-0 python3-venv; fi
python3 -m venv .venv && .venv/bin/pip install pyusb==1.3.1 pyzmq==26.4.0
sudo cp linux/70-dji-goggles.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=usb --attr-match=idVendor=2ca3
echo "Done. Replug the goggles, then: .venv/bin/python linux/goggles_link_linux.py --detect"
