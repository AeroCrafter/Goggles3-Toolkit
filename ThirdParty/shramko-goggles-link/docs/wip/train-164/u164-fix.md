# Lane u164-fix: CI flakes of the web360 selftest, a clear "adb did not start" (lead 32, 06.12)

Base `train-164`. Owned files: `scripts/web360_selftest.py`, `tests/test_web360_selftest.py` (and only the test
pages/fixtures they load), `orchestrator/deploy_goggles3.py` (`find_adb` and its message only), the GUI text for that
error if the GUI maps it (i18n en/ru/uk/pl/tr keys), new tests. Rules: `docs/wip/train-plan/00-common.md`; code map
`docs/agent-map.md` (`orchestrator/deploy_goggles3.py` is over 30 KB: `grep -n "^def \|^class "`, then the slice).

## Items
1. F1a `tests/test_web360_selftest.py::test_pass_deovr_like_page_direct_hook`: on hosted Windows (software GPU) once
   reported adapter 'deovr-gyro (fallback)' instead of 'deovr-direct' (CI 06.12, PR #189 head 419d7f5; the other
   windows run of the same commit and the local run passed). Cause per lead 31: the local DeoVR-like page's direct
   hook is looked for within a fixed time. Make the detection wait on the page's state (the hook is present / the
   page says it is ready), with a generous upper bound; the product's adapter choice on a real page must not get
   slower in the normal case (say how you checked). If the time-out is in the product (`eyepiece-pc/web360/`), write
   it in Status and stop before changing product code: the lead decides the owner.
2. F1b P0 selftest (`scripts/web360_selftest.py`, headless) DeoVR "driver off" 0.0503 deg against a 0.05 bound (re-run
   0.0252). Find what "driver off" measures (the negative control: with the driver off the view must not follow),
   measure its spread over at least 10 headless runs (script, results to a file), and set a bound from that spread
   with margin, while a real "driver on" still fails that check. Numbers in Status.
3. F2 `find_adb` (orchestrator/deploy_goggles3.py): today any failure of every candidate ends in "adb not found; set
   SHRAMKO_ADB or install platform-tools". Reports A-20261206-0002/0003 (1.6.2 installed, stock Goggles 3, Windows
   11 24H2) got it on a PC where the installer puts adb.exe next to the program, so the bundled adb was missing or did
   not start (antivirus quarantine is the usual cause). Keep the candidate order and the chosen adb unchanged; collect
   per candidate why it failed (missing file / OS error text / exit code); when the bundled one is expected (frozen
   build) and failed, end with one clear line naming its path and the reason, and what to do (restore it from the
   antivirus quarantine or reinstall; the folder may need an antivirus exception), and put the per-candidate reasons
   in the run log (the report carries the log). Tests: missing file, file present but failing, success path unchanged;
   negative control against the old code.

4. F1a-product (lead 32, 06.12, decision): this lane owns `eyepiece-pc/web360/proof.py` `self_check` for this change
   only: wait on the page's state (two screenshots agree) up to ~3 s instead of a fixed 0.2 s; returns as soon as
   they agree (the normal case must not get slower: measure it, numbers in Status); `DIRECT_RETRY_S` and
   `sites.open_adapter` unchanged unless the measurement shows they are the cause. Tests + NEG. The DeoVR "driver
   off" bound 0.5 deg (F1b) is accepted: measured off <= 0.35, a real 1 deg turn 0.975.
5. F3 (lead 32, 06.12, from #154 bstxzq): `already_deployed` (around `orchestrator/deploy_goggles3.py:1011`, and the
   same form in the Mac/Linux launchers if this lane may touch them: list them, do not change them) decides "receiver
   already running" from the address in `/proc/net/tcp` only, not the socket state. A stale entry (TIME_WAIT, CLOSE_WAIT)
   would skip a needed deploy. Make it require state LISTEN (`0A`) for the receiver's port; tests with real
   `/proc/net/tcp` lines (LISTEN, TIME_WAIT, ESTABLISHED, other port) + NEG. This changes what the program does on the
   goggles path (deploy or not): write a goggles-safety note in Status (what can go wrong, why not), the lead adds an
   adversary section to the review and a G8 check (start from power-on and a second start without power cycle).

