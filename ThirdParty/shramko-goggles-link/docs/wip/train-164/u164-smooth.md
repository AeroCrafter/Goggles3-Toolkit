# Lane u164-smooth: 360 sessions stay at 100 fps, smaller screen copy (lead 33, 06.12)

Base `train-164` (1d710b2). Rules `docs/wip/train-plan/00-common.md`; code map `docs/agent-map.md`; train plan
`docs/wip/train-164/00-plan.md`. Diagnosis with file:line and log numbers: `C:/dev/ggl-wt/review-33/diag-360-smooth.md`
(read sections Q2, Q3, Q5 first).

## Why
Owner 06.12 ~19:30: in 360 the orientation is fine; "the main problem was the jerking and the large delay; the video
was not smooth, especially on fast-moving objects". Laptop run 2 (1.6.3): autotune stepped every 360 session from 100
to 50 fps ~5 s after start, judging the two 3-s windows of the browser launch (W0 send 75.9, W1 65.1/66.5); W0 later
held 100.2 fps with 0 late drops, W1 stayed at 50 for ~115 of 121 s. At 50 a 60 fps film loses 1 frame in 6. The
2560x1440@165 laptop screen is not switched for 360 sessions by design (`display.py` LARGEST_KEPT).

## Items
1. **S1 warm-up** The fps step-down rule ignores windows until the first picture is confirmed AND for 15 s after the
   session start and 15 s after any browser launch / full-screen change (named constants); for web360/play360 sessions
   the down step needs 4 low windows instead of 2. Put the logic in `autotune.StepPolicy` (an explicit `hold(until)` /
   start-time API); the sender calls it at session start and at browser launch (minimal call lines in
   `eyepiece-pc/eyepiece_pc.py`, only at the caller of the policy and the browser-launch point; another lane (u164-q
   Q3) edits the encoder-argument code of the same file now: do not touch that region). Temperature rules unchanged.
2. **S2 step line** The step line prints the reason (low send fps x/y over n windows, temperature N C, bitrate) and the
   NVENC GPU temperature when read (`eyepiece_pc.py` step line + `plan.messages`).
3. **S3 bits before frames (web360/play360 only)** Step order for these sessions: bitrate x0.75 first, then 100 -> 50;
   desktop sessions unchanged. Step-up order mirrors it.
4. **S4 screen for 360** The web360 display rule also switches a monitor larger than 1920x1080 (or not 16:9; same test
   as u164-res `match_wanted`) to 1920x1080 at its best refresh >= 60 Hz (laptop: 1920x1080@165). `--web360-display=keep`
   still keeps it. Restore paths are the existing DisplayHold ones (list them with their tests in Status). The window /
   browser `--window-size` follows the switched mode (check it).

## Tests
Fake clock for S1 (no step in warm-up; step after it with 4 low windows for web360; desktop unchanged), S2 line text,
S3 order (web360 vs desktop), S4 choose() for 2560x1440@165, 3840x2160@30, 1920x1080@60, 2560x1080@144 (not 16:9) and
`keep`. NEG against base for each.

## Never
Run the program or the launcher with any args, adb, USB, goggles. Change this PC's display mode. No push, no PR, no
stash. Do not edit the encoder-argument building or the launcher's option parser (lane u164-q Q3).

## Status
- [x] S1 `autotune.StepPolicy.session_start(kind)` / `picture_confirmed()` / `hold(until)` / `hold_for(s)`; constants
  `STEP_WARMUP_S = 15`, `STEP_LOW_WINDOWS_360 = 4`, `SMOOTH_KINDS`. A window that began before the hold (or before the
  confirmed picture) is neither low nor stable, like a paused one; the temperature and 1 MiB rules are not held. No
  `session_start` call = the old rule (old tests, fake plans). Plan delegators `session_start`, `picture_confirmed`,
  `hold_steps`. Sender: `tell_plan()` (never raises) at `session()` start (kind web360/play360/desktop), at the
  confirmed picture, in `Web360Link.picture` after the browser start and in `Web360Link.check` on a full-screen change
  (`Web360Session.fs`). Encoder-argument code untouched.
- [x] S2 policy reason `low send fps X/Y over N windows of 3 s[, GPU N C]; fps 100 to 50 | bitrate x0.75`, hot rule
  `temperature N C (GPU, >= 87 C)`; sender `step_line()` + `step_reason()` append ` (reason: ...)` after
  "in the same connection" (gui `STEP_LINE` still matches, test checks it).
- [x] S3 `StepPolicy.steps()` for web360/play360: (100, m), (100, m x0.75), (50, m x0.75); desktop unchanged; up mirrors.
  Tests `tests/test_u164_smooth.py` (18, fake clock, run-2 W1 replay); NEG OK vs ab247fc (15 of 17 S1-S3 tests fail on
  base; the 2 that pass guard the unchanged desktop/no-event rule); session wiring test NEG OK. Touched suites
  (step_policy, step_down, autotune_messages, gui_u161_quality(+r1), web360_wiring, web360_lat, dim_after_step_down,
  launcher_run_log): 143 passed. ruff clean.
