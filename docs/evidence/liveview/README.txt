Manual g3-usb-receiver diagnostic (2026-12-07 23:13)

Command:
  "dist/Goggles3 Toolkit.app/Contents/MacOS/g3-usb-receiver" --stream

Output (receiver-manual-diag.txt):
  RNDIS INITIALIZE confirmed: standard response of 52 bytes.
  RNDIS active; resolving the remote Ethernet address via ARP.
  ARP confirmed: goggles responded from 192.168.60.2.   <- goggles network alive
  LiveView subscription sent.
  USB read ended (0xe00002ed).
  LiveView: 14 UDP packet(s), 0 video, 0 bytes H.264.   <- accepted, but no video

Interpretation: USB/RNDIS transport and LiveView subscription are working;
the goggles acknowledge the session but send no H.264 because the on-goggles
"图传分享 / Share Liveview" (USB live-view sharing) switch is OFF. Enable it in
the goggles UI, keep a real live picture on the goggles display, and frames
start flowing to the Mac.
