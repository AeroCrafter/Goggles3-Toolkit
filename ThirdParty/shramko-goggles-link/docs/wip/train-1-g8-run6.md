# G8 run 6: live gate of 1.3.0 (defect D and E fixes), 2026-12-02 08:53-09:24

Installer: `installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`, SHA-256
`e386525f59aab46b44da2a7d1c34716b15326b625976d18c1d302c677ae7926f` (checked before the run, matches; this exact file
was run in every item). Branch `train-1` at `c00eec1`. Evidence: `U:/Temp/goggles-video/train-1/g8-run6/`
(`events.log`, `state.log`, `*.state.txt`, `*.one.txt`, `*.ps.txt`, `*-poll.txt`, `run*.console.txt`,
`run*.runlog.txt`, `run*.events.txt`, crops `*.png`, `stack-C-D-I.jpg`, `clips/`, helper `tools/g6.py`).
Limit guard before the lock: 5-hour window 32 % used. Lock `C:/dev/.goggles-lock` taken 08:53 (owner file written),
removed 09:23:39. Goggles 3 only (adb serial `987654321ABCDEF`, `e3t_zv902`, the only ADB device in
`00-devices.txt`); the Integra got nothing.

Clock: the goggles' clock runs 9 s ahead of the PC (every state read takes `date` on the goggles in the same call;
e.g. PC 08:55:00 / goggles 08:55:09). Times below are PC times unless marked "goggles". Watchdog times: no
keep-alive 45 s (90 s before the first), no client 20 s, first client 90 s, stall 60 s.

## Verdict: release pass

All nine items passed by the goggles' own state, with 0 leftovers after every stop, no recovery block in any console
or run log, and every camera look matched. Defect D is fixed live: with the adb server killed and the cable in place
the watchdog acted by itself ("no keep-alive from the PC for 45 s") and reached `done` about 55 s after the kill,
before the first adb call at +81 s.

## How the program was started and stopped

- Clean runs (A = items 1 and 8, F = item 5, U and G = item 6, S and H = item 7, I = item 9):
  `U:/Temp/goggles-video/train-1/g8-run3/tools/drive.py` (own console, real Ctrl+C through AttachConsole +
  GenerateConsoleCtrlEvent). Ctrl+C reached the program every time (helper rc 0, exit rc 0).
- Abrupt runs (B to E): `tools/g6.py` of this run (the run-5 `g.py` and the g8d `d.py` merged; `MSYS_NO_PATHCONV=1`
  in every command): `conhost.exe <exe>` with no options; `close` = WM_CLOSE to the console window; `kill` =
  `taskkill /F` of the two exe processes; `killall` = one `taskkill /F` of the adb server, both exe processes and
  their ffmpeg; `suspend`/`resume` = NtSuspendProcess/NtResumeProcess of both exe processes (not ffmpeg); `one` = a
  single adb call (goggles date, watchdog log, stock lines, ps).
- After every end `tasklist` showed 0 ShramkoGogglesLink processes before the next step. Only one run at a time.

## Found before the first step (08:55:00, `00-found.state.txt`)

