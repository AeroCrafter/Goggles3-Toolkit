# Vendored: LAP87/OpenDJI (MIT)

Upstream: <https://github.com/LAP87/OpenDJI>
Commit: `c140dbf24e30af73329390961a078cb39a349c94` (`feat(sdr): live-verify over-the-air 5.8 GHz NTSC VTX decode in s2_sdr_daemon and 25.5 MB/s streamraw on G3`)
License: MIT — see [`LICENSE`](LICENSE).

OpenDJI is independent research on personally owned DJI Goggles N3 (`ZV300`) / Goggles 3
(`ZV902`): ADB root, the internal Sparrow2 5.8 GHz SDR stack, and the LD_PRELOAD UI mod
framework used by this project to add analog FPV reception on the Goggles 3. All files under
this directory are copied unmodified except where noted below.

## What is vendored and why

| Path | Purpose |
|---|---|
| `sdr/` | Device-side SDR payload sources: Cortex-M7 AP hook (`s2_ap_hook.c/.ld`), E3T aarch64 `s2_usb3_ctl` / `s2_sdr_daemon`, freestanding `fm_cvbs_demod.c/.h`, `die_probe.c`, and the Python volatile-bringup orchestration (`s2_ap_bringup.py`, `sparrow2_lk_dump.py`). |
| `mods/` | `libodji_loader.so` LD_PRELOAD loader, mod API (`api.h`, `hookkit.h`), and 5 UI mods (`analog-menu`, `sdr-view`, `display-hook`, `menu-inject`, `input-guard`) + themes. |
| `tools/adb_enable.py` | Upstream reference implementation of the DUML ADB-enable scan (protocol/layout reference for `tools/analog/g3_analog_flash.py`). |
| `tools/safe-restore/` | read-only, double-verified partition backup tool (safety net before any future persistent write). |
| `prebuilt/` | **Our** rebuilds of the above C sources on macOS (Apple clang + `rust-lld` + Android NDK r27c). Upstream does not ship binaries; see `scripts/build-analog-payload.sh` in this repo. |

## Modifications applied by this repository

1. `tools/safe-restore/safe_restore.py` — two portability fixes for the goggles' toybox userland:
   - partition reads use `cat <node>` instead of `dd ... bs=4M` (toybox `dd` does not accept the
     `4M` suffix and prints its `N+0 records` summary to stdout, which polluted the backup image);
   - restore writes use `dd ... bs=1048576` (numeric block size accepted by toybox `dd`).
   No other logic changed; all gates intact.
2. `sdr/s2_sdr_daemon.c` — extended `analog.status` telemetry for the host panel:
   added `mode=` (0 digital / 1 analog / 2 scan), `freq_mhz=`, `hsync=` and `cvbs=`
   (FM-CVBS video-lock flag) fields. Only the status writer and its call sites were
   touched; streaming, DSP and RF control code is unchanged.
3. No other source changes to `sdr/`, `mods/`, or `tools/adb_enable.py`.

## Provenance of the verified device state

The G3 used for live verification runs stock firmware `01.00.1600` (build `38460`), which is
newer than the `01.00.1400` the upstream G3 profile was verified on. The Sparrow2 die firmware
images (`/vendor/modem_firmware/sparrow2/*`) have identical sizes to `01.00.1400`, and the
volatile bringup's sanity gates (AP `do_system_init` word, L1C Band-4 word) matched, so the
upstream `-DTARGET_G3_1400` hook works unmodified. Evidence: `docs/ANALOG-FLASH.md`.
