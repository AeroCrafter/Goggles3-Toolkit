# T1-B stream: no frame pile-up, honest numbers, pause on heat and idle

Branch `t1-b-stream` from the T1 contract commit. Read `00-common.md` first (contracts 2-4).
Requirements: R21 (cheap part), R18 (health pause, idle dim, burn-in), R22 (fps limits).
Only fixes the recon measured; the GPU-scale pipeline and AU framing belong to T2.

## Evidence this lane acts on (pipeline and latency recon, 2026-12-01)

- Under RTX load the sender fell to 60-65 fps, frames piled up in ffmpeg (`-fps_mode cfr`) and were
  drained later at 114-196 fps: the picture lagged ~35 s and "caught up with itself" for 3.5 min.
- 41 % of sent frames at cfr 100 were duplicates of the previous capture.
- 80.4 % of sent bytes were filler NAL (type 12) from NVENC CBR.
- `pts = int(time.monotonic()*1e6)`: on Windows a 15.625 ms tick, so neighbour frames share a pts and
  the goggles match receive times to the wrong frame.
- `probe` keeps only the last 3 stderr lines (always a generic "Invalid argument").
- `--fps 120` is accepted, the panel runs ~100 Hz; only 100 and 50 divide it evenly.
- The product keeps only the last `EP_FRAME` report.

## Entry points (f27650e)

| What | Where |
|---|---|
| ffmpeg command, `-r fps -fps_mode cfr`, CPU scale | `eyepiece-pc/eyepiece_pc.py` `encoder_command` (117-145, cfr at 139) |
| Encoder args (CBR, VBV, AUD) | `eyepiece_pc.py` `_encoder_args` (78) |
| Probe with last 3 stderr lines | `eyepiece_pc.py` `probe` (148-159), `working_pipelines` (162) |
| Reader of goggles messages, only last frame kept | `eyepiece_pc.py` `reader_loop` (194-226) |
| Send loop, pts from `time.monotonic` | `eyepiece_pc.py` `session` (228-309, send at 268) |
| Retry loop, error text | `eyepiece_pc.py` `run` (311-350) |
| fps choices | `eyepiece_pc.py` `parse_args` (362-392) |
| AU splitter | `eyepiece-pc/annexb.py` `AccessUnitSplitter` (32), `nal_types` (17) |
| Message parsing | `eyepiece-pc/ep_protocol.py` `parse_frame` (104), `EP_FRAME` (25) |
| Sender self-test | `eyepiece-pc/selftest.py` (args at 92-96) |
| Adapter names (read-only import, owned by t1-a) | `orchestrator/winpnp.py` `display_adapters` (609) |

## Stages

1. **Strip filler NAL** (by spec). `annexb.strip_filler(au)` removes NAL type 12 (and its start code);
   `session` sends the stripped AU. Keep a counter of stripped bytes in stats.
   Ready: `tests/test_annexb.py`: AU with two filler NALs -> output has none, other NAL bytes identical;
   G2 selftest still PASS (decoder takes the stripped stream).
2. **Unique pts** (by spec). pts from `time.perf_counter_ns() // 1000` taken when the AU is complete.
   Ready: unit test feeding 200 AUs in a tight loop: all pts strictly increasing.
3. **No pile-up** (think). Replace `-fps_mode cfr` with `passthrough`; set ddagrab `framerate` to the
   target; decide between (a) ffmpeg-only (`-fps_mode passthrough`, ffmpeg output queue drained by a
   reader that drops all but the newest AU when the socket is behind) and (b) a send-side drop rule
   (never send a non-IDR AU older than 2 frame periods; after a drop, request IDR: restart is the
   fallback). Plus a guard: send rate > 105 fps for 2 windows of 3 s -> restart the pipeline and log
   `pile-up guard`. Write the decision and why here.
   Ready: `tests/test_stream_guard.py` with a fake AU source that stalls 2 s then bursts: no AU older
   than the limit is sent and the guard fires once. Lead repeats the RTX-load run in G8.
   **Decision (run 2): both, layered.** (1) `-fps_mode passthrough` removes the source of the backlog
   (cfr inserted duplicates for time lost under load, then the encoder drained them); `-r` had to go
   (ffmpeg refuses `-r` with passthrough), the grabber's `framerate` sets the rate. (2) A reader thread
   (`encoder_reader`) drains ffmpeg stdout continuously into `FreshQueue`; the sender drops an AU whose
   age > 2 periods, age = max(time since it left ffmpeg, newer queued AUs x period) (pictures are
   >= 1 period apart under passthrough). After a drop it skips to the next IDR (1 reference frame, a
   skipped P breaks the chain); a late IDR still goes when nothing newer is queued. A running ffmpeg
   cannot be asked for an IDR, so with keyframes every `--keyframe-seconds` the worst freeze is one
   keyframe period; no IDR within 2 periods -> restart. (3) `PileUpGuard` counts AUs leaving ffmpeg
   (not sent AUs: the drop rule caps the send rate, so a backlog drain is only visible at the encoder
   output): > 105 fps in 2 consecutive 3 s windows -> log `pile-up guard`, session reason `restart`.
   Limit of what is proven: raw H.264 has no capture times, so a slow drain at e.g. 125 fps with an
   empty queue is invisible to (2) and is cut only by (3) after 6 s; T2's AU framing can carry capture
   time. Risk for G8: a USB hiccup > 20 ms now costs a freeze up to 1 s instead of a lag; the log
   line shows `late-dropped N`.
