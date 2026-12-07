# Lane `gui-a2-fix` (lead 26, 05.12): findings of the live G8 A2 on the 1.6.0 window

Task: `C:/dev/ggl-wt/review-26/gui-a2-fix.md`. Branch `gui-a2-fix` from `origin/train-gui` `11e8eda` (BASE).
No push, no merge; tests only (no launcher, no window, no goggles, no adb).

## Status
- [x] FA2-2a (device safety). Cause: every exit ended the process after a BOUNDED stop. `Session.clean_stop` joins
  the session thread for at most `JOIN_S` (`gui/stream.py` `_stop`, `th.join(self._join_s)`) and then returns
  STOP_LATE with the thread still inside its step; `gui/host.py` `Program._close_after_stop` / `on_signal` /
  `on_exception` / `at_exit` then went on to `quit()` -> `main()` returns -> `_stop_bundled_adb()` -> process exit,
  killing the daemon session thread mid-step (a step that takes the stop's Ctrl+C only when its adb call returns,
  e.g. `[1/6] SELinux permissive...`). A second `clean_stop` (at_exit) saw the stop event set and returned at once.
  Also a start that arrived after the exit's stop found no session was accepted and then killed by the exit.
  Fix: `Session.close_for_exit()` (run_session -> `fail('closing')` from here, under the session lock) and
  `Session.wait_ended()` (no upper bound; emits `stopping` + `EXIT_WAIT_TEXT` while it waits);
  `Program._exit_stop(reason)` = close_for_exit + clean stop + wait_ended, used by the window close, the fallback's
  tab close / no page (on_gone -> on_closing), signals, the window-loop exception and atexit.
  Test `tests/test_gui_exit_waits.py` (StuckCore blocks inside a start step, 5 exits x {deploy step, before checks}
  + start-after-exit + a quick-stop control): 12 passed; NEG vs 11e8eda (`gui/stream.py gui/host.py`): `NEG OK`
  (11 failed, 1 passed = the control).
- [x] FA2-2b (who started the second session). Origin NOT proven from the evidence. Read: the page JS calls a start
  only from click handlers through `ggl.act` (home.html 183/194-196, sim.html 102, goggles.html 232/234,
  video360.html 174/217); no timer, retry or programmatic `.click()`; `ggl.act` never retries; the DeviceWatch never
  starts; `run_session` is reached only from the API. The driver (`g8a2/tools/g8.py` session(), 15 s ended loop)
  only reads the page then. The fallback's `UiServer` (`gui/host.py` do_POST/call, BASE 396-420 / 314-322) ran
  every POST that reached it with no check that it was a new call of the page: any replay or re-send of
  `api/home/start` (e.g. of the `busy` urllib POST or of a page fetch) started a session. Fix: the shim sends a
  per-page per-call `id` and, for a start (`START_METHODS`: home.start/uninstall/restore_usb, goggles.watch_web360/
  play360/start_bridge/n3_report), the page's one-use click token; the server never delivers an id twice (cached
  answer) and runs a start only with the current token, then rotates it (`fail('stale', STALE_START_TEXT)` + the
  current token otherwise, so a second tab's next click works). The window (pywebview) has no HTTP API (api=None).
  Test `tests/test_gui_start_once.py`: 5 passed; NEG vs 11e8eda (`gui/host.py`): `NEG OK` (5 failed).
  NOTE for the lead's G8 driver: step 3b's scripted POST `api/home/start` (no token) now answers `stale`, not `busy`.
- [x] FA2-1 (second copy lives > 5 min). Cause: `gui/__init__.py` BASE:55 `launch()` -> `message(ALREADY_RUNNING)`
  -> BASE:82 `MessageBoxW` (modal, no timeout): with no console (windowed build) the copy waits for an OK nobody
  clicks; the launcher's 10 s sleep (~2293) is only for a console. Fix: `message(..., timeout_s)`; the second copy
  uses `SECOND_COPY_BOX_S = 10` via `MessageBoxTimeoutW` (no export: the box on a daemon thread, return after the
  timeout); a start error's box still waits for OK. `tests/test_gui_launch_message.py` fake takes `**kw`.
  Test `tests/test_gui_second_copy_box.py` (incl. `host.main` with rc 3 builds nothing): 4 passed; NEG vs 11e8eda
  (`gui/__init__.py`): `NEG OK` (2 failed, 2 passed = the start-error and starts-nothing controls).
- [x] FA2-3 (options line in the run log). Cause: no code wrote one; the console has none either (grep of the
  launcher and of 21 run logs: no options line), only the report (`report_build(argv=...)`) records them. Fix:
  `gui/stream.py` `WindowHooks.instance_guard` (right after main()'s start_log and the tap) logs
  `window session: <kind>; options: <list2cmdline(options)>` via log_only. Test `tests/test_gui_options_line.py`:
  2 passed; NEG vs 11e8eda (`gui/stream.py`): `NEG OK` (2 failed).
- [x] Gate: `pytest tests/test_gui_*.py tests/test_update_notice*.py -q`: 539 passed; ruff on gui/ + the 5 touched
  tests: clean. No launcher test touched (the launcher file is unchanged).
- Not verified: the live window / fallback on real goggles (task rule: tests only); real `MessageBoxTimeoutW` box
  (tests use a fake user32, no box opened); the real origin of the 02:09:46 start (not reproducible from the
  evidence; the guard makes a replay start nothing either way).

## Cost notes
- ~40 replies: most went to reading for FA2-2b's origin (driver g8.py, evidence logs, every page start site) that
  stayed unproven; a task line saying "the driver's code is at g8a2/tools/g8.py session(), 3b POSTs without a page
  token" and "the console has no options line" would have saved ~8 reads.
