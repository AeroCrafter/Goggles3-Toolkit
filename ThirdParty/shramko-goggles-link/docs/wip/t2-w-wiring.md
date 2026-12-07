# Lane t2-w-wiring: the sender calls the autotune of t2-b and the probe of t2-c

Branch `t2-w-wiring` in worktree `C:/dev/ggl-wt/t2-w`, cut from `train-2` `4f1cadc`.
Requests: `C:/dev/ggl-wt/review-t2/wave-bb-cb-result.md` (numbers 1-9 below are its numbers).
Lane files: `eyepiece-pc/eyepiece_pc.py`, `eyepiece-pc/selftest.py`, their tests, this file.
W3 alone touches `shramko_goggles_link.py` and `packaging/ShramkoGogglesLink-Setup.spec`.
t2-b / t2-c modules (`autotune.py`, `gpu_probe.py`, `settings.py`, `latency.py`, `tools/latprobe/`) are not
edited here; a missing API is written below under "Requests to other files".

No live run in this lane: no adb, no USB, no launcher start, no connection to 127.0.0.1:42420.
The sender runs only as `eyepiece-pc/selftest.py --source test` (fake receiver).

## Status

- [x] W0 plan (this file)
- [x] W1 requests 1-4 and G2 (tests `tests/test_sender_wiring.py`, NEG OK against `4f1cadc`: 13 of 14 fail
      on the old code, the 14th is a guard that adapter 0 gets no device args). G2 command rc 0, 8 PASS,
      0 FAIL (sender chose 50); `--fps 100` variant rc 0, 9 PASS. Full `pytest -q tests` at `b769335`: 906 passed,
      1 skipped, 387 s (log `C:/dev/ggl-wt/review-t2/t2-w-W1-pytest.log`); `ruff check .` all passed.
- [x] W2 requests 5-7 (tests `tests/test_sender_wiring_w2.py`, 12; NEG OK against `1a55a65`: 11 of 12 fail
      on the old code, the 12th is the guard "no step-up above the user's --fps"). Touched tests (W2 file,
      step_down, encoder_command, sender_wiring, latprobe_pipeline_args, sender_options, sender_stall,
      run_goggles_wait, latprobe_analyze): 97 passed. `ruff check .` all passed. G2 libx264 rc 0, 8 PASS 0 FAIL;
      G2 h264_nvenc rc 0, 8 PASS 0 FAIL (plan preset `fps`, so the default p1 ull ran); ffmpeg of this PC
      opened `encoder_command` (source test, 30 frames, null out) with nvenc `p4`/vbv 2, nvenc `p1 ull`/vbv 1 and
      qsv `low_delay_brc`/vbv 1: rc 0 each. Full suite started in the background at the W2 commit, log
      `C:/dev/ggl-wt/review-t2/t2-w-W2-pytest.log` (the lead reads its tail; not awaited by the W2 worker).
  Full W2 suite (log `t2-w-W2-pytest.log`): 917 passed, 1 skipped, 473.65 s.
- [x] W3 requests 8-9 and `vr360.player` in hiddenimports; full suite (log `t2-w-W3-pytest.log`): 927 passed,
      1 skipped, 467.50 s. Merged as `0990e90`; lead gates on `0990e90` (`t2w-gates-r1.log`): 7 run, 0 failed
      (G4 938 passed, 1 skipped).
- [x] Fix round 1 (review + adversary HOLD on `0990e90`), commit `1cabe55`: M1, probe dir/N, m1-m4 below.
      Tests `tests/test_t2w_fix1.py` (14) + the m1 flush test in `test_sender_wiring_w2.py`. NEG against
      `0990e90` (launcher + sender): 9 failed, 5 passed (the 5 are guards: known monitor goes on, no monitor
      list leaves it to the sender, no --fps keeps the plan, no --display/--monitor = primary, --monitor wins
      over --display). m1 flush test NEG against `1a55a65`: fails with `AssertionError: []` (the flush).
      Touched tests (fix1, sender_wiring w1/w2, sender_options, step_down, launcher_latprobe,
      launcher_passes_tuning, encoder_command, latprobe_pipeline_args, sender_stall): 116 passed.
      G2 libx264: rc 0, 8 PASS, 0 FAIL (`t2-w-fix1-g2.log`). `ruff check .` all passed. Full suite started
      in the background at `1cabe55`, log `C:/dev/ggl-wt/review-t2/t2-w-fix1-pytest.log`: 953 passed, 1 skipped, 417.92 s, rc 0.
