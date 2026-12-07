> Report by @plisek98 (PR #80), N3 firmware 01.00.0600. Not reproduced by us; N3 support in Shramko Goggles Link is community work, official only after a check.
>
> The scripts and modules named below are in the author's PR #80 and repository; they are not part of this repository. The unlocking step was removed from this copy.

VibeCoded using original Shramko Goggles Link by @AndriiShramko and DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP by @E420Z
This has been tested on Windows 11, N3 FW 01.00.06.00.
Credits:
  https://github.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP
  https://github.com/AndriiShramko/shramko-goggles-link

How this Application works:
- OTG to PC must be turned on
- Application must see goggles connected
- (unlocking step: see the author's repository; not part of this project)
- Once those requirements are set Page PC > Goggles, set up desired settings and click Start Tunneling.

Working application demo:
https://drive.google.com/file/d/1Eai9n-LA3gioWwASHnTw6NEKGRjFxcpu/view

'Standalone' app is still in Progress, however I hope this will help to implement it to the code.

Changelog – DJI Goggles N3 PC Display (01.00.06.00 / build 24631)
Added
Firmware 01.00.06.00 (build 24631) support: End-to-end session-based PC-to-goggles desktop streaming (1080p over USB RNDIS via the hardware OMX.dji.video_decoder.avc.vc8000d pipeline).

Dual-firmware GOT resolution in n3mods.c: Added explicit GOT slot constants for both 0900 (0x6316bf0, 0x6319460) and 0600 (0x5862660, 0x5864bf8) with symbol validation prior to hooking the main and more UI virtual tables.

0600 build targets: Added build_n3mods_0600.py and SDK build targets for firmware-specific streaming modules (n3h264live_0600.so, hook_overlay_0600.so).

Read-only diagnostic utilities:

probe_root_readonly.py – verifies temporary root (uid=0) and firmware identity without pushing files or modifying device partitions.

receive_device_lib.py / receive_device_file.py – one-shot TCP receivers over RNDIS for pulling system libraries (such as /system/lib64/libew_gls.so) for offline inspection.

Technical documentation: Added binary layout findings (N3-0600-ANALYSIS) and updated compatibility notes marking 0600 support as experimental.

Changed
libew_gls.so lookup path: Updated dlopen search order in the mod loader to locate libew_gls.so in /system/lib64/ (rather than /vendor), checking RTLD_NOLOAD before attempting a full load.

USB / RNDIS handshake (libusb0_dji.py): Hardened DUML session spawning and RNDIS interface detection, including a temporary static IP fallback on the Windows host adapter.

Streaming pipeline orchestration (h264send.py, n3live.py, live module): Refined module arming sequence, YUV renderer sink selection (extra_blending vs. liveview), and OMX tunnel buffer initialization.

Fixed
Out-of-bounds memory access during UI injection on 0600: Resolved crashes caused by attempting to dereference 0900-specific GOT addresses outside the mapped segments of the 0600 libew_gls.so binary.

Stream startup race conditions and stalls: Improved connection handshaking and state transitions between the goggles' receiver and the Windows H.264/H.265 sender.

Security & Safety
Preserved the strict session-only safety model: no persistent root, no boot-chain changes, and zero writes to /system.

/vendor is remounted rw solely for the duration of pushing modules and immediately returned to ro; stopping the root shell or power-cycling the goggles restores a fully stock state.

## Open points (for the author)

Four questions from the maintainers. The answers would let other N3 owners check their goggles and let us review the after-adb part.

1. Which exact commit of E420Z's DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP did you build on (commit hash)?
2. Which files does your tool put on the goggles, with their full paths (for example in `/vendor` and `/data/local/tmp`)?
3. What stays on the goggles after a power cycle, and how does an owner remove it to get back to stock?
4. What did you actually see on firmware 01.00.0600: picture (resolution and quality), frame rate, and latency (and how you measured them)?
