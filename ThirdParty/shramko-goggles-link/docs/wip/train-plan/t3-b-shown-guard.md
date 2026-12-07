# Lane t3-b-shown-guard: the picture stops after it was confirmed and nobody notices (issue #76)

Train 3 (after 1.4.0). Branch `t3-b-shown-guard`, worktree `C:/dev/ggl-wt/t3-b`, base: the `train-3` commit that
adds this file. Planned 2026-12-03 (planner of chat 18) from `C:/dev/ggl-wt/review-t2/sim17-diagnosis.md`, section
"Protection lane" (there named `t2-x-shown-guard`) and the diagnosis above it. Read first: `t3-00-common.md`,
`00-common.md` ("Device-safety rules", "Gates"), this file, `docs/agent-map.md`.

DEVIATION: the owner asked why a version that freezes the goggles with simulators went out and which checks were
missing, and that the check skills keep improving. This lane does not answer the "which checks" part: that answer is
the vault file `.claude/skills/goggles/references/checks.md` (written 2026-12-03, journal rows of #76). This lane also
does not fix the cause (the trigger is unknown, sim17-diagnosis C1-C3): it makes the program notice a stopped picture
and give the goggles back. The source plan's item 1 says "EP_OP_QUIT": no sender code sends it today
(`eyepiece-pc/ep_protocol.py:34` defines it, `eyepiece_pc.py` never uses it), so stage 1 ends the session through the
existing stop path instead; sending EP_OP_QUIT is a new command to the receiver and waits for stage 3's adversary read.

## Owner requirement

Brief, 2026-12-03 about 18:50 (`Бриф Андрія — Shramko Goggles Link (дословно).md`, lines 630-634), the relevant part:

> Также я заглянул на Git, и там пользователи ругаются, что почему-то новая версия зависает на очках, когда они
> какие-то симуляторы включают. Почему ты выпустил версию, в которой такие баги? Какие проверки ты не продумал? Какие
> проверки нужно продумать, чтобы не повторялись больше подобные ситуации с выпущенным на рынок новой версией
> продукта? Скиллы этих проверок всегда должны совершенствоваться, дорабатываться так, чтобы на нужных этапах
> использовать нужные проверки и на финальном этапе использовать финальные проверки, чтобы минимизировать выпуск
> испорченных и поломанных версий.

English: "I also looked at Git, and users complain there that for some reason the new version freezes on the goggles
when they start some simulators. Why did you release a version with such bugs? Which checks did you not think
through? Which checks must be thought through so that such situations with a new product version released to the
market do not repeat? The skills of these checks must always be improved and refined, so that the right checks are
used at the right stages and the final checks at the final stage, to minimise releasing spoiled and broken versions."

Issue #76 (igoromelchuk997 and an Instagram user). How this lane serves it: after the first confirmed picture the
program checks that the goggles keep showing frames; when they stop, it says so, tries once more and then gives the
goggles back by itself instead of streaming into a frozen screen; the tests that would have caught #76 become part of G4.

## Status

- [ ] Plan written (2026-12-03, planner chat 18)
- [x] 1. sender guard: stopped picture after READY (code, tests, NEG), 2026-12-04, commit `7bbe4eb` ("t3-b stage 1:
  sender guard") on `t3-b-shown-guard`. Code: `eyepiece_pc.py` `PictureStopped`, `PICTURE_STOPPED_TEXT`, `SHOWN_STALL_S`,
  `SHOWN_BACK_S`, `PICTURE_STOPPED`, `PICTURE_NOT_BACK`; guard in `session` (timer starts at the first frame sent
  after `shown` last grew; reset while paused: health, idle, `player.paused` of the 360 player; off before
  `confirmed`; the retry session gets `args.shown_back_s`); one retry per run in `_stream_one` (`total['picture_stops']`,
  `total['picture_back']`). Stats line format of C1 unchanged. Tests: `tests/test_shown_guard.py` 6 passed (a with
  the shipped 5 s/10 s numbers, a2 second stop, b gap+burst at SHOWN_STALL_S=2, c health pause then resume, c2 360
  player pause, d before confirmation = blind); with `test_sender_stall`, `test_au_framing`, `test_step_policy`,
  `test_deadman`, `test_play360_args`: 101 passed; other tests that drive `session`/`_stream_one`
  (`test_latency_stats`, `test_play360_fix1/2/3`, `test_resume_after_pause`, `test_sender_wiring`,
  `test_x264_stream`): 45 passed. NEG vs `origin/train-3` (= 79be78b for this file):
  `NEG OK: the test failed on the old code (exit 1); files restored.` (a, a2 fail; b, c, c2, d pass there by design).
  Mutation controls: b fails with the timer counted from the last `shown` growth; c, c2 fail without the pause reset;
  c2, d fail without the confirmation check. `ruff check` on both files: all passed. Not run: G1-G9, live (not
  confirmed on goggles).
- [x] 2. keep-alive marks progress only when `shown` grew (deadman helper, tests, NEG; launcher wiring = request R-b1
  to t3-d), 2026-12-04, commit `37e6890` ("t3-b stage 2: keep-alive only on progress"). Code: `orchestrator/deadman.py`
  `stats_progress`, `ShownProgress`, `reset_stats_progress`, `stats_marking`; `run_stream` (Mac, Linux, CLI entry
  points, file of this lane) now wraps `on_stats` with `stats_marking` instead of `marking`. Rules: section "Stage 2"
  below. Tests: `tests/test_deadman_progress.py` 37 passed (real line of live76/sim1; flat, growing, first line 0,
  reconnect, backwards, pauses health/idle/True, 360 pause/end, 16 non-counter line kinds of the code and the run logs,
  6 malformed inputs, keep-alive lapse after 48 s of flat lines with a fake clock, `run_stream`); with
  `tests/test_deploy_callers_keepalive.py`: 41 passed; `tests/test_deadman.py` + `tests/test_shown_guard.py`: 52
  passed. NEG vs `7bbe4eb`: `NEG OK: the test failed on the old code (exit 1); files restored.` (old code has no
  helper: errors). Mutation control "today's behaviour" (`ShownProgress.__call__` always True): 29 failed, 8 passed
  (the 8 = growing counter, 6 malformed, helper does not touch the keep-alive). `ruff check` on both files: all
  passed. Not run: G1-G9, live (not confirmed on goggles); the launcher still marks every stats line until R-b1.
- [x] review r1 HOLD -> fixes (2026-12-04, commit `20430fc` (all three fixes in one commit); findings
  `C:/dev/ggl-wt/review-19/t3b-review-r1.md`). Major 1 + major 2 + minor fixed in `eyepiece_pc.py` (rules: section
  "Stage 1, after review r1"). Tests: `tests/test_shown_guard_adversary.py` (F1, F1b, F2, F2b, e) + `test_shown_guard`:
  11 passed; `test_deadman_progress`, `test_deadman`, `test_sender_stall`, `test_au_framing`, `test_step_policy`,
  `test_play360_args`, `test_latency_stats`, `test_play360_fix1/2/3`, `test_resume_after_pause`, `test_sender_wiring`,
  `test_x264_stream`: 177 passed. NEG vs `0f0ce41` (file `eyepiece-pc/eyepiece_pc.py`, test the adversary file):
  `NEG OK: the test failed on the old code (exit 1); files restored.` (5 failed there). `ruff check`: all passed.
  Not run: G1-G9, live (not confirmed on goggles); launcher part of R-b1 still open (t3-d).
- [x] review r2 HOLD -> state machine (2026-12-04, commit `7f67914`; findings
  `C:/dev/ggl-wt/review-19/t3b-review-r2.md`). Majors A, B and the minor (cause logged) fixed by the state machine
  (section "Stage 1, state machine"). `SHOWN_GAP_S` removed; test e kept (passes by the evidence-window rule), no
  test asserted the gap restart itself. Tests: `test_shown_guard_states` (24 rows scripted + 3 rows real session),
  r2 adversary G1, G2, G3 copied into `test_shown_guard_adversary` (G1's `sent >= 200` relaxed to `> 90`: it held
  only while the guard never fired; the reviewer's own file fails there only, `(50, 150)`), deadman retry test
  (`picture stopped:` moved out of NO_COUNTER, now False): lane 78 passed; reviewer's r2 file G2, G3 pass. Sender
  tests (`test_sender_stall`, `test_deadman`, `test_play360_args`, `test_latency_stats`, `test_play360_fix1/2/3`,
  `test_resume_after_pause`, `test_sender_wiring`, `test_x264_stream`, `test_au_framing`, `test_step_policy`,
  `test_deploy_callers_keepalive`): 144 passed. NEG vs `7693dc7` (both code files): `NEG OK: the test failed on the
  old code (exit 1); files restored.` (30 failed, 6 passed there). `ruff check`: all passed. Not run: live (not
  confirmed on goggles); R-b1 parts 1-4 (launcher, t3-d).
- [x] review r3 SHIP; minors R1-R3 closed (2026-12-04, this commit; `C:/dev/ggl-wt/review-19/t3b-review-r3.md`).
  R1: RETRY -> RECOVERED only on `args.picture_back` set next to the `picture back:` print; `deadman.run_stream`
  resets per run (already at 0e70c0b, now tested); launcher reset before every `eyepiece_pc.run` added to R-b1 part 2
  item 2 with its t3-d test. R2: exception after `picture back:` re-raised as itself. R3: R-b1 part 2 text and counts
  fixed; reviewer's live list copied (Live scenario 6-10). Tests: lane + sender 17 files 226 passed; ruff all passed.
  NEG vs 0e70c0b (`eyepiece_pc.py`): R1 rows `NEG OK` (2 failed), R2 test `NEG OK` (1 failed). Clean-helper test:
  `NEG ERROR` vs 0e70c0b (deadman.py unchanged: the reset was already there); mutation `reset_stats_progress` = no-op
  -> 1 failed. Not run: live (not confirmed on goggles); R-b1 (t3-d).
- [ ] 3a. device-safety adversary read of stage 3 (watchdog change, EP_OP_QUIT) before any code
- [ ] 3. watchdog: receiver that survives `kill -9` is named and reported (only after 3a SHIP and the lead's decision)
- [ ] review + device-safety adversary of stages 1, 2 (and 3 if done): `SHIP`/`HOLD`
- [ ] live scenario (lead, under the lock)

## Entry points (verified with `grep -n` on `origin/main` 79be78b, 2026-12-03)

| What | Where |
|---|---|
| Stream loop of one connection; `confirmed` set when `shown >= 30` | `eyepiece-pc/eyepiece_pc.py` `session` (1468), `confirmed = True` (1705), blind rule before confirmation (1707-1708) |
| 3 s stats line printed whatever `shown` does | `eyepiece_pc.py` 1712-1715 (`line = ("send %5.1f fps avg ...`), `stats_tail` (1175) |
| `shown` counted from EP_FRAME acks | `eyepiece_pc.py` `reader_loop` (1123), `stats['shown'] += 1` (1152) |
| Restart reasons inside a session (encoder stall, step-down, no keyframe) | `eyepiece_pc.py` 1627-1678; `STALL_S` (650) |
| Per-run loop over sessions, reasons `blind`/`restart` | `eyepiece_pc.py` `_stream_one` (1991), 2010-2050 |
| Exceptions the launcher catches | `eyepiece_pc.py` `StreamError` (97), `GogglesLost` (101); launcher `stream_rounds` (1320) |
| Keep-alive progress | `orchestrator/deadman.py` `progress` (105), `marking` (113), `KeepAlive` (134); launcher `_progress` (99), `on_stats` (1282), `args.on_progress` (1304) |
| Watchdog kill of the receiver, "did not end" warning | `goggles-mods/dist/natartos_watchdog.sh` `act()` (about 190-205: `pkill -9`, warning at 201); "never act while frames flow" (385) |
| PC reading the watchdog state at the stop | `orchestrator/deploy_goggles3.py` `stop_by_watchdog` (1239), `BRIDGE_LEFT` (1171), `report_bridge_left` (1220) |
| Fake receiver socket and fake ffmpeg | `tests/test_sender_stall.py` `Receiver` (18), `run_session` (68); `tests/fake_ffmpeg_d1.py`; `tests/watchdog_harness.py`, `tests/test_watchdog_sh.py` |
| `EP_OP_QUIT` (defined, not sent by the sender) | `eyepiece-pc/ep_protocol.py:34` |

## Stages

| # | Kind, model | What | Ready when |
|---|---|---|---|
| 1 | code that decides when a stream to the goggles ends (opus) | Sender guard, spec below | Tests of stage 1 pass, `NEG OK` on 79be78b, G4 own tests, G5 on changed files, G6 |
| 2 | code on the keep-alive path (opus) | Keep-alive helper, spec below | Same as stage 1 |
| 3a | adversary read (opus), no code | Read the receiver's EP_OP_QUIT handling in `_upstream/natartos/mods/eyepiece/bridge` and the stage 3 watchdog change; verdict `SHIP`/`HOLD` with findings | Findings file `C:/dev/ggl-wt/review-18/t3b-3a-adversary.md` |
| 3 | goggles-side script (opus), only after 3a `SHIP` and the lead's decision (it changes a pushed file and `SHA256SUMS.txt`) | Watchdog names a receiver that survives `kill -9` | Tests pass, NEG OK, SHA-256 line updated by the build path, adversary re-read of the diff |

### Stage 1: sender guard (sim17 "Protection lane" item 1)

In `session` after `confirmed`: when not paused, `sent` grew and `shown` did not grow for `SHOWN_STALL_S = 5.0` s,
print one stats line `picture stopped: the goggles showed no new frame for 5 s while the PC kept sending` and end the
session with `result['reason'] = 'restart'`, `result['err'] = 'picture stopped'` (new connection = resync on an IDR,
the same path as an encoder restart). `_stream_one` counts these per run: if the next session does not reach
`shown` growth within `SHOWN_BACK_S = 10.0` s, raise a new `PictureStopped(StreamError)` with a plain text (the goggles
stopped showing the picture; the program stops the stream so they return to their own screen; if they do not, switch
them off and on). No reconnect loop: one retry per run. The guard never fires while `paused`, in the 360 player's own
pause, or before `confirmed` (the `blind` rule covers that). Until request R-b1 is wired by t3-d, `PictureStopped`
reaches the launcher's `StreamError` branch: the run ends through `stop_once` (the checked stop of today) with the
right first line and the old "could not encode" second line; safe, wording fixed by R-b1.

### Stage 1, state machine (review r2, 2026-12-04; replaces the r1 patch rules below)

1. Detection (`session`, after `confirmed`, never while paused): `unshown_since` = send time of the FIRST frame not
   shown yet; cleared only when `shown` grows or a pause begins; a gap in sending never moves it (`SHOWN_GAP_S` gone).
2. Fires when `now - unshown_since >= SHOWN_STALL_S` (5 s) AND an unshown frame sent between `SHOWN_ACK_S` (1 s) and
   `SHOWN_STALL_S` ago exists; evaluated at each sent frame. Lines `picture stopped: ...`, err `picture stopped`.
3. Run state `total['picture_state']` (+ `total['picture_stop_at']`), across sessions and encoders of one run.
4. NORMAL + stop: log `Connecting once more...`, `picture_stop_at` = detection time, RETRY, one new connection.
5. RETRY succeeds only when the retry session reaches the confirmed picture (`shown >= 30`) before
   `stop + SHOWN_BACK_S` (10 s, a pause does not extend it); the session then prints `picture back: ...` -> RECOVERED.
   (r3, R1) The promotion and the line are one event: `session` sets `args.picture_back = True` next to the print,
   `_stream_one` promotes only on that flag (reset before each session), never on a `shown` count. 30 acked and the
   connection closed before the print: no line, no promotion, `PictureStopped`. (r3, R2) An exception from a retry
   session after its `picture back:` line -> RECOVERED and re-raised as itself (its own cause, no "did not come back").
6. RETRY, any other end (lost, any restart, blind, ended, `picture not back`, any exception) -> log `The picture did
   not come back after the retry (<reason or exception type>: <first line>)` -> `PictureStopped`. Pass through:
   KeyboardInterrupt, `player quit`, `probe done`, `--frames`.
7. RECOVERED: guard armed again; a second stop -> `PictureStopped` at once; other ends are handled as before.
8. Keep-alive (`deadman.ShownProgress`): from a `picture stopped:` line (False) to `picture back:` (True) only
   `shown` growth is progress; other lines (restart reasons, paused, malformed) are False. Launcher lines: R-b1 part 2, item 4.
9. Deviation from the lead's spec, item 2: "an unshown frame sent at least 1 s ago" alone is always the first unshown
   frame itself; the lower bound (not older than `SHOWN_STALL_S`) keeps r1 test e green; allowance `min(1 s, window/2)`.
10. Tests: `tests/test_shown_guard_states.py` (24 rows `_stream_one` with a scripted session + 3 rows real session).

### Stage 1, after review r1 (2026-12-04; superseded by the state machine above)

- Major 1 rule: after a picture stop (`total['picture_back']`), the retry session ending with `shown == 0` for ANY
  reason (`lost`, `blind`, `encoder stalled` or any other restart, `ended`, `picture not back`) raises
  `PictureStopped`, checked before the `lost` branch; an exception out of that session (`GogglesLost` of a failed
  `create_connection`, a `StreamError` of the encoder, anything else) is re-raised as `PictureStopped` (`from e`).
  So `_stream_one` never raises `GogglesLost` after a picture stop and the launcher never redeploys for it.
- Major 2 rule: the `SHOWN_BACK_S` window counts from the picture stop (`total['picture_stop_at']`, passed as
  `args.shown_back_from`), not from the retry session's start; pauses (health, idle, 360 pause) still extend it.
  With major 1 there is at most ONE new connection per run after a picture stop: an encoder stall inside the retry
  ends the run instead of opening a fresh window. A retry that shows a frame clears the state (`picture_back False`);
  a second picture stop in the run then ends it (`picture_stops > 1`).
- Keep-alive during the retry (decided r1): restart lines (`encoder stalled: ...`, `picture stopped: ...`) have no
  `shown N dropped` counter, so `deadman.stats_progress` keeps answering True for them (unchanged: the launcher's own
  `log` lines of a restart mark progress anyway, and False on the restart of a healthy stream risks the flight). The
  bound comes from the sender: after a picture stop the run ends within `SHOWN_BACK_S` (or the retry's first
  restart), so the lines that feed the keep-alive after the stop are finite. Test F2: at most 3 such lines, run ends
  under 8 s with the test numbers. Known limit (not this lane): restart loops with no picture stop involved (an
  encoder that stalls every 5 s before any frame) still feed the keep-alive through their restart lines, as before.
- Minor rule: a gap in sending longer than `SHOWN_GAP_S = 2.0` s restarts the `SHOWN_STALL_S` window at the first
  frame after the gap, so frames sent after an encoder gap always get at least `SHOWN_STALL_S` for their ack, and the
  window's first frame is always `SHOWN_STALL_S` old when it fires (the ack allowance). The guard is evaluated only
  when a frame is sent. Test e (drop of frames 51-60, 3 s gap, `SHOWN_STALL_S` 2.5): fails on `0f0ce41`.

### Stage 2: keep-alive only on progress (item 2)

`deadman.stats_progress(line)`: parses `shown N` of a stats line and returns True only when N grew since the last
call; lines without `shown` (deploy steps, probes) keep today's behaviour. The launcher's `on_stats` calling it
instead of `_progress()` is request R-b1 (file owned by t3-d). Effect: a PC bug that keeps printing lines with a flat
`shown` lets the keep-alive lapse, and the watchdog's existing `ALIVE_LOST` rule (45 s) gives the goggles back.

Today (read 2026-12-04): `KeepAlive.tick` touches the watchdog's alive file every 5 s while `last` (set by
`progress()` from the main thread) is under 45 s old. The launcher's `on_stats` calls `console_status` and every 10th
line `log_only`, both call `_progress()`, so every 3 s stats line is progress whatever `shown` does: the keep-alive
never lapses while the stream loop prints (the defect). Change: a stats line with the counter is progress only when
`shown` grew; every other line stays progress.

Rules of `stats_progress(line)` (decided in stage 2):
- The counter is `shown N dropped M` (C1 format); `shown 37.3 fps` of the tail and `start notice shown: ...` are not.
- No counter in the line: True (today). Kinds tested: the 6 restart reasons of `session`, `picture stopped:`, deploy
  steps `[k/6] ...`, `Streaming with ...`, `start notice shown`, `[goggles] ...`, `picture confirmed`, empty line.
- Counter and paused (`paused` field not `False`: `True`, `health`, `idle`) or the 360 head `... paused` / `... end`:
  True (frames need not grow there; idle lasts minutes). The value becomes the base.
- Otherwise True only when N > base. Base = last N seen; on the first line, and when N is below the last N (a new
  session counts from 0: restart, `picture stopped`, reconnect), base = 0. So a restart alone is never progress; the
  new session is progress once it shows a frame; a counter that falls and stays flat lapses like any flat counter.
- A first line with `shown 0` is not progress. Safe: before confirmation the sender ends the session itself (`blind`
  after 10 s, encoder stall after 5 s, both print non-counter lines = progress), and deploy lines just before it
  restarted the 45 s window.
- Malformed input (not a string, any exception): True, never raises. Why True is the safe answer: False during a
  healthy stream lets the keep-alive lapse after 45 s and the watchdog ends the user's flight (the worse direction,
  it hits people with working goggles); True only keeps today's behaviour for that line, and the sender's own guard
  (stage 1, `PictureStopped`) still ends a stopped picture. A change of the stats format is caught by the tests (they
  use a real line), not by this fallback.

### Stage 3: watchdog and a receiver that survives `kill -9` (item 3; gated)

In `act()`: when the receiver is still there after the 2 s wait, log `/proc/<pid>/stat` state field and
`/proc/<pid>/wchan`, write state `stuck` instead of `done`. PC side (`stop_by_watchdog` reads `stuck` and prints the
power-cycle text) is in `deploy_goggles3.py`, owned by t3-c: request R-b2 to t3-c. Writes: only the existing state
file in `/data/local/tmp`; reads under `/proc`. Not started before 3a `SHIP` and the lead's decision.

## Test of done

| Stage | Test file | Cases (each fails on 79be78b unless said) |
|---|---|---|
| 1 | `tests/test_shown_guard.py` (new; reuses `Receiver` and `run_session` of `tests/test_sender_stall.py`) | (a) receiver acks 50 EP_FRAMEs then reads on without acks: the `picture stopped` line appears, one restart, then `PictureStopped` within 5 + 10 s + margin (sim17 missing check 1). (b) 3 s of encoder silence then 300 AUs at once: no `picture stopped` line, no `PictureStopped` (missing check 4; passes today: control by mutation, set `SHOWN_STALL_S = 2`). (c) paused stream with no acks: guard silent. (d) before confirmation: only `blind`, never the new reason |
| 2 | `tests/test_deadman_progress.py` (new) | flat `shown` lines give no progress; growing `shown` gives progress; non-stats lines unchanged |
| 3 | extend `tests/test_watchdog_sh.py` with `watchdog_harness.py` and a `WD_KILL` that ignores -9 | warning line, state `stuck`, `stat`/`wchan` lines logged, no other write (missing check 5) |

Negative control: `python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo
C:/dev/ggl-wt/t3-b --ref 79be78b --files eyepiece-pc/eyepiece_pc.py orchestrator/deadman.py -- <venv python> -m
pytest -q tests/test_shown_guard.py tests/test_deadman_progress.py`. G4 own tests: `test_shown_guard`,
`test_deadman_progress`, `test_sender_stall`, `test_au_framing`, `test_step_policy`, `test_deadman`.

## File ownership

| File | Owner |
|---|---|
| `eyepiece-pc/eyepiece_pc.py` (`session`, `_stream_one`, new `PictureStopped`, constants) | t3-b |
| `orchestrator/deadman.py` | t3-b |
| `goggles-mods/dist/natartos_watchdog.sh`, its `SHA256SUMS.txt` line (stage 3 only, gated) | t3-b |
| `tests/test_shown_guard.py`, `tests/test_deadman_progress.py` (new), `tests/test_watchdog_sh.py` (extend) | t3-b |
| `shramko_goggles_link.py` | t3-d: request R-b1 |
| `orchestrator/deploy_goggles3.py` | t3-c: request R-b2 |

Requests: R-b1 (to t3-d stage d0): in `stream_rounds` catch `eyepiece_pc.PictureStopped` (subclass of
`eyepiece_pc.StreamError`) before `StreamError`, `Fatal` with its text and no "could not encode" line, no reconnect.
Exact lines (r1), in `shramko_goggles_link.py` `stream_rounds`, between the `except eyepiece_pc.GogglesLost` branch
and `except eyepiece_pc.StreamError as e:` (today about line 1366):
```python
        except eyepiece_pc.PictureStopped as e:   # t3-b (#76): measured: the goggles stopped showing frames
            raise Fatal(str(e))                   # no "could not encode", no reconnect, no redeploy; stop_once runs
```
The sender guarantees (tests `tests/test_shown_guard_adversary.py` F1, F1b, F2, G2, G3 and
`tests/test_shown_guard_states.py`): after a picture stop `run` raises only `PictureStopped` unless the retry
reached the confirmed picture, never `GogglesLost` in RETRY, so the launcher's "the picture comes back by itself"
redeploy branch is not reached from a stopped picture. Rule for t3-d: no build that contains stage 1 is released before this part is merged (review r1). Test
the t3-d worker must make pass (own file, e.g. `tests/test_launcher_picture_stopped.py`): call `stream_rounds` with
fakes (adb that finds the goggles, a deploy that counts calls, a fake `eyepiece_pc` module carrying the real
`PictureStopped`, `StreamError`, `GogglesLost` classes, whose `run` counts calls and raises
`PictureStopped(eyepiece_pc.PICTURE_STOPPED_TEXT)`): assert `Fatal` is raised, `str` of it equals
`PICTURE_STOPPED_TEXT` (no "could not encode", no "360 player stopped", also with `args.play360` set), deploy called
once and `run` called once. NEG: the launcher of train-3 (it raises the "could not encode" text).
Its text is `str(e)` == `eyepiece_pc.PICTURE_STOPPED_TEXT`: "The goggles stopped showing the picture while this PC
kept sending it. The program stops the stream so the goggles return to their own screen; if they do not, switch them
off and on." Numbers: `eyepiece_pc.SHOWN_STALL_S` (5.0 s), `eyepiece_pc.SHOWN_BACK_S` (10.0 s). The sender's own
lines before it: the stats line `picture stopped: the goggles showed no new frame for 5 s while the PC kept sending`
(through `on_stats`; starts with `eyepiece_pc.PICTURE_STOPPED` + `:`) and the log line `The goggles stopped showing
the picture. Connecting once more to send them a fresh picture.`
R-b1 part 2 (stage 2, keep-alive), in `shramko_goggles_link.py` (the function that defines `on_stats`, today about
line 1282; `deadman` is already imported there at about 1256):
1. `log_only(text)` and `console_status(line)` get a keyword `mark=True`; their first line becomes
   `if mark: _progress()`. All other callers stay as they are (they keep marking progress).
2. `on_stats` becomes exactly:
   ```python
   def on_stats(line):
       state['n'] += 1
       if deadman.stats_progress(line):      # t3-b: a stats line with a flat `shown` is not progress (#76)
           _progress()
       console_status(line, mark=False)
       if state['n'] % 10 == 1:
           log_only(line, mark=False)
   ```
   It replaces the two implicit `_progress()` calls of `console_status(line)` and `log_only(line)` for stats lines
   only. `stats_progress` never raises; it answers as `deadman.ShownProgress` at head: `picture stopped:` is False
   and starts RETRY, `picture back:` is True and ends it, a line with `shown N dropped M` is True only when N grew
   (paused lines True outside RETRY), and a line without that counter (restart reasons, deploy steps) is True
   outside RETRY and False in RETRY.
   (r3, R1) Call `deadman.reset_stats_progress()` in `stream_rounds` right before EVERY `eyepiece_pc.run(...)` call
   (every round, also the one after a `GogglesLost` redeploy), not once per process: a run that ended in RETRY must
   not leave RETRY to the next run. `deadman.run_stream` (mac, CLI) already does this per run (test
   `tests/test_shown_guard_states.py::test_new_run_after_a_run_that_ended_in_retry_starts_clean`). Test for t3-d
   (own file): fakes as in part 1, the fake `run` of round 1 calls `args.on_stats('picture stopped: x')` and raises
   `GogglesLost`, round 2's fake `run` records `deadman.in_picture_retry()` at its start: it must be False. NEG: the
   launcher of train-3 with only `reset_stats_progress()` next to `deadman.install` (it records True).
3. Leave `args.on_progress = _progress` as it is (quiet steps).
4. (r2, RETRY) `say(text='')` gets the same keyword `mark=True` (`if mark: _progress()`), and in the function of
   item 2 exactly:
   ```python
   args.on_goggles_log = lambda line: log_only('[goggles] ' + line, mark=not deadman.in_picture_retry())
   ```
   and the call `eyepiece_pc.run(args, log=say)` becomes
   `eyepiece_pc.run(args, log=lambda text='': say(text, mark=not deadman.in_picture_retry()))`.
   Why: between the sender's `picture stopped:` and `picture back:` stats lines only real `shown` growth may feed
   the keep-alive (lead's spec r2); `deadman.in_picture_retry()` is True exactly then (test
   `tests/test_deadman_progress.py::test_retry_only_shown_growth_is_progress`). Test for t3-d (own file): with a
   `KeepAlive` in `deadman._INSTALLED`, after `on_stats('picture stopped: x')` set `ka.last = None`; a goggles log
   line and a `log` line of `run` leave `ka.last is None`; `on_stats('picture back: x')` sets it; afterwards a goggles
   log line sets it again. NEG: the launcher of train-3 (the goggles log line sets it).
Tests that must pass after the wiring: `tests/test_deadman_progress.py`, `tests/test_shown_guard_states.py`, `tests/test_deadman.py`
(`test_launcher_log_lines_are_progress` asserts `log_only`, `console_status`, `say` with the default still mark
progress), `tests/test_deploy_callers_keepalive.py`. New test for t3-d (in its own file, e.g.
`tests/test_launcher_stats_progress.py`): build the launcher's `on_stats` the way its run function does (or extract
it), install a `deadman.KeepAlive` in `deadman._INSTALLED`, then assert (a) `ka.last` is set by a stats line with
`shown 100 dropped 0 ... | paused False` after `deadman.reset_stats_progress()`; (b) set `ka.last = None`, the same
line again leaves `ka.last is None`; (c) a line `shown 101 dropped 0 ...` sets it; (d) `encoder stalled: ...`
sets it; (e) the line still reaches the console and every 10th the log file. NEG of that test: the launcher of
train-3 (it fails (b)). R-b2 (to t3-c, after stage 3): `stop_by_watchdog` treats state `stuck` like a bridge left
(`BRIDGE_LEFT` text, power-cycle).

## Live scenario (lead, under `C:/dev/.goggles-lock`, Goggles 3 alone on USB)

Order of `.claude/skills/goggles/references/checks.md`, section "Живые сценарии"; each next step only after `GO`
and reading `state-after.txt`. The goggles are at the laptop.
1. Scenario 1 (`short`, `long`): zero `picture stopped` lines on a normal stream (no false alarm), clean exit.
2. Scenario 3 (display mode change) and 4 (`scripts/gpuload.py`): `shown` grows again after each restart; the guard
   fires only if `shown` really stays flat for 5 s.
3. Scenario 5 (`run_live.py sim`, Liftoff started by the Steam command): if the picture stops, the `picture stopped`
   line within 5 s, `PictureStopped` within 15 s, watchdog log ends `done`, the goggles show the DJI screen without the
   power button (camera on the eyepiece). If they need the power button, stop the series and write it in the G8 report.
4. Goggles taken off the head for 30 s during a normal stream (proximity sensor, screen sleeps), then back on: in
   the stats lines `shown` keeps growing (or not: write which), zero `picture stopped` lines, the stream goes on. If
   `shown` stays flat and the guard fires, stop the series: that state must count as held (review r1, not
   verifiable without the receiver source).
5. The goggles' own menu opened for at least 20 s during a stream (also a DJI notification if one comes): same
   checks as step 4, zero `picture stopped` lines, the stream goes on after the menu closes.
Reviewer r3 "for the live run" list (`C:/dev/ggl-wt/review-19/t3b-review-r3.md`, copied as written):
6. Goggles taken off the head and put back during a stream (does the receiver keep acking? if not: a picture stop,
   a retry and the end of the run: a false stop).
7. The goggles' menu for 20 s (step 5 already): zero `picture stopped` lines.
8. Simulator load (#76): whether the encoder late-drops while sent frames are 5 s or more apart (deviation 1 hole),
   and whether a health pause begins inside the 10 s retry (deviation 2).
9. A hung receiver after a real stop: does the retry reach 30 shown, and does `picture back:` appear in the log
   (R1).
10. After R-b1: keep-alive file times during a 60 s health pause after a recovered retry (R1 effect).
Not provable here: other GPUs (GTX 1060, RTX 4070 Laptop dGPU-only), other firmware.

## Not in this lane

The trigger of #76 (T1-T4 of sim17); a stall thread inside the receiver (item 4, needs a rebuilt receiver and its
own plan); in-session restart order and capture-lost tests (sim17 missing checks 2, 3, 6: candidates for a later
lane); the lead's live tool STOP rules (`run_live.py`, outside the repo); the #76 reply and the 1.4.x known-issue
text (lead and texts).

## Cost notes

- Stage 1 (2026-12-04, about 25 replies): most turns went to reading `session`/`_stream_one` and the fake receiver
  harness, and to mutation controls (edit, run, revert per mutant). Cheaper: a receiver that acks EP_FRAME already in
  `tests/`, and a mutation helper like `neg_control.py` that applies a one-line patch, runs, restores.
- Stage 2 (2026-12-04, about 17 replies): most turns went to finding every line kind that reaches `on_stats` (code
  grep plus run-log grep) and the pause/360 rules. Cheaper: a list of `on_stats` line kinds with a real sample of
  each in `docs/agent-map.md`; mutation by monkeypatch inside `pytest.main` cost one command, no file swap.
- Review r1 fixes (2026-12-04, about 14 replies): most turns went to reading `_stream_one`, the session loop and the
  launcher branches to place the checks; the adversary harness was reusable as is. Cheaper: the reviewer's finding
  naming the exact branch order (it did) plus a one-line map of session exit reasons in `docs/agent-map.md`.
- Review r2 state machine (2026-12-04, about 22 replies): most turns went to reconciling the spec's "frame sent at
  least 1 s ago" with r1 test e and to one test round lost on `SHOWN_ACK_S` >= the tests' 1 s window. Cheaper: a
  spec checked against the existing tests' constants before handing out, and a scripted fake `session` from the
  start (the table rows ran in seconds, the real-session rows in minutes).
- Review r3 minors (2026-12-04, about 14 replies): most turns went to reading the lane file's R-b1 and state sections and the
  waiting full test run (2 min). Cheaper: the reviewer's RULE lines already named the fix; a lane file split into plan and
  requests would cut the read.
