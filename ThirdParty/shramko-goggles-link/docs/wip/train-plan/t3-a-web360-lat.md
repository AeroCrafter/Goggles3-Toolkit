# T3-A web360 latency (PLAN, lead chat 20): head turn to picture in the eyepiece for DeoVR and YouTube

> 02.12 ~15:00: «укачивание при задержке - Задержка должна быть 30 миллисекунд, но максимум 60 миллисекунд  укачивание при задержкеукачивание при задержке В идеале 15 миллисекунд. 360 видео просмотров, иначе это абсолютно бесполезно.»

Motion sickness from delay: the delay must be 30 ms, at most 60 ms, ideally 15 ms; otherwise 360 viewing is useless.

> 02.12 ~15:05: «Если больше 60 миллисекунд выпускать можно, только нужно сообщить об этом, что есть значительная задержка. И чувствительно. И чувствительным людям лучше это не пробовать. Но не нужно их руки. Не нужно. Их сильно пугать. Все очень спокойно. Просто сказать, что это еще в разработке и возможно значительно улучшит после следующих тестов или вашей помощи.»

Above 60 ms it may ship, saying calmly that the delay is noticeable, sensitive people had better not try, it is in development and may get much better after tests or with people's help; do not frighten anyone.

> 03.12 ~22:45: «У нас было четкое решение воспроизводить видео с DeoVR сайта и с YouTube … Мы делаем стриминг на очки, а очки, когда вращаешь головой, поворачивают видео в этих браузерах. … мне нужно понимать, что наши очки это хороший инструмент смотреть видео на DeoVR платформе.»

The decision is DeoVR and YouTube in the browser, turned by the goggles' head pose; he must know the goggles are a good tool for DeoVR.

> 01.12 ~18:10 (стенд): «Камера должна видеть частично то, что внутри очков происходит, и монитор одновременно.»

The stand camera must see part of the eyepiece and the monitor at the same time.

> 04.12, after he looked at DeoVR in the goggles (text seen unsent in his chat window, retold by the agent, not a message): "very strong delay, 100 or 300 ms".

He saw a very strong delay, 100 to 300 ms, by eye.

How this stage serves them: it measures and cuts the turn-to-eyepiece delay of DeoVR and YouTube in the browser
toward 60/30 ms, and says it calmly while it is above 60.

Limit 60, goal 30, ideal 15 ms. Today (estimate): 109..155 ms @60 Hz, 142..205 @30 Hz, + #1. Code read at `db77e2d`;
reworked after `review-20/lat-plan-adversary.md` (REWORK, 7 major, 9 minor). Nothing here was run on goggles.

