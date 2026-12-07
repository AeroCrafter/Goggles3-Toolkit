# T3 web360 stage 4: `--web360` wired into the sender, the launcher and the spec

Worker file of lane `t3-a-web360`, stage 4 only (branch `t3-a-web360-s4`, cut from the lane at `6415a1f`). Plan,
lead decisions and the "Stage 4 contract": `docs/wip/train-plan/t3-a-web360.md`. Nothing new goes to the goggles.

## Status
- [x] 1. Sender `eyepiece-pc/eyepiece_pc.py` (every block starts with `# web360:`): options `--web360[=deovr|youtube|URL]`
  (bare = deovr), `--web360-fov` (default 70, limits 20-120 = `web360.session.VIEW_LIMITS`), `--web360-hook=on|off`
  (off -> `Web360Session(direct=False)`: the constructor already takes it, no request to stage 3 needed). Refusals in
  `parse_args` via `web360_check` (wrong start, `--play360` with it, view out of range, no Chrome/Edge); the launcher's
  `sender_args` turns them into "...: nothing was started" before any goggles step. `--web360` sets `headtrack`.
  Life: `web360_prepare` (start of `run()`) wraps `on_picture` (first confirmed picture opens the browser once; every
  later picture hands over the newest `stats` for the pose) and `on_stats` (closed window -> one line, close on a side
  thread, the stream goes on). `run()` closes the browser after the goggles' `on_stop` on every end except
  `GogglesLost` (the launcher reconnects with the same args); the sender's `main()` and the launcher's `finally` close it
  then; an `atexit` belt closes any session left. Monitor rectangle from autotune's analysis in `_run`
  (`web360_monitor_rect`). No line inside the streaming loop (`session`, `_stream_one`) was changed.
  Tests `tests/test_web360_wiring.py`: 21 passed; NEG vs 6415a1f: NEG OK (21 errors on the old sender). Existing
  `test_play360_args`, `test_sender_wiring`, `test_sender_wiring_w2`, `test_sender_options`, `test_start_notice`: 70 passed.
- [x] 2. Launcher `shramko_goggles_link.py` (marked `# web360:`): `WEB360_FLAGS` added to `FLAGS` (bare flag),
  `STREAM_VALUE_FLAGS`/`VALUE_FLAGS` (`--web360-fov 80`, `--web360-hook off`) and `STREAM_PREFIXES`; `stream_options`
  turns the bare `--web360` into `--web360=deovr` (counted once); four help lines in `usage()`; `main()`'s `finally`
  calls `eyepiece_pc.web360_stop(args)` after `stop_once()` (goggles first). Refusals come from the sender's
  `parse_args` through `sender_args` (as `--fov360`), before the instance guard, adb, USB or the goggles.
  Tests `tests/test_web360_launcher_args.py`: 13 passed (with the extended spec test). Existing launcher tests
  (`test_launcher_passes_tuning`, `test_launcher_131`, `test_launcher_latprobe`, `test_play360_args`,
  `test_start_notice`, `test_buttons_flag`, `test_t2w_fix1`, `test_t2w_fix2`): 129 passed.
  NEG vs 6415a1f (launcher + sender + spec swapped): 13 failed, 3 passed (the 3 old spec tests): NEG OK.
- [x] 3. Spec `packaging/ShramkoGogglesLink-Setup.spec`: one marked line, the six `web360.*` names.
- [x] 4. `tests/test_spec_hiddenimports.py::test_web360_is_always_listed` (the import walk sees the package only, as
  for vr360); spec tests 4 passed. `ruff check` on all changed files: clean.

## Not verified
- DPI scaling of the monitor rectangle (DXGI units); `--display N` without `--monitor` takes adapter 0's output N.
- Nothing run with a real browser or goggles (RULE 2): not confirmed on goggles.

## Cost notes
- Stage 4: ~25 turns; most went to reading where streaming "runs" (`on_picture`), the per-session `stats` and the
  launcher's reconnect loop calling `run()` again. Cheaper: the Stage 4 contract naming `on_picture`/`on_stats` as
  the hook points and that `run()` is called once per reconnect round with the same args.
