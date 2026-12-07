# G8 run 4: live gate of 1.3.0 (watchdog), 2026-12-02 04:37-05:07

Installer: `installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`, SHA-256
`4330746d29e55be64482324a36c4271837f5787539d7f5cf963601f87c331cc6` (checked before the run, matches). Branch
`train-1` at `98eac24`. Evidence: `U:/Temp/goggles-video/train-1/g8-run4/` (`state.log`, `events.log`, `*.state.txt`,
`run*.console.txt`, `run*.runlog.txt`, `*-poll.txt`, `clips/`). Lock `C:/dev/.goggles-lock` taken 04:37:06, removed at
the end. Goggles 3 only (adb serial `987654321ABCDEF`, `e3t_zv902`); the Integra was not in ADB mode and got nothing.

Clock: the goggles' clock runs 9 s ahead of the PC (`clock-offset.txt`); times below are converted to one clock.
Watchdog times: no client 20 s, first client 90 s, stall 60 s.

## Verdict: NOT a release pass

Items 1, 2, 3, 5, 7, 8 passed on the program and goggles evidence. Item 4 passed only after 63 s (not within 20 + 15 s).
Item 6 fails "nothing of ours left": a stuck helper shell of ours keeps one goggles CPU core busy until power-off.
The camera could not see the eyepiece at all, so no camera look counts. And this run broke rule (a) once (see "Procedure
error"): read item 6 with that in mind.

## How the program was started and stopped

- Clean runs (A, G, H, U2, S): `drive.py` from g8-run3 (own console, real Ctrl+C through AttachConsole +
  GenerateConsoleCtrlEvent, rc 0 every time). Ctrl+C reached the program in all of these.
- Abrupt runs (B to F): `tools/g.py` of this run: `conhost.exe <exe>` (no options), WM_CLOSE posted to the console
  window (`close`), `taskkill /F` of the two program processes (`kill`).
- Ctrl+C from `g.py ctrlc` did NOT reach run F: the helper returned "sent 1" but run F kept streaming. The cause is the
  harness: `g.py start` did not clear the "ignore Ctrl+C" flag the agent shell passes on (drive.py does). Not a product
  finding.

## Found before the first step (04:37:45, `00-found.state.txt`)

No ShramkoGogglesLink process, no lock, Enforcing, stock `dji_glasses` (ppid 1, no natartos mapped), no bridge, `/vendor`
ro, no watchdog process, `wd_state=done` (normal after-quit state of the 03:45 run).

## Items

| # | Result | What happened | Evidence |
|---|---|---|---|
| 1 | PASS (camera not verified) | picture: READY about 12 s after the start; 690 s with no input: ~89 fps, late-dropped 0 until the idle dim at 10 min ("The picture has not changed for 10 min, dimming it"), then paused idle; the watchdog log has only "watching 04:38:43" and, at the Ctrl+C, "acting: the PC asked to stop" (it never acted on its own). Ctrl+C: gone 5 s after it, exit rc 0, "reads enforcing; nothing written". +8 s: Enforcing, stock `dji_glasses` ppid 1, natartos maps 0, no bridge, ro, no watchdog process | `runA.*`, `01-stream.state.txt`, `01-mid.state.txt`, `01-after-ctrlc.state.txt`, `01-watchdog-log.txt` |
| 2 | PASS: 14 s | WM_CLOSE 04:51:15; program gone 0.1 s later ("the window was closed: asked the goggles to return"); watchdog "acting: the PC asked to stop" 11 s after the close, done 14 s after it. +35 s: Enforcing, stock ppid 1, maps 0, no bridge, ro, no watchdog | `runB.runlog.txt`, `02-poll.txt`, `02-after-close+35s.state.txt` |
| 3 | PASS: 24 s | started again without touching the goggles: READY in ~21 s, Permissive, bridge, watchdog watching. `taskkill /F` 04:52:52; watchdog "no PC client for 20 s", done 24 s after the kill. +35 s: Enforcing, stock ppid 1, maps 0, no bridge, ro, no watchdog | `runC.runlog.txt`, `03-*.state.txt` |
| 4 | PASS, slow: 63 s | `taskkill /F` of the adb server (pid 27716, the program used the shared server on 5037) and both program processes at 04:54:23. At +35 s: still Permissive, bridge running, our `dji_glasses` (natartos maps 15), watchdog watching. Stock at +63 s (watchdog "no PC client for 20 s"). The goggles kept the forwarded connection about 40 s after the PC's adb server died. It went away when this agent's next read-only `adb` call started a new server. Without that call, the 60 s stall timer would have acted at the same moment | `runD.runlog.txt`, `04-after-lostlink+35s.state.txt`, `04-poll.txt`, `04-after-lostlink-final.state.txt` |
| 5 | PASS | run E killed (04:56:19) and run F started at once: the new deploy asked the old watchdog to stop ("acting: the PC asked to stop", done) and started its own (pid 9568); READY in ~24 s; the picture went on for 2+ min (four polls 25 s apart: Permissive, bridge alive, watching; rx ~90 fps in the run log) | `runE/runF.runlog.txt`, `05-poll.txt`, `05-watchdog-log.txt` |
| 6 | FAIL (leftover process) | first `--uninstall` (05:00:05) ran while run F was still alive. That broke rule (a), see "Procedure error". It ended rc 1: "some receiver files are still on the goggles: /vendor/natartos". The goggles were left Enforcing, stock, no bridge. Second `--uninstall` (05:01:24, nothing else running): rc 0, "Uninstall finished", one permissive write then "reads enforcing; nothing written". After it: `/vendor/natartos` gone, `/data/local/tmp` only `usb_away.*` (not ours), no watchdog files, ro, Enforcing. **But** the stop-watchdog shell from the first uninstall (pid 12152, `sh -c W=; for p in $(pidof sh) ... tr "\0" " " < /proc/$p/cmdline ...`, parent adbd) is still alive. Its child `tr` (pid 12163) is in state R and used 469 ticks in 5 s (about one full core) at 05:06. Then a fresh deploy: "[3/6] push ... (verified)", READY, 85 s, Ctrl+C rc 0, watchdog stop, "reads enforcing; nothing written" | `runU.*`, `runU2.*`, `06-*.state.txt`, `06-ls-after-uninstall.txt`, `06-leftover-12152.txt`, `runG.*` |
| 7 | PASS for the service-mode case | lane t1-e merged. `--selfcheck`: `DJI device Goggles3-753XN9N702FSPF`, PASS. `--goggles Goggles3-753XN9N702FSPF`: "Service mode is on. Installing...", "Receiver is running", READY, Ctrl+C at 60 s, Stopped, rc 0; log has 0 `TwoGoggles`/"not found in service mode" lines. getprop: `ro.serialno` empty, `ro.boot.serialno` empty, `ro.product.serial` empty, `getprop` has 0 lines with `753XN9N702FSPF`, `/proc/cmdline` has 0 serial entries. So option (a) cannot use a goggles property | `runS.*`, `runH.*`, `07-getprop.txt`, `07-recheck.txt` |
| 8 | PASS | `consent.json` moved aside (put back at the end); run A asked nothing (stdin empty), first lines were the four notice lines of t1-f exactly, then reached READY; log `start notice shown: version 1.3.0, text sha256 5ce8db052c91b9ced756c06f180210bfb50ae2acf73272f4139ee0ac42a49870`; no `consent.json` created | `runA.console.txt`, `runA.runlog.txt` |

## Defects

1. **Stuck stop-watchdog shell burns a goggles CPU core** (item 6, `06-leftover-12152.txt`). The stop-watchdog command
   of `--uninstall` started at 05:00:34 and was still running at 05:06. It hung in `tr "\0" " " < /proc/$p/cmdline`:
   `tr` in state R, about 100 % of one core. The command has a 30 s loop limit, but nothing limits the
   `$(pidof sh)` scan. It started under an out-of-plan condition (a second program on the same goggles). It stays until
   power-off: a heat and battery risk with no message to the user.
2. **`--uninstall` beside a running session fails** (item 6, `runU.runlog.txt`): "the watchdog on the goggles did not
   finish the stop; the PC goes on", then "some receiver files are still on the goggles: /vendor/natartos", rc 1. The
   goggles were left safe (Enforcing, stock). The program does not refuse a second instance up front.
3. **Lost link takes 63 s, not 20 s** (item 4): after the PC's adb server was killed, the goggles kept the forwarded
   TCP connection about 40 s, so the 20 s no-client timer could not start. In the worst case the 60 s stall timer is
   what brings them back. warnings.md/FAQ should not promise 20 s for this case. A pulled cable was not tested.
4. Observation: from item 6 on, `getenforce` in the adb root shell says "Permission denied" and `ps`/`pidof` no longer
   see `dji_glasses` or `/proc/uptime`. In items 1-5 it said "Enforcing" and saw them. Both mean enforcing. After 6
   the stock `dji_glasses` is confirmed only by `init.svc.dji_glasses=running` and the watchdog log ("the goggles run
   their own dji_glasses again"), not by its maps (`07-dji-check.txt`).

## Procedure error (this run)

At 05:00:05 `--uninstall` was started while run F (pids 5912/21924) was still alive. The `g.py ctrlc` at 04:58:40 did
not reach it, and the wait loop timed out without a stop. This breaks the run's rule (a). All writes were our program's
normal ones (uninstall's guarded SELinux path, read-before-write). Nothing went to `/system`, there was no setprop, no
reboot, no `--restore-usb`. Run F was then closed with WM_CLOSE at 05:01:04 (it had already seen the watchdog stop).

## Camera

Not usable. A fresh frame at 04:37:46 (`00-fresh-full.png`) and a frame during the stream (`01-stream-full.png`) show
the monitor (top left) and a green status light (bottom right, `00-fresh-probe.png`). The eyepiece is not in the frame.
No new region was saved. The t1d-r2 region is kept only as `region-OLD-t1d-r2-NOT-VALID.json`. Clips were recorded at
each step (`clips/GX013503`-`GX013507`) but no camera look counts. Camera settings were not changed (saved to
`camera-saved.json`, nothing to restore).

## End state (05:06)

No ShramkoGogglesLink process. Goggles: Enforcing, `/vendor` ro, `init.svc.dji_glasses=running`, `wd_state=done`, no
watchdog process. The receiver is installed again (the deploy of item 6). The leftover shell 12152/`tr` 12163 of
defect 1 is still there until power-off. `consent.json` is back in place.

## Not verified

- Camera looks (eyepiece not in frame).
- Item 7 from stock mode after a power cycle (no reboot allowed), the wrong-name case, and the Integra-in-ADB transport line.
- PC sleep and a pulled cable (not in this run).

## Lead's diagnosis

Cause of defect 1 (defect A of the fix): `WD_STOP` walked over `pidof sh` and gave each `/proc/<pid>/cmdline` to `tr`
(toybox 0.7.6 on the goggles). One scanned shell (pid 12142) exited after the scanning shell had opened its cmdline
file and before `tr` read it. From then on every read failed and this `tr` never ended: runnable at about 94 % of one
core, mostly system time, for 20 minutes, its parent shell waiting on the pipe, no message to the user. Any short-lived
`sh` can trigger it, and the program makes them itself (every keep-alive and state poll is an `adb shell`); the second
instance of the program in this run made it likely. The same construct was in `cmdline()` of
`goggles-mods/dist/natartos_watchdog.sh` and in the `environ` check of `dji_glasses` during deploy. Evidence:
`06-leftover-12152.txt`, `08-lead-readonly.txt`, `09-lead-cleanup-2.txt`. Fixed on train-1 in b3c8bd3: every scan reads
with `$(cat ... 2>/dev/null)` inside a `case`, no `tr` on any `/proc` file.

The lead ended the two leftover processes (12152 and 12163) by hand at 05:20 after checking that they were the program's own.

## Adversary findings on the gate-4 fix (02.12, no live run)

- [x] WD_STOP ended its wait as soon as any pid in W (a watchdog comsub fork) exited: now waits while any lives
  (e933383, tests/test_g8r4_review.py).
- [x] Anchored cmdline patterns assumed glued words: WD_STOP, inject_loops and is_watchdog also accept one separator
  character (`sh?/path`) (6bf679a; SHA256SUMS updated).
- [ ] Probe coverage: C:/dev/ggl-wt/workflows/tools/probe_readers.sh (outside the repo) now also probes `read` on
  /proc/<pid>/io, prints how `$(cat cmdline)` joins words, and stress-runs pidof, busybox pkill and ps|while read
  against short `sh -c :` processes. Open: only the live smoke settles it; GLUED and no SPINS line are release
  conditions.
- [x] Texts: a PC crash moved to the lost-link group, unmeasured cases no longer called measured.

## Cost notes

- g8-run4: most turns went to the abrupt-run harness and to the recovery after the Ctrl+C that did not arrive. A shared
  live helper in the repo (start/close/kill/ctrlc that clears the inherited Ctrl+C flag, and refuses to start while
  another instance lives) would have saved about 5 turns and avoided the rule (a) break.
- fix of gate 4 (A-E): most turns went to finding every place that names a return time (FAQ and SECURITY.md were not in
  the brief) and to the slow shell-harness runs (about 80 s each); a list of files that carry user-facing timing would
  have saved two turns.
- review of the gate-4 fix: most turns went to faking WD_STOP's kill/sleep/state in a shell and to listing every
  /proc reader by hand; a test helper that runs WD_STOP against a fake /proc with recorded kills would have saved two.
- adversary round on the gate-4 fix: most turns went to the full suite (about 110 s, run twice) and to fitting the
  separator pattern to a regex in the adversary's test (\S+ rules out a space, so `sh?/path` instead of `sh\ /path`); a
  note in the brief that shell patterns are parsed by tests as one word would have saved one turn.
- live smoke of the gate-4 fix: most turns went to the probe's stress part, which kills its own shell on the goggles'
  mksh (rc 143 after `kill $g; wait`), and to looking for the eyepiece in a camera frame that no longer shows it; a
  stress part that waits for its generator instead of killing it, and a re-aimed camera, would have saved four.

## Live smoke of the gate-4 fix (from source, HEAD `03c844e`), 02.12 05:51-05:59

Found before (05:51:59): no ShramkoGogglesLink process, no lock, `getenforce` "Permission denied" (= enforcing), svc
running, no bridge, `/vendor` ro, no watchdog process, watchdog state `done` (log ends "done" 05:05:19), no `tr` and no
`sh` of ours in `ps`. Only one ADB device: `987654321ABCDEF`, `ro.product.device` e3t_zv902 (the Goggles 3; the Integra
got nothing). Lock taken 05:51, removed 05:59:43. Limit guard: 5-hour window 53 % used.

Helpers in `U:/Temp/goggles-video/train-1/g8fix-smoke/tools/`: `live.py` (copied unchanged from `t1d-r4/`), `step.py`
(pointed at `C:/dev/shramko-goggles-link/shramko_goggles_link.py`; the `typein` of "yes" removed because the first
start asks nothing), `chk.py` (read-only state + `ps -A -o PID,PPID,S,TIME,ARGS` leftover check: any `tr`, any `sh`
whose command line names natartos, pidof or eyepiece, anything else naming natartos/eyepiece_bridge). The program was
started as `conhost python -X utf8 shramko_goggles_link.py [--uninstall]`. Ctrl+C was delivered by `step.py ctrlc`,
which runs `live.py ctrlc` as a detached process (AttachConsole + GenerateConsoleCtrlEvent CTRL_C; `ctrlc.txt`:
attach=1 sent=1); the window close by `live.py close` (WM_CLOSE). Evidence: `state.log`, `ps-<step>.txt`, program
logs `run-20261202-055451/055607/055708/055734.log`, probe outputs `01*.txt`.

**Probe P** (`probe_readers.sh` sent to the goggles' shell, `01-probe.txt`): toybox 0.7.6-android; `cat_cmdline ENDS`,
`cat_environ ENDS`, `grep_maps ENDS`, `tr_cmdline SPINS state=R (ended by the probe)` (the old defect, on purpose),
`read_io ENDS`, `glue_sleep GLUED`. The probe's stress part never printed its lines: its shell got SIGTERM right after
`kill $g; wait` of the first stress (rc 143, traced in `01e-probe-stress-trace.txt`; all 50 `pidof sh` runs had ended
in about 4 s). It is a fault of the probe tool, not of the product. Rerun in the same form with a generator that is
waited for instead of killed (`tools/probe_stress_v2.sh`, `01f-probe-stress-v2.txt`): `pidof_sh`, `busybox_pkill`,
`ps_read` each "done 50 runs spun=0"; leftovers: only the listing `ps` itself. `ps` after the probe: no `tr`, `sleep`,
`pidof`, `cat` or `busybox` left. Read-only listing (`02-graphics-ls.txt`): `/dev/graphics`, `/dev/fb*` and
`/system/bin/screencap` do not exist.

| Step | What happened | State after (read-only) | Leftovers |
|---|---|---|---|
| A: stream, WM_CLOSE | picture confirmed 18 s after the start (Permissive, ours, watchdog, 1 client); window closed 05:55:23, all gone after 1.1 s | +12 s (05:55:35) and +32 s: Enforcing, svc running, stock `dji_glasses`, no bridge, `/vendor` ro, no watchdog process, `wd_state=done` | 0 and 0 |
| B: start again, Ctrl+C | picture in 18 s; Ctrl+C 05:56:42, gone after 6 s; "the watchdog on the goggles stopped the receiver ...", "reads enforcing; nothing written", "Stopped."; RECOVERY lines: 0 | +8 s: Enforcing, svc running, stock, no bridge, ro, `wd_state=done` | 0 |
| C: `--uninstall` (tasklist: no run of ours alive) | gone after 10 s; watchdog watching, permissive after 0.1 s, `/vendor` ro again, watchdog did the stop, "reads enforcing; nothing written", UNINSTALL_DONE text ("Uninstall finished: the receiver files were removed from the goggles."); RECOVERY 0 | Enforcing, svc running, stock, no bridge, ro, no watchdog; `/vendor/natartos`: no such file; `/data/local/tmp`: only `usb_away.*` (not ours) | 0 |
| D: fresh deploy, 60 s of picture, Ctrl+C | "[3/6] push loader + mods + bridge + inject (verified)", picture in 20 s; +60 s still Permissive/ours/`wd_state=watching`/1 client; Ctrl+C 05:59:00, gone after 7 s; watchdog did the stop, PC "reads enforcing; nothing written", RECOVERY 0 | +8 s and end (05:59:42): Enforcing, svc running, stock `dji_glasses`, no bridge, `/vendor` ro, no watchdog process, `wd_state=done` | 0 and 0 |

Result: PASS. No `tr` and no `sh` of ours survived any stop; the goggles were left in the normal after-quit state.

Not verified: the camera look. The fresh frame (`fresh-full.png`, `tools/A-streaming.png`) shows the monitor and a
green LED but no eyepiece picture after the camera moved, so the picture is taken from the program's "picture
confirmed" and the goggles' state, not from the camera. On the monitor a Windows Firewall question for `adb.exe`
("allow public and private networks") was open during the whole run; it was not touched, and ADB over USB worked.

