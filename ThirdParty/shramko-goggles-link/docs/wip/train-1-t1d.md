# Lane t1-d: goggles return to stock when the PC goes away (dead-man watchdog)

Branch `t1-d-deadman` from `train-1` (`569231d`), worktree `C:/dev/ggl-wt/t1-d`. Blocker of 1.3.0: closing the
program window during a stream left the goggles frozen (user report 01.12 ~19:30).
Evidence folder: `U:/Temp/goggles-video/train-1/t1d/` (`state.log`, camera frames `*.png`, clips `clips/`).
Live helper (not in git): scratchpad `live.py` (read-only state lines, camera crop, start/close/Ctrl+C/kill of our own run).

## Status

- [x] 1. Baseline on built 1.3.0 (exe `ShramkoGogglesLink-Setup-1.3.0.exe`), 01.12 22:04-22:10
- [x] 2. PC side: `orchestrator/deadman.py` (console close / logoff / shutdown / break handler, SIGBREAK / SIGTERM / SIGHUP), wired in `shramko_goggles_link.main()`
- [x] 3. Goggles side: `goggles-mods/dist/natartos_watchdog.sh` (in SHA256SUMS), deploy stops the old one first and starts it last, stop_receiver and --uninstall end it, its files in `OUR_TMP_FILES`
- [x] 4. Tests: `tests/test_deadman.py` (18), `tests/test_watchdog_sh.py` (15, harness `tests/watchdog_harness.py`); scene `window_closed` in `scripts/simulate_waiting.py` (PASS). Whole `tests/`: 218 passed; ruff: all checks passed; G3 rc 0. Negative controls (neg_control.py, ref train-1): test_deadman with old deploy + no deadman NEG OK; with only old deploy NEG OK (14 failed); watchdog tests with no script NEG OK; launcher wiring NEG OK
- [x] 5. Live smoke from source (`python shramko_goggles_link.py` of this worktree in its own conhost window), 01.12 22:26-22:30: PASS
- [x] 6. SECURITY.md (rows + section "When the window is closed or the PC goes away"), docs/FAQ.md, docs/warnings.md, orchestrator/notices.py (FIRST_RUN); older-version advice included. test_notices 13 passed, scan_injection 0 hard

- [x] 7. Adversary review fixes (01.12 evening): clean stop through the watchdog, watchdog before the SELinux step,
  uninstall ends the old watchdog first, PC keep-alive. Tests: whole `tests/` 236 passed, ruff clean, G3 rc 0
  (window_closed PASS). NEG OK: old deploy_goggles3 -> 11 of 11 new close/uninstall/stop tests fail; old watchdog
  script -> 3 of 3 keep-alive tests fail
- [x] 8. Live smoke from source after the fixes, 01.12 22:58-23:14: PASS (table "8. Live smoke" below). It found one
  more bug, fixed in `3b65220`: the watchdog now starts before the pushes, and while it ran from
  `/vendor/natartos/`, the push replaced its script under it. The open deleted file then kept `remount,ro` from
  working, so `/vendor` stayed rw. The fix: the watchdog script is pushed (hash-checked) to
  `/data/local/tmp/natartos_watchdog.sh` and runs from there, and `/vendor` never gets it (test
  `test_watchdog_runs_from_data_not_from_vendor`, NEG OK). Whole `tests/` 237 passed, ruff clean, G3 rc 0
- [x] 9. Second adversary round (review file `C:/dev/ggl-wt/review/test_t1d_round2.py`), section "Adversary round 2" below
  - [x] 9.1 new deploy lets the old watchdog finish before ending it (`take_guard`), stale 'watching' gives up after 5 s
  - [x] 9.2 uninstall under the deploy guard
  - [x] 9.3 restore file before the SELinux write
  - [x] 9.4 keep-alive only while the main loop progresses
  - [x] 9.5 gates (tests, ruff, G3, review file), then live smoke r3 (PASS; one live finding fixed in `8a81b5c`)
