# T2-C latency probe: fake target gate, latency inside the goggles, the camera stand

Branch `t2-c-latprobe` from the T2 contract commit (`train-2`). Read `00-common.md` first (T2 contracts
7, 10). Requirements: R21 (the number), R31 (Facebook answers wait for it). Release 1.4.0.
Stage 1 and the library part of stage 2 are merged into `train-2` early (before t2-a stage 3) so t2-a
and t2-b can measure with them and t2-a wires contract 10 inside its own lane.
The camera stand is the last stage and holds the only owner request of train 2.

## Evidence this lane acts on

- Recon prototype (`U:/Temp/goggles-video/recon-1201/L4b/latprobe.py`, `rawcap.py`, `debugts.py`; our
  code): marker strip of 14 cells of 40 px (white ref, black ref, 12-bit counter) in a top-most window,
  `DwmFlush()` after each change = "shown on the PC monitor" (+-1 composition, 6-7 ms at 165 Hz); the
  sent AUs are written to a file and decoded after the run (the decoder never loads the machine while
  measuring); segment A screen -> send. Fake receiver (`--target fake`, clock offset +123 456 789 us):
  offset found with residual <= 0.06 ms, drift -1.4..+2.3 ppm, all 958-1767 frames joined.
- Goggles clock: the bridge answers `EP_PING` with `EP_PONG` (t_pc, t_dev); linear fit over the 10 %
  of probes with the lowest RTT, error <= RTT_min/2. `EP_FRAME` per frame: pts, t_recv, t_shown (after
  `dispout_push`), decode_us, queue depth, dropped count. Since 1.3.0 the product keeps all `EP_FRAME`
  (`FrameWindow`) and pts are unique (`PtsClock`).
- Segments B (send -> goggles receive) and C (receive -> display push) were never measured: the bridge
  holds one client and was busy. Not measurable without a camera: push -> panel latch (<= 2 panel
  periods, 0-20 ms) and scan-out + OLED response (<= ~10 ms): at most ~30 ms on top of
  "screen -> push".
- Hypothesis to test on the goggles: the double-humped decode time (58 % ~3 ms, 42 % 10-18 ms) was
  mostly an artefact of shared pts (15.625 ms tick) before 1.3.0.

## Entry points (lines at train-1 `bda5d4d`)