4. **fps 100 / 50 only** (by spec). `--fps` choices `0, 50, 100`; 60/75/90/120 map to the nearest
   allowed with one log line (old command lines keep working).
   Ready: unit test of the mapping.
5. **Probe errors that explain** (by spec). `probe` returns the first 3 lines that contain `error`,
   `failed` or `cannot` plus the last line; skip `h264_nvenc` when no adapter name has NVIDIA, `h264_amf`
   without AMD, `h264_qsv` without Intel (names from `winpnp.display_adapters`, read-only).
   Ready: unit test with a recorded stderr sample (AMF `amfrt64.dll failed to open`) -> that line is kept.
6. **Frame stats** (by spec). `reader_loop` keeps all `EP_FRAME` in a 3 s window; stats gain
   `lat_p50_ms`, `lat_p95_ms` (t_shown - t_recv), `send_fps`, `dup_ratio` if measurable, `paused`.
   One log line every 3 s.
   Ready: unit test with synthetic frame reports -> expected percentiles.
7. **Health pause** (by spec, contract 2). New `eyepiece-pc/health.py`: thread polling
   `args.health_probe` every 10 s; `stop` -> send a dark still frame (one IDR of a black 1920x1080
   picture with a centred "Paused: goggles too hot / battery low" text, encoded once at start) and
   stop sending video until `ok` for 60 s. `unknown` (contract 2) -> one visible log line and banner
   "temperature not readable on this firmware, no heat pause", stats `health='unknown'`, no pause.
   Not proven: whether the goggles decoder accepts a separately encoded IDR with other SPS/PPS
   mid-stream. Fallback if G8 item 5 fails: produce the dark frame by switching the running
   pipeline's source to a black picture with the same encoder args (same SPS/PPS). Also not proven:
   that the pause lowers the temperature (decoder and panel keep running); until G8 item 6 measures a
   drop, every text says "pauses the picture when the goggles report high temperature", never that
   it protects against heat.
   Ready: unit test with a scripted probe ok -> stop -> ok: pause and resume at the right times;
   probe returning `unknown` -> banner once, no pause, `health='unknown'` in stats.
8. **Idle dim** (think). No keyboard/mouse input (Windows `GetLastInputInfo`; macOS skip) and head pose
   still (yaw/pitch change < 2 deg) for 10 min -> same dark frame, resume on input or head motion.
   Decide the thresholds from the pose noise in a live log and record them. Option `--idle-minutes 0`
   disables.
   Ready: unit test with scripted input/pose timelines.
   **Decision (run 6): no live pose log exists and live runs are banned in this lane, so the noise is
   not measured; the design makes the threshold tolerant of unknown noise.** `health.IdleWatch`:
   still = yaw and pitch within 2 deg of an anchor pose (not sample-to-sample: slow drift and jitter
   below 2 deg peak-to-peak never count as motion); a move beyond re-anchors. Dim after
   `--idle-minutes` (default 10, float, 0 disables) of both no input and no motion; resume at once
   on input or motion. Fails open (never dims): no pose for > 5 s (head tracking off: without
   `--headtrack` it is not even created, one log line), input idle unreadable (macOS), callers that
   do not set `idle_minutes` (orchestrator). Noise above 2 deg only means the picture never dims.
   Own dark frame text "Paused: no input - move the mouse or your head to resume"; heat pause wins
   when both apply; `stats['paused']` is `'health'`, `'idle'` or False. G8 item 4 must log pose
   jitter of goggles lying still for 10 min (peak-to-peak yaw/pitch) and confirm 2 deg.