No ShramkoGogglesLink process, no lock. Enforcing, `/vendor` ro, stock `dji_glasses` 2219 (ppid 1, natartos maps 0),
svc running, no bridge, no watchdog, `wd_state=done` (log ends with the g8e smoke's stop 08:36:46), leftovers 0.
Receiver files installed (the normal after-quit state).

## Items

| # | Result | What happened | Evidence |
|---|---|---|---|
| 1 | PASS | started 08:55:26, picture confirmed 08:55:51. 640 s with no input: Permissive, 1 client, watching at the start and at +5.5 min; run log end: send 89.0 fps avg, late-dropped 0, goggles rx about 82 fps. Watchdog log of this session (pid 4318): "watching 08:55:38" then only "acting: the PC asked to stop" at the Ctrl+C (goggles 09:06:17); no "keep-alive back after" or "first keep-alive after" line (no gap of 15 s or more). Ctrl+C 09:06:06, rc 0 after 6 s. Stop lines: "the watchdog on the goggles stopped the receiver...", "bridge stopped", "reads enforcing; nothing written", Root ADB note, "Stopped."; no recovery block. +10 s: Enforcing, stock 9434 ppid 1, maps 0, no bridge, ro, no watchdog, done, leftovers 0; `pidof dji_glasses` 9434 | `runA.*`, `01-stream.state.txt`, `01-mid.state.txt`, `01-after-ctrlc.state.txt`, `01-watchdog-log.txt` |
| 2 | PASS: about 4 s | picture in 28 s. WM_CLOSE 09:07:31 (goggles 09:07:40), program gone after 1.6 s; watchdog "acting: the PC asked to stop" goggles 09:07:41, `done` 09:07:44. +35 s: Enforcing, stock 10509 ppid 1, maps 0, no bridge, ro, no watchdog, leftovers 0. Camera: streamed desktop before (`B-stream.png`, taskbar clock 9:07), stock blue DJI screen after (`B-close.png`) | `runB.runlog.txt`, `02-poll.txt`, `02-after-close+35s.state.txt`, `B-stream.png`, `B-close.png` |
| 3 | PASS: 25 s | started again without touching the goggles: picture in 25 s (Permissive, 1 client, watching). `taskkill /F` 09:08:59 (goggles 09:09:08); "acting: no PC client for 20 s" goggles 09:09:30, `done` 09:09:33. +35 s: Enforcing, stock 11662 ppid 1, maps 0, no bridge, ro, no watchdog, leftovers 0. Camera: stock blue (`C-kill.png`) | `runC.runlog.txt`, `03-poll.txt`, `03-*.state.txt` |
| 4 | PASS: about 55 s | picture in 23 s. One `taskkill /F` at 09:10:32 (goggles about 09:10:41) of the adb server 27104, the exe processes 3604 and 28408 and ffmpeg 25416, all SUCCESS. No adb call for 81 s (the camera does not use adb). First read 09:11:50 (goggles 09:12:04; this call started the new adb server): watchdog (pid 11996) "acting: no keep-alive from the PC for 45 s" goggles 09:11:32 = about 51 s after the kill, "receiver stopped", "the goggles run their own dji_glasses again" 09:11:35, `done` 09:11:36 = about 55 s after the kill and about 28 s before the read. State: Enforcing, stock 12978 ppid 1, maps 0, no bridge, ro, no watchdog, leftovers 0. Camera: streamed desktop before (`D-stream.png`), stock blue after (`D-after.png`) | `events.log`, `04-stream.state.txt`, `04-after-lostlink+81.one.txt`, `runD.runlog.txt` |
| 5 | PASS | run E (picture, watchdog 13326) killed 09:12:44 and run F started at once: the new deploy asked the old watchdog to stop ("acting: the PC asked to stop" goggles 09:12:55, done 09:12:59) and started its own (pid 14130, watching 09:13:01). Four polls 25 s apart (09:13:15 to 09:14:32): Permissive, the same bridge and watchdog 14130, watching, 1 client; run log rx about 86-87 fps. Ctrl+C 09:15:24, rc 0; "the PC asked to stop" 09:15:36 goggles, done 09:15:39; +9 s stock 15720, Enforcing, leftovers 0; no recovery block | `runF.*`, `05-poll.txt`, `05-watchdog-log.txt`, `05-after-ctrlc.state.txt` |
| 6 | PASS | `--uninstall` with no other instance (tasklist 0): rc 0 after 15 s, "Uninstall finished: the receiver files were removed from the goggles.", "reads enforcing; nothing written". After it: `/vendor/natartos` no such file, `/data/local/tmp` only `usb_away.log` (and `usb_away.sh`, permission denied; not ours), no watchdog state, log or script, `/vendor` ro, Enforcing, no watchdog, leftovers 0. Deploy again: "[3/6] push loader + mods + bridge + inject (verified)", picture confirmed, rx about 90 fps, Ctrl+C at 85 s, rc 0; +5 s: `getenforce` "Permission denied" (= enforcing), svc running, stock 17415 ppid 1, maps 0, ro, no watchdog, done, leftovers 0; no recovery block | `runU.*`, `06-after-uninstall.state.txt`, `06-ls-after-uninstall.txt`, `runG.*`, `06-after-redeploy-ctrlc.state.txt` |
| 7 | PASS | `--selfcheck` rc 0 after 3 s: `DJI device Goggles3-753XN9N702FSPF (USB\VID_2CA3&PID_0020\987654321ABCDEF) ... -> DJI Goggles 3`, `selfcheck: PASS`. `--goggles Goggles3-753XN9N702FSPF`: "Service mode is on. Installing...", "Receiver is running", READY, picture confirmed; 0 `TwoGoggles` / "not found in service mode" lines, no wait line for the goggles; Ctrl+C at 70 s, rc 0. +5 s: "Permission denied" (= enforcing), svc running, stock 18654 ppid 1, maps 0, ro, no watchdog, done, leftovers 0 | `runS.*`, `runH.*`, `07-after-ctrlc.state.txt` |
| 8 | PASS | `consent.json` moved aside before run A (put back at the end). Run A (stdin an empty file) asked nothing; its first lines are the short notice (`08-notice.txt`), then it reached the picture. Run log: `start notice shown: version 1.3.0, text sha256 5ce8db05...`. No `consent.json` was created by the run | `runA.console-clean.txt`, `runA.runlog.txt`, `08-notice.txt` |
| 9 | PASS: act about 51 s, picture again 26 s after resume | run I (drive.py, 200 s) picture 09:20:02. Both exe processes (17280, 18336) suspended 09:20:16 (goggles 09:20:25), no adb call for 70 s. One read at +70 s: watchdog (pid 18989) "acting: no keep-alive from the PC for 45 s" goggles 09:21:16, done 09:21:19; "Permission denied" (= enforcing), svc running, stock 19918 ppid 1, maps 0, no bridge, no watchdog, leftovers 0. Resume 09:21:26: "The connection to the goggles ended ([WinError 10053] ...)", "Leave this window open...", redeploy (watchdog watching before "[1/6] SELinux permissive"), picture confirmed again 26 s after the resume. Ctrl+C 09:22:58, rc 0 after 6 s; stop lines: "the watchdog on the goggles stopped the receiver...", "bridge stopped", "reads enforcing; nothing written", Root ADB note, "Stopped."; 0 recovery / "watchdog confirmed" / "could not check further" lines. Right after: `pidof dji_glasses` 21278 (getenforce denied). +5 s stock, leftovers 0. Camera: desktop (`I-stream.png`), stock blue during the suspend after the act (`I-susp+58.png`), desktop again (`I-back.png`, clock 9:22), stock after Ctrl+C (`I-stop.png`) | `runI.*`, `09-susp+70.one.txt`, `09-pidof-after.txt`, `09-after-ctrlc.state.txt` |

## Defects

None new. Defect D (gate 5) is closed live by item 4; defect E (smoke) did not come back at any of the six clean
stops (A, F, U, G, H, I).

Defect B (texts) is not checked here; the measured times of this run are: window close about 4 s, process killed
25 s, adb server and program killed with the cable in place about 55 s (act at about 51 s), program frozen (suspended)
about 54 s.

Observations, no code change:
- 6-8 `[goggles] dispout: push_frame vop#0: -1001` lines at the start of each picture (A 7, B 8, G 7, H 6; I after the
  redeploy 7, "errors 7" in the dispout counters); the picture followed every time.
- `getenforce` "Permission denied" after some stops (items 6, 7, 9 and the end): the access cache, = enforcing;
  `pidof dji_glasses` returned the stock pid after every stop of this run.
- No idle dim line in run A (the monitor picture kept changing: a live chat window and the clock).

## Camera

Usable. Fresh frame at 08:55 (`00-fresh-small.png`) shows the eyepiece at about x 965-1060, y 300-395 of 1280x720;
region saved in `region.json` (x 0.735-0.855, y 0.385-0.575 of the frame), stock blue DJI screen in the crop
(`00-fresh-crop.png`). Streamed desktop (dark, Windows taskbar with the PC clock) in `A-stream.png` (8:55),
`B-stream.png` (9:07), `D-stream.png` (9:10), `I-stream.png` (9:20), `I-back.png` (9:22); stock bright blue DJI
screen in `B-close.png` (after the window close of item 2), `C-kill.png`, `D-after.png`, `I-susp+58.png`,
`I-stop.png`. Overview: `stack-C-D-I.jpg`. Clips GX013526-GX013537 in `clips/`. Camera settings saved to
`camera-saved.json` and not changed (only 2 s recordings), so nothing to restore.

## End state (09:23:30, `99-end.state.txt`)

No ShramkoGogglesLink process. Goggles: "Permission denied" from getenforce (= enforcing), `/vendor` ro, stock
`dji_glasses` 21278 ppid 1 (natartos maps 0), svc running, `wd_state=done`, no watchdog, no bridge, leftovers 0.
Receiver files installed (normal after-quit state). `consent.json` is back in place. Lock removed.

## Procedure notes

- No write or command went anywhere the plan forbids: only read-only shell commands on the goggles from the helper,
  no `/system`, no setprop, no reboot, no `--restore-usb`, no Windows administrator prompt.
- In item 4 the only adb call after the kill was the read at +81 s; the GoPro recordings at +50 s use Wi-Fi/USB
  network, not adb.

## Not verified

- A pulled cable and a sleeping PC were not run (no hands; no sleep allowed by the plan). Item 4 and item 9 cover
  the same watchdog rule (no keep-alive) with the link up.
- The exact second of the item-4 kill on the goggles' clock: converted with the 9 s offset of the other reads.
- Item 7 from stock mode after a power cycle (no reboot allowed).

## Cost notes

- g8-run6 (about 25 turns): most turns went to building the merged helper (`g6.py`) and to waiting for the long
  clean runs; a committed helper with a `drive` subcommand that waits for the picture and writes the stop lines
  and the pidof check itself would have saved about five turns.
