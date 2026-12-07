# Lane `gui-ended-fix` (lead 26, 04.12): after Stop Home never showed the result sentence

Task: `C:/dev/ggl-wt/review-26/gui-ended-fix.md`. Branch `gui-ended-fix` from `origin/train-gui` `34af1f2` (BASE).
No push, no merge, no tags; tests only (no launcher, no window, no goggles).

## Status
- [x] Cause: `gui/stream.py:311` (`Session._stop`) emitted `'idle'` after a clean Stop; `home.DeviceWatch` treats
  `idle` as idle-like and replaced it with `ready` within 2 s. Live timeline `progress-A-s1.json`: stopping 33.7 s ->
  ready 39.0 s (`ended` never emitted). The self-ended path (`_ended`) already emitted `ended`.
- [x] Failing test `tests/test_gui_ended_result.py` (fake core + DeviceWatch every 10 ms): on BASE `['idle', 'ready']`
  after the stop.
- [x] Fix: clean Stop emits `ended` (STOPPED_TEXT); `tests/test_gui_u4_steps.py` asserted the old `idle` (updated).
  home.html already shows the `ended` card with "Start again" (U2/U3); no UI change.
- [x] `pytest tests/test_gui_*.py -q`: 396 passed. ruff on touched files: clean. NEG vs 34af1f2 (gui/stream.py):
  `NEG OK` (2 failed, 1 passed: the `error` case already worked on BASE).
- 39 s verdict: the 39 s is time since the Start mark, not time in `stopping`. `stopping` lasted 5.3 s (33.7 ->
  39.0): request 0.1 s, receiver 1.8 s, "Returning the goggles to their own state" 3.4 s = the launcher's own stop
  (log order: dead-man request sent, bridge stopped, dji_glasses again, watchdog + SELinux reads enforcing). The
  window waited for the real stop. The run log lines carry no timestamps; the times come from the progress JSON.
- [x] Lead 26 follow-up, "stop timed out -> busy forever": after a stop that gave up (`STOP_LATE_TEXT`, thread
  still alive) `_ended` never cleared `Session._thread`. Now `_ended` treats a set `_stop_evt` (clean_stop returned)
  as not stopping: clears `_thread` and emits `session_end` + `status` (`ended` / `error` with its text) like the
  self-ended branch. `clean_stop`'s finally sets the event under the session lock and also clears when the worker's
  `_end` is in (closes the gap between its alive check and `evt.set()`). Thread ending inside `_stop` before
  `evt.set()`: unchanged (one `error`, cleared by the stop; guard test passes on BASE too). Tests: 3 more in
  `tests/test_gui_ended_result.py` (join_s 0.2). `pytest tests/test_gui_*.py -q`: 399 passed; ruff clean;
  NEG vs 34af1f2 (`-k "gave_up or inside_the_stop"`): `NEG OK` (2 failed, 1 passed = the race guard).
- Not verified: the live window (G8 A re-run on real goggles) — tests only by task rule.

## Cost notes
- Cheap lane (~14 replies): the task file named the evidence and the entry points; the one wasted turn was a test
  sink written as `.push()` instead of a callable (reading `host.Bus.emit` first would have saved it).
- Follow-up (5 replies): cheap because the fake core and status-sink helpers were already in the new test file.