9. **Stop hook** (by spec, contract 3). `run` calls `args.on_stop()` once in `finally`.
   Ready: unit test: exception in session -> hook called exactly once.

## Negative control

Each new test: `python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-goggles-link --ref f27650e --files eyepiece-pc/eyepiece_pc.py eyepiece-pc/annexb.py -- python -X utf8 -m pytest -q tests/<test file>`
must print `NEG OK`. Tests importing the new `health.py` need a stub-free failure on old code (the import
error counts only if the test is about that module).

## Live gate items for the lead (G8)

1. 10 min desktop: `send_fps` 100 +-2, `lat_p95_ms` logged. 2. RTX load 90 s (recon `gpuload.py`) then
stop: received fps never above 105 after the load, no catch-up visible. 3. USB bitrate drops to the
useful part (expect about a fifth of 40 Mbit/s on desktop). 4. Idle 10 min: dark frame; touch mouse: back.
5. Forced pause: `SHRAMKO_HEALTH_STOP_C` set below the current temperature -> health `stop`, the dark
frame with text shows in the goggles (lead reads the goggles' `EP_FRAME` reports and the screen
capture of the bridge, no owner). Replaced (train-1 D8): "threshold restored inside the running
process" cannot be run, because `SHRAMKO_HEALTH_STOP_C` is read from the process environment, which
nobody outside can change, and it only ever lowers the limit. The live check is two runs: run 5a with
`SHRAMKO_HEALTH_STOP_C` below the current temperature -> health `stop` and the pause frame within
20 s; run 5b without the variable, same start temperature -> no pause for 3 min, health `ok`/`warn`.
Resume after 60 s of `ok` is covered by `tests/test_health_pause.py::test_pause_and_resume_after_60s_ok`.
Precondition for 5a/5b and 6: health is not `unknown`. On the Goggles 3 firmware of train 1
(`ro.dji.build.version` 10.00.62.24) /sys/class/thermal and /sys/class/power_supply are empty, so 5
and 6 are not runnable there; the live check is then: the "No heat or battery pause" line printed
once, stats `health='unknown'`, never paused (G8 runB showed this).
6. Temperature log every 10 s: 10 min streaming with the pause forced, 10 min streaming without it,
same start temperature +-2 C. Record both curves here; the heat wording in t1-c changes only if the
paused run ends measurably lower.

## Status
- [x] 1 filler  - [x] 2 pts  - [x] 3 pile-up (6 tests in test_stream_guard.py, NEG OK vs train-1, G2 7 PASS)  - [x] 4 fps (3 tests in test_fps_choices.py, NEG OK, G2 PASS, SOFTWARE_FPS now 50)  - [x] 5 probe  - [x] 6 stats (4 tests in test_probe_stats.py, NEG OK, G2 PASS; paused flag exists, set by stage 7)
- [x] 7 health pause (health.py, 6 tests in test_health_pause.py, NEG OK on hook tests, G2 PASS; sender sends dark frame 1/s while paused, resume skips to next IDR; pause frame via separate libx264 encode, G8 item 5 decides fallback)  - [x] 8 idle dim (IdleWatch in health.py, 7 tests in test_idle_dim.py, NEG OK vs stage-7 HEAD, G2 7 PASS, 31 tests pass; pose noise threshold unmeasured, G8 item 4)  - [x] 9 stop hook (run wraps _run, 2 tests)

## Cost notes
- run 1: stages 1-2 took 6 turns; reading the plan plus code in one batch was the cheapest path. Stage 2 tested via PtsClock in annexb.py.
- run 2: stage 3 took ~17 turns; most went to designing what "age" can mean without capture times and to one G2 failure (ffmpeg refuses -r with passthrough). Running G2 right after any encoder_command change, before writing tests, would have saved two turns.
- review fix (health in on_stats line): ~8 turns; most went to telling new ruff findings from the baseline. Cheaper: a script that diffs ruff output of changed files against HEAD.
- run 3: stage 4 took ~7 turns; reading entry points in one batch was enough. Cheaper: skip the repo-wide ruff run (244 baseline errors), lint only own files.
- run 4: stages 5-6 took ~6 turns; one batch of reads, one python patch script. Cheaper: nothing obvious.
- run 5: stages 7+9 took ~8 turns; a stray `cat > /dev/null` hung a call for 120 s. Cheaper: never leave stdin-reading commands in a batch.
- run 6: stage 8 took ~10 turns; most went to searching for a live pose log that does not exist. Cheaper: the plan should say up front that think-stage thresholds needing live data are decided as fail-open defaults and handed to G8.
