# Train GUI, lane B — Watch DeoVR 360, Goggles table, Goggles 2 / Integra, N3

Branch from `train-gui`. Contracts: `gui/jsapi.py` (`GogglesApi`, `Session`, `WEB360_TARGETS`, `DEOVR_COUNT_PATH`),
plan sections 2, 6, 9, 11. **Touches the goggles: an adversary reviews this lane** (no new path to the service-mode
handshake, bridge only after an explicit click + risk box, no combination the console refuses). Every session goes
through lane A's `Session.run_session`; this lane never starts threads, adb or USB itself.

## Entry points (v1.5.0)
- Devices: `orchestrator/winpnp.py: list_goggles()`, `pick_device()`, `goggles_name()`, `known_goggles()`;
  `orchestrator/device_profiles.py: lookup()`, `dispatch()`, `BRIDGE_FLAG`, `SUPPORTED_TEXT`;
  `shramko_goggles_link.not_goggles3_text()`, `--goggles <name>`.
- web360: `shramko_goggles_link.WEB360_FLAGS`; `eyepiece_pc.parse_args` (`--web360`, `--web360-fov`, ...),
  `web360_check()`, `web360_prepare()`, `web360_stop()`; `eyepiece-pc/web360/session.py: start_url()`,
  `deovr_utm()`, `Web360Session`; pose `stats['pose']`.
- 360 file: `shramko_goggles_link.play360_option()`.
- Bridge: `shramko_goggles_link.bridge_path()`, `bridge_import_stop()`, `NOT_WITH_BRIDGE`;
  `orchestrator/bridge_goggles2.py: EXPERIMENTAL_NOTICE`, `wait_for_device()`, `Reporter`, `load_upstream()`,
  frozen refusal (`FROZEN_TEXT`, D7).
- N3: `orchestrator/n3_report.py: CONSENT`, `shramko_goggles_link.n3_report_mode()`.
- Site counter: `shramko-drony-bydgoszcz/api/server.py: _go()` (`/go/deovr`), `record_deovr()`.

## Owned files
`gui/goggles.py`; `gui/ui/screens/goggles.html`, `video360.html`; `tests/test_gui_goggles.py`,
`tests/test_gui_web360_args.py`, `tests/test_gui_bridge_gate.py`. Spec / installer / bridge bundle: request to the
lead in `## Status` (lead 24 decision 3).

## Stages
- **B0 bridge in the installed program** (lead 24 decision 2; before B3) — request the lead's spec/installer
  change: goggles-bridge at the pin with its GPL-3.0 note bundled, `load_upstream` from the bundle with the same hash
  check, frozen refusal removed, bundled ffmpeg for the bridge. Done: live run of the BUILT installer on the Integra.
- **B1 device table** — `devices()`, `select()`; rows by bus name, the two `2ca3:0020` devices told apart. Done:
  `test_gui_goggles.py` with two synthetic PnP nodes (Goggles 3 + Integra): receiver / bridge rows, N3 refused,
  read-only (no open, no packet).
- **B2 Watch DeoVR 360** — `watch_web360(target, fov)` → `run_session('web360', ['--web360=deovr', ...])`, YouTube and
  address alike; one GET to `/go/deovr?from=goggles-app&v=<version>`, not followed, failure ignored (decision 1);
  `pose()` + yaw/pitch indicator on `video360.html`; `play360(path)`. Done: `test_gui_web360_args.py` — options equal
  the console's for `--web360 deovr` / `--web360-fov 90`; web360 + play360 and web360/play360 + bridge refused as
  the console refuses them; the count GET built exactly, never followed.
- **B3 Goggles 2 / Integra button** — `start_bridge(risk_ack)`; `EXPERIMENTAL_NOTICE` shown; Virtual Flight hint.
  Done: `test_gui_bridge_gate.py` — no ack → nothing called; ack → options exactly
  `['--experimental-bridge'] (+ ['--goggles', X])`; never with web360/play360.
- **B4 N3 report** — `n3_report(risk_ack)` behind `n3_report.CONSENT`. Done: no ack → nothing called.

## Live checks (lead, G8)
5. Watch DeoVR 360 → our browser on the streamed monitor, the view turns with the head, yaw/pitch moves; close the
   window → browser gone, display mode back; the click counted on the site.
6. Goggles 3 + Integra plugged: two rows by bus name; choosing one touches nothing on the other.
7. Integra with the risk box, from the BUILT installer → Virtual Flight stream; without the box nothing sent.
After each: SELinux Enforcing, `/vendor` ro, none of our processes.

## Status
Worktree `C:/dev/ggl-wt/gui-b`, branch `gui-b` from `origin/train-gui` d9f7d62.

