# t3-a-web360-l0: capture-and-encode path on NVIDIA (latency stage L0)

Brief: `C:/dev/ggl-wt/review-20/brief20-lat-l0.md`. Branch `t3-a-web360-l0` from `de363de`. Not confirmed on goggles.

## Status

- [x] Step 1 diagnosis (main PC: RTX 4090 driver 616.92, Windows 10 19045, desktop 3840x2160 30 Hz, owner using the PC)
- [x] Step 2 search for a no-copy NVIDIA chain: none works with the bundled ffmpeg on this PC (numbers below)
- [x] Step 3 (partial): `scale_d3d11` option names fixed (`width`/`height`), tests + negative control; NVIDIA keeps
  the copy path through the unchanged probe fallback. The rate fix (capture rate = desktop refresh) is L6's call.
- [x] L0b step 1 (brief `review-20/brief20-lat-l0b.md`): no-resize chain measured on a 1920x1080 region (below)
- [x] L0b step 2: no-resize chain first when the screen is 1920x1080 (NVIDIA only), probe ladder fallback, one line
- [x] L6 step 3: capture at the desktop's refresh rate behind `CAPTURE_AT_REFRESH` (default False; lead flips)
- [x] Step 4: `tests/test_native_chain_and_rate.py` 17 tests; NEG OK on `9166f8e` (whole file; ladder test alone)
- [ ] Lead: live `latprobe` at 1920x1080 60 Hz with the no-resize chain, then with `CAPTURE_AT_REFRESH = True`.

## L0b: the no-resize chain (1920x1080 region of the 4K 30 Hz desktop, no mode change, no window)

Script `U:/Temp/goggles-video/main-pc/l0b/region.py` (bundled ffmpeg 9.1; `ddagrab video_size=1920x1080
offset 0,0`, `h264_nvenc` product args, FLV pipe, stamp `settb=1/1000,setpts=RTCTIME` with `-enc_time_base
1:1000` so the ms are not quantised to 1/fps; first 20 % skipped; 12 s each). Log `l0b/matrix2.txt`:

| rate asked | no-resize pictures/s | ms p50 / p95 | copy (same region) pictures/s | ms p50 / p95 |
|---|---|---|---|---|
| 30 | 30.0 | 3.5 / 58.2 | 30.0 | 7.8 / 10.6 |
| 60 | 59.8 | 9.6 / 49.7 | 59.6 | 8.1 / 14.4 |
| 100 | 70.2 | 34.7 / 51.6 | 73.5 | 7.6 / 11.9 |

- On the card: verbose log `Using input frames context (format d3d11) with h264_nvenc encoder.`, no hwdownload
  (`l0b/fmt.txt`); NVENC converts bgra to 4:2:0 itself (stream `yuv420p(tv, bt470bg)`, High); colour of a
  64x64 corner after decode 190/214/231 against 189/214/233 downloaded raw (`nat.h264`).
- Keyframes: 12 in 12 s at 30 and 60 (the `-force_key_frames` period); 6 starts in a row worked (restart).
- Finding: the no-resize chain has a heavier tail than the copy chain on THIS desktop (deciles at 60:
  4 5 6 7 10 13 18 34 48 ms against 7 7 8 8 8 9 11 12 13). Not explained (NVENC waiting on the D3D11 texture
  while DWM composes at 30 Hz is a guess); NVENC `-surfaces 1/2/4` did not change it. A whole 1080p desktop
  at 60 Hz (the L5 case) is not measured here: the lead's latprobe decides; `NATIVE_GPU_CHAIN = False` turns it off.

## L0b/L6: what the code does (`eyepiece-pc/eyepiece_pc.py`, `capture_win.py`)

- `display_mode(display)`: EnumDisplaySettingsW of the monitor's GDI name (read-only), carried by `DdaOutput.name`
  from autotune's monitor list; a plain output index = unknown (no change). Here: `\\.\DISPLAY1 (3840, 2160, 30)`.
- `GPU_NATIVE = ('h264_nvenc',)`, switch `NATIVE_GPU_CHAIN = True`. `probe_gpu_path`: when the screen is 1920x1080
  the no-resize command is probed first (must open and ddagrab must report 1920x1080), then the scale chain,
  then the ladder's copy path as before; the GPU ladder line says `ok (no resize: ...)`, `ok (no-resize chain
  failed (...); scaling on the GPU instead)` or `no (... | ...)`. The session builds `native=True` only if that
  probe opened AND the size still is 1920x1080 (a later mode change gives the scale chain). AMD (AMF taking
  a bgra texture not measured) and Intel (vpp_qsv) unchanged.
- `CAPTURE_AT_REFRESH = False` (the switch the lead flips at the merge with L2b). `capture_rate()`: ddagrab only,
  rate = refresh when the monitor runs slower than the asked rate, never raised, read at session start and
  after every plan step (a mode change ends ddagrab, the new session reads it again); one line `capture at
  the desktop's N Hz instead of F fps (no repeated pictures)`.
