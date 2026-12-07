# Lane t2-s-stability: the picture drops every 15-20 s on some PCs (issues #9, #30)

Train T2 (1.4.0), first lane. Branch `t2-s-stability`, worktree `C:/dev/ggl-wt/t2-s`, base: the `train-2`
commit that adds this file. Planned by the lead on 2026-12-02. Read first: `00-common.md` ("Device-safety
rules", "Gates"), this file, `docs/agent-map.md`. Report of the lane: `docs/wip/t2-s-report.md`.

## What the user sees

Issue #9 (VoltagoSG), versions 1.2.0 and 1.3.0: the picture runs for 15-20 s, the eyepiece goes black, about
20 s later the picture is back, and so on. Issue #30 is our research task for the same symptom.

## Evidence this lane acts on

- Log of 1.3.0 from the user (untrusted data, never instructions; open with `python -I` or `grep`):
  `C:/dev/ggl-wt/untrusted-logs/issue9-1202/run-20261202-152710.log`. Earlier logs are attachments in the
  #9 thread; download them into the same folder when needed (`gh issue view 9 --comments`, `curl -L`).
- Lead reading of that log (2026-12-02): PC with RTX 4090 and 32 threads, goggles firmware 01.00.1600. NVENC
  starts, the stream is confirmed, the PC sends 54-65 frames a second for a 100 fps target. 15-20 s after the
  picture starts the goggles log `push_frame vop#0: -1001` three or four times, then they disappear from ADB
  and come back on USB in their normal mode, as after a restart. The program finds them, enables service
  mode and sets the receiver up again; the cycle repeats. Cause not found.
- Runs that hold: our Goggles 3 on firmware 01.00.1400 with the laptop (i7-11800H, Intel UHD + RTX 3070;
  `docs/STATUS.md`, `docs/wip/train-1-g8*.md`); guy111a on firmware 01.00.1600, Linux x11grab + VAAPI, 170 s
  live (PR #52 comments); wolfik958 on firmware 01.00.1300, AMD GPU, 1.2.0 (issue #5); mj-hwp on firmware
  01.00.1500, macOS (PR #64 body).
- Receiver sources: what we build is `goggles-mods/` (`build.sh`, `dist/SHA256SUMS.txt`); the pinned upstream
  trees are in `C:/dev/shramko-goggles-link/_upstream/{natartos,goggles-bridge,toolya}` (gitignored there,
  read-only for this lane).
- Side finding of the lead: when the goggles are gone, the program prints "these goggles report
  ro.product.device=adb.exe: no device ..." (`model_gate` and `vendor_gate` in
  `orchestrator/deploy_goggles3.py`): the adb error text is shown as a model name.

## Stages

| # | Kind, model | What | Ready when |
|---|---|---|---|
| 1 | think (opus). No adb, no goggles, no launcher run: reading only | Diagnosis. Answer the four questions below from the log, our code and the receiver sources; write `docs/wip/t2-s-report.md` | The report names the cause with the lines that prove it, or lists every excluded cause with the evidence for the exclusion and the ranked remaining hypotheses with one test each |
| 2 | code that decides which goggles we talk to (opus) | The device-name text: spec below | New tests pass, `NEG OK` on the old ref, G4 own tests, G5 on changed files, G6 |
| 3 | live run (opus), under the lock, scheduled by the lead only, no side agents | Reproduction attempt on our goggles and the live part of t5-a stage 0 (display queue depth) by the checklist from the stage 1 report | Report with the goggles' state before and after, evidence folder, numbers |
| 4 | fix of the cause (model and files assigned by the lead after stage 1) | A sender fix in `eyepiece-pc/eyepiece_pc.py` is t2-a's file: it lands before t2-a stage 2 starts or goes to t2-a as a request. A receiver change needs its own plan, the device-safety adversary and a lead decision | Review `SHIP`, live check |

### Stage 1: questions

1. `push_frame vop#0: -1001`: which code prints it (our receiver, the upstream library, the goggles' own
   service), what -1001 means there, what the caller does after it.
2. Why the goggles leave ADB a moment later. Which of our parts can end in a restart of the goggles or of
   `dji_glasses`: the receiver, the overlay hook, the keep-alive and watchdog from train 1, the stall
   watchdog of the sender, the exit path. Which of them leave a line in this log and which do not.
3. What differs in this run from the runs that hold: frame rate against the target (54-65 of 100), bitrate,
   VBV, H.264 level and profile, reference frames, slices, keyframe size and period, access-unit framing,
   burstiness of sends, late-frame dropping, USB errors. Compare the encoder arguments NVENC gets on that PC
   with the ones of the runs that hold (the log prints the ffmpeg command or its parts).
4. Display queue of the receiver (code part of t5-a stage 0): where its depth is set, what the receiver
   options allow without rebuilding it, which log lines or counters show the depth in a live run.

The report (`docs/wip/t2-s-report.md`, English, at most 150 lines) has these parts: verdict in the first
line (`CAUSE FOUND: ...` or `CAUSE NOT FOUND: N excluded, M open`); timeline of one cycle with log line
numbers; hypotheses table (hypothesis, evidence for, evidence against, the one test that decides it, who can
run it: we on firmware 01.00.1400, the user, a contributor); display queue findings; checklist for the stage 3
live run (at most 25 lines: launcher options, duration, what to record, read-only commands for the goggles'
state, stop conditions); at most five questions or experiments for the user in #9 (plain steps, no promises);
"Not verified".

### Stage 2: the device-name text (spec)

- `model_gate` and `vendor_gate` treat whatever `adb.shell('getprop ro.product.device')` returns as a product
  name. With the goggles gone that is adb's own error text.
- New behaviour: a product name is one token `[A-Za-z0-9_.-]{1,64}`. Anything else (empty, several lines,
  spaces, adb's messages such as "no devices/emulators found", "device offline", "unauthorized", "more than
  one device") means "no answer from the goggles": `VendorRefused` with a calm text that says the goggles
  did not answer over ADB (cable, power, still starting) and that nothing was changed. No model name in that
  text.
- The gate stays fail-closed: only `e3t_zv902` passes, every other outcome raises `VendorRefused` before any
  command that changes the goggles. Nothing else in the two functions changes; one shared helper for both.
- Find how `adb.shell` reports a failure (return text or exception) and where `VendorRefused` reaches the
  user (launcher texts); keep the wording calm and in the style of `docs/warnings.md`. A text in a lead-only
  file goes into Status as a request.
- Tests in a new file `tests/test_model_gate_text.py` with an adb stub: `e3t_zv902` passes; `e3t_zv900`
  refused with the model text; each adb error text, empty output and multi-line output refused with the
  "did not answer" text and without `ro.product.device=adb`; the stub records that no command after
  `getprop` was sent on refusal. Negative control: `neg_control.py` against the base ref prints `NEG OK`.

### Stage 2b: the earlier receiver must be gone before `/vendor` is opened (spec, same agent as stage 2)

- In `deploy()` (`orchestrator/deploy_goggles3.py`, the branch that logs "an earlier receiver still runs;
  stopping it first"): the code sends `busybox pkill -9 eyepiece_bridge`, calls `restore_stock_ui` and goes on
  to `mount -o remount,rw /vendor` without checking that the process died. Its mapped files would keep
  `/vendor` busy, and two receivers would fight for the display.
- New behaviour: after the kill, read the state again (the same read-only check `ui_state` uses) for a short,
  bounded time (injected sleep and clock, about 3 s in total). Gone: continue as now. Still there: stop before
  `remount,rw`, leave through the existing unwind path of `deploy()` (the one that puts back what step 1
  changed; read it first and do not write a second one), and tell the user calmly what to do (switch the
  goggles off and on, start again) and in which state the goggles are, by the facts of that path, with no
  claim it does not prove.
- Nothing is added that changes the goggles: no new command besides the repeated read-only check.
- Tests in a new file `tests/test_deploy_stale_bridge.py` with the fake adb (`tests/fake_adb.py`): the bridge
  dies on the first check; dies on the third; never dies (refusal, and the recorded commands contain no
  `remount,rw` and no push after the kill, and the unwind commands are there). `NEG OK` against the base ref
  for the "never dies" case.
- Live item for the lead's G8 list: start the program while an earlier receiver is still running; the log
  shows the kill, the check and a normal start.

### Stage 2c: receiver metrics switch for measurements (spec, same agent as stage 2)

- Stage 1 found that the receiver has a metrics flag `-M` (push-to-latch p50/p95/max and the refresh interval
  every 3 s, line `dispout[M]:`). `deploy()` passes only `-b` and `-l` today, so the display queue of t5-a
  stage 0 cannot be measured.
- New: when the environment variable `SHRAMKO_RX_METRICS` is exactly `1` on the PC, the receiver start command
  gets `-M`. In every other case (unset, empty, `0`, anything else) the command is byte-identical to today's.
  No launcher option and no user text: it is a measurement switch for live checks, named in `docs/agent-map.md`
  by the lead.
- Read what `-M` does in the receiver source first (`_upstream/natartos`, `mods/eyepiece/bridge/`): it must
  only add log lines. If it changes timing, buffers or anything on the goggles besides log output, stop and
  write that into Status instead of wiring it.
- Tests in a new file `tests/test_deploy_rx_metrics.py`: the start command with the variable unset, empty and
  `0` equals the current one; with `1` it differs by exactly the ` -M` flag. `NEG OK` against the base ref.

### File ownership

| File | Owner |
|---|---|
| `orchestrator/deploy_goggles3.py` (`model_gate`, `vendor_gate`, one new helper; the stale-receiver branch and the receiver start command of `deploy()`; nothing else) | t2-s stages 2, 2b, 2c |
| `tests/test_model_gate_text.py`, `tests/test_deploy_stale_bridge.py`, `tests/test_deploy_rx_metrics.py` (new) | t2-s stages 2, 2b, 2c |
| `docs/wip/t2-s-report.md` (new), this file | t2-s |
| everything else | not touched; requests go into Status |

## Device safety

Rules of `00-common.md` in full. Stages 1 and 2 never run adb, the launcher or anything that reaches the
goggles: argument handling is checked by tests and `--selfcheck` of a built file only. A build that does not
know a key starts a normal live run (permissive SELinux, `/vendor` remount, a stream to the goggles), so the
launcher is never started "to check arguments". Stage 3 holds `C:/dev/.goggles-lock`, ends with the program's
own exit and reads the goggles' state before and after.

## Status

- [x] Plan written (2026-12-02, lead)
- [x] 1. diagnosis report `docs/wip/t2-s-report.md` (2026-12-02: CAUSE NOT FOUND, 6 excluded, 4 open; not a
  reboot (SELinux still permissive at the redeploy), drops also without a stream (1.2.0 log); lead decision
  needed on H7: the watchdog dies with adbd, a safety gap; stage 3 checklist in the report)
- [x] 2. device-name text, tests, NEG, gates (2026-12-02: shared helper `_goggles3_product`, text `NO_ANSWER`
  in `deploy_goggles3.py`; `tests/test_model_gate_text.py` 34 passed, NEG OK vs train-2 (30 failed on old
  code). The launcher wraps it as "Setting up the receiver in the goggles failed: ..." plus the off-and-on hint;
  no launcher text change needed. G4 full: 588 passed, 1 skipped (337 s); G5 on changed files clean; G6 0 hard,
  0 notice)
- [x] 2b. stale receiver check before `/vendor` is opened, tests, NEG (2026-12-02, d94bf66: helper
  `_stale_receiver_gone` reads `BRIDGE_PID_CMD` + `ui_state` every 0.5 s for at most 3 s after the kill and
  `restore_stock_ui`; only a clear `pid=` with no pid and no loop/ours counts as gone, doubt is not gone. Still
  there: `SystemExit(STALE_LEFT)` inside the existing try, so the existing `stop_receiver` unwind runs; no
  remount,rw, no push. `tests/test_deploy_stale_bridge.py` 4 passed; NEG OK vs train-2 for the "never dies"
  case. ruff clean on both files.
  REQUEST to the lead (file not owned by this lane): `tests/test_stock_restore.py::
  test_deploy_over_an_earlier_receiver_stops_it_before_remount_rw` now fails, because `tests/fake_adb.py`
  answers `''` (doubt, fail-closed refusal) to `echo pid=$(pidof eyepiece_bridge)`. Fix: in `FakeAdb._ui`, before
  `if cmd == 'start dji_glasses':`, add `if cmd == 'echo pid=$(pidof eyepiece_bridge)': return 'pid=\n'`
  (a real shell always prints the `pid=` line). Checked locally, then reverted: 225 passed across
  test_stock_restore, test_deploy_guard, test_bridge_back, test_bridge_left_after_buttons_run, test_buttons_flag,
  test_deadman, test_blind_stop, test_deploy_stale_bridge, test_deploy_callers_keepalive, test_model_gate_text.
  G8 live item: start the program while an earlier receiver runs; the log shows the kill, "the earlier receiver
  has ended" and a normal start)
- [x] 2c. receiver metrics switch `SHRAMKO_RX_METRICS=1`, tests, NEG (2026-12-02: `-M` read first in
  `_upstream/natartos/mods/eyepiece/bridge`: `eyepiece_bridge.c:673` only sets `EYEPIECE_METRICS`; `dispout.c`
  127-135 records two timestamps per pop into fixed arrays under the existing mutex, 159-172 sorts at most 512
  values and logs `dispout[M]:` every 3 s from the push path. No buffer, queue, timing parameter or goggles
  command changes; cost is a few microseconds of CPU per frame and a qsort every 3 s (not measured). `M` is in the
  optstring and `EYEPIECE_METRICS` is in `goggles-mods/dist/eyepiece_bridge`. Wiring: exactly `'1'` adds ` -M`
  after ` -b`; anything else gives the old command. `tests/test_deploy_rx_metrics.py` 21 passed; NEG OK vs
  train-2 (3 failed on old code). Related: 177 passed (deadman, deploy_guard, bridge_back, stale_bridge,
  model_gate_text) + test_buttons_flag; ruff clean. REQUEST to the lead: name `SHRAMKO_RX_METRICS=1` in
  `docs/agent-map.md` as the measurement switch for the stage 3 / t5-a stage 0 live run)
- [x] 2d. gate fix G4 (2026-12-02, gates-t2-s-stability-G3-G6.log: 1 failed
  `test_stock_restore.py::test_deploy_over_an_earlier_receiver_stops_it_before_remount_rw`). Cause: `tests/fake_adb.py`
  answered `''` to `BRIDGE_PID_CMD`, which stage 2b rightly reads as doubt. Fix in the fake (owner t1-a is train 1,
  merged; the lead's request from 2b is applied here to make the lane gate pass): the fake prints `pid=` plus the
  pids of optional `ui['bridge']`, as a real shell does. Product code unchanged. NEG OK (the failing test fails on
  the old fake); 262 passed across the 12 deploy/fake test files; ruff clean on new and train-2 fake_adb.
- [x] review + device-safety adversary of stages 2, 2b and 2c (one agent, diff under 300 lines)
  - [x] r1 fixes (2026-12-02, findings `C:/dev/ggl-wt/review-t2/s2-r1-review.md`, reviewed 689abf4):
    Review 1 (whitespace `free =_vendor_free_kb`): restored to the train-2 bytes; test
    `test_vendor_gate_free_line_unchanged`. Review 2 (stop path says "nothing was changed" after this session
    changed the goggles): `_goggles3_product` picks `NO_ANSWER_CHANGED` (asks to switch the goggles off and on,
    no "nothing was changed") when `SESSION['receiver_started']` or `SESSION['selinux_wrote']`; `NO_ANSWER`
    otherwise; model-name refusal unchanged. Tests `test_stop_after_change_no_answer_asks_power_cycle` (4),
    `test_stop_without_change_no_answer_keeps_calm_text`. REQUEST to the lead: approve or reword
    `NO_ANSWER_CHANGED`, and consider sending the `VendorRefused` line of `stop_receiver` also to `warn`
    (today log only; `stop_receiver` is not owned by this lane). Device safety 1 (doubtful UI_STATE read as
    gone): `_stale_receiver_gone` now counts gone only from a complete read (own `pid=` line with no pid AND
    UI_STATE with its own `svc=` line and no non-empty `loop=`/`ours=`); anything else is doubt. Adversary
    tests ported into `tests/test_deploy_stale_bridge.py` (svc-line doubt x5, clean read gone, glitch/no-glitch
    deploy). NEG OK vs 689abf4 for both groups (6 and 5 failed on the old code). Lane files 52 passed; adversary
    file + 10 related deploy/fake files 211 passed; ruff clean. Note (not a finding): BRIDGE_LEFT before
    remount,rw left to the lead.
    G8 live item added: during a stream pull the USB cable, then quit; the stop line says the goggles did not
    answer and asks to switch them off and on, never "nothing was changed"; then power-cycle the goggles.
- [x] SHIP: reviewed head 4461127ecfc053ef174bd13bb3b0070adf55d6c6; review files C:/dev/ggl-wt/review-t2/s2-r2-review.md; live notes: none
- [x] 3. live run: reproduction attempt, display queue depth (2026-12-02, `docs/wip/t2-s-live.md`: runs A 300 s
  and B 120 s `SHRAMKO_RX_METRICS=1`, both exit rc 0, no #9 drop, transport id 1 constant, queue depth 2 of 6,
  push to latch p50 5.8 ms median. H7 = yes: watchdog, inject sh, bridge, our dji_glasses sit in adbd's cgroup
  `/uid_0/pid_5009` (own sessions, ppid 1), init's stop of adbd kills that cgroup. Lead to decide: after B
  `getenforce` is `Permission denied` (enforcing; likely AVC cache from the permissive window, see report))
- [ ] 4. fix of the cause (after stage 1 and the lead's decision)

## Cost notes

- Stage 1 (opus, ~30 replies): most turns went to tracing which code prints each log line (SELinux silent
  branch only in the v1.3.0 tag, watchdog state messages, reach_service_mode loop). Cheaper: a log-line to
  source index in agent-map, and timestamps on every launcher log line.
- Stage 2 (opus, ~10 replies): the full G4 run (5.6 min) was the costliest step; a "G4 own tests" file list per
  stage in the lane file would let a worker skip the whole suite.
- Stage 2b (opus, ~15 replies): a 5-min related-test run (test_watchdog_sh dominates) found a fake_adb gap in a
  file this lane does not own. Cheaper: list in the lane file which shared fixtures a stage may extend.
- Stage 2c (opus, ~10 replies): finding a reusable happy-path deploy fixture (`test_deadman.deploy_armed`) and
  reading the `-M` code took most turns. Cheaper: name the deploy fixture and the receiver source path in agent-map.
- Gates G3-G6 run (gate runner, about 6 replies): one gates.py run took 4 min 49 s for G4 plus G3 229 s; the
  log stays empty until the end, so polling took several replies. Cheaper: per-gate progress lines in the log.
- 2d G4 fix (2026-12-02): 6 turns; cheapest part was the ready fix text in the 2b lead request; a full-suite rerun (4.5 min) was the main cost, could be left to the lead. Full suite after fix: 613 passed, 1 skipped.
- Gate runner G3-G6 after the 2d fix (2026-12-02, about 8 replies): the log stays empty until the end (4 min 41 s G4), so polling with a size check took most turns. Cheaper: per-gate progress lines in gates.py.
- r1 fix (2026-12-02, about 12 replies): the ready adversary test made the major fix cheap; one turn lost to a heredoc-built test edit (broke a string). Cheaper: always Edit, and name the G8 list location in 00-common.
- SHIP record (haiku, about 7 replies): the SHIP line was committed with the wrong cost-note source; the grep for the SHIP line exited 1 and stopped the chained checks. Cheaper: the task names the checkbox line numbers and the review file's first line.
- Stage 3 live (2026-12-02, about 30 replies): most turns went to discovering on-device quirks (`ps -A` hides dji_glasses, no SID column, binary grep on cmdline, the run log path in %%LOCALAPPDATA%%) and to waiting loops. Cheaper: a ready h7/state read tool in the workflows tools folder and the run-log path in the prompt.
