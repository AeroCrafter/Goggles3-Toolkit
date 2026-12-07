# Train GUI, lane A — window host, Home, Start/Stop, clean stop

Branch from `train-gui` (contract commit). Contracts: `gui/jsapi.py` (frozen: `Session`, `HomeApi`, `Desktop`,
`EVENTS`), `gui/ui/shell.html` + `gui/ui/manifest.json` (frozen), plan `review-24/gui-train-plan.md` sections 1, 3,
5 and 11. Device-safety rules: `docs/wip/train-plan/00-common.md`. Lane A touches the goggles only through the
launcher's own path; its live checks are G8 items 1-4 run by the lead.

## Entry points (v1.5.0)
- Launcher: `shramko_goggles_link.py: main()` (the `--gui` dispatch calls `gui.launch` → your `gui/host.py: main(argv)`),
  `take_instance_guard()`, `start_log()`, `stream_options()`, `sender_args()`, `monitor_option()`.
- Stream callbacks in `main()`: `on_stats`, `on_picture`, `args.on_goggles_log`, `stop_once` (`args.on_stop`),
  `args.health_probe`; `stream_rounds()`; web360 stop `eyepiece_pc.web360_stop(args)`; `park_if_deadman_stopping()`.
- Clean stop: `orchestrator/deadman.py: install()`, `Deadman.on_ctrl()`, `KeepAlive`; `deploy_goggles3.request_stop`,
  `stop_receiver`.
- Diagnostics: `shramko_goggles_link.environment_report()`; monitors: `--list-monitors` (`eyepiece_pc.tuning_report`).
- About: `notices.ABOUT`, `CONTRIBUTORS.md`. Settings folder: `feedback.base_dir()`.

## Owned files
`gui/host.py`, `gui/stream.py`, `gui/home.py`, `gui/settings.py`; `gui/ui/screens/home.html`, `picture.html`,
`diagnostics.html`, `faq.html`, `about.html`; `tests/test_gui_host.py`, `tests/test_gui_stream.py`,
`tests/test_gui_settings.py`, `tests/test_gui_clean_stop.py`. Spec / installer / launcher entries: request to the
lead in `## Status`.

## Stages (one kind of work each)
- **A0 measure** — onefile with pywebview (`requirements-gui.txt`) and a host that opens `shell.html` only; record
  MB added and cold-start ms (3 runs) in `## Status`. Done: G7 build passes, the two numbers written; lead decides
  webview vs fallback-only.
- **A1 host** — `gui/host.py`: pywebview window (`js_api=Desktop(...)`, `closing` → `Desktop.closing`), fallback
  `127.0.0.1:<random port>` + random token in the default browser when WebView2 is missing; serves `gui/ui/`.
  Done: `test_gui_host.py` (no token → 403, wrong token → 403, shell served, manifest served).
- **A2 session + S1** — `gui/stream.py: Session`: `run_session(kind, options)` runs the launcher's own path in one
  worker thread with the callbacks replaced by `ggl.emit` pushes; one session at a time (`busy`); instance guard as
  the console; `clean_stop(reason)` = deadman stop request → `stop_once()` → `web360_stop` → join; bound to Stop,
  window close, window-thread exception, SIGTERM, atexit. Done: `test_gui_clean_stop.py` — each exit path calls the
  stop request, `on_stop` exactly once, `web360_stop` for web360; a second start → `busy`, nothing started (mocked
  core, no USB).
- **A3 Home + live numbers** — `home.html` + `HomeApi.start/stop/status/stats`; one Start/Stop button; numbers
  shown, dropped, decode, latency p95, send fps, temperature, battery; four checks; preset chips. Done:
  `test_gui_stream.py` — synthetic stats in → exact `stats` / `picture` / `health` payloads; `start({...})` builds
  the same options as the console for `--preset fps --monitor 2 --goggles X`.
- **A4 Picture / Diagnostics / FAQ / About / settings** — `monitors()`, linked sliders within what the sender
  accepts, `environment()`, `open_logs()`, `about()`, `uninstall()`, `restore_usb()`, settings JSON. Done:
  `test_gui_settings.py` (round trip, unknown keys dropped, a CLI option overrides a stored value).
- **A5 default switch** (last, after G8 1-4 pass) — lead decides whether a double-click opens the window; until then
  `--gui` stays opt-in.

## Live checks (lead, G8)
1. Start → picture, Home numbers match the log; Stop → goggles stock.
2. Start, close the window → stock; start again → no stale receiver.
3. Start, `taskkill /F` → the goggles' watchdog / keep-alive stop the receiver; next start clean.
4. Second Start while running → refused, first session unharmed.
After each: SELinux Enforcing, `/vendor` ro, none of our processes.

## Status

