# Review: `RemoteInputModel` (app live-view control) — 2026-12-08

The app now has BACK/OK buttons, click-to-tap on the video, and writes the ODJI
`/data/local/tmp/odji/key.cmd` bridge.  Two transports are being mixed:

| Path | Works for |
|---|---|
| `adb shell input keyevent/tap` | **Unverified** on the stock EW UI.  The goggles' `MxUserInput` reads evdev directly; the Android InputManager may not receive these events.  Run `tools/device/test_key_inject.sh` while in ADB mode and check the `MxUserInput` trace. |
| `key.cmd` | The **su-domain custom UI** (`analog-menu` mod), not the stock init UI. |
| RNDIS UDP (planned) | The only way to keep **LiveView + control** at the same time (ADB mode disables the RNDIS video path). Needs a small UDP key server in the injected stock UI (or a `dji_sys` MB bridge). |

Notes for the current code:

- `available` requires ADB, so the controls are disabled in the normal
  LiveView/RNDIS mode; that is expected until the UDP channel exists.
- Click-to-tap maps the letterboxed 1920×1080 video into goggles coordinates,
  but `adb shell input tap` may be a no-op for the same reason as keyevent.
- After the flash plugin lands, the app should send **UDP** to the goggles
  (192.168.60.2:PORT) via the same RNDIS userspace stack used by
  `G3USBReceiver`; the stock-UI mod listens and injects into `MxUserInput`.
  The app already has ARP/IPv4/UDP helpers in the receiver.
- Keep the `key.cmd` writer for the custom UI; it is the only remote key path
  proven so far.

The script `tools/device/test_key_inject.sh` is the quick discriminator: it
sends keyevent/tap/key.cmd and prints the recent `MxUserInput` trace.
