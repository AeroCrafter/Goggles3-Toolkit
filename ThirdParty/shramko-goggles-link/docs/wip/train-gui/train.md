# Train GUI — integration of lanes A, B, C into `train-gui` (lead 25 task, 04.12)

Task: `C:/dev/ggl-wt/review-25/train-gui-merge.md`. Worktree `C:/dev/ggl-wt/train-gui`, BASE d9f7d62 (lead contract).
Nothing here ran the launcher, a window, adb or USB (device rule 2). No push, no tags.

## Status
- [x] 1. merge `gui-a` (fe8057e): clean, no conflicts
- [x] 2. merge `gui-a-ui` (4158966): conflict only in `lane-a.md` (stage 3/3a block vs 3b block, cost notes): both
  kept, 3/3a first; `home.html` auto-merged to gui-a-ui's version (`git diff gui-a-ui -- home.html` empty)
- [x] 3. merge `gui-b` (6617573): clean (spec and launcher auto-merged; lane B's launcher hunk = B0 text in
  `not_goggles3_text` only, apart from lane A's hook)
- [x] 4. merge `gui-c` (b0fbc05): conflict only in `gui/stream.py` `self.stops = 0` comment spacing (lane A's line
  kept); lane C's two `last_options` lines are identical to lane A's 918d84d and merged as one
- [x] 5. lane C switch: `gui/report.py` calls `sl.report_build(..., argv=self._options())` (both the current-run and
  the previous-run build; `_options()` reads lane A's `Session.last_options`, the call lane-a.md "For lanes B and C"
  names); `sys.argv` swap, `_ARGV_LOCK` and `import sys` removed; lane C's own `last_options` code in stream.py
  is gone (merged into lane A's identical lines). Test adapted where it pinned the old mechanism
  (`test_report_records_the_session_options_not_the_window_args`: "restored" -> spy: `sys.argv` stays `--gui`
  during `report_build`, `argv=` = the session's options). `tests/test_gui_report.py` 11 passed; NEG on 0544ce1
  (old report.py): `NEG OK`
- [x] 6. checks (venv313): `tests/test_gui_*.py` (17 files) + `test_deadman*.py` (3) + `test_spec_hiddenimports` +
  `test_bridge_bundle` + `test_feedback_bundle` + bridge gate (`test_gui_bridge_gate`, `test_bridge_launcher`,
  `test_bridge_texts`, `test_model_gate_text`, `test_bridge_loader`): **425 passed, 1 failed** (39 s); the failure is
  a flake, see Findings 1. ruff on the 23 changed `.py` files (d9f7d62..HEAD): all checks passed. Full gates not run
  (lead, after main is merged in).
- [x] 7. this file

## Merged heads (first parent of train-gui)
abd87e6 merge gui-a (fe8057e); 3649db3 merge gui-a-ui (4158966); 269e472 merge gui-b (6617573); 0544ce1 merge gui-c
(b0fbc05); 216093b lane C on the explicit options argument. Spec vs d9f7d62: only the marked blocks `lane A: gui
modules`, `lane B: gui modules`, `lane A: gui datas` added; the `goggles-bridge (begin/end)` block unchanged.

## Findings for the lead
1. **Flaky lane A test** `tests/test_gui_clean_stop.py::test_launcher_core_stops_like_ctrl_c[exception]`:
   `record.index('request_stop') < record.index('stop_once')` fails sometimes (here 2 of 6 runs once, 0 of 12 later;
   on gui-a fe8057e itself 1 of 12 in a scratch worktree). Lane A's files in train-gui are byte-equal to gui-a (only
   the launcher differs, by lane B's B0 text). Either a test race or a real order on the GUI-exception exit (the
   launcher's own finally before the dead-man request); not investigated (lane A's file).
2. Home's three key buttons (plan §12.4, lane B request 2) are NOT in the merged Home: 3b dropped them under U3
   (lane-a.md 3b "Decision"). G8 step 8 below is adjusted.
3. Lane B request 4 (N3 button waits on the console) is closed by lane A S12.2 (`WindowHooks.ask`): G8 may run it.

## Live steps for G8 (lead; combined from lanes A and B + plan §13; nothing was run by any lane)
Setup: lock `C:/dev/.goggles-lock`, nothing else of ours running. From `C:/dev/ggl-wt/train-gui`:
`SHRAMKO_FFMPEG=C:\Users\andri\bin\ffmpeg.exe C:/dev/ggl-wt/venv313/Scripts/python.exe -X utf8 shramko_goggles_link.py --gui`
(`SHRAMKO_GUI_HOST=browser` = the fallback host, prints its token URL). Log: newest
`%LOCALAPPDATA%\ShramkoGogglesLink\logs\run-*.log` (one per Start). After EVERY step: step 4's state read.
1. **Start, Stop.** Home Start -> Starting -> Waiting for the goggles -> picture, numbers move. Log: `Service mode is
   on. Installing the receiver...`, `Receiver is running. Starting the picture...`, `picture confirmed: <capture> +
   <encoder> at <fps> fps`, stats lines; Stop -> `window stop: dead-man stop request sent`, then the stop's own lines
   as after a console Ctrl+C (`bridge stopped`, SELinux back), no `Traceback`, no `receiver not stopped`. Window:
   "Stopped. The goggles are back to their own state." Goggles: own screen.
2. **Start, close the window.** Start -> picture -> window X. The window shows "Stopping: ..." then closes; process
   exits rc 0. Log: `window stop: dead-man stop request sent`, `bridge stopped`. `--gui` again -> Start: no `an
   earlier receiver still runs; stopping it first`, picture comes; Stop.
3. **Start twice.** (a) While a session runs, start a second `--gui`: it exits rc 3 with the already-running text
   before any window; the first picture keeps going. (b) `SHRAMKO_GUI_HOST=browser`, Start in the page, then
   `curl -s -X POST -d "{\"args\":[{}]}" <printed URL>api/home/start` -> `"busy"`, no second `Service mode is on`,
   picture unharmed; Stop.
4. **State read after each step** (read-only, 00-common rule 10): `C:\dev\_tools\platform-tools\adb.exe -s <serial>
   shell` `getprop ro.product.device` (= e3t_zv902), `getprop init.svc.dji_glasses` (= running), `getenforce`
   (Enforcing, or `Permission denied`), `cat /data/local/tmp/natartos_watchdog.state`, `mount` (`/vendor` ro), `pidof
   eyepiece_bridge` (empty), `tail -n 50 /data/local/tmp/natartos_watchdog.log`. Stock = Enforcing AND `/vendor` ro
   AND none of our processes.
5. **K1, 5-minute session.** Start, picture, no click for 5 min, Stop. Watchdog log ends the session with `the PC
   asked to stop`, NOT `no keep-alive` (`acting: no keep-alive from the PC`); run log has stats lines through the 5
   min. Same again with a window close instead of Stop.
6. **K2 fallback.** `SHRAMKO_GUI_HOST=browser`: the page's Start works (status, numbers move), Stop; close the tab:
   within ~5 s the process exits rc 0 (stop first if a session runs). Optional: never open the URL -> exits after
   120 s.
7. **K3.** Start, close the window during the session: stdout has no `ObjectDisposedException` traceback.
8. **S12.** Choose a device in the Goggles table, Start on Home -> log shows that `--goggles`; a second Start in the
   same window -> a new `run-*.log`, the first log has no line of the second session; N3 button (if an N3 is there)
   runs without waiting on the console. (The "three key buttons" check is void: Findings 2.)
9. **U4 steps.** Grab Home while starting: the words change looking -> service mode -> installing -> starting the
   picture -> picture, the seconds count, step n of 5; on Stop: asking -> stopping the receiver -> returning (3 steps).
10. **U3 device check.** Before Start: goggles unplugged = `nogoggles` line within ~2 s; plugged (stock mode) =
    `ready` with "DJI Goggles 3"; while a session runs the device check reads nothing (no `ggl-devices` effect).
11. **U1 icon.** Title bar and taskbar show our icon from source and from the pywebview build; fallback tab shows the
    favicon.
12. **L1 Goggles 3, Watch DeoVR 360 (G8 5).** One Goggles 3, Chrome or Edge installed. 360 video -> "Watch DeoVR 360"
    once. Window: Starting -> Waiting -> "The goggles are showing your screen"; yaw/pitch numbers and the dial move
    when the goggles turn, `pose age` under ~100 ms. Log: `Service mode is on`, `Receiver is running`, `picture
    confirmed`, then `web360:` lines up to `head tracking on`; no `Traceback`. Camera: DeoVR page in the goggles,
    the view turns with the head. Site: one hit `/go/deovr?from=goggles-app&v=1.5.0` (+1 once the site accepts
    `goggles-app`). Stop -> `window stop: dead-man stop request sent`, browser window gone, display mode back;
    camera: goggles' own screen.
13. **L2 Goggles 3 + Integra, the table (G8 6).** Both on USB, nothing started. Goggles screen: two rows,
    `Goggles3-<serial>` DJI Goggles 3 / supported and `e3t-5VPDKCA00399NQ` DJI Goggles 2 / Goggles Integra /
    experimental. Clicking rows changes only "Next start uses"; no new `run-*.log`, no `Service mode` line.
14. **L3 Integra, risk box -> picture (G8 7).** Integra on, More > DJI Virtual Flight open (Goggles 3 may stay).
    Box unticked: button disabled; with `SHRAMKO_GUI_HOST=browser`, `curl -s -X POST -d "{\"args\":[false]}"
    <printed URL>api/goggles/start_bridge` -> `risk_not_accepted`, no new log. Tick, "Start Goggles 2 / Integra".
    Log: `bridge path: on (--experimental-bridge)`, `bridge path: device e3t-5VPDKCA00399NQ (...) code None verdict
    not_zv902 -> bridge`, `READY: the first frame was sent to the goggles`; with both on USB the options carry
    `--goggles e3t-5VPDKCA00399NQ` and the Goggles 3 gets no `Service mode` line. Camera: PC screen in the Integra.
    Stop -> stream ends, no `Traceback`; camera: Virtual Flight screen without our picture. Repeat from the BUILT
    installer with pywebview (lane B request 6, plan §12.8).
15. **§13 window grabs per state:** no goggles, ready, starting with step text, picture with numbers, stopped; the
    live agent judges each against U1-U4, one phrase per grab.
16. **Report a problem** (plan §8 item 8; lane C wrote no live list): preview, Send, report on the hub (`pull.py
    list` for goggles-app), serials hashed; the report's options = the session's, not `--gui`.

## Cost notes
- train merge (~22 replies): most turns went to the flaky lane A test (re-runs, a scratch worktree on gui-a to prove
  it is pre-existing) and to assembling the G8 list from three sections of two lane files. Cheaper: lanes keep one
  numbered "Live steps for G8" list each (not stage-by-stage additions), and a known-flaky list in agent-map.
