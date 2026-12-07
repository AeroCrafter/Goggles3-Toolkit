# Train 2 G8/G9: live check on the Goggles 3 without a person, 2026-12-03

> **Update 17:42:** the second `long` run is `GO` and a camera confirmed the picture in the eyepiece; see the addendum at the end. The verdict below was written before it.

**Verdict.** The 300 s run (`long`) is `STOP`, not `GO`: the 300 s run is not confirmed. Reason, quoted from
`live/long/result.txt` (17:13:07): `STOP link lost: "The connection to the goggles ended (the goggles stopped
answering (connection closed))."`. The picture ran about 108 s (READY 17:11:04, Ctrl+C by the tool 17:12:52), then the
goggles stopped answering and were not on USB at all when `state-after.txt` was read (17:13:03). The cause is not
established. The state of the goggles after this check could not be read.

What the evidence supports, head `0bcca66`, PC with Intel UHD (screen) and RTX 3070 (no monitor):
- G8, partly: `refuse-monitor` GO, `short` GO (60 s of picture, clean stop, goggles back to Enforcing and `/vendor`
  ro), `long` STOP at about 108 s. A 60 s picture is confirmed by the goggles' own display counters; 300 s is not.
- G9: `latprobe` GO, 6023 EP_FRAME rows measured (numbers below, for this PC and this run only).
- Not confirmed on the goggles: the 300 s run, the picture in the eyepiece (nobody and no camera looked), and the
  items in "Not verified".

Lock `C:/dev/.goggles-lock`, holder `run_live`, lane `train-2-live`. Head `0bcca66` (merge of t2-u-libusb0). Tool
`U:/Temp/goggles-video/train-2/tools/` (`README-lead.md`), evidence `U:/Temp/goggles-video/train-2/live/<check>/`,
first short attempt `U:/Temp/goggles-video/train-2/live-attempts/short-1702-tool-stop/`. Nobody touched the goggles
or the cable. The program ran from the source tree (`C:/dev/ggl-wt/train-2/shramko_goggles_link.py`), not from the
built exe. Gates of the same head: `C:/dev/ggl-wt/review-t2/g7-16/summary.txt`. The goggles show as
`Goggles3-<serial>`.

## Table, in the order run