- [x] 10. Third adversary round (review file `C:/dev/ggl-wt/review/test_t1d_round3.py`)
  - [x] 10.1 (major, real) `--uninstall` removed `natartos_watchdog.*` even when `stop_receiver` had failed (adb hiccup
    in model_gate / wd_state / VendorRefused): the rm of the pid file makes a living watchdog exit without acting,
    goggles stay permissive, UNINSTALL_DONE printed. Fix: `stop_receiver` returns True only when every step ran and
    no SELinux restore is owed; `uninstall` removes the watchdog files only then, else RECOVERY + `UninstallFailed`
    (the watchdog keeps its pid/restore files and acts on its own timers). `tests/fake_adb.py`: rm of the pid file =
    watchdog exits without acting. Test `tests/test_uninstall_unfinished_stop.py` (4; NEG OK vs `8c67261`: 3 fail).
    Whole `tests/` 253 passed, ruff clean, review file 3 passed
  - [x] 10.2 G3 (`scripts/simulate_waiting.py`): `window_closed` PASS
  - [x] 10.3 live smoke r4 at `ea4e313` (evidence `U:/Temp/goggles-video/train-1/t1d-r4/`), 02.12 03:40-03:46:
    PASS on the goggles' read-only state, all four steps (table "Live smoke r4" below); camera not usable (see there)
- [x] 11. Fourth adversary round (review file `C:/dev/ggl-wt/review/test_t1d_round4.py`)
  - [x] 11.1 (major, real) after the watchdog's stop (`stop_by_watchdog` True) whose enforcing write did not read
    back (it still reports 'done'), `restore_enforcing` read permissive and wrote the byte again: two writers, a
    write after a mismatch. Fix (single-writer rule, no new state or file): `stop_receiver` calls
    `restore_enforcing(write=not by_watchdog)`; with write=False it only reads, and on permissive sets
    `SESSION['blocked']`, prints RECOVERY, writes nothing. The path without a watchdog stop keeps its one guarded
    PC restore. `tests/fake_adb.py`: the watchdog's write honours `stuck`. Test `tests/test_single_writer.py` (2;
    NEG OK vs `ed86900`: 1 fails). Checked case for the lead's exception: a restore file that never reached the
    goggles (adb error on its echo, D3 adoption) would leave the watchdog writing nothing and the PC now writing
    nothing too (RECOVERY); not taken as an exception, because the PC cannot tell "no file" from "file used and
    the write did not take" without a new state, and the second is the very double write of this finding
  - [x] 11.2 (minor, real) `UninstallFailed` said "the watchdog ... was left to finish it" also when the stop had
    already ended it (or it had acted and exited). Fix: `stop_receiver` returns 'finished' / 'ended' (the
    watchdog did its stop or was ended: nobody acts any more) / 'left' (it stopped before ending the watchdog);
    `uninstall` says "left to finish it" only for 'left', for 'ended' "no watchdog runs on the goggles any more"
    + RECOVERY. Tests in `tests/test_single_writer.py` (2 more; NEG OK vs `527ffa2`: 2 fail)
  - [x] 11.3 gates: whole `tests/` 257 passed (1:43), ruff all checks passed, G3 rc 0 (`window_closed` PASS, no
    traceback), review file `test_t1d_round4.py` 2 passed
  - [x] 11.4 live smoke r4: PASS, see 10.3
