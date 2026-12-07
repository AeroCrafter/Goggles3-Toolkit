# DJI Goggles 2 on macOS: live test notes

Live tests by [devilcg](https://github.com/devilcg) on one DJI Goggles 2, firmware 01.11
(identity `E3T ZV900 AC Dec 24 2024|12:34:04`), on an Intel MacBook Pro (i7-1068NG7, macOS 26.5.2,
no Homebrew), 2026-11-30 to 2026-12-05. The code that ran was not `main`'s bridge: it was the standalone
runner of PR #134 (goggles-bridge `b307f4d`, its session and USB transport) and, for the identity question,
a probe built on `main`'s own templates and guard. Integra and Windows were not tested here.

## Findings

**Proven on this pair**

- Goggles 2 answer the identity request (`00/ff`) **on a new open with nothing sent before it**, both on
  the home screen and with Virtual Flight open (probe below). Identity first needs no heartbeat.
- **After a dropped session, a new simulator-mode request is rejected.** When a session was dropped and
  rebuilt with the cable still in (an early frame guard that reconnected on an oversize frame), the
  goggles answered `0b/1a` with **`d6` (rejected)** and the run ended. After a cable pull the same request
  was accepted. So a stream must recover from a frame problem inside its session, never by a reconnect.
- **VideoToolbox keyframes do not fit 56 KB on this Mac.** They were 105 to 333 KB at 20 Mbps and 305 KB at
  8 Mbps; its CBR mode is refused on this Mac. With a 56 KB cap every keyframe would be dropped.
- **libx264 with its buffer capped at 56 000 bytes keeps every frame under 56 KB** (keyframes included)
  and runs 6 to 10 times faster than real time on this CPU. Live with the cap on: 100 fps sent, largest
  frame 53-54 KB, no frame dropped by the cap.
- Close and reopen Virtual Flight, and a cable pull, both bring the picture back without restarting.
- macOS sees the goggles only through a USB-A to USB-C cable (or adapter). With C to C the goggles take
  the host role and the Mac lists no device.

**Not proven**

- End-to-end latency of any of these encoders (no camera at the eyepiece).
- Whether the ~65 KB freeze reported on Windows comes from the goggles' decoder or the Windows driver:
  frames up to 333 KB showed without a freeze in test 1, but the cap stays on by default anyway.
- Dropping an oversize frame inside a live session: the drop-and-resync logic ran in tests and
  simulation, but no frame was over the cap in the live runs with libx264.

## Identity without a heartbeat (2026-12-05)

`scripts/probe_goggles2_mac.py` (in this repository; the runs below used its first version, on `main` `4ed26c8`) writes
`main`'s identity template through `main`'s `GuardedTransport` in stage 1 (nothing else can go out) and
judges the reply with `probe_identity`. The device is chosen by its USB location and checked again on
every open; more than one `2ca3:0020` device is refused.

| Goggles screen | Opens | Sent | Reply |
|---|---|---|---|
| Home screen | 1 | 1 identity request (`00/ff`) | `E3T ZV900 AC Dec 24 2024\|12:34:04` |
| Virtual Flight open | 1 | 1 identity request (`00/ff`) | same |

## Frame sizes on macOS (2026-12-05)

`scripts/mac_frame_sizes.py` (in this repository): a screenshot of the main display scrolled as a 6 s 1080p60
clip (text-heavy, the hard case for keyframes), keyframe every 1 s, no B-frames, 1 reference. Offline:
nothing is sent to any device.

| Encoder | Speed | Largest keyframe | Frames over 56 000 bytes |
|---|---|---|---|
| VideoToolbox 20 Mbps (goggles-bridge's AVFoundation settings) | 3.9x | 333 KB | 6 of 360 (every keyframe) |
| VideoToolbox 8 Mbps | 4.0x | 305 KB | 6 |
| VideoToolbox CBR 4 Mbps | refused by the encoder on this Mac | | |
| libx264 ultrafast, 8 Mbps, 56 KB buffer | 9.9x | 50 KB | 0 |
| libx264 superfast, 8 Mbps, 56 KB buffer | 6.1x | 52 KB | 0 |
| libx264 ultrafast, 12 Mbps, 56 KB buffer | 9.1x | 49 KB | 0 |

Picture quality on scrolling text at 100 fps, SSIM against the source (2-core Linux container, same
56 KB buffer): ultrafast 8 Mbps 0.797, ultrafast 16 Mbps 0.831, superfast 16 Mbps 0.876,
superfast 20 Mbps 0.889, veryfast 16 Mbps 0.884 (too slow for 100 fps there).

## Live tests

| # | Date | Capture / encoder | Result |
|---|---|---|---|
| 1 | 2026-11-30 | ScreenCaptureKit helper + VideoToolbox, 100 fps target, 20 Mbps, no cap | Picture in the goggles, smooth to the owner's eye, no freeze; largest frame **333 KB** |
| 2 | 2026-12-04 | same, 56 KB cap that rebuilt the session on an oversize frame | First keyframes 105 and 126 KB; the reconnect sent `0b/1a` again and got **`d6`**; the run ended |
| 3 | 2026-12-04 | same, no cap; oversize handling changed to drop-and-resync in the session | **52.3 fps** sent, send p95 4.9 ms, largest frame 260 KB; Virtual Flight reopen and cable pull recover |
| 4 | 2026-12-05 | AVFoundation + libx264 ultrafast 8 Mbps, 56 KB cap on | **100 fps** sent, send p95 1.8 ms, largest frame 53-54 KB, nothing dropped; cable pull twice: `Errno 5`, waits, picture back; moving windows left trails |
| 4b | 2026-12-05 | AVFoundation + libx264 superfast 20 Mbps, 56 KB cap on | Owner: no trails when moving windows |

libusb on this Mac came from the `libusb-package` wheel (no Homebrew), and ffmpeg for test 4 from the
`imageio-ffmpeg` wheel.
