# Train 1 (1.3.0) live gate G8, run 3, 2026-12-01 17:35-18:33

Commit under test: `eaea778`. Program: `installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`,
53544240 bytes, SHA-256 `cbd33fde0fea43bfeacdb602e8189fb7be5eb1a4c8dc0a677879e0219a7a8676` (checked first).
Evidence: `U:/Temp/goggles-video/train-1/g8-run3/` (all file names below are relative to it). Driver:
`tools/drive.py` (copy of the run-2 one: own console, stdin `yes`, real Ctrl+C). Lock `C:/dev/.goggles-lock`
17:35-18:33, removed. No ShramkoGogglesLink process before or after. Every run ended with Ctrl+C, rc 0,
quit took 5-6 s; nothing was killed.

Start state: goggles in factory mode (`adb devices` empty), MI_03..07 on `libusb0_device` without its DLL.
Both devices on USB: `Goggles3-753XN9N702FSPF` (Port 4) and `e3t-5VPDKCA00399NQ` (Integra, Port 1).
The owner clicked Yes on the UAC prompt at the first try.

## Items

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | Factory-mode detection, Integra | PASS. `Goggles on USB: stock Goggles3`; Integra only listed as `Other DJI devices on USB: e3t`; the DUML handshake ran once, on `WinUSB iface 4` of the Goggles 3 (`device zv902 fw 01.00.1400`). The run log has no other line about the Integra: no handshake, no identity request, no driver setup. Driver changed only on `MI_04\6&2104C440&0&0004` (Goggles 3). Integra interfaces `6&76028E&0&0003..0007` still `libusb0_device` (`oem109.inf`) during the run, `adb devices` shows only the Goggles 3 (`e3t_zv902`). | runA.runlog.txt l. 8-17, 55-76; 01-usb-drivers-during.txt |
| 2 | Driver setup, enable, deploy, first picture | PASS. `driver setup: exit=0`, `WinUSB driver installed`, `service mode enabled by cmd_id 0x64`, `/vendor gate ok: /dev/block/mmcblk0p15 (ro,...), e3t_zv902`, SELinux `search` at 0x17B6648 -> `one byte write` -> `permissive after 0.1 s` (read-back), `push ... (verified)`, `/vendor is read-only again`, `dji_glasses up with loader`, first frame decoded (`hwdec: first frame 1920x1080`) about 60 s after start. | runA.runlog.txt l. 64-104, runA.console.txt |
| 3 | Stream >= 15 min, no input | PASS. ddagrab + h264_nvenc, 100 fps target, 17:36:25-17:58:23 = about 22 min, no keyboard/mouse from the agent (runA.events.txt has no input line). `Keeping the display and the PC awake while streaming.` logged; the AC display timeout is 900 s, the stream kept 89-91 fps past it (no D1 stall, 0 `ended`/redeploy lines). Start: send 96.3 fps, goggles rx 82.5 fps, dropped 99, lat p50 2.9 / p95 4.4 ms. Middle (17:47): send 91.0, rx 89.2, dropped 229, lat 2.9 / 4.0. End: send 89.3, rx 88.7, dropped 229 (no new drops after the first minutes), lat 2.9 / 4.6. GPU 74 C (17:35, idle) and 76 C (17:57, 25 % util, enc 32 %), 210 MHz both. The program writes a stats line every ~30 s (45 `send` lines) and goggles rx every ~5 s (267 lines), not every 3 s. | runA.runlog.txt, runA.gpu-start.txt, runA.gpu-end.txt |
| 4 | Picture read-back with roundtrip_frame.py, twice | NOT VERIFIED. During the stream the script cannot run without breaking it (it `pkill -9`s the bridge). Read-only reads of `fb_shared` during the stream (tools/fb_snapshot.py) are all black: the normal bridge does not fill it. After the quit (SELinux enforcing again) the script's bridge did not start (`eyepiece_fb.log` still dated 2026-11-29, no bridge pid), yet the script printed `wrote ...png` for h264_nvenc and libx264: both PNGs are the bridge's "WAITING FOR THE PC" screen left in `fb_shared`, not the test pattern (defect R3-1). | snap1.txt, 04-roundtrip.txt, 04-roundtrip-*/ |
| 5 | Idle dim (D10, D6) | PARTIAL. Run B on the owner's live desktop: only 1 dim in 12 min (the desktop keeps changing; the mouse nudge returns the pointer to the same place, so by design it is no picture change). Run C with a full-screen static cover (tools/scene.py, `--idle-minutes=1`): 5 dims (18:16:36, 18:18:33, 18:20:03, 18:21:33, 18:24:34), 120 s of moving content at the end and 170 s in run B: no dim. Resume after a scripted change: 2.0 s, 2.1 s, 1.5 s (3 of 5); the other two resumes (18:21:58, 18:24:39) came from a change not made by the script (unknown source, maybe the owner or a toast). No redeploy (1 `Installing` line, 0 `ended`), goggles rx back to 85-90 fps in the next 5-s line. Resume is 1.5-2 s, not "about a second" (R3-3). | runB.*, runC.scene.txt, runC.runlog.txt |
| 6 | State after normal quit | PASS. `bridge stopped`, `dji_glasses again (nothing of ours loaded)`, `set back to enforcing`; `/vendor ... ro`; no bridge pid; stock dji_glasses running. `getenforce` from the root shell answers `Permission denied` (only possible when enforcing); the program's read-only `--scan-report` reads the kernel word `0x01000100` (disabled 0, enforcing 1). | 06-state-after-runA.txt, 06b-selinux-read.txt, 06c-scanreport.console.txt |
| 7 | Start again from ADB mode, 1 min, quit | PASS. Same path without driver setup, ddagrab+nvenc, last stats send 96.3 fps, lat 3.0 / 4.6 ms; quit rc 0. State: `/vendor` ro, no bridge, stock dji_glasses, enforcing (`0x01000100`). But the state read 0 s after exit (18:29:55) printed `getenforce=Permissive`; 18 s later `Permission denied` again (R3-4). | runD.*, 07-state-after-runD.txt, 07b-scanreport.console.txt, 07c-getenforce-repeat.txt |
| 8 | D7 probe (adb shell sh -s, no push) | Done. Temperature sources DO exist: `/sys/kernel/pmic/temp0` = 80, `/sys/devices/platform/soc/f8100000.apb/f8046000.omc/temp0..4` = 54334 / 52000 / 51000 (likely milli-C), `/sys/kernel/debug/ddr_temp_monitor/temp0` = 60. No battery source: `/sys/class/power_supply` and `/sys/class/thermal` are empty, no props, no logcat lines. The program still says the goggles report no temperature (it reads only thermal_zone) (R3-2). | 08-d7-probe.txt, 08-d7-values.txt |
| 9 | --uninstall, then deploy once more | PASS. `--uninstall` 11 s rc 0: `/vendor/natartos` gone, `/data/local/tmp` holds only `usb_away.log`/`usb_away.sh` (2026-11-29, not the product's, plan says do not delete), `getenforce=Enforcing`, `/vendor` ro. Then a normal run (push verified, stream send 92.7 fps, lat 2.9 / 4.0), quit rc 0: final state below. | runU.*, 09-state-after-uninstall.txt, runE.*, 09-state-final.txt |

No write or command went where the plan forbids: nothing in /system, /vendor back to ro after every write,
no reboot, no setprop; the agent ran only read-only shell commands, the product's own runs and
`scripts/roundtrip_frame.py` (its bridge did not start).

## Defects

- R3-1 `scripts/roundtrip_frame.py` reports success on a stale buffer: when its bridge does not start
  (after a quit, SELinux enforcing) it still pulls `fb_shared` and writes PNGs of the old "waiting" screen.
  It should check the bridge pid / a fresh `eyepiece_fb.log` first. It also cannot be used during a stream.
  Evidence `04-roundtrip.txt`.
- R3-2 D7: readable temperature sources exist (pmic temp0, omc temp0..4, ddr_temp_monitor); the banner
  "the goggles do not report their temperature" is wrong for this firmware. Battery: none found.
  Evidence `08-d7-probe.txt`, `08-d7-values.txt`.
- R3-3 Resume from dim takes 1.5-2.1 s (keyframe thumbnails, 1 a second), above "about a second".
  Evidence `runC.scene.txt`.
- R3-4 (one sighting) `getenforce` read `Permissive` right at program exit after the log line
  `set back to enforcing`; 18 s later enforcing. Possibly the restore lands after the process exits.
  Evidence `07-state-after-runD.txt`, `07c-getenforce-repeat.txt`, `runD.runlog.txt` l. 109.
- Observations: dispout `push_frame vop#0: -1001` errors 9 (run A) and 60 (run D) at stream start;
  run C `late-dropped 12052` around the dims; stats every ~30 s, not 3 s.

## State after (18:32-18:33)

Goggles 3 in ADB/service mode (root ADB until power-off), receiver installed (`/vendor/natartos`: apps,
enabled, inject.sh, mods, natartos_loader.so), `/vendor` ro, SELinux enforcing (`getenforce=Enforcing`,
kernel word `0x01000100`), no bridge, stock `dji_glasses` (pid 15878). PC: WinUSB on the Goggles 3 MI_04
(undo with `--restore-usb`). Integra untouched, still on USB (`09-usb-final.txt`).

## Not verified

- The decoded picture itself (item 4): no working read-back during a stream or after quit (R3-1).
- Display on during item 3 is inferred (keep-awake line, 89 fps past the 900 s display timeout), not seen.
- Five resumes in a row driven by the scene: 3 of 5; the other 2 came from an unknown change.
- That the Integra received nothing at all: only the program's own log (no line about it) and its
  unchanged drivers; no USB capture.
- `cat usb_away.sh` (denied under enforcing).

## Cost notes

- G8 run 3 (~45 turns): most went to item 4 (the script kills the bridge, the read-only copy is black) and
  item 5 (the owner's live desktop never stays static); cheaper: a full-screen static scene and a read-back
  mode of the bridge listed in the G8 items up front, and timestamps on the program's log lines.
