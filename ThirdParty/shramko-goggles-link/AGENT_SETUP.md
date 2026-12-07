# AGENT_SETUP.md — protocol for an AI coding agent

Use this when a person asks their AI coding agent (Claude Code, Codex, Cursor, …) to "set up Shramko Goggles Link", "build it from source", "put my PC screen on my DJI Goggles 3" or "deploy the goggles receiver".

**What this builds:** a Windows tool that mirrors the PC screen into **DJI Goggles 3** over USB (1080p, ~100 fps, head tracking). Verified live on **Goggles 3 only**; the Integra / Goggles 2 path is planned, not built. Most users do **not** need this — the one-click installer at <https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/> already does everything. Build from source only when asked.

## Requirements to check first

- **Windows 10/11, 64-bit.**
- `ffmpeg` with `ddagrab` and at least `libx264` (hardware encoders `h264_nvenc` / `h264_amf` / `h264_qsv` are used when the PC has them).
- **No DJI software needed.** The USB link works over DJI's old driver (`libusb0_dji`), DJI's new driver (`libusb0_device`) or Windows' own WinUSB, which the launcher binds itself when the goggles have no driver (`orchestrator/winpnp.py`).
- **Python 3.11+** with `pyusb >= 1.3.1`.
- **Android NDK r26+** (default path `C:\dev\_tools\android-ndk-r26d`) — only to build the on-goggles receiver.
- **Google `adb`** (Android platform-tools) — the launcher expects it at `C:\dev\_tools\platform-tools`.
- A real **DJI Goggles 3** connected by USB for the live deploy step.

## Copy-paste prompt for the agent

```
You are setting up "Shramko Goggles Link" (https://github.com/AndriiShramko/shramko-goggles-link),
a Windows tool that mirrors a PC screen / FPV simulator into DJI Goggles 3 over USB with head
tracking. It is AGPL-3.0-or-later. Do the following on this Windows machine and stop at the first
failure, reporting what failed:

1. Clone the repo and enter it:
     git clone https://github.com/AndriiShramko/shramko-goggles-link
     cd shramko-goggles-link

2. Fetch the pinned upstream sources the goggles receiver is built from:
     powershell -ExecutionPolicy Bypass -File scripts/fetch_upstreams.ps1
   This checks out natartos / toolya / goggles-bridge at the commits listed in THIRD_PARTY.md
   into ..\_upstream\. We build the on-goggles binaries from these sources, not from anyone's
   prebuilt binary.

3. Build the on-goggles receiver (needs Android NDK r26+; set NDKBIN if it is not at the default
   C:\dev\_tools\android-ndk-r26d path):
     bash goggles-mods/build.sh
   Expect dist/ to contain natartos_loader.so, hook_overlay.so, hook_menu.so,
   mod_zuim_eyepiece.so and eyepiece_bridge (all aarch64 Android ELF) plus SHA256SUMS.txt.

4. Self-test the Windows sender WITHOUT goggles (encode -> loopback receiver -> decode with ffmpeg):
     python eyepiece-pc/selftest.py --source test --frames 300
   Every check must print PASS (1920x1080 H.264, STREAM sent first, keyframe flag == IDR,
   no B-frames). If ffmpeg is not found, point it at one with eyepiece-pc/eyepiece_pc.py --ffmpeg.

5. Plug a DJI Goggles 3 in over USB and deploy + stream in one launch:
     python shramko_goggles_link.py
   It detects the model over USB, enables ADB root (until power-off) (DUML over USB, never touches
   /system), pushes and starts the receiver, forwards tcp:42420, and streams the desktop. When it
   reports the goggles' receiver "ready" and rx fps, the monitor is visible inside the goggles.

Never run two goggles-side steps against two devices at once: if another DJI device is plugged in on the same USB ID, stop and ask the person. Do not run anyone's prebuilt goggles binaries as root; build from source (step 3). Never write to
the goggles' /system. Report the sender self-test result and the live rx fps at the end.
```

## Deploy to the goggles (what step 5 does)

`python shramko_goggles_link.py` is the single launcher. Under the hood (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)):

1. `orchestrator/` — detect the model over USB (Goggles 3 = `E3T ZV902`), enable ADB over DUML (temporary root), bring up `adb`, push and inject the receiver (SELinux permissive, `/vendor` only), `adb forward tcp:42420`.
2. `eyepiece-pc/` — the Windows sender: screen capture → NVENC H.264 1080p → Eyepiece protocol over the forwarded TCP port; receives the head pose back and feeds opentrack (UDP 4242).

## Uninstall / reset

- **Power-cycle the goggles (power off, then on).** The root, SELinux permissive and the injected process are gone. The files in `/vendor/natartos/` and `/data/local/tmp/` stay until you run `python shramko_goggles_link.py --uninstall`. Nothing is written to `/system`. Full list: [docs/warnings.md](docs/warnings.md).
- To stop streaming without rebooting: close the launcher; the goggles stay rooted until the next power-off.
- On the PC: delete the cloned folder. If the program bound WinUSB to the goggles, undo it with `--restore-usb`. Logs are in `%LOCALAPPDATA%\ShramkoGogglesLink\logs`.

## Safety

- The goggles get root ADB over the USB cable; root lasts until power-off, SELinux is set back to enforcing when the program stops and at `--uninstall` (or the recovery steps are printed), the receiver files in `/vendor/natartos/` and `/data/local/tmp/` stay until `--uninstall`, and `/system` is never written (that can brick the goggles). This may affect your DJI warranty or account — see [docs/warnings.md](docs/warnings.md).
- Build the goggles binaries from source; do not run untrusted prebuilt binaries as root.
- Never commit build output, captures or local tool paths. See [SECURITY.md](SECURITY.md).