- [x] 12. Fifth adversary round (review file `C:/dev/ggl-wt/review/test_t1d_round5.py`), lead's rules A and B
  - [x] 12.1 (major, real) the watchdog acted on its own timer (PC asleep, cable out and back) and its write did
    not read back; state 'done' before the quit, `stop_by_watchdog` False, the PC wrote the byte again. Fix by
    the lead's rules instead of the reported path only:
    **Rule A, one restorer** (verified: `selinux_permissive` is called only through `permissive_guarded`, after
    `take_guard` started this session's watchdog, in deploy and `--uninstall`; `stop_receiver` is the only way
    out, from deploy failures, uninstall's finally and the launcher's `stop_once`). `restore_enforcing` lost its
    `write` parameter and its write branch: it only reads; permissive = `blocked` + RECOVERY. `stop_receiver`
    lost `by_watchdog`: stop request (`stop_by_watchdog`), then `stop_watchdog` always, then the PC's bridge/UI
    steps and the read. No normal flow needs the PC write: the only flows that reached it were faults (watchdog
    did not start, gone, ended, did not finish in 30 s / not 'acting' within 5 s, restore file not delivered);
    they now print RECOVERY. Residual: slow goggles whose watchdog needs > 5 s to say 'acting' now end in
    RECOVERY instead of a PC write.
    **Rule B, blocked remembered**: the watchdog writes state `blocked` instead of `done` after its mismatch, and
    keeps a `blocked` it finds at the start of `act` (3 lines in `act`/`restore_selinux`); the PC writes
    `echo blocked > state` once on its permissive-write mismatch (adb error ignored, in-memory flag as before);
    `WD_STOP` no longer removes the state file (a removed rm); `take_guard` reads the state first: `blocked` +
    getenforce permissive = `SelinuxWriteMismatch` (launcher: "stopped for safety" + RECOVERY), no write, no
    watchdog start; `blocked` + enforcing = goes on, `start_watchdog` clears it. `stop_by_watchdog` takes
    `blocked` as finished. Residual (by the rule's own discriminator): a PC permissive write that did not read
    back leaves the word enforcing, so the next session cannot tell it from a restart and writes once more (as
    before round 5); a boot id in the state would close it, not done (new content).
    Tests `tests/test_one_restorer.py` (8) + 2 in `tests/test_watchdog_sh.py` (harness helper `pc_blocked_at`,
    `Goggles.state`); NEG OK vs `4fdc427`: 9 of 10 fail (the "restarted since" control passes). 6 old tests
    that pinned the PC write or the old order rewritten (test_deadman 2, test_deploy_guard 3, test_stock_restore 2:
    the watchdog holds the restore there now). `tests/fake_adb.py`: watchdog 'blocked', state outlives WD_STOP.
    Review file: 1 of 2 fails only on its line `adb.watchdog == 'done'`, which encodes the old state value (rule B
    makes it 'blocked'); with that one word changed both pass
  - [x] 12.2 gates at `b911e39`: whole `tests/` 267 passed (1:43), ruff all checks passed, G3 rc 0
    (`window_closed` PASS, no traceback); review files round 2-4 all pass, round 5 as in 12.1
  - [x] 12.3 live smoke r4/r5/r6: PASS, see 10.3 (one run at `ea4e313` covers rounds 3-6)
- [x] 13. Sixth adversary round (review file `C:/dev/ggl-wt/review/test_t1d_round6.py`), lead's direction
  - [x] 13.1 (major, real) rule B was read before the old watchdog's stop: its mismatch during take_guard left
    'blocked', start_watchdog removed it, the new session adopted the permissive word and its watchdog wrote the
    enforcing byte a second time. Fix: in `take_guard` the one rule-B check (the `cat WD_STATE` read + the
    permissive/raise/log block, unchanged) moved from before `stop_by_watchdog`/`stop_watchdog` to right after
    them, before `push_verified`/`start_watchdog`; the early read is gone (one place), docstring updated. No new
    state, file or timer. Test `tests/test_deadman.py::test_blocked_left_by_the_old_watchdog_during_take_guard_blocks_this_session`,
    NEG OK vs `3c071d2`. `tests/test_deploy_guard.py::test_uninstall_exact_command_list`: the state read now
    follows WD_STOP (order only). Gates: whole `tests/` 268 passed, ruff on the 3 touched files all checks passed
    (same as before), G3 rc 0 (`window_closed` PASS, 0 tracebacks), review round 6: 2 passed

## Live smoke r4 (from source, HEAD `ea4e313`), 02.12 03:40-03:46

Found before (03:40:10): no ShramkoGogglesLink process, no lock, Enforcing, svc running, stock `dji_glasses`, no
bridge, `/vendor` ro, no watchdog process (watchdog log ends "done" 23:47:03). Lock taken 03:40, removed 03:45:50.
Only the Goggles 3 on USB (`--selfcheck`: Goggles3-753XN9N702FSPF, "Other DJI devices on USB: none"). Helpers:
`live.py`, `typein.py` (copied from `t1d-r3/`) and `step.py` in the evidence folder; the program started as
`conhost python -X utf8 shramko_goggles_link.py [--uninstall]` (no other options). Ctrl+C was delivered by
`live.py ctrlc` run as a detached process (AttachConsole + GenerateConsoleCtrlEvent CTRL_C; `ctrlc.txt`:
attach=1 sent=1); WM_CLOSE by `live.py close`. State lines: `state.log`; program logs `run-20261202-0341*.log` to
`run-20261202-034357.log` under `%LOCALAPPDATA%/ShramkoGogglesLink/logs`.

| Step | What happened | State after (read-only) |
|---|---|---|
| A: stream, WM_CLOSE | picture 12 s after the start (Permissive, ours, watchdog watching, 1 client); program gone 1.0 s after WM_CLOSE ("the window was closed: asked the goggles to return", exit after 0.1 s) | +10 s and +30 s: Enforcing (at +30 s `getenforce`: permission denied = enforcing), svc running, stock `dji_glasses`, no bridge, `/vendor` ro, no watchdog process, `wd_state=done` |
| B: start again, Ctrl+C | picture in 12 s; gone 6 s after Ctrl+C; "the watchdog ... set their own state back", "reads enforcing; nothing written", "Stopped."; RECOVERY lines in the log: 0 | +8 s: Enforcing, svc running, stock, no bridge, ro, no watchdog process |
| C: `--uninstall` | gone after 3 s; watchdog watching, one permissive write, `/vendor` ro again, watchdog restored, "reads enforcing; nothing written", UNINSTALL_DONE text ("Uninstall finished: the receiver files were removed") | Enforcing, svc running, stock, no bridge, ro, no watchdog; `ls -d /vendor/natartos`: no such file; `/data/local/tmp`: only `usb_away.*` (not ours) |
| D: fresh deploy, 60 s of picture, Ctrl+C | "[3/6] push ... (verified)", picture in 14 s (ddagrab + h264_nvenc 100 fps); +60 s still Permissive/ours/watching/1 client; gone 7 s after Ctrl+C; watchdog did the stop, PC "reads enforcing; nothing written", RECOVERY 0 | +8 s and end (03:45:40): Enforcing, svc running, stock `dji_glasses`, no bridge, `/vendor` ro, no watchdog process |

Camera: not usable in this run. Fresh frames (`fresh-frame.png`, `fresh-bright.png`, `A-stream-full.png`) show
the monitor only; the eyepiece is not in the frame, neither on the stock screen nor while streaming, so no new
region was saved and no camera look counts. The goggles' picture is confirmed by the program log and the state
lines only.

## 8. Live smoke after the adversary fixes (from source)

Found at 22:41 (before anything): no ShramkoGogglesLink process, no lock, Enforcing, stock `dji_glasses`, no
bridge, `/vendor` ro, no watchdog process (the normal after-quit state of the 22:26 run). Lock taken 22:58 and
removed 23:13:52. Evidence: `U:/Temp/goggles-video/train-1/t1d-r2/` (`state.log`, `*.png`, `clips/`). The camera
region was checked again on a fresh frame (`fresh-frame.png`; the eyepiece is inside the crop) and saved to `region.json`
(0.76,0.38,0.89,0.58). Commands: the scratchpad `live.py` (start in its own conhost, `close` = WM_CLOSE,
`ctrlc` = AttachConsole + GenerateConsoleCtrlEvent CTRL_C after it clears the inherited ignore flag, the method in
`ctrlc.txt`). The first-run consent was typed with `typein.py` (WriteConsoleInput "yes").

| Run | What happened | State after (read-only) | Camera |
|---|---|---|---|
| 0 (code before `3b65220`) | picture in 22 s; `/vendor` stayed **rw** (console WARNING); the watchdog had `/vendor/natartos/natartos_watchdog.sh (deleted)` open; Ctrl+C: "the watchdog on the goggles stopped the receiver...", PC wrote nothing to SELinux | Enforcing, stock UI, no bridge, `/vendor` rw (it resets at power-off; the next run remounted it ro) | not taken |
| A: stream, close window (WM_CLOSE) | picture in 10 s, `/vendor` ro during the stream, watchdog `watching`; program gone 0.7 s after the close ("asked the goggles to return..."); watchdog done 23:11:49 | +10 s and +30 s: SELinux enforcing (getenforce: permission denied = enforcing), svc running, stock `dji_glasses`, no bridge, `/vendor` ro, `wd_state=done` | streaming: desktop (`A-streaming.png`); +30 s: stock DJI cyan screen "Connecting to DJI" (`A-close+30s.png`) |
| C: start again, Ctrl+C | picture in 20 s; program gone 6 s after Ctrl+C; log: watchdog stopped it, then the PC's read-before-write check found enforcing and wrote nothing | +8 s: Enforcing, svc running, stock `dji_glasses`, no bridge, `/vendor` ro, no watchdog process | streaming: desktop (`C-streaming.png`); after: stock DJI screen (`C-ctrlc-after.png`) |

End state: the normal after-quit state. Left over from the older layout: `/vendor/natartos/natartos_watchdog.sh`
(not used any more, removed by `--uninstall`).

## Adversary review (01.12), what was done

| # | Finding | Verdict | Fix |
|---|---|---|---|
| 1 blocker | clean stop killed the watchdog first and cleared `receiver_started` | real | `stop_receiver`: `stop_by_watchdog` (stop request, wait up to 30 s for `done`), then the PC checks each part (read-before-write finds enforcing, writes nothing) and `WD_STOP` last; if no watchdog or it does not finish, `WD_STOP` first (one SELinux writer). `receiver_started` False only after the stop |
| 2 major | deploy unguarded from the SELinux write to `start_watchdog` | real | watchdog started right after `stop_watchdog`, before `[1/6]`; restore file written the moment the restore is owed (`_ON_OWED` hook in `selinux_permissive`, again after it); `deadman.session_active` = `receiver_started or selinux_wrote`; a deploy failure before the inject now also goes through `stop_receiver` |
| 3 minor | `--uninstall` wrote SELinux while an old watchdog could act | real | `stop_watchdog` after `vendor_gate`, before `selinux_permissive` |
| 4 minor | pause with no pause frame -> 60 s stall cut | real | PC keep-alive: `deadman.KeepAlive` touches `natartos_watchdog.alive` every 5 s while the session is active (only when the watchdog's pid file exists); each touch resets the watchdog's idle and stall counters; comment fixed |
| 5 minor | encoder probes without a client > 20 s / several > 90 s | real | same keep-alive (idle counter covers no-client and first-client grace) |
| 6 minor (t1-e) | `--goggles` silently ignored without a PnP list | see `train-1-t1e.md` | |

## Adversary round 2 (02.12 night), what was done

| # | Finding | Verdict | Fix |
|---|---|---|---|
| 1 major | deploy's `stop_watchdog` dropped an earlier run's watchdog and its restore file before this run owed anything | real | `take_guard` (deploy and uninstall): `stop_by_watchdog` first (the old watchdog finishes: stock UI, ro, enforcing), then `stop_watchdog`, push, start. `stop_by_watchdog` gives up after `WD_REACT_S`=5 s of 'watching' (a state file left by a power-off has no process; a living watchdog says 'acting' within 1-2 s). Tests `test_new_deploy_lets_the_old_watchdog_finish_before_it_is_ended`, `test_stale_watching_state_does_not_hold_up_deploy` (NEG OK vs `ebe9b68`). Residual: an old watchdog that is alive but does not finish in 30 s is ended as before |
| 2 major | `--uninstall` wrote permissive and remounted rw with no watchdog, no restore file, no close handler | real | `uninstall` reuses the deploy guard: `take_guard` + `permissive_guarded` (both factored out of `deploy`, one code path), every way out through `stop_receiver` (the watchdog finishes: ro, enforcing; the PC checks; `WD_STOP`), then the watchdog's own files go and `ls` reads back. The launcher installs `deadman` before the `--uninstall` branch (close = stop request). **Order guarantee**: the watchdog acts only on (a) a stop request, sent by `stop_receiver` after the removal and ro, or by the close handler as the process ends (then the PC's SELinux write only follows `stop_by_watchdog`, one writer); (b) 90 s without a keep-alive (touched every 5 s while the session is active and the main thread logs; uninstall logs every step). The removal's `rm` leaves `natartos_watchdog.*` (pid file) alone, so the watchdog never exits or acts because of it; those files go only after `WD_STOP`. Uninstall now pushes the watchdog script (hash-checked) and removes it at the end. Tests `test_close_during_uninstall_reaches_a_watchdog_that_holds_the_restore` (4), `test_uninstall_ends_watchdog_and_removes_its_files`, `test_uninstall_ends_old_watchdog_before_its_selinux_step` (NEG OK vs `d503b33`: 6 fail); 4 older uninstall tests updated (the watchdog, not the PC, now sets enforcing back; exact command list). "Close the window during uninstall" is covered by tests only, not live |
| 3 minor | restore recorded only after the write and its read-back | real | `selinux_permissive`: `selinux_wrote`/`selinux_addr` and `_owed()` (restore file) just before the one write; on a read-back mismatch `blocked` and `_owed()` again removes the file; `selinux_wrote` stays True then (restore_enforcing says RECOVERY, writes nothing; `test_readback_mismatch_one_write_then_never_again` updated). Tests `test_close_during_the_selinux_write_or_its_read_back_keeps_the_goggles_guarded` (2, NEG OK vs `ac2772f`), `test_read_back_mismatch_leaves_no_restore_file` |
| 4 minor | keep-alive had no link to the main loop | real | `KeepAlive` touches only within `PROGRESS_S`=45 s of the last `progress()`; `deadman.progress()` counts only on the main thread; the launcher's `log_only`, `console_status`, `say` call it (deploy steps, probes each log within 25 s, the stream loop's stats every 3 s; the reader thread's goggles lines do not count). Hung main loop: touches stop 45 s after the last line, then the watchdog's own 20/60/90 s rules. Tests `test_keepalive_needs_recent_main_thread_progress`, `test_launcher_log_lines_are_progress` (NEG OK vs `54db532`) |

Gates after 1-4 (commit `20cf1e8`): whole `tests/` 248 passed, ruff all checks passed, G3 rc 0 (`window_closed` PASS),
review file `test_t1d_round2.py` 5 passed.

### Live smoke r3 (from source), 01.12 23:39-

Found before (23:39:18): no program process, no lock, Enforcing, stock `dji_glasses`, no bridge, `/vendor` ro, no
watchdog process, `wd_state` empty (log ends "done" 23:13:31). Lock taken 23:39. Evidence `U:/Temp/goggles-video/train-1/t1d-r3/`.

| Step | What happened | State after (read-only) | Camera |
|---|---|---|---|
| a: stream, WM_CLOSE | picture 4 s after the log check; program gone 1.2 s after the close ("asked the goggles to return", exit after 0.1 s) | +10 s and +30 s: Enforcing, svc running, stock `dji_glasses`, no bridge, `/vendor` ro, no watchdog process, `wd_state=done` | `A-streaming.png` desktop; `A-close+30s.png` stock DJI "Connecting to DJI" |
| b: start again, Ctrl+C | picture in 18 s; gone 7 s after Ctrl+C; the watchdog stopped it. **Live finding**: the PC's check then read the enforcing bytes (0x01000100) but `getenforce` still said Permissive (cache lag) and printed a false RECOVERY to the console twice. Fixed in the next commit: enforcing bytes at the checked address = nothing owed (test `test_quit_after_the_watchdog_restore_no_false_recovery_while_getenforce_lags`, NEG OK vs `20cf1e8`) | Enforcing, svc running, stock, no bridge, ro, no watchdog process | `B-streaming.png` desktop; `B-ctrlc-after.png` stock DJI screen |
| c: `--uninstall` (with the fix `8a81b5c`) | finished in about 6 s: watchdog watching, one permissive write, `/vendor` ro again, "the watchdog on the goggles stopped the receiver and set their own state back", "reads enforcing; nothing written", UNINSTALL_DONE. Nothing was cut (no close during it; that path is covered by tests only) | Enforcing (getenforce: permission denied), svc running, stock, no bridge, `/vendor` ro, no watchdog; `ls -d /vendor/natartos`: no such file; `/data/local/tmp` holds only `usb_away.*` (not ours) | not taken |
| d: fresh deploy, 62 s of picture, Ctrl+C | all files pushed ("[3/6] push ... verified"), picture in 18 s (ddagrab + h264_nvenc 100 fps); +60 s still Permissive/ours/watching with a client; gone 6 s after Ctrl+C; watchdog did the stop, PC "reads enforcing; nothing written", no RECOVERY | Enforcing, svc running, stock `dji_glasses`, no bridge, `/vendor` ro, no watchdog process | `D-streaming+30s.png` desktop; `D-ctrlc-after.png` stock DJI "Connecting to DJI" |

End state (23:47): the normal after-quit state (receiver files installed by step d, Enforcing, stock UI, `/vendor` ro, no
watchdog process, no program process). Lock removed 23:47:11. Final gates at `8a81b5c`: whole `tests/` 249 passed,
ruff clean, review file 5 passed. Not done live: the finding-1 take-over from a killed run (an old watchdog still
watching) and a close during `--uninstall`; both by tests only.

## Design

- PC (`orchestrator/deadman.py`): SetConsoleCtrlHandler for CLOSE/LOGOFF/SHUTDOWN/BREAK, signal handlers for
  SIGBREAK/SIGTERM/SIGHUP. If a receiver of this session runs: one command `touch /data/local/tmp/natartos_watchdog.stop`
  (adb timeout 2.5 s, in a thread), then `os._exit(130)` within 3 s. Ctrl+C keeps the clean stop.
- Goggles (`natartos_watchdog.sh`, pushed to and run detached with setsid from `/data/local/tmp/`): polls every 1 s.
  Client = ESTABLISHED line on local `:A5B4` in `/proc/net/tcp` (adbd holds it for `adb forward`); frames flowing =
  client present and bridge `rchar` grew. Acts on: stop request (when frames do not flow), no client for 20 s after
  one was seen, no first client in 90 s, client connected but nothing read for 60 s (PC asleep; a paused stream still
  sends 1 frame/s). Act = pkill bridge, kill inject loop + injected dji_glasses, `start dji_glasses`, wait for stock,
  remount /vendor ro + check, SELinux from `natartos_watchdog.restore` (`ADDR ADDR+1 0x01000000`, written by deploy
  only when the session owes the restore; deleted before use): read 32 bits, write 1 byte only on exact
  `0x01000000`, read back, never twice. Then exits. Single instance via pid file + cmdline check.
- Deploy: `stop_watchdog` right after the gates (waits up to 30 s if the old one is acting), then push and
  `start_watchdog` before the SELinux step (console warning if it does not report `watching`). `stop_receiver` asks
  it to stop and waits for `done`, then checks, then ends it; `--uninstall` ends it before its SELinux step.
  PC keep-alive every 5 s resets its idle/stall counters (see section 7).

## 5. Live smoke (fix, from source)

| Case | What happened | State after (read-only) | Camera |
|---|---|---|---|
| A: window closed (WM_CLOSE) | picture after 18 s; program gone 1.3 s after close; its log: "the window was closed: asked the goggles to return to their own state now", "exit after 0.1 s"; watchdog log 22:27:07 "acting: the PC asked to stop", done 22:27:10 | +10 s and +30 s: Enforcing, svc running, stock dji_glasses, no bridge, /vendor ro, wd_state done | +30 s stock DJI cyan screen (`A-close+30s.png`) |
| B: start again, then taskkill /F | picture came back after 16 s (`B-streaming.png`: desktop); killed ~22:28:2x; +10 s still ours (inside the 20 s); watchdog 22:28:48 "acting: no PC client for 20 s", done 22:28:51 | +35 s: Enforcing, stock dji_glasses, no bridge, /vendor ro | +35 s stock DJI screen (`B-kill+35s.png`) |
| C: start again, Ctrl+C | picture after 16 s; program gone 5 s after Ctrl+C | +15 s: Enforcing, svc running, stock dji_glasses, no bridge, /vendor ro; no watchdog process (`pidof sh` list), only `natartos_watchdog.log` left in /data/local/tmp | not usable: the camera framing changed at ~22:30 (eyepiece no longer in the run-08 region, `C-ctrlc+15s.png`) |

End state: the normal after-quit state (receiver files installed, enforcing, stock UI, /vendor ro, no watchdog).
Lock `C:/dev/.goggles-lock` taken 22:02, removed 22:31. `usb_away.sh`/`usb_away.log` in /data/local/tmp are not ours
(29.11, another lane); left alone.

## Not verified

- Windows log-off and shutdown events (not triggered live; per the Windows docs a console process that loaded
  user32 does not get them, then the 20 s watchdog covers it).
- PC sleep and a pulled cable live (the stall and no-client rules are tested in the shell harness only).
- The onefile build (`deadman` added to the spec hiddenimports; not built in this lane). The 1.3.0 exe's
  bootloader also receives the close event; behaviour of the bootloader + child pair on close not checked.
- The macOS launcher `mac/goggles_link_mac.py` still deploys its own way (no watchdog, no handler).
- The power-on problem the user reported: not reproduced, cause unknown.

## 1. Baseline (1.3.0 as built)

Found at 22:02, before anything of this lane ran: the goggles were already in the "PC went away" state from an
earlier run that was not this lane's (no ShramkoGogglesLink process on the PC; bridge log `client disconnected`
about 13 min earlier): Permissive, `eyepiece_bridge` listening with no client, injected `dji_glasses`, inject
loop running, `/vendor` ro. Camera: a frozen desktop frame in the eyepiece (`pre-baseline.png`).