Checklist (worker 1, 2026-12-04; stopped for the lead's first live check, as the task says):
- [x] **A0 measured** (no launcher run, device rule 2). Venv `C:/dev/ggl-wt/venv-a0` (Python 3.13.3, PyInstaller 6.22.3 =
  the 3.11 release env's version, moderngl 5.13.0, pyusb 1.2.1, Pillow 12.0.0), spec unchanged, goggles-bridge from
  `train-3/_upstream`. Onefile without pywebview **52,116,783 B**, with `pywebview==6.2.1` **56,056,742 B**: **+3,939,959 B
  (+3.76 MiB)**. Both builds rc 0 (logs `U:/Temp/goggles-video/gui-a/a0/build-base.log`, `build-gui.log`). Cold start of a
  probe onefile (not the launcher: pywebview + `gui/ui` + ffmpeg + adb, 51.2 MB, opens `shell.html`, closes on `loaded`),
  launch to window `loaded`: **4.74 s, 2.74 s, 2.77 s** (Python up after 1.61 / 1.26 / 1.43 s = extraction; `import webview`
  +0.04 s). NOT measured: the launcher exe itself with `--gui` (rule 2: only the lead, in a live run); G7 gate not run here.
- [x] **A1 host** `gui/host.py`: pywebview window when pywebview + WebView2 are there (`_is_chromium`), else (or
  `SHRAMKO_GUI_HOST=browser`) the default browser on `http://127.0.0.1:<random port>/<token>/`. One local server for both;
  127.0.0.1 only, 403 without / with a wrong token or a foreign Host header; fallback = API shim (POST `/api/<ns>/<m>`, only
  contract names, no `closing`) + long-poll events + `pagehide` beacon / 60 s no-poll = the window close.
- [x] **A2 session + S1** `gui/stream.py`: `Session` (one session, `busy`, refusal before the guard = `refused` with the
  launcher's text) + `LauncherCore` (launcher `main()` in one thread; for the run it swaps `take_instance_guard` (reuse the
  window's guard, taken in `host.main` before any window), `stream_rounds` (keep args/adb/deploy, chain the console
  callbacks + pushes) and `park_if_deadman_stopping` (after Stop: no new round, no adb query); all restored after).
  `clean_stop`: begin_stop -> dead-man `request_stop` (only while ours runs, bounded 2.7 s) -> KeyboardInterrupt into the
  session thread (= console Ctrl+C; never once main()'s finally may have begun: phase lock + flush) -> join 25 s -> belt
  `stop_once` (no-op after main() returned) + `web360_stop`. Exits bound: Stop, window `closing` (window stays open with
  "Stopping...", closes after the stop), exception from the window loop, SIGTERM/SIGBREAK/SIGHUP, atexit.
- [~] **A3** Home: one Start/Stop, state, live numbers (shown, dropped, latency p95, send fps, decode) from on_stats /
  on_picture, preset chips. Left: temperature / battery (`health` event: where `read_health` values land in the stats
  dict is not traced; tiles fill only if `stats['health']` has `temp_c` / `battery_pct`), the four checks, `pose` event.
- [ ] **A4** monitors / settings / Picture, Diagnostics, FAQ, About screens (`environment()`, `about()`, `open_logs()` done
  in `home.py`; `monitors`, `get_settings`, `set_settings` answer `not_ready`).
- Tests (venv313): `test_gui_clean_stop.py` + `test_gui_host.py` + `test_gui_stream.py` + `test_gui_contract.py`:
  **59 passed** x3 runs (8.8-8.9 s); ruff clean. NEG on origin/train-gui: `NEG OK` (collection fails, the modules absent).

Stage-1 requests to the lead, and the lead's decisions (lead 24, 04.12; also `review-24/gui-train-plan.md` section 11
item 5):
1. Launcher hook -> **a real entry `main(argv, hooks)` with an explicit hook object replaces the swap of three launcher
   functions; ownership of this hook in `shramko_goggles_link.py` goes to lane A** (minimal diff, console unchanged with
   no args and with `--cli`).
2. Console vs window -> **ONE exe, windowed (`console=False`) once the GUI is the default; `--cli` must AllocConsole so
   the console's Ctrl+C / close handler (deadman path) works exactly as today.** This stage keeps the default = console
   (the switch happens at train merge); the AllocConsole path is implemented and tested behind `--cli` with fakes.
3. Spec -> **only a marked `# --- lane A: gui modules ---` hiddenimports block** for gui.host, gui.stream, gui.home
   (lane B adds its own marked block later; nothing else in the spec is touched).
4. Lanes B / C -> **screens are constructed as `(session, emit)`**; exposed in the Session/emit API, see below.

Stage 2 (worker 2, 2026-12-04):
- [x] **D1 hook.** `shramko_goggles_link.py`: `class Hooks` (the console's own three steps: `instance_guard(argv)`,
  `stream(argv, adb, args, deploy, eyepiece_pc)`, `park()`), `main(argv=None, hooks=None)` (argv None = the command
  line, as `run()` calls it), `stream_rounds(..., hooks=None)` (its three park points call `hooks.park` when given).
  With hooks None every call is the one before. `gui/stream.py`: `WindowHooks` (checks passed + reuse of the window's
  guard; keeps args/adb/deploy, chains the pushes, phase lock + flush; park after Stop = KeyboardInterrupt);
  `LauncherCore.run` = `sl.main(options, WindowHooks(...))`: no launcher function and no `sys.argv` is swapped.
- [x] **D2 `--cli`.** `cli_console()` right after the `--bind-winusb` line, before `check_argv`, `start_log` and
  `deadman.install`: `GetConsoleWindow()` != 0 -> `'had'` (the console build, a terminal: nothing done, so today's
  build is unchanged); else `AllocConsole()`, `SetConsoleCtrlHandler(NULL, FALSE)` (Ctrl+C not ignored), then only
  the std streams that are None get `CONIN$` / `CONOUT$` (utf-8, line-buffered); a redirected stream stays; a failure
  = `'failed'` and the run goes on. Spec stays `console=True` (default switch at train merge, lead).
- [x] **D3 spec.** Marked block `# --- lane A: gui modules ---` / `# --- end lane A ---` after the contract's
  `['gui', 'gui.jsapi']` line; nothing else in the spec changed.
- [x] **D4 `(session, emit)`.** `host.lane_handler` calls `cls(session, bus.emit)` positionally; any failure there =
  the contract class (`not_ready`), the window still opens. `Session.emit(name, payload)` is now public.
- Tests (venv313, fakes only): new `tests/test_gui_launcher_hook.py` (the REAL `main()` through `LauncherCore` +
  `WindowHooks` with every goggles/USB/adb step faked: options reach `main` as argv, window guard reused, no launcher
  function or `sys.argv` changed during the run, deadman install < deploy < dead-man request < `stop_receiver` once <
  `web360_stop`; `stream_rounds` park points go to the hooks; console `Hooks` = the console steps; `--cli`
  AllocConsole / had / failed / redirected stream with `ctypes.windll` mocked; no flag and `--preset fps` = console
  start without `cli_console`, `--cli` = `cli_console` before `start_log`; explicit argv wins over `sys.argv`; spec
  block; `(session, emit)`); `test_gui_clean_stop.py` fake launcher moved to `main(argv, hooks)`.
  GUI + contract + spec files: **76 passed** (10.0 s). Launcher regression files touching `main`/`stream_rounds`
  (buttons_flag, deploy_callers_keepalive, feedback_offer, launcher_131, launcher_picture_stopped,
  launcher_tmp_refused, launcher_tmp_refused_rounds, watchdog_retry, web360_fixd6c_launcher_gates, ctrl_c_console):
  **87 passed**. ruff clean. **NEG on 1bad910: `NEG OK`** (14 failed + 4 errors of 19; the one pass is the stage-1
  refusal test, behaviour unchanged). Full gates.py not run (lead).
- Not verified: AllocConsole for real (ctypes mocked; no windowed build made), Ctrl+C / CTRL_CLOSE in an allocated
  console; the real launcher against goggles; SIGTERM/SIGBREAK while the WinForms loop holds the main thread.
- Findings for the lead (read from code, not run): (a) every Start in one window process calls `start_log()` again: a
  new `run-*.log`, and `sys.stdout` becomes `Tee(Tee(...))`, so the earlier run's log keeps receiving later sessions'
  printed lines (and `console_status` lines through `LOG['console']`); `start_log` is lead-owned. (b)
  `feedback.collect(argv=sys.argv[1:])` now records the window process's argv (`--gui ...`), not the session options
  (lane C).

Stage 3 (worker 3, 2026-12-04; lead's live check 24 `review-24/gui-a-live-report.md` + plan section 12):
- [x] **K1** (every window session cut ~90 s in). `deadman.install(..., owner=None)` / `KeepAlive(owner=)`:
  `progress()` counts only calls from `ka.owner or main_thread()`. The console's `install()` call is unchanged (no
  owner = the main thread); `main()` with hooks passes `owner=threading.current_thread()` = the window's session
  thread. A hung or ended session thread feeds nothing; other threads (the GUI loop, helpers) never count.
- [x] **K2** fallback page: `host.inject_shim` puts the shim at the first real `<script>` / `</head>` found by
  `html.parser` (comments skipped; shell.html untouched), the shim also dispatches `pywebviewready`. Closing the tab
  = beacon -> `gone` -> `on_closing` (S1) -> quit, as before but now reachable; new: a page that never polls within
  `FIRST_POLL_S` 120 s (browser never opened / tab closed while loading) ends the program the same way.
- [x] **K3** `WindowSink.close()` (queued events get `DRAIN_S` 1 s, then nothing goes to the window), called by
  `Program.quit()` before `destroy()`; `GoneWindowFilter` on the `pywebview` logger drops only records whose
  exception is the disposed WebView2.
- [x] **S12.1 pose**: `LauncherCore._pose_pump` (thread from the first `on_picture`, every 0.2 s, only a new
  `pose_seq`) emits `pose` = `{yaw, pitch, roll, age_ms}` (`stream.pose_payload`); ends with the stream.
- [x] **S12.2 N3**: `Hooks.ask(prompt)` (console: `input`), `main()` with hooks calls
  `n3_report_mode(ask=hooks.ask, offer=False)`; `WindowHooks.ask` answers `'y'` only for the `n3_report` session
  (consent given in the window before `GogglesApi.n3_report(risk_ack)`), `''` otherwise; logged. G8 may include
  the N3 button.
- [x] **S12.3** `SHRAMKO_GOGGLES` popped before and after every window session (`LauncherCore.run`).
- [x] **S12.4** Home: three key buttons (`data-nav` video360 / goggles / report, the shell navigates); Start sends
  `goggles: (await goggles.devices()).selected`. Minor UI of the report: the pill follows `home.status()` at load
  (emitted as `status`), "Stopped" no longer twice (message line only on a problem), numbers reset on `session_end`.
- [x] **S12.5** one log per session: `LauncherCore._close_log` puts `sys.stdout/stderr` back as before the
  session and closes its log after `_after`; `LOG['path']` stays (the last session's log for lane C).
- [x] **S12.6** `report_build(trigger, log_path, exit_class='', argv=None)`: None = `sys.argv[1:]` (console);
  `Session.last_options` now in lane A (same two lines as lane C's branch). **Request to lane C**: drop the
  `sys.argv` swap + lock in `gui/report.py`, call `sl.report_build(..., argv=self._options())`.
- Tests (venv313): new `tests/test_gui_stage3.py` **17 passed**; with all `tests/test_gui_*.py` + deadman (3 files),
  n3_report, feedback_r20, end_state_commands_read_only, buttons_flag, deploy_callers_keepalive,
  launcher_picture_stopped, ctrl_c_console, watchdog_retry: **286 passed** (32 s). ruff clean; `node --check` of
  home.html's script and the shim: 0. **NEG on bd261bc: `NEG OK`** (15 failed, 2 passed = the two "console
  unchanged" tests); K1 test alone on bd261bc fails on `all(ticks)` (keep-alive lapsed > 45 s).
- Not verified: anything live (no goggles run, rule 2); the real WebView2 close race (K3 filter tested with a fake
  record); the fallback page in a real browser (shim parsed + `node --check`, not executed).
- Note: during this stage `gui/ui/screens/home.html` was reverted on disk once by something outside this worker
  (edits re-applied); if another process works in `C:/dev/ggl-wt/gui-a`, it should not.

Stage 3a (worker 3a, lead 25 task `review-25/gui-a-stage3a.md`, 2026-12-04). Worker 3 (lead 24's stage 3) ran in this
same worktree at the same time and committed 918d84d / 72148f2 while 3a started; 3a builds on them, redoes nothing.
The "revert" worker 3 saw was 3a: it found home.html modified (stage 3b's file since lead 25) and parked it as
`review-25/gui-a-stage3a-home-html-predecessor.patch`; worker 3 re-applied and committed it (see the request below).
- [x] **1. K1** (code of 918d84d). Extra test `tests/test_gui_keepalive_owner.py` (5): session-thread progress keeps
  `KeepAlive.tick()` true for 100 s > `PROGRESS_S` (fake clock); a side thread's progress lapses after 40 s; the
  main thread does not count for a window owner; console owner None = main thread as before; the REAL `main()`
  through `LauncherCore` installs with `owner` = the `ggl-session` thread that runs it; the console `main()` calls
  `install(adb, active=, log=log_only)` with exactly those keys from the main thread. **NEG on bd261bc
  (deadman.py + launcher): `NEG OK`**, 4 failed / 1 passed (the console-unchanged test, by design).
- [x] **2. K2.** Shim placement = 918d84d (`inject_shim`, html.parser). New: serving the shell sets
  `UiServer.loaded`; the 60 s no-poll close now arms from the last poll OR the page load (918d84d armed only after a
  first poll, plus `FIRST_POLL_S` 120 s from server start for a page never loaded: kept). Test
  `tests/test_gui_k2_fallback.py` (3): the served page parsed as a browser does, `window.pywebview = {api:...}` in a
  real script outside every comment, before the shell's own script, on this run's token path; a loaded page that
  never polls ends with `no event poll` (heartbeat 0.3 s); no page yet = not armed, a polling page stays.
  **NEG on bd261bc (gui/host.py): `NEG OK`**, 2 failed / 1 passed (the "polling page stays" control).
- [x] **3. K3** = 918d84d (`WindowSink.close()` from `Program.quit()`, `GoneWindowFilter`); item 6 adds the window's
  own `closed` event -> `close(0)` (a window destroyed some other way also stops the pushes).
- [x] **4. Section 12 items 1-6** = 918d84d (pose pump, `Hooks.ask` / `WindowHooks.ask`, `SHRAMKO_GOGGLES` popped per
  session, one log per session, `report_build(argv=)`); `home.start({'goggles': ...})` was accepted since stage 1
  (`test_gui_stream.py`). Nothing redone.
- [x] **5. U4 data + device check.** `stream.Events.status(step_id)` emits `status` with the old keys (`text` = the
  state's own sentence, unchanged) plus `step`, `step_id`, `step_n`, `steps_total`, `since`; a repeated step sends
  nothing, a start step never follows a stop step; `starting` is emitted before the session thread starts (it
  could arrive after `waiting` before). Sources: hooks (instance guard = looking, `stream()` = service, on_picture =
  confirmed, S1 request / receiver) and the launcher's own lines through `stream.LineTap` on the session's run log
  (`LOG['fh']` and the Tee's `fh`, set in `instance_guard` right after `start_log`; closed with the log):
  `stream.LINE_STEPS`. No log file = hook steps only. `home.DeviceWatch` (thread `ggl-devices`, started in
  `host.main`, stopped in `quit`): `winpnp.list_goggles()` only (read-only SetupAPI, as `reach_service_mode`), every
  2 s, never while a session runs or after an `ended` / `error` result; emits via `Session.emit_idle` (under the
  session lock: never after a Start's `starting`). `home.status()` adds the step keys, `device` and `now`.
  Tests `tests/test_gui_u4_steps.py` (7), incl. the REAL `main()` with milestone lines: steps in order
  starting..confirmed, request, receiver, selinux, then idle; log bytes unchanged; streams and `LOG['fh']` restored.
- [x] **Lead 25 message (after 3b landed: 6f2feac a28a6f4 4158966).** (1) `gui/ui/screens/home.html` back to
  bd261bc in gui-a (the merge takes 3b's); worker 3's home.html test cut to the API side
  (`test_s12_4_home_start_takes_the_chosen_device`). (2) The logo `shramko-goggles-link.png` is served next to the
  shell under the token. (3) Names matched to 3b's shell: `step`, `step_n`, `steps_total`, `since`, plus `now`
  (= since in the event; `home.status()` gives the current clock) and `hint` per step; `device` = the model name
  (`device_profiles` from the bus name, e.g. "DJI Goggles 3"); state `nogoggles` / `ready` sent directly. No
  `usual_s`: no step time was measured, the shell's default 20 s applies.
- [x] **6. U1 icon.** `host.icon_file()` (bundle `sys._MEIPASS` first, then the source tree, both
  `packaging/icon/`); `run_window`: `webview.start(icon=...)` (pywebview 6.2.1 WinForms sets `Form.Icon` from it,
  read in `webview/platforms/winforms.py`), from source also `SetCurrentProcessExplicitAppUserModelID` so the
  taskbar button is not python.exe's group (not in the built exe: its shortcuts keep grouping with it); the window's
  `closed` event closes the sink (K3). Http host (window and fallback): `<token>/favicon.ico`, `/favicon.ico` at the
  root (local Host only), `<token>/shramko-goggles-link.png`. Spec: new marked block `# --- lane A: gui datas ---`
  right after `Analysis(...)` (`a.datas +=` both files at `packaging/icon/`), nothing else in the spec changed.
  Tests `tests/test_gui_u1_icon.py` (5), **NEG on bd261bc (gui/host.py): `NEG OK`** (5 failed).
- Checks run (venv313): all `tests/test_gui_*.py` + deadman (3 files) + keepalive_progress + deploy_callers_keepalive
  + spec_hiddenimports + bridge_bundle: **220 passed** (28 s); ruff on gui/, tests/test_gui_*, launcher, deadman:
  clean. Full gates.py not run (lead). No launcher, window, adb or USB was started.
- Not verified (no live run, rule 2; no window started): the real title-bar / taskbar icon (from source and the
  built exe); the WebView2 `closed` handler signature on a real window; `winpnp.list_goggles` every 2 s on a real
  PC (cost and result); the milestone lines on a real run (the tap was tested with the real `main()` and fakes).
- **Live steps for G8 (lead)**, in addition to "Re-check after stage 3" 5-8 below:
  K1. Window session of 5 min: Start, picture, no click for 5 min, Stop. Watchdog log
  (`/data/local/tmp/natartos_watchdog.log`) ends this session with `the PC asked to stop`, NOT `no keep-alive`;
  the run log has stats lines through the 5 min. Same with a window close instead of Stop.
  U4. Grab Home while starting: the step words change looking -> service mode -> installing -> starting the picture
  -> picture, the seconds count, step n of 5; on Stop: asking -> stopping the receiver -> returning (3 steps).
  U3. Before Start: goggles unplugged = `nogoggles` line within ~2 s; plugged (stock mode) = `ready` with "DJI
  Goggles 3"; while a session runs the device check reads nothing (no `ggl-devices` effect on the stream).
  U1. Title bar and taskbar show our icon from source (`python ... --gui`) and from the pywebview build; fallback tab
  shows the favicon.

Stage 3b (UI, worker 3b-1, 2026-12-04; worktree `gui-a-ui`, branch `gui-a-ui` from bd261bc; owner's rules U1-U4,
plan §13; no Python edited, no launcher, no window, no adb, no USB):
- [x] **U2** icon sprite `gui/ui/icons.svg` (own stroke drawing, 24 px grid, currentColor, nothing external); names
  and usage below in "For lanes B and C".
- [x] **U1** sidebar logo `shramko-goggles-link.png` (relative to the shell; a build without it shows the old mark, no
  broken image) + `<link rel="icon">` (fallback page). **U3** `body[data-state]` from `status` (one source: the pill,
  Home and every screen read the shell's `state` event); nav = Home, Goggles, 360 video, Report a problem + More
  (Picture, Diagnostics, FAQ, About); Home = one block per state. **U4** `ggl.act` / `ggl.progress` in the shell.
  The fragment loader parses with DOMParser (no HTML string assignment left in `gui/ui`).
- [x] Texts (English, short, no unmeasured numbers); minimal lane-A screens `picture.html` (preset for the next
  Start, `ggl.prefs.preset`), `diagnostics.html` (environment, Copy, Open log folder), `faq.html`, `about.html`.
  Decision: the mock-up's three key buttons on Home (§12 item 4) are dropped: U3 (owner, later) says ready = device
  + one Start, and the nav already shows Goggles, 360 video, Report a problem with icons. Preset chips moved from
  Home to Picture (U3: nothing but Start on Home).
- [x] Tests (venv313, static, no browser, no window): new `tests/test_gui_ui_rules.py` (sprite names + 24 px +
  currentColor; every `<use>` names a symbol; every nav item / button / summary / tile of lane A has an icon and a
  label; logo + favicon; CSS rule per state; nav 4 + More = manifest `nav`; every Home block `data-when` with known
  states; Home's buttons per state exactly; number tiles only in `picture`, 3 key tiles outside Details; no
  external URL; no HTML string injection; loader; `ggl.act` / `ggl.progress` contract). NEG on bd261bc: `NEG OK`
  (25 failed, 5 passed of the first 30; the loader test added after it reads the new loader). `tests/test_gui_*.py`: **103 passed** (9.5 s, 31 of them new); ruff clean. JS syntax of
  every `<script>` checked with `node --check` (v20.10.0).
- Not verified: nothing was rendered (venv313 has no headless browser; playwright is not installed there), so the
  look, `<use href="icons.svg#...">` from the external sprite in WebView2 / the default browser, the DOMParser
  loader and `ggl.act` timing are read, not seen. The logo shows the old mark until the host serves the png.
- Requests (lead / stage 3a): (1) host serves `packaging/icon/shramko-goggles-link.png` as
  `<ui>/shramko-goggles-link.png` under the token (source and frozen); the shell and About ask for exactly that
  name. (2) `status` for the device check: `state` `nogoggles` / `ready` (or `idle` + `devices: []` / `[...]`),
  `device` = the model text shown on Home; session steps `step`, `step_n`, `steps_total`, `since`; optional
  `now` (same clock as `since`, so the seconds go on after a reload), `usual_s` and `hint` per step. (3) The gui-a
  worktree has an uncommitted 3a edit of `gui/ui/screens/home.html` (key buttons, goggles choice, numbers cleared):
  3b's file supersedes it (it keeps the `goggles.devices().selected` choice and clears numbers) - take 3b's at merge.
  (4) B and C: add their screen files to `LANE_A`-style lists in `test_gui_ui_rules.py` in their stage 2.

### For lanes B and C
- Icons (U2): `<svg class="i" aria-hidden="true"><use href="icons.svg#NAME"/></svg>` next to a short word; an
  icon-only control gets `title` + `aria-label`. `class="i lg"` = 22 px. NAMEs: home, goggles, video360, report, more,
  chevron, play, stop, cancel, check, warn, error, info, usb, monitor, latency, fps, dropped, temp, battery, logs,
  help, external, settings, refresh, pulse, copy, auto. A missing name fails `tests/test_gui_ui_rules.py`.
- State (U3): `document.body.dataset.state` is one of `checking` (before the first status), `nogoggles`, `ready`,
  `starting`, `waiting`, `picture`, `stopping`, `ended`, `error` (status `idle` = `ready`, or `nogoggles` when the
  status says `devices: []`). Put `data-when="ready ended"` (space-separated) on any block: the shell's CSS hides it
  in every other state, no JS. Read the state as `ggl.state`; `ggl.on('state', fn, true)` gets `{state, status}`
  (true = replay the last one at once). `ggl.on(name, fn, true)` replays any event; `ggl.last(name)`. Local event
  `screen` (id) fires when a screen is shown (load data then, not at start). `ggl.prefs.preset` = Picture's choice.
- Progress (U4): `ggl.act(button, () => api.ns.method(...), {progress: el, text: 'Building the report'})` returns
  the call's promise; the button is pressed and disabled in the same click, after 0.5 s it shows a spinner and `el`
  (optional, any empty `<div hidden>`) shows the spinner, `text` and the seconds; all reset when it settles
  (`keep: true` leaves the button disabled). Lower level: `ggl.progress(el).show({text, step_n, steps_total, since,
  now, usual_s, hint})` / `.hide()`; after `usual_s` (default 20 s) a calm hint shows. `<div data-progress="status">`
  inside a `data-when="starting waiting stopping"` block is filled by the shell from the `status` event.
- Constructor: `class GogglesApi` / `class ReportApi` in `gui/goggles.py` / `gui/report.py`:
  `__init__(self, session, emit)`, called positionally by `gui/host.py: lane_handler`. If the module is missing or
  the constructor raises, the contract class from `gui/jsapi.py` is used (answers `not_ready`).
- `session` = `gui.stream.Session`: `busy()`; `run_session(kind, options)` (kind in `jsapi.SESSION_KINDS`; options =
  launcher options without `--gui` / `--cli`; returns `ok(kind=)` once the launcher's own checks passed, or
  `fail('busy' | 'refused' | 'unknown_kind', text)`; runs the launcher's `main(options, hooks)` in one thread);
  `clean_stop(reason)` (S1, idempotent, `ok(clean=, text=)`); `emit(name, payload)`.
- `emit(name, payload)` = `host.Bus.emit`: pushes a `jsapi.EVENTS` event to the window (pywebview or the fallback's
  long poll), keeps the last payload per event, never raises. The session itself emits `status`, `stats`, `picture`,
  `goggles_log`, `session_end`.
- One session per process: a second `run_session` while one runs or stops returns `busy` and starts nothing; lanes do
  not stop the goggles themselves, they call `session.clean_stop(reason)`.
- Stage 3: `session.last_options` = the latest session's options; `sl.report_build(trigger, log, exit_class,
  argv=...)` records them (no `sys.argv` swap); the session also emits `pose`; an `n3_report` session answers the
  launcher's consent question with yes (lane B keeps refusing it without `risk_ack`).
- Stage 3a, lane C: `sl.report_build(trigger, log_path, exit_class, argv=session.last_options)`; drop the `sys.argv`
  swap and its lock (public behaviour of `report.*` unchanged).
- Stage 3a, `status` event (U4, for stage 3b and B/C screens). Session states keep `state` / `kind` / `text`; while a
  session runs every status also has `step` (plain words to show), `step_id`, `step_n`, `steps_total`, `since`
  (`time.monotonic()` of the step start; `home.status()` returns `now` on the same clock: elapsed = now - since):
  | step_id | state | n/total | step |
  |---|---|---|---|
  | starting | starting | 0/5 | Starting |
  | looking | waiting | 1/5 | Looking for the goggles |
  | service | waiting | 2/5 | Switching the goggles to service mode |
  | install | waiting | 3/5 | Installing the receiver in the goggles |
  | picture | waiting | 4/5 | Starting the picture |
  | confirmed | picture | 5/5 | Picture confirmed |
  | request | stopping | 1/3 | Asking the goggles to stop |
  | receiver | stopping | 2/3 | Stopping the receiver |
  | selinux | stopping | 3/3 | Returning the goggles to their own state |
  Each step event also has `now` (= `since`) and `hint` (a calm line for a long step); no `usual_s` (none measured).
  End states `idle` / `ended` / `error` carry no step. A lost cable goes back to `looking`. Before any session (and
  after a Stop) Home gets `{'state': 'nogoggles'|'ready', 'kind': None, 'text': ..., 'device': 'DJI Goggles 3'|None}`
  from the device check (every 2 s while idle; `ended` / `error` stay until the next Start). Two goggles = `ready`
  with `device` None and the text "choose one on the Goggles screen".

### Live-check script (lead, G8 1-4; nothing of this was run by lane A)
Setup (lead's live rules: lock, one Goggles 3 on USB, nothing else of ours running). From `C:/dev/ggl-wt/gui-a`:
`SHRAMKO_FFMPEG=C:\Users\andri\bin\ffmpeg.exe C:/dev/ggl-wt/venv313/Scripts/python.exe -X utf8 shramko_goggles_link.py --gui`
(pywebview is in venv313: the window; `SHRAMKO_GUI_HOST=browser` = the fallback host, it prints its token URL).
Log: the newest `%LOCALAPPDATA%\ShramkoGogglesLink\logs\run-*.log` (one per Start, finding a).
1. **Start, Stop.** Click Start on Home -> Starting -> Waiting for the goggles -> picture, numbers move. Log:
   `Service mode is on. Installing the receiver...`, `Receiver is running. Starting the picture...`, `picture
   confirmed: <capture> + <encoder> at <fps> fps`, stats lines; click Stop -> `window stop: dead-man stop request
   sent`, then the stop's own lines as after a console Ctrl+C (`bridge stopped`, SELinux back), no `Traceback`, no
   `receiver not stopped`. Window: "Stopped. The goggles are back to their own state." Goggles: own screen.
2. **Start, close the window.** Start -> picture -> click the window's X. The window stays with "Stopping: ..." and
   then closes; the process exits (rc 0). Log: `window stop: dead-man stop request sent`, `bridge stopped`. Start
   `--gui` again -> Start: the new log has no `an earlier receiver still runs; stopping it first`, picture comes; Stop.
3. **Start twice.** (a) While a session runs, start a second `... shramko_goggles_link.py --gui`: it exits rc 3 with
   the already-running text before any window; the first picture keeps going. (b) In-window: run with
   `SHRAMKO_GUI_HOST=browser`, Start in the page, then
   `curl -s -X POST -d "{\"args\":[{}]}" <printed URL>api/home/start` -> `"busy"` ("A session is already running. Stop
   it first."), the log shows no second `Service mode is on`, picture unharmed; then Stop.
4. After EACH check, goggles' state, read-only only (00-common rule 10), `C:\dev\_tools\platform-tools\adb.exe -s
   <serial> shell <cmd>` with: `getprop ro.product.device` (= e3t_zv902), `getprop init.svc.dji_glasses` (= running),
   `getenforce` (Enforcing, or `Permission denied` = enforcing for the root shell), `cat
   /data/local/tmp/natartos_watchdog.state`, `mount` (the `/vendor` line shows `ro`), `pidof eyepiece_bridge` (empty),
   `tail -n 50 /data/local/tmp/natartos_watchdog.log`. Same set as `orchestrator/feedback.py READ_COMMANDS` and
   `train-2/tools/run_live.py state_goggles()`. Stock = Enforcing AND `/vendor` ro AND none of our processes.

Re-check after stage 3 (lead):
5. **K1, one session of 5 minutes.** Start, picture, wait 5 min (no click), Stop. Watchdog log: no `acting: no
   keep-alive from the PC`, the session ends `the PC asked to stop`; run log: stats lines through the 5 min.
6. **K2 fallback.** `SHRAMKO_GUI_HOST=browser`: the page's own Start works (status, numbers move), Stop; then close
   the tab: within ~5 s the process exits rc 0 (stop first if a session runs). Optionally: never open the URL ->
   the process exits after 120 s.
7. **K3.** Start, close the window during the session: stdout has no `ObjectDisposedException` traceback.
8. **S12.** Home: three key buttons switch screens; choose a device in the Goggles table, Start on Home -> log
   shows that `--goggles`; a second Start in the same window -> a new `run-*.log`, the first log has no line of the
   second session; N3 button (if an N3 is there) runs without waiting on the console.

### Stage 4 (default) — worker 4d, 04.12, branch `gui-default` from dbf08e3 (task `review-25/gui-default.md`)
- [x] **Dispatch** `main()`: `window_start(argv)` (no options and `window_default()` = `sys.platform == 'win32'`, or
  `--gui` without `--cli` / `--help` / an unknown option) -> `gui.launch` first, before console, log, guard, dead-man,
  USB, adb. Everything else (dropped video, `--cli`, `--selfcheck`, `--uninstall`, `--about`, `--help`, `--bind-winusb`,
  `--gui --cli` refusal, ...) = the console path. Only with `hooks is None`: the window's own session
  (`main(options, WindowHooks)`, options may be empty) never opens a window or a console. macOS/Linux unchanged.
- [x] **Console** `cli_console()` for every console-path run, first thing after the dispatch (before `--bind-winusb`,
  any print, `deadman.install`). New `CONSOLE = {'state', 'stdout'}`; `_alloc_console()` split out. `_run_end`:
  `_console_read()` replaces `_owns_console()` in the second-copy sleep and the error "Press Enter": an allocated console
  counts only when stdout shows there (G7 `exe --selfcheck ... > log` never waits, also on rc != 0); an allocated
  console with its stdout waits for Enter at the end of every run (rc 0 too), once; not for `--bind-winusb`, not for
  the second copy (10 s close as before). Terminal / 1.5.0-style consoles unchanged.
- [x] **Spec** `console=False` (one line; the header comment "console app" on line 2 left as it was: lead's call).
- [x] **usage()** `(no options)` = the program window (on Windows), new `--cli` line = the console version (moved up),
  `--gui` = the same as no options on Windows.
- [x] Tests: new `tests/test_gui_default_start.py` (33). Existing tests changed only where the new default broke them
  (empty argv on Windows now opens the window): `window_default -> False` in `test_launcher_131.rig` (also used by
  `test_launcher_tmp_refused`, `test_n3_report`), `test_launcher_passes_tuning.rig`, `test_bridge_bundle`,
  `test_bridge_goggles2`, `test_int_pr73_order.run_main`, `test_start_notice.run_main_until_service_mode`,
  `test_gui_contract` (no-option case); `test_gui_launcher_hook`: expectations now include `cli_console` on every
  console path, the `console` fixture isolates `CONSOLE`.
  Runs (venv313), each with a throwaway plugin replacing `gui.launch` by a failure so no test could open a window:
  `-k "gui or launcher or argv or cli or spec or bundle"` 478 passed, 2 failed; every file calling the launcher's
  `main()`/`run()` 566 passed, 4 skipped, 3 failed. Of those, `test_window_missing_says_so_and_touches_nothing` is the
  plugin itself (it tests the real `gui.launch`; passes without it); `test_int_pr73_order` and 2 `test_start_notice`
  were fixed as above, then without the plugin: pr73 + contract + default_start + launcher_hook 83 passed,
  start_notice + contract 28 passed. ruff clean. NEG on dbf08e3 (`shramko_goggles_link.py` + spec swapped):
  `NEG OK`, 26 of 33 new tests fail on the old code. Whole suite not run (lead).

User-visible changes for the lead's README / STATUS: a double-click or the start menu opens the program window, no
console; `--cli` (or any option, or a dropped video) = the console version in its own console window, which now waits
for Enter at the end; from a terminal the console version opens its own console window and the terminal does not
wait for it (a `> file` redirect still gets the lines); `--help` text changed as above.
Not verified (device rule 2 / no build here): the built windowed exe; AllocConsole honouring the hidden `nShow=0` of
the elevated `--bind-winusb` copy; children without `CREATE_NO_WINDOW` (adb, pnputil, powershell in deploy / winpnp)
flashing console windows from the window path; `_stdin_is_console()` / report offers in an allocated console.

## Cost notes
- worker 1 (~40 replies): the A0 build failed twice on missing build inputs (moderngl, goggles-bridge upstream) before it
  measured; and a test hung on `HTTPServer.shutdown()` of a server never started. Cheaper: a "build env" block in
  ENV.md (packages + `SHRAMKO_GOGGLES_BRIDGE`), and run new socket tests under `timeout` from the first run.
- worker 2 (~25 replies): most turns went to locating the live-check facts (log folder, stop log lines, the read-only
  state commands spread over feedback.py, 00-common.md and train-2 tools). Cheaper: one "goggles state after a run"
  entry in docs/agent-map.md naming READ_COMMANDS, the adb path and the expected values.
- worker 3 (~30 replies): most turns went to reading the cross-lane facts for section 12 (lane B's chosen device,
  lane C's sys.argv swap, the N3 consent path) and to a home.html edit lost on disk and re-applied. Cheaper: the plan
  item naming the exact function/attribute on the other lane's branch, and one worker per worktree.
- worker 3a (~45 replies): most turns went to the collision with worker 3 in the same worktree (its uncommitted
  diff looked like a predecessor's, then its commits appeared mid-run) and to a late change of the status key names
  after 3b landed. Cheaper: one worker per worktree, and the 3b key names in the 3a task file from the start.
- worker 3b-1 (~20 replies): most turns went to reading the plan, mock-up, shell and the parallel 3a diff to guess the
  coming `status` keys; one test bug (regex caught STATES as pill icons). Cheaper: 3a writes the `status`/device-check
  payload into "For lanes B and C" before 3b starts, and a headless browser in venv313 would let the look be checked.
- worker 4d (~30 replies): most turns went to finding the existing tests that start `main()` with an empty command
  line (11 files, several through shared `rig` fixtures) safely: a throwaway pytest plugin replacing `gui.launch` so no
  test could open a real window. Cheaper: one conftest fixture / helper that every launcher test uses to start
  `main()`, so a default change touches one place.
