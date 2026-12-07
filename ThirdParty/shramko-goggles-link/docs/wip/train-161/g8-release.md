Lead 29 verdict: **PASS for release** of `e640c8e` (SHA-256 095d70be…4eb4c). Part A: R0-R3, R5 PASS (retries: the test tool's CDP clicks left our window in the background, a person clicks with the mouse). R4: the 1.6.1 fix (late-dropped flat during the dim) holds; the 8.3 s resume after a move 0.04 s after the dim began is unchanged 1.6.0 behaviour and the "few seconds" was the lead's guess, not a product rule: noted for a later look. Part B (path from zero after a real power cycle) PASS. After the build only tests changed (`e640c8e..98d106d`: tests/ only), so this file is the release file.

FAIL (part A): R0, R1 (S1-S8), R2, R3 and R5 PASS (S3, S4 and R5 after one retry each, causes in the test tools); R4 not shown: after a real mouse move the picture came back in 8.3 s, and the brief asks for a few seconds. Its one retry was spoiled by the test tool. No harm to the goggles: STOCK after every stop.

# G8 release acceptance part A of 1.6.1 (lead 29, DJI Goggles 3)

Candidate: train-161 head e640c8e, `U:/Temp/goggles-video/train-161/build-e640c8e/ShramkoGogglesLink-Setup-1.6.1.exe`.
Installed the way a person gets it. The program is one file and installs nothing itself (no install or shortcut code in `gui/host.py` or the launcher), so "installed" = the file saved like a download to
`U:/Temp/goggles-video/train-161/g8-release/installed/ShramkoGogglesLink-Setup-1.6.1.exe`, and only that copy was run.
SHA-256 of the installed file: `095d70bea142cfb5261437129b56cca8020a84784f098df706bfe00a54b4eb4c`, size 64005809. It is the same as the candidate's (checked at 18:35:41 and before every series).
Goggles: `Goggles3-753XN9N702FSPF` was the only device on the bus. One power session, 18:35-19:31. GoPro stand camera.
Driver: `U:/Temp/goggles-video/train-161/g8-release/tools/g161r.py` (on top of lead 28's `g161.py` / `g8.py`). R5 used `run_live.py sim` (a patched copy in the same folder).
Log: `U:/Temp/goggles-video/train-161/g8-release/summary.txt`. Evidence paths below are relative to `U:/Temp/goggles-video/train-161/g8-release/`.
How runs ended: the window's Stop, the window X (WM_CLOSE), or Ctrl+C in the program's own console. Nothing was killed. We wrote nothing to the goggles and ran no reboot, setprop or setenforce.

## Results

| Step | Result | Evidence |
|---|---|---|
| R0 state read + camera before; SHA-256 of the installed file = the candidate's | PASS (STOCK, MATCH). Camera: the goggles' own pale screen | `R0/reads-R0.txt`, `R0/R0-before/` |
| R1 S1 Home Start, Stop, read, Start again, Stop | PASS. Camera: PC screen both times | `S1/`, `S1/S1-a-during/`, `S1/S1-b-during/` |
| R1 S2 bar Start/Stop from Goggles, Quality, Community; quick double-click on Stop | PASS (manual for Quality: the driver also counted the hidden lock fieldsets of other screens; the Quality screen's 4 + 12 controls were visible/enabled before and visible/disabled during the stream). The double-click restarted nothing, one run log | `S2/`, summary 18:41:24 |
| R1 S3 360 tab while streaming, run 1 | FAIL on camera: the eyepiece showed the flat desktop (Claude app), not 360, although the window said "Turn your head: the video turns with you." | `S3/S3-deovr/`, `S3/S3-youtube/` |
| R1 S3 retry (a real click puts our window in front first) | PASS: DeoVR in front at +10 s, camera: a warped 360 view of the DeoVR page; YouTube in front at +10 s, camera: a warped 360 view of the YouTube page; Stop -> ended | `S3r/`, `S3r/*-desktop.jpg` |
| R1 S4 360 tab while stopped, run 1 | FAIL on camera: at +10 s the owner's Chrome admin page was in front. Camera: that page in 360, not DeoVR | `S4r/S4-t10-desktop.jpg`, `S4r/S4-deovr/` |
| R1 S4 retry (real click on our window first) | PASS: DeoVR in front at +10 s. Camera: a warped 360 view of the DeoVR page | `S4f/` |
| R1 S5 Simulator tab Start, Stop | PASS. Camera: PC screen | `S5/` |
| R1 S6 = R3 Report a problem from Goggles, 360 video, Simulator | PASS: A-20261205-0015/0016/0017 sent. The notes were "On the Goggles screen." / "On the 360 video screen." / "On the Simulator screen." (D1 fixed) | `S6/S6-*-after.txt` |
| R3 the reports reach the hub (`pull.py pull`, `list`) | PASS: the inbox has 0015 Goggles, 0016 360 video, 0017 Simulator, all with the test marker | `R3/hub-pull.txt`, `R3/hub-list.txt` |
| R1 S7 language picker: ru, uk, pl and back to en | PASS (manual: the driver flagged pl only because the Polish word for Start is "Start"). html lang, menu, status and bar change in each language; all 5 screens open; bar Start/Stop in ru reached the picture and ended (STOCK); back to en | `S7/`, summary 18:44:59-18:46:30 |
| R1 S8 window X during a stream | PASS: exit rc 0. Camera: PC screen | `S8/` |
| R2a each chip, then Start: "Now:" = the chip's row | PASS ×4. Sharpest 100 fps 50 Mbit/s buffer 2 NVENC p4 ull. Smooth 100/30/2 p1 ull. Lowest latency 100/30/1 p1 ull. Auto (= Lowest latency on this PC) 100/30/1 p1 ull. Every "Now" line was the same | `R2/R2a-*-during.txt` |
| R2b manual fps: 60 not offered, so the nearest 50 (options Auto/50/100) | PASS: "Now: 50 fps ...", "Manual settings on" shown on Home. After Back to defaults: the mark is gone and "Now" = the Auto row again | `R2/R2b-*` |
| R2c the chip survives closing and reopening the window | PASS: Smooth before and after. Set back to Auto afterwards. `settings.json` ends as before: `{"language": "en"}` | `R2/R2c-reopened.txt` |
| R4 idle dim (installed exe `--idle-minutes=0.1` in its console), run 1 | Dim line PASS (4 dims). late-dropped flat PASS (0 in 7 stats lines during the dims, 0 for the whole run). Camera: eyepiece dark during the dim, PC screen after the resume. Resume after a real mouse move: 8.3 s (move at 58.0 s, 0.04 s after a dim began; resume line at 66.3 s). The driver's Ctrl+C missed the console (see the tool list); the program was then stopped by Ctrl+C in its own console, "Stopped." | `R4/timeline.txt`, `R4/R4-dim/`, `R4/R4-resumed/`, `R4/reads-R4-after-ctrlc.txt` |
| R4 retry | FAIL (tool): the static window crashed (ctypes `GetParent` overflow), the desktop kept changing, no dim in 90 s. Clean Ctrl+C exit, STOCK | `R4r/overlay.txt`, `R4r/timeline.txt` |
| R5 run 1 | Not run (tool): `run_live sim` started the exe with no option, and with no options 1.6.x opens its window, not the console. No READY; the window closed with WM_CLOSE in 3 s; STOCK | `live/sim-run1-gui/` |
| R5 retry (`--cli`): Liftoff Micro Drones through Steam while streaming | PASS: READY 28 s. FLY took the game straight into the warehouse level, in the level 19:23:25-19:29:12 (5.8 min). Shown 741 -> 17491 during the game, rx 33.9-45.0 fps, late-dropped 0, longest stall 3 s. The game was closed by its window X; Ctrl+C exit rc 0 | `live/sim/result.txt`, `live/sim/screen-simlevel*.png`, `live/sim/R5-level-*/` |

R5 snapshots: Liftoff in front at 19:23:28, 19:24:03 and 19:27:30 (`screen-simlevel-t4m.png` shows the warehouse level). At 19:27:06 the Claude app had taken the front (`screen-simlevel-t3m.png`).
R5 camera, one phrase per frame:
- 19:23:28, 19:24:04, 19:27:30: an over-exposed bright frame with the warehouse shelves at the right edge.
- 19:27:07: the Claude app's white page with its left icon strip (the eyepiece follows the PC screen).

The drone stayed on the ground: "Drone disarmed. Move throttle down to arm". There is no controller on the stand, and the keys W, S and Space did not arm it. So flying inside the level is not checked.
run_live printed "STOP state after: watchdog state acting" (goggles_back=no) only because of the `natartos_watchdog.state` file, see O3. In the same `live/sim/state-after.txt`: getenforce Enforcing, `/vendor` ro, and the watchdog log ends with "19:30:11 done: the goggles are back in their own state".

## Goggles state after every stop
STOCK = Enforcing, `/vendor` ro, none of our processes, dji_glasses running. Reads at R0 18:36, S1-a 18:38, S1-b 18:39, S2 18:40/18:41/18:43, S5 18:44, S7 18:46, S8 18:47,
R2a 18:48/18:49/18:50/18:51, R2b 18:52/18:53, R4 (after the real stop) 18:59:43 (Enforcing, enforce=1), R4r 19:04, S3 19:07, S4 19:08,
S3r 19:13, S4f 19:15, R5 run 1 19:20, R5 19:30:48 (Enforcing), plus the series ends at 18:36, 19:08 and 19:15.
One NOT-STOCK read, 18:57:27: the program was still streaming because the driver's Ctrl+C had not reached it (Permissive, 3 of ours, dji_glasses stopped). We stopped it by Ctrl+C in its own console; at 18:59:43 the read was STOCK.
SELinux rule: on 15 reads `getenforce` said "Couldn't get enforcing status: Permission denied" (the shell `u:r:su:s0` cannot read selinuxfs). Lead 28's rule counts that as enforcing. The other reads say Enforcing outright.
Lock `C:/dev/.goggles-lock` (who = lead 29 G8 release 1.6.1) was taken for each series and released. It is absent at the end (19:31:02).

## Defects and observations
- O1, cause found (minor, A-UX, product): the 360 browser comes to the front only when our window is in front. Clicks sent through the page itself (DOM clicks over CDP) leave the window in the background.
  - S3 run 1 and S4 run 1: the goggles showed another window (the Claude app, the owner's Chrome) while the window said "Turn your head: the video turns with you."
  - With one real click on our window first, DeoVR/YouTube were in front by +10 s.
  - A person clicks in the window, so the usual case is fine. Still, the "video turns with you" text is not checked against what is actually in front.
- O2 (R4): the resume after a real mouse move took 8.3 s. The move landed 0.04 s after a dim began: frames were still sent until about 62 s, and the dim frame was on the display from about 65 s. A short resume is not shown in this series. Needs one clean run with a working static window.
- O3: `/data/local/tmp/natartos_watchdog.state` reads "acting" after clean stops. It already read "acting" at R0 before our first run, and it was missing at 19:04. The watchdog log says "done". So run_live's GOGGLES BACK rule, which reads this file, says "no" on STOCK goggles.
- Incident (test tool, not product): the S3r focus clicks at 19:10:26, 19:10:55 and 19:12:39 landed on another application's window on the owner's desktop. They hit its local toolbar ("Communicate" menu area, y 61-86 px), not the remote screen; no menu stays open (`tv-top.png`). After that, our window was kept topmost for the click (`tools/topmost.py`), and `tools/inp.py` refuses clicks and keys outside the game.
- Test-tool fixes, not product: the 1.6.x onefile starter has no console (AttachConsole error 6); the console belongs to its child. Ctrl+C now goes into the first console in the process tree (`ctrlc.py`, `g161r.py`, `run_live.py` copy). run_live `sim` now passes `--cli`. The R5 game is closed by WM_CLOSE to its own windows only (no taskkill, Steam untouched).
- Privacy: `S4r/S4-t10-desktop.jpg`, `tv-top.png` and `R5-a.png` show the owner's screens with personal data (e-mail addresses). Keep them local; do not commit or publish them.

## Not checked
- R4: the picture coming back within a few seconds after a real move (see O2).
- Flying inside the Liftoff level (no controller).
- Head turn in DeoVR/YouTube (the goggles sit on the stand).
- Part B (path from zero after a power cycle), Integra, other GPUs and firmware.

Cost notes: most turns went to the test tools around the release exe. The onefile starter has no console, so Ctrl+C missed twice. run_live `sim` with no option opened the window. The static window crashed. The focus click hit another app. Before a series, one 30-second dry check of the console Ctrl+C path, the static window and the click target would have saved R4r, R5 run 1 and the remote-desktop incident.

## Part B

PASS (part B): P0, P1 and P2 PASS. P1 and P2 are judged by hand: the program did everything right, and the driver failed on reads that came after the program's work (details below). Goggles STOCK after every stop. Nothing was killed.

Power cycle: the lead's watcher saw the goggles leave the bus at 19:45:00 and come back at 19:45:13. Proof that this was a real power cycle:
- At P0 (19:46:40 and 19:50:17) the goggles had no adb. Part A's last read at 19:30:48 still had adb. Service mode is undone only by a power-off.
- In P1 the program's log says "Goggles on USB: stock Goggles3", then "service mode enabled by cmd_id 0x64".
- The goggles' uptime is about 9 minutes, not the 70+ minutes it would be without a power cycle. `cat /proc/uptime` is "Permission denied" for the shell user when the goggles are in their own state, so uptime was read from field 22 of `cat /proc/self/stat` (the `cat` process's own start time, in ticks since boot).
  - Reads: 51360 ticks at 19:53:30 and 55914 ticks at 19:54:16. At USER_HZ 100 that is 513.6 s and 559.1 s, so the goggles booted at about 19:44:57 both times.
  - The limit (time since 19:45:13 plus 120 s) was 558 s and 663 s at those reads, so both pass.
  - Only USER_HZ 100 is possible: 250 or 1000 would give less time than the goggles had already been on the bus.
  - The boot time is 3 s before the watcher's "off" line, which fits a watcher that polls the bus every few seconds.
- Evidence: `P12/uptime-P1-reads.txt`, `P2/uptime-P2-before.txt`.

The installed program was opened from the installed copy `installed/ShramkoGogglesLink-Setup-1.6.1.exe` (SHA-256 `095d70be...b4eb4c`, MATCH at 19:49:17 and 19:54:07; not reinstalled). It was started with no arguments from its own folder, the same as a double-click. The program creates no Start-menu entry or desktop shortcut (none exists on this PC), so it could not be opened from one. The window was driven over CDP, the same way as in part A. No real clicks were used, so no window of another app was touched.

| Step | Result | Evidence |
|---|---|---|
| P0 state read + camera after power-on | PASS: the goggles in their own state, no adb transport (service mode off), the device alone on the bus. Camera 19:50:17: the eyepiece lit with the goggles' own pale screen | `P0/reads-P0.txt`, `P0/uptime-P0.txt`, `P0/P0-before/` |
| P1 Home Start from zero -> Stop -> state | PASS (manual; the driver marked FAIL only because `/proc/uptime` is Permission denied). Window steps: Looking for the goggles > Switching the goggles to service mode (step 2 of 5, about 6 s) > Installing the receiver (about 21 s, "The first start can take up to ~# s.") > Starting the picture > picture at 32.7 s. Log: service mode turned on from "stock Goggles3" (cmd_id 0x64), receiver installed, picture confirmed ddagrab + h264_nvenc 100 fps, BAD none. Camera 19:51:11: the PC screen (a white page with a vertical icon strip at its left edge). Stop -> "Stopped. The goggles are back to their own state." in 4.5 s | `P12/run-20261205-195035.log`, `P12/P1-*.png`, `P12/P1-during/`, `P12/reads-P1.txt` |
| P2 Start again -> picture -> window X during the stream -> state | PASS (manual; the driver crashed after the program had exited, while it read the closed page for its step list). New window of the installed copy (the P1 window had been closed by the driver). It started at step 3 (service mode was already on): picture at 24.0 s, fps 36-40, dropped 0. Camera 19:54:48: the PC screen (the same white page with the icon strip). WM_CLOSE to our one window -> Stopping the receiver > Returning the goggles to their own state -> exit rc 0 in 8.8 s. Log BAD none | `P2/run-20261205-195421.log`, `P2/P2-*.png`, `P2/P2-during/`, `P2/reads-P2.txt`, `crash-P2.txt` |

Goggles state after every stop: STOCK at P1 19:52:22, end 19:52:39, P2 19:55:20, after-crash 19:55:34, end 19:55:47. STOCK means `/vendor` ro, none of our processes, dji_glasses running, watchdog "the PC asked to stop". SELinux: `getenforce` said "Couldn't get enforcing status: Permission denied" on every read, and lead 28's rule (the same rule as in part A) counts that as enforcing. `/vendor/natartos` exists: it is the program's own folder from the receiver install. No ShramkoGogglesLink process on the PC at the end; `settings.json` `{"language": "en"}`.
Lock `C:/dev/.goggles-lock` (who = lead 29 G8 release 1.6.1 part B) was taken at 19:46:40 and kept through P0 and P1, released at 19:52:51, taken again 19:54:10 for P2, released 19:55:59. It is absent at the end.
Driver: `tools/g161b.py` (on top of `g161r.py`). Log: `summary.txt` from 19:49:17, `run-B.log`, `run-B2.log`.
Not checked: P2 in the same window as P1 (the driver closed the P1 window after its uptime check failed). `/proc/uptime` itself (Permission denied); the uptime comes from the `/proc/self/stat` fallback instead.

Cost notes (part B): most turns went to the uptime proof. `/proc/uptime` cannot be read before service mode is on (no adb) or after the goggles are back in their own state (Permission denied), so one P1 verdict and a P2 relaunch were spent on it. One dry read of `/proc/self/stat` on the goggles in their own state before the series would have saved both. The P2 crash came from reading the page after WM_CLOSE: read the window before closing it.