- [x] Fix round 2 (review + adversary HOLD on `be5ea81`, report `review-t2/t2w-r2.md`), commit `1052f47`:
      M1 class, m1, m2 below. Tests `tests/test_t2w_fix2.py` (12). NEG against `be5ea81` (launcher): 9 failed,
      4 passed (cases the old code already met: `--monitor=NAME` unknown, `--monitor` without value, known
      `--monitor=1`, and the fix1 unwritable-dir test). That fix1 test (m2) NEG against `0990e90`: fails
      because the old code went on (`isinstance(None, str)`), no AttributeError. Touched tests (fix1, fix2,
      sender_wiring w1/w2, launcher_latprobe, launcher_passes_tuning, step_down, sender_options,
      device_profiles, launcher_131, idle_dim, buttons_flag): 157 passed. `ruff check .` all passed.
      Adversary `test_adv_r2.py`: 3 passed, 1 failed by design: `test_write_check_file_is_removed_even_when_
      the_check_fails` asserts a refusal when `os.remove` is denied; the stage rule is "log it, do not stop
      the session" (tested in fix2). Full suite started in the background at `1052f47`, log
      `C:/dev/ggl-wt/review-t2/t2-w-fix2-pytest.log`: 965 passed, 1 skipped, 470.36 s, rc 0.

- [x] Review: round 1 HOLD (reviewer and device-safety adversary, one major each, the same one), fix r1; round 2
  HOLD (one major: a repeated `--monitor` passed the launcher check), fix r2; round 3 SHIP at c5d25ce, no blocker
  or major (reports `C:/dev/ggl-wt/review-t2/t2w-r1-review.md`, `t2w-r1-adversary.md`, `t2w-r2.md`, `t2w-r3.md`).
  Full pytest on c5d25ce: 965 passed, 1 skipped. Not verified live.

## Fix round 2 decisions

- M1 class: `stream_options` passes on only exact names (`STREAM_PREFIXES` is now an exact list, plus
  `--latprobe-dir`; `stream_name()`), so argparse abbreviations (`--mon=`, `--latprobe-d=`, `--monitorx=`)
  are "unknown option" in `check_argv`. Every stream value key given twice = "`KEY` is given twice: nothing
  was started"; an empty or blank value = "`KEY` needs a value" (`--k=` and `--k ''`; this changed the
  wording for an empty `--latprobe-dir=` in `test_launcher_latprobe`). `sender_args()` runs the sender's own
  `eyepiece_pc.parse_args` on the same options right after `latprobe_options`, before the guard, adb and the
  goggles: a value the sender refuses (`--fps=33`, `--encoder=bogus`) = its argparse line + "nothing was
  started", exit 2. `monitor_option` checks `args.monitor` of that parse.
- Same gap at other keys, closed by the same rules: `--latprobe-dir=GOOD --latprobe-d=BAD` checked GOOD while
  the sender took BAD; `--fps`/`--encoder` values were first parsed after `find_adb`/`Adb`.