6. F4 (lead 32, 06.12, owner: "why does Chrome open some new page where I am not logged in? It must open the Chrome
   where the user is logged in, otherwise cookies are lost and next time he is logged out again"). Facts: head
   tracking needs the browser started by the program with a debugging port; Chrome 136+ refuses remote debugging on
   the person's default profile (protection against cookie theft), so the program uses its own profile folder
   `%LOCALAPPDATA%/ShramkoGogglesLink/web360-profile` (`session.py:247`). Do: (a) prove from the code whether that
   folder and its cookies survive between sessions and program updates (anything that deletes/resets it: session end,
   crash cleanup, installer, uninstall, "clean start" code) and fix anything that wipes logins; (b) one short line in
   the window when the 360/Simulator browser opens: "This is the program's own browser window: sign in to the site
   here once, it remembers you next time" (en/ru/uk/pl/tr keys), shown until the person has used it once; (c) tests
   (profile kept after a session end and after a restart; the line's condition). Files: `eyepiece-pc/web360/browser.py`
   (profile handling only), the GUI text/key for the line, tests. Not `session.py` (lane u164-pose owns it: if the
   change must be there, write it in Status for the lead).

## Status
- [ ] F1a STOPPED before product code (lead decides the owner). Finding: the CI job of 06.12 (run 47605130772
  attempt 1, job 145941898979, windows-2022, Chrome 158.0.8127.89) did FIND the hook: its line ends
  "DeoVR direct hook not used (self-check: 5" (the rest cut in the log), i.e. the last attempt located the hook and
  `proof.self_check` (5 deg yaw) measured outside 15 %; the gyro fallback then measured fine (worst 0.0176, driver
  off 0.0, frame 16.7 ms). Every fixed time on that path is product code in `eyepiece-pc/web360/`:
  `sites.open_adapter` -> `DeoVRDirect.locate(settle=0.4)`, `wait_hook_runs(timeout=4.0)`,
  `wait_canvas_stable(timeout=3.0)`, `proof.self_check(settle=0.2)` + `wait_frames(3)`, `DIRECT_RETRY_S=1.0` with 2
  attempts. The harness (`check_site`) only calls `open_adapter` after the player is reached and playing and the
  full-screen tries (>= 6 s). Not reproduced here: local page, headless, SwiftShader (ANGLE Vulkan) and CPU throttle
  x1/x4/x10, 4 runs each: all pass, hook found at the first attempt, hook ran after 94-141 ms, self-check 5.0144
  deg, 13-14 frames per 0.5 s (script `U:/Temp/goggles-video/web360-selftest/u164/hook_diag.py`, rows
  `hook-diag.jsonl`). Done on the harness side (owned files) so the next CI failure names the step:
  `out['direct_hook']['tries']` = per attempt found / hook_wait_ms / self-check meas_deg / band_diff / hook hits /
  canvas stable_ms / frames and hook runs in 0.5 s / reason (`_try()`); the test's assertion message puts reason and
  direct_hook first (pytest cut the dict), and the pass test asserts one attempt found with hook hits.
  Proposed product change (owner to pick): make `self_check` retry-on-wait by page state (hook hits grew since the
  pose was set AND two grabs of the target pose agree) up to ~3 s instead of the fixed 0.2 s; the normal case does
  not slow down because it returns at the first agreeing grab.
- Checks at 13fb63b (venv313): `tests/test_web360_selftest.py` 9 passed in 273.7 s (log
  `U:/Temp/goggles-video/web360-selftest/u164/pytest-selftest.log`); hook diagnosis 12 of 12 pass. Full gates: lead.
- [x] F1b "driver off" = `proof.negative_control`: after the steps and pose 0, nothing is sent; two grabs of both
  bands 0.5 s apart (+3 frames each), the image shift between them in degrees (it proves the measured turns come from
  the driver, not from the page moving by itself). Spread, real deovr.com, headless, 12 runs in a row 2026-12-06
  (script `U:/Temp/goggles-video/web360-selftest/u164/neg_spread.py`, rows `neg-spread.jsonl`, log
  `neg-spread.log` there): 0.0016 0.0022 0.0035 0.0036 0.0056 0.014 0.0216 0.0262 0.027 0.0354 0.0533 0.1252 deg
  (mean 0.0266, sd 0.0334; 2 of 12 failed the old 0.05: 0.053, 0.125; dx up to 2.21 px); all 12 paused, adapter
  deovr-direct, worst step error 0.0614. Earlier records: 0.0503 (1.6.3 P0), 0.347 (t3-a 2026-12-04, passed on
  re-run). Driver on: the smallest real turn (1 degree step) measured 0.9748 / 0.9931 / 0.9936 ... deg in those
  runs. Bound now per site `NEG_TOL_DEG = {'youtube': 0.05, 'deovr': 0.5}` via `neg_ok()`: 1.4 x the largest
  ever seen, 4 x this lane's largest, half the smallest real turn; YouTube and unknown sites keep 0.05 (paused
  YouTube 0 px in every record). Reason text names the bound. Test `test_driver_off_bound_from_the_measured_spread`
  (seen values pass, 0.975 / 0.994 / 5.0 fail, YouTube 0.06 fails): passed; NEG OK on 8629eb2. ruff clean.
  Not done: the tail is heavy (0.347 once), a cause inside the page (bar fade over the vertical band) not proven.
- [x] F2 `find_adb`: order and choice unchanged; per candidate `_adb_fails()` gives 'file is missing' / 'not on
  PATH' / 'did not start: <OS error>' / 'exited with code N (hex above 255)'. All fail: one block
  `adb lookup: no candidate answered "adb version":` + one row per candidate goes to `log` (default `print`: the
  launcher's Tee puts stdout in the run log, CLI and GUI), then SystemExit. Windows frozen build (bundled adb.exe
  was a candidate): `BUNDLED_ADB_TEXT` = one line with the reason, the path, "restore it from your antivirus
  quarantine or reinstall ...; the program folder may need an antivirus exception". Dev tree and non-Windows: the
  old line `NO_ADB_TEXT` unchanged. Call sites untouched (`find_adb()` / `find_adb(args.adb)`). GUI does not map
  this error (shows `str(e.code)` raw, `gui/stream.py` `except SystemExit`): no i18n keys exist or were added.
  Tests `tests/test_find_adb.py` 5 passed (missing file: real path; present but not a program: real OS refusal;
  exit 0xC0000135; dev tree / non-Windows old line; success order and choice, nothing printed). NEG OK: the 3
  failure tests fail on 8629eb2; the success test PASSES on 8629eb2 (order and choice unchanged). `test_deploy_guard.py`, `test_selfcheck_refused_model.py`, `test_n3_report.py`:
  109 passed. ruff clean.
- [x] F1a-product `proof.self_check` (b0ed33a). First look: pose 0 and the 5 deg pose each grabbed once, 3 frames
  after the set (the old way less the fixed 0.2 s); passes there = done. A miss: both poses again through
  `settled_grab()` (grabs 3 frames apart until two in a row agree within tol*deg/5 = 0.15 deg and the test pose
  is away from pose 0 by more than that, at most `SETTLE_MAX_S = 3.0` s per pose); that second look decides.
  Result keys unchanged + `wait` ({'looks': 1} or looks 2 with first_meas_deg and per-pose grabs/ms/settled).
  `DIRECT_RETRY_S`, `sites.open_adapter`, `measure_step` untouched. Why not the plain "two grabs agree" form
  (6d07f4a): measured SLOWER, a headless band grab costs ~0.2 s: old 1043-1086 ms median vs 1335-1357 ms (10+10
  rounds each, local DeoVR-like page and live deovr.com, `selfcheck-time.jsonl`). Now, same script alternating old
  and new on one open page (`U:/Temp/goggles-video/web360-selftest/u164/selfcheck_time.py`, rows
  `selfcheck-time2.jsonl`): local old median 1082 ms (1012-1149), new 666 ms (633-725); live deovr.com old 1049 ms
  (1022-1075), new 652 ms (627-668); all 40 ok, every new one at the first look, measured 4.97-5.01 deg; both
  check_site runs pass deovr-direct. Tests `tests/test_proof_self_check.py` 6 passed (late page, easing page, both:
  second look passes; a page drawing at once = 1 grab per pose, no sleep; never-turning page fails within 3-4.5 s);
  NEG OK on acb45c2 (6 of 6 fail). Browser tests `-k "deovr_direct or direct_hook"` in `test_web360_sites.py` +
  `test_web360_selftest.py`: 2 passed (log `pytest-f1a-product.log`). ruff clean. Not verified: the hosted
  Windows CI runner (software GPU) itself; the CI run of this branch is the lead's.
- [x] F3 bridge listen state: `already_deployed` exists only in the Mac/Linux launchers
  (`mac/goggles_link_mac.py:126`, `linux/goggles_link_linux.py:127`: address-only, there it SKIPS the deploy and
  adopts: the #154 case); NOT changed (item). They import `deploy_goggles3 as deploy`: the lead can switch both to
  `deploy.bridge_listening(tcp)`. Windows has no skip; the same address-only form is the [6/6] check 3 s after the
  bridge start (`deploy()`, was `'0100007F:A5B4' in cat /proc/net/tcp`), now `bridge_listening()`: a row whose local
  address is 0100007F:A5B4 and st `0A`. `orchestrator/n3_report.py` `j_net_tcp` only quotes the table: unchanged.
  Tests `tests/test_bridge_listen_state.py` 13 passed (kernel-format rows: LISTEN, LISTEN among others, TIME_WAIT,
  CLOSE_WAIT, ESTABLISHED, stale only, other port, port as peer, header only, nothing read; deploy with only a stale
  row stops + restores, no forward; LISTEN next to TIME_WAIT goes on and forwards). NEG OK on acb45c2 (8 fail; the
  listening case passes on both). `test_deploy_guard`, `test_deploy_stale_bridge`, `test_fix_tmp_order`,
  `test_find_adb`, `test_n3_report`: 152 passed. ruff clean.
  Goggles safety: no device command added, removed or moved; the change is one read-only decision. What can go
  wrong: (1) a working bridge judged "not listening": the run ends in the existing SystemExit + `stop_receiver`
  (bridge, stock dji_glasses, enforcing), the path an empty read takes today (test_deploy_guard
  `..._not_listening_stops_receiver_and_restores`). Why not: the kernel prints every listening socket with st 0A
  (TCP_LISTEN = 10) and the old check already required 127.0.0.1 in `/proc/net/tcp` (no new case for 0.0.0.0 or
  tcp6); the row is split on whitespace, field 1 local, 3 state (kernel format). (2) The old false "listening" (a
  TIME_WAIT/CLOSE_WAIT row of the previous session on the same power cycle while the new bridge did not start) now
  stops and restores at once instead of forwarding to nothing. For G8: from power-on, and a second start without a
  power cycle within 60 s of the first stop (TIME_WAIT lives 60 s): both must log "bridge listening on 42420".
- [x] F4 own browser profile. (a) Proof from the code: nothing of the program deletes
  `%LOCALAPPDATA%/ShramkoGogglesLink/web360-profile` or its cookies. `Browser.launch` removes only
  `DevToolsActivePort` (and off Windows the `Singleton*` locks after ending a left-behind instance);
  `mark_clean_exit` rewrites two keys of `Default/Preferences`; `close` = CDP `Browser.close` (clean quit), kill only
  of what is left after 8 s; `end_now` (dead-man) and `end_left_behind` kill processes, delete nothing. The only
  `rmtree` in product+scripts is the selftest's own temp profile (`scripts/web360_selftest.py:329`). GUI
  "uninstall" = `--uninstall` on the goggles; the installer is a PyInstaller onefile (no data-folder step); the
  folder is outside the program folder, so updates do not touch it. Nothing wiped logins: no product fix needed.
  Limit (not changed): a forced end (dead-man, console closed) loses cookies Chromium had not written yet; session
  cookies (no expiry) never outlive a browser start in any profile. (b) `browser.default_profile_dir()` (= the
  session's default, test-checked) and `browser.profile_used()` (= `Default/Preferences` exists);
  `gui/goggles.py` `_route_360` adds `hint` = `OWN_BROWSER_TEXT` (key `py.web360.own_browser`, en/ru/uk/pl/tr,
  `shell.html` synced) to an ok web360 start (360 tab and Simulator) while the profile never ran; the 360 and Simulator
  screens show it under the start. For the lead: `session.py:247` could use `wb.default_profile_dir()` (u164-pose
  owns it; equal today). (c) `tests/test_web360_profile_kept.py` 6 passed: a real headless Chrome on a temp profile
  keeps a login cookie through close -> restart -> `end_now` -> start; `profile_used`; default folder = session's;
  the line for never-ran / ran-once (360 tab and Simulator path); no line on a failed start or the flat path. NEG
  OK on acb45c2 (6 of 6 fail; the cookie test fails there only for the missing helper: the old code kept cookies
  too). GUI/i18n/UI tests (`test_gui_i18n`, `_goggles`, `_sim`, `_sim_headtrack`, `_u161_consent`, `_contract`,
  `_adversary`, `_u161_integra`, `_u161_s2b`, `_ui_rules`, `_ui_rules_b`): 187 passed, 1 skipped. ruff clean.

## Cost notes
- u164-fix worker 06.12: most turns went to waiting on headless batches (12 live DeoVR runs ~20 min, 12 diag runs,
  the 4.5 min browser test file) through 3-minute foreground polls, and to finding the CI cause (log fetch needs
  `gh api --allow-escape-sequences .../jobs/<id>/logs`; the selftest line was cut there). Cheaper: the plan should
  carry the CI job id and the full failing line, and long batches should be one background chain started first.
- u164-fix worker 2 (items 4-6) 06.12: most turns went to F4's GUI path (finding where a 360/Simulator start
  reaches the window, the i18n rules, shell.html sync needing venv313) and to a redo of F1a after its timing showed
  the literal "two grabs agree" form slower. Cheaper: measure the cost of one grab before designing a wait; the
  plan could name the GUI entry (`gui/goggles.py _route_360`, screens video360/sim) and the item's real code site
  (`already_deployed` is Mac/Linux only; Windows has the [6/6] check).
