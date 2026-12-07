# G8 run 5: live gate of 1.3.0 (gate-4 fix), 2026-12-02 06:19-06:48

Installer: `installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`, SHA-256
`d04971d6ebbb8ffa5ff9cced828205aab3d6e39d208b15c27e09f063c781fe79` (checked before the run, matches). Branch `train-1`
at `ffe4304`. Evidence: `U:/Temp/goggles-video/train-1/g8-run5/` (`state.log`, `events.log`, `*.state.txt`, `*.ps.txt`,
`*-poll.txt`, `run*.console.txt`, `run*.runlog.txt`, `run*.events.txt`, `clips/`). Lock `C:/dev/.goggles-lock` taken
06:19, removed at the end. Limit guard before the lock: 5-hour window 58 % used. Goggles 3 only (adb serial
`987654321ABCDEF`, `ro.product.device` e3t_zv902, the only ADB device); the Integra got nothing.

Clock: the goggles' clock runs 9 s ahead of the PC (item 2: PC poll 06:33:28 saw `done`, the watchdog logged it at
06:33:37). Times below are PC times. Watchdog times: no client 20 s, first client 90 s, stall 60 s.

## Verdict: NOT a release pass

Items 1, 2, 3, 5, 6, 7, 8 passed, with no leftover `tr` or `sh` after any stop (defect A of run 4 did not come back).
**Item 4 failed**: after the PC's adb server and the program were killed with the cable in place, the goggles were
still in the receiver state at +82 s and came back only 24 s after the next adb call on the PC started a new server
(defect D below). The camera could not see the eyepiece, so no camera look counts.

## How the program was started and stopped

- Clean runs (A, F, U, G, S, H): `U:/Temp/goggles-video/train-1/g8-run3/tools/drive.py` (own console, real Ctrl+C
  through AttachConsole + GenerateConsoleCtrlEvent). Ctrl+C reached the program every time (helper rc 0, exit rc 0).
- Abrupt runs (B to E): `tools/g.py` of this run (copy of run 4's, with the "ignore Ctrl+C" flag cleared before the
  start, a `ps -A -o PID,PPID,S,TIME,ARGS` leftover check in every state read and `init.svc.dji_glasses` in the state):
  `conhost.exe <exe>` with no options, WM_CLOSE to the console window (`close`), `taskkill /F` of the two program
  processes (`kill`). `tools/step.sh` waits for READY in the run log and polls the state every 2 s.
- After every end `tasklist` showed 0 ShramkoGogglesLink processes before the next step.

## Found before the first step (06:20:09, `00-found.state.txt`)

