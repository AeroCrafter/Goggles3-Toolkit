# T2-A pipeline: capture and encode on the GPU that owns the screen, no internal queues

Branch `t2-a-pipeline` from the T2 contract commit (`train-2`). Read `00-common.md` first (T2 contracts
6-9). Requirements: R21 (main part), R33 (two GPUs). Release 1.4.0.
Gate of this lane: G9 `latprobe --target fake` (t2-c stage 1, merged into `train-2` before this lane's
stage 3). Target: **screen -> send p95 <= 40 ms on the test laptop, measured by G9, not promised**. If
the target is not reached, the lane reports the measured number and the reason; no text anywhere says
40 ms until G9 printed it.

## Evidence this lane acts on

- Recon (latency probe, 2026-12-01, fake receiver, test laptop: Intel iGPU owns the 2560x1440 165 Hz
  screen, the RTX has no output): product 1.2.0 screen -> send **308 / 361 / 433 ms** p50/p95/p99;
  capture alone (ddagrab -> crop, no scale, no encoder) **32-35 / 44-48 ms**; NVENC itself 4-5 ms.
- ffmpeg `-debug_ts` (`latency(...)` lines): demux->decode 83-98 ms and decode->filter 97-102 ms.
  Frames wait in ffmpeg's scheduler queues **before** the scale filter, because `hwdownload` of the
  full screen + CPU bicubic is slower than ddagrab delivers: ~20 frames of constant delay.
  `-thread_queue_size 1` does not reach that queue.
- The GPU-scale variant (`scale_qsv` -> download -> NVENC, passthrough) also measured ~300 ms p50:
  cause not found (likely the `hwdownload` from the QSV surface). This lane must find it.
- Load (pipeline recon): `ddagrab -> scale_qsv -> h264_qsv` costs 0.20-0.26 cores and leaves the RTX to
  the game; product CPU path 1.55-2.0 cores; CPU scale +15 ms/frame for 3440x1440.
- `AccessUnitSplitter` releases AU N only when the AUD of N+1 arrives: +1 frame (10 ms at 100 fps).
- Train 1 learned (`docs/wip/train-1-fix.md`): `-fps_mode passthrough` with ddagrab microsecond
  timestamps made ffmpeg print "non monotonically increasing dts" and block on its full stderr pipe;
  1.3.0 uses `-fps_mode vfr`, `StderrTail` drains stderr, `STALL_S` 5 s watchdog restarts; a display
  that the power plan turned off makes ddagrab fail (`KeepAwake` holds the display; `BetterCapture`
  re-probes ddagrab every 60 s while on gdigrab). Raw H.264 carries no capture time, so a slow drain
  with an empty queue is invisible to `FreshQueue` and only `PileUpGuard` cuts it after 6 s.
  None of this may regress: every stage below keeps tests `test_sender_stall`, `test_capture_fallback`,
  `test_resume_after_pause`, `test_stream_guard`, `test_idle_dim` green.
- Goggles limits: 1920x1080, <= 100 fps, <= 60 Mbit/s CBR, VBV 1-2 frames, IDR <= 1 MiB, 1 reference.

## Entry points (lines at train-1 `bda5d4d`; re-find by name on the T2 base)

| What | Where |
|---|---|
| ffmpeg command: capture, `hwdownload`, CPU scale, `-fps_mode vfr` | `eyepiece-pc/eyepiece_pc.py` `encoder_command` (128) |
| Encoder args (CBR, VBV, AUD, keyframes) | `eyepiece_pc.py` `_encoder_args` (89) |
| Probe, error lines, encoder skip by adapter name | `probe` (166), `error_lines` (180), `encoder_possible` (192), `_adapter_names` (200) |
| Candidate list | `working_pipelines` (233), constants `CAPTURES` / `ALL_CAPTURES` (43-48) |
| Fallback and re-probe | `fallback_note` (263), `BetterCapture` (275) |
| Keep display awake, stderr drain | `KeepAwake` (307), `StderrTail` (358) |
| Drop-old queue, pile-up guard | `FreshQueue` (409, `pick` 452), `PileUpGuard` (488) |
| ffmpeg stdout reader, AU split, pts | `encoder_reader` (583); `annexb.AccessUnitSplitter` (69), `annexb.PtsClock` (50) |
| Length-prefixed demux already in the repo (from PR #12, JF-Belanger) | `eyepiece-pc/flvdemux.py` `FlvDemuxer` (22), `NativeDemuxer` (104); tests `tests/test_flvdemux.py` |
| Send loop, stats, stall watchdog | `session` (673), `stats_tail` (664) |
| Retry and pipeline walk | `run` (818), `_run` (837), `_stream_pipelines` (884), `_stream_one` (906) |
| Options | `parse_args` (961) |
| Sender self-test (G2) | `eyepiece-pc/selftest.py` |
| Recon tools to adapt (our own code) | `U:/Temp/goggles-video/recon-1201/L4b/debugts.py`, `rawcap.py`; `L4a/bench.py` |

## Stages

1. **Pipeline probe script** (by spec). Commit `scripts/pipeline_probe.py`: runs one product pipeline
   (`encoder_command` output, or a `Pipeline` from contract 6) for N seconds with `-debug_ts`, prints
   AU rate, stderr bytes, the `latency(...)` breakdown per stage (p50/p95: demux->decode,
   decode->filter, filter->enc, enc), CPU per frame and GPU temperature (NVML through t2-b's
   `gpu_probe.gpu_temps()` when merged, else `nvidia-smi --query-gpu=temperature.gpu` once a second).
   Output to a file, one summary line to the console. This is the tool for stages 2-5; it replaces the
   three scratch scripts of the train-1 fix round.
   Ready: `tests/test_pipeline_probe.py` parses a recorded `-debug_ts` sample (committed fixture,
   trimmed from `debugts-h264_nvenc-passthrough.txt`) into the expected per-stage p50 (decode->filter
   97-102 ms in the sample). Fails if the parser drops the `latency(...)` lines. A second fixture with
   no `latency(...)` lines -> the parser reports `no stage data`, never a p95; the script exits non-zero
   when the stage lines expected for the command shape (lavfi input: demux->decode->filter; source
   filter in one graph: filter->enc, enc) are absent.
2. **Capture never faster than the filter** (think). Find the setting that keeps the pre-filter queue
   at depth <= 1 on the current CPU path first (cheapest, works on every PC): candidates
   `ddagrab framerate=<target>` plus `dup_frames=0`, `-filter_threads 1`, `-filter_complex_threads 1`,
   a single `-filter_complex` graph with `ddagrab` as its source filter instead of `-f lavfi -i ddagrab`
   (the lavfi input is a demuxer, so its demux->decode->filter queues go away). Measure each with stage 1 and
   G9 fake; write the decision and the numbers here.
   Ready: G9 fake A (screen -> send) p95 for the chosen command on the test laptop, recorded next to the
   1.2.0 baseline row (361 ms p95) and lower than it; stage 1's breakdown for the same command recorded
   (a missing stage is `no stage data`, never read as "no queue"), and
   `tests/test_encoder_command.py` pins the chosen command shape (fails if a future edit brings back the
   demuxer path or a second filter thread).
3. **Zero-copy path on the screen owner** (think). When the adapter that owns the chosen monitor has an
   encoder: Intel `ddagrab -> hwmap=derive_device=qsv -> scale_qsv=1920:1080:format=nv12 -> h264_qsv`
   (`low_delay_brc 1`, `async_depth 1`, `look_ahead 0`, CBR, VBV per preset); NVIDIA owner
   `ddagrab -> hwmap=derive_device=cuda -> scale_cuda -> h264_nvenc` (`p1 ull`, `delay 0`,
   `zerolatency 1`); AMD owner `ddagrab -> scale (d3d11) -> h264_amf` (`usage ultralowlatency`). Find
   why the recon's GPU-scale variant measured ~300 ms (expected: `hwdownload` from the QSV surface or
   `async_depth` default 4) and remove it. Letterbox (21:9 -> 16:9) with `pad` on the GPU filter, never
   a CPU pad.
   Ready: G9 fake on the test laptop for the Intel path: p95 printed; `tests/test_encoder_command.py`
   cases for each owner vendor (command text: no `hwdownload` before the scale, `async_depth 1`).
   Not provable on the test laptop: the NVIDIA-owner and AMD-owner paths (no such screen owner here; a
   MUX switch to the RTX is not tried by agents). Those two stay "built, not measured" and are
   tried live only by a contributor (see below).
