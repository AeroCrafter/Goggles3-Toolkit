# Lane u164-res: the PC screen at 1920x1080 while streaming, on by default (lead 32, 06.12)

Base `train-164` (65b9576). Rules `docs/wip/train-plan/00-common.md`; code map `docs/agent-map.md`; train plan
`docs/wip/train-164/00-plan.md` (owner's words 06.12 ~15:00).

## Why
Owner: "do you lower the screen to Full HD before streaming? I need minimal latency". Since 1.6.2 the Quality screen has
"Switch to 1920x1080 while streaming" (window block `match_display`, `--match-display`), OFF by default. Measured in
1.6.2 on our PC (RTX 4090, 3840x2160 monitor at 30 Hz, Goggles 3): 12 % of one CPU core with it on vs 151 % off; 50-57
pictures/s vs 30-37. The 360 sessions (`--web360`) already switch to 1920x1080 on their own (`--web360-display=keep`
turns that off).

## Items
1. R1 Default ON for Goggles 3 when the PC screen is larger than 1920x1080 or not 16:9 (same conditions the option
   uses today); OFF stays possible on the Quality screen and by a console flag (find the existing negative form or
   add `--no-match-display`); Integra / Goggles 2 unchanged (not offered). A person who switched it OFF before keeps OFF
   (saved choice wins over the new default: check how settings store "never set" vs "off"; write it in Status).
2. R2 Make sure every way out restores the monitor's mode: Stop, window close, program error, the dead-man stop, a
   second Start while switched (read the 1.6.2 code and its tests; list each path with the test that covers it; add
   the missing ones). Windows that move at Start/Stop: one line on the Quality screen (exists? keep).
3. R3 Texts: Quality screen line (en, ru, uk, pl, tr keys), `docs/FAQ.md` and `docs/STATUS.md` lines "on by default
   since 1.6.4" (STATUS is the lead's at release: put the line in Status for the lead instead), the first-run notice
   if one mentions it.
4. R4 Tests: default resolution logic (new install, saved OFF, saved ON, Integra), restore paths; NEG against base.

5. R5 (lead 32, 06.12, decision on R1's open point): REVERSED — a monitor already at 1920x1080 16:9 DOES get the
   faster no-resize chain by default (`auto` there = what bare `--match-display` does on such a monitor: no mode
   switch, the native chain). Reason: the owner asked for minimal latency, laptops usually have exactly such screens
   (his complaint is on a laptop), and that chain ran live on Goggles 3 in 1.6.2's G8. Keep the other `auto` rules,
   the saved OFF, `--no-match-display`, Integra/Goggles 2 untouched. Tests + NEG; say in Status what exactly differs in
   the capture command line between the two chains on a 1920x1080 monitor (so the G8 check knows what to look for).

## Never
Run the program or the launcher with any args, adb, USB. Change the display mode of this PC. No push, no PR, no stash.

## Status
- [x] R1 Default ON. Launcher `stream_options()`: neither flag -> appends `--match-display=auto` (not with `--web360`,
  `--play360`); new console flag `--no-match-display` (no negative form existed); both flags -> refused, nothing started.
  Sender: `--match-display` bare = True (1.6.2 switch, any monitor not at 1920x1080), `=auto` = only when
  `web360/display.match_wanted()` (larger than 1920x1080 or not 16:9, = `gui/home.screen_fit`), never with the 360
  player; otherwise exactly a run without the flag (no hold, old chain: a 1920x1080 monitor does NOT get the
  native chain by default). The sender alone (`parse_args([])`, selftest, latprobe fake) stays off.
  Settings: window block key `match_display` absent = never set; `save_match_display` is the only writer and writes
  only on a click, so `False` is always a person's OFF. `home.match_display_choice()` = True/False/None;
  `saved_match_display()` = shown value (None -> True). Window Start: None -> no flag (launcher default), True ->
  `--match-display`, False -> `--no-match-display`. Integra / Goggles 2: the window's bridge start returns before
  any flag; `bridge_path()` never reads the options (test of 1.6.2 kept).
- [x] R2 Restore paths (all through the one `DisplayHold`, restore exactly once):
  Stop / launcher end: `main()` finally -> `web360_stop` (test_u162 `test_switch_then_stop_restores_once`,
  test_gui_clean_stop `test_each_exit_runs_the_one_clean_stop_once`). Window close: `Desktop.closing` -> clean stop
  (test_gui_clean_stop `test_window_close_during_a_session_waits_for_clean_stop`). Ctrl+C / SystemExit: `run()`
  finally (test_u162 `test_window_close_and_ctrl_c_restore`). Program error: (test_u162
  `test_exception_in_the_run_restores`). Killed hard: note -> next start (test_u162
  `test_stale_note_is_restored_at_the_next_start`). Console close / log-off / shutdown = dead-man's before-exit step:
  NEW `test_dead_man_exit_step_restores_once`. Dead-man fired / goggles lost, then the next round of the same session:
  NEW `test_reconnect_round_keeps_the_mode_and_the_end_restores` (360 twin: test_web360_display
  `test_lost_connection_keeps_the_mode_reconnect_switches_no_second_time`). Second Start after Stop, same process:
  NEW `test_second_start_after_stop_switches_and_restores_again`. Second Start while running: refused
  (test_gui_clean_stop `test_second_start_is_refused_and_the_first_session_is_unharmed`); second program copy: a note of
  a running copy is kept (test_web360_display `test_note_of_a_running_session_is_kept`). Windows that move: the
  Quality screen line `picture.match_note` exists, kept.
- [x] R3 Texts: `picture.match_note` "On by default since 1.6.4." in en, ru, uk, pl (+ picture.html fallback, shell.html
  inline table synced); tr had no match keys at all: added the 6 (`picture.match_line/toggle/note`,
  `py.home.match_not_saved/match_invalid/monitors_failed`). The switch line in the run log now says how to keep the
  mode (Quality screen or `--no-match-display`). `--help` of the launcher. `docs/FAQ.md` answer. First-run notice:
  `notices.py` does not mention it (nothing to change).
  FOR THE LEAD, `docs/STATUS.md` line at release: "**On by default since 1.6.4:** "Switch to 1920x1080 while
  streaming" for Goggles 3 when the PC screen is larger than 1920x1080 or not 16:9; a choice saved as off in 1.6.2 or
  1.6.3 stays off; `--no-match-display` keeps the mode on the command line." README line 99 (1.6.2 "New, off by
  default") is release text: lead's.
- [x] R4 `tests/test_u164_match_default.py` 21 tests; NEG against 65b9576 (4 source files): NEG OK, 10 failed on the
  old code (all R1 tests); the 11 that pass on old code are R2 coverage of existing paths and unchanged behaviour
  (explicit flag, Integra, saved ON). Expected values flipped (never set = True): `tests/test_gui_i18n.py` (2),
  `tests/test_gui_u161_quality.py` (1), `tests/test_gui_u162_res.py`.
  Checks run: 22 affected test files `-k "not page"` 429 passed after the shell.html sync; ruff clean.
  NOT run: the headless-Edge page tests (lead's browser regression; page JS unchanged, one fallback text line), the
  full suite, G1-G3, live.
- [x] R5 (supersedes R1's "a 1920x1080 monitor does NOT get the native chain"): `match_display_switch` with `auto` on a
  monitor at 1920x1080 (any refresh) takes the bare flag's path: a `DisplayHold`, `apply('match')` -> 'same', no
  switch, no note, log "display: the monitor X already runs 1920x1080 at N Hz; the mode stays.",
  `match_display_ok` True -> `_MATCH_RUN` -> `native_chain_on()`. Smaller 16:9 or unread: unchanged (log now says
  "smaller than 1920x1080, 16:9"). Saved OFF / `--no-match-display` / 360 modes / Integra untouched. Texts: sender
  and launcher `--help`, `docs/FAQ.md` one sentence, comments. Tests (`test_u164_match_default.py`, now 26): auto =
  bare on 1080 at 60/30/144 Hz, NVENC probe + `native_fits` on 1080 vs not on 1600x900, the two command lines.
  NEG against 8861fb8 (eyepiece_pc.py): NEG OK, 6 failed (the chain-docs test passes on old code by design).
  Checks: 30 test files matching match/help `-k "not page"` 596 passed, 2 skipped; ruff clean.
  WHAT DIFFERS for G8 on a 1920x1080 monitor, NVIDIA (h264_nvenc on the screen's own card): ladder line "ok (no
  resize: the 1920x1080 screen goes to the encoder as it is)"; `-filter_complex
  ddagrab=output_idx=N:framerate=F:draw_mouse=1,<stamp>null[v]` (D3D11 texture straight to NVENC; ffmpeg verbose
  "Using input frames context (format d3d11) with h264_nvenc") instead of the 1.6.3 copy chain
  `...,<stamp>hwdownload,format=bgra,scale=1920:1080:force_original_aspect_ratio=decrease:flags=bicubic,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=nv12[v]`.
  Everything from `-map` on (encoder options, output) is identical. Intel QSV / AMD / libx264 chains: no change
  (`GPU_NATIVE` is NVENC only). Lead's STATUS line: add "a PC screen already at 1920x1080 sends its picture to an
  NVIDIA encoder without resizing by default".
- [x] R6 (review 32 HOLD, B1): on a monitor already at 1920x1080 the 'same' hold never becomes active, so every next
  round of the same session (goggles lost, dead-man round) lost R5's no-resize chain. `match_display_switch` reuse
  branch now sets `match_display_ok` = `hold.active` or the held monitor reads 1920x1080 now
  (`hold.backend.current(hold.name)`, unread -> False). Test `test_reconnect_rounds_on_a_1080_monitor_keep_the_no_resize_chain`
  (FHD monitor, 3 rounds: lost, dead-man, last): [True, True, True], `u.calls == []`, no note. NEG against 20d6281
  (eyepiece_pc.py): NEG OK, 1 failed. FAQ N1: "It is shown, and switches the mode, only when ... larger or not 16:9";
  the 1080 sentence now says the option is not shown there and an off choice saved earlier keeps the earlier way.
  Checks: test_u164_match_default + 3 test_u162* + test_web360_display + test_gui_clean_stop `-k "not page"` 90
  passed; the 5 test files that read FAQ.md 71 passed; ruff on the 2 changed .py clean. Not run: full suite, page
  tests, live.
  Known, not changed (review 32 notes):
  N2. The console (`--cli`) never reads the window's settings, so a window-saved OFF does not apply there (as 1.6.2).
  N3. Saved ON = bare flag: it also switches a smaller 16:9 monitor that lists a 1080 mode (only after a monitor change).
- Lead notes: (1) launcher live runs and `latprobe --target goggles` on this PC (3840x2160 at 30 Hz) now switch the
  monitor to 1920x1080 at 60 Hz by default; add `--no-match-display` to compare with 1.6.3 conditions. (2) The restore
  line of a match hold still starts with "web360:" (1.6.2 text in `DisplayHold.restore`, unchanged). (3) Merge watch:
  `tests/test_gui_i18n.py`, `tests/test_gui_u161_quality.py`, `gui/ui/shell.html` (generated inline table).

## Cost notes
- u164-res worker 1: most turns went to locating the 1.6.2 pieces across launcher, sender, display, GUI and tests
  (about 10 reads); an agent-map row for `--match-display` (files + test names) would have cut that to 3.
  `scripts/sync_shell_i18n.py` needs Python 3.13 (venv313), not the 3.11 venv named in the prompt: one lost turn.
- u164-res worker 2 (R5): ~12 turns; most went to tracing how `_MATCH_RUN` reaches the NVENC command line
  (native_chain_on -> gpu_probe_encoders -> probe_gpu_path -> encoder_command); Status naming those 4 functions
  would have saved 2 reads.
- u164-res worker 3 (R6): ~9 turns; one lost turn on paths (sources live under `eyepiece-pc/`, tests at the repo
  root): naming full repo-relative paths in the review and the prompt would have saved it.