## Lead decisions, chat 20
1. The owner's block and the line "how this stage serves them" stay first and verbatim.
2. The budget counts every hop once, including the browser's present and the desktop composition (#7) and the
   one-frame wait in the Annex B splitter (#9b). "60 ms raw is out of reach on the PC side" is a hypothesis until the
   baseline run on this PC (NVENC) is in; section 3 names the number that overturns it.
3. Order: L1, L2, L2b, L5, L6, L3, L4; each one agent, one kind of work, at most 30 replies. L4 goes ahead only if its
   spike shows a shift applied in under 5 ms without a CPU copy that costs more than it saves.
4. The honest text stays on until a camera-measured p95 of 60 ms or less. 5. Late shift on the goggles: section 4b.
6. L5 (replaces its "Choice"): target 1920x1080 at the highest refresh >= 60 Hz the streamed monitor offers; else the
   smallest offered size >= 1920x1080 with >= 60 Hz; else no switch, one line. `auto` switches only when the refresh
   is below 60 Hz OR the size is larger than 2560x1440; `keep` never; only `--web360`, only the streamed monitor.
   One calm line before the switch (mode, comes back at the end, how to forbid) and one at the restore.
7. (review B r1, replaced after live run 2) `NATIVE_GPU_CHAIN` True but used ONLY in a `--web360` run
   (`native_chain_on()`: live R3 1080p60 A p50/p95 17.22/45.76 vs copy 26.91/55.46); everyone else the 1.4.0 chain.
   A restart at another size runs only a chain probed for it, else the copy path; 3 quick GPU fails -> copy path.
8. `CAPTURE_AT_REFRESH` True, only in `--web360`, only at `PROVEN_RATES = (30, 50, 60, 100)`; 59..61 Hz = 60; a
   lowered rate is re-read from the requested one at the next start. Log line says "fewer repeated pictures" (live
   R2 still counted 1259 repeats / 787 skips at 60: the probe's marker count is the truth, ddagrab repeats late
   presents).
9. Display switch: 59..61 Hz = 60; modes only as the monitor reports them (no EDS_RAWMODE); the switch line says
   "to get it back at once, close the program".
10. Sized hand-over (L2b) only in `--web360` with capture at the desktop's proven rate (`sized_cut_applies`); all
   others the 1.4.0 cut. Live R1 (sized, capture 100 on 60 Hz): late-dropped 42 = ONE late judgement then the rest
   of a 1 s GOP waits for the keyframe (sends.csv: 863 ms hole 8.27 -> 9.135 s ending at k=1, the only one besides
   the 50 fps restart; baseline B has none). Why that one picture was judged late is NOT explained (suspects: the
   15.6 ms `time.monotonic` of Python 3.11 in the 2-period age test, pictures released from the stderr thread).
11. (review B r2, lead rule) A run WITHOUT `--web360` is the released 1.4.0 in everything a user can see or the
   goggles can receive; whatever this lane added to the capture and encoder ladder applies only inside a `--web360`
   session (compare `git show v1.4.0:eyepiece-pc/eyepiece_pc.py`). (a) N1: outside `--web360` the scale_d3d11 chain
   for NVENC/AMF is never probed (1.4.0's probe always failed on the option name; nobody saw a picture from it; it
   FAILS on the RTX 4090). Inside `--web360` the only NVIDIA GPU chain is the no-resize chain; the scale chain with
   the corrected names stays behind `D3D11_SCALE_CHAIN = False` (turned on only after a live web360 run on a card
   where it opens, picture checked by eye). (b) The QSV three-quick-fails fallback to the copy path, the one-time
   `ffmpeg -h full` check and the "Picture hand-over" line: only inside `--web360`. (c) `display_startup` at every
   start stays. (d) N2: console close = goggles' stop request first, then the display restore to completion or to a
   bounded time-out inside the handler's budget, then the exit; what does not finish is restored by the state file
   at the next start.
- (lead 21, fix D6, device safety) From the moment dead-man fires (window close, Ctrl+Break, SIGTERM, log-off) the
  process sends the goggles the stop request and NOTHING after it: no capture restart, no new connection to the
  goggles' bridge, no head-tracking request, no keep-alive, no deploy step, no stream bytes. The main thread and
  every worker see "stopping" (`deadman.STOPPING`, set as `request()`'s first action) before dead-man's display
  step changes the monitor mode.
- (lead 21, D6b) `deadman.STOPPING` and every gate that reads it take effect ONLY in a `--web360` session. A run
  WITHOUT `--web360` is the released 1.4.0 dead-man path byte for byte in what the goggles receive and when: stream
  bytes and keep-alives go on during the stop request, a deploy step in progress is not held, the exit comes right
  after the request and its 2.7 s join. D6 exists only where dead-man has before-exit steps (web360 only).

## 1. Budget: IMU sample to light in the eyepiece (each hop once)

| # | Hop | Today (ms) | Source | How it will be measured (stage) |
|---|---|---|---|---|
| 1 | goggles IMU sample -> EP_POSE leaves the bridge | unknown | none | L1: PC receive time minus `ClockFit.to_pc(pose['t_dev_us'])`, if `t_dev_us` is the sample time (read `goggles-mods/` first, read only); `ClockFit` assumes a symmetric USB delay: error up to RTT_min/2, printed with it |
| 2 | USB read of the pose (bridge -> `reader_loop` `sock.recv`) | unknown, in #1 | reverse direction B p95 4.88 (G8) is the only analogue | L1, inside #1 |
| 3 | `ep.parse_pose` + `stats['pose']` write | < 0.1 | estimate | not measured, below clock noise |
| 4 | pump wait (`Web360Session._loop`, `session.py:271-296`) | 0..15.6, mean ~8 | measured: 3.11.9 monotonic = GetTickCount64 15.625 ms, pump 64.3/s; on 3.13 (QPC) the same gate 89.0/s, age p95 9.42 (adversary `clk.py`) | L1 stamp `pump` = send time minus `pose_t`, perf_counter |
| 5 | CDP send + `Runtime.evaluate` in the page | in #6 | `adapter.set` is `send_nowait`; `mark(t)` carries the PC send time | L1: page time of `mark` minus send time (offset from `_pull`); Chrome `performance.now` coarsened ~0.1 ms |
| 6 | browser applies and draws | p95 49 @30 Hz, 32 @60 Hz | measured `__gglLat.d`, live360w p1 / p3 | L1: p50/p95 per status line, plus pose seq per rAF |
| 7 | rAF -> Chrome present -> DWM compose | 1..2 periods: 17..33 @60, 33..66 @30 | estimate; `d` ends at the next rAF, capture starts at the DWM present | L1 GoPro: LED edge -> monitor change, minus #4-#6 |
| 8 | capture (ddagrab waits for the next present) | in A | latprobe A includes it | L1 latprobe per mode |
| 9 | encode + pipe + `FreshQueue` | A p95 44.4 (G8, laptop, h264_qsv); this PC (NVENC): measured by the baseline run, see `review-20/live-lat-baseline.md` (runs A 4K 30 Hz, B 1080p 60 Hz; not in at this rework) | G8 `train-2-g8.md:105`; NOT the web360 config | L1: `latprobe --target fake` NVENC at 30, 60 and 100 fps; session `FrameJoin` A |
| 9b | Annex B split waits for the NEXT AUD (`annexb.py` `feed()` l.85-105) | 1 capture period: 10 @100 fps, 13..20 @50-77, 33 @30 | read here; inside A, not added twice | L2b removes it; latprobe A before/after |
| 10 | USB send -> goggles receive (B) | p95 4.88 | measured G8 latprobe | session `FrameJoin` |
| 11 | goggles receive -> decode -> display push (C) | p95 4.56 | measured G8 latprobe | same |
| 12 | panel: push -> latch -> scan-out -> OLED light | 0..30 | estimate (t2-c: <= 2 panel periods + ~10 ms) | L1 GoPro: LED edge -> eyepiece change, minus the rest |

Sum: #6 + TOTAL p95 A+B+C (G8 51.65, not 53.8 summed) = ~101 @30, ~84 @60; + #4 8 + #7 + #12: **109..155 ms @60 Hz,
142..205 ms @30 Hz**, + #1 ("100 or 300 ms"). Largest: #7 (17..66), #6 (49/32), A (44 elsewhere), #12 (<= 30).

## 2. Stages (one agent each, one kind of work, at most 30 replies)
Order: L1, L2, L2b, L5, L6, L3, L4. No adb or launcher outside a lead's live run (goggles lock, RULE 2).
### L1 measurement instead of the estimate (code with tests; live run by the lead after the GoPro driver is bound)
- Entry: `eyepiece_pc.reader_loop` (receive stamp), `web360/session.py` `_loop`, `_send`, `_pull`, `status_line`,
  `__gglLat` page script (`L.mark`, rAF `f`), `latency.FrameJoin.stats`, `tools/latprobe/latprobe.py --target fake`.
- Status line: `lat: pose->pc | pump | page | draw p50/p95 | cap->send | send->push` (ms p95, `?` unknown); stamps
  perf_counter/perf_us only. FS_LEFT logs `hasFocus`, `visibilityState`, foreground window. latprobe fake NVENC at
  30/60/100 fps on this PC: A per mode (decides section 3). The 100 Hz pose (t_dev_us, y/p/r) goes to the run dir.
- Test-only pose step `SHRAMKO_WEB360_POSE_STEP=<deg>` (absent = unchanged): the pump replaces the head pose by a
  yaw square wave, step <= 5 deg (half the L4 margin). Time 0 of each edge is a PC event that does not depend on the
  monitor: Caps Lock LED toggled by `SendInput` at the edge, keyboard in view. Monitor lag per mode is measured once
  against it and printed next to every number (L5 changes the monitor). Optional corner marker window
  `WS_EX_NOACTIVATE|WS_EX_TRANSPARENT` (no focus, no end of direct flip); one run with the marker off (LED only).
- Camera sees LED, monitor and eyepiece at once (owner 01.12); 240 fps, luminance change per region detected over
  >= 2 camera frames (OLED PWM, rolling shutter); >= 100 edges, p50/p95: LED->monitor (#4-#7 + monitor lag),
  LED->eyepiece (#4-#12). Synthetic step excludes #1-#3 and a real head.
- Readiness: tests with fake CDP and pose source (stamps present, `?` when missing, switch absent -> pose untouched,
  LED call stubbed); NEG on `db77e2d`. Live: GoPro LED->eyepiece p95 on DeoVR with the status hops of the run.
  Gain 0 ms (replaces the estimate). If the camera analysis fails: hops still print, honest text stays on.
### L2 pose pump sends on every new pose (code with tests)
- Entry: `session.py` `_loop` l.271-296 (`time.monotonic()`, gate `now - last_send >= period - 0.0005`,
  `sleep(0.002)`), `read_pose`; `eyepiece_pc.reader_loop` (`stats['pose']`, `pose_t` l.1151); `Web360Link.pose`.
- Cause: the rate gate plus a 2 ms poll beat against a 10 ms pose: 64.3/s on 3.11 (GetTickCount64), still 89.0/s,
  age p95 9.42 on 3.13 (QPC). The clock alone does not fix it. Fix: send every new pose on the event (seq +
  `threading.Event` from `reader_loop`), no rate gate below 200 Hz; perf_counter for stamps and stats (clock fix as
  part of this stage). Every blocking evaluate off the pump thread: DETECT (0.5 s, timeout 3), `_fullscreen` /
  `_fs_state_ok` (l.447-466), `_youtube_quality` (437), `_pull` (517), `_engage` (360); CDP send is locked
  (`cdp_ws.py:93,219`). YouTube double `head tracking on`: after an ad say `head tracking on again after the
  advertisement` (fixture test). Request line to the vr360 lane: `vr360/player.py` on the same clock (pose 50 Hz).
- Readiness: fake 100 Hz pose + injected 15.625 ms clock and a QPC clock -> >= 98 sends/s, age at send p95 <= 2 ms
  in both; NEG on `db77e2d` shows ~64 / ~89. Live: status `pose 98-100 Hz` on DeoVR and YouTube.
  Gain: mean ~8, worst 15.6 ms of pose age, no 64-of-100 judder. Fail: rate stays low, seen in the status line.
### L2b Annex B splitter passes a frame on without waiting for the next one (code with tests; cheap)
- Entry: `annexb.py` `feed()` l.85-105 (yields an AU only when the next AUD arrives), `eyepiece_pc.py:336`
  (`-flush_packets 1`), its callers (`encoder_reader`, latprobe). Shared by every user, not only web360.
- Fix: emit the AU when the encoder's write of this picture ends (one slice per frame; the stage picks the signal:
  complete VCL NAL at a drained pipe read, or a length-framed output; `flvdemux.py` exists), not at the next AUD.
- Readiness: fake-receiver test feeding byte chunks at every split: byte order unchanged, SPS and PPS travel with
  the IDR, first frame out is a keyframe, encoder restart resets the buffer, filler and the last frame; NEG on
  `db77e2d`. latprobe fake A before/after on this PC.
  Gain: one capture period per frame for every user: -10 @100 fps, -13..20 @50-77, -33 @30. Fail: old splitter.
### L5 display mode of 60 Hz for the session, restore always (code with tests, live run)
- This PC: `\\.\DISPLAY1` 3840x2160 30 Hz; 60 Hz only at 2560x1440, 1920x1080/1200/1440; nothing above 60.
- Entry: new `web360/display.py` (ChangeDisplaySettingsExW, `CDS_FULLSCREEN`); `gpu_probe` (l.115);
  `Web360Link.picture`, `web360_stop`; `parse_args` `--web360-display auto|keep`. Choice: highest refresh >= 60, then
  largest size >= 1920x1080 (2560x1440 here), streamed monitor only, only if refresh < 60.
- Capture recovery: switch BEFORE the encoder starts; a switch under a running ddagrab gives `ACCESS_LOST` and a new
  size, so any later change restarts capture once. `screen_size()` and DPI scale read after the switch.
- Restore: on stop, `finally`, `atexit`; the state file restores only if the current mode still equals the mode WE
  set (a game, RDP or the owner may have changed it). Owner's windows may stay squeezed after restore: one line.
- Readiness: fake user32 tests (choice, restore on stop and exception, `keep` = no call, fake switch -> exactly one
  encoder restart, foreign mode -> no restore). Live: draw p95 at the new mode, restore after stop, Ctrl+C,
  `taskkill /F`, Win+L/UAC desktop, sleep; second monitor layout and HDR read before/after.
  Gain: draw p95 49 -> 32 (-17) and #7 33..66 -> 17..33 (-17..33). Fail: refused -> one line, current mode.
### L6 capture rate and autotune under `--web360` (code with tests, live run)
- Entry: `encoder_command` (`ddagrab=...:framerate=%d`), `_stream_one`, `apply_plan`, `ask_step_up`,
  `autotune.StepPolicy.up/down` (l.444, 713), `FreshQueue` (l.806, `time.monotonic`, `FRESH_PERIODS = 2`).
- Capture stays 100 until L2b is in (today 100 -> 30 fps adds +23 ms, -> 60 adds +7 via #9b); after L2b capture =
  refresh only if latprobe A per mode is not worse; no step-up above it unless L4 is on.
- 103 drops at 60 Hz came at `send 77.0 fps` in a step-up: limit 2 x 13 = 26 ms judged with a 15.625 ms clock.
  Hypothesis: quantized age; test: `FreshQueue` with an injected coarse clock at 77 fps drops, perf_counter not.
  Start drops 23-50 counted apart as `start`. Encoder chosen by A (NVENC vs QSV, L1 latprobe).
- Readiness: tests with NEG; live 0 late drops after start on DeoVR 60 Hz for 5 min. t3-b shown guard unaffected.
  Gain: no frozen frames; A gain by L1's numbers. Fail: `--web360-fps` keeps the old rate.
### L3 prediction of the pose ahead (code with tests, judged offline)
- Entry: `vr360/pose_predict.PosePredictor` (5-pose slope on `t_dev_us`, low-pass 0.2, rate clamp 300) in
  `session._send`; `--web360-predict-ms auto|0..80`, auto = L1's chain + a constant for #1/#12; cap 80; key P.
- Dead band soft, not hard (a hard 10 deg/s x 80 ms band jumps 0.8 deg): test `<= 0.1 deg per sample` at the crossing.
- Readiness: tests: +-0.05 deg noise at rest -> output within 0.01 deg; 100 deg/s ramp -> lead = horizon +-10 %;
  stop -> overshoot <= 2 deg, settled in 100 ms; 0 and P = raw pose; NEG. Judged offline on L1's pose log of the
  owner's next ordinary viewing: error vs the true pose at t+h, jitter RMS at rest (deg/s), overshoot at stops.
  Gain: steady turns lose up to the horizon (<= 80 ms) of felt delay; onsets nothing. Fail: P or `0`.
### L4 late shift in the sender (spike first, then code with tests, live run)
- Idea: the browser draws a wider view; the sender crops 1920x1080 at an offset = pose predicted for the eyepiece
  time minus the pose the frame was drawn with (else delay is paid back twice with L3). Removes #4-#7 for small turns.
- Spike (no goggles), answering the real blocker: under NVENC the frame is a D3D11 texture (`scale_d3d11`, no
  hwdownload, `eyepiece_pc.py:183-195`) and `crop` is a CPU filter. Command channel: `zmq` on the installer ffmpeg
  (`installer-out/dist/ShramkoGogglesLink/_internal/ffmpeg.exe`, has it); stdin `c` dropped (~370 ms measured).
  Try a D3D11-side offset, and measure hwdownload+crop+upload at 100 fps. Go only if command->frame p95 < 5 ms
  (and < 1 capture period) and A is not worse by > 3 ms; else L4 stops, recorded.
- Geometry: 2560x1440 gives 320/180 px margin (~+-11 deg yaw); the site's FOV widens to the canvas (~86 deg).
  Planar shift vs rotation (f = 1371 px): 4 deg -> ~1 deg error at the edge, 11 deg -> ~83 px, 0 at the centre.
  Lost pose tag: offset 0, counted. Roll only if cheap.
- Readiness: tests of offset math and frame-pose mapping, NEG; live GoPro LED->eyepiece with and without.
  Gain: #4-#7 for small turns (8 + 32 + 17..33 = ~57..73 @60 Hz). Fail: clamps at the edge; `--web360-late-shift off`.

## 3. What the chain can reach on the PC side alone (hypothesis until the NVENC baseline)
Floor with L2+L2b+L5+L6 and a perfect L4: #1 + A + B 5 + C 5 + #12 (0..30). With G8's A (p95 44): 54..84 + #1.
Here A = capture wait 0..10 + NVENC encode (few ms, not measured) + #9b + FreshQueue; if A p95 is 15..20, the floor
is ~40..60 + #1. What overturns "raw under 60 is out of reach PC-side": L1's `latprobe --target fake` NVENC 100 fps
on this PC with A p95 <= 20 (<= 12 after L2b). Then raw under 60 is within reach for turns inside the L4 margin; not
for onsets or large turns. Without L4: #6 32 + #7 17..33 + A + 10 + #12 at 60 Hz. L3 cuts felt delay of smooth turns.

## 4. Device safety
Nothing on the goggles changes: no receiver change, no new write, existing `EP_POSE`/`EP_FRAME` and deploy.
### 4b. Later plan: late shift on the goggles
Why: the only way to take A+B+C out of a turn (time-warp next to the panel); PC-side L4 at best reaches ~40..60.
It would touch the receiver in `goggles-mods/` (decode a wider frame, crop at the display push), need the pose on
the device at push time (a new IMU reader in or beside the receiver) and a pose tag per EP_FRAME.
Risks: (1) a wrong crop/plane setup or a bigger decoded frame crashes or starves `dji_glasses` (black eyepiece, heat,
watchdog); (2) a new receiver reading sensors on people's goggles: deploy, rollback, version mismatch with older PCs.
`/vendor/natartos/` only, experimental flag. Not designed here: its own plan with a device-safety adversary.

## 5. Owner's PC safety
- L5: `CDS_FULLSCREEN` (not saved; power loss/BSOD safe), `ChangeDisplaySettingsExW(name, NULL)` on stop, `finally`,
  `atexit`; drop on kill NOT verified (live `taskkill /F`); else state file in `%LOCALAPPDATA%/ShramkoGogglesLink/`
  (only if the mode is ours) + `--restore-display`. Pose step and LED: env, tests and live runs only. Own browser
  profile. No `timeBeginPeriod` (process-wide, power; GetTickCount64 ignores it); no build on 3.13 (89/s).

## 6. Honest text
While the camera-measured p95 is above 60 ms or unmeasured, once at `head tracking on`: `web360: the picture
follows your head with a noticeable delay for now. If you easily get motion sick, better not to try it yet. This
part is still in development and may get much better after the next tests or with your help: <issues link>`.
No number, no warning heading. Off only by a constant the lead sets after a camera-measured p95 <= 60, never earlier.

## Status
- [x] Plan written (code read at `db77e2d`); reworked after the adversary (chat 20), lead decisions recorded
- [ ] L1 measurement: stamps, FS_LEFT, latprobe fake NVENC 30/60/100, pose log, pose step + LED, GoPro analysis
  - [x] code part (chat 20): `a3a98d0` + wiring test fix. Status line `web360 lat: pose->pc 3.0+-0.1 | pump 0.1 |
    page 3.0 | draw 30.0/40.0 | cap->send 40.0 | send->push 9.0 (ms p95; draw p50/p95)` (fake run), `?` when a
    hop has no source; `Web360Session.lat_chain()` -> (sum ms, [missing hops]) for L3; pose log
    `<latprobe run dir>/web360-pose.csv`; FS_LEFT line `web360 log: full screen left: page focus, visibility,
    foreground window`; `web360/posestep.py` (`SHRAMKO_WEB360_POSE_STEP`, env only, <= 5 deg, 0.5 s halves,
    Caps Lock by SendInput, restored in the pump's `finally`). `FrameJoin.stats` gained `lat_a_p95_ms`,
    `lat_send_push_p95_ms`. Tests `tests/test_web360_lat.py` 8 passed; NEG on `6e7dd66` (session, latency,
    eyepiece_pc): 8 of 8 fail. Lane (10 files): 112 passed, 5 failed (wiring kwargs, fixed), 2 skipped
    (`U:/Temp/goggles-video/main-pc/l1/lane.log`); after the fix wiring + lat 29 passed; ruff clean. Real SendInput
    LED and foreground window not run (no visible action allowed). Not confirmed on goggles.
- [x] L2 pump on every new pose (event, no gate < 200 Hz, perf_counter, evaluates off the pump), YouTube line:
  `49d29c6`, `7301534`; fake 100 Hz: 100.0/s, age p95 <= 0.15 ms (3.13, 3.11; coarse and fine), NEG `db77e2d`
  64.0 / 88.4-88.7 per s, age p95 9.6-10.0. Not confirmed on goggles; live: status `pose 98-100 Hz`
- [ ] L2b splitter without the next-AUD wait (fake-receiver tests); L6 capture 100 until L2b, FreshQueue clock
- [x] L5 display mode (`web360/display.py`, `eyepiece_pc` `web360_display_switch`/`display_startup`/`web360_stop`,
  session `ModeWatch`; `--web360-display auto|keep`): `abd42dc`. This PC (read-only list, 71 modes): 3840x2160 30 Hz
  -> 1920x1080 60 Hz. Tests `tests/test_web360_display.py` 28 passed; NEG on `29dc73b`: whole file NEG OK
  (collection), old `eyepiece_pc.py` alone: 19 of 28 fail (the 9 left are pure `display.py` unit tests).
  Lane web360 + chain tests (9 files): 135 passed, 2 skipped (`U:/Temp/goggles-video/main-pc/l5/lane.log`); ruff clean.
  Not run on a real display; not confirmed on goggles. Live list for the lead: see "L5 live run" below.
- [x] L3 prediction (chat 20): `d43d5be` (+ `944cdeb` spec hidden imports `web360.display/posestep/predict`).
  `web360/predict.py` (`HeadAhead` on `PosePredictor`'s history: 4-pose speed, deceleration vs 3 poses earlier,
  soft band 5..20 deg/s, stop-aware constant-deceleration lead, roll raw: a roll overshoot tilts the horizon);
  `--web360-predict-ms auto|0..80`, default in ONE place `predict.PREDICT_DEFAULT = 'auto'` (flip to `'0'` if the
  live judgement finds it worse); key P toggles with one line; auto = `lat_chain()` + #1 5 + #7 one page frame
  (16.7 until known) + #12 10, at least 50 while a hop is `?`, cap 80; line at start and on a change > 5 ms. Today:
  all hops `?` -> 50 ms; the fake L1 line (95.1) -> cap 80. Honest line (section 6) once at the first `head
  tracking on`, `HONEST_NOTICE` constant. Tests `tests/test_web360_predict.py` 14 passed (+ wiring, vr360 predict,
  spec: 44 passed, `U:/Temp/goggles-video/main-pc/l3/t3.log`); NEG on `6be3dfd`: old session/eyepiece_pc 2 of 14
  fail (the other 12 test the new module), module absent: collection error. Ramp rule tested as mean +-10 % and
  >= 95 % of samples (98 %: IMU noise sometimes reads as a deceleration). Stop rule holds for a 200 ms stop from
  100 deg/s; the synthetic 250 deg/s turns overshoot up to 5.9 deg at 80 ms (table). Judge
  `tools/latprobe/pose_judge.py` (`--synthetic` or `web360-pose.csv`); its settle column reads 0 because rest is
  detected late (smoothed speed): not a proof. Launcher flag: request to t3-d below. Not confirmed on goggles; not
  judged by a person.

  Synthetic head (120 s, 46 stops, peaks 40..250 deg/s, +-0.05 deg noise), deg:

  | h ms | pose | err p50 | err p95 | rest jitter RMS | overshoot max / p95 |
  |---|---|---|---|---|---|
  | 40 | raw / pred | 0.08 / 0.07 | 6.31 / 0.78 | 0.039 / 0.039 | 0.07 / 0.31 (p95 0.11) |
  | 60 | raw / pred | 0.08 / 0.08 | 9.44 / 1.45 | 0.039 / 0.039 | 0.07 / 1.86 (p95 0.91) |
  | 80 | raw / pred | 0.08 / 0.08 | 12.57 / 2.33 | 0.039 / 0.039 | 0.07 / 5.93 (p95 3.46) |
- [x] Review A r1 fixes (chat 20, `review-20/t3a-review-A-r1.md`); tests `tests/test_web360_adv20a.py` (adversary
  copy), `tests/test_web360_fix20a.py`
  - [x] M1: DeoVR direct hook sets `Debugger.setSkipAllPauses` right after `Debugger.enable` (V8 still evaluates our
    conditional breakpoint) and resumes any `Debugger.paused` at once (`send_nowait` on the reader thread), one line
    at the first; listener removed at close. A1 + control + belt test pass; NEG on `4aa553b`: A1 fails.
  - [x] M2: `Predict.pose` restarts the history when the goggles time goes back (`resets` counter); the next
    SPEED_N-1 poses go raw (lead exactly 0), then a lead from the new run only. Gap > 100 ms already restarts
    (`PosePredictor`), a reconnect is one of the two (seconds of real time pass), the first poses go raw, an equal
    time is a duplicate (no reset). A2 + 2 tests + predict file: 17 passed; NEG on `4aa553b`: A2 and the clock test
    fail (old lead on the raw pose).
  - [x] m1, m2, p2: `Browser.launch(stop=)` aborts in `_wait_port` and ends the browser (close without a port waits
    1 s, not 8); `stop()` kills our profile's processes if the thread is still alive after the join; before each
    launch `end_left_behind` ends processes of OUR profile (one line in the session); "ours" = exact
    `--user-data-dir=<path>` (`cmdline_has_profile`: quote, space or end after it; case-insensitive on Windows).
    Fake browser `tests/web360_fixture/fake_browser.py` (behind a .cmd; hands over with exit 0 like Chrome). 3 tests
    pass; NEG on `4aa553b`: 3 of 3 fail (thread alive after stop; "browser exited at start (code 0)"; no matcher).
  - [x] other minors: m3 `CDP.send` raises CDPError at once on a dead connection and on a failed write (the
    session's `except CDPError` sites then reconnect); m4 horizon line: hop constants printed `#1 ~5.0 est`, only
    `chain` bare; p1 machine-wide Chrome, then machine-wide Edge, then per-user Chrome/Edge; p3 key queue bounded
    (`KEYS_QUEUED_MAX` 4, oldest drop) and the drain stops at stop (no per-key rate limit: the bound already caps
    the work at 4 actions per control tick). m5 (launcher flags) stays with t3-d: the request below is still open.
    4 tests; NEG on `f0513d2`: 4 of 4 fail.
  - [x] review A r1 fixed: lane web360 files (9) + adv20a + fix20a: 138 passed, 2 skipped, 286 s
    (`U:/Temp/goggles-video/main-pc/fix20a-lane.log`); ruff clean on `eyepiece-pc/web360` and the new tests. No
    line needed in `eyepiece_pc.py` (M2 closed in `predict.py`). Not confirmed on goggles.

  Review A r1, for the live run (from the review): (1) status line `pose` near 100 Hz and `skipped` small with the
  goggles moving; (2) the log for `full screen left: page focus ..., foreground window ...` if FS_LEFT appears; (3) a
  person's head turn left/right/up/down paired with snapshots (all three HEAD_TO_SITE signs still ASSUMED); (4)
  power-cycle the goggles mid-session: view centre and pitch right after the reconnect (M2: no fixed offset, the
  first poses raw); (5) DeoVR: a frozen picture with status lines going on (M1; now one line `the page paused in its
  debugger ... resumed` would show it); (6) browser start: late drops in the first 10 s and the time to `head
  tracking on`; (7) after a `taskkill /F` of the launcher, the next start says `ended N browser process(es) of ours`
  and reaches 360 mode.
- [x] review B r1 fixed (decisions 7-10): console restore on its own thread after deadman's request (Windows
  order tested), hold armed before the set, keyframe wait under the lock, GPU fallback to the copy path. Tests
  `tests/test_t3a_review_b_r1.py` 11 + adversary copy `tests/test_t3a_review_b_adversary_r1.py` 4: NEG on `4aa553b`
  15 of 15 fail (7 by missing new functions); 14 files 180 passed (`U:/Temp/goggles-video/main-pc/t3a-fixb/tests.log`);
  ruff clean. Not confirmed on goggles.
- [x] review B r2 fixed (decision 11), brief `review-20/brief20-t3a-fix-B2.md`:
  - [x] item 1 N1: `D3D11_SCALE_CHAIN` False, `gpu_probe_encoders()` (outside `--web360`: QSV only), probe
    returns the copy path for nvenc/amf when the scale switch is off. Tests `tests/test_t3a_fix_b2.py` (5) +
    adversary copy `tests/test_t3a_B_adversary_r2.py`; 5 old tests re-fitted to the rule (scale-chain tests now set
    the switch). NEG on `89e6d2e`: 5 of 6 fail by assertion (the 6th, no-resize on 1080p, is a guard).
  - [x] item 2: QSV fallback, `-h full` + hand-over line (`sized_cut_possible`) only in `--web360`. Test walks the
    ladder on NVIDIA, Intel and AMD PCs against the 1.4.0 module imported from git (`git show v1.4.0:...`, not
    pinned literals): same pipelines, GPU paths, session commands byte for byte, same probe commands minus 1.4.0's
    always-failing `scale_d3d11=w=` probe; QSV restarts compared with 1.4.0's `_stream_one`. NEG on `89e6d2e`: 4 of
    5 fail (NVIDIA, AMD ladders, QSV restarts by assertion; hand-over by the missing function); Intel ladder passes
    (unchanged there).
  - [x] item 3 N2: `deadman.Deadman.add_before_exit` + `deadman.current()`: steps run after the stop request, each
    on its own thread, until `EXIT_DEADLINE_S` 4.5 s from the event (request at most 2.7 s, so >= 1.8 s for the
    restore; Windows ~5 s), then the exit; without steps the exit is as before. `display.py`: a close event hands
    `restore` to the process's deadman; without one it restores inside the handler (<= 4 s). Tests: a child process
    with deadman's real `os._exit` (order: set, stop request, owner mode back; exit 130), a stuck restore past the
    deadline -> state file kept, `display_startup` at the next start puts the mode back; no deadman -> restored
    before the handler returns; adversary r2 N2. NEG on `89e6d2e` (deadman.py + display.py): 4 of 4 fail.
    `tests/conftest.py` clears `deadman._CURRENT` per test; 2 old console tests now use the real Deadman.
  - [x] item 4 N3: `test_inside_web360_three_quick_gpu_fails_go_on_by_the_copy_path_then_the_next_encoder`
    (NVENC, QSV; stand-in session: 3 GPU sessions, 3 copy sessions, one line, encoder dropped from gpu_paths).
    NEG on `4aa553b` (before the fallback): 2 of 2 fail. Intel change outside `--web360`: none any more (item 2).
  - Differences from 1.4.0 left outside `--web360`: `display_startup` (reads the state file; restores only a mode a
    killed web360 session left); internal only: `reader_loop` keeps `pose_pt/pose_seq`, the AUD splitter has a lock;
    the nvenc/amf GPU probe that always failed is no longer run (one log line fewer, ~1 s less at start).
- [ ] L4 spike (zmq + D3D11 offset), then late shift
- [ ] Live: L1 GoPro baseline; after L2+L2b+L5+L6; after L3; after L4
- [ ] Integration into train-3 (chat 21)
  - [x] item 1, review A r2 n1: `cmdline_has_profile` — a quote before `--user-data-dir` means the path ends at the
    closing quote (`"--user-data-dir=<ours> - Copy"` is not ours). `tests/test_t3a_A_adversary_r2.py` 3 passed,
    `test_web360_fix20a.py` 10 passed; NEG on HEAD `71312d1` (browser.py): n1 test fails. n2: no action (the
    launcher's one-copy guard before USB holds; only two direct `eyepiece_pc.py` runs reach it).
  - [x] item 2, `git merge --no-ff origin/train-3` (`899c21f`): merge `3380d7e`. One conflict hunk:
    `shramko_goggles_link.py`, the `finally` of `run` after `stop_once()`: ours had the web360 block
    (`eyepiece_pc.web360_stop(args)`), the train had `sampler_stop()` (d1.3, "after the stop") plus the new
    `TMP_REFUSED_LATER` / `tmp_refused_text`. Resolved: the train's lines kept byte for byte in their order
    (`stop_once(); sampler_stop()`), the web360 block appended after them; both new functions kept. Auto-merged
    without conflict: `eyepiece_pc.py`, `orchestrator/deadman.py`, the spec. Tests: see item 3's run.
  - [x] item 3, launcher keys and `display_startup` (requests below, done):
    a. `WEB360_FLAGS` + `--web360-display`, `--web360-predict-ms` (value flags), help lines verbatim from the
       requests. NEW: every web360 option without `--web360` is refused in `stream_options` ("<name> works only
       together with --web360: nothing was started"; before chat 21 `--web360-fov`/`-hook` alone went to the sender
       and were ignored). The help banned-word test now skips the option name `--web360-predict-ms` ("ms").
    b. WHO switched, from `display.py` before the change: the note held `pid` only (+ `time` = wall clock of the
       write, not of the process). `restore_stale` skipped the restore while `pid_alive(pid)`; a reused pid only
       delayed the restore. Added: the note carries `started` (process creation time: Windows GetProcessTimes,
       Linux /proc start ticks); `switcher_alive` = pid alive AND same start (start unreadable now = alive, the
       safe side; old notes without `started` = pid only). Launcher: `display_check_at_start(argv)` after all
       argument refusals, before the report flags, the guard, adb and USB; skipped for `--selfcheck`, `--version`,
       `--help`, `--about`; any exception = one line "Display mode check skipped (...)", the run goes on.
       `tests/conftest.py`: every test reads a display note under tmp_path (never the owner's %LOCALAPPDATA%).
    Tests `tests/test_web360_int21.py` 21 passed. NEG on `3380d7e` (launcher + display.py): 14 of 21 fail; the 7
    passing are guards (sender refusals of bad values, no display call in version/selfcheck/help/about that the
    old launcher never made). Live/dead-switcher tests use a real sleeping child (no window) and the test's own
    start-time read; NEG on display.py alone: only the pid-reuse test fails (live and dead held before too).
  - [x] item 4: after items 1-3 (head `3c86493`), lane web360/t3a + launcher + feedback/end-state/deadman/console
    test files (`int21-final.log`): 675 passed, 1 failed, 3 skipped in 330 s; the failure
    (`test_web360_cdp.py::test_close_when_browser_ignores_us_still_leaves_nothing`, a fake browser pid left at the
    check) passed alone 2 of 2 (time-sensitive under load). ruff on the changed files clean. Not run: the whole
    suite, gates, any launcher start (RULE 2); not confirmed on goggles; no real display mode change.
- [x] Minors of reviews B r3 / A r2 (chat 21, brief `review-21/brief21-t3a-minors.md`), start head `ddacba7`
  - [x] 1 N5: `DisplayHold` hands `_exit_step` to deadman once the switch is verified (every deadman exit of a
    `--web360` session: close, log-off, shutdown, Ctrl+Break, SIGBREAK, SIGTERM restores after the stop request);
    `restore()` takes it back (`Deadman.remove_before_exit`), so a later exit calls nothing; on_console hands only
    while active. Tests `tests/test_web360_adv21b.py` + `tests/test_web360_adv20b.py` (reviewers' files, ROOT =
    worktree) 7 passed; NEG on `ddacba7` (display.py, deadman.py): 5 of 7 fail (Ctrl+Break x2, SIGTERM, reconnect
    one-step); the 2 passing are guards (close order, hook gone after the own end).
  - [x] 2 N4: `_exit_step` waits for a running restore (`_done` Event, set in restore's `finally`), bounded by
    deadman's join (its deadline). Tests (adv21b) `..._waits_for_that_restore` (the reviewer's) and
    `..._ends_at_deadmans_deadline` (deadline 0.6 s, reset hangs: stop request first, exit 0.5..1.0 s); 83 passed
    with display + deadman files; NEG on `6de00d8` (display.py): both fail (exit at once with 1080p in the driver).
  - [x] 3 M2: `_CURRENT` set in `install()` (Windows: only when `SetConsoleCtrlHandler` succeeded; elsewhere at
    install), no longer in `Deadman.__init__`. The one line of the stage that also runs without `--web360`. Tests
    `tests/test_deadman_m2.py` 7 passed (fake kernel32/signals: bare Deadman not current, current after the handler,
    none when the handler is refused, conftest reset fits, without a hold: `stop adb 2.5`, the 1.4.0 messages, exit
    130 at once; hanging request joined 2.6..3.2 s). NEG on `01b57a1` (deadman.py): 2 of 7 fail (bare Deadman current,
    refused handler current); the 5 passing are 1.4.0 guards. Lane tests that build a bare Deadman for the display
    (`test_t3a_B_adversary_r2`, `_fix_b2` x2, `_review_b_adversary_r1`, `_review_b_r1`) now make it current as
    install() does. Dead-man + display + adversary files 159 passed (run with `GGL_WT=C:/dev/ggl-wt/t3-a`).
  - [x] 4 prediction ramp: `Predict.pose` brings the lead in linearly over `RAMP_US` = 100 ms of goggles time from
    the first pose sent ahead after any raw one (session start, hole > 100 ms, time back, also stale or P off/on);
    `HeadAhead.lead` unchanged. 100 deg/s, 100 Hz, 60 ms: largest sent step 1.60 deg (was 7.00) at start and after
    a 150 ms hole. Tests `tests/test_web360_predict_ramp.py` 5 passed (+ predict files 24 passed); NEG on
    `00cd134` (predict.py): 3 of 5 fail (start, gap, time back: 7.00 deg); the 2 passing are guards (lead after the
    ramp = 6.0 deg as today; `0`, P off raw; roll raw).
  - [x] lane run after the four items (head `91ad84d`, 43 files: web360, t3a, launcher, deadman, display, vr360
    predict, feedback, end-state, console; `GGL_WT=C:/dev/ggl-wt/t3-a`; `U:/Temp/goggles-video/main-pc/min21-lane.log`):
    528 passed, 1 failed, 2 skipped in 326 s. The failure, `test_t3a_A_adversary_r2::test_restart_jump_size_at_100_deg_s`,
    pinned the old 7 deg jump at the first predicted pose; refitted to the new rule (largest step < 2.0, at most one
    raw step + one ramp share = 1.61): 22 passed with the predict files. ruff on all changed files clean. Outside
    `--web360` only item 3's line differs (`_CURRENT` set in install(); `remove_before_exit` is called only by a hold).
    Not run: the whole suite, gates, any launcher start (RULE 2); real console Ctrl+Break; not confirmed on goggles.
- [ ] Fixes after live run 21 (brief `review-21/brief21-fix-live.md`), start head `7e6d6f1`
  - [x] 1 D2 browser left open: `Web360Session._launch` hands `_exit_browser` to deadman (`add_before_exit(...,
    last=True)`: after every other step, so after the display restore) once the browser is up; `_shutdown` takes it
    back. The step is `Browser.end_now()`: process tree of our own pid (`taskkill /T /F`, never by name), only while
    our Popen still runs. Tests `tests/test_web360_fix21_browser_exit.py` 7 passed (child with the real os._exit and
    the fake browser: close / Ctrl+Break / SIGTERM order `stop request, mode back, browser end`, no process of the
    profile left; a hanging step exits at the 1.0 s deadline and `end_left_behind` ends the browser; registered/taken
    back; ordering; guard without --web360). NEG on `7e6d6f1` (deadman.py, browser.py, session.py): 6 of 7 fail, the
    guard passes. Deadman + adv20b/adv21b: 99 passed. Outside --web360: `before_exit` stays empty (no new step).
  - [ ] 2 D1 `cap->send ?` NOT DONE (worker stopped at the reply budget; items 1, 3, 4 committed). Found:
    CAUSE: a `--web360` session streams Annex B (`DEFAULT_FRAMING = 'annexb'`, `eyepiece_pc.py:426`, plus the L2b
    sized cut), so `encoder_reader` gets `ts None` and queues `pts_clock.next()` (read time); `stats['capture_clock']`
    is never set (no "Frame age: capture clock" line in A1b's run log), so the stream loop (`eyepiece_pc.py:2064-2068`)
    calls `latency.sent(pts, t_send, None)` and `FrameJoin.stats()['lat_a_p95_ms']` is None. Only FLV framing
    with the `setpts=RTCTIME` stamp gives a capture time; L1's tests fed FrameJoin a capture time directly.
    Prediction line while unknown (A1b log, already says estimated): `web360 predict: head pose 60 ms ahead (chain
    41.2 + #1 ~5.0 est + #7 ~16.7 est + #12 ~10.0 est, cap 60; not measured yet: cap->send, so at least 50)`.
    LEFT for the next worker: (a, preferred) `--web360` only: stamp the grabber output (`stamp` in the ddagrab
    chains, today `flv and encoder in STAMPED_ENCODERS`) also for annexb + sized, carry each packet's pts on the size
    line (`annexb.SIZE_FORMAT` + a pts field, maybe `-enc_time_base`), hand that capture time to `latency.sent` ONLY
    (FreshQueue age and drops unchanged); first one ffmpeg check on `lavfi testsrc2` + h264_nvenc (no screen, no
    window) of the pts unit at `-stats_enc_post`. (b) FLV framing in `--web360`: drops the sized cut and changes the
    queue's stale judgement (D3 risk): not recommended. Test through `_run`'s wiring (fake ffmpeg emitting size
    lines with pts) that `stats['latency']` gets a capture time with --web360 and none without. Then the lane run.
  - [ ] lane run after the four items + ruff (brief's command, `GGL_WT` set, log `fix21b-*.log`): not run yet.
  - [x] 3 `--web360-predict-ms 0`: `Predict.__init__` says `OFF_LINE` once (the session builds one Predict at its
    start; reconnects keep the session); P still says it. Tests `tests/test_web360_fix21_predict_off.py` 2 passed
    (+ predict files 21 passed); NEG on `7e6d6f1` (predict.py): 2 of 2 fail.
  - [x] 4 n1 (review int): `restore_stale` checks every value inside the try (monitor a non-empty str; pid int
    0..2^32-1; started int 0..2^64-1 or null; set/before four ints in range, bool refused); a bad note is dropped
    with `DAMAGED_LINE` (one line; the file is gone, so once); `before` must be one of `backend.modes(name)` or the
    note is dropped with that line and nothing set. Review file copied as `tests/test_web360_fix21_note_adversary.py`
    (ROOT = own worktree): its 5 tests are all n1 (3 bad start times, pid 2^40, bogus `before`), none shows another
    defect; added: 6 damaged notes one line over 3 starts with no display call, a valid note still restores. 12
    passed; NEG on `7e6d6f1` (display.py): 11 of 12 fail, the valid-note guard passes. With display + int21: 61 passed.
- [x] Fix D6 of live run 21b (brief `review-21/brief21-fix-d6.md`), start head `12c83d6`
  - [x] 1 nothing after the stop request: `deadman.STOPPING` (process-wide Event) set as the first line of
    `Deadman.request`, before the request. Gates: `KeepAlive.tick` (no keep-alive); `deadman.park_if_stopping` at
    the start of `deploy_goggles3.deploy`; in `eyepiece_pc`: `park_if_stopping()` (the thread waits for deadman's
    os._exit, 30 s cap then os._exit(130) itself) at the start of `session()`, before `create_connection`, after
    every `fq.get` of the stream loop (before the ModeWatch/restart checks), after `session()` returns or raises in
    `_stream_one` (no "Restarting" line, no GogglesLost to the launcher's reconnect/redeploy); every write to the
    goggles' socket goes through `goggles_send` (EP_STREAM, head-tracking ctrl, pause frame, ping, video). The
    stop request and its 2.7 s join are unchanged. Not gated (they do not talk to the goggles): web360 session
    `_reconnect` and pose pump (browser CDP), PanController (local zmq). Launcher `GogglesLost` loop (t3-d's file)
    not touched: unreachable after the gates. Lines that also run without `--web360`: all gates (they are the
    sender's and deadman's common path); there the only change is that stream writes and keep-alives stop at the
    event instead of continuing during the request (<= 2.7 s) - the exit still comes right after the request
    (guard test). `tests/conftest.py` clears `STOPPING` around every test. Tests
    `tests/test_web360_fixd6_nothing_after_stop.py` 4 passed (child with real os._exit, `_stream_one` -> `session`,
    fake ffmpeg, fake goggles socket with times, fake user32 1080p60 -> restore 4K30 seen by ModeWatch, browser
    stand-in step 3 s): close and Ctrl+Break: 1 connection, no byte after the stop request, 1 ffmpeg start, no
    restart line, order stop request, mode back, browser, exit <= 4.5 s; keep-alive + deploy unit; guard without
    --web360. NEG on `12c83d6` (eyepiece_pc, deadman, deploy_goggles3): close and Ctrl+Break fail with "new
    connection to the goggles after dead-man fired: ['rx conn 2']", keep-alive fails "a keep-alive went to the
    goggles after the stop request", the guard passes. ruff clean.
  - [x] 2 m1 (review fix21b): `display._drop_state` makes a read-only note writable once and removes it, returns
    whether the note is gone; `DAMAGED_LINE` (both places in `restore_stale`) is said only when the note went, so
    once. Review test copied as `tests/test_web360_fixd6_note_readonly.py` (ROOT = own path): with the note
    adversary 13 passed; NEG on `12c83d6` (display.py): fails "3 lines in 3 starts". (Also in this commit: a space
    after the comma in the six `goggles_send(sock, ...)` calls of item 1.)
  - [x] lane run (27 files: deadman x3, keepalive, deploy_guard, launcher x9, web360 adv/display/fix21/fixd6/
    launcher_args/session/wiring, sender_stall, shown_guard; `GGL_WT` set): 339 passed, 1 skipped in 254.7 s
    (`U:/Temp/goggles-video/main-pc/fixd6-lane.log`); ruff clean on the changed files.
- [x] Fix D6b (lead 21: STOPPING only in a `--web360` session; brief in the lead's message), start head `be3ec73`
  - [x] 1 condition: `Deadman.request` sets `STOPPING` only when a before-exit step is registered at that moment
    (`if self.before_exit`), and once more right before `_steps` if a step was registered during the request's
    join. Chosen over a "360 session" mark: steps are registered only by `web360/display.py:412`
    (`DisplayHold._hand_to_deadman`, after a mode switch) and `web360/session.py:293` (browser, at the first
    picture). A `--web360` moment with a goggles connection and no step yet exists (the stream session connects at
    `eyepiece_pc.py` `session()` `create_connection` before `Web360Link` opens the browser at the first picture,
    with `--web360-display keep` or no switch), but there dead-man has no steps, so it exits right after the
    request exactly as 1.4.0 (no window after the request in which a reconnect could run): D6 cannot occur
    there. The step list is the exact condition of D6 and needs no new wiring. Stop request and join untouched.
  - [x] 2 tests `tests/test_web360_fixd6b_only_in_360.py` (11) + `test_web360_fixd6_nothing_after_stop.py` (4):
    15 passed. (a) without `--web360`, 1.4.0's `deadman.py` from `git show v1.4.0` beside today's: a stream thread
    writing through `goggles_send` and ticking `KeepAlive` keeps sending bytes and keep-alives during a 0.4 s stop
    request like 1.4.0's `sock.sendall` (counts within 6), same lines, same exit code, exit < 0.2 s after the
    request, `STOPPING` never set; a deploy after the event reaches `verify_dist` at once (not held). NEG on
    `be3ec73` (deadman.py), one test per run: stream test fails "now: the stream thread was parked", deploy test
    fails by `Parked: 130` (the gate held it). Guard: a step registered during the request runs after `STOPPING`.
    (b) the 4 fixd6 tests: the keep-alive/deploy unit now registers a step (a --web360 session); the no-web360
    child guard now allows `rx bytes` after the request (1.4.0 behaviour; it asserted the opposite before).
    (c) Deploy gate: the first statement of `deploy_goggles3.deploy()` (lines 876-878), before `verify_dist`
    (PC only), `model_gate`/`vendor_gate` (read-only), `take_guard` (watchdog), `permissive_guarded` (SELinux),
    `mount -o remount,rw /vendor`, push and `vendor_readonly`; nowhere else in the module (AST test). So it can
    only stop a deploy before its first device command, never inside it: dead-man firing at take_guard,
    permissive, remount,rw, mkdir, push or inject leaves the deploy's step sequence identical to a run without
    the event (6 cases); a deploy reaching the gate after the event runs no step. Gate not moved. These 8 pass on
    `be3ec73` too (the gate's place did not change); NEG by a mutant commit `d6e5546` (gate moved to right after
    remount,rw; dangling, not on the branch): 5 of 8 fail (AST, reaching-gate, firing at take_guard / permissive
    / remount,rw: "the deploy was cut"), the 3 firing after the moved gate pass, as expected.
  - [x] 3 lane run (19 files: deadman x3, keepalive_progress, deploy callers/guard/rx_metrics, web360 display,
    session, wiring, sender_wiring x2, fix21_browser_exit, adv21b, adv20b, fixd6, fixd6b, fixd6_note_readonly,
    t3a_fix_b2; `GGL_WT` set): 311 passed, 1 skipped in 206.5 s (`U:/Temp/goggles-video/main-pc/fixd6b-lane.log`);
    ruff clean on the changed files. Without `--web360` after this stage the dead-man path differs from 1.4.0 only
    by no-op checks (`goggles_send` -> `park_if_stopping` returns at once, `KeepAlive.tick` reads an unset Event,
    the deploy gate returns at once): same bytes, same keep-alives, same exit timing. This supersedes the item-1
    line of fix D6 above ("stream writes and keep-alives stop at the event"). Not confirmed on goggles.
- [x] Fix D6c (review 21 m1, `C:/dev/ggl-wt/review-21/t3a-review-d6.md`; lead allowed this lane the launcher):
  `0306263`. The launcher's reconnect round parks once dead-man fired: `park_if_deadman_stopping()`
  (shramko_goggles_link.py:579, dead-man's own `park_if_stopping` by the same `sys.modules` lookup as deploy's
  gate; no second park loop) at
  shramko_goggles_link.py:1024 `reach_service_mode` loop top (before `adb.find_goggles`, the USB open, detect),
  :1176 before `g.enable` (the service-mode switch, after `detect()` of the same round),
  :1423 `stream_rounds` loop top (no new round after the 3 s wait or a "went away during setup" retry; covers
  reach_service_mode, deploy, stream start of the next round),
  :1443 deploy failed -> before `adb.find_goggles` ("did the goggles go away"),
  :1461 `GogglesLost` -> before `ended_on_goggles` (adb back-stop check with `--goggles-buttons`).
  Deploy (own gate) and the sender (`goggles_send`) were gated already. Not gated: `main()`'s `finally`
  `stop_once` (a stop, review o2) and the health probe thread (read-only, review o1).
  Tests: `tests/test_web360_fixd6c_launcher_gates.py` (6) + review adversary copied as
  `tests/test_web360_fixd6c_review_adversary.py` (1): 7 passed. NEG on `c412ce5` (neg_control, launcher only):
  the 5 gate tests fail, each on the call it names (`reach_service_mode` after STOPPING, second `find_goggles`,
  `enable`, `find_goggles` after a failed deploy, `ended_on_goggles`); the adversary fails (`find_goggles` after
  STOPPING); the no-`--web360` test passes on both (an equivalence test: a real `Deadman` without steps fires in
  the 3 s wait, STOPPING stays unset, the round goes reach -> deploy -> run twice, as before).
  Launcher, dead-man, fixd6 and their stream_rounds callers (19 files, `GGL_WT` set): 220 passed in 27.1 s
  (`U:/Temp/goggles-video/main-pc/fixd6c-suite.log`); ruff clean. First version called `deadman.park_if_stopping`
  directly and broke 14 tests whose fake `deadman` module lacks it; the lookup fixed it (missing = no gate).
  Without `--web360`: STOPPING is never set, each gate is one dict lookup + one `Event.is_set`; same calls to the
  goggles, same order and timing. Not confirmed on goggles; m1 on hardware needs a replug inside the 4.5 s window.
- [x] Fix D8 of live 21c (brief `review-21/brief21-fix-d8d9.md`, start head `ff7be79`): Chrome's "Restore pages?"
  box after a kill-ended session. Chosen: two layers in `web360/browser.py`, both only on OUR profile folder:
  `mark_clean_exit()` sets `profile.exit_type` "Normal" + `profile.exited_cleanly` true in
  `<profile>/Default/Preferences` before the launch (after `end_left_behind`, atomic temp + replace, other keys
  kept), and `--hide-crash-restore-bubble` on the command line. Why: the box comes from that Preferences key
  (Chromium code, the same in Chrome and Edge), so marking it works without the switch; the switch covers a write
  that failed. Not chosen: a CDP `Browser.close` in the dead-man step (it adds a wait to dead-man's 4.5 s deadline
  and touches the dead-man path; the brief forbids changes there). Missing Preferences = fresh profile, nothing
  written; cut / not JSON / not an object / locked: file left as it was, the launch goes on, one session line
  "could not mark the last browser exit clean (<reason>); Chrome may offer to restore pages, close that box with
  its X." Edge: the kill leaves the same `exit_type` "Crashed" and the start gets the same fix (test below runs on
  Edge too); whether Edge also honours the switch is not checked (the Preferences mark alone suffices).
  Tests `tests/test_web360_fixd8_restore_bubble.py`: 7 passed (real headless Chrome 158 and Edge, temp profiles:
  launch, wait for `exit_type` "Crashed", `end_now()` kill, launch again: at process creation Preferences say
  Normal / exited cleanly and the switch is in the command line; 4 bad-Preferences cases with the fake browser; one
  merge-keeps-keys). NEG on `ff7be79` (browser.py + session.py): all fail; the kill test alone fails at the
  `exit_type == 'Normal'` assert (line 96, Preferences still "Crashed"). Not confirmed on goggles.
- [x] Fix D9 of live 21c (same brief): the session was silent when the site's player failed. Why it was silent:
  the error page made `DETECT` return `site: null`, the track state disengaged to search without a line.
  `sites.DETECT` now returns `player_error` ('youtube': a visible `#movie_player .ytp-error` overlay or a failed
  `<video>` in #movie_player; 'deovr': a failed player video, `HTMLMediaElement.error`; DeoVR's own error overlay
  is not known, not looked for). `session._control`: `PLAYER_ERROR_LINE` once per episode (again only after a new
  document, i.e. a reload or another page); `PLAYER_STALL_LINE` once when the poll has had no answer for
  `STALL_S` = 6 s while the browser process runs and the connection is open (reset by the next answer). Texts:
  "web360: the site's video player stopped with an error; the goggles keep showing the page. Press F5 in the
  browser window to reload it: head tracking comes back by itself when the video plays." and "web360: the site's
  page has not answered for 6 s although the browser is open; the goggles keep showing it. Press F5 in the browser
  window to reload it; if it stays stuck, close the program and start it again." The re-attach after a reload
  already existed (frameNavigated -> search -> engage) and is tested. The pose pump, the stream and its head
  tracking are untouched; the program clicks and reloads nothing.
  Tests `tests/test_web360_fixd9_player_error.py`: 3 passed (local page, headless, temp profiles): YouTube overlay
  -> one line over 8 more polls, healthy 3 s before -> none, the test's own `Page.reload` -> tracking again, still
  one line; DeoVR failed video -> one line; main thread hung 16 s -> one stall line after 9.2 s, browser alive,
  tracking again after the hang, still one line, no error line. NEG on `ff7be79` (session.py + sites.py): 3 failed,
  each at its wait for the line (lines 52, 78, 101). Not confirmed on goggles; real YouTube's overlay class
  `.ytp-error` is from the site's player as known, not re-read live in this task.
  Lane after D8 + D9: all `tests/test_web360_*.py` with `GGL_WT=C:/dev/ggl-wt/t3-a`: 241 passed, 3 skipped in
  823.8 s (`U:/Temp/goggles-video/main-pc/fixd8d9-lane.log`); ruff clean on the changed files.
- [x] Review 22 part 1 (brief `review-22/brief22-a1-review-utm.md`, head `6e6e850`): review + device-safety adversary
  of `ff7be79..6e6e850`; report `C:/dev/ggl-wt/review-22/t3a-review-d8d9.md`: SHIP, no blocker, no major, no
  adversary hole (nothing new sends to the goggles, keeps the browser, or touches the display); 5 minors listed.
  Lane at `6e6e850` (run started there; the UTM edit landed during it): 241 passed, 3 skipped in 832.8 s
  (`U:/Temp/goggles-video/main-pc/a1-web360-base.log`).
- [x] Review 22 part 2: UTM marks on DeoVR addresses (owner's requirement). `session.deovr_utm(url)` (pure), called
  once, at the end of `session.start_url` (the start page and an address the user passes both go through it):
  host `deovr.com` or `*.deovr.com` (by `urlsplit().hostname`, so `deovr.com@evil.example` and a `\` in the
  address are left alone), scheme http/https, no `utm_*` parameter (any case) -> `utm_source=shramko_goggles_link&
  utm_medium=app&utm_campaign=web360` appended to the query before the fragment; everything else byte for byte.
  `scripts/web360_selftest.py` opens `session.start_url(SITES[k])`, i.e. the marked DeoVR address.
  Tests `tests/test_web360_utm.py`: 7 passed; NEG on `6e6e850` (session.py + selftest): 7 of 7 NEG OK. ruff clean.
  Selftest (headless, real deovr.com, the marked address `https://deovr.com/00ypyv?utm_source=...`), 2026-12-04:
  run 1 `deovr: fail | adapter deovr-direct | worst error 0.0456 deg | driver off 0.347 deg | quality 3840p | draw
  p50/p95 39.3/44.1 ms | Chrome/158.0.8127.37 | driver off, the picture moved 0.347 deg`; control on the unmarked
  address `pass ... driver off 0.0086 deg`; marked again `deovr: pass | adapter deovr-direct | worst error 0.0509
  deg | driver off 0.0013 deg | quality 3840p | draw p50/p95 39.4/44.1 ms | Chrome/158.0.8127.37`. The player is
  found on the marked address; the driver-off control of the live site is noisy (minor m5 of the review).
  Lane at `751906f`: 1 failed, 247 passed, 3 skipped in 826.1 s (`U:/Temp/goggles-video/main-pc/a1-web360-final.log`);
  the one failure `test_web360_session.py::test_helpers` asserted the unmarked DeoVR start address, updated to the
  marks; it and `test_web360_utm.py` then 8 passed. ruff clean.

## Requests
- To the vr360 lane (L2, chat 20): `vr360/player.py` takes the pose on `time.monotonic` (pose 50 Hz, GetTickCount64
  15.625 ms on 3.11): move its pose clock and age to `stats['pose_pt']` (perf_counter) and wait on
  `stats['pose_event']` / `stats['pose_seq']` (set by `reader_loop` since L2) instead of polling `pose_t`.
- DONE (chat 21, integration item 3) To the t3-d lane (launcher owner, L5, chat 20): (1) add `--web360-display` to `WEB360_FLAGS` and the help
  (`--web360-display=keep   360 site: never change the monitor mode`); (2) call `eyepiece_pc.display_startup(say)`
  at the launcher's start for every mode (today it runs inside `eyepiece_pc.run`, so only stream starts restore a
  mode left by a killed session; `--scan-report`, `--uninstall`, reports do not).

- DONE (chat 21, integration item 3) To the t3-d lane (launcher owner, L3, chat 20): add `--web360-predict-ms` to `WEB360_FLAGS` (value flag) and
  the help (`--web360-predict-ms=0   360 site: send the raw head pose (no prediction)`).

## L5 live run (lead; the only place the real mode changes)
How each exit reaches the restore: normal stop / StreamError / exception / SystemExit / Ctrl+C -> `finally` of
`eyepiece_pc.run` (and `main`, and the launcher's `finally` at l.1333) -> `web360_stop` -> `DisplayHold.restore`
(once, lock); interpreter end -> `atexit`; console close, log-off, shutdown -> `SetConsoleCtrlHandler` (atexit does
not run there); lost goggles -> mode kept for the reconnect, restored at the launcher's end; `taskkill /F`, crash,
power loss -> CDS_FULLSCREEN is "temporary" per the docs (not in the registry: a reboot comes back in the registry
mode); revert on process death is NOT promised by the docs -> state file `%LOCALAPPDATA%/ShramkoGogglesLink/
web360-display.json` (written before the switch), restored by the next stream start if the monitor still shows our
mode and the old pid is gone. Check: draw p95 at 1080p60; restore after stop, Ctrl+C, console close, `taskkill /F`
(does Windows revert by itself? if not: next start's line), Win+L and a UAC prompt during the session (mode kept,
capture restarts once: `the monitor mode changed` at most once), sleep and wake; window positions and the second
monitor layout, HDR on/off before and after; the restore line's "windows stayed smaller" note true or not.

## For the live run (review B r1)
- Console close (title-bar X): `request_stop` goes out, then the monitor comes back (S1).
- Mode change during a 1080p NVENC web360 session (set 4K): the copy path runs, one line (R1).
- `taskkill /F` mid-session: does Windows drop the CDS_FULLSCREEN mode? Ctrl+C during the switch (P1).
- HDR, second monitor, window positions; a 59 Hz TV if at hand (P2).
- A run outside `--web360` at 100 fps: late-dropped 0 like baseline B (old cut, 1.4.0 chain, 1.4.0 rate).
- Why R1 judged one picture late: a run with the sized cut, capture 100, Python 3.13 (QPC clock).
- (review B r2) Console close (title-bar X) of a `--web360` session with the goggles streaming AND without a
  receiver: the log shows the stop request first, then "the monitor ... is back", then "exit after N s" (N < 4.5);
  the monitor is in the owner's mode when the window is gone. `taskkill /F`: the next start prints "left at ... by
  an earlier 360 session" and the mode comes back (N2).
- (review B r2) A run without `--web360` on the RTX 4090: no "on the screen's GPU" line for h264_nvenc, NVENC by the
  copy path, no "Picture hand-over" line, same start as 1.4.0 (N1, item 2). An AMD/NVIDIA card where scale_d3d11
  opens is NOT needed any more (the chain is off everywhere).

## For the live run (integration, chat 21)
- `taskkill /F` of a 1080p-switched `--web360` session, then `--scan-report` (or a plain start): the line "left at
  ... by an earlier 360 session" once and the owner's mode back, before any goggles step.
- A second start (`--list-monitors`) WHILE a `--web360` session holds 1080p: no display line, the mode stays.
- `--web360 --web360-display=keep` on the 4K 30 Hz monitor: no mode change; `--web360-predict-ms=0`: the status
  shows the raw pose (no prediction) and P toggles.
- (minors, chat 21) Ctrl+Break in a 1080p-switched `--web360` session: the log shows the goggles' stop request
  line first, then "the monitor ... is back at <owner mode>", then "exit after"; the monitor is at the owner's mode
  when the window is gone, and the next start prints no "left at ... by an earlier 360 session" line.
- (minors, chat 21) A steady head turn through a reconnect (cable out ~1 s, back) in DeoVR: the view comes back
  without a visible snap ahead; the lead grows back within about 0.1 s (judged by eye, `web360-pose.csv` if logged).

## For the live run (fix 21)
- Title-bar close (and Ctrl+Break) of a `--web360` session: the log shows the stop request, then "the monitor ... is
  back", then "exit after" <= 4.5 s; no browser process of the program's profile is left (Task Manager / CIM count 0).
- `--web360-predict-ms=0`: the line "off by --web360-predict-ms 0; the raw pose goes to the site" once at the start.
- `web360 lat:` without `?` for cap->send: NOT expected yet (item 2 not done).

## For the live run (fix D6)
- Title-bar close (and Ctrl+Break) of a 1080p-switched `--web360` session: after the line "asked the goggles to
  return to their own state now" the run log has no `Restarting the screen capture`, no `the monitor mode changed
  ... restarting the screen capture`, no `[goggles] client connected`, no `[goggles] head tracking on requested`;
  then "the monitor ... is back", "exit after" <= 4.5 s; the goggles' watchdog state is not `done` (the stop came
  from our request, not from its own clean-up).
- A plain run without `--web360`, window close: stop line, then "exit after" well under 1 s, as in 1.4.0.

## For the live run (fix D8, D9)
- D8: first a `--web360` session ended by a title-bar close (dead-man kill), then a second `--web360` session: no
  "Restore pages? Chrome didn't shut down correctly" box in any frame of the second (desktop snapshots and the
  eyepiece), and no "could not mark the last browser exit clean" line in its log.
- D9: when YouTube (or DeoVR) shows its player error, the run log has the line "the site's video player stopped
  with an error ..." exactly once; after F5 in the browser window "head tracking on" comes again. A healthy 240 s
  YouTube run has neither the error nor the "has not answered" line.
- UTM (review 22): the DeoVR start address in the run log carries `utm_source=shramko_goggles_link&utm_medium=app&
  utm_campaign=web360`; DeoVR's player is found and "head tracking on" comes as before.

## Not verified
- Hops other than #4, #6, #9-#11 (G8): not run (RULE 2); NVENC A here: baseline had no numbers at this rework.
- `t_dev_us` = IMU sample time; `CDS_FULLSCREEN` revert on kill; ddagrab on a mode switch; GoPro 240 fps; zmq
  latency (presence only); FreshQueue quantization as the 103-drop cause; `full screen closed` in p1.
- L5: not run on a real display (fake user32 only; the real backend refuses to switch inside pytest); the console
  handler and atexit under a real console close; pid reuse (an alive foreign process with our old pid only delays
  the stale restore to a later start); DPI scale and window positions after the switch; HDR.

## Cost notes
- Planning: ~24 replies, most on code slices; cheaper: agent-map row "web360 pose path"; write short first.
- Rework (chat 20): ~8 replies; the adversary's exact change lines made it cheap; most went to merging them into one
  file under 190 lines. Cheaper: adversary findings keyed to stage names, not plan line numbers.
- L2 (chat 20): ~30 replies; most on waiting for the 3.5-min browser suite and on neg_control printing only the
  last failure (one run per clock). Cheaper: assertion messages carrying the number from the start.
- L5 (chat 20): ~20 replies; most went to reading the start path of `_run`/`run`/session to place the switch and
  the belts. Cheaper: an agent-map row "sender start order: resolve_monitor -> probes -> session -> finally".
- L1 code (chat 20): ~25 replies; most on the 3.7-min lane suite (run twice for one wiring kwargs assert). Cheaper:
  run `test_web360_wiring.py` first whenever the session's constructor gains a keyword.
- L3 (chat 20): ~32 replies; most on tuning the stop-aware lead against two rules that pull apart (ramp lead vs
  stop overshoot under IMU noise). Cheaper: write the judge and a parameter grid script first, tests after.
- Review A r1 fix (chat 20): ~33 replies; most went to the 4.8-min lane suite wait and to neg_control printing only the tail (one extra run to see the m1 reason). Cheaper: assertion messages with the reason in the first line; a ready fake-browser fixture in the lane.
- Review B r1 fix (chat 20): ~40 replies; most on the mid-task live report (R1 late drops traced in sends.csv) and re-fitting old rate tests. Cheaper: live report with a per-second drop column.
- Review B r2 fix (chat 20): ~40 replies; most on the first lane run polluted by the r1 adversary file (its
  `GGL_WT` default points at `C:/dev/ggl-wt/t3-a`; set `GGL_WT` to the worktree) and re-fitting 7 old tests to the
  new rule. Cheaper: adversary files take ROOT from their own path; the brief names the env var.
- Integration (chat 21): ~35 replies; most on waiting for the 5.5-min touched-test run (one run killed and
  restarted after item 3) and on a NEG that failed by a missing function, redone with the test's own start-time
  read. Cheaper: run the long suite once after the last item; write NEG-able tests that avoid new helpers.
- Minors (chat 21): ~30 replies; most went to M2 breaking 5 lane tests that relied on a bare Deadman being current,
  and to a mixed run without `GGL_WT` (adversary files imported another worktree). Cheaper: `GGL_WT` defaulting to
  the file's own worktree in every adversary file; a shared `current_deadman` fixture in conftest.
- Fix 21 (items 1, 3, 4; 2 left): ~35 replies; most went to tracing D1 through framing, capture clock and size lines
  after item 1. Cheaper: give D1 its own stage (it is a pipeline change, not a fix), and the brief quoting the
  run-log line that shows the framing.
- Fix D6 (chat 21): ~30 replies; most went to locating every path that talks to the goggles (session connect, six socket writes, _stream_one restart, keep-alive, deploy) and to one NEG rerun (a multi-line log broke the test's parser). Cheaper: the brief naming `session()`/`_stream_one` as the only goggles writers; a shared child-process fixture with fake goggles socket and fake user32.
- Fix D6b (chat 21): ~22 replies; most went to the lane run wait (3.5 min) and to the deploy-gate proof needing a mutant commit (`git commit-tree`) because the gate already sat at the head on `be3ec73`. Cheaper: neg_control accepting a patch file as the old side; the brief naming which tests are guards vs fixes.
- Fix D6c (chat 21): ~14 replies; most went to the first gate version breaking 14 launcher tests whose fake `deadman` module lacks `park_if_stopping` (one extra edit + rerun). Cheaper: the brief saying the launcher tests fake `deadman` in `sys.modules`, so the gate must use the deploy-style `getattr` lookup.
- Fix D8 + D9 (chat 21): ~35 replies; most went to the 13.7-min lane run (twice moved to the background) and to a
  Popen spy that also caught the PowerShell process scan. Cheaper: a lane marker that runs only the browser-free
  tests plus the touched files; a shared "spy the browser launch" fixture.
- Review 22 (D8/D9 review + UTM): ~25 replies; most went to waiting twice for the 14-min lane run and to one
  flaky live DeoVR driver-off control needing two extra selftest runs to attribute. Cheaper: the lane marker for
  browser-free tests; a selftest `--repeat` that reports the driver-off spread.
