# T5-A player360: our own 360 player, view follows the head, same stream into the goggles

Branch `t5-a-player360` from the train-2 contract commit (`train-2`). Read `00-common.md` first (device-safety
rules 1-11, gates, T2 ownership and contracts 6-10). Requirement R24 (first part). Owner decision 2026-12-02:
"360 earlier": this lane runs in the next train right after 1.3.1, beside lanes t2-a, t2-b, t2-c, in the same
pool of three. It replaces the `t5-a-player` row of the outline `t5-vr360-deovr.md`.
Code read: `train-131` = `849bada` (worktree `C:/dev/ggl-wt/p131-int`). Line numbers below are from that commit;
re-find by name on the T2 base. Source of the facts: vault note "Shramko Goggles Link — разведка 01.12,
360-видео и DeoVR" (prototype and raw data in `U:/Temp/goggles-video/recon-1201/L5/`).

## Goal and what the user sees

- **Choosing a file.** `ShramkoGogglesLink.exe --play360=<file>`; or drag a video file onto the exe or its
  shortcut (Windows passes the bare path as an argument; a known video extension maps to `--play360`); or
  `--play360` with no file opens the Windows "Open file" dialog (comdlg32 through ctypes, no new library).
  Files: equirectangular 360 and 180 (mp4, mkv, mov, webm). Stereo files (side-by-side or top-bottom, detected
  from the stream side data or the file name `_LR`, `_SBS`, `_TB`, `_3dh`, `_3dv`) are shown as the left / top
  eye, mono. Other projections (cubemap, EAC, GoPro `.360`) are refused with one clear line.
- **In the goggles.** The video around the user; turning the head turns the view (yaw, pitch, roll, 1:1).
  The start direction is "front" (yaw recentred on the first pose). The picture arrives through the same
  stream, encoder and goggles receiver as the desktop picture: nothing new on the goggles.
- **On the PC.** The console of the program (it is a console app today) shows the usual READY and 3 s stats
  line plus one 360 line: `360: <file> 01:23/10:00 | yaw 12 pitch -3 | fov 60 | pose 98 Hz age 6 ms |
  render p95 4.1 ms`. Keys in that console (msvcrt, no window library): Space pause/resume, Left/Right seek
  10 s, Up/Down seek 60 s, R recentre, + / - field of view (30-110 deg), Esc or Q stop (rc 0, normal stop
  path). The desktop is not captured while 360 plays: the user's screen stays free. One start line warns:
  "Turn slowly at first; stop if you feel sick." (constant inside `vr360/player.py`, because `orchestrator/**`
  is closed in T2).
- **Sound.** From the PC's default audio output (speakers or headphones on the PC), in sync with the picture.
  The goggles get no sound on our path (the stream is `-an`).

Out of scope (one line each): DeoVR partnership and the DeoVR app; stereo 3D in the goggles (both eyes get one
picture from VOP0, recon); YouTube 360 (next lane t5-b, below); late crop on the goggles; a PC preview window
(T3 shell); spatial / ambisonic audio; streams from URLs; goggles buttons as player controls.

## Entry points (849bada)

| What | Where |
|---|---|
| ffmpeg command today: capture input (`ddagrab`/`gdigrab`/`avfoundation`/`test`), `fit` scale+pad, `-fps_mode vfr -an`, encoder args, `-f h264 pipe:1` | `eyepiece-pc/eyepiece_pc.py` `encoder_command` (132); `_encoder_args` (89) |
| One session: socket to the receiver, `ep.stream_msg`, `EP_OP_HEADTRACK` on, `reader_loop` thread, ffmpeg `Popen(stdout=PIPE, stderr=PIPE)`, `StderrTail`, `FreshQueue`, `encoder_reader` with `PtsClock` | `session` (677-), `encoder_reader` (587) |
| Encoder and fps choice, probing | `working_pipelines` (237), `probe` (170), `run`/`_run` (823/842), `_stream_one` (917); T2: `capture_base.Pipeline` + `CaptureBackend.command` (contract 6), `autotune.plan` (contract 8) |
| **Head pose inside the process** | `reader_loop` (630): every `ep.EP_POSE` message -> `ep.parse_pose` -> `stats['pose'] = {t_dev_us, yaw, pitch, roll, active, source}` (degrees, float) and `stats['pose_t'] = time.monotonic()`; then `OpentrackForwarder.send` (617) to UDP 4242. Rate: 100 Hz per `docs/ARCHITECTURE.md:55` (goggles MCU quaternion, `headtrack.c`), not measured by us |
| Pose request | `session`: `if args.headtrack: sock.sendall(ep.ctrl_msg(ep.EP_OP_HEADTRACK, 1))`; the launcher always passes `--headtrack` (`shramko_goggles_link.py` `stream_args`, 935) |
| Pose wire format | `eyepiece-pc/ep_protocol.py` `_POSE = '<QfffBBH'` (t_dev_us, yaw, pitch, roll, active, source), `parse_pose` (98); `EP_OP_RECENTER = 1` exists (not used by this lane) |
| Sender options | `eyepiece_pc.parse_args` (972); launcher pass-through `STREAM_PREFIXES` (161, 936) |
| Frozen build | `packaging/ShramkoGogglesLink-Setup.spec`: only `ffmpeg.exe` and adb are bundled (no ffprobe); `hiddenimports` list |
| Recon prototype (CPU reference and self-test) | `U:/Temp/goggles-video/recon-1201/L5/vr360_view.py`, `selftest.json` (yaw <= 2.54 deg, pitch <= 2.56 deg; pose-ignoring NEG 92.5 deg; CPU p50 137 ms / p95 438 ms per frame) |

**Where the 360 source plugs in.** The frame path today is: capture input inside ffmpeg -> `fit` -> encoder ->
stdout -> `encoder_reader` -> `FreshQueue` -> socket. The 360 source replaces only the first two steps: ffmpeg
reads raw NV12 1920x1080 frames from its stdin (`-f rawvideo -pix_fmt nv12 -video_size 1920x1080 -framerate
<fps> -i pipe:0`, no `fit`), our player writes them. Everything after the encoder input is unchanged: encoder
args, AU splitting, `FreshQueue`, pile-up guard, health pause, idle dim, latency stats.

**Contract 15, frame source (t5-a defines and implements in its stage 5, after t2-a is merged).**
- `vr360.player.Player360(path, fps, fov, predict_ms, pose_fn, log)` with `input_args() -> [str]` (the rawvideo
  input above), `start(stdin)` (render thread writes one NV12 frame per tick), `capture_time(n) -> perf_counter
  us` of frame n (contract 7: pts = the moment the view was rendered, strictly increasing), `stop()`,
  `status_line() -> str`.
- `pose_fn() -> (pose dict | None, monotonic time)` reads `stats['pose']`/`stats['pose_t']` set by
  `reader_loop`; no socket, no UDP, no opentrack. The opentrack forward keeps working beside it.
- In the sender: `--play360 FILE`, `--fov360 DEG` (default 60), `--predict360-ms MS` (default "auto" = the
  session's `lat_total_p95_ms` from contract 10 when present, else 50; 0 = off). When `--play360` is set the
  `Pipeline.capture` is `pipe360`: `CaptureBackend.command` uses `Player360.input_args()` instead of a grabber,
  `session` opens ffmpeg with `stdin=PIPE` and starts / stops the player around it.
- **Encoder and presets.** Encoder choice, fps, Mbit/s, VBV and keyframes come from the same plan as the
  desktop (t2-b presets `latency|fps|quality`, contract 8); the input is system-memory NV12, which every
  encoder in `ALL_ENCODERS` takes (NVENC, QSV, AMF, x264). Capture-only fields (`monitor`, `scale`, zero-copy
  `adapter_luid`) are ignored for `pipe360`. The player renders at the plan's fps (100 on a GPU encoder, 50 on
  x264); t2-b's step-down lowers it the same way.

