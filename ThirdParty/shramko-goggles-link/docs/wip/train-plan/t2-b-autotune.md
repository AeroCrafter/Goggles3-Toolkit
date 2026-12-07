# T2-B autotune: adapters, monitors, capture and encoder by measurement, three presets

Branch `t2-b-autotune` from the T2 contract commit (`train-2`). Read `00-common.md` first (T2 contracts
6, 8, 9). Requirements: R22 (core; the sliders are T3-A), R33 (two GPUs), issues #3 and #4.
Release 1.4.0. Everything this lane decides is exposed as plain options and one JSON document, so the
T3 window drives it without new logic.

## Evidence this lane acts on

- Issue #3 (Windows 11 laptop, Intel iGPU + NVIDIA RTX): `ddagrab + h264_nvenc` and `h264_amf` both
  "Invalid argument" (only the generic last lines were kept), `h264_qsv` opened; the stream then hit
  `decode queue overflow` and `-1001`. Since 1.3.0 `probe` keeps the first error lines and skips
  encoders without their vendor's adapter, but nothing explains to the user which GPU draws the screen.
- Issue #4: the program always captures the 49" monitor (output 0); the user wants the 24" 1080p one.
  Only `--display <index>` exists on the sender; the launcher does not pass it, nothing lists monitors.
- Pipeline recon: the candidate order NVENC -> AMF -> QSV ignores which adapter owns the screen. On a
  hybrid laptop the product's path makes 2 extra copies (iGPU -> RAM -> RTX) and shares the RTX with the
  game; under game load the RTX throttled (780 MHz at 85 C) and the sender fell to 60-65 fps.
- Presets from the pipeline recon and the UI recon (`link()` keeps bits per pixel constant):

| Preset | fps | Mbit/s | VBV | IDR | Encoder choice |
|---|---|---|---|---|---|
| Latency | 100 | 30 | 1 frame | 1 s | screen owner, `ull` / `low_delay_brc` |
| Simulator fps (default on hybrids) | 100, 50 when short | 30 | 2 frames | 1 s | not the game's GPU (iGPU QSV on hybrids) |
| Quality | 100 | 50 (cap 60) | 2 frames | 1 s | NVENC `p4`, lanczos on the GPU; else owner encoder |

  Decision (this plan): IDR 1 s in all presets instead of the recon's 2 s, because `FreshQueue` drop
  recovery and the idle-dim thumbnails (train-1 D6, D10) both wait for the next IDR; 2 s doubles the
  worst freeze after a drop. After filler removal the cost is small. Bits per pixel at 1920x1080:
  30 Mbit/s at 100 fps = 0.145, at 50 fps = 0.29; 50 Mbit/s at 100 fps = 0.24. Hard caps: 1920x1080,
  <= 100 fps, <= 60 Mbit/s, IDR <= 1 MiB (an IDR bigger than 1 MiB at the chosen rate lowers the
  start bitrate by 10 % steps until the probe's largest IDR fits). The probe only picks the start
  bitrate: the cap is enforced at runtime by t2-a's send-side guard (t2-a stage 5: an AU over 1 MiB is
  never sent, a 10 % step-down is requested); `step_down(stats)` treats `idr_over_cap` as a reason and
  steps bitrate, not fps.

## Entry points (lines at train-1 `bda5d4d`)

