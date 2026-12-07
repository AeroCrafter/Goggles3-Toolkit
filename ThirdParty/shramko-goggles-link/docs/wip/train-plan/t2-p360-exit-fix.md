# t2-p360-exit-fix: quiet stop of the 360 player's reader threads

Defect (live check of 1.4.0, `live/play360/console.txt`, `live/play360-keys/console.txt`): after Esc and right
after an `autotune step-down ... restarting the encoder in the same connection`, `vr360-decode` printed
`ValueError: I/O operation on closed file` (decode.py `_run` -> `_read_full`).

Cause: `VideoDecoder.stop()` sets the stop event, kills ffmpeg and closes its stdout while the reader thread is
blocked in `readinto` (or about to call it); the read raises on the closed pipe and nothing catches it. The
in-session encoder restart goes through the same path (`stop_pipeline` -> `stop_player` -> `player.stop()` ->
`decoder.stop()`; the new player starts from `player.media_time()` taken before the stop, so the position is
continuous; no change in `eyepiece_pc.py` needed). `AudioPlayer` has the same shape (`stop()` closes the source
pipe under `source.read`).

## Status

- [x] decode.py: `_run` catches ValueError/OSError of the read; returns quietly only when its stop event is set,
      re-raises otherwise (a real failure is reported as before). Fresh stop event per run (`start`), passed to
      the thread, so a reader that outlived `stop()`'s join still sees "stopping" after a restart.
- [x] audio_win.py: the same for `AudioPlayer._run` / `start`.
- [x] tests/test_vr360_stop_quiet.py: 6 tests (stop quiet, broken pipe reported, seek restart quiet, encoder
      restart path quiet and continuous, audio stop quiet, audio broken pipe reported). NEG OK against train-2
      (4 failed, 2 passed on the old code). vr360 tests + test_play360_args: 86 passed. ruff clean.
- Not changed (listed only): `_drain_stderr` (stderr is not closed by stop, reads EOF after kill); render thread
  writes to the encoder stdin which `stop_pipeline` kills only after `player.stop()` joined the render thread;
  key thread reads the console, nothing closes it.

## Cost notes

- Most turns: reading the restart path in eyepiece_pc.py after the mid-task note; a pointer to
  `stop_pipeline`/`stop_player` in the brief would have saved two turns.