## Technical decision

**Render: our own GPU shader (moderngl, OpenGL 3.3, offscreen), with a pure-Python reference of the same math
as the test oracle.** Reasons:
1. *Head-turn latency is decoupled from the video.* The render loop runs at the encoder rate (100 Hz) and takes
   the newest pose for every output frame, re-using the last decoded video frame. With ffmpeg `v360` the view
   changes only when a new source frame passes the filter graph (25-60 fps) and after its queues; the pose
   would have to reach the graph as live commands (`zmq` filter, not known to be in the bundled build, or the
   interactive stdin command, which the product disables with `-nostdin`), and every yaw change rebuilds
   `v360`'s remap table on the CPU. Rejected as product path; checked once in stage 2 only to write the
   rejection down with a number.
2. *CPU is far too slow*: the recon prototype needs 137 ms p50 per 1920x1080 view; it stays only as the
   oracle (ported without numpy/OpenCV to plain Python on sampled pixels).
3. *Small dependency*: moderngl + glcontext wheels (MIT, a few MB), no numpy; buffers are `bytearray` /
   `memoryview`. OpenGL 3.3 exists on Intel Xe and RTX drivers. On the owner's hybrid laptop the default GL
   context lands on the Intel GPU (browsers do the same); a 1920x1080 sample of one texture is cheap there and
   leaves the RTX to NVENC and decoding. The log prints `GL_RENDERER`. No GL 3.3 (remote desktop, VM, basic
   display driver): refuse 360 with one line, the desktop mode still works.
4. *Stream contract unchanged*: the shader writes NV12 directly (Y pass + UV pass), so the encoder gets the
   same pixel format as today; no extra colour conversion in ffmpeg.

**Head-turn latency.** Motion-to-photon = pose age (USB, <= 10 ms sample interval) + render (target < 5 ms) +
encode (NVENC 4-5 ms, recon) + send + goggles decode (3-18 ms) + display FIFO (up to 60 ms): recon estimate
40-100 ms, not measured for this path. Screen capture (32-48 ms in the recon) and the ffmpeg pre-filter queue
that t2-a fights are not in this path at all. Defence: pose prediction on the PC by angular rate
(`vr360/pose_predict.py`: rate from the last 5 poses using `t_dev_us`, low-pass, horizon = `--predict360-ms`,
clamp 120 ms and 300 deg/s, yaw wrap at +-180). Late crop on the goggles (render wider, crop by a fresh pose)
needs a receiver change and a display-HAL crop call nobody has found: out of scope (see device safety).

**Decoding.** A second ffmpeg process per file: `-hwaccel auto` (d3d11va on Windows; falls back to software by
itself), output raw NV12 at a capped size to a pipe, paced by the audio clock; the player keeps the newest
decoded frame as a texture. Probing uses `ffmpeg -i` stderr (no ffprobe is bundled): size, fps, codec,
duration, `spherical`/`stereo3d` side data. Size cap default 3840x1920; stage 3 measures whether 5760x2880
(Insta360 5.7K) fits the pipe and makes it the default when it does. Known limits (vendor spec, not checked on
this laptop): RTX 30 NVDEC and Intel 11th gen decode HEVC, VP9, AV1 up to 8K, but H.264 only up to 4096 wide;
5.7K/8K H.264 files decode on the CPU (8 cores; speed unknown) and the player then shows the decoded rate in
its line and drops source frames, never pose updates. Resolution versus field of view: at the goggles'
~44 deg horizontal field over 1920 px (recon) a 5.7K equirect gives ~16 px/deg against 43.6 px/deg of the
panel, so the picture is soft at 1:1; default `--fov360` 60 is a compromise, the keys change it.

**Sound.** A third ffmpeg process decodes the audio to s16le 48 kHz stereo into a pipe; `vr360/audio_win.py`
plays it through winmm `waveOut*` (ctypes, no library) on the PC's default output. `waveOutGetPosition` is the
master clock for picking the video frame; a file without audio uses `perf_counter`. Pause and seek restart both
decoders at the same position. macOS: no 360 in this lane (the Mac launcher belongs to train M).

## Stages

| # | Kind | Files (all new unless marked) | Ready test without goggles | Commit |
|---|---|---|---|---|
| 1 | by spec (sonnet) | `eyepiece-pc/vr360/__init__.py`, `vr360/view_math.py` (pose -> rotation, output pixel -> direction -> equirect u,v; 180 mode; stereo half; recentre; pure Python), `vr360/pose_predict.py`; `tests/test_vr360_math.py`, `tests/test_vr360_predict.py` | `test_vr360_math`: port of the recon self-test on sampled pixels: a procedural equirect where each 5 deg cell has its own colour; for a 200-pose trace (yaw +-90, pitch +-30, roll +-10) the centre pixel decodes back to the pose within 5 deg, an off-centre pixel proves roll sign; built-in negative control: the same check on a renderer that ignores the pose must fail (> 45 deg). `test_vr360_predict`: constant rate 120 deg/s predicted 50 ms ahead within 1 deg; wrap 179 -> -179 gives no 358 deg jump; noise at rest (+-0.2 deg) drifts < 0.5 deg; clamp holds. Plain asserts, < 5 s, runs in CI. | "vr360: view math and pose prediction (stage 1)" |
| 2 | think (opus) | `vr360/gl_view.py` (moderngl standalone context, NV12 in as Y + UV textures, NV12 out 1920x1080 by two passes, `read_into` a reused buffer), `scripts/vr360_bench.py`; `tests/test_vr360_gl.py` | Renders the stage-1 colour equirect at 20 poses; the colour at 9 sample points per view equals the `view_math` reference (same cell, or neighbour cell on a border); pose change moves the picture (NEG inside: fixed-pose call must fail). `vr360_bench.py` prints render + readback p50/p95 at 100 Hz and `GL_RENDERER`; ready when p95 < 6 ms on the lane PC's default GL adapter. Skip with reason when moderngl or GL 3.3 is missing (hosted runners); a skip is not a pass. Also records once, in Status, the `v360` rejection numbers (`ffmpeg -h filter=v360` command list, one 8K frame remap time). Skip style: `tests/test_x264_stream.py`. | "vr360: GPU view renderer (stage 2)" |
| 3 | think (opus) | `vr360/decode.py` (probe via `ffmpeg -i`, projection/stereo detection, refuse non-equirect, hwaccel decode to capped NV12, seek), `vr360/audio_win.py` (waveOut, clock, injectable sink); `scripts/vr360_run.py --make-test-clip` (lavfi `geq` colour cells 3840x1920 + 1 kHz beep each second, H.264 and HEVC); `tests/test_vr360_decode.py`, `tests/test_vr360_audio.py`, `tests/fixtures/vr360/` (tiny names-only fixtures, no video files in git) | Decode: a generated 6 s clip gives the expected frame count +-1, size after cap, monotone times; seek to 3 s lands within 0.5 s; `_LR`/`_TB` names crop to the left/top half (colour of the cell proves which half); a cubemap-tagged name is refused with the refusal line. Audio: with a fake sink consuming at real time the clock advances 1.0 s +-2 % per second and stops while paused. Also measures pipe throughput at 3840 and 5760 width on the lane PC (MB/s, decoded fps) into Status. Skip when ffmpeg is missing. | "vr360: decoder and audio clock (stage 3)" |
| 4 | think (opus) | `vr360/player.py` (`Player360`, render thread, frame pick by audio clock, prediction, recentre, keys via msvcrt, status line, file dialog `pick_file()`), `scripts/vr360_run.py` (dev entry: file + `--pose-trace trace.json` -> real ffmpeg encoder -> `.h264` file, no goggles); `tests/test_vr360_player.py` | End to end without goggles: colour-cell clip + a yaw sweep trace -> `Player360` -> ffmpeg libx264 with the product's `_encoder_args` -> file; decode the output back and read the centre cell of each frame: yaw/pitch follow the trace within 5 deg, right turn shows the cell to the right (no mirror); `capture_time` strictly increasing; no frame lost between player and file (count). NEG: the same test with `pose_fn` returning a constant pose must fail. No pose at all for 2 s: the player keeps the front view and its status says `no head pose from goggles`. | "vr360: player loop and controls (stage 4)" |
| 5 | by spec (sonnet), **after t2-a and t2-b are merged into `train-2`** | `eyepiece-pc/eyepiece_pc.py` (contract 15 only: three options in `parse_args`, `pipe360` in the T2 capture backend, `stdin=PIPE` + player start/stop in `session`, pts from `capture_time`); `shramko_goggles_link.py` (`--play360`, `--fov360`, `--predict360-ms` in `STREAM_PREFIXES` and usage; a bare video path maps to `--play360=<path>`); `tests/test_play360_args.py` | The ffmpeg argv for `pipe360` has the rawvideo `pipe:0` input and no grabber and no `fit`, and the same encoder args as the desktop for each encoder; `parse_args(['--play360', 'x.mp4'])` sets the options; the launcher's argv building passes `--play360=...` and maps a dropped `C:\v\a.mp4` (tested on the function that builds `stream_args`, never by starting the launcher, p131 rule). G2 still passes (t2-a's selftest, unchanged). NEG with `neg_control.py --files eyepiece-pc/eyepiece_pc.py shramko_goggles_link.py`. | "vr360: wire the player into the sender and launcher (stage 5)" |