| What | Where |
|---|---|
| Adapter names (GDI, read-only, owned by nobody in T2: copy, do not edit) | `orchestrator/winpnp.py` `display_adapters` (782) |
| Candidate walk and probe (t2-a's file: call, never edit) | `eyepiece-pc/eyepiece_pc.py` `working_pipelines` (233), `probe` (166), `encoder_possible` (192) |
| Sender options | `eyepiece_pc.py` `parse_args` (961): `--display`, `--fps`, `--mbit`, `--keyframe-seconds`, `--encoder`, `--capture` |
| Options the launcher passes on | `shramko_goggles_link.py` `STREAM_PREFIXES` (128) |
| Load generator from the recon (our code) | `U:/Temp/goggles-video/recon-1201/L4a/gpuload.py`, `bench.py` |

## Stages

1. **Adapters and monitors** (by spec). New `eyepiece-pc/gpu_probe.py`: Windows DXGI through ctypes
   (`CreateDXGIFactory1`, `EnumAdapters1`, `GetDesc1`, `EnumOutputs`, `IDXGIOutput::GetDesc`, refresh
   from `EnumDisplaySettingsW`): per adapter name, vendor id, LUID, dedicated memory, software flag;
   per output device name, desktop rectangle, refresh, primary flag, the owning adapter. `gpu_temps()`
   from `nvml.dll` when present (NVIDIA only; others None). macOS and Linux return one adapter
   "system" with the monitors ffmpeg lists (`avfoundation -list_devices`, `xrandr --listmonitors`), no
   temperatures. Every call has a 2 s budget and fails to an empty list with a reason, never raises.
   Ready: `tests/test_gpu_probe.py` with a fake DXGI layer: the test laptop shape (iGPU owns one
   2560x1440 165 Hz output, RTX none) and a desktop shape (RTX owns two outputs) -> the expected
   `Analysis` JSON; fixture files under `tests/fixtures/adapters/` hold names and sizes only, no
   serials, no instance ids.
2. **Monitor choice, issue #4** (think). Options `--monitor <n|name>` and `--list-monitors` (prints
   index, size, refresh, adapter, "primary"; same numbers in the JSON). Decide the default (primary
   monitor, not output 0) and how the DXGI (adapter, output) pair maps to ddagrab `output_idx` (ddagrab
   counts outputs of its chosen adapter only, plus `adapter=` in newer ffmpeg; check against the
   bundled ffmpeg by grabbing one frame of each monitor with `-frames:v 1` and comparing sizes, record
   the rule here). An ultrawide monitor gets a one-line hint: "21:9 shows as 1920x804 in the goggles;
   `--zoom` crops the sides".
   Ready: `tests/test_monitor_choice.py`: two monitors (49" 5120x1440 primary on output 0, 24" 1920x1080
   on output 1) -> `--monitor 1` and `--monitor "<24-inch name>"` give the 1920x1080 output's ddagrab
   index; an unknown name -> error listing the monitors, exit code 2, nothing started.