- Places that assume a rate and what happens at the new one: grabber `framerate`, `_encoder_args` GOP and VBV
  (`fps`), `FreshQueue(fps)` late-drop age limit (2 periods), `EP_STREAM` to the goggles and the stats lines
  all take the same `fps` variable in `session`, so they follow. Autotune `StepPolicy` judges `plan.fps`
  (low = send < 95 % of it): the plan's fps is lowered with `dataclasses.replace` (policy kept), so 60 is
  judged against 60, not 100; its steps are 60 -> 50 fps, 30 -> bitrate only; a step-up above the refresh is
  capped again. `GUARD_FPS = 105` (pile-up) stays valid below 100. `ALLOWED_FPS`/`normalize_fps` (50/100 for
  `--fps`) unchanged: the user's 100 becomes 60 at a 60 Hz desktop. t3-b shown guard counts shown pictures,
  no rate inside. Probes still run at 100 (6 frames).

## ffmpeg used

Bundled `installer-out/dist/ShramkoGogglesLink/_internal/ffmpeg.exe`: `9.1-essentials_build-www.gyan.dev`, gcc 16.2,
`--enable-cuda-llvm --enable-cuvid --enable-d3d11va --enable-d3d12va --enable-ffnvcodec --enable-nvenc --enable-amf
--enable-libvpl` (no libplacebo, no vulkan, no opencl). Has `scale_d3d11`, `scale_d3d12`, `scale_cuda`, `pad_cuda`,
`hwupload_cuda`. `SHRAMKO_FFMPEG` (Shutter Encoder, N-113238, 2024) has no `scale_d3d11` at all. Cross-check build
`U:/Hermes/tools/ffmpeg-9.0.1-win32-x64/bin/ffmpeg.exe` (n9.0.1).

## Cause of the refusal (evidence: commands below, logs `U:/Temp/goggles-video/main-pc/l0/`)

1. `scale_d3d11` options are `width`, `height`, `format` (`-h filter=scale_d3d11`); the code wrote `w=`/`h=`:
   "Error applying option 'w' to filter 'scale_d3d11': Option not found" (the live log line). Fixed in this stage.
2. With the right names it still fails on this card: `[AVHWFramesContext] Could not create the texture (80070057)`,
   `Failed to configure output pad on Parsed_scale_d3d11_1` (trace). Same from `ddagrab`, from
   `testsrc2,format=nv12|bgra,hwupload` with `-init_hw_device d3d11va`, at 1080p->720p, with `format=bgra`, without
   `format`, positional `1920:1080:nv12`, and in ffmpeg 9.0.1. Not fixable from the command line.
3. `hwmap=derive_device=cuda`: "Failed to created derived device context: -40" (ENOSYS); `-init_hw_device cuda=c@d`:
   same -40. `hwmap=derive_device=d3d12va`: Invalid argument. So: no no-copy NVIDIA chain in this build.
4. `ddagrab` straight into `h264_nvenc` works (D3D11 bgra in), but NVENC has no resize: 4K out, receiver needs 1080p.

## What the copy chain costs per picture (ffmpeg to null or FLV pipe, no window, each 8-20 s)

`ddagrab` alone (`-c:v wrapped_avframe -fps_mode passthrough -t 8`): framerate 30 -> 30.0/s, 60 -> 60.0/s,
100 -> 62-66/s, 200 -> 65-67/s. The grabber itself cannot deliver 100 at 4K (ceiling ~65; Windows sleep quantum
15.6 ms is the likely cause, not proven). `dup_frames=0`: 2.6-3.0/s on this idle desktop (only real changes).
Adding `hwdownload,format=bgra` (33 MB per 4K picture): 41-42/s at 100 (one run 63/s: load-dependent); +CPU
bicubic+pad+nv12: 27/s (busy) to 51/s. Full copy chain with NVENC (`chains.py`, FLV pipe, capture stamp):