Negative controls: stages 1, 2 and 4 carry the pose-ignoring renderer inside the test (as in the recon); a NEG
by old ref is meaningless for new files (import error), so `neg_control.py` is used only for stage 5. Each
stage: G4 on its own tests, G5 on changed files, G6.

### File ownership (no overlap with t2-a, t2-b, t2-c)

| File | Owner |
|---|---|
| `eyepiece-pc/vr360/**` (new) | t5-a |
| `scripts/vr360_bench.py`, `scripts/vr360_run.py` (new) | t5-a |
| `tests/test_vr360_*.py`, `tests/test_play360_args.py`, `tests/fixtures/vr360/**` (new) | t5-a |
| `eyepiece-pc/eyepiece_pc.py` | t2-a for the whole train until t2-a is merged; then t5-a stage 5, contract 15 lines only |
| `eyepiece-pc/capture_base.py` (t2-a, new in T2) | t2-a; t5-a stage 5 adds the `pipe360` backend after the merge (or a new `vr360/backend.py` if t2-a's interface takes a registered backend: preferred) |
| `shramko_goggles_link.py` | t2-b (STREAM_PREFIXES, usage) until t2-b is merged; then t5-a stage 5, its three prefixes and the dropped-file mapping only |
| `packaging/ShramkoGogglesLink-Setup.spec` (`hiddenimports` for `vr360.*`, moderngl/glcontext collect), build environment (`pip install moderngl`), `THIRD_PARTY.md`, `packaging/licenses/` (moderngl, glcontext MIT), `docs/FAQ.md` / `README.md` 360 text, `docs/agent-map.md` row, `tests/conftest.py` | lead only (t5-a writes the exact lines it needs into its Status) |
| `ep_protocol.py`, `latency.py`, `tools/latprobe/**`, `gpu_probe.py`, `autotune.py`, `selftest.py`, `orchestrator/**`, `goggles-mods/**` | not touched by t5-a |
| `docs/wip/train-plan/t5-a-player360.md` | t5-a |

Shared files touched: only `eyepiece_pc.py`, `capture_base.py` and `shramko_goggles_link.py`, and only in stage 5,
strictly after the owning T2 lane is merged; plus the lead-only packaging lines.

## Device safety

This lane does not touch USB, DUML, adb, `/vendor`, `/system`, SELinux, the watchdog or the goggles receiver.
It changes only what ffmpeg reads before the encoder; the stream the goggles receive keeps the contract of
`docs/ARCHITECTURE.md` (1080p exact, 1 reference frame, no B-frames, AUD, IDR period, one slice per frame),
because the encoder arguments are the same function. Invariant: **with `--play360` the encoder argv after the
input is byte-identical to the desktop argv for the same encoder and plan** (stage 5 test).

Goggles-side items left out on purpose, each a risk with a no-goggles alternative:
- Late crop on the goggles by a fresh pose (recon idea 2): needs a receiver rebuild and an unknown display-HAL
  crop call. Alternative here: PC prediction. A later lane only after a read-only search for that call.
- Recentre through `EP_OP_RECENTER`: not needed; recentre is a PC-side yaw offset.
- Goggles buttons as player keys: the 1.3.1 bridge captures them (`-b`), mapping them would change receiver
  behaviour; keys stay on the PC.
- Health: a moving 360 picture can make users sick (latency 40-100 ms estimated). Warning line at start; slow
  turns advised; prediction on by default. Idle dim stays active (a paused video is a still picture).

## Live check G8 for this lane (lead, once per train, after G7)

Lock `C:/dev/.goggles-lock`, Integra off (rule 3), built exe only, evidence in
`U:/Temp/goggles-video/t5a/<step>/` (console, runlog, the player's per-frame log `frame, pose_t, yaw, pitch`).
Test clip: `scripts/vr360_run.py --make-test-clip` (colour cells with yaw/pitch numbers drawn in each cell,
beep every second), plus one real 5.7K or 8K equirect file of the owner's (path chosen by the lead).

| Step | What | Pass |
|---|---|---|
| V1 | `--play360=<test clip>` | READY <= 60 s; the `360:` line appears <= 10 s after READY; `send_fps` >= 45 for 120 s; goggles `shown` grows >= 45/s; no decoder errors in `eyepiece.log`; `pose` in the 360 line >= 90 Hz (that is the first measurement of the pose rate) |
| V2 | Goggles still on the stand, 60 s | view yaw drift <= 2 deg (360 line); camera at the eyepiece sees the same cell number at start and end |
| V3 | Head turn (in the owner's one camera-stand visit of T2, no separate call): turn right ~90 deg, back, look up ~30 deg | camera at the eyepiece shows the cell numbers moving right by 90 +-15 deg and up by 30 +-10 deg, no mirror; per-frame log shows the same; latency is reported only if t2-c's camera tool ran in the same session (no limit set) |
| V4 | Keys in the console: Space (5 s), Right x2, R | picture still while paused, `shown` keeps growing; time +20 s +-1 s; yaw 0 after R |
| V5 | Sound | PC output plays the beeps; the 360 line's clock advances 60 s +-1 s in 60 s (the lead cannot hear: by the clock, and by the owner during V3) |
| V6 | Real 5.7K/8K file, 120 s | runlog `decode:` line names the codec, size and hwaccel used; `GL_RENDERER` line; render p95 < 6 ms; `send_fps` >= 45; decoded fps reported (no pass limit: H.264 above 4096 may decode slower, recorded) |
| V7 | Esc | rc 0, stock state as the 1.3.1 S5 check, no RECOVERY text |
| V8 | `--play360` on a non-equirect or broken file | one refusal line, rc not 0, no adb lines in the runlog (refused before any goggles step) |

## Estimate and waves

Five stages, one worker each (2 sonnet, 3 opus), one adversary review, one lead merge: about 7 agent runs.
Size: stages 1-4 new code ~900-1200 lines plus tests; stage 5 ~60 lines in shared files.

Pool of three, together with T2:
1. Wave 1: t2-a (critical path), t2-c stages 1-2 (early merge a), t2-b stage 5 + `gpuload.py` (early merge b).
2. Wave 2 (first free slot after an early merge): t5-a stages 1-4 (new files only, no wait on anyone);
   t2-a and t2-b continue.
3. Wave 3: after t2-a and t2-b merge: t5-a stage 5 and t2-c stages 3-4 in parallel (different files).
4. Merge order: early a, early b, t2-a, t2-b, t5-a, t2-c. 360 ships in 1.4.0 if t5-a passes review and V1-V8
   in time; otherwise in 1.4.1 without holding 1.4.0.

What can go wrong:
- Pipe throughput: 5.7K NV12 at 30 fps is ~750 MB/s into Python plus ~310 MB/s out at 100 fps; may not hold on
  the laptop -> cap 3840 (softer picture). Measured in stage 3.
- H.264 files wider than 4096 decode on the CPU; may fall below the source frame rate (picture stutters, head
  turns stay smooth).
- GL context in the frozen exe (glcontext loading `opengl32.dll`) untested; Optimus could put it on the RTX
  instead of Intel (fine either way, logged).
- Motion sickness from 40-100 ms latency even with prediction; prediction overshoot at turn stops.
- t2-a's `session` refactor moves the hook point; contract 15 keeps stage 5 small, but it must be re-read.
- Build size grows by moderngl/glcontext; licence lines needed (lead).

## Not verified

- Pose rate 100 Hz and pose jitter: from `docs/ARCHITECTURE.md` and `headtrack.c`, never measured on the PC;
  V1 is the first measurement. Whether `active`/`source` fields mean "IMU valid" is not checked.
- Sign conventions of yaw/pitch/roll from the goggles (right turn = positive yaw?) not checked; V3 decides,
  `view_math` has one sign table to flip.
- Goggles horizontal field of view 44 deg: recon number, not measured.
- The recon prototype numbers (error <= 2.6 deg, 137 ms CPU) were produced by the recon run; not re-run here.
- Motion-to-photon 40-100 ms: estimate from the L4 analysis, not measured for this path.
- Whether the bundled ffmpeg has `v360` commands and `zmq`; NVDEC/QSV limits on this laptop (vendor specs only);
  waveOut latency and drift; moderngl in PyInstaller onefile.
- Nothing here was run: no code, no goggles, no ffmpeg (planning only).

## Next lane t5-b: YouTube 360

Approach (recon, path B): a local page with the official YouTube IFrame Player API; the sender's pose
(contract 15's `pose_fn`, served to the page by a small local HTTP server with Server-Sent Events, stdlib only)
drives `setSphericalProperties({yaw, pitch, roll, fov, enableOrientationSensor: false})` up to 100 Hz; the page
runs in a browser app window (`msedge --app=...`) on the captured monitor and reaches the goggles through
normal screen capture (t2-a pipeline, t2-b `--monitor`). Checked by `getSphericalProperties()` and by the
frame shift between captured frames against the yaw change. Rules: no downloading (yt-dlp forbidden by
YouTube terms), player UI and ads not hidden.
Size: 3 stages (page + server + pose feed by spec; window placement and capture of that window, think; tests
with a headless browser where possible), ~4 agent runs, one live item. Smaller than t5-a because YouTube
decodes and renders.
Depends on: whether the embed works from `localhost` (Referer requirement since autumn 2025, error 153;
unverified; fallback = a page on our site domain, then legal/privacy text); the capture latency t2-a achieves
(YouTube adds the screen-capture path that t5-a avoids, so head turns lag more); smoothness of 100 calls/s to
the API (unverified); browser fullscreen without hiding YouTube's UI.

## Status

- [x] Plan written (2026-12-02, planner, branch `plan-t2-m`)
- [x] 1. view math + prediction, tests in CI (13 tests pass in 0.11 s; built-in NEG: pose-ignoring renderer > 45 deg; predictor dead band 10 deg/s, smooth 0.2; sign table SIGN_YAW/PITCH/ROLL in view_math.py)
- [x] 2. GPU renderer, bench, `v360` rejection numbers (6 tests pass in 0.55 s incl. built-in NEG; render+readback
  p95 4.01 ms and PC-side budget p95 8.75 ms on the RTX with render-on-pose; on the default adapter (Intel UHD)
  p95 5.24 ms at light load but 7.3-10.4 ms while other agents load the PC (CPU 61-69 %): see "Stage 2 result",
  adapter choice for stage 4 there)
- [x] 3. decoder + audio clock, pipe throughput numbers (26 tests pass in 15.5 s: 21 decode incl. a real
  6 s 3840x1920 clip, 5 audio incl. a real waveOut smoke; 4 MB pipe 692 -> 1411 MB/s; cap stays 3840: see
  "Stage 3 result")
- [x] 4. player loop, end-to-end test without goggles (5 tests pass in 16.8 s: sweep yaw +-90 through libx264
  with `_encoder_args`: 357 frames written = 357 in the file, 329 checked, yaw err max 2.21 deg, pitch 2.41 deg,
  right-of-centre pixel right in all 329; built-in NEG (constant pose) yaw err 90.0, 279 bad; PC budget pose ->
  encoder input p95 11.9 ms (<= 15); see "Stage 4 result")
- [x] 5. wiring after t2-a/t2-b merge, NEG, lead lines (2026-12-03): `train-2` (a8a5e23) merged as 39ffdf5, no
  conflicts. Wiring 7bd7465: sender `parse_args` `--play360 FILE`, `--fov360 DEG` (30-110, default 60),
  `--predict360-ms MS|auto` (0-200, default auto = `lat_total_p95_ms` else 50); backend `vr360/backend.py`
  (`Pipe360Backend`, `RenderPts`); `encoder_command(..., capture='pipe360', pipe_input=...)` = rawvideo `pipe:0`, no
  grabber/fit/stamp, same `-fps_mode` tail as the desktop; `_run` probes encoders on testsrc via the backend, forces
  Annex-B and headtrack; `session` Popen `stdin=PIPE`, player start/stop around each encoder, position kept across
  restarts (`Player360.start(pos_s=)`), pts = `capture_time(n)`, latency trusted (`RENDER_CLOCK`), Q/Esc ends the run
  ('player quit'), player status first in the 3 s line. Launcher: three keys in `STREAM_PREFIXES` /
  `STREAM_VALUE_FLAGS` / usage; `dropped_video()` maps a bare video path; `play360_option()` refuses no file /
  not a 360 video after `sender_args`/`monitor_option`, before `take_instance_guard` (so before adb, USB, goggles);
  the probe is handed to the sender (`args.play360_info`). Tests `tests/test_play360_args.py` 23 passed (incl. one
  session: fake player, real ffmpeg libx264, fake receiver, pts == render times); NEG OK (`neg_control.py --ref HEAD
  --files eyepiece-pc/eyepiece_pc.py shramko_goggles_link.py`: 15 failed, 8 passed on old code). Touched tests
  (launcher, t2w fixes, sender, spec, vr360, framing, latency, resume, monitor, play360): 222 passed + spec fix;
  G2 selftest libx264 300 frames rc 0; ruff clean on touched files.
  Lead lines done here on the lead's instruction: spec (vr360.* listed always, `collect_submodules('moderngl')` and
  `('glcontext')`), `tests/test_spec_hiddenimports.py` conditional-vr360 test replaced (the sender now imports
  vr360.backend in every build), `THIRD_PARTY.md` (+ packaging copy) ModernGL and glcontext MIT rows,
  `packaging/licenses/moderngl-LICENSE.txt`, `glcontext-LICENSE.txt`, `docs/FAQ.md` "Can I watch a 360 video".
  Left to the lead: build environment `pip install moderngl` (5.13.0 + glcontext 3.2.0 on the lane PC), a
  `docs/agent-map.md` row (`vr360/backend.py`: pipe360 backend, `RenderPts`; `eyepiece_pc.new_player360`,
  `predict360_ms`; launcher `dropped_video`, `play360_option`), README 360 line if wanted.
  Full suite on 230b234: 1045 passed, 1 skipped in 444.5 s, rc 0, log `C:/dev/ggl-wt/review-t2/t5a-s5-pytest.log`.
- [x] G4 (own tests): 731 passed, 1 skipped in 604 s; G5 PASS (ruff: All checks passed); G6 PASS (scan_injection 0 hard, 0 notice); run on HEAD `ed43775` (stages 1-4), `gates.py --only G4,G5,G6 --base train-2`, log `C:/dev/ggl-wt/review-t2/gates-t5-a-G456.log`
- [x] review p1 round 1 (HOLD, 5 findings), all fixed, `tests/test_vr360_review1.py` (7 tests, NEG OK against 643bff1; lane tests 57 passed, ruff clean):
  1 audio sink failure at start or seek -> `AudioPlayer` falls back to `PerfClock` at the same position, one log line; `Player360.start` stops everything and re-raises on any failure after the render thread began.
  2 frame gate is now a schedule of `1/fps` (one catch-up of half a period): at most fps+1 frames in any second.
  3 tiled equirect with non-zero or unreadable bounds is refused.
  4 `SHIM_MCCOMPAT` is removed right after the first GL context attempt (children never inherit it).
  5 probe: timeout and OSError become `Refused`.
- [x] review `SHIP`; lead G8 V1-V8
- [x] SHIP: reviewed head a138df3ea1331f7799606e0469e645ae9f306fc9; review files C:/dev/ggl-wt/review-t2/p1-r2-review.md; live notes: none
- [x] Stage 5 review r1 (`t5a-s5-r1.md`, SHIP, minors): full suite on 230b234 was 1045 passed, 1 skipped in 444.50s (rc 0).
- [x] Stage 5 review r1 fixes (lead's pick; one commit, the four items share `eyepiece_pc.py`), `tests/test_play360_fix1.py` 11 tests:
  m4/m5: `play360_option` now also runs `play360_gl_ready()` (thread, limit `PLAY360_GL_TIMEOUT_S` = 10 s):
  `gl_view.check_gl()` = import moderngl + one GL 3.3 standalone context on the player's adapter (same discrete
  hint) + release; refusal "<GLUnavailable line>: nothing was started" before the instance guard, adb, USB,
  goggles. Real check on the lane PC: RTX 3070 context in 0.384 s. Not run for sessions without `--play360`.
  A StreamError of a 360 run now says "The 360 player stopped on this PC..." instead of "could not encode the screen".
  m6: `_stream_one` counts player deaths in a row (`total['player_deaths']`, `PLAYER360_MAX_DEATHS` = 3), then
  `total['done']` = the normal end (on_stop / stop_once, as 'player quit'); any other end resets the count.
  m1: `RenderPts` marks a read-time pts and a render time moved up past it; the send loop asks `trusted(pts)`
  (`stats['render_pts']`). m2: `encoder_reader` calls `pts_clock.skip()` for AUs dropped by the 1 MiB cap.
  Texts: FAQ (early checks, last picture stays until Q/Esc/Ctrl+C, fov 30-110, prediction 0-200), help and usage range.
  Checks: touched tests 67 passed (fix1, play360_args, vr360_review1, vr360_gl, vr360_player, launcher_passes_tuning,
  spec_hiddenimports); NEG OK vs 230b234 (11 failed on old code); m2 alone NEG OK with only `eyepiece_pc.py` old
  (pts 1002000/1003000 instead of 1004000/1005000); G2 selftest libx264 300 frames rc 0; ruff clean.
  Full suite on 886bc4d: 1 failed, 1055 passed, 1 skipped in 447.38s (log `C:/dev/ggl-wt/review-t2/t5a-fix1-pytest.log`);
  the failure was `test_start_notice::test_no_banned_phrases[docs/FAQ.md]` ("200 ms" is a banned phrase), FAQ
  reworded to "from 0 (off) to 200"; test_start_notice + fix1 then 23 passed. Full suite not re-run after that.
  Known limitations (not fixed, lead's decision): the early GL check does not compile the shaders or allocate
  textures, so a driver that makes a context but fails later still fails after the goggles start (now with the
  360 text); a hung driver leaves the daemon check thread behind (the program exits on the refusal);
  m5 build-env check (spec fails without moderngl) is the lead's build item, the runtime check above covers its
  effect; m7 `stop_pipeline` stops the player (5 s join) before `p.kill()`, so a stall restart waits 5 s;
  n1 `dropped_video` runs before the `--bind-winusb` check; n3 FAQ lists mp4, mkv, mov, webm while .m4v and .avi
  are also mapped; n4 `--selfcheck video.mp4` ignores the video. m1/m2 wiring in the send loop is covered by unit
  tests of `RenderPts`/`encoder_reader`, not by a session test.
- [x] Stage 6 (2026-12-03, round-2 open items m8, m9, m10, m5 build side), `tests/test_play360_fix2.py` 7 tests,
  helper `tests/vr360_gl_children.py`:
  m8: `play360_gl_ready` runs `gl_view.check_gl_child` in a spawn child process (`PLAY360_GL_CHECK` = the function
  it runs, default `check_gl`); the parent waits `PLAY360_GL_TIMEOUT_S` on a pipe and terminates the child when the
  limit passes; same refusal text; a child that dies without an answer is refused too ("ended without an answer").
  Still before the instance guard, adb, USB, goggles. The launcher's `__main__` now calls
  `multiprocessing.freeze_support()` first (frozen build: the check child is the same exe and must never reach
  `run()`); a test checks that order. fix1 tests moved from in-process patches to child functions.
  m9: `_stream_one` counts an 'encoder stalled' restart of a 360 run (`args.play360`) as a player death; three in a
  row end the session ("no picture from the player for 5 s"); a screen session stall is still a plain restart.
  m10: FAQ: a damaged file "can leave the last picture in the goggles or restart the player; after three such stops
  in a row the session ends. Q, Esc or Ctrl+C stops it at any time."
  m5 build: `pip install moderngl` into the build Python (Store 3.11, PyInstaller 6.12.0): moderngl 5.13.0,
  glcontext 3.2.0; `collect_submodules` there gives `moderngl, moderngl.mgl` and `glcontext, glcontext.empty,
  glcontext.wgl`. The spec raises SystemExit when any of moderngl, moderngl.mgl, glcontext, glcontext.wgl is not in
  hiddenimports; tested by running the spec's lines with a fake `collect_submodules`. Full build not run (G7).
  Checks: fix2 + fix1 + spec_hiddenimports + start_notice + play360_args + vr360_gl: 62 passed in 10.25 s; ruff
  clean on touched .py files; NEG OK vs c5f6929 (`--files shramko_goggles_link.py eyepiece-pc/eyepiece_pc.py
  eyepiece-pc/vr360/gl_view.py`, the m8 GIL-hang test and the m9 stall test: 2 failed on old code, the old thread
  check held the program about 10 s against a 1 s limit; the old loop restarted past 6 sessions).
  Not verified: the child process in the frozen onefile exe (freeze_support path) and a real hanging driver;
  the lead's G7 build and an exe run with `--play360` under a live task would show it.
  Outside the ownership table, for the lead to note: the two `__main__` lines in `shramko_goggles_link.py`.
- [x] Stage 6 fix (2026-12-03, review `review-t2/t5a-s6-r1.md` SHIP, minors m1 m2 m3), `tests/test_play360_fix3.py`
  8 tests (adversary m2 and q5 tests ported):
  m3: `selfcheck()` on Windows runs `play360_gl_ready()` once (the same spawn child as `--play360`), after the
  receiver-files line and before the PnP/USB lines, and prints ONE line; PASS/FAIL unchanged; no USB, adb or goggles
  in that step. Exact text for G7 (grep `INFO  OpenGL for the 360 player: `):
  success: `INFO  OpenGL for the 360 player: <GL_RENDERER>` (the renderer string itself not measured here);
  refusal: `INFO  OpenGL for the 360 player: 360 player needs OpenGL 3.3: <reason>` (e.g. `... the graphics driver
  did not create a context within 10 s`); whitespace inside the text is folded to one line.
  m2: `PLAYER360_GOOD_RUN_S = 30.0` in `eyepiece_pc.py`: a death or 360 stall of a session that ran >= 30 s with
  pictures starts the count again (counts as 1); three stops close together still end the run.
  m1: the end line is now `The 360 session stopped 3 times in a row (last: no picture from the encoder for 5 s).
  Ending the session.` (deaths keep the player's own error text after `last:`).
  Checks: fix3 + fix2 + fix1 + spec_hiddenimports + play360_args + adversary r1: 72 passed in 11.10 s; ruff clean;
  NEG OK vs 214523e (`--files shramko_goggles_link.py eyepiece-pc/eyepiece_pc.py`, fix3: 7 failed, 1 passed on
  old code; the passing one is the guard "stops close together still end the run").
  Not verified: the line from the built exe (G7) and the renderer string of a real driver through `--selfcheck`.

## Cost notes

- Stage 6 fix (2026-12-03, ~10 replies): most turns went to reading the brief chain (fix brief, prompt, stage brief,
  findings, adversary tests); a fix brief that inlined the three rules and the test paths would have saved two.

- Stage 6 (2026-12-03, ~16 replies): most turns went to making the NEG fail for the real reason (a GIL-holding
  hang: catastrophic regex) and moving the fix1 tests off in-process patches; a note in the review that the check
  tests patch the parent would have saved two.

- Stage 5 r1 fixes (2026-12-03, ~20 replies): most turns went to finding the hook points (launcher refusal,
  `_stream_one`, reader drop path, send-loop trust); the review's file:line anchors made it cheap. Splitting the
  four fixes into four commits was skipped because they share one file; a per-item file split would allow it.

- Stage 5 wiring (2026-12-03, ~40 replies): most turns went to reading `session`/`_run`/launcher `main` in slices to
  find the hook points, and one heredoc edit that ate a backslash; a contract-15 hook list with line anchors in the
  plan (or agent-map rows for `session` internals) would have saved about eight reads.

- SHIP record (2026-12-03, ~4 replies): most turns went to reading the t2-ship prompt and the status file; the status file's Status section could carry the reviewed head and review file path in a fixed template so the record is one edit.

- Review p1 r1 fix (2026-12-03, ~12 replies): most turns went to wiring fake-view player tests; a shared fake-view fixture in tests would have saved two.

- Gates G4-G6 (2026-12-03, ~8 replies): the 10-minute G4 run went to the background and waiting on it cost turns; a per-gate timing note in ENV.md (G4 ~10 min) or a `--background` flag in gates.py would have let the run start with a known wait.

- Planning (2026-12-02, ~12 replies): most turns went to reading the T2 plans to find free files and the hook
  point in `session`; a T2 ownership table with "free after merge" marks would have saved two reads.

- Stage 2 (2026-12-02, ~25 replies): most turns went to readback experiments (R8 vs RGBA, PBO, BGRA, priority) on a PC loaded by other agents; a quiet machine or a fixed CPU-load note in ENV.md would have made the 6 ms gate decidable in one run.
- Stage 3 (2026-12-02, ~22 replies): most turns went to the throughput hunt (pipe size, dxva2 vs cuda vs
  d3d11va); a note in ENV.md that Popen's default Windows pipe caps at ~700 MB/s and `-hwaccel auto` picks dxva2
  would have saved four runs.
- Stage 4 (2026-12-03, ~17 replies): the stopped agent's player.py/trace.py were nearly complete, so most turns
  went to one wrong e2e failure (the trace clock started before GL was ready, the recentre offset made a 10.7 deg
  "error"); a debug script printing per-frame pose vs decoded centre found it in one run: write that first.
- Stage 1 (2026-12-02): most turns went to tuning the noise dead band; 0.2 uniform noise needs full-history start and zeroing sub-band initial rates.

## Stage 5 review (2026-12-03, lead chat 15)

- Round 1 at `230b234`: SHIP, 7 minor and 4 nit (`C:/dev/ggl-wt/review-t2/t5a-s5-r1.md`). The lead had m1-m6 fixed
  before the merge (`886bc4d`, FAQ wording `78e9b3e`).
- Round 2 on the fix diff at `886bc4d`: SHIP, no blocker or major (`C:/dev/ggl-wt/review-t2/t5a-s5-r2.md`).
- Open after round 2, to fix before a release (none of them touches the goggles):
  - m8: the 10 s limit of the early OpenGL check cannot fire (moderngl and glcontext hold the GIL); on a hanging
    driver the program would hang before the instance guard. Fix: run the check in a child process.
  - m9: a render thread that hangs gives endless "encoder stalled" restarts and is not counted toward the three
    player deaths.
  - m10: the FAQ says a damaged file "stops the session the usual way"; in fact the picture freezes on the last
    frame, or the player restarts up to three times first.
  - m5 (build side): a build-time check that moderngl and glcontext are collected is the lead's G7 item;
    `pip install moderngl` in the build environment.
  - 7 of the 11 tests in `tests/test_play360_fix1.py` fail on the old code only because the new names do not
    exist there (reviewer's note).
- Not verified: live run on the goggles, a PC without OpenGL 3.3, a PyInstaller build with or without moderngl.

## Owner requirement: head-turn latency (2026-12-02, after this plan was written)

The owner set the acceptance numbers for this lane. Head turn to changed picture in the eyepiece (motion-to-photon):
**target 30 ms, hard maximum 60 ms, ideal 15 ms.** Above 60 ms he first called the player "absolutely useless"; the same day he allowed a release above 60 ms
with a calm notice (see "Owner correction" below).

What this changes in the plan:
- The lane gets a measured gate, not an estimate: G8 step V-latency on the camera stand (GoPro 240 fps, 4.2 ms per
  frame): a physical turn of the goggles and the picture change are both in the frame; the result is the p50 and
  p95 over at least 20 turns, with and without prediction. The recon estimate of 40-100 ms stays an estimate until
  then. The number is for the owner and the plan; it is not published.
- Stage 2 and stage 4 carry a budget line in their readiness tests: pose age + render + encode handoff on the PC
  side <= 15 ms p95 (measured in-process), so that the remaining budget belongs to USB, goggles decode and display.
- The goggles display FIFO (up to 60 ms in the recon) is the largest single term. Stage 0 (new, read-only, before
  stage 2 is merged): measure the receiver's real queue depth on the stand with the current stream, and write down
  what the receiver options allow without rebuilding it.
- Pose prediction (`--predict360-ms auto`) is part of the first release of the lane, not an option for later: it
  is the only PC-side way under about 30 ms. Its error on direction changes is measured in V-latency.
- If the measured p95 stays above 60 ms with prediction: the lane still ships, marked as in development, with the calm notice below; the next step is "late crop on the
  goggles" (render wider, crop by a fresh pose in the receiver). That touches the receiver on the goggles and needs
  its own plan, device-safety adversary and lead decision; it is out of this lane.
- 15 ms is not promised: encode, USB, decode and one display refresh already take about that much. It is the
  direction for the goggles-side work above.
- Order with train 2: the stand method of lane t2-c (latency measurement) is reused here; t5-a stage 5 waits for
  t2-a as before.

## Owner correction: above 60 ms the player still ships, with a calm notice (2026-12-02)

The owner, the same day: a result above 60 ms does not block the release. The player then goes out marked as
still in development, and the program and the docs say so calmly. Requirements for that text (program start of
the 360 player, README, FAQ, site):
- say that there is a noticeable delay between a head turn and the picture;
- say that people who are sensitive to motion sickness had better not try it yet;
- say that this part is still in development and may get considerably better after the next tests or with the
  reader's help (link to the issues page);
- no alarm words, no capitals, no "danger" or "warning" headings; one or two plain sentences;
- no latency number in the text.
The stand measurement stays a mandatory G8 step: it decides which text goes out (with or without the notice)
and what the next work is. Targets stay 30 ms (goal), 60 ms (line for the notice), 15 ms (direction).

## Stage 0 result (2026-12-02, live run of lane t2-s stage 3, firmware 01.00.1400; for the plan only, never published)

Report: `docs/wip/t2-s-live.md`, run B with `SHRAMKO_RX_METRICS=1`. Push to latch in the receiver: p50 about 5.8 ms (4.7-7.4), p95 10.2-11.2 ms, max 11-15 ms (one window at 103.8 ms right after the start). Display queue depth (pushed - returned - reclaimed) was 2 frames in every line, nothing reclaimed. Refresh interval p50 about 20 ms, p95 about 30 ms, at a receive rate of 37-85 fps (median 45) on the desktop path of 1.3.1. So the display FIFO is not the 60 ms term of the recon on this unit: the goggles-side wait is about one to two frames. The receiver has no option that changes the queue (`docs/wip/t2-s-report.md`, "Display queue"). Stage 2 and stage 4 keep their PC-side budget line (15 ms p95).

## Stage 2 result (2026-12-02, lane PC: i7-11800H, Intel UHD + RTX 3070 Laptop, no goggles)

Files: `eyepiece-pc/vr360/gl_view.py` (`GLView(width, height, ctx, gpu)`, `upload_nv12(frame, w, h)`,
`render(pose, fov, mode, stereo)`, `read_into(buf)`, `new_buffer()`, `release()`, `GLUnavailable`,
`prefer_discrete_gpu()`), `scripts/vr360_bench.py`, `tests/test_vr360_gl.py`.
- Output is ONE RGBA8 framebuffer of 480 x 1620 whose bytes are the NV12 frame (Y rows, then UV rows), one draw,
  one `read_into`. First version (R8 + RG8 targets, two reads) gave render+readback p95 8.16 ms on Intel; the
  same 2 MB read as RGBA8 took 1.04 ms against 3.28 ms for R8+RG8 (3 MB). PBO readback: worse (map p50 16.3 ms).
  BGRA / 8_8_8_8_REV via ctypes: no gain (p50 1.75-1.82, p95 5.8-6.3 ms).
- Test: 20 poses x 9 points on the 5 deg colour-cell equirect: 0 samples off by more than one cell, >= 80 % exact;
  built-in NEG (fixed pose for all 20 views) must give > 90 bad samples and does; yaw 30 / pitch 20 move the
  centre by 6 / 4 cells; 180 mode black behind; side-by-side shows only the left half; buffer reused.
- Bench (1000 frames, source 3840x1920 NV12 uploaded at 30 fps, 1920x1080 out, real `h264_nvenc` with the
  product `_encoder_args` on the pipe, pose thread at 100 Hz). Other agents were loading the PC (CPU 61-69 %).
  p95 in ms:

  | adapter | clock | pose age | render+readback | handoff | budget |
  |---|---|---|---|---|---|
  | Intel UHD (default) | 100 Hz timer | 8.58 | 10.32 FAIL | 1.83 | 22.06 FAIL |
  | Intel UHD (default) | on each pose | 3.82 | 9.66 FAIL | 1.65 | 16.75 FAIL |
  | RTX 3070 (`--gpu discrete`) | 100 Hz timer | 11.25 | 5.06 | 1.40 | 18.54 FAIL |
  | RTX 3070 (`--gpu discrete`) | on each pose | 2.35 | 4.01 | 1.32 | **8.75 PASS** |

  Earlier runs on Intel at lighter load: render+readback p95 5.24 ms (no encoder), 7.27 ms (NVENC), budget p95
  13.07-14.72 ms. Budget = pose sampling age + source upload + render + readback + pipe write; USB transit and
  `reader_loop` time are not in it. RTX temperature 86-87 C before and after each 10 s run (already hot from other
  load; not caused by the bench).
- `prefer_discrete_gpu()` sets `SHIM_MCCOMPAT=0x800000001` in the process before the first GL context: measured,
  `GL_RENDERER` becomes the RTX in-process (no registry, no driver setting). Must run before any other GL context.
- **For stage 4 (decided):** render on every new pose (wake on `stats['pose_t']` change, timeout 20 ms so the
  picture keeps moving without poses), not on a fixed 100 Hz clock: pose age p95 2.4-3.8 ms instead of 8.6-11.3.
  Adapter: `gpu=discrete` first, fall back to the default adapter; log `GL_RENDERER` and print the render p95 in
  the 360 line. Intel alone does not hold 6 ms p95 under load on this laptop.
- `v360` rejection numbers (local ffmpeg 7.1 essentials, gyan.dev; whether it equals the bundled one: not checked):
  runtime commands of `v360` include `yaw`, `pitch`, `roll`, `h_fov`, `v_fov`, `reset_rot` (22 in total), and the
  `zmq` filter is present in this build; but one 7680x3840 -> 1920x1080 remap took 78.3 ms (148.3 ms with v360 vs
  70.0 ms without, one frame, wall time incl. process start). The GL path renders a view in 1.5-6 ms. Rejection
  stands.

Lead lines needed (lead-only files): build env `pip install moderngl` (5.13.0 here, pulls `glcontext`);
`packaging/ShramkoGogglesLink-Setup.spec`: `hiddenimports += ['vr360', 'vr360.view_math', 'vr360.pose_predict',
'vr360.gl_view', 'moderngl', 'glcontext', 'glcontext.wgl']` and `collect_dynamic_libs('glcontext')`;
`THIRD_PARTY.md` + `packaging/licenses/`: moderngl (MIT), glcontext (MIT). CI: `tests/test_vr360_gl.py` skips
without moderngl / GL 3.3 (`importorskip` + `GLUnavailable`).

## Stage 3 result (2026-12-02, lane PC: i7-11800H, Intel UHD + RTX 3070 Laptop, ffmpeg 7.1 essentials, no goggles)

Files: `eyepiece-pc/vr360/decode.py` (`probe`, `parse_probe`, `name_layout`, `Refused` + `refusal_line`,
`output_size`, `decode_command`, `pick_hwaccel`, `popen_big_pipe`, `VideoDecoder` with `frames()` (unpaced),
`start/seek/stop`, `acquire(newer_than)/release()` triple buffer, `decoded`, `dropped`, `decoded_fps()`,
`hwaccel_used`), `eyepiece-pc/vr360/audio_win.py` (`WaveOutSink`, `AudioPlayer(sink_factory, source_factory)`
with `for_file(ffmpeg, path)`, `PerfClock`; both clocks: `start(pos)`, `now()`, `pause()`, `resume()`, `stop()`),
`eyepiece-pc/vr360/clipgen.py` (cells Y = 16+3*ix, U = 16+6*iy as in the GL test; time marker square top-left,
luma 16+8*floor(4t); beep 0.1 s each second), `scripts/vr360_run.py` (`--make-test-clip`, `--decode-bench`),
`tests/test_vr360_decode.py`, `tests/test_vr360_audio.py`, `tests/fixtures/vr360/` (two synthetic `ffmpeg -i`
texts + README).
- Tests: 6 s 3840x1920 H.264 clip -> 180 +-1 frames at cap 1920 (1920x960), times strictly increasing, cell
  colours right; seek 3.0 s -> marker 3.0 s; `_LR` -> 1920x1920 and the far right edge shows cell 35 (left half),
  `_TB` -> 1920x480 and the bottom edge shows latitude cell 17 (top half); `_cubemap`, `_EAC`, `.360`,
  `_fisheye` names and `spherical: cubemap` side data refused with one line `360: cannot play <name>: <reason>.
  Only equirectangular 360 or 180 video is supported (mp4, mkv, mov, webm).`; paced thread follows a PerfClock
  (lag < 0.15 s). Audio: fake real-time sink, clock rate 1.0 +-2 % twice per test, frozen while paused, seek
  position, perf continuation after the sound ends; real waveOut plays 0.4 s of silence and its position moves.
  Plan NEG note: stage 3 has no built-in pose NEG; the crop tests assert the other half's colour is absent.
- Pipe throughput (`vr360_run.py --decode-bench`, 10 s clips of flat colour cells, so decode is easier than real
  video; CPU load 21-37 % from other agents). Decoded fps / MB/s into Python:

  | clip | out | Popen default pipe | 4 MB pipe, `-hwaccel auto` | 4 MB pipe, `cuda` | 4 MB pipe, software |
  |---|---|---|---|---|---|
  | H.264 3840x1920 | 3840 | 85.2 / 942 | 86.7 / 959 | - | - |
  | HEVC 3840x1920 | 3840 | 85.4 / 944 | 84.8 / 937 | 70.9 / 784 | - |
  | H.264 5760x2880 | 5760 | 29.7 / 739 | 56.5 / 1405 | 44.6 / 1110 | - |
  | HEVC 5760x2880 | 5760 | 29.9 / 744 | 34.0 / 846 (dxva2) | 65.0-66.1 / 1617-1645 | 54.0 / 1343 |
  | HEVC 5760x2880 | 3840 | 36.7 / 406 | - | 84.3 / 933 | 81.5 / 901 |

  Popen's default pipe gives ~32 KB per read and caps at ~700 MB/s (5760 at 27.8 fps in a bare loop, ffmpeg to
  NUL without Python: 96 fps); a 1 MB or 8 MB pipe (`_winapi.CreatePipe`) gives ~70 KB per read and 1411-1418
  MB/s. `popen_big_pipe` uses 4 MB. `-hwaccel auto` picks dxva2 (34 fps at HEVC 5760: the readback is the
  limit), d3d11va 26 fps, `cuda` (NVDEC) 65 fps: `pick_hwaccel` uses `cuda` when `-init_hw_device cuda` works,
  else `auto`. H.264 5760 has no hardware decoder (vendor limit 4096) and decodes in software here.
- **Decision: `DEFAULT_CAP_W` stays 3840.** 5760 fits the pipe now (746 MB/s needed at 30 fps vs 1405-1645
  measured) but: the GL upload of a 24.9 MB source frame in the render thread was not measured (stage 2 uploaded
  3840 and was at the 6 ms edge on Intel), real 5.7K content decodes slower than flat cells, and the RTX is
  the NVDEC, NVENC and maybe GL device at once (86-87 C in stage 2). Stage 4 measures render p95 with a 5760
  source and changes the constant (one line) when the budget holds.
- Not verified: real (non-synthetic) 5.7K/8K files; VFR sources (frame time = pos + n / fps); `hwaccel_used`
  text with the bundled ffmpeg; waveOut drift over minutes; position wrap after 2^32 bytes (6.2 h); the bundled
  ffmpeg having `cuda`; behaviour of `pick_hwaccel` on a PC without NVIDIA (falls to `auto` by the rc, not run).

Lead lines needed (in addition to stage 2): `hiddenimports += ['vr360.decode', 'vr360.audio_win',
'vr360.clipgen']` (clipgen only if `vr360_run.py` is shipped; the player does not import it). No new packages.
ENV.md note: Popen default pipe on Windows caps ~700 MB/s; `-hwaccel auto` picks dxva2 on this laptop.

## Stage 4 result (2026-12-03, lane PC: i7-11800H, RTX 3070 Laptop at 82 C, other agents loading the PC, no goggles)

Files: `eyepiece-pc/vr360/player.py` (`Player360(path, fps, fov, predict_ms, pose_fn, log, *, ffmpeg, gpu,
cap_w, audio, hwaccel, info, frame_log_path, view_factory)`: `input_args()`, `start(stdin, keys=False)`,
`capture_time(n)`, `stop()`, `status_line()`, `alive`, `error`, `frames_written`, `frame_log` (n, t_us, pose_t,
yaw, pitch, roll, media_t, src_n), `budget_ms`, `handle_key(name)`, `map_keys(chars)`, `pick_file()`,
`WARNING_LINE`, `DEV_NOTICE` + `SHOW_DEV_NOTICE`, `NO_POSE_TEXT`), `eyepiece-pc/vr360/trace.py` (`sweep_points`,
`load_trace`, `TracePose`: pose_fn from a trace, clock starts on the first call), `scripts/vr360_run.py`
(`--play FILE --out OUT.h264 [--pose-trace T.json] ...`, `--make-sweep-trace OUT`, `run_to_file()`, `encoder_argv()`
= the sender's argv with `input_args()` instead of a grabber), `tests/test_vr360_player.py`.
The two untracked files of the stopped agent were inspected and kept; changes: frame log carries the source frame
number (black frames before the first decoded frame are not checked), a pose older than 100 ms is no longer
extrapolated (the view holds where the head was last seen), `budget_ms` (pose sample -> frame written).
- Render on every new pose (stage 2 decision), timeout 20 ms without one, at most `fps` frames/s; recentre = the
  first pose seen is front (`R` resets it); render adapter `gpu=discrete` (RTX here).
- Tests: e2e as in the checklist; no pose for 2.2 s -> all views (0, 0, 0), >= 50 frames still written, status
  says `no head pose from goggles`; poses for 0.3 s then none -> last 20 views equal the last pose (no runaway
  prediction); keys (arrow prefixes, seek clamp, pause freezes the clock, fov 30-110, R, Esc); input argv;
  `_cubemap` name refused at construction (before any goggles step).
- `vr360_run.py --play`, 8 s, `h264_nvenc` at 100 fps, `--predict-ms 50`, HEVC colour-cell clips (flat, easier
  than real video): 3840x1920 source: 820 frames, render+readback p95 4.17 ms, pose -> encoder input p95 7.57 ms;
  5760x2880 source (`--cap 5760`): 819 frames, render p95 3.46 ms, pose -> encoder input p95 10.86 ms (the
  24.9 MB upload adds ~3 ms). **Decision: `DEFAULT_CAP_W` stays 3840**: 5760 holds the 15 ms budget on the RTX,
  but the Intel fallback adapter and real 5.7K content are not measured; revisit after V6.
- Not verified: `pick_file()` dialog (needs a person to click; not called in tests), the msvcrt key thread with a
  real console (keys tested through `handle_key`/`map_keys`), audio clock with the player (tests run
  `audio=False`; waveOut itself tested in stage 3), prediction quality on real head motion, Intel adapter in the
  player loop.

Lead lines needed (in addition to stages 2-3): `hiddenimports += ['vr360.player']` (`vr360.trace` only if
`vr360_run.py` is shipped). No new packages. Stage 5 uses `vr360.player.Player360` as above; `encoder_argv` in
`scripts/vr360_run.py` shows the argv shape contract 15 expects.