Run (log `run-20261201-220436.log`): the 1.3.0 exe adopted the permissive state (D3 path), picture after 24 s,
`clients=1`. Window closed with WM_CLOSE (the X button): the program was gone in 2.0 s, its log has no stop line.

| Time | getenforce | bridge | dji_glasses | inject loop | /vendor | client | camera (eyepiece) |
|---|---|---|---|---|---|---|---|
| +10 s | Permissive | running (2 pids) | ours (injected) | running | ro | 0 | frozen desktop frame, monitor shows other content (`baseline-close+10s.png`) |
| +60 s | Permissive | running | ours | running | ro | 0 | same frozen frame, identical to +10 s (`baseline-close+60s.png`) |

So on 1.3.0 the goggles stay in the injected, permissive, frozen state until power-off. `/vendor` stays ro
(deploy remounts it ro before the inject), so the open items after a close are SELinux, the receiver and the frozen UI.

Recovery: 1.3.0 started again, picture after 20 s, Ctrl+C: program gone after 5 s; at +20 s stock state:
`getenforce` = "Permission denied" (the shell cannot read it under enforcing; under permissive it prints
Permissive), `init.svc.dji_glasses` running, stock `dji_glasses`, no bridge, `/vendor` ro. Camera: the stock DJI
screen, a bright cyan field (`baseline-recovered2.png`).

