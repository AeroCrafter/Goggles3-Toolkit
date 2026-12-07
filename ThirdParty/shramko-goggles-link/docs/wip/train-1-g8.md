# Train 1 (1.3.0) live gate G8, 2026-12-01

Commit under test: `757ac94` (code = `402a513`, G1-G7 PASS in `train-1-gates.md`).
Program: `installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe` (53531865 bytes).
Evidence: `U:/Temp/goggles-video/train-1/g8/` (file names below). Driver `tools/drive.py`: starts the
exe in its own console, stdin from a file (`yes` = tester's first-run consent, fresh `APPDATA`
`appdata-A`), quits with a real Ctrl+C (the user's normal stop) and never kills the program.
Lock `C:/dev/.goggles-lock` held 15:15-15:45, removed. No ShramkoGogglesLink process was running
before (`00-precheck.txt`, `01-procs.txt`: only the user's adb server from 29.11).

## Start state (read-only, 15:08, `02-start-state.txt`)

ADB mode left by the killed 14:25 run: no power-cycle (uptime 10352 s). `adb devices` = `987654321ABCDEF`
product `e3t_zv902`; `Permissive`; `/vendor` `rw`; `eyepiece_bridge` x2 and `dji_glasses` running;
our files in `/vendor/natartos` and `/data/local/tmp`. So the ADB-mode items ran first; every
from-scratch item (DUML path, enforcing start) is "needs owner (power-cycle)".

Runs: A 15:15-15:30 (normal run, Ctrl+C at 870 s), B 15:31-15:44 (`SHRAMKO_HEALTH_STOP_C=20`,
Ctrl+C at 780 s), U 15:44 (`--uninstall`). Logs: `runA/runB/runU.runlog.txt` (program's own log),
`*.console.txt` (all 3 s stats lines), `*.events.txt` (driver times).

## What the Integra received

The program sends no DUML from ADB mode: `reach_service_mode` returns on `adb.find_goggles()`
(getprop `e3t_zv902`) before any PnP/USB open. In the three run logs 0 lines of handshake / identity /
`cmd_id` / `00/ff` (`17-integra-packets.txt`); the Integra appears only in the PnP report line
`Other DJI devices on USB: e3t`. The product has no per-packet log; the DUML path with the Integra
present (at most `00/ff`) needs the factory-mode start.

## t1-a items

| # | Result | Evidence |
|---|---|---|
| 1 Integra plugged in | PASS from ADB mode (0 packets); DUML path needs owner (power-cycle) | `17-integra-packets.txt`, runA log lines 8-12 |
| 2 deploy + picture 10 min | FAIL: run A (gdigrab) PASS, `dispout: pushed 18000 ... errors 0` over 10 min; run B (ddagrab, the first choice) picture froze after ~25 s, twice (defect D1) | runA/runB.runlog.txt |
| 3 health every 10 s | FAIL: always `health unknown`; `/sys/class/thermal` and `/sys/class/power_supply` are empty on this firmware; the program says `temperature not readable on this firmware, no heat pause` | `05-thermal-ls.txt`, runA log |
| 4 quit | FAIL in this start state: bridge stopped (PASS), `/vendor` `ro` after deploy (PASS, `06-midrun-A.txt`), but `getenforce` = `Permissive` and no recovery text: `SELinux: this session did not change it; nothing written` (D3). From scratch: needs owner | `07-after-quit-A.txt`, `14-after-quit-B.txt` |
| 5 `--uninstall` | FAIL: `ls /vendor/natartos` fails (PASS); root ADB/service mode line printed (PASS); `/data/local/tmp/natartos_inject.pid` left (D5); `/vendor` `rw` after: `WARNING: /vendor ... could not be made read-only again` (D4) | `16-after-uninstall.txt`, runU.console.txt |
| 6 power-cycle, deploy again | needs owner (power-cycle) | - |

## t1-b items

| # | Result | Evidence |
|---|---|---|
| 1 send_fps 100 +-2, lat_p95 | FAIL: run A gdigrab 30.3 fps avg (ddagrab probe failed `Operation not permitted`, D2); run B ddagrab 79-90 fps then 0.0 (D1); goggles rx 85-89.8 fps. lat_p95 logged: 3.9-5.4 ms | runA/runB.runlog.txt |
| 2 RTX load 90 s | not run: recon `gpuload.py` not found on this laptop | - |
| 3 USB bitrate | PASS: 1.7-2.2 Mbit/s at 30 fps (A), goggles rx 2.4-2.7 Mbit/s at ~89 fps (B), vs the 40 Mbit/s cap | runA/runB.runlog.txt |
| 4 idle 10 min, mouse back | FAIL (partly): dark frame PASS in A and B (`No input for 10 min, dimming the picture.`, `paused idle`, shown ~1 fps). Back: run A not tested (driver bug, SendInput struct size, fixed, `08-sendinput-test.txt`); run B mouse at 691 s -> `Input or head motion, resuming` -> `The connection to the goggles ended (... no keyframe after drop ...)` -> full redeploy -> picture back (D6) | runB.runlog.txt lines 86-161 |
| 5 forced pause | FAIL: `SHRAMKO_HEALTH_STOP_C=20` had no effect, health stays `unknown`, no pause frame (D7); "threshold restored" cannot be done inside one process (D8) | runB.runlog.txt |
| 6 temperature curves | FAIL / not measurable: no temperature readable; heat wording in t1-c stays as is | `05-thermal-ls.txt` |

t1-c has no G8 items.

## Defects (no code changed in this stage)

- D1 ddagrab + h264_nvenc stream stalls: `send 0.0 fps`, `shown` frozen (2519, later 2000) about
  20-30 s after start, twice in run B; no watchdog, stats say `paused False`, ffmpeg stays alive.
  ffmpeg 9.1 (the bundled one) with ddagrab alone gives 100 fps for 60 s on the same desktop
  (`13-ddagrab91-static-60s.txt`), so the stall is in the sender path. `push_frame vop#0: -1001` x7 at start.
- D2 ddagrab probe fails `Operation not permitted` in run A (all encoders), gdigrab 30 fps for the
  whole session. Likely the display was off (no input for 3603 s, display timeout AC 900 s,
  `12-powercfg-display.txt`); after one input ddagrab probes ok with both ffmpeg 7.1 and 9.1
  (`10-`, `11-probe-*.txt`). No re-probe later in the session. Cause not proven.
- D3 after a killed run (goggles already permissive) a normal run + quit leaves `Permissive` and says
  only in the log `this session did not change it`; plan item 4 wants enforcing or the recovery text.
- D4 `--uninstall` leaves `/vendor` `rw` (remount ro fails while the injected `dji_glasses` runs);
  the warning is printed. Owner must power-cycle.
- D5 `--uninstall` leaves `/data/local/tmp/natartos_inject.pid` (written 15:43 by the inject).
- D6 idle-dim resume does not resume at the next IDR: `no keyframe after drop` -> GogglesLost ->
  stop hook + full redeploy.
- D7 Goggles 3 firmware here exposes no thermal zones / power supplies: heat pause and battery
  numbers can never work as built; t1-b 5/6 cannot pass as planned.
- D8 plan gap: t1-b item 5 "threshold restored -> resume" needs a way to raise the limit in a
  running process (env is read per probe from the process environment).
- Note: PnP shows the Integra composite with instance id `987654321ABCDEF` and the Goggles 3 with a
  generated id `5&1F10FE4B&0&1`, while adb names the goggles `987654321ABCDEF`: both devices
  likely report the same placeholder USB serial, so "USB serial in bus name = adb serial" must not
  be used to choose the device (`03-pnp.txt`, runA log lines 8-12). Not verified further.
- No write or command outside the plan's paths was seen.

## State after (read-only, 15:44, `16-after-uninstall.txt`)

ADB mode, `Permissive`, `/vendor` `rw`, no `eyepiece_bridge`, `dji_glasses` running (pid 27002),
`/vendor/natartos` gone. Not the plan's normal-exit state; it needs the owner's power-cycle.

## Needs owner

One power-cycle (button), then: t1-a 1 (DUML path with Integra), 4 from scratch, 6; t1-b 1 and 4
again after D1 is fixed.

## Cost notes

- G8 run (~30 turns): most went to building a Ctrl+C driver (Git Bash children inherit "ignore
  Ctrl+C"; SendInput struct size) and to waiting for two 13-15 min runs. Cheaper: a committed
  `scripts/g8_drive.py` and a `--stop-after <s>` option in the program.
