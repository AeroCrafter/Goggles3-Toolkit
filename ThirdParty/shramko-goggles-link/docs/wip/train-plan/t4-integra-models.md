# T4 Integra, Goggles 2, other models, community ports (outline)

Requirements: R19, R20, R23 (goggles-bridge requirements done by us), R30.

Facts (Integra recon): Goggles 2 (zv900) and Integra (zv901) take H.264 from a PC on stock firmware in
the DJI Virtual Flight menu over USB interface MI_04 (`2ca3:0020`); no root, nothing written to the
goggles. goggles-bridge is GPL-3.0-only, compatible with our AGPL (files keep their licence, the
installer carries its licence and the pinned source commit). Frames >= ~65 KB can blacken the screen
until power-off: a 56 000-byte frame guard is needed on every OS (upstream guards only on Windows).
Goggles 3 does not work on that path. Integra is on the dev laptop's USB next to Goggles 3 (bus names in the lead's brief).

## Lanes

| Lane | Owns | Delivers |
|---|---|---|
| t4-a-bridge | new `orchestrator/bridge_goggles2.py`, `scripts/simulate_goggles2.py` (adapted from the devilcg fork, co-authored), packaging (bridge licence) | Bridge path over our `goggles_usb` link (any driver; WinUSB is not bound for these models until proven live), identity probe without `0b/1a`, Virtual Flight wait with a picture hint, frame guard on all OS, encoders without B-frames, VBV <= 56 KB. Live Integra test: read-only identity, 60 s stream at 1080p60 24 Mbit/s then 100 fps 32 Mbit/s, reopen Virtual Flight, cable pull 5 s, GoPro at the eyepiece; one owner request with the full scenario (power on, open More > DJI Virtual Flight, reopen it once, pull the cable for 5 s and plug back, GoPro at the eyepiece; summary question 4). |
| t4-b-registry-ui | `orchestrator/device_profiles.py` (path dispatch), `shramko_goggles_link.py` (dispatch by `profile.path`), `ui/` Goggles screen rows | Dispatch zv902 -> receiver, zv901/zv900 -> bridge (experimental flag until the live test passes; Integra "supported" only after it), zv300 refused with the N3 knowledge pack link, unknown -> bridge only with `--experimental-model`. No site claims for Goggles 2 / N3. |
| t4-c-intake | new `linux/**`, docs for N3 (`docs/n3/` links); `mac/**` and `macos-native/**` belong to train M (m-a) since 2026-12-01, Mac PRs go through m-a's candidate | Through `/pr-intake`: PR #11 (native macOS capture) after a live picture on 1600 by a Mac owner; Linux sender from wolfik958 by his PR; Mac parts of other forks only where PR #8 lacks them; nothing from forks without source or with `curl | sh` release CI. |

Unverified going in: whether Goggles 2 / Integra tolerate our Goggles 3 handshake requests (`00/32`,
`00/51`), bridge over WinUSB or the old DJI driver, the fork's claim of 333 KB frames on Mac, what
`2ca3:1020` "Vision" is.
