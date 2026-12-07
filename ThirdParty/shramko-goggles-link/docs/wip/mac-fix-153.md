# Lane mac-fix-153: Mac findings of #153 (Zeyphers, 1.6.0 arm64, M1 Max, macOS 15.7.3, Goggles 3 01.00.1400)

Base a027f4d (main 1.6.4 + the macOS package build). No Mac here: code, unit tests and the tester's report only.

## Status

- [x] **1. GogglesLost traceback at the end of a Mac run.** Cause: `mac/goggles_link_mac.py` `main()` caught only
  `KeyboardInterrupt` around `deadman.run_stream`; `eyepiece_pc._run` raises `GogglesLost` on reason `lost`, so the
  `finally` gave the goggles back (`deploy.stop_receiver`, the tester's "normal view" lines) and then the exception
  left `entry.main` ("Failed to execute script 'entry'"). Windows: `shramko_goggles_link.stream_rounds` catches it and
  prints "The connection to the goggles ended (%s)." (with `--once`: returns, exit 0; else reconnects).
  Fix: `main()` catches `eyepiece_pc.GogglesLost`, prints `LOST_TEXT` (the Windows line + "For the picture again:
  connect the goggles, switch them on and start this program again."), exit 0, `finally` stops once after the line.
  The reason: `GogglesLost` got an optional `cause` (keyword); `session()` keeps `result['lost_cause']` (the socket
  error alone, before the ffmpeg stderr tail is appended); `_run` passes it; the Mac line prints `lost_cause(e)`
  ("connection closed" when the socket just ended). The exception message is unchanged, so the Windows line is
  byte-for-byte as before. Test `tests/test_mac_goggles_lost.py` (5); NEG OK (4 of 5 fail on a027f4d).
  Not done (scope): `PictureStopped` / `StreamError` still leave the Mac `main()` as a traceback (Windows: `Fatal`,
  exit 1 with a line). Next lane: same catch, `raise SystemExit(str(e))`.
- [ ] **2. Autotune never stepped back up on Mac (100 -> 50 at the start).** NOT FIXED; findings so far:
  - The tester ran 1.6.0 (f924a55). The step-down "in the first second" is the start-up drop judged as low windows:
    1.6.0 had no warm-up. u164-smooth S1 (e2a60f2, in 1.6.4, both platforms) holds the fps rule until the picture
    is confirmed and 15 s after `session_start`, so the start-up drop no longer steps 1.6.4 down. Not yet a test of
    this on the Mac plan in the session itself (the policy-level tests in `tests/test_u164_smooth.py` use QSV).
  - `autotune.py` is identical in v1.4.0 and v1.6.0 (the beta that stepped up): the policy did not change.
  - The Mac plan (`autotune.plan` with `platform: macos`: `candidates()` = [], plan 100 fps 30 Mbit, pipelines [],
    policy encoder None, temps {} on a Mac because `_nvml_dll` finds no nvml) steps 100 -> 50 on two low windows and
    back to 100 after 60 s of windows >= 47.5 fps: checked with a scratch simulation (fake clock, `StepPolicy`),
    not a committed test. So the policy is not the blocker; idr factor stayed 1.0 (the end step 22.5 = 30 x 0.75).
  - Left: a session-level cause. `up()` needs 20 windows in a row with `send_fps` >= 0.95 x 50 and not `paused`.
    Candidates not yet checked: one window per minute under 47.5 on avfoundation at `-framerate 50` (the bundled
    ffmpeg of the package vs Homebrew in the beta), the idle pause (`--idle-minutes` default 10), the `fps` that a
    new `_stream_one` starts with after a session restart (`normalize_fps(args.fps)` = 100 while `args.plan` is at
    level 1). Next step: drive `session()` with a fake clock on the Mac plan, or ask the tester for the stats lines
    of the minute after the step (`send x fps`, `paused`).
- [x] **3. First two starts after plugging in: "the goggles did not answer on USB".** Written down only.
  In 1.6.0 the Mac launcher printed `Model: %s, firmware: %s` unconditionally and called `g.enable()` at once;
  `Goggles.enable()` (`orchestrator/goggles_usb.py`) raises `RuntimeError('the goggles did not answer on USB
  (<iface summary>)')` when no zv902 link answers the handshake; nothing caught it, so the person got a traceback
  with that line and no instruction. 1.6.4 (3a1fd76, #62, not in 1.6.0) waits instead: `reach_service_mode` asks
  a silent pair (detect without `handshake_ok`) again every 2 s, says at 25 s "switch them on ... switch them off
  and on again", ends at 180 s with "Switch them on (or off and on again) and try again." That tells the person
  what to do (the tester's power cycle). Still open in 1.6.4: when `detect()` sees a partial answer
  (`handshake_ok` True) and then `enable()` raises that RuntimeError, it is uncaught -> traceback, no instruction.
  Suggested (not coded): catch `RuntimeError` from `g.enable()` in `reach_service_mode` and treat it as silent
  (ask again), so the same hint and end apply.

Checks run (venv313): `tests/test_mac_*.py` + `test_launcher_picture_stopped`, `test_shown_guard`,
`test_capture_fallback`, `test_step_policy`, `test_u164_smooth`, `test_step_down`: 134 passed. ruff on the changed
files: all checks passed.

Testers must confirm on a real Mac: unplug or switch off the goggles while streaming -> the line "The connection to
the goggles ended (...)" with a socket reason (not the AVFoundation warning), the stop lines, no traceback, `echo $?`
= 0; a 1.6.4+ run shows no 100 -> 50 step in the first seconds; after any later step, whether it steps back up
within ~90 s of clean windows (send the stats lines either way).

## Cost notes

- 2026-12-07 worker 1: most turns went to item 2 (reading the sender, autotune and the v1.4.0/v1.6.0 diffs to find
  a Mac-only blocker that the code does not show). Cheaper: the tester's raw run log (stats lines after the step)
  would have named the window that broke the 60 s stable run in one read.
