# u161-freeze: picture "freeze" after an autotune step-down with the idle dim on

Lane of train 161. Base 512441f (head of PR #159). Evidence: `C:/dev/ggl-wt/review-29/pr159/g8-159.md` (D1),
`U:/Temp/goggles-video/pr159/g8/S3r/`, `S3m/`, `S4s/` (timeline.txt, console.txt, run-*.log, probe/sends.csv).

## Status

- [x] A1 cause found (below)
- [x] A2 test that reproduces the symptom without goggles and fails on 512441f: `tests/test_dim_after_step_down.py`
  (fake encoder `tests/fake_ffmpeg_screen.py`). On 512441f: step 100 -> 50 fps in the same connection, dim,
  dim frame sent, no restart line, then the screen change resumes the picture (the IDR of the changed screen
  reaches the receiver: the sender is not frozen); it fails on `late-dropped` 23 -> 158 between two
  `paused idle` stats lines, and the unit test fails with TypeError (no `held`).
- [x] B1 fix in the sender: `FreshQueue.wait_for_key(now, held=True)` from the paused tick; pictures a pause
  holds back (up to the first keyframe after it) count in `FreshQueue.held` / `stats['pause_held']`, not in
  `dropped` (`late-dropped`). Stats line format unchanged. New test 2 passed; NEG OK against 512441f
  (eyepiece-pc/eyepiece_pc.py swapped: 2 failed).
- [x] B2 ruff: All checks passed. The 85 test files that import eyepiece_pc/health in one run: 944 passed,
  13 failed, 3 skipped; all 13 in test_web360_adv20a/adv20b/adv21b/fix21_browser_exit/int21. Those 5 files
  alone: 41 passed with the fix and 41 passed on 512441f; with the new test and test_step_down first: 46
  passed. So the 13 are cross-file interference of that big combined run, not this change (base run of the
  same 85 files: see next line).
  Base run, the same 85 files with eyepiece_pc.py of 512441f: 942 passed, 15 failed = the same 13 web360
  tests + the 2 new tests.

### Not verified

- Live run on Goggles 3 (the lead's): with the fix, `late-dropped` stays flat during a dim and the resume after
  a real screen change. The sender's resume after a step-down + dim is shown only with the fake encoder.
- That the owner's screen really stayed below the change level for the 2 minutes of S3r (no camera or
  screen capture of the monitor in S3r/S3m); inferred from the dim holding while thumbnails stayed fresh.
- The console glue fix (launcher) is proposed, not made.

### Cause (A1)

D1 is not a frozen sender. It is the idle dim (`--idle-minutes`) holding the picture back on a screen that did
not change, and the stats line reporting the held-back pictures as late drops.

1. The run log of S3r and S3m says `paused idle` on the stats lines after the step-down
   (`grep -o "paused [A-Za-z]*" run-*.log`), and the goggles' `rx` falls to 0.8-1.0 fps = the dim frame once a
   second (`eyepiece_pc.py` session loop, `if heat or idled:` branch). shown grows ~1 per second in the timeline.
2. `late-dropped` climbing ~30 a second is the pause, not lateness: every paused tick calls
   `fq.wait_for_key(...)` (eyepiece_pc.py:2175), and `FreshQueue.pick` (eyepiece_pc.py:1278-1279) then counts
   every non-key picture as `self.dropped`, which the stats line prints as `late-dropped` (eyepiece_pc.py:2281,
   2325). 0.0 Mbit/s: the dim frame is not counted in `stats['bytes']`. No restart line: by design, a pause
   resets the keyframe wait (`need_restart`).
3. The dim ends only when a keyframe thumbnail differs from the anchor by >= 10 in a 64x36 cell
   (`health.IdleWatch`). Thumbnails kept coming (a stale thumbnail stream would end the dim after 5 s,
   `THUMB_FRESH_S`), so the screen did not change enough. The live tool never moved the cursor: its dim
   detector read the console, where the dim line is glued onto the `\r` status line
   (`console.txt` bytes: `measuring clock (9/2The picture has not changed for 6 s, dimming it`), so it logged
   "no dim line within 70 s" (summary.txt) and never made the screen change. S3m, S4, S4s and S3s show
   `The picture changed, resuming it.` whenever something did change.
4. The step-down is not the trigger: both are 6 s clocks. The dim fires 6 s after the last picture change
   (the console's READY text, ~T0+1.6 s); autotune steps after 2 low 3 s windows (capture-limited ~30 fps <
   95 % of 100 or 50). S3m's second step and second dim both come ~6 s after the resume at 67 s.

### Proposed, outside this lane's scope (launcher console)

`shramko_goggles_link.py` `say()` prints over an active `console_status()` line without ending it, so any
event line printed during streaming (the dim, the resume, `Idle dim off`) is glued to the stats text.
Fix: `console_status` sets a flag; `say` writes `'\r' + ' ' * 118 + '\r'` (or `'\n'`) first when it is set.
The live tool should also match `dimming it` / `resuming it` anywhere in a line.

## Cost notes

- 2026-12-05 u161 worker: most turns went to waiting for the 85-file test runs (5 min each, twice) and to
  proving the "freeze" was the dim; cheaper: a lane-sized test list in agent-map (tests per area) instead of
  every file importing eyepiece_pc, and a live tool that greps `paused idle` in the run log.