3. **Hybrid-laptop messages, issue #3** (by spec). `autotune.explain(analysis, probe_results) ->
   [str]`, one message per case, each with what the program does about it:
   (a) iGPU owns the screen, discrete GPU has none: "This laptop draws the screen on <Intel UHD>. The
   <RTX> has no monitor attached, so encoding there costs two extra copies. Using Intel Quick Sync:
   the <RTX> stays free for the game."; (b) the game's GPU is the only encoder: "Encoding on <RTX>
   next to the game; if the game stutters, choose the Simulator fps preset"; (c) NVENC failed to open:
   the first error line from `probe` plus "the NVIDIA driver may be too old for this ffmpeg (needs
   <min>), or the GPU is asleep (laptop power saving)"; (d) AMF skipped: "No AMD graphics found";
   (e) only software encoding works: "No hardware encoder opened: 50 fps, higher CPU load"; (f) the
   monitor chosen is on a different adapter than the encoder: says so and the copy cost.
   Ready: `tests/test_autotune_messages.py`: table of adapter sets and probe results (including the
   issue #3 stderr, committed as a fixture without the user's paths) -> exactly the expected messages.
4. **Choice by measurement** (think). Order the candidates (owner encoder zero-copy -> other GPU with
   owner-side scale -> x264 50 fps), probe each that the analysis allows for 3 s with full stderr:
   opened or not, AU rate reached, CPU per frame, largest IDR, GPU temperature. Pick by the preset's
   rule (Latency: lowest pipeline latency known for this machine; Simulator fps: highest AU rate not on
   the game's GPU; Quality: highest bitrate that keeps 100 fps). The latency of a candidate is known
   only from `--tune-full` (runs t2-c's `latprobe.measure(pipeline, seconds=5, target='fake')` per
   candidate; draws the marker strip in the top-left corner, so never at a normal start) and is cached in
   `settings.json` keyed by adapter LUIDs + driver versions + monitor + ffmpeg version. Without a cache
   entry the Latency preset uses the static order. Decide and record the start budget (target: the
   whole quick probe <= 6 s, it runs while the goggles receiver starts).
   Ready: `tests/test_autotune_choice.py` with fake probe results: the hybrid laptop -> QSV for
   Simulator fps, NVENC p4 for Quality; a cache hit skips probing; a changed driver version invalidates
   the cache.
5. **Linked limits and presets** (by spec; early merge into `train-2` together with
   `scripts/gpuload.py`, before t2-a stage 3, so t2-a's stage 8 runs per preset under load inside its
   own lane). `autotune.Options` (preset, monitor, fps, mbit, vbv_frames,
   keyframe_s, encoder, capture; None = auto) and `autotune.limits(options) -> Options` applying the
   caps and the constant bits per pixel: changing fps rescales Mbit/s, changing Mbit/s rescales bits per
   pixel, nothing above the goggles caps; a manual `--encoder` or `--capture` beats the plan with one
   log line. CLI: `--preset latency|fps|quality` (default `fps` on hybrids, `latency` elsewhere).
   Ready: `tests/test_presets.py`: each preset's numbers equal the table; fps 50 on Simulator fps keeps
   30 Mbit/s (cap of the preset, bits per pixel doubles: the cap wins, record it); `--mbit 80` -> 60
   with a log line.
6. **Step-down under load** (think). Watch from the session stats (`send_fps`, late drops, queue depth)
   and `gpu_temps()`: below 95 fps for 2 windows of 3 s, or GPU >= 87 C -> step 100 -> 50 fps, then
   bitrate -25 %; back up after 60 s stable and GPU <= 80 C. Never drop the link (t2-a stage 7 restarts
   inside the session). Decide the thresholds from stage 7's runs; fail open (no step-down) when no
   temperature is readable.
   Ready: `tests/test_step_policy.py`: scripted stats timelines -> one step down, no flapping (at most
   one change per 30 s), one step up after recovery.
7. **Dual-GPU measurement, R33** (by spec). `scripts/gpuload.py` (from the recon, our code; prints GPU
   load and temperature once a second) is already in `train-2` from the stage-5 early merge. Run on the test laptop, 90 s each, idle and under
   load: Intel QSV zero-copy vs NVENC with the CPU path vs owner-scale + NVENC. Log send fps, CPU cores,
   RTX load, RTX temperature (every row with temperature: the laptop's RTX throttles after ~25 s at full
   load). Old-PC comparison: only the test laptop (default of owner question 5; no old-PC logs in git).
   Ready: the table in this file with numbers printed by the runs; the Simulator fps default for hybrids
   is confirmed or changed by it.
8. **Settings and the JSON for the window** (by spec, contract 9). `settings.json` in
   `%APPDATA%\ShramkoGogglesLink\` (macOS `~/Library/Application Support/ShramkoGogglesLink/`, Linux
   `~/.config/shramko-goggles-link/`), written atomically, schema version 1; command-line options beat
   it. `--tuning-json` prints `{analysis, options, plan, messages}` and exits (no goggles needed); the
   launcher passes `--preset`, `--monitor`, `--list-monitors`, `--tune-full`, `--tuning-json` on
   (`STREAM_PREFIXES`; the sender side is t2-a stage 7), and `--latprobe`, `--latprobe-dir` (contract
   14: the probe mode is a normal launcher session). `--list-monitors` and `--tuning-json` run without
   goggles and without admin.
   Ready: `tests/test_settings.py`: round trip, a corrupt file -> defaults + one log line, CLI beats file;
   `tests/test_launcher_passes_tuning.py`: the five options and the two probe options reach the sender's
   argv, and with `--latprobe` the device-profile gate and `on_stop` are still in the path (a fake
   profile that refuses -> nothing deployed, no sender started).

## Negative control

`python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-goggles-link --ref <T2 base> --files shramko_goggles_link.py -- python -X utf8 -m pytest -q tests/test_launcher_passes_tuning.py`
must print `NEG OK`. The new modules (`gpu_probe.py`, `autotune.py`) do not exist on the base: their
tests fail there by import, and each also asserts one case the base behaviour gets wrong (stage 2: the
base always uses output 0; stage 3: the base prints no explanation), written so that a stub returning
defaults fails it.

## Live gate items for the lead (G8)

1. `--list-monitors` on the test laptop with an external monitor plugged in: both listed, adapters right.
2. `--monitor 1` streams the second monitor (lead checks the goggles' bridge screen capture, no owner).
3. `--tuning-json` on the test laptop: Simulator fps preset picks Intel QSV; messages case (a) printed.
4. Step-down: `scripts/gpuload.py` until the RTX reaches 87 C while on the NVENC path (`--encoder
   h264_nvenc --preset quality`) -> one step to 50 fps, link kept, back to 100 after cooling.
5. A forced NVENC failure (`SHRAMKO_ENCODER=h264_nvenc` with the RTX disabled in Device Manager is NOT
   allowed: no driver changes by agents) is replaced by the issue #3 stderr fixture in stage 3.
6. `--tune-full --preset latency` as a normal launcher start (review bb r1 M1): the marker strip blinks and
   "candidate 2 of N" lines appear BEFORE "service mode"/deploy lines in the log; then the picture comes up
   with "measured earlier on this PC" in the plan line and no second measurement in any redeploy round.

## Needs the owner or a contributor

- Owner: nothing. Owner question 5 (old-PC logs) keeps its default: the laptop only.
- Contributors: the issue #3 and #4 reporters get the 1.4.0 release candidate note asking for one
  `--tuning-json` and `--list-monitors` output (only if they offer; the lane never waits).

## Status
- [x] SHIP: reviewed head d1b8334420b648017c47ee4ba61e4bfa85b35f82; review files C:/dev/ggl-wt/review-t2/ba-r1-review.md; live notes: none
- [x] SHIP: reviewed head c1c82d529dbe06226279bb2240406ccf90779b89; review files C:/dev/ggl-wt/review-t2/bb-r2-review.md, C:/dev/ggl-wt/review-t2/bb-r2-adversary.md; live notes: bb: G8 had no item for --tune-full on a real start; item 6 added to the lane file (G8 item 6: `--tune-full --preset latency` as a normal launcher start, marker strip and "candidate 2 of N" before service mode/deploy lines, "measured earlier on this PC" in the plan line, no redeploy round measures again)
- [x] review bb r1 (head 091b69b; bb-r1-review.md, bb-r1-adversary.md), all fixed, code only:
  - #1 message (a) now follows the plan's first encoder (`explain` with `selected`): "Using Intel Quick Sync" only when QSV is first (or no plan given); otherwise "The Simulator fps preset keeps the <dGPU> free", no encoder named. Test `test_hybrid_message_names_only_the_encoder_the_plan_uses` (quality, manual nvenc, fps), NEG OK.
  - #2 `NVENC_MIN_DRIVER` = 'a recent NVIDIA driver' (no number; the bundled ffmpeg's NVENC API level is not recorded). Test `test_nvenc_failure_text_names_no_unverified_version`, NEG OK.
  - #3 IDR steps floor `STEP_IDR_FLOOR` = x0.5 of the level's bitrate (lowest base x0.75 x0.5); the step that reaches it says "the floor ... no further bitrate step", later counts return None. Test `test_idr_over_cap_stops_at_a_floor_and_says_so_once`, NEG OK.
  - #4 static Quality on a hybrid with a first encoder not on the screen's GPU adds "not measured on this PC and may run under 100 fps (steps down to 50), `--tune-full` measures it" (order kept: plan rule NVENC p4). Test `test_static_quality_on_hybrid_says_it_is_unmeasured`, NEG OK.
  - #5 + M1: `--tune-full` on a stream start is measured by the launcher (`tune_before_goggles`) after the instance guard and before service mode, adb, deadman and the receiver; the sender gets the options without `--tune-full` and reads the cache. `--tuning-json --tune-full` takes the instance guard first. `autotune.plan` resolves ffmpeg always (before: a normal start keyed the cache with ffmpeg '' and never found the `--tune-full` entry), measures tune-full once per process and settings file (`_TUNED`), and `tune_full(progress=)` beats between candidates. Tests `test_tune_full_measures_before_any_goggles_contact_and_once`, `test_tuning_json_with_tune_full_takes_the_instance_guard`, `test_tune_full_once_per_process_with_progress_between_candidates`, all NEG OK vs 091b69b. Existing launcher tests adjusted (sender no longer gets `--tune-full`).
  - For the lead (cross-boundary, finding 5): t2-b edits in `shramko_goggles_link.py` outside `STREAM_PREFIXES`/help: `stream_options`, `tune_before_goggles`, FLAGS/VALUE_FLAGS/TUNING_FLAGS/REPORT_FLAGS/STREAM_VALUE_FLAGS, the report branch in `main()` and the `tune_before_goggles` call after `--selfcheck`. Needed by stage 8 (contract 9) and M1; please accept in the merge.
  - Requests: t2-a (`eyepiece_pc.load_plan`): pass `progress=` (log line + `args.on_progress`) to `autotune.plan`, and refuse `tune_full` once a receiver is up; the adversary test `test_tune_full_in_live_run_marks_progress_between_candidates` calls `load_plan` directly and still fails until then (the live path no longer reaches it: the launcher strips `--tune-full`). t2-c (`latprobe.measure`): a hard end (kill ffmpeg at seconds + margin even without output).
  - Lane tests + adversary file in one run: 90 passed, 1 failed (the t2-a `load_plan` test above); i.e. lane files 89 passed, adversary redeploy test passed; ruff clean. G8 item 6 added.
- [x] 1 adapters and monitors (`eyepiece-pc/gpu_probe.py` analyze()/gpu_temps(); tests/test_gpu_probe.py 8 passed, NEG OK; real call on the test laptop, no serials: 0 Intel(R) UHD Graphics 128 MB owns DISPLAY1 2560x1440 165 Hz primary; 1 NVIDIA GeForce RTX 3070 Laptop GPU 8018 MB no outputs, 79 C via nvml; 2 Microsoft Basic Render Driver software; DXGI rect is DPI-scaled (1707x960) so size comes from EnumDisplaySettingsW)
- [x] 2 monitor choice (#4) (`autotune.analyse/resolve_monitor/ddagrab_target/monitor_lines/start_on_monitor`, gpu_probe output `label` from EnumDisplayDevicesW DeviceString only; tests/test_monitor_choice.py 6 passed, NEG OK vs 950d56a; default = primary flag, else first. Rule checked 2026-12-03 with bundled ffmpeg 9.1 essentials (C:/dev/_tools/ffmpeg-1.2.0), one frame each: ddagrab counts outputs of its D3D11 adapter only; no device = DXGI adapter 0; output_idx=0 -> 2560x1440, output_idx=1 -> "Failed to enumerate DXGI output 1"; `-init_hw_device d3d11va=dda:1 -filter_hw_device dda -filter_complex ddagrab=output_idx=0` -> RTX has no output, fails; dda:0 -> 2560x1440; with `-f lavfi -i ddagrab` the filter device is ignored (dda:1 still grabbed 2560x1440); no `adapter=` option in 9.1. So (adapter a, output o) -> output_idx=o plus the device args when a != 0. Not checked: a second physical monitor (none plugged in; G8 item 1-2).)
  Requests to t2-a (eyepiece_pc.py): (1) `_run` should call `autotune.start_on_monitor`/`resolve_monitor` instead of its own lookup, so labels and `DISPLAY2` resolve and an unknown name exits 2 with the list (now it streams display 0 with one line); without `--monitor` use the primary (`resolve_monitor(analysis, None)`), not `args.display` 0; (2) take `ddagrab_target(m)["output_idx"]` (the flat `index` differs from output_idx when monitors sit on two adapters) and put `device_args` before the `-filter_complex` ddagrab graph; (3) `--list-monitors` in `tuning_report` should print `autotune.monitor_lines(analysis)` and not require `autotune.plan` (stage 4), else it says "autotune not available".
   - [x] 3 hybrid messages (#3) (`autotune.explain(analysis, probe_results, selected=None)` cases a-f; probe entry = (ok, err) | {ok,error,skipped}; `selected={'encoder','monitor'}` enables (f); NVENC_MIN_DRIVER text 'NVENC API 13.0, driver 570 or newer' is from memory, not verified; tests/test_autotune_messages.py 5 passed, NEG OK vs 616b9cd; fixture tests/fixtures/autotune/issue3_stderr.txt)
   - [x] 4 choice by measurement (`autotune.plan(analysis, options, probe=None, measure=None, cache=None, cache_file=None, ffmpeg=None)` -> `Plan(preset, pipelines [capture_base.Pipeline], fps, mbit, vbv_frames, keyframe_s, messages, encoder_preset, source static|probe|cache, measurements, cache_key)`, `step_down`/`step_up` -> None (stage 6), `to_dict()`; `Options.tune_full`; `candidates/order/topology/quick_probe/tune_full/cache_key/load_cache/save_cache`; gpu_probe adds `driver` per adapter (CheckInterfaceSupport). tests/test_autotune_choice.py 14 passed, NEG OK vs 715b921 (14 failed); session tests with the real autotune (step_down, sender_stall, resume_after_pause, sender_options, pipeline_probe, latency_*, capture_*, stream_guard, idle_dim) 51 passed; real laptop (no sender start): analyse 0.08 s, plan 0.02 s, fps preset -> gpu h264_qsv, owner:intel h264_nvenc, libx264; drivers Intel 32.0.101.7088, NVIDIA 32.0.16.1742.
     Decisions: start budget = a normal start runs no measuring ffmpeg (analyse + cache read, ~0.1 s; the sender's lazy open probe is the only ffmpeg start); measuring only with `--tune-full` or a caller-given `probe`: 1.5 s per candidate inside 6 s total (3 x 3 s would be 9 s). Cache key = vendor id + name + driver version of each hardware adapter + monitor (name, size, refresh) + ffmpeg identity (file name, size, mtime): NOT the LUIDs, because Windows assigns LUIDs per boot. Cache file `tuning-cache.json` in the settings dir behind `load_cache`/`save_cache` (stage 8 moves it into settings.json). Rules: latency = lowest cached `--tune-full` p95, else static; fps = not on the game's GPU first, then AU rate, 50 fps when the first measured < 95 AU/s; quality = keeps >= 95 AU/s first, then NVENC (p4); failed opens and x264 last; x264 first -> 50 fps; largest IDR -> `fit_start_bitrate`.
     Not verified: the real `latprobe_measure` path (builds `WindowsBackend().command` and calls `latprobe.measure(cmd, seconds=5, target='fake')`; not run: it draws the marker strip; G8 lead item); latprobe's AU-rate key in its result (read as `au_fps`/`send_fps`/`fps` if present). No real quick-probe function exists yet (only the injectable `probe`).
     Requests to t2-a (eyepiece_pc.py): (1) pass `ffmpeg=args.ffmpeg` (the resolved path) to `autotune.plan` so the cache key uses the sender's ffmpeg; (2) `--fps` default: pass `fps=None` when the user did not set it, else the fps preset's "50 when short" never applies; (3) apply `plan.encoder_preset[encoder]` (`p4`, `p1 ull`, `low_delay_brc`) and `vbv_frames` in `encoder_command`.
- [x] 5 presets and limits + gpuload.py (early merge; `autotune.py` Options/limits/PRESETS/default_preset/fit_start_bitrate, test_presets; request to t2-a: `--preset latency|fps|quality` in parse_args builds `autotune.Options` and calls `limits(opts, hybrid)`)
- [x] 6 step-down (`autotune.StepPolicy` behind `Plan.step_down(stats)`/`step_up(stats)`, state shared by stepped plans, `to_dict` drops it; stats keys read: `send_fps`, `sent_prev` (window id), `paused`, `idr_over_cap`, all set by `_run`; temperatures from `gpu_probe.gpu_temps()` once per window. Thresholds kept as written, checked against the stage 7 table (NVENC under load 86.5/69.8 fps, 89 C): low = send_fps < 95 % of the target for 2 windows of 3 s; hot = NVENC encoder and NVIDIA >= 87 C (on QSV/AMF/x264 the game's RTX heat does not trigger); 100 -> 50 fps (bitrate kept), then bitrate x0.75, no lower; up one level after 60 s of good windows with GPU <= 80 C; >= 30 s between changes; no temperature = not hot, not blocking (fail open); a new `idr_over_cap` count -> bitrate -10 % at once, fps kept, never undone. tests/test_step_policy.py 11 passed, NEG OK vs b3ed644 (11 failed); test_autotune_choice/step_down/presets/messages/monitor_choice 36 passed; ruff clean.
     Request to t2-a (eyepiece_pc.py): the session calls only `step_down`; call `plan.step_up(stats)` in the same PLAN_CHECK_S tick when `step_down` returned None, and log it as "autotune step-up" (the restart line now says "autotune step-down"). Without it the policy never returns to 100 fps in a real session.)  - [x] 7 dual-GPU table (see "## Stage 7 dual-GPU table"; Simulator fps default for hybrids CONFIRMED: Intel QSV zero-copy)
- [x] 8 settings + JSON (new `eyepiece-pc/settings.py`: settings.json schema 1 {schema, options{preset, monitor, fps, mbit, vbv_frames, keyframe_s, encoder, capture}, tuning_cache}, atomic (mkstemp in the folder, fsync, os.replace; a failed write keeps the old file), missing = defaults silently, corrupt/other schema = defaults + one log line, bad values dropped one by one, `merge_options` CLI wins; the stage 4 cache moved in: `autotune.cache_path()` = settings.json, `load_cache`/`save_cache` = its `tuning_cache` (options kept), old `tuning-cache.json` read when settings.json is missing; `autotune.plan` reads the file once when no `cache` is given: file options fill what the CLI left None, a corrupt file = one line in `plan.messages`. Launcher: `--preset`, `--monitor`, `--framing`, `--latprobe`, `--latprobe-dir` as `--name value` or `--name=value`, `--list-monitors`, `--tune-full`, `--tuning-json` bare, all via `stream_options(argv)` into the sender argv; a value flag without value -> "nothing was started"; `--list-monitors`/`--tuning-json` call `eyepiece_pc.tuning_report` right after `--version`: no instance guard, no adb, no USB, no deadman, no start notice, no elevation; help text for all. tests/test_settings.py 14 passed, NEG OK (vs HEAD with settings.py absent: import error; with settings.py kept and old autotune.py: 5 failed); tests/test_launcher_passes_tuning.py 10 passed, NEG OK vs train-2 launcher (7 failed, the 3 that pass on old code are the stats-line pins and the gate refusal, which are regression pins); the refusal test runs the real `reach_service_mode` with a fake NotGoggles3 Integra (zv901): Fatal, no deploy, no sender, no stop_receiver; `--latprobe` session: the sender's `args.on_stop` reaches `deploy.stop_receiver`. Stats line: the merged sender's line (head + `capture->push p95 .. ms` + `stats_tail`) is 170+ chars; the launcher logs it whole (1st and every 10th) and the window shows its first 118 chars (fps avg, Mbit/s; the capture->push part is cut in the window only, the log has it); pinned by a test plus a source check of the head format. Related tests 113 passed; ruff clean. The launcher was never started.
  Not verified: `scripts/rc_gate.py` does not exist on any branch (m-c lane not started), so its parser could not be checked; its rule (log shows `capture->push`) is met by the logged line. Not run on the laptop: `--list-monitors`/`--tuning-json` through the launcher (rule: launcher never started; G8 items 1, 3).
  Requests: lead: `packaging/ShramkoGogglesLink-Setup.spec` hiddenimports lack `autotune`, `gpu_probe`, `settings` (and t2-a/t2-c lazy modules: `capture_base`, `capture_win`, `latency`, ...): without them the built file falls back to "autotune not available"; check with `--selfcheck` of the build. t2-a (eyepiece_pc.py): `tuning_report --list-monitors` should print `autotune.monitor_lines` (earlier request 3), and pass `fps=None` when not set so the file's fps can apply (the CLI default would beat the file).

- [x] g gpuload cleanup: child stopped on end/Ctrl+C/exception/SIGTERM, watchdog at budget+5 s (terminate, kill), Windows kill-on-close job object for a dead parent; tests/test_gpuload_cleanup.py 5 passed, NEG OK (hung loop and dead parent fail on old code)
- [x] gate fix G4/G5 (log gates-t2-b-autotune-G4-G6.log, head 26612b5): G5 = unused `import ctypes` in `scripts/gpuload.py` `_assign_to_job` (removed, f565775; ruff clean, test_gpuload_cleanup 5 passed). G4 = `tests/test_keepalive_progress.py::test_run_marks_progress_around_each_pause_frame`: with this lane's real `autotune.plan`, `_run`'s `load_plan` now returns a plan and `apply_plan(args, args.plan, args.fps)` reads `args.fps`, which the test's SimpleNamespace lacked (train-2's stub autotune had no `plan`, so the line never ran); also the test would have probed this PC's GPUs and read the user's settings.json. Rule: session tests must not depend on the real autotune of the machine. Fix in the test (train-1 t1-b file, no T2 owner; lead please note the cross-lane edit): `load_plan` patched to None and `fps=100` as parse_args gives; NEG OK vs f565775. Request to t2-a: `_run` line `args.fps = apply_plan(args, args.plan, args.fps)` could use `getattr(args, 'fps', None)` like `load_plan` does.
- 7-script done: `scripts/gpuload.py` committed (12 s run: 91-97 % GPU, 84-86 C, 780 MHz; needs the full ffmpeg build with libplacebo, the essentials build on PATH fails). Stage 5 (presets) and the stage 7 table are still open.

## Stage 7 dual-GPU table (R33)

Run 2026-12-03 on the test laptop (i7-11800H, Intel UHD owns the 2560x1440 165 Hz screen, RTX 3070 Laptop
without outputs), bundled ffmpeg `C:/dev/_tools/ffmpeg-1.2.0`, 90 s per row, output `-f null`, the sender's own
`encoder_command` argv (100 fps, 30 Mbit/s, IDR 1 s), static desktop. Runner: `scripts/dualgpu_bench.py`
(commit 9d2503f), raw rows are not kept in git (numbers below are
copied from the run's printed rows). Load = `scripts/gpuload.py` (libplacebo 8K EWA on the RTX, full ffmpeg
9.1 build) started 10 s before the measured run. Before every row: wait until the RTX < 75 C (all 6 rows
started at 74 C after 0-167 s), PC CPU load 2 s (all rows 5.6-8.1 %, below the 25 % foreign mark), tasklist
ffmpeg count before/after (idle rows 0/0; load rows 1/0 or 1/1: the 1 is gpuload's own child, gone after
the row; no ffmpeg of ours stayed). No row reached 90 C (the stop line); none was stopped.

| Pipeline | Load | send fps | CPU cores (ffmpeg) | PC CPU % during | RTX load % avg | RTX encoder % avg | RTX C start -> max | Notes |
|---|---|---|---|---|---|---|---|---|
| Intel QSV zero-copy (`vpp_qsv`, GPU path) | idle | 99.6 | 0.17 | 8.8 | 0 | 0 | 74 -> 74 | |
| NVENC, CPU copy path | idle | 71.2 | 1.55 | 18.8 | 19 | 25 | 74 -> 81 | |
| owner-scale (Intel) + NVENC | idle | 72.0 | 1.38 | 16.8 | 19 | 25 | 74 -> 79 | |
| Intel QSV zero-copy | gpuload | 99.6 | 0.18 | 11.0 | 92 | 0 | 74 -> 85 | RTX clock min 780 MHz |
| NVENC, CPU copy path | gpuload | 69.8 | 1.56 | 19.6 | 92 | 17 | 74 -> 89 | RTX clock min 210 MHz |
| owner-scale (Intel) + NVENC | gpuload | 86.5 | 1.27 | 22.0 | 93 | 22 | 74 -> 89 | RTX clock min 210 MHz |

Reading: QSV zero-copy holds 99.6 fps with 0.17-0.18 cores whether the RTX is idle or at 92 % load: the
game's GPU does not matter to it. Both NVENC paths fall under 100 fps even idle (71-72), because the
frame crosses iGPU -> RAM; under load owner-scale NVENC reaches 86.5, the CPU copy path 69.8. The RTX
heats to 85 C (QSV, load alone) and 89 C (NVENC under load) within 90 s; the 87 C trigger of stage 6 would
fire on both NVENC rows, never on QSV load alone before ~90 s. "RTX load avg" in idle NVENC rows (19 %) is
the encoder plus the desktop apps (Chrome, DJI Studio) on the RTX; the min clock 210 MHz is the idle
sampling floor, not a throttle. Weak points: one run per row (no repeat: the first attempt ran two bench
processes at once by my mistake and was discarded whole; this table is the clean second run); screen
static, so the encoder sees easy content; the game's own CPU use is absent; nvidia-smi load reading is
whole-GPU, not per process.

Decisions from it: (1) the Simulator fps default for hybrids stays Intel QSV zero-copy (confirmed: 99.6 fps,
0.18 cores, independent of RTX load; the 50 fps "when short" rule is not needed for it); (2) Quality
(NVENC p4) on a hybrid will not hold 100 fps under game load (86.5 owner-scale, 69.8 CPU path): stage 6's
step-down is the safety net and is expected to fire there; (3) stage 6 thresholds: keep 95 fps for 2 x 3 s
and GPU >= 87 C as written, they match this data (NVENC rows 86.5 / 69.8 fps and 89 C).

## Cost notes
- gpuload: first run failed because PATH ffmpeg lacks libplacebo; docstring now says so (one extra turn).
- presets: one pass; the spec line 'fps 50 keeps 30 Mbit/s' conflicts with 'constant bpp', resolved as cap-wins (noted in code).
- gates G4-G6 run (train-2 base, worktree clean): most time was G4's 8-minute full suite; a run with `--only` on the touched test files would have been cheaper for a lane check.
- ship record: 3 turns (read map and status, one git check, one edit pair); a SHIP record needs only the head, the status-file slice and the verdict line, so the ship prompt could read the review file's first line directly.
- stage g: first test run failed on a race (child killed before it wrote its pid); patching global time.sleep broke the helper too; waiting for the pid file and patching a namespace would have saved 2 turns.
- stage 1: only trap was the DXGI rectangle being DPI-scaled in a non-DPI-aware process; running the real call before writing the test expectations would have found it a turn earlier.
- stage 2: the ddagrab adapter rule took 2 ffmpeg runs because `-f lavfi -i` silently ignores `-filter_hw_device`; testing with `-filter_complex` first (the sender's form) would have saved one.
- stage 4: most turns went to reading the sender's plan hooks, Pipeline, capture_win and latprobe shapes (5 reads); one test fix (a monkeypatched analyse that recursed into itself). A task line naming the exact Plan fields the sender reads (done here by the 7a section) plus the latprobe result keys would have saved two reads.
- stage 3: one pass; the analysis shape was read by running analyse() on the laptop fixture first, which fixed the message inputs in one turn.
- stage 7: the table run was cheap in turns but lost an hour: a `nohup ... &` inside a non-background Bash call ran alongside the real background run (two benches, contaminated rows, discarded); one run through run_in_background only, and a guard against a second bench, would have saved it. The RTX idles at 80 C, so the 75 C wait hit its 600 s cap in the first run.
- stage 8: ~25 turns; most went to reading the launcher's main/gate/stats paths and building a fake rig for main() (the 131 rig lacked `deadman.progress`); a shared launcher test rig in conftest (lead file) and a task line saying rc_gate does not exist yet would have saved 3-4 turns.
- stage 6: 6 turns; finding the stats keys took one grep over `stats[...]` plus one slice of `_run`; a task line listing the keys `_run` sets (send_fps, sent_prev, paused, idr_over_cap) and that step_up is not yet called would have saved that read.
- gates G4-G6 (2026-12-03, head 26612b5): 5 turns; the gate log holds only the summary line, the per-gate detail is in `logs/gates/<gate>.log` (not named in the prompt), and G4's 8-minute full suite dominated; a lane prompt naming that path and an `--only` on the touched test files would have saved two turns.
- gate fix G4/G5: most turns went to finding the failing test (the gate log has only the summary line, so a 7.5-minute full suite rerun); a gate log that keeps the FAILED lines and the ruff file:line would have made it 3 turns.
- gates G4-G6 after the gate fix (2026-12-03, head 17fefd6): 4 turns, all PASS (G4 833 passed 1 skipped in 416 s, G5 clean, G6 0 hard 0 notice); the 7-minute G4 dominated, and the cost is unchanged by a per-file --only run because the gate prompt wants the whole suite.
- review bb r1 fix: ~15 turns; most went to finding where `--tune-full` could run before goggles contact (launcher main + load_plan + plan cache key); a finding that named the owning lane of each file in its path (eyepiece_pc.py = t2-a) would have saved the detour of fixing the adversary test inside load_plan.
- ship bb r2 (2026-12-03, head c1c82d5): 4 turns (prompt, head/status check, verdict grep, edit); the verdict is the first line of the review file and the adversary's counts are one grep, so the ship prompt could name that grep directly.