No ShramkoGogglesLink process, no lock, Enforcing, stock `dji_glasses` (ppid 1, natartos maps 0), no bridge, `/vendor`
ro, no watchdog process, `wd_state=done` (log ends with the 05:59 smoke's stop), leftovers 0. Receiver files installed
(the normal after-quit state).

## Items

| # | Result | What happened | Evidence |
|---|---|---|---|
| 1 | PASS (camera not verified) | READY about 21 s after the start. 690 s with no input: about 89 fps sent, late-dropped 0 until the idle dim at 10 min ("The picture has not changed for 10 min, dimming it"), then paused idle at about 1 fps (the late-dropped count grows only during the idle pause). Watchdog log: "watching 06:20:35" and, at the Ctrl+C, "acting: the PC asked to stop"; it never acted on its own. Ctrl+C 06:31:53, exit rc 0 after 6 s, "reads enforcing; nothing written", "Stopped.". +13 s: Enforcing, stock `dji_glasses` ppid 1, maps 0, no bridge, ro, no watchdog, leftovers 0 | `runA.*`, `01-stream.state.txt`, `01-mid.state.txt`, `01-after-ctrlc.state.txt`, `01-watchdog-log.txt` |
| 2 | PASS: 5 s | WM_CLOSE 06:33:23; program gone (run log: "the window was closed: asked the goggles to return to their own state now"); poll +3 s "acting", +5 s `done`. +35 s: Enforcing, stock ppid 1, maps 0, no bridge, ro, no watchdog, leftovers 0 | `runB.runlog.txt`, `02-poll.txt`, `02-after-close+35s.state.txt` |
| 3 | PASS: 25 s | started again without touching the goggles: READY in 23 s (Permissive, bridge, watchdog watching). `taskkill /F` 06:34:39; watchdog "acting: no PC client for 20 s", poll saw `done` at +26 s (06:35:04). +35 s: Enforcing, ro, no bridge, no watchdog, leftovers 0 (`pidof dji_glasses` empty here: the access-cache observation of run 4; the watchdog log says "the goggles run their own dji_glasses again") | `runC.runlog.txt`, `03-poll.txt`, `03-*.state.txt` |
| 4 | **FAIL** | READY 06:35:58. First kill attempt void (Git Bash turned `/F` into `F:/`, taskkill refused, nothing was killed, the program kept streaming; `04-kill.txt`). Second: `taskkill /F` of the adb server (pid 27028, the only adb.exe; the program uses the shared server) and both program processes at 06:37:37. No adb call for 82 s. First read 06:38:59: **still Permissive, bridge running, our `dji_glasses` (natartos maps 15, svc stopped), watchdog watching**. That read started a new adb server; the bridge then logged "client disconnected", and the watchdog acted "no PC client for 20 s" at 06:39:23, `done` at +110 s | `04-kill.txt`, `04-after-lostlink+82s.state.txt`, `04-poll.txt`, `04-watchdog-log.txt`, `04-eyepiece-log-tail.txt`, `04-after-lostlink-final.state.txt` |
| 5 | PASS | run E killed 06:40:30 and run F started at once: the new deploy asked the old watchdog (pid 6692) to stop ("acting: the PC asked to stop", done 06:40:36) and started its own (pid 7494). Six polls 25 s apart (06:40:56 to 06:43:10): Permissive, the same bridge and watchdog, watching; rx about 90 fps in the run log for the whole run. Ctrl+C 06:43:20, rc 0; +14 s stock, leftovers 0 | `runE/runF.*`, `05-poll*.state.txt`, `05-poll.txt`, `05-watchdog-log.txt`, `05-after-ctrlc.state.txt` |
| 6 | PASS | `--uninstall` with no other instance (tasklist 0): rc 0 after 15 s, "Uninstall finished: the receiver files were removed from the goggles.", "reads enforcing; nothing written". After it: `/vendor/natartos` no such file, `/data/local/tmp` only `usb_away.*` (not ours), no watchdog files (state, log, script, pid all gone), `/vendor` ro, Enforcing, leftovers 0. Deploy again: "[3/6] push loader + mods + bridge + inject (verified)", READY, about 90 fps, Ctrl+C at 85 s, rc 0; +5 s: `getenforce` "Permission denied" (= enforcing), svc running, stock ppid 1, maps 0, ro, no watchdog, leftovers 0 | `runU.*`, `06-after-uninstall.state.txt`, `06-ls-after-uninstall.txt`, `runG.*`, `06-after-redeploy-ctrlc.state.txt` |
| 7 | PASS | `--selfcheck` rc 0: `DJI device Goggles3-753XN9N702FSPF ... -> DJI Goggles 3`, `selfcheck: PASS`. `--goggles Goggles3-753XN9N702FSPF`: "Service mode is on. Installing...", "Receiver is running", READY, Ctrl+C at 70 s, rc 0, "Stopped."; 0 `TwoGoggles` / "not found in service mode" lines. +5 s: Enforcing, stock, ro, no watchdog, leftovers 0 | `runS.*`, `runH.*`, `07-after-ctrlc.state.txt` |
| 8 | PASS | `consent.json` moved aside (put back at the end). Run A (stdin empty) asked nothing; its first four lines are the short notice (kept in `08-notice.txt`), then it reached READY. Log: `start notice shown: version 1.3.0, text sha256 5ce8db052c91b9ced756c06f180210bfb50ae2acf73272f4139ee0ac42a49870`. No `consent.json` was created | `runA.console.txt`, `runA.runlog.txt`, `08-notice.txt` |

## Defects

**D (blocker, new reading of run 4's item 4). A lost PC with the cable in place does not bring the goggles back.**
After the PC's adb server died, the forwarded TCP connection to the receiver port stayed ESTABLISHED on the goggles
(adbd keeps it while the USB transport is up). So the 20 s no-client rule never starts. The 60 s stall rule
("a client is connected but nothing arrived") did not act either: the goggles were still in the receiver state 82 s
after the kill. Likely cause, from `natartos_watchdog.sh`: "frames flowing" is `clients > 0` AND `rx()` changed, and
`rx()` is `rchar` of `/proc/<bridge>/io`, the bridge's total read count. The bridge goes on reading the head-tracking
packets from the MCU after the video stops (`04-eyepiece-log-tail.txt`: "headtrack: MCU attitude 1001 packets/10 s"
every 10 s until "client disconnected"). So `rchar` keeps growing, `flowing` stays 1 and `still` never reaches 60.
The goggles came back only because the next adb call on the PC started a new server: the old connection then
dropped, and 20 s later the no-client rule acted. Run 4's 63 s had the same cause (its read at +35 s restarted the
server). Run 4's "without that call the 60 s stall timer would have acted" does not hold. Effect for users: a killed
or crashed program with the adb server gone, and likely a sleeping PC with the link up (the case the stall rule is
for), leaves the goggles in the receiver state, Permissive, until a new adb server appears or the goggles are switched
off. The read-count theory was not checked on the goggles (that needs a counter of client bytes alone); the
measurement itself is in `04-after-lostlink+82s.state.txt`.

**B (texts) stays open.** Measured here: window close 5 s, process killed 25 s, lost link not back by itself (D).

Observations, no code change:
- Every run log has 7-8 `[goggles] dispout: push_frame vop#0: -1001` lines and "errors 8" in the dispout counters at
  the start of the picture. The picture followed in every run.
- `getenforce` "Permission denied" and `pidof dji_glasses` empty after some stops (the access cache, as in run 4).
  `init.svc.dji_glasses=running` and the watchdog log confirmed the stock interface there.

## Procedure notes

- Item 4, first attempt: `taskkill /F` from Git Bash without `MSYS_NO_PATHCONV=1` became `taskkill F:/ ...` and was
  refused. Nothing was killed and the program streamed on. The retry used `MSYS_NO_PATHCONV=1`. The run did not
  break any rule: one driver at a time, no adb call during the 82 s, only read-only shell commands on the goggles.
- No write or command went anywhere the plan forbids: no `/system`, no setprop, no reboot, no `--restore-usb`, no
  Windows administrator prompt.

## Camera

Not usable. Fresh frames at 06:19 (`00-fresh-full.png`, `00-fresh-small.png`, brightened `00-fresh-probe.png`) and
during the stream at 06:20:46 (`01-stream-full.png`, `01-stream-small.png`) show the dim monitor (top left, a Windows
Firewall question for `adb.exe` is open on it) and two green status lights on the right. No eyepiece picture.
No region was saved. Clips GX013510-GX013512 are in `clips/`. Camera settings were saved to `camera-saved.json` and
not changed, so there was nothing to restore.

## End state (06:47:25)

No ShramkoGogglesLink process. Goggles: Enforcing, `/vendor` ro, stock `dji_glasses` ppid 1 (natartos maps 0),
`init.svc.dji_glasses=running`, `wd_state=done`, no watchdog process, no bridge, leftovers 0. The receiver is installed
(the deploy of items 6 and 7). `consent.json` is back in place.

## Not verified

- Camera looks (the eyepiece is not in the frame).
- A pulled cable and a sleeping PC were not run. D suggests a sleeping PC with the link up is not caught either.
- The cause of D on the goggles (rchar from head-tracking reads) is read from the script and the bridge log, not
  measured.
- Item 7 from stock mode after a power cycle (no reboot allowed).

## Defect D: the keep-alive rule

Commit 3c47ece (no live run; the live smoke is a later stage after an independent read).

- [x] Rule C in `goggles-mods/dist/natartos_watchdog.sh`: `quiet` = s since the last keep-alive (since the start
      while none came); no keep-alive for `ALIVE_LOST` s (45, `WD_ALIVE_LOST`) once one was seen, or `GRACE` s (90)
      if none ever came: act with "no keep-alive from the PC for N s". Evaluated before "never act while frames
      flow"; when another rule fires in the same second, that rule's reason is logged. Other rules, `rx()`, the stall
      code, `act` and the SELinux part unchanged. Header and `rx()` comments say that the read counter includes head
      tracking and the stall rule cannot be relied on.
- [x] Diagnostic: "keep-alive back after N s" once per gap of 15 s or more ("first keep-alive after N s" when the
      first one comes 15 s or more after the start).
- [x] PC side: `eyepiece_pc._run` marks main-loop progress (`args.on_progress`, set by the launcher) before and after
      each pause frame. Before this, two pause frames that time out (2 x 2 x 20 s, no log line) could stop the
      keep-alive for up to about 48 s.
- [x] Checksum of `natartos_watchdog.sh` in `goggles-mods/dist/SHA256SUMS.txt` (6148b781...).
- [x] Tests: 4 new in `tests/test_watchdog_sh.py`, 1 in `tests/test_keepalive_progress.py`. Old tests whose world has a
      living PC now send keep-alives too (harness: `ALIVE`, `drop_client_at` stops the keep-alive with the client).
      25 passed under Git sh and 25 passed with Git's dash as the watchdog shell. Negative controls against b1699d1:
      NEG OK for both (3 new watchdog tests fail on the old script; the progress test fails on the old eyepiece_pc).
- [ ] Live: a PC whose adb server is killed with the cable in place must come back about 45 s after the last
      keep-alive (log: "no keep-alive from the PC for 45 s"). Not run in this stage.
- Not verified: mksh on the goggles (only Git sh and dash ran here); tick = 1 s plus the loop body, so N in the
  log counts loop rounds and is at least N real seconds.

## Live smoke of the gate-5 fix (from source, HEAD `6170b4b`), 02.12 07:33-07:53

Verdict: the keep-alive rule works live (A, B, C and D passed by the goggles' own state), but step C showed a new
user-facing defect E (below), so the smoke is not a clean pass.

Found before (07:34:26 goggles time, `00-found.state.txt`): no ShramkoGogglesLink process, no lock; `getenforce`
"Permission denied" (= enforcing), svc running, stock `dji_glasses` (0 natartos maps), no bridge, `/vendor` ro, no
watchdog, `wd_state=done` (log ends "done" 06:47:28, the end of gate 5), 0 leftovers. One ADB device `987654321ABCDEF`,
`e3t_zv902` (the Integra got nothing). Lock taken 07:33, removed 07:53:25. Limit guard: 5-hour window 71 % used.

Helper: `U:/Temp/goggles-video/train-1/g8d-smoke/tools/d.py` (new; starts `conhost python -X utf8
C:/dev/shramko-goggles-link/shramko_goggles_link.py [args]`, refuses if any run is alive; Ctrl+C through a detached
helper with AttachConsole + GenerateConsoleCtrlEvent, `<step>.ctrlc.txt` attach=1 sent=1; window close by WM_CLOSE;
`killall` = one `taskkill /F` of the adb server, the program's python and its ffmpeg child; `suspend`/`resume` =
NtSuspendProcess/NtResumeProcess of the program's python only; `one` = a single adb call reading goggles date,
watchdog log, stock lines and `ps`). Evidence in that folder: `events.log`, `state.log`, `<step>.state.txt`,
`<step>.one.txt`, `<step>.ps.txt`, program logs `A/B/C/D/D-uninstall.runlog.txt`. The goggles' clock was about 9 s
ahead of the PC (PC 07:39:08 / goggles 07:39:17 in one call); goggles times below are converted with that.

| Step | What happened | Watchdog log (goggles time) | State after | Leftovers |
|---|---|---|---|---|
| A: 4 min stream, no input, WM_CLOSE | picture in 23 s; at 4 min Permissive, 1 client; log showed only the watching line (07:34:55) until the close; window closed 07:38:51, program gone after 0.2 s | "acting: the PC asked to stop" 07:39:01, done 07:39:04 = about 4 s after the close | +15 s and +35 s: Enforcing, svc running, stock `dji_glasses` 19030, no bridge, `/vendor` ro, no watchdog, `wd_state=done` | 0 and 0 |
| B: adb server + program killed together | picture in 22 s; `taskkill /F` of adb server 30528, python 28740, ffmpeg 30400 at 07:40:20 (all SUCCESS); no adb call for 75 s; the one call at 07:41:35 (`B-kill+75.one.txt`) | "acting: no keep-alive from the PC for 45 s" 07:41:17, done 07:41:20 = about 51 s after the kill, about 24 s before the first adb call | "Permission denied" (= enforcing), svc running, stock `dji_glasses` 20361 (0 maps), no bridge, ro, no watchdog, done | 0 (`B-final`) |
| C: launcher suspended | picture in 24 s; python 7072 suspended 07:42:46 (rc 0); frames stopped: the ffmpeg child's CPU time did not change in 10 s (`C-ffmpeg.txt`) and the receiver log has no rx/dispout line after the suspend, only "headtrack: MCU attitude ~1002 packets/10 s" (`C-eyepiece-after.txt`); first adb call 07:48:50 = 363 s after the suspend (not 75 s: the helper's own wait blocked on a `tail` without a file; no adb call happened in between) | "acting: no keep-alive from the PC for 45 s" 07:43:43, done 07:43:46 = about 51 s after the suspend | Enforcing, svc running, stock 21701, no bridge, ro, no watchdog, done | 0 (the one-call listing matched only its own `sh -c`) |
| C after resume (07:49:14) | program: "The connection to the goggles ended ([WinError 10054] ...)", "Leave this window open: the picture comes back by itself", redeploy: watchdog watching **before** "[1/6] SELinux permissive", picture again | new watchdog pid 22537 "watching" 07:49:28; reads at +9/+19/+28/+38 s: Enforcing+watchdog, then Permissive with the watchdog, then bridge + ours with the watchdog: the receiver state never came back without a living watchdog | Ctrl+C 07:50:00, gone after 19.8 s; "acting: the PC asked to stop" 07:50:12, done 07:50:15; PC "reads enforcing; nothing written", "Stopped." but see defect E | end (07:50:38): "Permission denied", svc running, `pidof dji_glasses` empty, no bridge, ro, done; 0 |
| D: `--uninstall` (no run alive) | gone after 14 s; "Uninstall finished: the receiver files were removed from the goggles."; watchdog did the stop, "reads enforcing; nothing written" | acting/done as before | Enforcing, svc running, stock 23283, ro, no watchdog, no state file, `/vendor/natartos`: no such file, `/data/local/tmp`: only `usb_away.log` (not ours) | 0 |
| D: fresh deploy, 60 s, Ctrl+C | "[3/6] push loader + mods + bridge + inject (verified)"; the watchdog was pushed new (the uninstall run's "natartos_watchdog.sh: already on the goggles, unchanged" line is absent); picture in 26 s; +60 s Permissive, watching, 1 client; Ctrl+C 07:52:55, gone after 5.5 s | "the PC asked to stop" 07:53:05, done 07:53:08 | +8 s: Enforcing, svc running, stock 25137, no bridge, ro, no watchdog, done; recovery texts 0 | 0 |

Keep-alive gaps: no "keep-alive back after" and no "first keep-alive after" line in any of the five watchdog sessions
(each log goes from the watching line straight to the acting line), so no gap of 15 s or more on any stream, including
the 4 min of A.

**Defect E (new, user-facing).** After the take-over in C, the clean Ctrl+C printed the recovery block twice
(`C.runlog.txt` lines 138-147): "The goggles did not bring their own screen program back (service running, ours 0,
theirs 0). To bring the goggles back, in this order: 1. Power-cycle ... 2. Run the program with --uninstall ...
3. Reflash the goggles firmware with DJI Assistant 2. 4. Contact DJI support." The watchdog log of the same stop says
"the goggles run their own dji_glasses again" (07:50:14), and init reports `init.svc.dji_glasses=running`; but from
the adb shell (`u:r:su:s0`) both `pidof dji_glasses` and `ps -A` showed no `dji_glasses` at 07:50:38 and 07:50:48 (the
known enforcing-cache observation of gate 5). `restore_stock_ui` (`orchestrator/deploy_goggles3.py:816-823`) waits 10 s
for a visible stock `dji_glasses`, does not see it and calls `_recovery`; this also made the Ctrl+C take 19.8 s. A user
who pressed Ctrl+C on a working stop is told to reflash the firmware. The other four stops (A, B, D twice) printed no
recovery text. Whether the goggles' screen really ran the stock interface between 07:50:15 and the uninstall at 07:51
is not verified (see camera); the uninstall run found a stock `dji_glasses` (23283) visible again.

Not verified: the camera look. The fresh frames (`00-fresh-small.png`, `A-stream-small.png`) show the monitor (with the
Windows Firewall question for `adb.exe`, untouched) and two green LEDs but no eyepiece picture, so no region was saved
and every result above is taken from the goggles' state and the program's logs.

## Defect E: the PC's check under enforcing

Rule E (lead): never judge the goggles by what the PC's shell cannot see. Fix `bd8b9a3`
(orchestrator/deploy_goggles3.py `restore_stock_ui`, `_nothing_visible`, `_shell_blind`,
`watchdog_stock_verdict`, `_blind_verdict`; tests/test_blind_stop.py). The watchdog script is unchanged.

Decision, in order, at the FIRST `ui_state` read of `restore_stock_ui`:
1. stock visible and nothing of ours: good, as today;
2. service running, no dji_glasses (ours or theirs), no inject loop, AND `getenforce 2>&1` answers Enforcing or
   is denied: the shell is blind. `tail -n 200 natartos_watchdog.log`; only lines after the last `acting:` that
   comes after the last `watching (pid ` count. Its OK line: one calm log line, True. Its WARNING line: the
   recovery text as today. Neither (no act of the latest watchdog, or no result line): one calm line to log and
   console, no recovery block. No sleep in any of the three;
3. everything else (ours or a loop visible, service not running, permissive): exactly as today.

Texts the user now sees:
- OK: `the goggles' watchdog confirmed that their own screen program runs again (this PC cannot see the goggles'
  processes once their protection is back on)`
- WARNING: `The goggles' watchdog reports that their own screen program did not come back.` + RECOVERY
- no verdict: `The goggles report their screen service running; this PC could not check further. If the goggles
  do not show their own screen, switch them off and on.`

Other reads of another process when the goggles may be enforcing (file:line at `bd8b9a3`):
- deploy_goggles3.py:751 WD_STOP (pidof sh + /proc/p/cmdline), stop path and take_guard: the watchdog runs in
  the shell's own domain (su), so it stays visible; if empty, no wait and its pid file goes (a living watchdog
  then exits without acting). By then stop_by_watchdog already waited for 'done'. Not changed.
