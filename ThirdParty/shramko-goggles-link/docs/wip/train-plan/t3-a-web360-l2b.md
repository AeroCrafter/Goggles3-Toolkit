# T3-A L2b: the Annex B splitter hands a picture on when its last byte is in (lane file)

Plan: `t3-a-web360-lat.md`, section "### L2b", budget row 9b. Branch `t3-a-web360-l2b` from `de363de`.
Nothing here ran on goggles: everything is "not confirmed on goggles" until the lead's live run.

## Status
- [x] 1. Paths read: every product path goes through `session()` -> `encoder_reader()` -> `AccessUnitSplitter`
  (desktop, test source, the 360 player's `pipe360`); `-f h264`, `-flush_packets 1`, `-aud 1` / x264 `aud=1`,
  one slice per picture asked for (x264 `threads=1`; NVENC, QSV, AMF default one slice). SPS/PPS(/SEI) sit after
  the AUD inside the IDR packet (x264 `repeat-headers=1`; NVENC no global header). Not on the product path:
  `scripts/roundtrip_frame.py`, `scripts/pipeline_probe.py` (old cut, unchanged), FLV framing (already per tag).
- [x] 2. Signal chosen and wired (see "Signal"), old cut kept where not proven, one log line says so.
- [x] 3. Tests `tests/test_annexb_sized.py` (fake receiver = a queue tap), NEG on `de363de`; measured on this PC.

### Fix of review r1 (lead 20, brief `review-20/brief20-l2b-fix.md`, findings `review-20/l2b-review-r1.md`)
- [x] R1. Shipped ffmpeg 9.1 measured (section "9.1 measurement"); sized cut only for checked builds
  (`SIZED_FFMPEG_BUILDS` by the banner's version: `9.1-essentials_build-www.gyan.dev`, `N-113238-g1c061bf0d4`;
  any other build: old cut, line `Picture hand-over: at the next picture (packet sizes not checked for ffmpeg X)`).
  Test `test_printed_sizes_equal_the_pipe_bytes_of_each_picture` repeats the check on whichever build is here.
- Tests after the fix: `test_annexb_sized.py` + `test_annexb_sized_adversary.py` (the review's 7) +
  `test_annexb_sized_r1.py` + `test_play360_args.py`: 60 passed. NEG on `ff7371f`: adversary 7 of 7 failed,
  r1 file 8 failed (5 passed: the 4 real-ffmpeg checks test ffmpeg, not the code, and the no-trip control).
  Stream pipeline (23 files that touch reader, splitter, command, session; `test_watchdog_sh.py` excluded) +
  r1 file: 230 passed, 2 skipped (log `U:/Temp/goggles-video/main-pc/l2b-fix-pipeline.log`). `ruff check` clean.

### 9.1 measurement (shipped ffmpeg, SHA-256 `ed8f66cb877087a9...`, RTX 4090, test pattern 1920x1080 to a pipe)
Script `U:/Temp/goggles-video/main-pc/l2b/l2b_measure91.py ENC FPS 1520 2`: two ffmpeg runs per case (an encoder
restart: new size lines, new splitter, count from 0), keyframes forced every second (`-force_key_frames`, the
product's on-demand path), every printed size compared with the length of the same picture cut at the next AUD,
old and sized cut byte-identical. Results `U:/Temp/goggles-video/main-pc/l2b/measure91.txt`:

| Encoder, fps | pictures | size mismatches | keyframes | by size | old wait p50 / p95 / max ms | sized p50 / p95 / max ms |
|---|---|---|---|---|---|---|
| h264_nvenc 100 | 3040 | 0 | 32 | 2980 | 12.03 / 15.85 / 25.21 | 0.0 / 0.0 / 0.41 |
| h264_nvenc 60 | 3040 | 0 | 52 | 2980 | 15.12 / 30.09 / 41.08 | 0.0 / 0.0 / 0.42 |
| h264_nvenc 30 | 3040 | 0 | 102 | 2980 | 30.6 / 46.13 / 52.66 | 0.0 / 0.0 / 0.42 |
| libx264 100 | 3040 | 0 | 32 | 2980 | 8.15 / 15.66 / 18.88 | 0.0 / 0.0 / 0.49 |
| libx264 60 | 3040 | 0 | 52 | 2980 | 15.25 / 30.29 / 33.97 | 0.0 / 0.0 / 0.54 |
| libx264 30 | 3040 | 0 | 102 | 2980 | 30.63 / 45.85 / 49.54 | 0.0 / 0.0 / 0.49 |

All 12 runs: size lines = pictures, indices in order, first picture IDR with SPS and PPS, one slice per picture,
mode stayed `sized`, 0 trips, no note, no stderr error line. Wait = from the read holding a picture's last
byte to its hand-over, after the 30 calibration pictures (with the r1 fix in place).
- [x] D1. Too small size: a size cut must hold the calibrated slice count, 1..4 bytes of a start code after
  it wait for the 5th; any trip makes the queue wait for a keyframe (`fq.need_idr`), one log line.
- [x] D2. `flush()` never hands on a picture whose length differs from its known size.
- [x] D3. `flush()` keeps the length of a picture it hands on without a size; a later size line is checked.
- [x] Minors: R2 (360 test seeds the real probe answer), R3 (inner-AUD search goes on where it stopped; the
  AUD cut is skipped while the head picture is still coming: one 612 000-byte picture in 4 KB reads, split
  CPU 27.35 ms old cut, 2.51 ms sized cut, best of 5, this PC).

### Which wrong sizes can still pass (D1)
A size cut leaves only if: it starts with an AUD, holds no other AUD, holds exactly the slice count all 30
calibration pictures had (each of them length-checked against its size), and the bytes after it are a whole
AUD or nothing yet (1..4 bytes of a start code wait; a cut ending in `00` or `00 00 01` waits). Still passes:
a size that is too small and (a) ends inside the LAST slice, or after the last slice inside trailing non-slice
NALs (SEI, filler), and (b) the read ends exactly at that byte, and (c) the cut does not end in `00`. Then the
next read does not start with an AUD: the check trips, nothing more leaves until a keyframe; the one picture
already handed on may be cut short. A size too large cannot pass (an AUD inside, or the next picture's bytes
are not an AUD). Why it does not happen with the encoder's own numbers: the size is the AVPacket length the
encoder produced and `-f h264` writes exactly that packet; measured equal to the pipe bytes for every picture
(below), so a short size needs a broken line that still parses with the exact next index.

## Signal (why this one)
ffmpeg prints one stderr line per encoded packet, `-stats_enc_post pipe:2 -stats_enc_post_fmt "SGLAU {n} {size}"`
(FFmpeg 6.1+, asked once per binary by `size_lines_supported`). The size is the encoder's own AVPacket length;
the raw `-f h264` muxer writes exactly those bytes, so "size bytes are here" is a length framing that keeps the
bytes exactly as the encoder wrote them (FLV would rewrite them into AVCC and back, and FLV measured slower in
t2-a 5d). "The pipe looked empty" was rejected: ffmpeg writes a big picture in 32 KB pieces and a Windows read
returns whatever is in the pipe, so an empty pipe proves nothing.
Guards in `AccessUnitSplitter(sized=True)`: the first 30 pictures are cut at the next AUD as before and each
length must equal its announced size (catches any muxer or bitstream-filter change, bytes before the first AUD,
trailing zeros); indices must be 0, 1, 2 ... (a lost or garbled line is caught; lines are matched whole);
every size cut must start with an AUD, hold no other AUD, and be followed by an AUD or by bytes that can still
become one; a cut ending in `00` or `00 00 01` waits for the next bytes. Any miss: back to the next-AUD cut for
the rest of that encoder run, one line `Picture hand-over: back to the next-AUD cut (...)`. A picture whose size
line is late still leaves at the next AUD, so it never waits longer than before. Encoder restart = new ffmpeg,
new `SizeLines`, new splitter, count from 0. Over-limit, IDR cap (1 MiB), filler strip unchanged.
Residual (not provable by bytes): after calibration a size too SMALL whose picture ends exactly at a read
boundary looks right; its guard is that the number is ffmpeg's packet size of that very index.

Per encoder: `h264_nvenc`, `libx264`: sized (checked on this PC, below). `h264_qsv`, `h264_amf`, `h264_vaapi`,
`h264_videotoolbox`: old cut, log line `Picture hand-over: at the next picture (packet sizes not checked for X)`.
ffmpeg without `-stats_enc_post`: old cut, line `... (this ffmpeg has no -stats_enc_post)`. FLV framing: untouched.

## Measured on this PC (ffmpeg N-113238, RTX 4090, test pattern 1920x1080 to a pipe, no goggles, no window)
Script `U:/Temp/goggles-video/main-pc/l2b/l2b_measure.py ENC FPS FRAMES`: per picture the time from the read
that holds its last byte to its hand-over, old cut and sized cut on the same bytes; both give identical pictures.
Results `U:/Temp/goggles-video/main-pc/l2b/measure-3.txt` (pictures after the 30 calibration ones, ms):

| Encoder, fps | old p50 / p95 / max | sized p50 / p95 / max | pictures by size |
|---|---|---|---|
| libx264 30 | 30.25 / 46.44 / 51.86 | 0.0 / 0.0 / 0.0 | 150 of 180 |
| libx264 100 | 8.69 / 13.6 / 27.22 | 0.0 / 0.0 / 0.52 | 570 of 600 |
| h264_nvenc 30 | 30.61 / 46.28 / 47.98 | 0.0 / 0.0 / 0.0 | 150 of 180 |
| h264_nvenc 100 | 2.9 / 25.57 / 29.72 | 0.0 / 0.15 / 0.27 | 570 of 600 |

All runs: pictures byte-identical between the two cuts, mode stayed `sized`, no fallback note, first picture a
keyframe. ("0.0": the size line came before the last byte's read.) The time is from the READ of the last byte,
not from ffmpeg's write; the read thread is idle in these runs, so the two are close.

Tests: `tests/test_annexb_sized.py` 17 passed; NEG on `de363de`: NEG OK (fails on the old code). Stream pipeline
(29 test files that touch session, reader, splitter, command): 362 passed, 2 skipped, 1 failed =
`test_play360_args.py::test_session_feeds_the_encoder_...`: the new `-h full` probe was the first Popen it
recorded; fixed in the test by seeding `_SIZE_SUPPORT` (keeps its assertion); after that file plus 360, x264
stream and splitter tests: 55 passed. `ruff check` on the 4 changed files: clean.

## Not verified
- Goggles: nothing ran on goggles (RULE 2). The live run must show it (see the plan's L2b readiness).
- QSV and AMF: no Intel or AMD adapter on this PC; they keep the old cut.
- latprobe fake A before/after: not run (it starts the sender's session; left to the lead's run).
- Users' bundled ffmpeg builds: the shipped 9.1 essentials and this PC's Shutter Encoder build were checked;
  any other build (Linux apt, Mac, a newer gyan.dev) keeps the old cut until measured and added.
- After the r1 fix: real decoder behaviour after a trip (keyframe wait) not seen on goggles; a trip never
  happened in the 18 240 measured pictures, so it is proven by the fake-queue tests only.
- The whole suite and gates: not run (the lead's). The `-h full` probe adds one short ffmpeg start per binary.

## What the live run must show
Sender log has no line `Picture hand-over: back to the next-AUD cut` and no `at the next picture` line for NVENC;
goggles show a clean picture (no smear or grey blocks after the 31st picture), the same shown/late counts as
before, and latprobe A p50 lower by about one capture period (10 ms at 100 fps, 33 ms at 30 fps).

### For the live run (review r1, lead 20)
- Use the shipped 9.1 ffmpeg (set `SHRAMKO_FFMPEG` to the extracted bundled file
  `C:/dev/shramko-goggles-link/installer-out/dist/ShramkoGogglesLink/_internal/ffmpeg.exe`), not Shutter Encoder's.
- Sender log: count of `Picture hand-over:` lines (expect none for NVENC; after the r1 fix a stop no longer
  prints one; a `waiting for the next keyframe` line means a check tripped).
- A forced keyframe and an encoder restart mid-run (resolution change): picture clean within one frame after.
- A busy screen (large IDR, several 32 KB writes) at 100 fps: no smear after picture 31.
- Shown and late counts against a run of `de363de` with the same settings; latprobe A p50 before/after.

## Cost notes
- Most turns: waiting on the 29-file pipeline run (6 min, mostly `test_watchdog_sh.py`) with blocked sleeps;
  cheaper: run it once in the background with `SHRAMKO_FFMPEG` and PATH set, and exclude `test_watchdog_sh.py`.
- r1 fix (lead 20): most turns went to waiting on the 6-minute 9.1 measurement (12 realtime ffmpeg runs) with a
  blocked wait loop; cheaper: start it first, before the code fix, if the waits need not show the fixed splitter.
