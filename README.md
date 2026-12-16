# Goggles Toolkit

Watch a DJI Goggles 3 feed on a Mac, save a local MP4, or send a Mac display back to the goggles. The SwiftUI app keeps viewing, sharing and Analog RX installation separate. Choose one direction at a time.

[Analog RX downloads](https://aerocrafter.me/projects/analogrx) · [Build the full Mac app](#build-the-toolkit) · [Compatibility](#compatibility) · [Report a problem](https://github.com/AeroCrafter/Goggles3-Toolkit/issues/new)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/share-dark.png">
  <img src="docs/screenshots/share-light.png" alt="Goggles Toolkit showing the Mac to Goggles 3 wireless sharing controls" width="760">
</picture>

## Compatibility

| Direction | Goggles 3 | Goggles N3 |
| --- | --- | --- |
| Goggles → Mac | USB LiveView, full screen and MP4 recording. For the display including menus, choose AG3N with a compatible service running. | Experimental AG3N client. Requires a compatible service on the goggles. Stock USB LiveView is unverified. |
| Mac → goggles | Wi-Fi DLNA with Wireless Streaming, or USB to a running Eyepiece receiver | Experimental USB sender for a running OpenN3Display receiver |
| Analog RX | Persistent plugin for firmware 01.00.1600, build 38460 | The G3 installer is disabled. See [OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) for N3. |

The new sender and AG3N client have been tested with synthetic video and local protocol tests. End-to-end tests with physical goggles are still needed. The app reports frames sent by the Mac. The goggles may buffer or drop them. Streaming is video only.

## Build the toolkit

On an Apple Silicon Mac with macOS 14+, Xcode with the macOS 26 SDK or newer, and Android platform tools for USB bridge features:

```sh
swift test
bash scripts/build-app.sh
open "dist/Goggles3 Toolkit.app"
```

Select the model at the top left. Open **接收画面** to view, **共享屏幕** to share, or **模拟图传** for Analog RX. The **?** button shows the connection steps for the current mode. Stop the session before changing direction or model. Merely opening a video page will not install anything.

## Share a Mac display

- **Wi-Fi on G3** — Put the goggles and Mac on the same trusted network. On the goggles, open **More → Wireless Streaming**. On the Mac, select **共享屏幕 → Wi-Fi → 搜索设备**. Check the renderer name and IP, choose a display, then press **开始共享**. Allow local network access and screen recording if prompted. DLNA uses unencrypted local HTTP and adds latency. Use this for viewing, never as a flight control feed.
- **USB** — Start a compatible receiver on the goggles first. Connect exactly one authorized USB device, choose **USB**, check the selected display and press **开始共享**. The app uses a temporary ADB forward to the identified USB transport. It does not deploy the receiver. G3 uses [Eyepiece](https://github.com/AndriiShramko/shramko-goggles-link) and N3 uses the [OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) length-prefixed H.264 stream.
- Sharing includes the entire selected display and notifications. Press **停止共享** before opening anything private. The app uses ScreenCaptureKit and VideoToolbox, targeting 1080p30 over Wi-Fi and 1080p60 over USB.

The [GoggleCast compatibility notes](https://github.com/beaver-fpv/GoggleCast/blob/main/README.en.md) document G3 wireless playback. [djAI](https://github.com/SkinyShark/djAI/blob/main/tools/g3_mirror.py) documents the AG3N mirror used by the optional display client.

## Downloads

- Download page: <https://aerocrafter.me/projects/analogrx>
  - macOS: `AnalogRX-macOS.dmg` (15.1 MB, macOS 14+ / Apple Silicon; ad-hoc signed, so right-click → Open the first time, or `xattr -dr com.apple.quarantine "/Applications/Analog RX Installer.app"`).
  - Windows: `AnalogRX-Windows.exe` (45.4 MB, Analog RX for Windows 10/11, requires a free store account).
  - The stable Analog RX downloads live in [GitHub Releases](https://github.com/AeroCrafter/analog-rx/releases/latest), so the buttons download directly instead of going through a store page.
- Full toolkit (macOS): `bash scripts/build-app.sh` → `dist/Goggles3 Toolkit.app` — live view, recording, FCC, the internal SDR experiment, and the Analog RX plugin installer.

The stable Analog RX macOS download is a trimmed build of the toolkit (plugin install/control/restore only, about 15 MB):

```sh
bash scripts/build-installer-app.sh          # → dist/Analog RX Installer.app
bash scripts/package-dmg.sh                  # → dist/AnalogRX-macOS.dmg
bash scripts/prepare-downloads.sh dist/preview/AnalogRX-Windows.exe  # → dist/downloads/{AnalogRX-macOS.dmg,AnalogRX-Windows.exe,SHA256SUMS}
```

Release steps (bump version, rebuild, upload, check the online hash) are in [docs/RELEASE.md](docs/RELEASE.md).

## Live view

1. Open `dist/Goggles3 Toolkit.app` and connect a powered-on Goggles 3 over USB. Quit DJI Assistant 2 while it holds the device.
2. Push the 5D button backwards for the quick menu (not Settings), choose **Share Liveview to Mobile Device via Wi-Fi**, and enable or join it. That switch is what the app uses.
3. With no aircraft connected, go to **Settings → Camera → Advanced camera settings** and turn on **Camera View Recording** so the goggles' own picture is shared.
4. Let the Mac see the goggles: **Settings → About → OTG Wired Connection** (some firmware labels this USB mode selection).
5. Select **接收画面 → USB 图传** and press **开始接收**.

The channel menu isn't under Settings: main menu → **Transmission** → **Pilot** → Channel Mode → Manual. On FCC, 40/60 MHz should show three channels. Reference: [Goggles 3 user manual](https://dl.djicdn.com/downloads/DJI_Goggles_3/DJI_Goggles_3_User_Manual_EN.pdf).

**Full screen** shows only the picture and an exit control; Esc leaves. Verified on G3 firmware 01.00.1400 and 1600 at 1920×1080, including the stock menus. Screenshots: `docs/evidence/liveview/liveview-working.png` and `liveview-menu-231941.png`.

## Recording

Choose a save folder in the top-right settings popover or on the first recording. The app remembers it. **Start recording** during live view, **stop** to write a silent H.264 MP4. Pulling the cable or stopping live view also ends the recording and keeps what arrived. **Show last recording in Finder** opens it.

## Playback and firmware on the goggles

The G3 Wi-Fi sharing switch for LiveView and the Wireless Streaming receiver for Mac screen sharing are different settings. The goggles play H.264 or H.265 MP4 and MOV from microSD. [Goggles 3 FAQ](https://www.dji.com/goggles-3/faq)

Stock firmware has no analog receiver. The app links to DJI Assistant 2 for official firmware management. [Downloads](https://www.dji.com/goggles-3/downloads)

This repo also reaches the G3's internal radio with a Mac-side flashing tool and an open device payload, without a paid plugin: [docs/ANALOG-FLASH.md](docs/ANALOG-FLASH.md).

## Analog receive on the internal SDR

The Sparrow2 radio die inside the G3 can be reprogrammed into a 5.8 GHz analog receiver: the original antenna and front end stay, a hook runs on the Cortex-M7 AP, an FM-CVBS decoder daemon runs on E3T Linux, and an **ODJI** analog menu appears on the goggles.

Verified on real hardware: Goggles 3 / firmware 01.00.1600 / build 38460 — DUML root ADB, reversible Sparrow2 AP hook injection, 47-channel scan, live spectrum and waterfall, 5/5 UI modules loaded.

Every change is **volatile** (AP ITCM/SHARERAM, no partition writes). Power-cycling the goggles restores the stock digital link and UI.

### Firmware coverage and safety check

- Verified: G3 / `e3t_zv902` / fw 01.00.1400 and 01.00.1600. The bundled SDR sources contain an N3 profile for 01.00.0900, but this app does not install the G3 package on N3.
- Before writing the hook, bringup reads the Sparrow2 AP `do_system_init[omc_init]` slot and compares it with the profile: G3 expects `0000a625` at `0x894`, N3 expects `00028781` at `0x88C`. A mismatch stops immediately — no flash write, no partition change, and a power cycle restores everything. An unknown G3 firmware is refused, not bricked.
- A new firmware needs its own AP layout profile; the free ITCM hook address `0x51000` is shared, only the `do_system_init` table slot moves. The status line shows both the Android build (e.g. 38460) and the SDR module version (`ro.dji.build.version`, e.g. 10.00.67.17).

**Use the app**: the sidebar's analog panel shows goggle status and has **Install analog receive** (payload, `adb` and the DUML enabler are bundled) and **Restore stock**. Only the system Python 3 is required, for the one-time bringup script.

On fw1600 the one-click install starts a second `dji_glasses` through the `su` domain to load the UI modules, and that path sometimes fails during DSP/display init (`ss_dsp_framework_init` / `duss_event_create_client failed`). Symptom: no 1920×1080 surface, so the analog overlay and the ANALOG row in the status menu don't appear. SDR receive, scanning and decoding are unaffected. Injecting the modules into the init-started stock UI process (ptrace/frida, or an LD_PRELOAD wrapper in init rc after disable-verity) is the next step: [docs/UI-INTEGRATION-PLAN.md](docs/UI-INTEGRATION-PLAN.md), [docs/ANALOG-UX-SPEC.md](docs/ANALOG-UX-SPEC.md).

Command line equivalent, for debugging:

```sh
recon/venv/bin/python tools/analog/g3_analog_flash.py        # ADB -> bringup -> daemon -> UI modules
recon/venv/bin/python tools/analog/g3_analog_flash.py --status
```

On the goggles, hold **BACK for 1.2 s** (or tap **ODJI** in the sidebar) for the analog menu: toggle `DIGITAL ↔ ANALOG`, pick a channel, search. Restore with `adb shell 'pkill -x s2_sdr_daemon; setprop ctl.start dji_glasses'` or a power cycle.

The device payload is vendored MIT code ([LAP87/OpenDJI](https://github.com/LAP87/OpenDJI)); this repo adds the macOS rebuild script and a prebuilt artifact: `bash scripts/build-analog-payload.sh`. Reverse-engineering notes, evidence, risks and open items: [docs/ANALOG-FLASH.md](docs/ANALOG-FLASH.md).

## Analog RX plugin (persistent install)

Open **模拟图传** to install the persistent Analog RX plugin. The Mac app bundles the same payload as Analog RX for Windows (`ThirdParty/AnalogRX-Plugin`, about 10 MB).

- **Two different approaches.** The self-built injection above is volatile and depends on process state. This plugin is **persistent**: opkg installs the `pluginloader` runtime into `/blackbox/system/visor` and writes five boot hooks into `/vendor`, so the goggles boot into the visor GUI with the Analog RX menu (frequency and channel, one-button search, DVR). They're mutually exclusive — installing the plugin stops the SDR daemon first.
- **Requirements**: G3 / `e3t_zv902` / **fw 01.00.1600** (`ro.build.version.incremental=38460`), root ADB (the app enables it over DUML), battery above 20%. The install reboots the goggles once at the end.
- **Flash on plug-in**: the standalone installer defaults to on. The full toolkit defaults to off. If enabled, it checks for installation only in the G3 analog tab. At most two attempts per connection, and nothing repeats once installed. Turn the switch off to use the manual button.
- **Buttons**: install (verify bundled payload → permissive → push → device `device_install.sh` → reboot → check `pluginloaderctl` → switch to analog); switch analog/stock; set frequency (5470–5945 MHz, the range the device schema accepts); restore stock (remove hooks); full restore (delete the visor runtime and disable ADB).
- **Restore**: removing hooks restores the stock `/vendor/default.prop` (sha `4f9f2793…`) and moves the four `libvisor-*` hooks to `/data/local/tmp/g3reset/removed-<time>/`; the goggles come back to the stock UI after a reboot. Full restore also deletes `/blackbox/system/visor`, its traces, and sets `adb_enabled=0`.
- **Packaging**: `bash scripts/build-app.sh` copies `ThirdParty/AnalogRX-Plugin/` into `Goggles3 Toolkit.app/Contents/Resources/analog/plugin/`. The standalone download uses `build-installer-app.sh` and `package-dmg.sh`. The app checks every file against `manifest.sha256` and refuses to install a modified payload.

Background and sources: [docs/OPEN-GOGGLES-STUDY.md](docs/OPEN-GOGGLES-STUDY.md) (the Windows OpenGoggles / persistent-root approach), [docs/ANALOG-RX-PLUGIN-SPEC.md](docs/ANALOG-RX-PLUGIN-SPEC.md) (exact install/restore/control commands, ipk list, risks), [docs/RETRO-ANALOG-RX-VS-DIY.md](docs/RETRO-ANALOG-RX-VS-DIY.md) (architecture comparison and playbook), [tools/reverse/README.md](tools/reverse/README.md) (unpack and verify tools), and `ThirdParty/AnalogRX-Plugin/NOTICE.md` (payload origin and hashes).

Same logic from the command line:

```sh
swift build --product g3-analog
BIN="$(swift build --show-bin-path)/g3-analog"
RES="dist/Goggles3 Toolkit.app/Contents/Resources/analog"
"$BIN" --resources "$RES" --plugin-verify              # check the bundled payload
"$BIN" --resources "$RES" --plugin-plan                # dry run: install plan
"$BIN" --resources "$RES" --plugin-plan-restore        # dry run: restore plan
"$BIN" --resources "$RES" --plugin-plan-restore-full   # dry run: full restore plan
"$BIN" --resources "$RES" --plugin-status              # plugin, hooks, runtime state
"$BIN" --resources "$RES" --plugin-install --mhz 5865  # install (reboots the goggles)
"$BIN" --resources "$RES" --plugin-select --mhz 5865   # switch to analog
"$BIN" --resources "$RES" --plugin-deselect            # back to the stock picture
"$BIN" --resources "$RES" --plugin-frequency 5865      # change frequency only
"$BIN" --resources "$RES" --plugin-restore             # remove hooks
"$BIN" --resources "$RES" --plugin-restore-full        # remove runtime, disable ADB
```

## FCC, GPS, and Mac-side analog control

Below the SDR panel:

- **FCC + GPS off**: writes a zero-byte `ham_cfg_support` to the microSD root (the FCC/HAM unlock file) and disables the GNSS receiver. Independent of each other and of the SDR payload.
- **GPS off/restore**: power-gates the Unisoc GNSS through `gnss_power_enable`. `dji_sys` turns the rail back on periodically, so a keeper process writes 0 every 200 ms; restoring kills the keeper and writes 1. Reversible, no reboot, no conflict with flashing.
- **FCC on/remove**: `ham_cfg_support` must sit in the **microSD root** and is read by a stock service at boot. A 128 MB card is enough (the file is empty); a 120 MB card mounted at `/mnt/media_rw/sdcard0` works. The G3 `su` domain can't write that mount, so there are two paths:
  1. **Card into the Mac**: the FCC wizard writes the empty file to a card volume you pick, then you power-cycle the goggles with the card inside. exFAT and FAT32 both work; if macOS mounts read-only, enable writing in Disk Utility first.
  2. **Goggles USB storage mode**: if the goggles export the card over USB (a removable volume such as `/Volumes/1` appears), the wizard lists it and writes there — no card removal. `diskutil eject`, then leave storage mode or reboot on the goggles.
  3. Direct device write (`--fcc on`): only when adbd can write the card; 1600 refuses it through SELinux and says so.
- **Does FCC survive a reboot?** The file stays on the card; a stock service *tries* to read it at boot. Community reports say some firmware after v01.00.1000 may ignore it — worth testing. The app's "FCC enabled" note is only a `/data` marker used when the card isn't readable. The optional "country code US (persistent)" writes `persist.sys.country_code=US`, which does survive.

### FCC wizard, step by step

Five steps, no ADB and no goggles connection needed:

1. Power the goggles off and press the microSD card to eject it.
2. Put the card in the Mac, press **Rescan**, pick the volume.
3. Press **Write file** to create the empty `ham_cfg_support` at the root (no extension).
4. Press **Eject**, or eject in Finder and confirm.
5. Put the card back and power on. The file stays, so every boot reads it again. Check: main menu → **Transmission → Pilot → Channel Mode → Manual** — on FCC, 40/60 MHz shows three channels.

If step 3 says the card isn't writable, macOS mounted it read-only: enable writing in Disk Utility or use another reader.

- Some firmware after v01.00.1000 may ignore `ham_cfg_support`. If 1600 still comes back on CE, the file wasn't read (it wasn't deleted), and a different persistent entry or a downgrade would be needed — that part isn't solved.
- **Don't put `crackconfig` on the card**: on fw1600 `dji_sys` matches its contents against an EU country table (AT..SI) and forces CE. The wizard can remove an existing one. Details: [docs/FCC-REGION-RE.md](docs/FCC-REGION-RE.md).
- **Analog mode from the Mac**: writing `/data/local/tmp/odji/analog.cmd` switches DIGITAL ↔ ANALOG, shows or hides the ODJI menu, tunes band/channel/MHz, and scans. On fw1600 the self-built UI process runs in the `su` SELinux domain and can't read `/dev/input`, so the physical 5D and BACK buttons don't drive the ODJI menu yet.
- **Remote keys**: the panel's arrows/OK/BACK and `g3-analog --key up|down|left|right|enter|back` write `/data/local/tmp/odji/key.cmd`. `mod_analog_menu` handles them through the same `am_input()` as the physical keys — measured `down -> 108`, `enter -> 28`, and BACK opens and closes the menu. That's how you navigate ODJI without event access. Probe results for the stock "transmission/UAV" list are in [docs/STATUS-MENU-MAP.md](docs/STATUS-MENU-MAP.md).

```sh
recon/venv/bin/python tools/device/g3_device_tools.py --status
recon/venv/bin/python tools/device/g3_device_tools.py --gps off
recon/venv/bin/python tools/device/g3_device_tools.py --gps on
recon/venv/bin/python tools/device/g3_device_tools.py --fcc on
recon/venv/bin/python tools/device/g3_device_tools.py --fcc off

"$(swift build -c release --show-bin-path)/g3-analog" \
  --resources "dist/Goggles3 Toolkit.app/Contents/Resources/analog" --analog-on
```

The SDR payload stays volatile: a power cycle resets the Sparrow2 AP hook. The panel's "install on connect" re-runs the one-click install on USB plug-in (off by default). Making it survive a cold boot means moving bringup into the boot flow or changing the SDR firmware — not done, to avoid bricking.

## Analog baseband verification

`g3-iq-decode` takes one wideband FM baseband capture already tuned to the channel. Input is interleaved signed 8-bit I/Q at 10–32 MS/s, arguments in Hz. The decoder discriminates FM from the phase difference between neighbouring I/Q samples, tracks the line period from horizontal sync, and finds fields from vertical sync. OSD burned into the CVBS comes back with the picture. [ITU-R BT.470](https://www.itu.int/rec/R-REC-BT.470)

```sh
swift build -c release --product g3-iq-decode
"$(swift build -c release --show-bin-path)/g3-iq-decode" pal 20000000 < capture.cs8 > preview.y4m
ffmpeg -i preview.y4m -pix_fmt yuv420p preview.mp4
```

`pal` or `ntsc`; add `--invert` after the sample rate if the FM polarity is reversed. Output is 1920×1080 grayscale YUV4MPEG2 with the 4:3 picture centred, one frame per field — 50 fps for PAL, about 59.94 for NTSC. Both modes are checked against synthetic I/Q with OSD marks.

One real capture was checked: NTSC at 5925 MHz, 50 ms, complex float32 scaled to signed 8-bit and decoded at the original 10 MS/s. The discriminator matched the complex-product reference, recovered line sync at about 15.7346 kHz, and produced two complete grayscale fields. [PySDR capture and parameters](https://www.pysdr.org/content/fpv_video)

G3 certification lists a 5.8 GHz SDR at 20 MHz bandwidth. What still needs verifying on the goggles is a continuous I/Q capture entry point and a way to hand new frames to the display and the USB share encoder; the tool currently works on captures made elsewhere. [Goggles 3 RF test report](https://fcc.report/FCC-ID/ss3tkgs323/7183119.pdf#page=9)

More on the USB interface and private bulk channel (enumeration, spontaneous packets, where it blocks): [docs/RECON-USB.md](docs/RECON-USB.md). Visor Companion installer analysis (DUSS primitives, device shell paths, plugin bundle boundaries): [docs/RECON-COMPANION.md](docs/RECON-COMPANION.md). Assistant 2 firmware modules, IM*H v2 containers and the encryption blocker: [docs/RECON-FIRMWARE.md](docs/RECON-FIRMWARE.md). Feasibility of picking analog and searching channels on the goggles themselves: [docs/FEASIBILITY-ANALOG-GOAL.md](docs/FEASIBILITY-ANALOG-GOAL.md).

## Build details and attribution

The app is built for the current Mac's architecture and signed locally. The build downloads and verifies FFmpeg sources, compiles the H.264 and MJPEG decoders, and bundles the sources and licences with the app, so the app uses its own decoder at runtime.

USB video transport is adapted from MIT-licensed Goggle 3 LiveView, with its [licence](ThirdParty/Goggle3LiveView.LICENSE) kept. [Upstream](https://github.com/knpuma/goggle-3-liveview/tree/3edac3b5a3c1099a8cbe2e0dea180dcac33381a8)

Video decoding runs in a separate FFmpeg process, built and distributed under LGPL 2.1 or later. [FFmpeg sources](https://ffmpeg.org/download.html)

The optional command-line Shramko integration retains its [AGPL terms](ThirdParty/shramko-goggles-link/LICENSE) and [notices](ThirdParty/shramko-goggles-link/NOTICE). The Mac sharing UI uses native Swift code.

## License

Original toolkit code is covered by the [MIT license](LICENSE). Bundled components retain their own licenses.