Note for live work from Git Bash: a program started from it inherits "ignore Ctrl+C"; `live.py start` clears it
first (`SetConsoleCtrlHandler(NULL, FALSE)`), otherwise Ctrl+C never reaches the program.

Facts seen on the goggles (read-only) for the design: `/proc/net/tcp` exists (no `tcp6`); the bridge listens on
`0100007F:A5B4` (st `0A`), a PC client shows as st `01` on the same local address; `/proc/<bridge>/io` is
readable (`rchar` grows while frames arrive); the bridge logs `client disconnected` and `rx .. fps` lines.

## Cost notes

- t1-d (01.12, ~50 turns): most went to the live helper (start in a closable conhost, WM_CLOSE, Ctrl+C injection: Git Bash
  passes "ignore Ctrl+C" to children, one wasted run) and to the shell harness. Cheaper: a committed `tools/live/`
  helper with state/cam/start/close/ctrlc/kill, and a note in ENV.md about the inherited Ctrl+C flag.
- adversary review t1-d + t1-e (01.12, ~20 turns): most went to tracing the PC stream loop (eyepiece_pc) for gaps
  longer than the watchdog timeouts. Cheaper: a short note in the status file on which PC paths hold or drop the
  client connection and for how long. Adversary tests: C:/dev/ggl-wt/review/test_t1d_adversary.py (3 FAIL = open).
