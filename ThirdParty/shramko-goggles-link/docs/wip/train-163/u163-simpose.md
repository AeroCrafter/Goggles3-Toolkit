# Lane u163-simpose: head pose into the ShramkoGSFPV simulator (Goggles 3)

Worktree `C:/dev/ggl-wt/u163-simpose`, branch `u163-simpose` from `train-163`. Plan and the contract:
`docs/wip/train-163/00-plan.md` (read it first; the event contract is fixed — do not change it).

## Where things are (verify by reading, slices only)
- Simulator tab: `gui/sim.py` `SimApi.open(kind)` opens a whitelisted ShramkoGSFPV URL with `webbrowser.open`
  (UTM from `gui/links.py`); screen `gui/ui/screens/sim.html`.
- 360 tab: `gui/goggles.py` (`web360_options`, `web360_live_pose`) and `gui/stream.py` route "open a site while
  streaming" on Goggles 3 into the head-tracking session; launcher routing in `shramko_goggles_link.py` (the web360
  refusal/routing, `--web360=<address>`); browser session `eyepiece-pc/web360/session.py` `Web360Session`; per-site
  adapters `eyepiece-pc/web360/sites.py` (DeoVR has a hook and a `deviceorientation` fallback; YouTube; a generic
  address).

## Task
- Stage A: adapter for host `gsfpv.flyreelstudio.eu` in `sites.py`: on every pose the session already computes,
  dispatch the contract event in the page (degrees, the contract's signs; zero at session start; R re-zeros through
  the session's existing recenter). No DeoVR or YouTube logic for this host. Prediction (`--web360-predict-ms`)
  applies as for other sites. The address must be the whitelisted simulator URL (same whitelist as `gui/sim.py`);
  nothing else gets this adapter. Tests: the JS the adapter evaluates (event name, field names, signs for a known
  yaw/pitch/roll), zero and recenter, the adapter chosen only for that host.
- Stage B: the Simulator tab. Goggles 3 streaming or startable: open the simulator in the head-tracking session the
  same way the 360 tab opens a site (reuse its routing; same refusals, monitor switch rules and restores). Integra /
  Goggles 2 / no goggles: open in the person's browser as today and show one line (en, ru, uk, pl; tr falls back):
  "Head turning in the simulator needs DJI Goggles 3. The simulator has its own Goggles gyro switch." Tests: the
  routing per model (fakes, no real browser start), the line, the plain open unchanged.
- Negative control per stage (`neg_control.py` against `train-163`); `ruff check .`
  (`C:/dev/ggl-wt/venv/Scripts/python.exe -m ruff`); the doc-reading tests if you touch docs. Never run
  `scripts/gates.py`, `scripts/simulate_waiting.py`, the launcher with any key, adb, a real browser session or a real
  display-mode change: the live check is the lead's G8.

## Live (lead, G8)
Goggles 3 on the cable, the simulator with its gyro toggle on (after the simulator session deploys it): the
Simulator tab -> the simulator in the goggles -> head left/right/up turns the FPV view (the simulator's debug line
shows the received pose) -> toggle off -> no turning -> Stop / window close -> goggles stock, monitor mode back.

## Status
- [x] A adapter + tests + NEG: `sites.Sim`, `sim_event_js`, `sim_page`, `SIM_DETECT` (first in `DETECT`, whitelisted
  page with a canvas), `SITE_TO_CONTRACT`; `open_adapter` re-checks `location.href` in Python. session.py (not in
  the owned list, 3 small edits, needed for "no DeoVR/YouTube logic on this host"): no `_youtube_quality` for
  gsfpv, full screen through the adapter's `requestFullscreen` (engage and B; before: B ran `deovr_fullscreen`),
  own engage line `SIM_ON_LINE`. Zero: the session's existing recentre = yaw only; pitch/roll stay level-referenced
  as for the 360 sites (lead: say if the contract means start-pose pitch/roll). tests/test_web360_simpose.py 24
  passed; NEG OK (sites+session: collection error; session only: 2 failed); 12 web360 test files 118 passed; ruff ok.
- [x] B Simulator tab routing + line + tests + NEG: `GogglesApi._route_360` (watch_web360's routing, unchanged for
  the 360 tab) + `_open_head_tracked(url, flat)` (private: no new JS-callable method) + `_goggles3_here`; SimApi
  'fly' routes through the window's GogglesApi (found by its bus sink, so the table choice counts), 'more'/'sound'
  as before; flat = default browser as before + `py.sim.no_headtrack` (en ru uk pl; tr falls back); sim.html shows
  the note (info icon) and Start on a ready Goggles 3 (state ready, device, no path) opens 'fly' (Python routes);
  shell.html inline table synced (scripts/sync_shell_i18n.py). tests/test_gui_sim_headtrack.py 15 + test_gui_sim
  (fly now carries the note); 8 GUI/web360 files 174 passed; NEG OK (all B files: 33 failed; goggles.py only: 4
  failed); ruff . ok.
- [x] C keys on the simulator page (lead 31, 06.12): `session.KEY_JS` + `SIM_KEYS`: on `sites.SIM_HOST` every key
  reaches the simulator (P pause, B feedback, Z/X course editor, F full screen, Esc); plain R recentres AND reaches the
  page (R = back to the start, so the yaw zero and the start coincide), Shift+R recentres only (the simulator binds no
  Shift+R). Other sites unchanged. SIM_ON_LINE / SIM_FS_LEFT_LINE name F, not B. `gui/jsapi.py` SimApi docstring
  fixed. 4 new tests (2 run KEY_JS under node, skip without node); 28 passed; NEG OK (old session.py: 4 failed).
- [x] D review fixes (lead 31, review-31/review-simpose.md HOLD): M1 done (same-document navigation on the simulator
  page = same page; `_same_page` treats the simulator page as one page whatever its query; NEG OK). m1-m4 + n2 done
  (round then +0.0; `_send` skips a non-finite pose, returns False; `Sim.set` wrapped in `SIM_GUARD`; SIM_DETECT
  needs a visible canvas, `_fullscreen`/`_park_pointer` skip a None rect; NEG OK vs 6cf35a8: 8 failed, 2 positive
  guard cases pass). m5 done: `_open_head_tracked` calls `flat()` (default browser + `py.sim.no_headtrack`) when
  `web360.browser.find_browser()` finds no Chrome/Edge (the 360 tab has no GUI check: its launcher `web360_check`
  refuses and the session ends in error); NEG OK vs 57a425d (2 failed). Full run of all test_web360*/test_gui*
  (87 files, U:/Temp/simpose-fix1.log): 1028 passed, 7 failed, 6 skipped. 6 failed = test_web360_selftest.py: stage C
  gave `PAGE_JS` 4 format arguments, scripts/web360_selftest.py still passed 2 (TypeError) -> fixed (empty key maps,
  no simulator host); format + `node --check` verified, the headless selftest not re-run. 1 failed =
  test_web360_fixd6_nothing_after_stop.py::test_without_web360_the_exit_comes_right_after_the_stop_request: fails
  also with the lane's files at 6e04afc (pre-existing, not this lane; not fixed).
  n1 (roll sign on goggles) is for the lead's G8: tilt the head to the right shoulder, the simulator's debug line must
  show roll > 0.
- [x] G8 live (lead 31, 06.12 02:42-02:56, Goggles 3, live simulator ac84c462, program from this worktree at 79e07d1):
  PASS with notes, report `docs/wip/train-163/g8-simpose.md`. S0-S7 pass; STOCK after Stop and after the window X;
  P0 selftest DeoVR negative control flaky (0.0503 deg fail, re-run 0.0252 pass). Open for the lead: minor text
  defect session.py:902 status line "B full screen" on the simulator page (should name F); Esc in full screen does
  not reach the simulator; respawn on R, head-turn following and roll sign (n1) need a person wearing the goggles.
- Superseded by C:  jsapi.SimApi docstring still says "never starts a session itself" (lead's frozen
  file); the session's page keys Z/X/G/B/P are captured on the simulator page too (the simulator uses KeyZ in its
  course editor, KeyP in its summary: they do not reach it inside the head-tracking session).

- [x] E G8 note (lead 31): the status line on the simulator page names F (not B, its feedback form) and the session
  notices the simulator's own F restoring full screen (`self.fs` back to True). Test
  `test_the_status_line_names_f_and_follows_the_simulators_own_full_screen`, NEG OK; 39 passed.

## Cost notes
- 06.12 worker: ~35 replies; most went to reading session.py/goggles.py by slices and two fix rounds (a public
  method broke the contract test, ruff F811 on a fixture import); cheaper: the agent-map naming the session's
  engage/fullscreen/park-pointer steps and the "public methods = JS contract" rule up front.
- 06.12 fix-1 worker: ~40 replies; most went to waiting for the 13-minute web360/gui run in 180 s slices and to the
  control-loop test harness (`state` starts 'off'; `'readyState'` also appears inside DETECT); cheaper: a note in the
  plan that the full run takes ~13 min, and a ready "one control iteration" fake in the web360 tests.
- 06.12 G8 worker: ~50 replies; most went to the simulator's first-run onboarding in the fresh session profile (FPV
  question, scan list, controls, cookie: a DOM probe before each click) and to a camera crop that moved; cheaper: the
  brief naming those screens (or a `?set.` link that skips them) and a camera re-aim before the series.
