# Contributing to Goggles Toolkit

## Reproduce a video problem

Include the goggles model, firmware build, macOS version, and the direction of the stream. For goggles to Mac, say whether you used USB LiveView or AG3N. For Mac to goggles, include the receiver and whether you used Wi-Fi or USB. Describe the first step where the result differs from what you expected.

Keep serial numbers, account details, network addresses and GPS data out of public reports. A short synthetic clip is preferable when it reproduces the problem.

## Check a change without goggles

Run `swift test` on a Mac with the macOS 26 SDK or newer. This is the check that runs on pull requests. It covers frame assembly, MP4 recording, link protocols, device selection and offline plugin fixtures. The recording test opens the output with AVFoundation and checks its duration and video track. An empty recording should leave no partial file.

For changes to the AG3N client or decoder, also run these commands from the repository root on Apple Silicon. The packaging script builds a local app in `dist/`. The test uses a separate `ffmpeg` on your PATH to generate the input.

```sh
bash scripts/build-app.sh
python3 scripts/test-mirror.py
```

The fixture simulates one USB device at a time. It splits frame headers across socket writes, checks the received JPEG bytes, verifies that the temporary port forward was removed, then uses the bundled decoder to produce 12 full 1920 × 1080 BGRA frames per model.

These checks cover the Mac side. Report physical hardware tests separately, including the model, direction, receiver, and what appeared on the display. A sender frame count alone cannot establish display latency.