- adversary fixes t1-d + t1-e (01.12, ~45 turns): most went to updating old tests whose exact call order changed,
  and to one extra live run caused by the /vendor script being replaced under the running watchdog. Cheaper: a fake
  adb that models open files on /vendor (remount,ro refused while a replaced file is open), so the unit tests
  would have caught it before the live run.
- adversary round 2 t1-d (01.12, ~14 turns): most went to the lane's full test run (2 min, moved to background) and to
  matching fake-adb command strings (`2>/dev/null` suffix, global time.sleep patch). Cheaper: a short list of the exact
  fake-adb hooks in tests/fake_adb.py's docstring. Tests: C:/dev/ggl-wt/review/test_t1d_round2.py (4 FAIL = open).
- round-2 fixes + live r3 t1-d (01.12, ~40 turns): most went to rewriting the 7 uninstall tests that pinned the old
  command list, and to finding the live helpers (live.py was in the session scratchpad, not in t1d-r2). Cheaper: keep
  live.py/typein.py in the evidence folder, and uninstall tests that assert order/invariants instead of exact lists.
- adversary round 3 t1-d (02.12, ~17 turns): most went to reading deploy_goggles3.py's stop/uninstall region and the
  fake adb's watchdog model (it does not model "pid file removed = watchdog exits without acting"; the test adds it).
  Cheaper: that rule in fake_adb itself. Tests: C:/dev/ggl-wt/review/test_t1d_round3.py (3 FAIL = open, one finding).