- :874-885 the later reads of restore_stock_ui after ours WAS visible: if ours vanishes from sight under
  enforcing the 10 s wait ends in the recovery text (rule 3: as today). Not changed; possible false alarm only
  if the first read saw ours by the access cache and later ones do not.
- :654/:658 deploy after permissive_guarded, :685 (pidof dji_glasses + /proc/P/environ), :696 /proc/net/tcp,
  :1103 uninstall's restore_stock_ui: all after the session's permissive write, shell sees everything.
- :1065 deploy's failure path and uninstall's end (via stop_receiver): the stop path, now rule E.
- :403, :989, :928 `_selinux_is_permissive` (getenforce + /sys/fs/selinux/enforce, not a process read): denied
  reads count as not permissive, which is true (a denial means enforcing). take_guard 989: 'blocked' + denied =
  "restarted since", correct.
- :1123 uninstall's `ls -d` of our files (files, not processes): under enforcing a denied ls prints nothing and
  would read as "removed". Not seen live; reported, not changed.
- :657, :679, :1070, :1109 (line numbers at e880a28) `busybox pkill -9 eyepiece_bridge` (name-based kill: reads
  /proc of every process): under enforcing it cannot see processes of other domains and would be a silent no-op
  there. Safe: our bridge is started from the su shell, stays in the shell's own domain and so stays visible
  and killable in every SELinux state. Not changed.