| chain at framerate 100 | out pictures/s | capture->packet ms p50 / p95 |
|---|---|---|
| today's copy (bicubic CPU) | 46.5-47.3 | 17.9-18.5 / 24.5-25.1 |
| CPU fast_bilinear | 52.2 | 17.3 / 22.7 |
| CPU scale kept bgra (NVENC converts) | 38.8 | 26.2 / 31.2 |
| 4K download -> hwupload_cuda -> scale_cuda | 40.5-42.4 | 19.8-20.8 / 26.6-27.2 |

At framerate 30: copy 25.3/s, fast_bilinear 27.1/s, dl_cuda 25.9/s; at 60: 31.2 / 31.4 / 33.1/s (the `-fps_mode vfr`
drop of pictures whose stamps collide in the 1/fps time base takes part of them; ms at 30/60 are quantised to
33/17 ms by that time base and are not used). Conclusion: the limit is the grabber (~65/s) and the 4K download
(~24 ms), not the CPU scale; moving the scale to CUDA does not help while the download stays.

## Answers for L6 (rate)

- 38 pictures/s with 838 skipped captures at a 30 Hz desktop: the program asks ddagrab for 100/s; ddagrab repeats
  each desktop frame (`dup_frames=1`) on its own timer, delivers ~65/s, the download + scale + vfr drop cut it to
  ~38-47/s, and these ticks are not aligned with the desktop's 30 presents: some presents are repeated, others are
  captured a tick late or overwritten before the next tick (the probe's "skipped").
- In-ffmpeg capture->packet is p50 ~18 / p95 ~25 ms; the live A p50 80 ms is mostly outside this chain (tick
  phase, pipe, reader, FreshQueue): L0's chain is not the whole hop.
- Proposal: request the desktop refresh rate (30 or 60) instead of 100 on the copy path: the grabber then delivers
  exactly that rate with no duplicates (30.0/60.0 measured) and the download keeps up at 30 (28/s measured with
  scale). 60 at 4K is at the edge (44-51/s with scale). Not run live; the effect on A is not measured.

## Not verified

- Goggles: nothing run live (rule 2). Not confirmed on goggles.
- 60 Hz desktop mode (the lead's live run does it; mode not changed here). Other NVIDIA cards and drivers: the
  texture failure may be driver-specific. AMD `scale_d3d11` with the new names: not measured (no AMD here). Intel
  unchanged (vpp_qsv untouched).
- The timer-quantum explanation for the ~65/s ddagrab ceiling is an inference, not measured.

## Commands (all with the bundled ffmpeg; full lines in `l0/chains.py` and the run logs)

`ffmpeg -filter_complex "ddagrab=output_idx=0:framerate=R[,CHAIN][v]" -map "[v]" -fps_mode passthrough
-c:v wrapped_avframe -t 8 -f null -`; NVENC runs: `python l0/chains.py SECONDS FPS NAMES` (FLV pipe with
`setpts=RTCTIME` stamp, product `_encoder_args`). Logs: `l0/run1.txt`..`run4.txt`, `pytest1.log`, `pytest2.log`.

## Checks

`ruff check` eyepiece_pc.py + test_encoder_command.py: All checks passed. Pipeline tests (7 files): 69 passed.
New test `test_scale_d3d11_uses_the_filter_option_names`: NEG OK on `HEAD` eyepiece_pc.py.

## Cost notes

- Most turns: proving that no GPU chain works (scale_d3d11 failed twice for two different reasons, then CUDA/D3D12);
  a brief that listed the bundled ffmpeg's filter options up front would save ~4 replies.
- L0b/L6: most turns went to the measurement script (the FLV ms were quantised to 1/fps until
  `-enc_time_base 1:1000`; first matrix wasted) and to reading the probe ladder + autotune step rules; the L0 script
  with a millisecond time base and a one-paragraph map of where `fps` flows in `session` would save ~5 replies.

## Checks (L0b/L6)

`ruff check` eyepiece_pc.py, capture_win.py, the new test: All checks passed. 13 pipeline/autotune/wiring test
files: 135 passed (`U:/Temp/goggles-video/main-pc/l0b/pytest.log`). NEG on `9166f8e`: whole new file NEG OK
(collection error: new names), ladder log test alone with old `capture_win.py` NEG OK (1 failed).

## Not verified (L0b/L6)

- Goggles: nothing run (rule 2). Not confirmed on goggles. No mode change: the real product probe of the no-resize
  chain at a 1920x1080 desktop never ran (only the same graph on a region); the region tail may differ.
- `CAPTURE_AT_REFRESH = True` in a real session (latprobe A, late drops) not run. AMD/Intel: no hardware here.