- m1: probe file `.ggl_write_check-<pid>-<hex>` created with `O_EXCL` (a user's file is never touched); a
  failed removal = one `log_only` line, the run goes on. Not `tempfile.mkstemp`: on Windows it retries an
  access-denied create up to `os.TMP_MAX` = 2**31-1 times while `os.access` says writable (ACL deny); a
  scratch probe hung > 60 s with it, 0.008 s with the own name.
- m2: the fix1 unwritable-dir test denies `open`/`os.open` inside the probe folder instead of `sl.WRITE_CHECK`.

## Fix round 1 decisions

- M1: `shramko_goggles_link.monitor_option(argv, options)` runs in `main()` right after `latprobe_options`,
  before the report path, the instance guard, adb, USB and the goggles. Same check as the sender:
  `autotune.analyse()` + `autotune.resolve_monitor` behind the same guard (`analysis['monitors']` present).
  Unknown = autotune's message with the list, then "Unknown --monitor ...: nothing was started", exit 2.
  Decision: when the monitor list cannot be read (autotune missing, analyse raises, empty list) the launcher
  does NOT stop the session; the sender keeps the decision (its old lookup or its own exit 2). Skipped for
  modes without a picture session (`LATPROBE_NOT_WITH`: report flags, selfcheck, restore-usb, ...).
- Probe dir: `run_dir_unwritable()` in `latprobe_options` makes and removes `.ggl_write_check`, and opens the
  run files that already exist for append (Excel holding frames.csv fails here). `--latprobe` max 600 s
  (`LATPROBE_MAX_S`).
- m2: `RunDirWriter.update_meta(fps=)` rewrites meta.json on change; `_stream_one` records the fps before
  each session and after it (a step inside the session). run_goggles reads meta after the child exits, so
  it sees the last fps. One fps per run only (a mid-run step is not split per segment).
- m3: `apply_plan(..., user_fps)` replaces a dataclass plan's fps with `normalize_fps(user_fps)` while its
  `policy` is still None, so `StepPolicy` starts from the fps that runs. Fake plans are left as they are.
- m4: sender `--display` default None -> `args.display_given`; given without `--monitor` = that ddagrab
  index as before autotune (no device args), and `plan_display` keeps it over the plan's `Pipeline.monitor`.

## Known limitations (not fixed, lead's decision)

- Foreign files named sends.csv/pongs.csv/frames.csv/sent.h264/meta.json in `--latprobe-dir` are overwritten.
- A full disk during a probe shows as "The connection to the goggles ended (No space left on device)".
- `run_goggles` reaches the PyInstaller build through `latprobe.py`'s function import (unreachable from the exe).

## Items

| # | Stage | What | Entry point | Ready when (test) |
|---|---|---|---|---|
| 1 | W1 | `--monitor` resolves through `autotune.resolve_monitor` (labels, `DISPLAY2`); unknown name = monitor list + exit 2; no `--monitor` = primary monitor | `eyepiece_pc.resolve_monitor`, `_run` | `tests/test_sender_wiring.py`: unknown name raises `SystemExit(2)` with the list, nothing started; no `--monitor` gives the primary's output_idx, not 0 |
| 2 | W1 | captured index = `ddagrab_target(m)['output_idx']`; `device_args` before the `-filter_complex` ddagrab graph | `resolve_monitor`, `encoder_command`, `plan_display` | monitor on adapter 1: command has `-init_hw_device d3d11va=dda:1 -filter_hw_device dda` before `-filter_complex` and `output_idx=0` |
| 3 | W1 | `--list-monitors` prints `autotune.monitor_lines`, needs no `autotune.plan`; `explain(...)` messages printed | `tuning_report` | autotune without `plan`: `--list-monitors` rc 0 with the lines; `--tuning-json` carries explain messages |
| 4 | W1 | `autotune.plan(..., ffmpeg=<resolved ffmpeg>)`; `fps=None` without `--fps`; an explicit `--fps` wins over the plan | `load_plan`, `apply_plan` | plan sees the sender's ffmpeg path; `--fps 100` keeps 100 when the plan says 50 |
| G2 | W1 | self-test checks the STREAM fps against the fps the sender chose and reported; an explicit `--fps` is checked equal | `selftest.py main/checks`, `_stream_one` (`total['fps']`) | gate command rc 0 on this laptop (plan picks 50); `checks()` unit test: header != reported fails, explicit fps mismatch fails |
| 5 | W2 | apply `plan.encoder_preset[encoder]` (nvenc p4 / p1 ull, qsv low_delay_brc) and `plan.vbv_frames` | `encoder_command`, `_encoder_args`, `session.command` | command for nvenc under latency preset has `-preset p1 -tune ull`; vbv size = vbv_frames x mbit / fps |
| 6 | W2 | when `plan.step_down` returns None, `plan.step_up(stats)` in the same `PLAN_CHECK_S` tick, log "autotune step-up" | `session` loop near `ask_step_down` | fake plan whose step_up returns 100 fps: session restarts at 100 and logs "autotune step-up" |
| 7 | W2 | `meta.json` has `pid` and `session_id` (env `GGL_LATPROBE_SESSION`); `frames.csv` flushed after the first row; optional `sent.h264` | `RunDirWriter` | run dir test: meta keys present; frames.csv readable before close |
| 8 | W3 | launcher accepts `--latprobe N --latprobe-dir DIR` as a normal session, ends N s after picture, passes `GGL_LATPROBE_SESSION` | `shramko_goggles_link.py` (check stage 8 of t2-b first) | parse test + fake-adb session test, never a real start |
| 9 | W3 | spec `hiddenimports` += autotune, gpu_probe, settings, capture_base, capture_win, latency, ... and `vr360.player` | `packaging/ShramkoGogglesLink-Setup.spec` | spec text test; `--selfcheck` of the build is the lead's G7 |

## Requests to other files

(none yet)

## Notes for the next stage

W1 (done):
- `resolve_monitor` returns `DdaOutput` (an `int` subclass carrying `device_args`) when autotune resolved
  the monitor; `encoder_command` reads `display.device_args` and puts them right before `-filter_complex`
  in all three ddagrab branches. The int travels through probes, `BetterCapture` and `capture_win`
  unchanged; `plan_display` keeps a DdaOutput. With `--source test` autotune is not asked for a monitor.
- Unknown `--monitor` = autotune's message with the list, then `SystemExit(2)` from inside `run` (its
  `finally` still calls `on_stop`). No monitor list (other OS, DXGI failed): the old lookup stays.
- `_run` calls `autotune.analyse()` once (`_analysis`) for both the monitor and `load_plan(..., ffmpeg=,
  analysis=)`; `load_plan` passes `ffmpeg=` only when it has one (old fakes without `**kw` were updated
  in `test_sender_options.py` and `test_step_down.py`).
