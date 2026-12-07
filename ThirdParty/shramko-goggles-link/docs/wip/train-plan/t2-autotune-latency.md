# T2 automatic tuning and latency (outline)

Superseded by the detailed lane files `t2-a-pipeline.md`, `t2-b-autotune.md`, `t2-c-latprobe.md`
(2026-12-01). Kept as the outline the lanes were written from.

Requirements: R21 (main part), R22 (core), R33. Starts after 1.3.0 is released. Detailed lane files are
written by the T2 lead from this outline and the pipeline / latency recon notes.

Evidence: on the laptop (Intel owns the 2560x1440 screen, RTX has no display) the product spends
~300 ms p50 from screen to socket; ffmpeg `-debug_ts` shows ~200 ms in scheduler queues before the CPU
scale filter, capture alone is ~35 ms, NVENC 4-5 ms. `ddagrab -> scale_qsv -> h264_qsv` costs
0.2 cores and leaves the RTX to the game. The goggles limit: 1920x1080, <= 100 fps, <= 60 Mbit/s CBR,
VBV 1-2 frames, IDR <= 1 MiB. `AccessUnitSplitter` adds one frame (waits for the next AUD).

## Lanes

| Lane | Owns | Delivers |
|---|---|---|
| t2-a-pipeline | `eyepiece-pc/eyepiece_pc.py` (`encoder_command`, `session`), `eyepiece-pc/annexb.py`, new `eyepiece-pc/capture_*.py` | GPU scale on the adapter that owns the screen; zero-copy QSV path on hybrids; owner without encoder: scale there, copy only 1080p nv12; capture never faster than the filter; AU sent when complete (frame-delimited output or PyAV, queue depth 1, drop old). Target: screen -> socket p95 <= 40 ms (latprobe fake). |
| t2-b-autotune | new `eyepiece-pc/autotune.py`, `eyepiece-pc/gpu_probe.py` (DXGI adapters, LUID, outputs, NVML temperature), settings file | Analysis at start (which GPU owns which monitor, which encoders open with full stderr), three presets (Latency / Simulator fps / Quality, table in the pipeline recon), linked limits (bits per pixel, goggles cap), step-down under load (100 -> 50 fps, bitrate -25 %) without dropping the link, `settings.json` per OS. Dual-GPU tests on the laptop with temperature logged (R33). |
| t2-c-latprobe | new `tools/latprobe/` (from recon prototype `latprobe.py`, `rawcap.py`), `eyepiece-pc/ep_protocol.py` additions | Screen-marker probe + PING/PONG clock fit + EP_FRAME join; `--target fake` as gate G9, `--target goggles` on the dev goggles; p50/p95/p99, duplicates, skips. Last stage: GoPro HERO13 stand (240 fps, control from `C:/dev/gopro-sync`) for the final number, one owner request. |

Order inside T2: t2-c first stage (fake target) lands early so t2-a can measure; t2-b consumes t2-a's
pipeline list through a contract `pipelines() -> [Pipeline(capture, scale, encoder, adapter_luid)]`.
Zeyphers' pose prediction: evaluated here only for the world-screen mode (does not reduce screen latency).

Unverified going in: segment B/C on goggles (bridge was busy during recon), why the GPU-scale variant
also measured ~300 ms, 165 Hz desktop vs 100 fps step, HEVC on goggles.

## User reports mapped to lanes (lead, 2026-12-03)

| Issue | What the user sees | Lane and stage | Check that closes it |
|---|---|---|---|
| #76 | GTX 1060 (one GPU, no second adapter): Uncrashed, Liftoff, TrypFPV "do not run" with the stream, FPV Freerider does | t2-b stage 4 (the game's GPU is the only encoder: plan and message case b), stage 6 (step-down keeps the link when the GPU is full); t2-a capture backend if the cause is exclusive fullscreen | Train G8: one heavy simulator in exclusive fullscreen and in borderless mode with the stream on a one-GPU plan (forced `--encoder h264_nvenc --preset fps`); the report's own log is still missing (asked in the issue) |
| #77 | "not smooth" at a counter of ~100 fps (TrypFPV) | t2-c: push intervals, repeats and skips in the latprobe summary are the pacing measure (average fps hides bursts); t2-a: FreshQueue drops and the capture path without the pre-filter queue (merged); t2-b: OPEN question for the next wave, stream fps against the monitor refresh rate (a 60 Hz monitor captured at 100 fps gives uneven repeats: the plan may have to pick the rate by `gpu_probe` refresh) | Train G9 goggles: push-interval p95 and repeats per preset recorded; a run with the desktop at 60 Hz next to the 165 Hz run before any claim |
| #79, #71 | Goggles 3 on 01.00.1300 (Windows) and 01.00.1600 (macOS): root shell in `u:r:su:s0` cannot write `/data/local/tmp`, the watchdog upload is refused, nothing installed | Lane H8 (not started): plan with a device-safety adversary only, after the `avc:` lines of a reporter arrive; nothing in train 2 changes the order "watchdog first" | Reporter's read-only output (asked in both issues) |
| #78 | Download page "does not open from the USA", "connection is not secure" | Site task (not this repository): the page answers 200 from four US locations; a mistyped host or `www.` reaches the server through wildcard DNS and fails in TLS | `www.` host serves a redirect with a valid certificate; mistyped names fail clearly |
