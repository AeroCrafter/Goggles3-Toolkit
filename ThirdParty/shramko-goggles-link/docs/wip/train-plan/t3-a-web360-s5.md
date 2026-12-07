# t3-a web360 stage 5 (lead chat 21): self-test of the two sites, daily CI job, delay notice

Worker file of `t3-a-web360.md` "Stages" row 5. Branch `t3-a-web360-s5` from `ddacba7`, worktree `C:/dev/ggl-wt/t3-a-s5`.

## Status
- [x] 1. `scripts/web360_selftest.py` + `tests/test_web360_selftest.py` (local page: pass, fail with the driver
  broken, blocked; DeoVR hook broken -> fallback with the plan's notice reported as `fail`)
- [x] 1b. live run on this PC (JSON and console lines below): both `pass`, exit 0
- [x] 2. `.github/workflows/web360-selftest.yml` + `tests/test_web360_selftest_workflow.py` (4 passed, 1 skipped:
  PyYAML not installed; text check of triggers, permissions, runner, pins as `ci.yml`, fail only on `fail`). The
  job does not open an issue (lead decision 1 of chat 18 asks for one; the brief forbids write permissions): a red
  scheduled run is the signal. Not run on GitHub (no push).
- [x] 3. delay notice: NO new line. `session.HONEST_LINE` (said once at the first `head tracking on`, guard
  `_honest_said`) is the plan's section 6 text word for word, with no number. What the user gets besides it is
  said by lines that already exist: prediction `web360 predict: head pose N ms ahead (...); P in the browser: raw
  pose` (predict.py), the key P in `KEYS_LINE` (`P raw pose / ahead`), 60 Hz: `monitor_notice` (below 59 Hz drawn)
  and the L5 display switch lines (display.py, not this worktree's file). Test
  `tests/test_web360_notice.py::test_delay_notice_once_per_session_not_per_reload`: two page reloads, the player
  found 3 times, HONEST_LINE once, right after the first `head tracking on`. NEG OK (session.py with the guard
  removed: fails). Not covered: a CDP connection loss (`_reconnect`) is not simulated; it runs the same `_engage`.
- [x] 4. `test_deovr_hook_broken_session_says_the_plans_fallback_notice`: `DeoVRDirect.locate` broken -> gyroscope
  adapter, `web360: DeoVR changed its player; head turns are slower until we update.` once, and the
  `direct hook NOT used ...; gyroscope path` line. NEG OK (session.py without the notice line: fails). Same check
  in the self-test (`test_fail_deovr_hook_broken_gives_the_plans_fallback_notice`).

## Decisions (worker)
- Harness, not product: YouTube's cookie question is pre-answered "Reject all" with Google's stored answer (SOCS
  cookie; the button's `.click()` and a trusted click did not close it in a headless browser here, two runs); the
  video is paused for a still picture; YouTube is redrawn while paused by a seek to the same time (a paused
  spherical video is not drawn again on a view change in a headless browser); the top quality is asked AFTER the
  measurement (at 7680 wide the paused picture never changed: 0 px for every step; at 1280 wide 187 px for 10 deg).
- DeoVR fallback (direct hook not used) = `fail` of the self-test with the notice checked: lead decision 1 of chat 18
  wants the daily job to learn of a DeoVR change before the users.
- Driver-off bound 0.05 deg (half the accuracy tolerance): paused live DeoVR moved 0.34 px = 0.020 deg in 0.5 s
  (its fading bar over the band); the local page and paused YouTube move 0.000.
- Delay = the session's own draw log (`session.PAGE_JS`, mark on the page clock, frame after use), 300 poses at 100 Hz.

## Live run on this PC
2026-12-04, Chrome/158.0.8127.37 headless, temporary profile, 0 processes left; JSON
`U:/Temp/goggles-video/main-pc/s5-21-live-final.json`, exit code 0. Console:
```
youtube: pass | adapter youtube | worst error 0.0111 deg | driver off 0.0 deg | quality 8K | draw p50/p95 22.3/27.5 ms | Chrome/158.0.8127.37
deovr: pass | adapter deovr-direct | worst error 0.0314 deg | driver off 0.0042 deg | quality 3840p | draw p50/p95 22.4/27.2 ms | Chrome/158.0.8127.37
```
Steps yaw 1, 5, 10, -5 and pitch 1, 5, -5 deg. YouTube measured at 1280x720 (then the product's quality call took
it to 8K); DeoVR direct hook self-check error -0.0027 deg, one attempt. Draw = 194 / 191 poses with a drawn frame,
headless frame 16.7 ms. Earlier runs of the same day while tuning: DeoVR driver off 0.020 and 0.153 deg (video not
yet paused), headless frame 33.3 ms (draw p95 44 ms): the draw number depends on the headless frame rate, it is
not the user's delay on the goggles.
Local-page tests: `tests/test_web360_selftest.py` 8 passed (one rerun alone after the hfov fix), workflow test
4 passed 1 skipped, `tests/test_web360_notice.py` 2 passed. Final run of the three files together at `bd41b4d`:
14 passed, 1 skipped (PyYAML) in 283 s (`U:/Temp/goggles-video/main-pc/s5-21-final.log`). The lane's other web360
test files were not run: no product file changed in this stage.

## Not verified
- DeoVR full screen in the headless browser: `fullscreen` false on deovr.com (true on the local page); the product
  engages DeoVR only in full screen, the self-test measures without it.
- The workflow on GitHub (no push): Chrome on `windows-2022`, YouTube from a US runner (other cookie or bot
  pages), run time.
- YouTube headless at 8K while paused: never redrawn (0 px); the self-test measures at the default quality.

## Requests
- Lead: lead decision 1 of chat 18 asks the daily job to open an issue on `fail`; that needs `issues: write`,
  which the brief forbids. Default: no issue, a red scheduled run.

## Cost notes
- s5 (chat 21): most turns went to the live sites in headless (YouTube cookie wall: 3 runs; paused 8K not redrawn:
  2 runs and a probe). Cheaper: one probe script that prints consent state, canvas change and shift per quality
  before writing the self-test.