- [x] S4 `web360/display.py`: `LARGEST_KEPT` gone; `needs_switch` = below 60 Hz or `match_wanted` (larger than
  1920x1080 or not 16:9); `choose` for a size/shape-only switch takes only modes smaller in area than the current one
  (never just another refresh, never a larger desktop on a small panel); its "no mode" line only for monitors larger
  than 1920x1080 (a 1366x768 panel stays silent, as before). Laptop 2560x1440@165 -> 1920x1080@165; ultrawide
  2560x1080@144 -> 1920x1080@144; 3840x2160@30 and 1920x1080@60 as before; `keep` makes no call. Browser window: the
  sender re-reads the monitor list after the switch (`run()`), `web360_monitor_rect` -> `monitor_args`
  `--window-size=1920,1080` (test with the run wiring); real DXGI numbers after a real switch: not verified (no display
  change allowed on this PC). Sender help text, README.md:127, docs/FAQ.md:49 updated; docs/STATUS.md:58 and
  docs/releases still say "larger than 2560x1440" (lead's files). Tests: 6 choice cases + 3 sender tests in
  `tests/test_u164_smooth.py`, `test_web360_display.py` case 1440p144 now expects 1920x1080@144; NEG OK vs ab247fc
  (5 of 9 S4 tests fail on base). Display suites (11 files) 161 passed. ruff clean.
  Restore paths (existing `DisplayHold`, unchanged) and their tests:
  1. session end in `run()` finally -> `web360_stop` -> `hold.restore()` exactly once: `test_web360_display.py`
     `test_switch_before_the_probes_and_restore_on_every_end` (stream error, Ctrl+C, exception, SystemExit),
     `test_two_monitors_only_the_streamed_one_switches_and_comes_back`; new `test_s4_laptop_switches_...`.
  2. atexit belt + console handler (Ctrl+C -> KeyboardInterrupt path, console close restores on its own thread within
     `CONSOLE_RESTORE_BUDGET_S`): `test_restore_exactly_once_from_every_belt`,
     `test_t3a_review_b_r1.py::test_console_close_the_goggles_stop_request_goes_before_the_display_restore`,
     `test_t3a_review_b_adversary_r1.py::test_console_close_display_handler_does_not_hold_the_goggles_stop_request`.
  3. deadman exit step (launcher: close, log-off, shutdown, Ctrl+Break, SIGTERM): `test_web360_adv21b.py`
     `test_ctrl_break_puts_the_monitor_back_before_the_exit`, `test_the_stop_request_goes_first_then_the_reset_then_the_exit`,
     `test_after_the_sessions_own_end_a_later_deadman_exit_calls_nothing`, `test_close_while_the_main_thread_restores_...`.
  4. armed before the switch, Ctrl+C during the switch: `test_t3a_review_b_r1.py::test_restore_is_armed_before_the_mode_is_set`,
     `test_t3a_review_b_adversary_r1.py::test_ctrl_c_during_the_switch_still_puts_the_mode_back`.
  5. refused switch / switch that lands elsewhere put back at once: `test_refused_switch_keeps_the_mode_and_drops_the_note`,
     `test_switch_that_lands_elsewhere_is_put_back_at_once`.
  6. killed process: the note `web360-display.json` puts the mode back at the next start (`restore_stale`):
     `test_any_start_puts_a_killed_sessions_mode_back`, `test_note_with_a_foreign_mode_is_dropped_untouched`,
     `test_note_of_a_running_session_is_kept`, `test_broken_note_is_dropped`, `test_web360_int21.py`
     `test_note_of_a_dead_switcher_restore_one_line` / `..._live_switcher_no_restore_no_line`.
  7. a mode somebody else set is left alone; registry mode: `test_mode_set_by_somebody_else_is_left_alone`,
     `test_registry_mode_other_than_before_gets_the_mode_before`; reconnect keeps the mode, no second switch:
     `test_lost_connection_keeps_the_mode_reconnect_switches_no_second_time`.

Final check (HEAD after S4): `ls tests | grep -i "autotune\|display\|step"` (9 files) + `test_u164_smooth.py`:
122 passed; ruff clean on every changed .py. Not run: the program, the launcher, goggles, a real display switch.

## Cost notes
- Fix stage: one read of autotune/display slices plus the review was enough; a single batched edit script saved turns.
- u164-smooth (06.12, ~30 replies): most turns went to finding the session's event points (session start, confirmed
  picture, browser launch, full screen) across `session()` and `Web360Link`, and to one source-literal test
  (`test_gui_u161_quality` greps the step-line format string); an agent-map row "step policy: caller, events, the
  step line and who parses it" would have saved ~4 turns.

## Fix stage (lead 33) after review HOLD (`C:/dev/ggl-wt/review-33/review-u164-smooth.md`)
- **M1** A step caused by heat (87 C rule) goes straight to the first level with lower fps (in 360: (50, m x0.75)),
  as before the lane; only the fps rule uses the 360 bits-first order. Test: fake clock web360 hot -> first step lowers
  fps at once; desktop unchanged. NEG.
- **M2** `choose()` for a size/shape-only switch keeps only modes with refresh >= min(current refresh, 100); if none,
  no switch (and the existing "no mode" line only where it was before). Tests: 2560x1440@144 with 1080p only at 60 ->
  no switch; 1920x1200@144 with 1080p@144 -> switch; 2560x1080@144 with 1080p@60 only -> no switch; laptop
  2560x1440@165 -> 1080p@165 still. NEG.
- **m (review)** a full-screen change re-arms the hold at most once per 60 s (a flapping page cannot hold the fps rule
  forever); a test that the 1 MiB IDR rule still acts during the hold.

### Status fix stage
- [x] M1  - [x] M2  - [x] m  (tests in test_u164_smooth.py; NEG OK vs 5d2083f: 4 of 6 fail on old code)
