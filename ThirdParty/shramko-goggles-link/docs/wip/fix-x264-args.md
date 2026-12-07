# fix-x264-args (issue #48)

## Status

- [x] 1. Read: x264 branch is the fallback and first choice without a hardware encoder; CPU path = 1920x1080 at SOFTWARE_FPS 50, ultrafast, zerolatency, `-profile:v high` requested. Hardware branches send NO colour tags and the grab is converted by swscale defaults (not BT.709), so no colour signalling was added to x264 (it would be a false claim).
- [x] 2. Fix: `threads=1:8x8dct=1` in `-x264-params`; option `--x264-threads` (default 1) in eyepiece_pc.py, the launcher pass-through (`STREAM_PREFIXES`, usage text) is lane A's part on the 1.3.1 base, not in this branch.
- [x] 3. Tests `tests/test_x264_args.py` (4 tests here; the launcher test moved to lane A's `tests/test_launcher_131.py`). NEG OK (all 4 fail on the old code) . Also `tests/test_x264_stream.py`: real ffmpeg, one slice NAL per access unit, SPS profile_idc 100, 1 reference frame; NEG OK on a 16-thread PC (old code: 16 slices in AU 0).
- [x] 4. Offline proof (1080p50 testsrc2, 5 s, files in U:/Temp/goggles-video/x264-fix/):
  - old: 16.00 slices per frame (16 CPU threads), SPS profile_idc 66 (Constrained Baseline), 291.9 fps
  - new: 1.00 slice per frame, profile_idc 100 (High), 124.7 fps with 1 thread (2.5x the 50 fps target, synthetic source, no screen capture and scaling cost)
- [x] 5. Full tests: 190 passed. ruff on changed files: all checks passed (whole-repo ruff baseline was already failing, see ENV.md). Docs: no sentence became wrong (STATUS.md line 52 is a dated measurement, left).

- [x] 6. Landed on the 1.3.1 base (branch p131-c-x264, cherry-picked from 7731f89 without the launcher hunk). Live item X1 (G8, run by the lead) pending: `--encoder=libx264`, READY <= 60 s, send_fps 45-50, shown grows, no decoder errors.

Not verified on goggles: the decoder accepting the new x264 stream is checked in the next live gate. Not verified: speed with real screen capture; weak-CPU headroom on other PCs.

## Cost notes

- Most turns went on a shell heredoc eating `\n` in the usage string and a stray `cat` that hung; use the Write/Edit tools for any edit with backslashes.