- :248 `cat /proc/iomem` (SELinux address search): denied under enforcing; already handled there (the search
  falls back to a fixed low-memory range of /dev/mem, see the comment at :253), never a process read, no alarm. Not changed.
- mac/goggles_link_mac.py:129 already_deployed reads /proc/net/tcp: empty = full deploy (safe, no alarm).
- Launcher state lines: shramko_goggles_link.py calls only stop_receiver/uninstall/deploy/read_health;
  read_health (HEALTH_CMD) reads thermal/power/df only.

Status:
- [x] rule E in restore_stock_ui, no wait in the blind case
- [x] tests/test_blind_stop.py, 14 tests (OK verdict with 0 sleeps, denied getenforce, WARNING, no verdict,
  latest watchdog never acted, last act rules both ways, ours visible as today x2, permissive as today with 10
  sleeps, service stopped as today, whole quit path, 2 marker pins against natartos_watchdog.sh)
- [x] negative control vs 5b8c76b: NEG OK (9 failed, 3 passed = the "as today" ones, pins deselected)
- [x] whole tests folder 351 passed, ruff clean, simulate_waiting.py exit 0 (10 PASS, 0 FAIL)
- [ ] live check of the three texts (no live runs in this stage; the lead's)
- [x] adversary review, major: a session that never got to permissive (firmware not supported, write never took
  effect) still started its watchdog; that watchdog checked under enforcing, as blind as the PC, and its WARNING
  gave the recovery block. Fix: watchdog_stock_verdict takes a WARNING as no verdict (calm BLIND_UNKNOWN line) when
  the same act logged `SELinux: no restore file` or `SELinux report (nothing written)` (both pinned against
  natartos_watchdog.sh). 3 new tests in tests/test_blind_stop.py; NEG OK vs c526e28; review file 1 passed.

## Live smoke of the defect-E fix (from source, HEAD `4d7f73c`), 02.12 08:26-08:37

Evidence: `U:/Temp/goggles-video/train-1/g8e-smoke/` (events.log, `*.state.txt`/`*.one.txt`, `*.runlog.txt` = the
program's run logs, crops `*.png`, helper `tools/d.py` = the g8d-smoke helper copied unchanged). Program started
from source in its own conhost window, no options. Ctrl+C delivered by `d.py ctrlc` (detached helper process:
AttachConsole to the program + GenerateConsoleCtrlEvent(0, 0)); window close by `d.py close` (WM_CLOSE to the
console window). Goggles lock taken and removed; no other ShramkoGogglesLink process was alive at any start.
Only the Goggles 3 (`e3t_zv902`, serial 987654321ABCDEF) was in `adb devices`.

Found state (08:26:56): stock, Enforcing, svc running, dji_glasses 25137 with natartos_maps 0, no bridge, no
watchdog, wd_state done (last act 07:53 by the g8d smoke), 0 leftovers. Camera: new region found on a fresh frame
(x 0.735-0.855, y 0.385-0.575, `region.json`), stock blue screen in the crop (`00-fresh.png`).

| Stop | Printed from "bridge stopped" to the end | Recovery block | pidof dji_glasses right after (shell blind?) | Leftovers |
|---|---|---|---|---|
| A Ctrl+C (08:28:32) | "the watchdog on the goggles stopped the receiver and set their own state back", "bridge stopped", "SELinux state at 0x17B6648 reads enforcing; nothing written", the Root ADB/--uninstall note, "Stopped." | none | 29355, natartos_maps 0 (not blind; getenforce: Permission denied) | 0 |
| B Ctrl+C after the watchdog's own act and the redeploy (08:31:51) | same lines as A | none | 31628, natartos_maps 0 (not blind; getenforce Enforcing) | 0 (the one `sh -c` in B-stop.one.txt is the reading command itself) |
| C window close (08:33:17) | "the window was closed: asked the goggles to return to their own state now", "exit after 0.1 s" | none | +15 s: 32717, natartos_maps 0 (not blind; getenforce denied) | 0 |
| D Ctrl+C after 2 min in stock (08:36:33) | same lines as A | none | 2219, natartos_maps 0 (not blind; getenforce Enforcing) | 0 |

Step B detail: launcher suspended 08:29:52-08:31:03 (PC clock; no adb call meanwhile). Watchdog log (goggles clock
a few s ahead): `08:30:47 acting: no keep-alive from the PC for 45 s`, `08:30:49 the goggles run their own
dji_glasses again`, `08:30:50 done`. After the resume the program deployed again (new watchdog `watching (pid
30931)` at 08:31:17) and confirmed the picture a second time within 28 s; the Ctrl+C then gave `acting: the PC
asked to stop` ... `done` at 08:32:05.

The shell was not blind at any of the four stops: right after a session, the kernel's access cache still holds
the permissive-time decisions, so the PC's own check took path (1) every time (no "watchdog confirmed" / "could not
check further" line in any run log). Before step D, after 2 min in stock, the shell WAS blind (`D-pre.state.txt`:
svc running, `dji_glasses=` empty, getenforce denied), which confirms the mechanism of defect E; the next session's
permissive write refilled the cache, so D's stop was not blind either. The blind paths (2)/(3) are covered by
tests/test_blind_stop.py only.

Camera crops: A-stream and D-stream dark with nothing readable (dark desktop or exposure); B-stream, B-back (after
the redeploy) and C-stream show the streamed desktop with the Windows taskbar and its clock (8:29, 8:31, 8:32);
every after-stop crop (A-stop, B-stop, C-close, D-stop) shows the stock bright blue DJI screen.

End state (E-end.state.txt): Enforcing, svc running, dji_glasses 2219 with natartos_maps 0, no bridge, no watchdog,
/vendor read-only, /vendor/natartos files present (normal after-quit state), 0 leftovers, no ShramkoGogglesLink
process on the PC. Result: no recovery block at any stop, every step ended stock: live OK.

## Cost notes

- g8d-smoke: most turns went to step C's wait, which hung on a `tail -1 $L` with an empty `$L` (wrong log path) and
  had to be finished by hand; a helper subcommand for "newest program log" instead of inline shell, and building the
  whole step as one d.py subcommand, would have saved two turns and kept the 75 s timing exact.
- g8-run5: most turns went to the item 4 retry (Git Bash turned `/F` into `F:/`) and to reading console output with
  carriage-return stat lines. Exporting `MSYS_NO_PATHCONV=1` in every live helper and a stats-free console copy from
  drive.py would have saved two turns.
- Defect D fix: most time went to the shell test runs (about 2.5 min per watchdog suite under Git sh, each run of the
  harness spawns a process per stub call); tracing every keep-alive flow took several reads. A short table of the
  PC's quiet steps and their worst-case durations in docs/agent-map.md would have saved most of those reads.
- Adversary review of the defect-D fix: most turns went to tracing who calls deploy() and sends keep-alives (the macOS
  launcher and deploy_goggles3.main were found by a grep for deploy callers); a list of every entry point that calls
  deploy() in docs/agent-map.md, marked with or without deadman.install, would have found it in one read.
- Fixes of that review (7465c1b Mac/CLI keep-alive via deadman.install + run_stream, 6d35ef3 QuickEdit off; 337 tests,
  ruff clean, simulation rc 0, review file 3 passed): the 2.7 min full suite was the longest step; a faster tests-only
  marker for the watchdog shell harness would let the full run fit in one foreground call.
- Defect E fix (bd8b9a3, 351 tests, ruff clean, simulation rc 0): most turns went to the inventory of point 5 (finding which entry points read processes); a list in docs/agent-map.md of every adb.shell that reads /proc or pidof, with its SELinux state, would have made it one read.
- Adversary review of the defect-E fix (1 finding, C:/dev/ggl-wt/review/test_g8r5_e.py): most turns went to tracing which
  stops reach the watchdog's act under enforcing (unsupported firmware, permissive never shown); a note in the watchdog
  script of the SELinux state its own checks assume would have made the premise visible in one read.
- Defect-E adversary fixes (e880a28 verdict under enforcing, inventory lines; 354 tests, ruff clean, simulation rc 0, review file 1 passed): the 3.4 min full suite was the longest step; the review's ready test file and line numbers made the fix itself four turns.
- Defect-E live smoke (g8e-smoke): one blocking command per step with the g8d helper kept it to about 15 turns; the
  most turns went to the camera (fresh region, brightening a dark stream crop). A `d.py step` that writes the stop
  lines, the blind check and a stacked crop in one go would save three turns.