- `apply_plan(args, plan, fps, user_fps=0)`: the start passes `user_fps=args.fps` (an explicit `--fps`
  wins over the plan); the in-session step-down passes none, so a step-down still lowers fps.
- `_stream_one` writes `total['fps']` (fps of the last EP_STREAM); `selftest.checks()` compares the
  received header with it, and with `--fps` also with `normalize_fps(--fps)`. `selftest --fps` default is 0.
- `--list-monitors` prints `autotune.monitor_lines` then `autotune.explain(analysis, {}, selected)` with
  `selected` from `autotune.candidates` (no probe); `--tuning-json` passes `ffmpeg=` too.
- Not verified (no hardware here): that `-init_hw_device d3d11va=dda:1 -filter_hw_device dda` before the
  zero-copy and owner-scale graphs opens on a real two-adapter PC (only the command text is tested).
- For W2: the session loop's `ask_step_down` is at the `apply_plan(args, new_plan, fps)` call; step-up
  goes next to it (request 6). `encoder_command` has no preset/vbv inputs yet (request 5).

W2 (done):
- Request 5: `encoder_command(..., encoder_preset='', vbv_frames=0)` -> `_encoder_args(preset=, vbv_frames=)`.
  nvenc 'PRESET [TUNE]' (no tune keeps ull; 'p4' = `-preset p4 -tune ull`), qsv words (low_delay_brc was
  already always on; another word = qsv `-preset`), '' = old defaults. bufsize = vbv_frames x bitrate // fps
  (0 = 2 frames, the old value), floor 200 000. `-b:v` is now an int (plan mbit is a float). The session's
  `command(fps)` reads the CURRENT `args.plan` via `plan_encoder_numbers(plan, encoder)`, so a step keeps them.
- Request 6: `ask_step_up(plan, stats, log, user_fps)` in the same PLAN_CHECK_S tick when `ask_step_down`
  returned None and there was no IDR over-cap; same restart-in-connection path as the step-down, log
  "autotune step-up: A fps X Mbit/s -> B fps Y Mbit/s ...", counter `stats['step_ups']`. `_run` stores
  `args.user_fps` (explicit `--fps`, 0 = none): a step-up to a higher fps than that is dropped.
- Request 7: `RunDirWriter` meta.json gets `pid` = os.getpid() and `session_id` = env
  `GGL_LATPROBE_SESSION` (const `LATPROBE_SESSION_ENV`; absent -> null) unless the caller's meta already
  has them; frames.csv flushed after every row; `sent.h264` = the Annex-B AUs as sent (`sent(..., au=)`),
  buffered, complete after `close()` (run_goggles reads it after the child exits).
- For W3: the launcher must leave `GGL_LATPROBE_SESSION` in the env of the process that runs the sender
  (pid in meta.json is the process that calls `RunDirWriter`, i.e. the one holding the socket: if the
  launcher runs the sender in-process that is the launcher's pid, which run_goggles accepts as its child).
- Not verified: `-preset p4` and qsv on a real session with goggles (ffmpeg opened them on test source
  only); step-up against the real `StepPolicy` (60 s stable) in a live session.

## Cost notes

- W0+W1 (one worker, about 35 replies): most turns went to reading the sender's monitor/probe plumbing
  to find how device args reach every ffmpeg command, and to old test fakes (`plan(analysis, opts)`
  without `**kw`) breaking on the new `ffmpeg=` argument; the full suite takes 6.5 min (watchdog_sh tests
  are the slow tail), so wait for it with one background run, not polling. A map entry in
  docs/agent-map.md for "display index -> encoder_command" would have saved three reads.

- W2 (one worker, about 17 replies): most turns went to locating the session loop, RunDirWriter and the
  probe's expectations (run_goggles meta/frames checks); requests 5-7 share eyepiece_pc.py hunks, so they
  went into one commit instead of three. Reusing the test_step_down harness (import FakePlan/Receiver)
  saved writing a fake receiver.

- Fix r1 (one worker, about 30 replies): most turns went to waiting for the lead's gates to free the
  worktree (one wait loop backgrounded itself) and to finding test harnesses; the reports' ready tests and
  the rig of test_launcher_passes_tuning made the fixes cheap. One combined code commit: the six items share
  hunks in two files. Cheaper: start the fix stage after the gates, and a map line for test rigs.

- Fix r2 (one worker, about 25 replies): most turns went to a hanging test run (tempfile.mkstemp spins on
  Windows access-denied) found only by bisecting with `timeout`; always run new tests with `timeout 100` and
  `-v` to a log. Waiting for the fix1 suite cost one loop.