| What | Where |
|---|---|
| Message types, `EP_PING`/`EP_PONG`/`EP_FRAME` | `eyepiece-pc/ep_protocol.py` (17-26), `header` (46), `Reader` (72) |
| Per-frame window in the product (t2-a's file: call, never edit) | `eyepiece-pc/eyepiece_pc.py` `FrameWindow` (208), `reader_loop` (626), `stats_tail` (664) |
| pts source | `eyepiece-pc/annexb.py` `PtsClock` (50); from T2 on the capture time (contract 7, t2-a stage 5) |
| Gate runner | `scripts/gates.py` (add G9) |
| Prototype to port | `U:/Temp/goggles-video/recon-1201/L4b/latprobe.py` (usage: `--target fake|goggles --seconds N`, `--analyze <run dir>`) |
| Camera control | `C:/dev/gopro-sync` (owner's GoPro tools: `goprolist_and_start_usb.py`, `goprolist_usb_activate_time_sync_record.py`, `stop_record.py`, `copy_to_pc_and_scene_sorting.py`). Licence CC BY-NC 4.0, not compatible with the repo's AGPL: never copy its code into the repo. `record.py` speaks the public Open GoPro HTTP-over-USB API in our own code, or calls those scripts as an external tool on the dev laptop only |

## Stages

1. **latprobe with the fake target, gate G9** (by spec). Port the prototype into `tools/latprobe/`
   (`latprobe.py` CLI, `marker.py` strip window, `fake_receiver.py`, `analyze.py`, `clockfit.py`).
   It runs the product's pipelines through t2-a's contract (`capture_base.Pipeline` once it exists; on
   the base, `eyepiece_pc.encoder_command`), the product's framing and protocol, never its own ffmpeg
   flags. Output: a run dir (sent stream, marker times, PONGs, `EP_FRAME`s) and one summary line
   `A p50/p95/p99 ms, send fps, repeats, skips`. `--max-p95 <ms>` makes it exit 1 above the limit (the
   gate form). Library call `measure(pipeline, seconds, target)` for t2-b's `--tune-full`. Add G9 to
   `scripts/gates.py` as an opt-in line (`--with-g9`: needs a desktop session and a GPU, so not on
   hosted CI runners).
   Ready: `tests/test_latprobe_analyze.py` on a committed small run dir (trimmed `fake2.log` data):
   expected p50/p95 within 0.1 ms; `tests/test_clockfit.py`: synthetic PONGs with offset 123 456 789 us,
   drift +2 ppm and RTT noise -> residual <= 0.06 ms; a fit using all probes instead of the lowest-RTT
   10 % must fail the same test (assertion in the test, so a naive fit is caught).
2. **Latency inside the goggles, library for the product** (think, contract 10; early merge with
   stage 1, before t2-a stage 3). New `eyepiece-pc/latency.py`:
   `ClockFit` (from stage 1) and `FrameJoin(pts -> capture time)`. The product (t2-a's session, wired by
   t2-a in its stage 5) sends `EP_PING` once a
   second (cheap, already in the protocol), fits the goggles clock, and per `EP_FRAME` computes
   B = t_recv(goggles->PC clock) - t_send, C = t_shown - t_recv, and with pts = capture time (t2-a stage
   5) the whole "capture -> push" time. Stats gain `lat_b_p95_ms`, `lat_c_p95_ms`, `lat_total_p95_ms`,
   `clock_rtt_min_ms`; the 3 s log line prints `capture->push p95 N ms (+ up to ~30 ms panel, not
   measured)`. Decide: how many probes before a fit is trusted (prototype: 10 % of >= 50), and what the
   line says before that ("measuring clock"). ep_protocol gains `ping_msg`, `parse_pong` (no wire
   change: the goggles receiver is not rebuilt in T2).
   Ready: `tests/test_latency_join.py`: fake receiver with a known offset and a known per-frame delay
   of 12 ms -> `lat_c_p95_ms` 12 +-0.2 (library level; the in-session wiring test is t2-a's
   `test_latency_stats.py`).
3. **Goggles target** (by spec, lead runs it live, contract 14). `latprobe --target goggles --seconds
   60` only drives the launcher's probe mode: it starts `shramko_goggles_link.py --latprobe 60
   --latprobe-dir <run dir>` (a normal launcher session: device-profile gate, consent, health pause,
   stop hook), draws the marker strip while it runs, and analyses the run dir after the launcher has
   exited (its `on_stop` stopped the bridge and restored stock state). The probe never opens a forward,
   never starts the receiver and never connects to `127.0.0.1:42420` itself.
   Prints A, B, C and A+B+C p50/p95/p99, repeats, skips, push intervals, and the decode-time histogram
   (tests the shared-pts hypothesis). Wrapper `tools/latprobe/run_goggles.py`: waits until no product
   stream is active (lock file + bridge client check), never kills one; then writes
   `C:/dev/.goggles-lock` as holder (holder, lane, start time), starts the probe mode, releases the lock
   in a `finally`; fails (exit 1, nothing measured) if the session serving `127.0.0.1:42420` is not the
   launcher it started (run-dir header pid and session id compared with the child) or the child exits
   before its first `EP_FRAME`.
   Ready: `tests/test_run_goggles_wait.py` with a fake lock, a fake bridge status and a fake launcher:
   busy -> waits; free -> lock written with holder/lane/start, released after (also when the child
   raises); a stale lock older than 2 h -> one message, still waits (no kill); the launcher child not
   running or a different session on the port -> refuses, exit 1, no connect.
4. **Camera stand, last stage** (think, one owner request). `tools/latprobe/camera/`: `big_marker.py`
   (the counter strip at 200 px cells on the PC monitor, and the same counter rendered into the stream
   so it shows in the goggles), `record.py` (HERO13 Black at 240 fps, 3 x 30 s per preset, started and
   stopped by the agent over USB, see the entry point row on licences), `analyze_video.py` (ffmpeg crop of
   the two regions per camera frame, gray thumbnails as in train-1 D10, counter read with the white and
   black reference cells; delay = counter difference / camera frame time, 4.2 ms resolution). Decide
   the exposure and the crop boxes from a 5 s test recording at the start of the session.
   Ready (before the session): `tests/test_camera_analyze.py` on a synthetic video made with ffmpeg
   (two counters, the second 7 camera frames behind) -> 7 +-1 frames; a video with the second counter
   ahead must fail as "impossible order".
   The session (one owner request, sent once with the whole scenario, recordings already armed):
   "Put the GoPro and the goggles on the tripod as in the photo scheme (goggles eyepiece at the macro
   distance, the PC monitor in the same frame), power both on, say ready. The agent starts and stops
   every recording. In the same session: one SBS clip in the DJI built-in player with one slow head
   turn (for T5); and, if the train-1 item is still open, one power-cycle of the Goggles 3 by the button
   at the start." Default if the owner is not available within the release week: 1.4.0 ships with the
   camera-less numbers only ("capture -> push in the goggles, panel not included") and the camera
   number follows in the next patch release notes.
   Ready (after): the table per preset (p50/p95, 3 runs each) with the camera number next to the
   stage-3 number for the same preset; the difference is the panel part, expected <= ~30 ms.

## Negative control

`python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-goggles-link --ref <T2 base> --files eyepiece-pc/ep_protocol.py -- python -X utf8 -m pytest -q tests/test_latency_join.py`
must print `NEG OK`. `tools/latprobe/**` is new: its tests fail on the base by import and each carries
the behaviour assertion named in its stage (naive clock fit, reversed counter order).

## Live gate items for the lead (G9 goggles, camera session)

1. G9 fake on the release candidate, default pipeline of each preset: `--max-p95 40` result recorded
   (pass or the measured number).
2. G9 goggles 60 s per preset through `run_goggles.py` (launcher probe mode, lock taken and released,
   stop hook ran: bridge stopped, `/vendor` back to `ro`): B and C p95 recorded; decode-time histogram:
   one hump or two.
3. The product's own 3 s line on the goggles shows `capture->push p95` within 5 ms of G9 goggles for the
   same pipeline (the in-product number is honest).
4. Camera session: 3 x 30 s per preset; the number for the release notes and the Facebook answers
   (R31) is the camera p95, with the method in one sentence.

## Needs the owner or a contributor

- Owner: exactly one request, the camera session above (summary question 3); a default exists.
- Contributor: none needed. A Mac author's own goggles number (PR #13 measured 7-9 ms of its own
  segment) is not comparable and is not mixed into our table.

## Status
- [x] SHIP: reviewed head 3ae90e03ac46929e8c2267e45ab59f8c936d01cc; review files review-t2/ca-r1-review.md; live notes: none
- [x] SHIP: reviewed head 0ce996003856310db54978043b6af1bc65e609bb; review files review-t2/cb-r2-review.md; live notes: none
- [x] 2w latprobe follows the merged capture path
- [x] 1 latprobe fake + G9  - [x] 2 latency library (early merge with 1; library only, wiring is t2-a's)  - [x] 3 goggles target (launcher probe mode; built against a fake launcher, live run is the lead's)  - [ ] 4 camera stand
- Stage 2 (library): `eyepiece-pc/latency.py` = `ClockFit`, `fit_clock`, `ClockProbes`, `FrameJoin`, `pct`;
  `ep_protocol.parse_pong` (+ `_PONG`), `ping_msg` already existed; `tools/latprobe/clockfit.py` now
  re-exports the product's fit (one implementation). Decision: fit trusted from 20 probes (best 5, error
  <= RTT_min/2); before that the line is `measuring clock (k/20)`. API for t2-a's wiring: `join =
  FrameJoin()`; per PONG `join.pong(t_pc, t_dev, t_pc_recv)`; per sent AU `join.sent(pts, t_send_us,
  t_capture_us)` (same PC clock as the ping value); per EP_FRAME `join.frame(parse_frame(p))`; every 3 s
  `join.stats()` (the four contract-10 keys, None when unknown) and `join.line()`. Suggestion for t2-a:
  ping at 10 Hz for the first 2 s, then 1 Hz, so the line leaves "measuring clock" after ~2 s.
  NEG (ep_protocol.py at train-2) OK.
- Gate fix G9 (log `review-t2/gates-t2-c-latprobe-G9.log`, A p95 308 ms > 40): REJECTED as a lane
  finding. The probe measures the product's own command (`eyepiece_pc.encoder_command`, t2-a's file,
  "call, never edit"); re-run alone on 2026-12-02 (no other ffmpeg running): A p50/p95/p99
  244.0/283.9/371.6 ms, send 83.7 fps, min TOTAL 199 ms, B/C ~3.5 ms. The 40 ms limit is the T2 target
  that t2-a's capture work must reach (G9 fake is a release check, step 4 of the T2 order, after t2-a);
  passing it here would need editing t2-a's file or lowering the limit. Note for t2-a: the recon
  prototype's 1.2.0 "product" variant gave A p50 46 / p95 185 ms alone, so the ~200 ms floor of the
  1.3 command (hwdownload + CPU bicubic scale + `-fps_mode vfr`) is worth bisecting. Ruff on the lane's
  files: all checks passed.
- Gate fix G9 again (log `review-t2/gates-t2-c-latprobe-G5-G6-G9.log`, A p95 349.1 ms > 40): REJECTED,
  same cause as above. Checked 2026-12-02: train-2 (137b18e) still has no `capture_base.Pipeline`, t2-a
  is at its stage 1 (probe script, 20301dc), so the measured command is still t2-a's unchanged
  `encoder_command`. G9 can only pass after t2-a's capture work merges (T2 order step 4). G5, G6 PASS.
  Side fix: G9 line in `scripts/gates.py` now runs `--seconds 20` as 00-common's gate table says (was 10).

- Gate fix G4 (log `review-t2/gates-t2-c-latprobe-G4-G5-G6.log`, test_latency_join total p95 10.99 < C 12.0): FIXED. Cause: `fit_clock` fitted a drift from the best 6 of 60 probes sent within a few ms; under suite load RTT noise / a ms span gave a percent-sized slope, so `to_pc(t_shown) - to_pc(t_recv)` shrank 12 ms to ~11. Rule: a fit must never carry a drift it cannot resolve. Fix in `eyepiece-pc/latency.py`: slope 0 (offset-only) when the best probes span < 10 s (`MIN_DRIFT_SPAN_US`) or |drift| > 500 ppm (`MAX_DRIFT`); every user (FrameJoin B/total, latprobe analyze via clockfit re-export) goes through this one fit. Test `test_burst_probes_do_not_fit_a_bogus_drift` (deterministic burst, asymmetry 2 us/probe): NEG OK (latency.py at train-2). Lane tests 46 passed; ruff clean on both files. G4 whole suite not re-run here (lead's).
- Stage 2w: `latprobe.product_pipeline(..., gpu_path, owner_scale, framing, stamp_epoch, pipeline=)` hands the arguments (or a contract-6 `capture_base.Pipeline`) unchanged to `eyepiece_pc.encoder_command`; `measure(..., framing, stamp_epoch, encoder)` accepts a Pipeline, an argv or a callable; CLI `--gpu-path --owner-scale --framing` (flv: epoch = now - 100000 as the session). FLV is read with `flvdemux.FlvDemuxer.feed_timed` + `eyepiece_pc.CaptureClock`; wire pts = capture time when the clock is trusted, EP_FRAME pts translated back to the send time before analyze. `analyze` reads a sender run dir (`--latprobe-dir`, RunDirWriter columns): presents/decoded optional, A is n=0 there, B/C/T from frames+pongs. First-call bug FOUND AND FIXED: the library never set DPI awareness before `screen_size()` (only the CLI did, and `run_marker` after the geometry was computed); proof: an unaware process reads 1707x960, an aware one 2560x1440 on this laptop, so the crop of the first `measure()` was cut from the wrong place and counters matched wrong presents (bogus ~18 s); later calls were right because `run_marker` had made the process aware. Fix: `marker.set_dpi_aware()` called in `measure()` and the CLI. Not re-run as a two-call library session; the cause is measured, the effect not re-measured.
  Tests: `tests/test_latprobe_pipeline_args.py` 17 tests (command per key set == encoder_command, CLI keys, Pipeline objects, flv sender run dir analysed); with test_latprobe_analyze/test_clockfit/test_latency_join 29 passed, ruff clean; NEG OK (old latprobe/analyze/marker from train-2: 16 failed).
  G9 fake 20 s, default pipeline (NVENC copy path), 2026-12-03 (CPU mean/max over the run via psutil, GPU temp start/mid/end):
  annexb: A p50/p95/p99 39.8/52.7/62.1 ms, send 81.6 fps, repeats 160, skips 63, B p95 0.9, C 3.0, TOTAL p95 56.2; CPU 37/46 %, GPU 75/76/77 C, util 4/27/0 %.
  flv: A p50/p95/p99 38.4/52.3/67.1 ms, send 57.7 fps, repeats 38, skips 192, B p95 9.2, TOTAL p95 58.4; CPU 54/93 %, GPU 78/79/79 C, util 4/18/0 %. FLV here shows the same A p95 as annexb (t2-a 5d measured 132 vs 50), but 57.7 vs 81.6 fps and 192 skips: its cost shows as lost frames and CPU in this run; default stays annexb.
- Stage 3: `tools/latprobe/run_goggles.py` (`GogglesProbe`, CLI `--seconds --run-dir --holder --lane --max-wait`) and `latprobe.py --target goggles --seconds N` (hands over to it). Waits while `C:/dev/.goggles-lock` exists or any process has an ESTABLISHED TCP connection to 127.0.0.1:42420 (psutil connection table, no connect); lock >2 h old: one message, still waits, never removed; lock created with O_EXCL (holder, lane, start, start_epoch, pid, session), released in `finally` only if the text is still ours; starts `shramko_goggles_link.py --latprobe N --latprobe-dir DIR` with env `GGL_LATPROBE_SESSION=<uuid>`; draws the marker; after the first `frames.csv` row checks meta.json session id + pid in the child's process tree and every port client in that tree, else REFUSED exit 1, nothing measured, the child is never killed (waits for it to end; operator Ctrl+C runs its stop hook). After the child exits: presents.csv, decoded.csv from `sent.h264` if present (A), analyze_run + decode-time histogram with a one/two hump verdict. Tests `tests/test_run_goggles_wait.py` 16 passed (busy waits, lock held waits, lock fields, release on raise, stale one message, stale never removed, child dies before EP_FRAME, child gone, foreign client after start, wrong session id, lost O_EXCL race, hump verdict, latprobe hand-over, psutil table filter; connect/kill patched to fail in every test); latprobe/analyze/clockfit tests 26 passed; ruff clean; NEG OK (train-2: run_goggles absent, collection error).
  Review cb r1 (review-t2/cb-r1-review.md), device-safety 1 (lock released while the launcher child still ran, on Ctrl+C / TclError / watcher error): FIXED. Rule: the goggles lock is held for as long as the launcher child lives. `run()`'s finally now calls `wait_child()` (never kills; a Ctrl+C during the wait is caught and the wait goes on) before `release_lock()`; the child is spawned with `CREATE_NEW_CONSOLE` so a Ctrl+C meant for the launcher does not hit the probe; REFUSED and wait texts name "the launcher's own console window, not this one"; a non-dict meta.json is now a Refused (not a crash). Tests ported into `tests/test_run_goggles_wait.py` (6 new: marker KeyboardInterrupt/TclError, watcher error, non-dict meta, second Ctrl+C during wait, own console flag): NEG OK (run_goggles.py at 13ecf32: 6 failed). Lane tests 52 passed, adversary r1 3 passed, ruff clean. Not verified: real Windows Ctrl+C delivery with CREATE_NEW_CONSOLE (no live run here).
  WHAT THE LAUNCHER MUST ACCEPT (t2-b stage 8 + t2-a sender, request): (1) `shramko_goggles_link.py --latprobe N --latprobe-dir DIR` passed to the sender, normal session (gate, consent, health pause, on_stop), ends by itself N s after the picture starts; (2) `DIR/meta.json` gains `pid` (the process that holds the connection to 127.0.0.1:42420) and `session_id` = the env var `GGL_LATPROBE_SESSION` (inherited by the sender; absent -> null, the probe then refuses); keep `fps`; (3) `frames.csv` flushed at least after the first row (RunDirWriter writes through a buffered handle now; without a flush the probe sees no EP_FRAME and refuses after 180 s); (4) optional `DIR/sent.h264`: the AUs as sent, Annex B, so segment A can be decoded; without it A is n=0 and only B, C, push intervals and decode times are reported. Not verified: no live run (lead's), A geometry for a non-default monitor/scale, psutil `net_connections` pids without admin on the lead's PC.

## Cost notes
- SHIP record: the status file's SHIP line for the reviewed head had to be found by hand (the prompt's `## Status` location needed one grep); 4 tool turns total, a fixed status-line template in the prompt would have saved the look-up.
- Stage 1: the module name clash `_paths` cost one run; a grep for flat-module names in eyepiece-pc before naming a helper would have saved it.
- Stage 1: on the base (train-2) the real fake run (8 s, ddagrab+nvenc) gives A p50/p95 274/340 ms, send 77 fps, so G9 `--max-p95 40` FAILS on the base: expected, the T2 capture work (t2-a) is what has to bring it down. Library `latprobe.measure(pipeline, seconds, target)` in `tools/latprobe/latprobe.py`; `ClockFit` is `tools/latprobe/clockfit.py` (stage 2 moves/imports it into `eyepiece-pc/latency.py`). Own helper is `_lp_paths.py` (a `_paths` name clashes with the product's `eyepiece-pc/_paths.py`). Tests: test_clockfit (naive fit caught, checked by mutation), test_latprobe_analyze (fixture run-small).
- Stage 2 lib: 9 turns; reading the lane file, contract 10 and ownership in one batched command was the saver; nothing would have been much cheaper.
- Gate run G4,G5,G6,G9 (2026-12-02, 5 turns): G4 alone takes 8 min, so a per-gate log loop in one command was the saver; cheaper would be a `--only` run that also prints per-gate rc, or G4 cached on an unchanged tree.
- Gate run G4,G5,G6,G9 again (2026-12-02, 6 turns): G4 412 s and G9 326.6 ms p95 (limit 40, known t2-a item); one background run with a per-run log and a wait loop was the saver; a `--only` run that writes one log per gate would have saved the split.
- Gate fix G9 (8 turns): finding out whether 308 ms was contention or the product took most turns (recon logs + a re-run); a gate log that names the owner of the measured command, and a G9 limit that is only enforced after t2-a merges, would have made it one turn.
- Stage 1 resume check (1 turn): work already committed (f6f22e0); re-ran the 3 stage tests, 12 passed; nothing redone. A resume check before a full read of the lane file would have been cheaper.
- Stage 2-lib resume check (3 turns): already committed (0c68541); test_clockfit + test_latency_join 8 passed; nothing redone. The workflow could skip dispatch when the stage box is already ticked.
- Gate run G4,G5,G6,G9 (2026-12-02, third time): tree unchanged since 93d062c (diff = status file only), so G4 (8 min) was carried, not re-run; G5, G6 PASS and G9 re-run 349.1 ms p95 (limit 40, known t2-a item). Cheaper: a gate runner that skips gates whose input hash is unchanged since the last PASS.
- Gate fix G9 second time (4 turns): only checking whether t2-a's Pipeline had landed; the workflow should not dispatch a G9 fix to t2-c while a known t2-a dependency is open (gate it on capture_base existing on train-2).
- Gate run G4,G5,G6,G9 after 3470d66 (2026-12-02, 6 turns): G4 294.8 s, G5/G6 PASS, G9 FAIL p95 201.2 ms (limit 40, known t2-a item); the most turns went to the resume read of the status file and a background wait loop (Monitor tool not available here); a gate runner that prints the status-file gate state up front and an in-process wait would have cut it.
- SHIP record (2026-12-02, 3 turns): the review file had to be found by path and read in full; a SHIP line in the status file that names the review file and the reviewed head made the record one batched command.
- Gate run G4,G5,G6 (2026-12-02, 4 turns): G4 331.6 s, G5/G6 PASS, G9 not in this run; the resume read and one foreground run with the log tail took most turns; a gate runner that carries G4 when the tree is unchanged since the last PASS would have saved the 5.5 min.
- Stage 2w (about 14 turns): the DPI cause came from the 'first call only' hint plus one read of latprobe.py; t2-a's long status lines were the biggest read; a contract-14 column list would have saved one.
- Gate run G4,G5,G6 (2026-12-03, 5 turns): G4 FAIL 488 s (1 failed: test_latency_join::test_fake_receiver_c_is_12_ms_and_b_is_small, 10.99 vs 12.0-0.5), G5/G6 PASS; a foreground sleep is blocked, so the wait was a grep-until loop on the gate log; gates.py's per-gate log under logs/gates/ names the failing test, a --only run that prints it in the summary would have saved a turn.
- Gate fix G4 latency_join (7 turns): reading the fit and the fake receiver to see the slope cause; the gate log naming the failing assertion's two values (it did) was the saver; a flaky-run rerun count in the log would have confirmed load-dependence without reasoning.
- Stage 3 (about 12 turns): designing the fake-able probe class and the launcher contract gaps (meta pid/session, frames flush) took most; a contract-14 text that already named the run-dir header fields would have saved two.
- Gate run G4,G5,G6 after a27d2d3 (2026-12-03, 6 turns, log review-t2/gates-t2-c-latprobe-G4-G5-G6.log): G4 PASS 794 passed 1 skipped in 497.6 s, G5 PASS, G6 PASS 0 hard 0 notice; the most turns went to the blocked foreground sleep (a grep-until loop on the log worked); a gate runner that prints a wait-until-RC line would have saved one turn.
- Review fix cb r1 (6 turns): the findings file and the test-file fakes were the reads; the review naming the invariant and shipping a ready adversary test made it cheap; nothing much cheaper.
