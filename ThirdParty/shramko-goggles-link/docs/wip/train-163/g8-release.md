PASS (1.6.3 candidate 01f0be6, installed copy): R0-R4 pass on program, log and goggles evidence. Goggles STOCK after every stop, the receiver stayed 1.6.2 (`e7bae1f7...9eaebc43`), no tinkerglass line in any run log. NOT VERIFIED by camera: the GoPro was off the USB bus the whole session (no network adapter, "no GoPro answered" on every snap), so no step says what the eyepiece showed. R2a needed its one retry (tool: the game opened at its menu). Nothing was killed.

# G8 release acceptance of 1.6.3 (lead 31, DJI Goggles 3, 06.12.2026 04:03-04:47)

Candidate: `U:/Temp/goggles-video/r163/build-01f0be6/ShramkoGogglesLink-Setup-1.6.3.exe` (train-163 head `01f0be6`).
Installed: saved the way a download is saved, next to 1.6.2's settings in `%APPDATA%`/`%LOCALAPPDATA%` (the program is one file and installs nothing, as in lead 30): `U:/Temp/goggles-video/train-163/g8-release/installed/ShramkoGogglesLink-Setup-1.6.3.exe`. Only that copy ran. It stays there for the owner's head-turn check.
SHA-256 of the installed file: `5358451dc83a30f4d4f622386ed5d4aa719a2a92030582900eba287bb9f2df8d`, 64036647 bytes = the candidate's (checked at 04:04 and by `launch` before each window run; `run_live` printed the same `exe_sha256`).
Goggles: `Goggles3-753XN9N702FSPF`, the only DJI device on the bus. Service mode was still on from the u163-simpose G8, so adb was there from R0.
Driver: `U:/Temp/goggles-video/train-163/g8-release/tools/g163.py` (gs.py with the installed exe, `sha`, `rd`, `grep`, `wev`, `evf`, tagged `stop`/`close`); R2a with `run_live.py sim --cli` (MARK lead 31), `r2seq.py` + `inp.py` for the game menu, `r2help.py` for game-in-front snapshots. Window DOM over WebView2 CDP 9333; the session page over its own CDP port (keys as `Input.dispatchKeyEvent`, the DeoVR play as one `Input.dispatchMouseEvent`).
Log: `U:/Temp/goggles-video/train-163/g8-release/summary.txt`; evidence paths below are relative to that folder.
How runs ended: the window's Stop (`#home-stop`), the window X (WM_CLOSE), or Ctrl+C in the program's own console (R2a). No kill, reboot, setprop or setenforce. Nothing was written to the goggles except by the program.
Lock `C:/dev/.goggles-lock`, holder "lead 31 G8 release 1.6.3": taken 04:04:35, released 04:46:51, absent after.

## Results