4. **Owner without encoder** (by spec). Screen owner has no usable encoder (or t2-b's plan says "not on
   the game's GPU" and the owner is the game's GPU): scale on the owner, download only 1080p nv12
   (3 MB instead of 15-20 MB a frame), encode on the other adapter. Recon measured 0.8-1 core.
   Ready: G9 fake p95 for `scale_qsv -> hwdownload(1080p nv12) -> h264_nvenc` on the test laptop;
   command test as in stage 3.
5. **AU released when complete** (think). Replace the "wait for the next AUD" rule: ffmpeg writes FLV
   (`-f flv -flvflags no_duration_filesize`) and `flvdemux.FlvDemuxer` yields one tag = one AU with its
   timestamp, so an AU leaves as soon as its last byte is read. Decide between FLV (in repo, tested, no
   new dependency) and PyAV (in-process, but a new 30 MB dependency in the onefile build); default FLV.
   The FLV timestamp must be the capture time on a clock shared with `perf_counter`; never anchor it
   at the read time of the first AU (that hides the first frame's whole capture -> read delay, ~300 ms
   on 1.2.0, from every later pts and from `FreshQueue`'s age). ddagrab stamps frames with the DXGI
   frame time (QPC), the clock of `perf_counter` on Windows: keep it with `-copyts` (no rebasing to 0)
   and verify once with `pipeline_probe` (marker shown at a known `perf_counter` time vs the FLV
   timestamp of the frame that carries it; record the measured offset here). If it does not match
   within 2 ms, the fallback anchor is `perf_counter` taken right before ffmpeg is spawned plus
   ffmpeg's own first-frame timestamp offset: it can only over-state age (startup counted), never
   under-state it; the mode used is logged once. FLV timestamps are 1 ms steps: `PtsClock` keeps them
   unique. Use it as `pts` (contract 7) and as the AU age in `FreshQueue`,
   which closes the train-1 gap "slow drain with an empty queue is invisible". `PileUpGuard` stays.
   Raw Annex-B mode stays selectable (`--framing annexb`) for one release.
   In the same stage, contract 10 wiring: the session sends `ep_protocol.ping_msg` once a second,
   feeds PONGs to `latency.ClockFit` and `EP_FRAME`s to `latency.FrameJoin` in `reader_loop` (both from
   t2-c's early merge), fills the four stats keys and prints the 3 s line `capture->push p95 N ms (+ up
   to ~30 ms panel, not measured)` ("measuring clock" until the fit is trusted).
   Send-side IDR cap (R22, goggles limit 1 MiB): an AU larger than 1 MiB is never sent. It is dropped
   with one log line, the following AUs up to the next IDR that fits are dropped too (they reference
   it), a 10 % bitrate step-down is requested (stage 7 restart inside the session; through
   `autotune.step_down` when present, else the sender's own -10 %), and `stats['idr_over_cap']` counts
   the events.
   Ready: `tests/test_au_framing.py`: (a) FLV bytes fed in 1-byte, 7-byte and whole chunks -> each AU
   yielded at the end of its tag, before any byte of the next tag; (b) one IDR split in two reads with a
   pause -> one AU, not two (the race found in PR #13); (c) a capture time 3 periods old -> dropped by
   `FreshQueue` with an empty queue (fails on the old code: age there is "time since it left ffmpeg");
   (d) fake ffmpeg whose first AU arrives 300 ms after its capture timestamp -> that AU's age is
   300 +-2 ms and `FreshQueue` drops it (fails with a first-AU anchor, which gives age 0); (e) a
   1.2 MiB IDR from fake ffmpeg -> zero bytes of it reach the fake receiver, a step-down is requested,
   `idr_over_cap` = 1. `tests/test_latency_stats.py`: fake receiver with a known clock offset and 12 ms
   receive -> push delay -> session stats `lat_c_p95_ms` 12 +-0.2 and the 3 s line printed.
   G2 PASS with FLV framing. G9 fake p50 drops by about one frame against stage 4 (record both).
6. **Capture backend interface** (by spec, contract 6). New `eyepiece-pc/capture_base.py`
   (`Pipeline`, `CaptureBackend` protocol: `candidates(analysis) -> [Pipeline]`, `command(pipeline,
   options) -> argv`, `framing`), `eyepiece-pc/capture_win.py` (ddagrab, gdigrab, the commands of stages
   2-4). `working_pipelines` and `BetterCapture` walk `CaptureBackend.candidates`. The darwin branch keeps
   calling the macOS code exactly as on the base (the PR #13 helper and avfoundation); train M moves it
   into `capture_mac.py` (owned by m-a) against this interface. Linux: x11grab/kmsgrab stays as on the base.
   Ready: `tests/test_capture_backend.py`: a fake backend with two candidates, the first failing its
   probe -> the second streams, `fallback_note` names the first one's first error line; existing tests
   unchanged and green.
7. **Plan from t2-b** (by spec, contract 8). `_run` asks `autotune.plan(analysis, options)` for the
   ordered candidates and the encoder numbers (fps, Mbit/s, VBV frames, keyframe seconds, scaler) when
   `autotune` is importable; otherwise the stage-6 default order. A step-down request from autotune
   (`plan.step_down()`) restarts the pipeline inside the same session (socket kept, `EP_STREAM` sent
   again with the new fps), never as `lost`.
   `parse_args` (t2-a's file) gains the contract 9 options `--preset latency|fps|quality`, `--monitor
   <n|name>`, `--list-monitors`, `--tune-full`, `--tuning-json` (passed to `autotune`; without it:
   `--list-monitors`/`--tuning-json` print "autotune not available" and exit 2) and the contract 14
   options `--latprobe <seconds>`, `--latprobe-dir <dir>` (record sent AUs with send times, PONGs,
   `EP_FRAME`s; stop after the seconds through the normal `on_stop` path).
   Ready: `tests/test_step_down.py`: fake ffmpeg + fake receiver, a step-down at 2 s -> one receiver
   connection for the whole run, `EP_STREAM` fps 100 then 50, no `GogglesLost`.
   `tests/test_sender_options.py`: each of the seven options parses and reaches `autotune.Options` /
   the run dir writer; `--latprobe 2` with fake ffmpeg + fake receiver ends after 2 s, the run dir holds
   AUs, PONGs and `EP_FRAME`s, and `on_stop` was called once.
8. **G9 on every pipeline** (by spec). Run G9 fake for each pipeline that opens on the test laptop
   (CPU path, Intel zero-copy, owner-scale + NVENC, x264 50 fps), 20 s each, idle and under
   `scripts/gpuload.py` (t2-b's early merge, with the preset table of t2-b stage 5), GPU temperature logged. Table here: p50/p95/p99, send fps, repeats,
   CPU cores, GPU temp. The lane is done when the default pipeline of each preset has a measured row.
   Ready: the table exists with numbers printed by G9; a pipeline above 40 ms p95 is marked so, with the
   stage-1 breakdown of where the time goes.

## Negative control

`python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-goggles-link --ref <T2 base> --files eyepiece-pc/eyepiece_pc.py eyepiece-pc/annexb.py eyepiece-pc/flvdemux.py -- python -X utf8 -m pytest -q tests/<test file>`
must print `NEG OK`. Tests of new modules (`capture_base.py`, `capture_win.py`, `pipeline_probe.py`)
fail on the base only by import; each such test also carries one behaviour assertion that a stub would
fail (for example stage 5 (c) uses the base `FreshQueue`), so it proves behaviour, not only presence.
Keep the old API importable (`AccessUnitSplitter`, `encoder_command` signature) so the train-1 tests
still run against the new code.

## Live gate items for the lead (G8, G9)

1. G9 `--target goggles` 60 s per preset default pipeline: screen -> push p95 logged per segment
   (A from G9 fake, B and C from t2-c's clock fit).
2. 10 min desktop on the zero-copy Intel path: `send_fps` 100 +-2 (or the desktop rate if lower: the
   desktop at 165 Hz delivered 55-71 new frames a second in the recon; record it), no stall line.
3. `scripts/gpuload.py` 90 s on the RTX while streaming on the Intel path: send fps unchanged within 5 %,
   the game-side GPU load not reduced by the stream (log NVENC 0 % on the RTX), no catch-up after.
4. Display turned off by the power plan is impossible while streaming (`KeepAwake`); lock screen
   (Win+L) 30 s -> fallback note, back to ddagrab within 60 s after unlock.
5. Idle dim and resume still work with FLV framing (train-1 D10 scenario, `--idle-minutes 0.25`).
6. In-session step-down on the real receiver (review a3-r1 finding 5): a second `EP_STREAM` on the live
   connection followed by a new SPS/IDR. Force one step (`scripts/gpuload.py` until the plan steps down,
   or an IDR over 1 MiB): the goggles show the picture again within 2 s, no reconnect, no receiver error
   in `goggles_log`. Until a real autotune plan exists (t2-b), this path only runs on an IDR over the cap.
7. `--monitor 1` on a two-screen PC streams screen 1 (not 0); `--monitor NOSUCHNAME` prints
   "Monitor 'NOSUCHNAME' not found ...; streaming display 0 instead." and streams display 0.
8. G9 fake with the shipped default framing (FLV): `latprobe --target fake --seconds 20` through a
   product pipeline with `framing='flv'`, p50/p95/p99 next to the stage 8 Annex-B row of the same
   pipeline (Intel zero-copy, idle). Passes when FLV p95 <= Annex-B p95; otherwise the default goes back
   to `annexb` before release (review a3-r1 finding 4; this closes stage 5d).
9. G9 fake row for each preset's plan-chosen default pipeline once t2-b's `autotune.plan` is merged
   (review a3-r1 finding 7; closes stage 8).
10. On the QSV/AMF path (capture clock 'spawn') the 3 s line says `send->push p95`, never
    `capture->push` (review a3-r1 finding 2).

## Needs the owner or a contributor

- Owner: nothing for this lane (the camera session belongs to t2-c).
- Contributor: a PC whose screen is driven by an NVIDIA or AMD GPU (desktop or MUX laptop) runs
  `scripts/pipeline_probe.py` and `latprobe --target fake` once and posts the summary lines (requested
  in the T2 release candidate notes; until then those paths ship as "built, not measured").

## Stage 2 result (2026-12-03, test laptop, h264_nvenc 100 fps 40 Mbit/s, display 0 = 2560x1440)

Decision: ddagrab is the source filter of ONE `-filter_complex` graph
(`ddagrab=...,hwdownload,format=bgra,scale,pad,format=nv12[v]` + `-map [v]`), no `-f lavfi -i`, no `-vf`,
default filter threads. The encoder pulls each frame, so ddagrab skips desktop frames instead of queueing
them (latprobe "skips" 200-298 per 20 s, "repeats" 5-34). Pinned by `tests/test_encoder_command.py` (4 tests,
NEG OK on `train-2`). The A p95 is still above 40 ms: the rest is hwdownload + CPU scale of the full screen
(stage 3 removes it).

CPU load before each run (`Win32_Processor.LoadPercentage`, count of python/ffmpeg/node processes):
all runs had foreign load (other agents, 22-46 %, 3-8 processes); each number was measured at least twice.

| Command | G9 fake A p50 / p95 / p99 ms | send fps | load before | pipeline_probe (10 s) |
|---|---|---|---|---|
| 1.2.0 baseline (recon 2026-12-01) | 308 / 361 / 433 | | | demux-decode 83-98, decode-filter 97-102 |
| `train-2` command (`-f lavfi -i ddagrab -vf ...`) | 360.8 / 409.4 / 486.6; 377.4 / 417.4 / 430.9 | 54.6 | 26 %, 35 % | AU 82.6/s; demux-decode p50 23.7 p95 108.3, decode-filter p50 25.7 p95 106.1, filter 9.7/17.1, encode 4.7/10.0; 2.49 cores (load 10 %) |
| + `-filter_threads 1` | not run (probe already worse) | | 15 % | AU 56.6/s; demux-decode 146.1/171.6, decode-filter 151.4/181.0 |
| + `dup_frames=0` + `-filter_threads 1` | not run | | 8 % | AU 33.6/s; decode-filter 211.3/296.6 |
| one graph + `-filter_complex_threads 1` | 78.4 / 104.9 / 112.6; 75.0 / 91.1 / 102.7 | ~32 | 19 %, 18 % | AU 57.3/s; encode 4.5/9.8; 0.77 cores |
| **one graph, default threads (chosen)** | 51.4 / 66.3 / 72.8; 50.3 / 65.2 / 73.1; 58.3 / 72.1 / 79.0; 58.6 / 71.6 / 78.8; G9 CLI `latprobe.py --target fake --seconds 20` 49.1 / **60.0** / 66.4 | 46.6-58.0 | 22, 32, 32, 35, 27 % | AU 62.1-69.4/s; encode p50 5.8 p95 7.3; capture->filter: no stage data (ffmpeg does not time a source-filter frame before the graph output; not "no queue": latprobe A is the proof); 2.21-2.54 cores |

Notes: `dup_frames=0` halves the frame rate on a still desktop and does not touch the queue. pipeline_probe's
expected stages for a source-filter graph changed from (filter, filter-encode/encode) to (filter-encode/encode):
the real ffmpeg output never prints `filter` there; the report now says capture->filter is not measured.
Harness artefact (scratch driver calling `latprobe.measure` directly, not the G9 CLI): the FIRST measure in a
process gave A p95 ~18.6 s with 550-713 unmatched markers for every command; later measures and the CLI are
normal. Those runs are discarded. t2-c may want to check `measure()` when called as a library first time.

## Stage 3 result (2026-12-03, test laptop, h264_qsv 100 fps 40 Mbit/s, display 0 = 2560x1440 on the Intel iGPU)

Built: `encoder_command(..., gpu_path=True)` with `GPU_SCALE` per encoder; `probe_gpu_path` (probe with
`gpu_path=True`) opens it only when the encoder's GPU owns the screen and ddagrab reports a 16:9 output;
`working_pipelines(gpu_paths=set)` probes the GPU path first for ddagrab + qsv/nvenc/amf, then the copy path;
`_run` keeps the set in `args.gpu_paths`, `session` passes `gpu_path`. Candidate ORDER is unchanged
(nvenc first on this laptop, so the default walk still streams NVENC + copy here): putting the screen
owner's encoder first is stage 7's (`autotune.plan`). A stand-in `probe` without `gpu_path_capable` is never
asked for the GPU path (keeps the train-1 tests hermetic).

Why the recon's GPU-scale variant measured ~300 ms: two queues. (1) h264_qsv itself: the stage-2 copy command
with h264_qsv gave A p50 177.9 (p95 193.1) vs 50-58 with NVENC: QSV's default (VME) encoder holds frames;
`-low_power 1` (VDEnc) removes most of it. (2) `scale_qsv` has no `async_depth` (VPP default 4): scale_qsv
A p50 119.2 vs vpp_qsv `async_depth=1` 53.5-56.7. Chosen: `hwmap=derive_device=qsv,format=qsv,vpp_qsv=w=1920:
h=1080:format=nv12:async_depth=1` + h264_qsv `-async_depth 1 -look_ahead 0 -low_delay_brc 1 -low_power 1`
(low_power only on the GPU path: an iGPU without VDEnc fails that probe and keeps the old copy path).

G9 = `tools/latprobe/latprobe.py` `main()` (CLI path) `--target fake --seconds 20 --encoder h264_qsv`, run
through a scratch wrapper that binds `encoder_command(gpu_path=True)` (latprobe, t2-c's file, does not pass
`gpu_path`). GPU temperature: RTX via nvidia-smi before/after (the Intel iGPU has no temperature reader here;
RTX util and NVENC 0 % during every Intel run).

| Command (all ddagrab one graph) | G9 fake A p50 / p95 / p99 ms | send fps | CPU load before | RTX temp before->after |
|---|---|---|---|---|
| copy path + h264_qsv (stage 2 shape) | 177.9 / 193.1 / 212.8 | 64.9 | 5 % | 76->78 C |
| scale_qsv -> h264_qsv | 119.2 / 144.4 / 150.1 | 89.0 | 13 % | 78->79 C |
| vpp_qsv async_depth=1 -> h264_qsv | 55.1 / 90.7 / 126.1; 56.7 / 156.7 / 166.2; 53.5 / 67.3 / 93.1 | 74.8-76.1 | 4, 4, 7 % | 74->76, 76->77, 79->79 C |
| **vpp_qsv async_depth=1 -> h264_qsv low_power 1 (chosen)** | 43.3 / 56.7 / 59.7; 43.4 / 56.1 / 59.4; product code: 43.2 / **56.3** / 60.5; 43.6 / 57.3 / 72.0 | 73.1-74.7 | 8, 8, 4, 10 % | 77->78, 78->78, 76->77, 77->78 C |

pipeline_probe (10 s) on the GPU path: AU 86.5-88.0/s, CPU **0.18-0.27 cores** (copy path 2.21-2.54);
ffmpeg prints no `latency(...)` stage lines for hardware frames here ("no stage data", not "no queue").
40 ms p95 is NOT reached: capture alone measured 32-35 / 44-48 ms in the recon, so the ddagrab floor is
already above 40 ms p95 on this laptop; the GPU path is ~10 ms above that floor at p50.

NVIDIA and AMD owner: built, not measured. `hwmap=derive_device=cuda` (the plan's chain) fails on FFmpeg 7.1
with "Failed to created derived device context: -40" (ENOSYS: no D3D11->CUDA derive), so both use
`scale_d3d11=w=1920:h=1080:format=nv12` straight into h264_nvenc / h264_amf (both take D3D11 frames);
`scale_d3d11` is not in the bundled 7.1 build ("Filter not found", probe falls back to the copy path), it
needs FFmpeg 8. Letterbox (21:9) on the GPU: not done: no pad filter for QSV/D3D11 in 7.1 and an
`overlay_qsv` on a black surface gave 0 frames; a non-16:9 screen keeps the stage-2 copy path (CPU pad).

## Stage 4 result (2026-12-03, test laptop, Intel owns the screen, encode on the RTX)

Built: `encoder_command(..., owner_scale='intel'|'nvidia'|'amd')` with `OWNER_SCALE`: scale on the owner
(`hwmap=derive_device=qsv,format=qsv,vpp_qsv=w=1920:h=1080:format=nv12:async_depth=1`, or `scale_d3d11` for
NVIDIA/AMD owners, not measured, needs FFmpeg 8), then `hwdownload,format=nv12` (1080p nv12, ~3 MB) and any
encoder; same single source-filter graph, 16:9 screens, zoom keeps the copy path. `probe_owner_scale` is the
probe. NOT wired into `working_pipelines`/`session`: which candidate is tried and when ("owner has no encoder"
or t2-b's "not on the game's GPU") is the plan of stage 6/7; the entry is the `owner_scale` argument.
G9 fake (scratch wrapper binding owner_scale='intel', `latprobe.py --target fake --seconds 20 --encoder
h264_nvenc`), CPU load before 4, 7, 7 %:

| Command | A p50 / p95 / p99 ms | send fps | repeats / skips | RTX temp after |
|---|---|---|---|---|
| vpp_qsv -> hwdownload nv12 -> h264_nvenc | 47.3 / 59.8 / 64.0; 47.3 / 58.8 / 63.9; 47.8 / 59.7 / 65.3 | 93.1-93.6 | 192-215 / 72-79 | 77, 80, 81 C |

Faster than the copy path (51-58 / 65-72) and sends 93 fps; same p95 as the Intel zero-copy path (56 ms):
the ddagrab floor, 40 ms p95 NOT reached. CPU cores not measured in this stage (pipeline_probe not run).

## Stage 5a result (2026-12-03, framing only; contract 10 wiring, IDR cap, test (e) and test_latency_stats are 5b)

Decision: FLV (in repo, no new dependency), not PyAV. `encoder_command(..., framing='flv', stamp_epoch=E)`
writes `-copyts ... -f flv -flvflags no_duration_filesize`; `session` uses `args.framing` (default `flv`;
`--framing annexb` in `parse_args` gives the 1.3 command). `encoder_reader` sniffs the stream (`FLV` -> 
`FlvDemuxer.feed_timed`, one AU per tag with its ms time; else `AccessUnitSplitter`), so the train-1 fake
ffmpegs that write Annex-B still run. `PtsClock.at(us)` keeps 1 ms stamps unique. `CaptureClock` (in
`eyepiece_pc.py`: `test_flvdemux` pins flvdemux's names) maps the tag time to perf_counter.

Capture clock, measured (scratch `flvts.py`, x264, 60 frames): FFmpeg 7.1 ddagrab with `-copyts` still starts
its pts at 0 (first tag ts 0, then 10/20 ms steps): the QPC frame time is NOT kept, so the plan's QPC mode does
not apply to this build (the 2 ms marker check was therefore not run). Instead the command stamps every picture
right after the grabber with `setpts=(RTCTIME-E000000)/(TB*1000000)` (wall clock, E = Unix second - 100000);
measured read - stamp 6-30 ms, never negative. Modes, logged once (`stats['capture_clock']`): `wall`
(stamped), `qpc` (kept for a build that keeps DXGI time), `spawn` (plan's fallback: perf_counter before
spawn + ts offset, over-states only).
Findings that changed the plan's text:
- h264_qsv does not open after `setpts` ("Current frame rate is unsupported"; also EINVAL with Unix-time
  pts): `STAMPED_ENCODERS = (h264_nvenc, libx264)` only; QSV/AMF/VAAPI/VideoToolbox get FLV without the stamp
  -> `spawn` mode. `vpp_qsv framerate=100` makes QSV open, but it is VPP frame-rate conversion (pts on a 10 ms
  grid), not measured, not used.
- Raw capture age vs FreshQueue's 2-period limit: product command, 400 frames, 100 fps: grab -> read
  p50 11 / p95 19 / max 22-27 ms (NVENC copy path and x264); judged raw, FreshQueue dropped 260/400 (NVENC) and
  207/400 (x264). So the queue judges `age - floor`: floor = median of the first 32 ages, capped at 50 ms
  (50 ms until then), then fixed. After that: 400/400 sent, 0 dropped (NVENC and x264). A slow drain later
  still raises the age above the floor (train-1 gap closed for stamped encoders); a first picture 300 ms late
  counts 250 ms. `spawn` mode: the age (startup included) goes into pts and stats only; the queue judges read
  time as in 1.3 (otherwise every picture would be "late" for the whole run). QSV GPU path, spawn mode:
  400/400 sent, age p50 279 ms (startup counted, as designed).
Tests `tests/test_au_framing.py` 9 passed: (a) 1/7/whole chunks, (b) split IDR, (c) 3 periods old dropped with
an empty queue (base FreshQueue), (d) first AU 300 ms late -> age 300 +-2, pts = capture time, dropped;
spawn fallback, pts unique, framing option and commands. NEG OK on `train-2` (9 failed on the old code).
Neighbour tests (flvdemux, annexb, encoder_command, sender_stall, capture_fallback, resume_after_pause,
stream_guard, idle_dim, x264_*, linux_branch, pipeline_probe): 88 passed. G2 (libx264, test source, FLV
by default): 7 PASS, 0 FAIL. ruff on the changed files: clean.
Not done here: G9 fake p50 against stage 4 (latprobe, t2-c's file, builds its own annexb command; the lead or
5b measures with a wrapper passing `framing='flv'`); the launcher does not pass `--framing` (default flv applies).

## Stage 5b result (2026-12-03, send-side IDR cap only)

Built: `encoder_reader` drops any AU above `IDR_CAP_BYTES` (1 MiB, after filler strip) before it enters
`FreshQueue`, then every non-IDR AU up to the next IDR that fits (`stats['cap_dropped']`), counts
`stats['idr_over_cap']` and sets `stats['step_down']`. `session` sees the flag, calls `args.plan.step_down()` when a
plan object is present (stage 7), else `args.mbit *= 0.9`, prints ONE line (`... over the goggles' 1 MiB limit
dropped ...; bitrate 40 -> 36.0 Mbit/s, restarting the pipeline`) and returns `restart` / `idr over cap`
(`result['idr_over_cap']`). Until stage 7 the restart goes through `_stream_one` (new connection); stage 7 moves
it inside the session. `autotune.py` on this base has no `step_down` function (only `fit_start_bitrate`).
Tests: `test_au_framing.py` 11 passed: (e) session with fake ffmpeg (1.2 MiB IDR) + fake receiver -> 0 bytes of
the IDR received, mbit 40 -> 36, idr_over_cap 1, one log line; (e2) reader drops the 3 P frames after the big IDR
and resumes at the next IDR. NEG OK on `d365544` (2 failed). Neighbour tests 51 passed; ruff clean.

## Stage 5c result (2026-12-03, contract 10 wiring only)

`session` sends `ep.ping_msg(perf_us())` every `PING_S` (1 s) from the send loop itself (a second writer
thread would interleave EP messages on the socket); `reader_loop` feeds `EP_PONG` (arrival time taken right
after `recv`) and every `EP_FRAME` into one `latency.FrameJoin` kept in `stats['latency']` behind
`stats['lat_lock']`; each sent AU is recorded with its send time and, when a capture clock stamped it (FLV),
pts as capture time (Annex-B gives `send->push`, never a too-short capture->push). Every 3 s the four keys
`lat_b_p95_ms`, `lat_c_p95_ms`, `lat_total_p95_ms`, `clock_rtt_min_ms` go into `stats` and the stats line gains
` | capture->push p95 N ms (+ up to ~30 ms panel, not measured)` (`measuring clock (k/20)` until 20 PONGs)
before the send/health tail (health stays last). The session result carries the four keys too.
Tests `tests/test_latency_stats.py` 2 passed: fake goggles with clock offset 7000 s and 12 ms receive->push
-> lat_c_p95_ms within 12 +-0.2, B small (offset removed), total >= C, the 3 s line printed; reader_loop unit
case. NEG OK on `train-2` (2 failed: no pings, no keys). Neighbour tests 83 passed; ruff clean.

## Stage 7a result (2026-12-03, plan part of item 7 only; options are 7b)

`_run` calls `load_plan(args)`: when `autotune` has `plan` and `analyse` it asks
`autotune.plan(autotune.analyse(), autotune.Options(preset, monitor, fps, encoder, capture))`, logs the plan's
`messages`, takes `fps`, `mbit`, `keyframe_s` (`apply_plan`) and walks the probed pairs in the plan's order
(`plan_order`, lazy: probing stops at the first working plan pair; pairs the plan does not name follow in the
default order). autotune missing / without `plan` -> silent default; raising -> one line "Automatic tuning failed
...; using the default order." `mbit` is not passed to Options (parse_args default 40 is not a manual choice).
`vbv_frames` and the plan's scaler are NOT applied: `encoder_command` has no VBV-frames argument yet.
`session` asks `plan.step_down(stats)` every `PLAN_CHECK_S` (1 s) and at once on an IDR over the cap; a returned
plan kills only ffmpeg, sends `EP_STREAM` with the new fps on the same socket, starts a new ffmpeg/queue/reader
and logs one line (`autotune step-down: 100 fps 30 Mbit/s -> 50 fps 20 Mbit/s, restarting the encoder in the same
connection`); `result['fps']` carries the new rate to the next session. Without a plan (or step_down -> None) the
IDR cap keeps the 5b path (-10 %, `restart`). On this base `autotune.py` has no `plan`/`analyse`, so the
product path is the default until t2-b merges.
Tests `tests/test_step_down.py` 3 passed: fake autotune + fake ffmpeg + fake receiver through `run`: step-down at
2 s -> 1 receiver connection, EP_STREAM fps [100, 50], 1 session, no GogglesLost, on_stop once, run < 8 s (the
12 s encoder was cut); plan order (lazy); missing/raising autotune. NEG OK on `train-2` (3 failed). Neighbour
tests (au_framing, latency_stats, capture_backend, sender_stall, capture_fallback, resume_after_pause,
stream_guard, idle_dim, encoder_command, flvdemux): 67 passed. ruff clean.

## Stage 8 result (2026-12-03, test laptop, G9 fake, 20 s per run, idle and under `scripts/gpuload.py`)

G9 = `tools/latprobe/latprobe.py` `main()` (CLI path, `--target fake --seconds 20`) driven by a scratch wrapper
(not committed) that binds `encoder_command(gpu_path=True)` / `owner_scale='intel'` (latprobe is t2-c's file and
builds the Annex-B command; FLV framing is not measured here, so 5d stays open). Load: `gpuload.py 40 --ffmpeg
<FFmpeg 9.1 full build>` started 6 s before the run (Vulkan libplacebo on the RTX; the PATH ffmpeg has no libplacebo).
Recorded next to every number: PC CPU load (`Win32_Processor.LoadPercentage`) before/after, python/ffmpeg/node
process count before, RTX temperature before -> after (max over the run, 1 s samples), RTX utilisation mean.
CPU cores = CPU time of the capture ffmpeg processes (psutil, sampled each second) / 20 s; it can miss the first second
and ffmpeg's own children, so the QSV rows are a lower bound (stage 3's pipeline_probe measured 0.18-0.27 cores
there). The wrapper ran a retry rule for foreign load above 25 % on idle runs: it never triggered (all CPU load
readings 2-16 %, 3-6 processes; under load the extra processes are gpuload's ffmpeg), so every row is a single run
and none is marked foreign. Each pipeline was also measured in stages 2-4 at least twice: same ranges.

| Pipeline (ddagrab, one graph) | state | A p50 / p95 / p99 ms | send fps | repeats / skips | cores | CPU load before/after | procs | RTX temp before -> after (max) C | RTX util |
|---|---|---|---|---|---|---|---|---|---|
| CPU path, h264_nvenc 100 fps 40 Mbit/s | idle | 40.3 / **53.3** / 59.4 | 93.8 | 211 / 32 | 2.61 | 5 / 10 % | 3 | 74 -> 77 (77) | 14 % |
| CPU path, h264_nvenc | gpuload | 40.0 / **52.3** / 59.7 | 78.4 | 112 / 124 | 2.13 | 5 / 7 % | 3 | 77 -> 84 (84) | 86 % |
| Intel zero-copy, vpp_qsv -> h264_qsv low_power | idle | 43.4 / **56.3** / 60.9 | 76.4 | 153 / 198 | 0.05 (lower bound) | 8 / 4 % | 3 | 76 -> 76 (76) | 0 % |
| Intel zero-copy | gpuload | 45.0 / **58.7** / 67.8 | 78.0 | 212 / 198 | 0.12 (lower bound) | 15 / 15 % | 4 | 84 -> 86 (86) | 100 % |
| Owner scale vpp_qsv -> hwdownload nv12 -> h264_nvenc | idle | 48.0 / **61.9** / 67.4 | 94.5 | 197 / 53 | 1.44 | 8 / 8 % | 3 | 76 -> 78 (79) | 14 % |
| Owner scale + NVENC | gpuload | 49.5 / **62.7** / 72.0 | 85.9 | 148 / 99 | 1.40 | 7 / 15 % | 5 | 85 -> 88 (88) | 100 % |
| x264 50 fps 20 Mbit/s (libx264, CPU) | idle | 46.8 / **64.7** / 71.5 | 50.0 | 19 / 1 | 2.30 | 8 / 2 % | 3 | 77 -> 78 (78) | 0 % |
| x264 50 fps | gpuload | 50.3 / **67.8** / 73.8 | 49.9 | 19 / 2 | 2.48 | 16 / 13 % | 6 | 87 -> 89 (89) | 100 % |

Reading: every pipeline is ABOVE 40 ms p95 (52-68 ms); none reaches the target, and no text may say 40 ms. The p50
of the best rows (40 ms) is at the recon's capture-only floor (ddagrab -> crop, 32-35 / 44-48 ms p50/p95), so the
remaining time is the ddagrab/DWM frame delivery of this laptop, not a queue in the product (encode 4.5-6 ms p50 in
stage 1's breakdown; the source-filter graph prints no capture->filter stage: "no stage data"). The GPU load moves
p95 by +0 to +3 ms (NVENC copy path even -1 ms, noise) and cuts send fps for the copy-path NVENC and owner-scale
runs; the Intel zero-copy path stays at 78 fps under load, uses the RTX not at all (NVENC 0 %), and is the only row whose
CPU use stays below 0.15 cores. The send fps of the Intel row (76-78) is the desktop's new-frame rate (skips 198),
not an encoder limit. Intel zero-copy is the lowest CPU and RTX-free option; CPU-copy NVENC has the lowest p95
(53 ms) at 2.1-2.6 cores.
Default pipeline of each preset: `autotune.plan` / `analyse` are not on this base (t2-b not merged), so no preset
has a plan-chosen default yet; the default walk on this laptop streams the first row (NVENC, copy path). The three
presets differ only in Mbit/s (30 / 30 / 50) and VBV frames; rows above use 40 Mbit/s (as stages 2-4) and were not
repeated per preset. Not verified: per-preset rows with the plan's pipeline, the NVIDIA/AMD-owner paths, FLV framing
under G9, CPU cores of the QSV rows by pipeline_probe in this stage.

## Stage 5d result (2026-12-03, test laptop, G9 fake, FLV vs Annex-B on the default pipeline, idle)

Pipeline: the default walk of this laptop (stage 8 first row): ddagrab one graph, CPU copy path, h264_nvenc 100 fps
40 Mbit/s. G9 = `latprobe.py` `main()` (`--target fake --seconds 20`) through a scratch wrapper (not committed) that binds
`framing` and `stamp_epoch` (= Unix second - 100000, as `session`) into `encoder_command` and, for FLV, gives latprobe's
sender `flvdemux.FlvDemuxer` instead of `AccessUnitSplitter` (one AU per tag, Annex-B out, so the marker decoder still
reads `sent.h264`). meta.json of each FLV run: `-f flv` and the `setpts=(RTCTIME-...)` stamp present. Runs alternated
annexb/flv. Foreign load: the first trial found 4 orphaned `gpuload` ffmpeg 9.1 processes (parents gone, RTX 100 %,
89-91 C, from 06:23); that FLV trial (40.8 ms p95, load 16 %, 10 procs) is marked foreign and discarded, the orphans
were killed, and all six rows below ran idle (load <= 15 %, 3 procs, RTX util = own NVENC only).

| Framing | run | A p50 / p95 / p99 ms | send fps | repeats / skips | CPU load before/after | procs | RTX temp before -> after (max) C | RTX util |
|---|---|---|---|---|---|---|---|---|
| annexb | 1 | 41.6 / **54.5** / 59.0 | 93.4 | 213 / 37 | 5 / 8 % | 3 | 84 -> 86 (86) | 14 % |
| annexb | 2 | 40.3 / **49.5** / 52.4 | 94.5 | 181 / 20 | 7 / 8 % | 3 | 85 -> 86 (87) | 14 % |
| annexb | 3 | 39.4 / **49.7** / 52.4 | 96.5 | 210 / 21 | 8 / 4 % | 3 | 85 -> 86 (87) | 13 % |
| flv + wall stamp | 1 | 78.7 / **131.7** / 134.7 | 88.9 | 127 / 22 | 10 / 10 % | 3 | 85 -> 85 (87) | 12 % |
| flv + wall stamp | 2 | 79.3 / **133.8** / 138.4 | 87.5 | 115 / 32 | 8 / 15 % | 3 | 85 -> 86 (87) | 13 % |
| flv + wall stamp | 3 | 51.8 / **133.3** / 138.8 | 87.5 | 124 / 27 | 13 / 7 % | 3 | 85 -> 86 (87) | 12 % |

Diagnostic (not a row of the rule): FLV with a second `-flush_packets 1` gave 113.1 / 134.8 / 140.1 and 120.6 / 136.2 /
140.1 (load 7/12 and 4/4 %, 4 procs): the command already flushes each packet, so the ~80 ms extra is not muxer buffering.
Cause not found (candidates: `setpts=RTCTIME` + `-copyts` timestamps against `-fps_mode vfr`/NVENC CBR, or the FLV muxer
path itself; an FLV run without the stamp would separate them).
RULE applied: FLV p95 (131.7-133.8) is worse than Annex-B p95 (49.5-54.5), so the default of `--framing` is back to
`annexb` (`DEFAULT_FRAMING` in `eyepiece_pc.py`, used by `parse_args` and by `session` when args carry no framing); FLV
stays selectable with `--framing flv`. Pinned by `tests/test_au_framing.py::test_framing_option_and_commands` (NEG OK
against the FLV-default HEAD). This closes live item 8 for the lead's purpose (decision made by measurement, not live).
With Annex-B default, the capture clock is not stamped: stats show `send->push`, and FreshQueue judges read time as in 1.3.

## Status
- [x] 1 pipeline probe (scripts/pipeline_probe.py, tests/test_pipeline_probe.py 5 passed, NEG OK; ffmpeg stage names in this build: demux-decode, decode-filter, filter, filter-encode)  - [x] 2 no pre-filter queue (one source-filter graph; G9 fake A p95 60.0 ms vs 361 baseline; test_encoder_command 4 passed, NEG OK)  - [x] 3 zero-copy owner path (Intel G9 fake A p95 56.3 ms, 0.18-0.27 cores; NVIDIA/AMD built, not measured; test_encoder_command 12 passed, NEG OK; GPU letterbox open, needs FFmpeg 8 pad/scale_d3d11)  - [x] 4 owner scale + other encoder (Intel owner vpp_qsv -> hwdownload nv12 -> h264_nvenc: G9 fake A p95 58.8-59.8 ms, 3 runs; test_encoder_command 14 passed, NEG OK)
- Requests: t2-c `latprobe.product_pipeline` should pass `gpu_path` (or take a contract-6 `Pipeline`) so G9 measures the GPU path without a wrapper; lead: bundling FFmpeg 8 would enable the NVIDIA/AMD owner paths and a GPU letterbox.
- [x] 5a FLV framing (one AU per tag, wall-clock capture stamp for NVENC/x264, age floor 32-AU median cap 50 ms; test_au_framing 9 passed, NEG OK; G2 7 PASS with FLV)  - [x] 5b IDR cap (AU > 1 MiB never sent, chain dropped to next fitting IDR, -10 % step-down, idr_over_cap; test (e) NEG OK)  - [x] 5c contract 10 wiring (ping every PING_S = 1 s from the send thread, PONG + EP_FRAME into latency.FrameJoin in reader_loop, four keys in stats and session result, 3 s line; test_latency_stats 2 passed, lat_c 12 +-0.2, NEG OK on train-2)  - [x] 5d G9 FLV vs Annex-B on the default pipeline (NVENC copy path, idle, 3 runs each): FLV p95 131.7-133.8 ms vs Annex-B 49.5-54.5 ms -> FLV worse, default of --framing BACK TO annexb (DEFAULT_FRAMING; test_au_framing pins it, NEG OK); FLV opt-in, cause of its +80 ms not found  - [x] 6 capture backend interface (capture_base.Pipeline/CaptureBackend/ProbeContext, capture_win.WindowsBackend candidates+command, working_pipelines and BetterCapture walk it; mac/Linux keep _legacy_pipelines; test_capture_backend 6 passed, NEG OK on train-2; session still builds argv with encoder_command directly)  - [x] 7a plan + in-session step-down (load_plan/plan_order/apply_plan in _run; plan.step_down(stats) asked every PLAN_CHECK_S = 1 s and on an IDR over the cap, restarts ffmpeg in the same connection with EP_STREAM again; test_step_down 3 passed, NEG OK on train-2)  - [x] 7b contract 9 + 14 options (--preset/--monitor/--list-monitors/--tune-full/--tuning-json -> autotune.Options and tuning_report, exit 2 'autotune not available'; --latprobe/--latprobe-dir -> RunDirWriter sends/pongs/frames csv + meta.json, stop through the normal on_stop; test_sender_options 6 passed, NEG OK on train-2)  - [x] 8 G9 table (4 pipelines x idle/gpuload, 20 s, A p95 52-68 ms, none under 40 ms; per-preset plan defaults wait for t2-b autotune.plan)
- [x] review a3-r1 (code only; 7 lane + 6 train-1 neighbour tests 84 passed, ruff clean): (1) RunDirWriter writes latprobe's column meanings (sends.pts = send time, t_read = wire pts, frames keyed by send time + t_pc_arrival), test loads the run dir through analyze.load/analyze_data, NEG OK  (2) capture->push only from a trusted clock (wall/qpc); spawn mode gives send->push and lat_total_p95_ms None, test_latency_stats pins it on h264_qsv, NEG OK  (3) `--monitor N|NAME` -> args.display before probing (name via autotune monitors, unresolved = one line, display kept); without `--monitor` the running plan pipeline's `monitor`; test pins ddagrab output_idx=2, NEG OK  (4) not fixable code-only: stays open as 5d, live item 8 (FLV G9 row vs Annex-B, p95 no worse, else default back to annexb); stage 5 NOT claimed done  (5) live item 6  (6) fixtures moved to tests/fixtures/debugts/pipeline_probe  (7) waits on t2-b: live item 9; the lane is NOT reported done until each preset default has a G9 row
- Open for the lane to be done: the per-preset G9 rows (live item 9, needs t2-b `autotune.plan`). 5d closed: default framing is annexb (FLV measured worse).
- Note for the lead: orphaned `gpuload.py` ffmpeg 9.1 children (parents dead, `-t 40` at r=1000 runs ~forever) kept the RTX at 100 % from 06:23 to 06:55; 5d killed 4 of them. `gpuload.py` (t2-b) should kill its ffmpeg on exit/timeout.
- [x] SHIP: reviewed head a5bf526a5c93edd29ef1c6f5e1a7cd9192907ee3; review files C:/dev/ggl-wt/review-t2/a4-r1-review.md; live notes: none

## Cost notes
- review a3-r1 fix: about 25 turns; most went to tracing the run-dir columns between latprobe.py, analyze.py and RunDirWriter; a column list in contract 14 would have made finding 1 a two-line diff.
- stage 1: most turns went to reading the recon sample for real stage names; the plan should name ffmpeg's printed labels.
- stage 2: most turns went to a bogus first-run latprobe number (18 s) that looked like a real pile-up; running the G9 CLI once before any library-driven batch would have exposed it at once.
- stage 3: most turns went to finding the QSV latency knobs by G9 runs (35 s each) and to a heredoc edit that ate a backslash; a G9 option to append encoder args (or latprobe taking a Pipeline) would have cut the scratch wrapper.
- stage 4: few turns; the stage-3 scratch wrapper was reusable (a heredoc ate `\n` again: use Write/Edit for code).
- gates G4-G6 run: most time was G4 (408 s full suite); a lane gate run could cache or scope G4 to the lane's test files to cut wall time.
- stage 5a: most turns went to discovering in turn that 7.1 ddagrab drops QPC under -copyts, that h264_qsv refuses a setpts link, and that the raw age kills FreshQueue; a 10-line scratch run of the product command through encoder_reader before writing the design would have found all three at once.
- gates G4-G6 rerun (gate runner, 2026-12-03): G4 376.6 s (729 passed, 1 skipped), G5 PASS, G6 PASS; the full suite is still the whole wall time, one call of 6 min, no retries.
- stage 5b: cheap (about 10 turns); most went to reading session/encoder_reader slices; the train-1 fake receiver pattern in test_sender_stall was directly reusable.
- stage 5c: about 12 turns; one wasted on a first NEG that failed only by a missing attribute (monkeypatch raising) and one on a stray stdin-waiting shell command; writing tests with raising=False and literal key names from the start would have saved both.
- stage 6: about 8 turns; train-2 had no Pipeline skeleton (contract says the lead commits it), so the dataclass was designed here; committing the skeleton would have removed that guess.
- stage 7a: about 10 turns; most went to reading session/_run slices; contract 8 has no fake Plan in the repo, so the test builds its own; a t2-b stub module with plan/analyse on train-2 would let tests share one fake.
- stage 7b: about 12 turns; most went to reading session/reader_loop slices to place the recorder hooks; the contract text does not name the run-dir file format, it was taken from tools/latprobe/analyze.py's docstring (a line in contract 14 would have saved a read).
- stage 8: about 14 turns; most went to finding the full ffmpeg build for gpuload (only the WinGet Gyan 9.1 build has libplacebo) and a 9 min wait for 8 runs; a path to that build in 00-common or gpuload's default search would have saved 4 turns.
- stage 5d: about 14 turns; the most went to finding foreign RTX load (orphaned gpuload ffmpeg) after the first run and to a flush diagnostic; a pre-run check "no ffmpeg/nvidia util before G9" in the wrapper and latprobe taking a framing option would have cut both.
- gates G2,G4,G5,G6 rerun (gate runner, 2026-12-03, after stages 5a-8): G2 PASS, G4 475.0 s (757 passed, 1 skipped), G5 PASS, G6 PASS; the 8-minute G4 is still most of the wall time, and the previous gate log predated stages 5a-8, so it could not be reused.
- gates G2,G4,G5,G6 rerun (gate worker, 2026-12-03, no code change since): G2 PASS, G4 394.0 s (760 passed, 1 skipped), G5 PASS, G6 PASS; about 6 turns, all in G4 wall time. Cheaper: a G4 cache keyed on the tree hash, so an unchanged tree needs no 6-minute rerun.
- SHIP record a4-r1 (ship worker, 2026-12-03): about 6 turns; most went to reading the 470-line status file in one slice. Cheaper: a status file with a separate "## Ship" section, so the SHIP line is a one-line append.