- round-3 fix t1-d (02.12 00:23, ~12 turns): the whole tests/ (1:43) and G3 (>2 min, went to background) were the
  slowest; the fix itself was 6 edits. Cheaper: start G3 in the background right after the targeted tests. Live
  smoke r4 skipped by the limit guard (5-hour window 87 %).
- adversary round 4 t1-d (02.12, ~16 turns): most went to the lane's whole tests/ run (1:33) and reading the
  stop/uninstall region again. Cheaper: a short map of stop_receiver's outcomes (who owes the restore after each
  step) in this file. Tests: C:/dev/ggl-wt/review/test_t1d_round4.py (2 FAIL = open, 1 major + 1 minor).
- round-4 fix t1-d (02.12, ~14 turns): most went to the whole tests/ run (1:43) and G3; the fixes were 7 edits. Cheaper: run tests, ruff and G3 in one command from the start (ruff only as python -m ruff here).
- round-5 fix t1-d (02.12, ~25 turns): most went to the 7 old tests that pinned the PC's enforcing write or the
  stop order, and to finding that rule B's word check cannot see a PC permissive-write mismatch. Cheaper: tests
  that assert "who wrote" (wd_writes vs devmem_writes) instead of exact call lists.
- round-6 review t1-d (02.12, ~14 turns): most went to reading take_guard/stop_by_watchdog/start_watchdog together to see the order of the 'blocked' read against the old watchdog's stop. Cheaper: a who-owes-the-restore table per take_guard step in this file. Tests: C:/dev/ggl-wt/review/test_t1d_round6.py (2 FAIL = open, 1 major).
- round-6 fix t1-d (02.12, ~10 turns): most went to the whole tests/ run (2 min, twice: one exact call-list test pinned the old order). Cheaper: grep the tests for the moved command before the first full run.
- live smoke r4 t1-d (02.12 03:40, ~17 turns): most went to finding the eyepiece in the camera frame (it is out of
  frame now) and to the helper sequencing. Cheaper: a committed `tools/live/` with one `smoke` command running all
  four steps, and a camera re-aim before the next live stage.