| Step | Result | Evidence |
|---|---|---|
| R0 state + camera before; installed SHA = candidate; receiver hash read-only | PASS. STOCK (Enforcing, enforce=1, `/vendor` ro, ours 0, dji_glasses running). Receiver `e7bae1f726a9b5140e99f090fd8fd314b296929f9aafa56eeb7bb62ee9aebc43`. SHA MATCH. Monitor 3840x2160@30. Camera: NOT VERIFIED (GoPro absent) | `reads-S0.txt`, `cam/S0-before.txt` |
| R1 Home Start -> picture | PASS (camera not verified). `picture` after 27.6 s; "picture confirmed: ddagrab + h264_nvenc at 100 fps"; goggles rx 27.5-32.3 fps, sender "shown 31.3 fps"; log "version 1.6.3" | `summary.txt` 04:05-04:07, `%LOCALAPPDATA%/ShramkoGogglesLink/logs/run-20261206-040548.log` |
| R1 no "tinkerglass" line | PASS. 0 lines matching `tinkerglass|guard` in the run log and stdout; 0 in all 8 run logs of this session | `summary.txt` GREP R1-tg, R34-tg |
| R1 Stop -> state; receiver unchanged | PASS. "Stopped. The goggles are back to their own state." in 6.3 s, BAD none, STOCK, receiver = 1.6.2 hash. Window X afterwards: rc 0, STOCK | `reads-R1-stop.txt`, `reads-R1-close.txt` |
| R2a run 1: Liftoff through Steam while streaming | Not counted (tool). The game opened at its main menu this time (lead 30's run loaded the level by itself). Clicks FLY -> Single player -> FLY reached the warehouse level only at 04:15:42; the run closed the game at 04:18:29 (2 min 47 s in the level). Streaming numbers were clean: shown 597 -> 18661, longest stall 3.2 s, late-dropped 0, exit rc 0 | `live/sim-run1/` (`result.txt`, `screen-lvl-a.png`, `inp-*.png`) |
| R2a run 2 (the one retry), `--seconds 480` | PASS. READY 31 s; Steam `-applaunch 1432320` 04:21:35; menu clicks 04:23:50-04:24:04 (the first timed clicks were refused by `inp.py` because Chrome was in front: nothing sent); the warehouse level on screen at 04:24:17; snapshots with Liftoff in front at 04:24:17, 04:24:23, 04:26:23, 04:28:23, 04:29:13 (FPV view, OSD SPD 0 ALT 0 4.20V); the game's X at 04:29:35 = 5 min 18 s in the level. During the game: shown 652 -> 19345, rx 29.6-42.9 fps, longest stall 3.2 s, late-dropped 0. Game gone 2 s after its X, Steam untouched. Ctrl+C at 564 s, exit rc 0. `run_live` said "STOP state after: watchdog state acting", the same known false alarm as lead 30 (O3); its own read says Enforcing, `/vendor` ro, watchdog "04:30:35 the goggles run their own dji_glasses again". My read 04:31:04: STOCK | `live/sim/result.txt`, `events.txt`, `screen-lvl0.png`, `screen-lvl6m.png`, `state-after.txt`, `reads-R2a2-after.txt` |
| R2b Start again -> picture -> window X during the stream -> state | PASS (camera not verified). `picture` after 28.2 s; X with the window in `picture`; rc 0 in 8.0 s; BAD none; STOCK; receiver = 1.6.2 | `reads-R2b-close.txt` |
| R3 Start -> Simulator tab -> Fly | PASS. `picture` after 24.9 s; after `#sim-fly` the window left `picture` and came back in 31.4 s; monitor 1920x1080@60 during the session. Page `https://gsfpv.flyreelstudio.eu/en/fly/?...&utm_term=v1.6.3`, full screen. The profile remembered the onboarding: the scan list came straight up; "Tunis — old town streets" picked by DOM click | `summary.txt` 04:33-04:36, `shots/S2-sim.jpg` |
| R3 "ShramkoGSFPV found" once | PASS. Run log 1, stdout 1 for the whole session | GREP R3-found |
| R3 `headLook()` on, tracking, rate, events (two reads) | PASS. 04:36:32: on true, tracking true, rate 100, events 1881, age 7 ms. 04:36:43: on true, tracking true, rate 100, events 2878, age 9 ms. HUD "DISARMED / THR 0%" | `probes/R3-hl1.json`, `probes/R3-hl2.json` |
| R3 R | PASS. "web360: centre reset"; a bubble `keydown` listener on the page's `window` got `KeyR` (not prevented); yaw 0.02 -> 0.0 | `probes/R3-R-*.json`, EV R3-kl1 |
| R3 Shift+R | PASS. "web360: centre reset"; the page got only `ShiftLeft` | `probes/R3-SR-*.json`, EV R3-kl2 |
| R3 gyro switch (Settings -> Camera -> "Goggles gyro (look around with your head)") off / on | PASS. Opened by the simulator's gear button (key O did not open Settings in this run). Off: `on` false, tracking true, events 14845 -> 15915, forward `[1,0,0]` (head pitch gone). On: `on` true, events 17066 -> 18137, forward `[1,-0.08,0]` | EV R3-gyro-off2/on2, `probes/R3-off2-*.json`, `probes/R3-on2-*.json` |
| R3 status line names F, not B, when not full screen | PASS. F -> `fs` false and "web360: full screen closed (Esc also pauses the simulator); F in the simulator: full screen again"; the next status lines end "... draw p95 30 ms \| F full screen". F again -> `fs` true and the suffix is gone. "B full screen": 0 lines in the whole session | GREP R3-Fline, R3-Fline2, R3-Bcount, `probes/R3-F*.json` |
| R3 Stop from the window -> state | PASS. "Stopped..." in 10.7 s, BAD none, STOCK (Enforcing, enforce=1), receiver = 1.6.2, monitor back to 3840x2160@30 | `reads-R3-stop.txt` |
| R4 Start -> 360 tab -> DeoVR in the head-tracking session | PASS. Start again (`picture` about 25 s after the click); 360 tab, address `https://deovr.com/00ypyv`, Watch; "web360: press play"; one click on the player: "web360: deovr direct hook passed (found True, 5.0 deg -> 4.9942, error -0.0058 ...)" and "web360: deovr 360 player found; head tracking on (3840p, view 70 deg)" | `summary.txt` 04:43-04:44, CLICK R4-play |
| R4 Z, R | PASS. Z: "web360: view 65 degrees" and the status "deovr 3840p \| view 65". R: "web360: centre reset" | `probes/R4-Z-*.json`, `probes/R4-R-*.json` |
| R4 Stop -> state; window X | PASS. "Stopped..." in 10.6 s, BAD none, STOCK. Window X with the window idle: rc 0 in 5.1 s, STOCK. No program process and no browser with `web360-profile` left | `reads-R4-stop.txt`, `reads-R4-close.txt` |

## Goggles state after every stop
STOCK = SELinux enforcing, `/vendor` ro, none of our processes, dji_glasses running. Receiver sha256 at every read: `e7bae1f726a9b5140e99f090fd8fd314b296929f9aafa56eeb7bb62ee9aebc43` (before = after = 1.6.2's).
- R0 04:04:48 STOCK (Enforcing, enforce=1).
- R1 Stop 04:07:38 and X 04:09:05 STOCK (getenforce "Permission denied", rule below).
- R2a run 1 04:20:14 STOCK; run 2 04:31:04 STOCK (Enforcing, enforce=1).
- R2b X 04:32:56 STOCK (rule below).
- R3 Stop 04:40:56 STOCK (Enforcing, enforce=1).
- R4 Stop 04:45:36 and X 04:46:50 STOCK (Enforcing, enforce=1).
SELinux rule: lead 28's. A `getenforce` "Couldn't get enforcing status: Permission denied" from the shell `u:r:su:s0` counts as enforcing when it is not "Permissive" and `/sys/fs/selinux/enforce` is not 0 (there it was "Permission denied" too). In those reads `/data/local/tmp` was also "Permission denied"; lead 30's R1/R3 and the simpose S7 reads had the same.

## Defects and observations
- No product defect found.
- Camera: the GoPro was not on USB from 04:03 to 04:47 (no network adapter, no 172.x.x.51 address). The tools tried every snap and the wired-control toggle; all failed. A person must switch it on or plug it in before the next G8.
- The sender's status lines in the head-tracking sessions showed `late-dropped 54` (simulator, R3) and `late-dropped 21` with `dropped 66` (DeoVR, R4). R2a had late-dropped 0. Not compared with 1.6.2's sessions: not judged.
- `headLook().rate` read 84 once and 65 once (right after a key and right after the gyro switch). All other reads 99-101. The same kind of short dip as in the simpose G8.
- Liftoff now opens at its main menu. Getting to the level needs three clicks in the game (FLY, Single player, FLY) and the game window in front. `r2seq.py` does it with `activate.ps1` before each click.
- Input sent: mouse clicks only into the Liftoff window (`inp.py` refuses any other window; three clicks were refused while Chrome was in front), CDP key and mouse events only into the session's own page, DOM clicks only in our window and the simulator page.
- Privacy: `live/sim/seq-menu*.png` show the owner's Chrome and Telegram windows. Keep them local.

## Not checked
- Anything by camera (see above): what the eyepiece showed in R1-R4.
- Real head turns and the signs of the pose (the goggles lay still; the owner checks separately with this installed copy).
- Flying in Liftoff (no controller; the drone stayed on the ground). The simulator's respawn on R (not looked at).
- Path from zero (1.6.3 does not change the install code), Integra, Goggles 2, a PC without Chrome or Edge.

Cost notes: about 65 replies. Most turns went to R2a (the game opening at its menu, then Chrome in front of the timed clicks: one extra 10-minute run) and to tools around the missing camera. A one-command dry check before the series (GoPro on the bus, the game's first screen, the window in front) would have saved one R2a run and about 12 replies; `r2seq.py` (activate, then click) now covers the game menu.