| Check | Time | First line of `result.txt` | Facts (not `None`) | Goggles after (`state-after.txt`) |
|---|---|---|---|---|
| `refuse-monitor` | 17:00 | `GO` | reason: refused before any goggles contact, exit 2; `goggles_contact_lines=0`; `rc=2`; `monitor_line=Monitor 'NOSUCHMONITOR-RUNLIVE' not found. Monitors:`; `push_errors_1001=0`; `ctrl_c_sent=False` | 17:01:08: stock mode, not read (0 adb devices). PnP nodes VID_2CA3 PID_0020: MI_00 usbrndis6 (RNDIS), MI_02 USBSTOR, MI_03 to MI_07 `libusb0_device` (BULK Interface), parent usbccgp, bus `Goggles3-<serial>`. No process of the program (only the tool's python). SELinux and `/vendor` not read |
| `short`, attempt 1 | 17:02 | `STOP unexpected error text: "try ddagrab  + h264_nvenc on the screen's GPU (no copy): no (Failed to set value ... Filter not found ...` | tool stop, not the program (see below) | evidence in `live-attempts/`: ADB on, `getenforce: Couldn't get enforcing status: Permission denied` (known from the watchdog notes), `/vendor ... ext4 (ro,seclabel,relatime)`, `wd_state=done`; watchdog log 17:02:53 "done: the goggles are back in their own state" |
| `short`, attempt 2 | 17:05 | `GO` | reason: picture on the display, shown 42 -> 3108, rx 49.6-79.8 fps, clean stop; `picture=ddagrab + h264_qsv at 100 fps`; `rc=0`; `ready_frames=30`; `gpu_max_c=82`; `send_fps_avg_last=52.4`; `rx_fps_min=49.6`, `rx_fps_max=79.8`; `rx_dropped_first=199`, `rx_dropped_last=199`; `late_dropped_max=0`; `display_drops_last=0`; `dispout_errors_last=5`, `push_errors_1001=5`; `pushed_last=3000`, `returned_last=2998`; `bridge_stopped=True`, `console_stopped=True`, `ctrl_c_sent=True`; `health=unknown`; `selinux_line=SELinux state at 0x17B6648 reads enforcing; nothing written` | 17:06:59: ADB mode (usbser MI_00, WINUSB MI_02 "ADB Interface", usbccgp; one adb device `e3t_zv902`), `getenforce=Enforcing`, `/dev/block/mmcblk0p15 on /vendor type ext4 (ro,seclabel,relatime)`, `wd_state=done`, goggles `ps` shows no receiver, bridge or inject process (adbd, logd, logcat and system daemons only); watchdog log 17:07:00 "SELinux state at 0x17B6648 set back to enforcing", "done: the goggles are back in their own state". Our processes on the PC: none left (the tool's ffplay test pattern was still running, it ends by itself) |
| `latprobe` | 17:08 | `GO` | reason: G9 measured, 6023 EP_FRAME rows, session `9f7c8ed9...`; `picture=ddagrab + h264_qsv at 100 fps`; `rc=0`, `probe_rc=0`; `gpu_max_c=81`; `send_fps_avg_last=99.0`; `rx_fps_min=93.2`, `rx_fps_max=100.0`; `rx_dropped_first=99`, `rx_dropped_last=99`; `late_dropped_max=0`; `display_drops_last=0`; `dispout_errors_last=7`, `push_errors_1001=7`; `pushed_last=6000`, `returned_last=5998`; `summary=True`; `bridge_stopped=True` | 17:10:00: same as `short` after: ADB mode, Enforcing, `/vendor` ro, `wd_state=done`, no receiver process; watchdog log 17:09:50 "done: the goggles are back in their own state". The launcher child of `run_goggles.py` is gone (`launcher exited with 0`) |
| `long` | 17:10 | `STOP link lost: "The connection to the goggles ended (the goggles stopped answering (connection closed))."` | `rc=0`; `ctrl_c_sent=True`, `console_stopped=True`, `bridge_stopped=False`; `picture=ddagrab + h264_qsv at 100 fps`; `shown_first=42`, `shown_last=5990`; `rx_dropped_first=199`, `rx_dropped_last=202`; `rx_fps_min=49.4`, `rx_fps_max=80.5`; `send_fps_avg_last=57.2`; `late_dropped_max=0`; `display_drops_last=0`; `dispout_errors_last=8`, `push_errors_1001=8`; `pushed_last=6000`, `returned_last=5998`; `gpu_max_c=82`; `health=unknown` | 17:13:03: PnP nodes VID_2CA3: `none`; `no DJI 2ca3:0020 device on USB`; `goggles not read: 0 adb devices`. SELinux and `/vendor` not readable. No program process (the tool's ffplay and python only). `selinux_line=None` |

## `long`: what the files show about the loss

- `events.txt`: 17:10:35 test pattern ffplay for 420 s; 17:10:38 program started; 17:11:04 READY at 26 s (30 frames
  on the display); 17:12:52 Ctrl+C sent at 135 s on the "link lost" line; 17:12:53 exit rc 0 after 135 s.
- Run log (`run-20261203-171038.log`) and `console.txt` have no timestamps. The last 20 s before the loss, by the
  `rx` lines (pose samples 10021 -> 11021, about 100 per second), contain: `rx 67.1 fps, 20.14 Mbit/s` (pose
  samples 10021); `stream: 1920x1080 H264 @50 fps` (the receiver restarted at 50 fps; console: `autotune
  step-down: 100 fps 30.0 Mbit/s -> 50 fps 30.0 Mbit/s, restarting the encoder in the same connection`); `rx 52.4
  fps, 20.13 Mbit/s, dropped 202` (dropped 199 -> 202); `dispout: pushed 6000, returned 5998, ... errors 8`; `rx 49.4
  fps, 29.62 Mbit/s, dropped 202, pose samples 11021`. The last stats line: `send 57.2 fps avg | 29.4 Mbit/s |
  keys 98 | late-dropped 0 | shown 5990 dropped 202 decode 3108us ... paused False | health unknown`. No warning, no
  pause, no `Goggles health warning`, no receiver error line appears before the loss. Earlier in the same run the
  autotune stepped down (100 -> 50 fps), up (50 -> 100 fps) and down again (the console lines above). The files do
  not say why the autotune moved.
- After the last `rx` line the run log has `receiver not stopped: the goggles did not answer over ADB (check the USB
  cable and that they are switched on); this run had already changed their settings for the receiver, so switch the
  goggles off and on before flying`, then `The connection to the goggles ended (the goggles stopped answering
  (connection closed)).`, `Leave this window open: the picture comes back by itself when the goggles are there
  again.`, the "receiver not stopped" text a second time, `Stopped.` The `console.txt` has the "connection ended" and
  "Leave this window open" lines and `Stopped.` (the "receiver not stopped" text is in the run log only).
- The cause is NOT established. Possible, not shown by any file: the goggles switched themselves off (battery or heat;
  they had been on and on the cable since about 13:13 per the lead's notes, the firmware reports neither temperature
  nor battery to the program). A reboot is less likely, as a rebooted unit returns to USB within a minute, per the
  lead. The two later readings (17:13:20 and 17:13:44) named in the brief are not in any evidence file I could find;
  `state-after.txt` (17:13:03) is the only file reading. The state of the goggles after this check could not be read,
  and what the watchdog on the goggles did after the loss is not known: no file shows it.

## Driver on this PC

- The goggles sit on DJI's `libusb0_device` driver in stock mode: `state-before.txt` (17:01:50) of the first `short`
  attempt and `state-after.txt` of `refuse-monitor` show MI_03 to MI_07 with `service=libusb0_device`, none on
  WinUSB.
- Run log of the first `short` attempt (17:02) names it:
  `USB link: libusb0_device.dll (dji layout); interfaces: 3 ff/43/01 ... 7 ff/43/01`, then `DJI Goggles 3, firmware
  01.00.1400 - turning on service mode (temporary, until the goggles are switched off)...`, `handshake ok
  (libusb0_device.dll iface 4) device zv902 fw 01.00.1400`, `service mode enabled by cmd_id 0x64`. No setup request
  or administrator prompt appears in any run log of this day.
- Correction to the brief: this was so only in the first `short` attempt (the goggles were in stock mode, 17:01:50).
  From the second `short` attempt on the goggles were already in service mode and the logs say `Goggles on USB: adb
  Goggles3` with `MI_00 driver=usbser`, `MI_02 driver=WINUSB` (the ADB interface DJI's firmware shows in service
  mode); there the libusb0 line is only `DJI USB libraries: C:\WINDOWS\System32\libusb0_device.dll,
  C:\WINDOWS\System32\libusb0.dll`. So the libusb0 path was exercised live once.
- The earlier one-time USB setup with an administrator prompt (16:08) is not in these evidence files; it is described
  in `docs/wip/train-plan/t2-u-libusb0.md`.

## Things to look at

1. `short` 52.4 fps sent on a 100 fps setting and `rx` 49.6-79.8 fps, against `latprobe` 93.2-100 fps. Differences in
   the files: in `short` and `long` the console shows `autotune step-down: 100 fps 30 Mbit/s -> 50 fps 30.0
   Mbit/s` and the run log `stream: ... @100 fps` then `@50 fps`; `latprobe` runs the launcher probe mode
   (`--latprobe 60`, `meta.json`: fps 100, mbit 40, source desktop), shows one `@100 fps` line and no autotune line.
   The ffplay `testsrc2` pattern runs in `short` (180 s) and `long` (420 s), not in `latprobe`. Same encoder line in
   all three (`ddagrab + h264_qsv at 100 fps`). `keys` at the last stats line: short 62 (shown 3108), long 98 (shown
   5990), latprobe 33 (shown 3165). Start: 30 Mbit/s in short and long, 40 in latprobe. The files do not say why the
   autotune stepped down.
2. Second `short` attempt console, in print order: line 1 `Automatic tuning: fps preset, 100 fps 30 Mbit/s, first try
   h264_qsv (fixed order; `--tune-full` measures this PC).`; the first probe printed: `  try ddagrab  + h264_nvenc on
   the screen's GPU (no copy): no ([fc#0 @ ...] Error applying option 'w' to filter 'scale_d3d11': Option not found |
   Error : Option not found)`. Then `try ddagrab  + h264_nvenc: ok`, `skip h264_amf  : no amd graphics adapter`, `try
   ddagrab  + h264_qsv   on the screen's GPU (no copy): ok`, then `Streaming with Intel (ddagrab, on the screen's GPU,
   no copy), 100 frames per second.` So the probes ran nvenc (on the screen's GPU) first, then nvenc with a copy,
   then amd (skipped), then qsv, although the notice says the first try is `h264_qsv`; the files do not explain the
   order. Note: attempt 1 printed `Filter not found` (ffmpeg 7.1 of the tool, no `scale_d3d11`), attempt 2 prints `Option
   not found` for the same probe (a different ffmpeg; the ffplay in the process list of attempt 2 is `ffmpeg-9.1-full_build`
   from WinGet). I did not find in the evidence which ffmpeg path the program itself used in attempt 2.
3. `dropped` at the start: short 199, long 199 -> 202, latprobe 99. `push_errors_1001`: short 5, latprobe 7, long 8
   (counted, not a stop). GPU temperature max: short 82 C, latprobe 81 C, long 82 C (`gpu_max_c`; refuse-monitor
   None, `temp_util_enc` 77 in its state-after).
4. `long`: `shown` 42 -> 5990, `dropped` 199 -> 202, `late-dropped` 0, `display_drops` 0, pushed 6000 / returned 5998,
   no pause or warning line; autotune down, up, down; ended with the link lost at about 108 s after READY (see above).
5. `latprobe` summary for this PC and this run (copied from `probe-run/summary.txt`; not for README, FAQ, STATUS or
   replies to people): sent AUs 6129, decoded on PC 6129, FRAME reports 6023, pongs 61, never reported 106.
   - A present->send (PC): p50 35.90, p95 44.36, p99 46.70 ms (n=6119).
   - B send->goggles recv: p50 3.86, p95 4.88, p99 6.15 ms (n=6023).
   - C goggles recv->display push: p50 2.92, p95 4.56, p99 6.05 ms; of it decoder submit->out p50 2.87, p95 4.49 ms.
   - send->display push: p50 6.80, p95 8.97 ms; TOTAL present->display push: p50 42.97, p95 51.65, p99 54.70, max
     609.31 ms. Clock fit: drift 3.0 ppm, residual max 0.138 ms.
   - Decode histogram (2 ms bins, n=6023): 2-4 ms 5582, 4-6 ms 387, 6-8 ms 41, 8-10 ms 7, 10-12 ms 3, 12-14 ms 1,
     14-16 ms 1, 18-20 ms 1; "decode time: one hump". Repeated captures 711, skipped 13; send fps 100.0.

## First `short` attempt (17:02), stopped by the tool

`short-1702-tool-stop/result.txt`: the tool sent Ctrl+C at 31 s on the probe line `try ddagrab  + h264_nvenc on the
screen's GPU (no copy): no (Failed to set value 'ddagrab=...scale_d3d11=w=1920:h=1080:format=nv12[v]' for option
'filter_complex': Filter not found | E...)`, as an unexpected error text. The program printed `Stopped.` and left
(rc 0 per the lead; its console has 16 lines). Tool changes after it, per the lead (not re-checked here): probe lines
`try ...: no (` allowed, test added; the tool runs the ffmpeg of the installer. State before it
(`state-before.txt` 17:01:50): stock mode, 0 adb devices, goggles not readable. What was already installed is not
shown by that file; the watchdog log read afterwards has an older entry `00:09:47 receiver stopped` ...
`00:09:51 done`, so files of an earlier run (the p132 G8 night session, per its time) were on the goggles before this
day's first start.

## Not verified

- The picture in the eyepiece: no person and no camera looked. The proof is the goggles' own display counters
  (`shown`, `dispout: pushed/returned`).
- The path from power-off with nothing installed: the goggles were not power-cycled; before the first attempt they
  were in stock mode and not readable, and an older watchdog log (00:09:47) was already on them.
- 300 s of picture (`long` STOP) and the state of the goggles after it.
- `--play360` on the goggles; valid `--monitor` and `--fps` values on the goggles (only the refusal of a bad
  `--monitor` was run); a second DJI device on USB; firmware other than 01.00.1400 (named by the log); Integra,
  Goggles 2, N3; AMD and Intel-only PCs.
- The built exe was not used for the live run: the program ran from the source tree with the shipped ffmpeg per the
  lead.

## Addendum, 17:35-17:42: second `long` run and the camera check

**Verdict after the addendum: on Goggles 3 the checks `refuse-monitor`, `short` (60 s), `latprobe` (G9) and `long`
(300 s) are `GO`, and a camera confirmed the picture in the eyepiece. The parts listed under "Still not verified"
stay "not confirmed on the goggles".**

- **Why the first `long` run lost the goggles at 17:12:52.** The owner unplugged the goggles to put them in front
  of the camera (his message at about 17:15; later: the goggles were off, he plugged the cable in and switched
  them on). So that run shows the program's reaction to a cable pulled by hand: the calm "connection ended" line,
  a clean exit on Ctrl+C, rc 0. Its evidence moved to
  `U:/Temp/goggles-video/train-2/live-attempts/long-1710-link-lost/` (the paths `live/long/` above mean that
  folder now).
- **Windows did not enumerate the goggles after the re-plug.** Device Manager showed `Unknown USB Device (Device
  Descriptor Request Failed)` (`USB\VID_0000&PID_0002`, port 4; attempts at about 17:16 and 17:29:24). The
  sequence before it: cable in while the goggles were off, then power on. Restarting the failed node and a
  rescan did not help; restarting the parent USB root hub did (`C:/dev/ggl-wt/lead-tools/usb_port_reset.ps1`, log
  `C:/dev/ggl-wt/review-t2/usb-reset-16.log`, 17:33-17:35; the Windows administrator prompt was approved by the
  owner). The goggles came back as `Goggles3-<serial>` on port 4 with the serial-based instance id. The cable was
  not touched. Nothing was sent to the goggles by that script (PnP operations on the PC only).
- **Second `long` run, 17:35:38-17:41:42**, head `880e07f` (the code of `0bcca66`, documents only on top), evidence
  `U:/Temp/goggles-video/train-2/live/long/`: `GO`.
  The goggles had been power-cycled by the owner, so this start went the whole way from the normal mode:
  - `USB link: libusb0_device.dll (dji layout); interfaces: 3 ff/43/01 eps=['0x03', '0x84']; 4 ff/43/01 eps=['0x04', '0x85']; 5 ff/43/01 eps=['0x05', '0x86']; 6 ff/43/01 eps=['0x06', '0`
  - `DJI Goggles 3, firmware 01.00.1400 - turning on service mode (temporary, until the goggles are switched off)...`
  - `handshake ok (libusb0_device.dll iface 4) device zv902 fw 01.00.1400`
  - `natartos_watchdog.sh: already on the goggles, unchanged`
  - `natartos_loader.so: already on the goggles, unchanged`
  - `hook_overlay.so: already on the goggles, unchanged`
  Facts of `result.txt`: `shown` 35 -> 15811, `dispout` pushed 15600
  returned 15598, display drops 0, late-dropped max 0,
  `rx` 33.0-88.5 fps, send avg at the end 53.2 fps (ffplay
  pattern on the screen, as in `short`), `push_errors_1001` 5, GPU max 82 C,
  stats lines 100, clean stop after the tool's Ctrl+C, rc 0,
  `SELinux state at 0x17B6648 reads enforcing; nothing written`. `state-after.txt`: `/vendor` mounted `ro`; nodes `usbser`, `WINUSB` (ADB interface),
  parent `usbccgp`; the tool's own `getenforce` over adb is refused without root (the program's line above is the
  SELinux proof).
- **Camera check** (GoPro HERO13 over USB, tool `U:/Temp/goggles-video/camcheck/`, journal `journal.jsonl`; the
  laptop screen shows a checkerboard that toggles at irregular intervals for 8 s, the camera films the laptop
  screen and the eyepiece together):
  - during the stream, 17:37:04, label `g3-live`: `EYEPIECE FOLLOWS SCREEN: yes eye_frac=0.996
    eye_median_corr=0.992 lag_ms=67 screen_toggles=17 screen_pc1=0.997 frames=240`;
  - after the stop, 17:42, label `g3-after-stop`: `EYEPIECE FOLLOWS SCREEN: no eye_frac=0.0 screen_toggles=17`.
  This is the first confirmation by a camera that the eyepiece of Goggles 3 repeats the PC screen while the
  stream runs and does not after the stop. `lag_ms` is what the camera sees in 33 ms steps; it is not a latency
  figure for people. After the hub restart the camera refused the shutter (HTTP 500) until wired USB control was
  switched off and on again.
- **Still not verified:** a start with nothing installed on the goggles (the receiver files were already there);
  `--play360` on the goggles; valid `--monitor` / `--fps` values; a second DJI device on USB; other firmware than
  01.00.1400; Integra, Goggles 2, N3; AMD and Intel-only PCs; the built exe in a live run (the program ran from
  the source tree with the ffmpeg the installer ships); which driver carried the USB link in this run if no line
  above names it.

## Addendum 2026-12-03 evening: the built installer 1.4.0 (lead chat 17)

**Installer.** `ShramkoGogglesLink-Setup-1.4.0.exe`, 57,929,098 bytes, SHA-256
`68586c3e4a3534b526e5180b15f9fe00369543e5cdb953dafcba66a2df7b9f38`, built from `b012740`
(`C:/dev/ggl-wt/review-t2/g7-17c/summary.txt`: gates 7 run, 0 failed, G4 1099 passed and 1 skipped; `--selfcheck`
PASS, 3 PASS lines). CI run 47186138675 green on windows-2022 and ubuntu-24.04 (per the lead). Every run below has
`exe_sha256=68586c3e...` and `head=b012740` in its `result.txt`. One Goggles 3, firmware 01.00.1400, 20:46-21:21.
Evidence `U:/Temp/goggles-video/train-2/live/<check>/`; laptop screen log
`U:/Temp/goggles-video/train-2/live360/screen-evidence.txt`.

### Runs, in the order run

| Check | Tool verdict (first line) | What it proved | Evidence |
|---|---|---|---|
| `short` (60 s picture) | `GO` | shown 56 -> 6036, rx 91.0-100.2 fps, send 99.1 fps avg at the end, `ddagrab + h264_qsv at 100 fps`, late-dropped 0, display drops 0, clean stop, rc 0, `SELinux ... reads enforcing; nothing written` | `live/short/` |
| `play360-refuse` (broken file) | `STOP the launcher did not end by itself (Ctrl+C needed)` | A tool stop, not a program fault. The refusal worked: one line `360: cannot play broken360.mp4: no video stream (...)... nothing was started`, `goggles_contact_lines=0`, rc 2. The program then waits for Enter in its own window; the tool expected it to end alone | `live/play360-refuse/` |
| `play360-keys` (Space, Right x2, R) | `STOP late-dropped 99 (plan: 0)` | No error text. The pause worked (`pause_lines=1`; shown 113 -> 1506). Two quick presses of Right moved the time 12.8 s where the tool expected 20 s (V4 fail). The 99 late-dropped frames are on the first status line only; the second shows 0. Yaw was 0 before and after R, so the reset key proves nothing. One autotune step-down, no error text | `live/play360-keys/` |
| `play360` (200 s 3840x1920 test clip, Esc after 150 s) | `STOP V1 fail: pose median 50 Hz ... (pass >= 90 Hz)` | The only failed item is the pose rate: 50 Hz measured against a plan value of 90. Passed: Esc stop (V7), yaw drift 0 deg over 142.9 s (V2), clock +141 s in 142.9 s wall (V5). `GL_RENDERER Intel(R) UHD Graphics`, decode `hwaccel cuda`, `pipe360 + h264_nvenc`, send 54.1 fps avg at the end, rx 46.7-68.2 fps, shown 112 -> 7693, late-dropped 0, display drops 0, render p95 max 12.9 ms. Two autotune step-downs, no error text | `live/play360/` |
| `sim-bg-keep` (Liftoff: Micro Drones behind another window) | `STOP late-dropped 14 (plan: 0)` | 14 late-dropped frames under full GPU load (`sim2-*`: 100 %, 82-85 C). The picture never stopped: shown grew in every phase (163 -> 1662, 1962 -> 13623, 16922 -> 19622; longest stand 3.1 s), rx 94.3-100.2 fps, display drops 0, goggles back (`GOGGLES BACK: yes`) | `live/sim-bg-keep/` |
| `sim` (Liftoff: Micro Drones in front, in a window) | `GO` | Shown grew in every phase (259 -> 1759, 1759 -> 7966, 9342 -> 10843; longest stand 3.1 s). rx fell to 40.5 fps while the game ran (`sim3-*`: game in front, GPU 84-89 %) and stayed 50.0-50.2 after it; autotune stepped down once. late-dropped 0, display drops 0, clean stop, rc 0, goggles back | `live/sim/` |

The simulator in both `sim` runs: Liftoff: Micro Drones started through Steam (`steam.exe -applaunch 1432320`)
20 s after READY, about 2 minutes, in a window, on its menu screens (its own log shows the main menu loaded, per
the lead). The `activate` lines of `screen-evidence.txt` show the game brought to the front during `sim`.

### The first build of tonight and its defect

The first installer (SHA-256 `89bef084...`, from `081b930`), runs in
`U:/Temp/goggles-video/train-2/live-17-attempts/exe1/`: `short` was `GO` (shown 154 -> 5726); the 360 player
printed a Python traceback when it was closed with Esc (`exe1/play360`: `STOP a traceback`) and when autotune
restarted the encoder (`exe1/play360-keys`: `Exception in thread vr360-decode:` after the step-down line). Fixed in
commit `83205ec` (independent review `C:/dev/ggl-wt/review-t2/p360fix-review.md`: SHIP), then rebuilt into the
installer above. The rebuilt installer printed no traceback in `play360` or `play360-keys`.

### Invalid simulator runs

Three earlier simulator runs are INVALID: they say nothing about simulators. The game was started as its exe file,
not through Steam; the screen showed "Steam not initialized" and no simulator ran. Folders
`live-17-attempts/sim-no-steam/`: `sim-borderless` (20:59, tool `STOP` on a watchdog line), `sim-exclusive`
(21:04, tool `GO`), `sim-direct-exe` (21:10, tool `GO`). The lead reported the first of them as passed before
looking at the screen; the owner caught it. The tool's `GO` there only means the picture kept going while an
exe that did not run a game was started.

### What the camera saw

During `play360` (`live/play360/result.txt`): `camera play-a: verdict lit, disc mean 237.5, background 82.0`;
`camera play-b: verdict lit, disc mean 236.7, background 82.3`; `camera after: verdict lit, disc mean 192.4,
background 82.5`; mean abs difference in the disc between the two playback frames 1.27. The frame is overexposed;
the content is not readable. The camera shows "lit" only, not the 360 picture and not head following.

### Changes of the test tool tonight

- Display queue rule: it now looks at the deepest sample (pushed - returned) with limit 3. The old rule looked at
  the last sample with limit 2; the accepted 300 s run and these runs sit at 2-3 (`tools/live_lib.py:506-511`).
  First `short` of tonight stopped on the old rule: `live-17-attempts/short-1/` (`display queue 3 deep`).
- A stop when the shown counter stands while frames are sent (`picture stalled: shown did not grow ...`,
  `tools/live_lib.py:192-206`).
- `--exe PATH` runs the built installer instead of the source tree; `--app-name` names the real game exe when
  `--app` is only its starter (Steam) (`tools/run_live.py:92-96,400-402`).

### Not run

- Head turn in the 360 player (V3 needs a person); a real 5.7K or 8K 360 file (only the 3840x1920 test clip ran).
- Exclusive fullscreen; flight inside a level (only menu screens); Liftoff, Uncrashed, FPV Logic (only Liftoff:
  Micro Drones ran); a display-mode change during the stream.
- A first install on goggles without the receiver files; a second DJI device on USB.
- Other GPUs (only Intel UHD + RTX 3070 laptop), other firmware than 01.00.1400.
- A flat (not 360) video with `--play360`: the code does not detect it (a GoPro clip probes as `360 none
  (default)`, `tools/README-lead.md` "Know before the first live command"), so it was not run.

Cost note (texts worker, chat 17): most turns went to finding which run held the autotune step-downs and where
the tool rule changes live; a per-run line count of `step-down`/`Traceback` in `result.txt` would have saved them.