- [x] B0 code: already on `train-gui` from t4-c b3 (39708ec) + r22 M1 (4838dd7): spec block `# --- goggles-bridge
  (begin) ---` (bundle_datas = loader's manifest check, imports read with ast), `load_upstream` / `manifest_path`
  from the bundle when frozen, `bridge_goggles2` in hiddenimports, frozen refusal (FROZEN_TEXT / D7) gone,
  `find_ffmpeg` takes the bundled ffmpeg.exe first, `--selfcheck` bundle line; licences in `packaging/licenses/`
  (`goggles-bridge-LICENSE.GPLv3.txt`, `goggles-bridge-SOURCE.txt`). No spec change was needed from lane B.
- [x] B0 no-flag Integra text: `not_goggles3_text()` for every device the flag would send to the bridge path
  names it and the experimental path (window button, console `--experimental-bridge`), still nothing sent.
  zv900/zv901 by USB name: "identified as a DJI Goggles Integra by its USB name"; no model in the name (code None
  = Goggles 2 / Integra layout; OUR Integra reports `e3t-5VPDKCA00399NQ`, so this is the case users hit):
  "identified as a DJI Goggles 2 / Goggles Integra by its USB layout". N3 and other named models keep the 1.4.0
  text. Launcher edit by the lead's B0 instruction. Tests `tests/test_gui_bridge_gate.py` (B0 part, 5 tests), NEG
  OK on origin/train-gui; launcher/bridge/n3 tests 362 passed.
- [x] B0 build from 5d28b53: `U:/Temp/goggles-video/gui-b/build/dist/ShramkoGogglesLink-Setup-1.5.0.exe`,
  59488285 bytes, SHA-256 `b98fb6971d9193b9290fe688d7cc25e2cd87d36a03e3a8632ce3d616fa3703f0`. Build Python
  `venv313-build` (PyInstaller 6.22.3, no pywebview: `--gui` left out, console path only), env
  `SHRAMKO_FFMPEG=C:/dev/shramko-goggles-link/installer-out/dist/ShramkoGogglesLink/_internal/ffmpeg.exe` (Gyan 9.1
  essentials, sha256 ed8f66cb…, `h264_nvenc` + `ddagrab` checked on that file), `SHRAMKO_GOGGLES_BRIDGE=
  C:/dev/ggl-wt/integra-live/_upstream/goggles-bridge` (HEAD f153064 = PINNED_COMMIT, clean), adb from
  `C:/dev/_tools/platform-tools`; `python -m PyInstaller --noconfirm --clean --distpath <build>/dist --workpath
  <build>/work packaging/ShramkoGogglesLink-Setup.spec`, 36 s, log `build/build.log`.
- [x] `--selfcheck --experimental-bridge` of the built exe (Integra `e3t-5VPDKCA00399NQ` plugged, not opened):
  `PASS  goggles-bridge in this build: 21 files match the manifest of f153064`, bundled ffmpeg PASS
  (h264_nvenc), `PASS  DJI driver 5.0.0.7 on MI_04`, `selfcheck: PASS`, rc 0 (`build/selfcheck-bridge.txt`).
  Plain `--selfcheck`: `UNSUPPORTED MODEL`, rc 1, as pinned (`build/selfcheck-plain.txt`).
- [ ] B0 done-test (lead): live run of the built exe with `--experimental-bridge` on the Integra.
- Open for the lead (not changed, tests pin it): the plain `--selfcheck` FOUND line for a Goggles 2 / Integra still
  says "this version works with DJI Goggles 3 only" (`test_int_pr73_order.FOUND_G2`, `test_bridge_launcher:183`
  pin the no-flag selfcheck as 1.3.1); pointing it at the path too needs the lead's call.
- [x] Lane A merged (`gui-a` bd261bc, merge d76114a): `GogglesApi(session, emit)` built by `host.lane_handler`.
- [x] B1–B4 API `gui/goggles.py` (`GogglesApi`, `device_rows`, `web360_options`, `send_count`, `web360_live_pose`):
  tests `test_gui_goggles.py` (9), `test_gui_web360_args.py` (B2), `test_gui_bridge_gate.py` (B0 5 + B3/B4):
  **44 passed**; NEG on origin/train-gui (`--files gui/goggles.py`): **NEG OK** (39 failed, 5 passed = the B0 tests,
  launcher not swapped).
- [x] Screens `gui/ui/screens/goggles.html` (table by bus name, click = `select`, risk box + EXPERIMENTAL_NOTICE +
  Virtual Flight hint from `devices()`, Start Goggles 2 / Integra, Stop = `home.stop`, N3 box with `n3_report.CONSENT`),
  `video360.html` (Watch DeoVR 360 one click, YouTube 360, pasted address, field of view 70/90/110, local 360 file,
  yaw/pitch dial polled 10/s from `goggles.pose()` + `pose` event). Spec: marked block `# --- lane B: gui modules ---`
  = `gui.goggles` (lead decision 5(3)). Tests: screens call only contract methods (+ `home.status/stop`), no
  `innerHTML`; spec block. GUI + contract + lane A + spec files: **94 passed**; ruff clean. Full gates.py not run.
- Not verified: the screens were not rendered (no window started: device rule 2); the count GET against the real
  site; DNS lookup time is not bounded by the 3 s socket timeout (the GET runs after `run_session` returned, so it
  delays only the click's reply, never the session).

### Requests for the lead
1. **Lane A, pose event:** `stream.Events.stats` drops `stats['pose']` (`STATS_KEYS`), so nobody emits the contract
   event `pose`. B's `pose()` reads it meanwhile from the open web360 session (`eyepiece_pc._WEB360_OPEN`, read
   only, web360 only) and falls back to the bus's last `pose`. Ask: emit `pose` = `{yaw, pitch, roll, age_ms}` from
   `stats['pose']`/`pose_pt` in `Events.stats`; then a local 360 file shows the pose too.
2. **Lane A, Home:** the three key buttons of the mockup: "Watch DeoVR 360" -> `ggl.go('video360')` (or directly
   `api.goggles.watch_web360('deovr', null)`), "Integra / experimental" -> `ggl.go('goggles')`, "Report a problem" ->
   `ggl.go('report')`. Home's Start should pass `goggles: (await api.goggles.devices()).selected`.
3. **Launcher, `--goggles` leaks between sessions:** `main()` sets `os.environ['SHRAMKO_GOGGLES']` and never clears
   it; in one window process a later session without `--goggles` still targets the earlier device (read from code,
   not run). Lane B passes the current choice every time; Home does not.
4. **N3 in the window:** `n3_report_mode()` asks `n3_report.ASK` with builtins `input`: in the window process the
   prompt goes to the console behind the window (console build) or raises `lost sys.stdin` (windowed build), so the
   N3 button waits on the console. Ask: an `ask` hook (WindowHooks) answering `y`, since the window's box showed the
   same `CONSENT`. Until then do not run G8 with the N3 button.
5. **Site:** `record_deovr` must accept `from=goggles-app` (decision 1, site repo).
6. **Built exe for G8 7:** the B0 build had no pywebview (`venv313-build`), so its `--gui` has no window; the Integra
   button from the BUILT installer needs a rebuild with lane A's build env.
7. Not done on purpose: the mockup's "Remove the receiver" card (lane A `home.uninstall`) is not on the Goggles screen.

### Live checks for the lead (lane B; nothing of this was run by lane B)
Setup as lane A's live script (`docs/wip/train-gui/lane-a.md`), from `C:/dev/ggl-wt/gui-b`:
`SHRAMKO_FFMPEG=C:\Users\andri\bin\ffmpeg.exe C:/dev/ggl-wt/venv313/Scripts/python.exe -X utf8 shramko_goggles_link.py --gui`.
Log = newest `%LOCALAPPDATA%\ShramkoGogglesLink\logs\run-*.log`. After each: lane A step 4 state read (Enforcing,
`/vendor` ro, `pidof eyepiece_bridge` empty).
- **L1 Goggles 3, Watch DeoVR 360 (G8 5).** One Goggles 3 on USB, Chrome or Edge installed. 360 video screen ->
  "Watch DeoVR 360" once. Window: Starting -> Waiting -> "The goggles are showing your screen"; the yaw/pitch numbers
  and the dial move when the goggles turn, `pose age` under ~100 ms. Log: `Service mode is on`, `Receiver is
  running`, `picture confirmed`, then `web360:` lines up to `head tracking on`; no `Traceback`. Stand camera: DeoVR
  page in the goggles, the 360 view turns when the goggles turn. Site: one hit `/go/deovr?from=goggles-app&v=1.5.0`
  (count +1 once the site accepts `goggles-app`). Stop -> log `window stop: dead-man stop request sent`, the browser
  window is gone, the display mode is back; camera: goggles' own screen.
- **L2 Goggles 3 + Integra, the table (G8 6).** Both on USB, nothing started. Goggles screen: two rows,
  `Goggles3-<serial>` DJI Goggles 3 / supported / receiver and `e3t-5VPDKCA00399NQ` DJI Goggles 2 / Goggles Integra /
  experimental / bridge. Clicking rows changes only "Next start uses"; no new `run-*.log`, no `Service mode` line.
- **L3 Integra, risk box -> picture (G8 7).** Integra on, More > DJI Virtual Flight open (Goggles 3 may stay on USB).
  Box unticked: the button is disabled; with `SHRAMKO_GUI_HOST=browser`, `curl -s -X POST -d "{\"args\":[false]}"
  <printed URL>api/goggles/start_bridge` -> `risk_not_accepted`, no new log. Tick the box, press "Start Goggles 2 /
  Integra". Log: `bridge path: on (--experimental-bridge)`, `bridge path: device e3t-5VPDKCA00399NQ (...) code None
  verdict not_zv902 -> bridge`, `READY: the first frame was sent to the goggles`; with both on USB the run's options
  carry `--goggles e3t-5VPDKCA00399NQ` and the Goggles 3 gets no `Service mode` line. Camera: the PC screen in the
  Integra. Stop -> the stream ends, log has no `Traceback`; camera: Virtual Flight screen without our picture.

### Stage 2 (UI): owner's rules U2-U4 on the Goggles and 360 screens (lead 25, task review-25/gui-bc-stage2-ui.md)
- [x] `git merge gui-a-ui` (lane A 3b kit: icons.svg, `data-when`, `ggl.act` / `ggl.progress`): clean, merge 91b08a7.
- [x] `goggles.html`: one block per window state + the row in use (the chosen row, or the only one on USB).
  checking: the table + Refresh. nogoggles / ready / ended / error: the table (Model, Name on USB, State, Support with
  icons; the internal "Path" column dropped) + Refresh + "Next start uses ..." and under it only the box of the row in
  use: Goggles 2 / Integra = notice + risk tick + Virtual Flight hint + "Start Goggles 2 / Integra"; N3 (zv300) = N3
  consent + tick + "Read the N3 report"; Goggles 3 = "Start the picture on Home." + Home; drone / other model = one
  sentence. starting / waiting: the shell's status progress + Cancel; picture: one line + Stop (no numbers);
  stopping: progress only. ended / error after a bridge / N3 session: the end text as one sentence, "See the report"
  only when unclean or error. Starts go through `ggl.act` with the box's own progress, held (`keep`) until the status
  leaves the idle states (at most 20 s), then the session card's `data-progress="status"` takes over.
- [x] `video360.html`: checking = "Looking for the goggles..."; nogoggles = one line what to plug; ready / ended /
  error = Watch DeoVR 360, YouTube 360, address + Watch, Field of view (radios inside a closed Details), own file +
  Play; starting / waiting = status progress + Cancel; picture = one line + (360 session only) the yaw/pitch dial,
  yaw, pitch, field of view tile (when this screen started it), pose age under Details, Stop; stopping = progress.
  Field of view stays a choice before Start: there is no API to change it in a running session (Python not lane B's).
  Same progress and end rules as the Goggles screen.
- [x] Tests `tests/test_gui_ui_rules_b.py` (16, static; helpers imported from lane A's `test_gui_ui_rules.py`, kept
  as a separate file so B and C do not both edit lane A's lists): icons + labels, script icon names from one `IC` list
  in the sprite, known states only, buttons per state, the row boxes hidden until their row, numbers / yaw / pitch
  only in `picture`, end = one sentence + report, every start / stop through `ggl.act` with progress held until the
  status moves, one status progress (starting waiting stopping), no external URL, no HTML strings. NEG on 91b08a7
  (`--files` both screens): **NEG OK** (14 failed, 2 passed). `tests/ -k test_gui_`: **167 passed**; ruff clean;
  both scripts pass `node --check`.
- Not verified: nothing rendered (no window by rule, no headless browser in venv313); the timing of `ggl.act` vs the
  first `starting` status is read, not seen.

Not changed on purpose: `refuse_service_mode` (an Integra that answers the identity request after PnP said
'unknown'): `dispatch` keeps such a device on the receiver path even with the flag, so pointing it at
`--experimental-bridge` would mislead.

## Cost notes
- B0 (lane B worker 1): most turns went to finding that B0's code was already on train-gui (39708ec) and that the
  real Integra's bus name has no model (`e3t-<serial>`), which forced a second text pass and rebuild. Cheaper: the
  lane plan should say "B0 code landed in t4-c b3; left = build + selfcheck + text" and quote the real bus name.
- B1–B4 (lane B worker 2, ~40 replies): most turns went to finding where the pose lives (lane A drops
  `stats['pose']`) and the N3 `input` prompt, and one test append through a heredoc that broke `\n`. Cheaper: the
  lane plan naming "who emits `pose`" and "which launcher prompts exist in the window", and Edit for appends.
- Stage 2 UI (B+C worker, ~20 replies): most turns went to reading the old screens and lane A's kit before writing;
  cheaper: lane A's "For lanes B and C" quoting one finished screen block (state card + act + end line) to copy.
