# u164-vbv: picture buffer 250 ms of the bitrate by default, never over 1 MiB (lead 34, 06.12)

Base `train-164` 7a8552b, branch `u164-vbv`, worktree `C:/dev/ggl-wt/u164-vbv`. Commit after every step, no push.
Device-safety rules: `docs/wip/train-plan/00-common.md` "## Device-safety rules" (this lane changes how big a picture
can be on the way to the goggles: the 1 MiB rule is a goggles rule).

## Why (measured on the owner's hybrid laptop by camera, vault b98bec3, lead 34 decision (a))
Desk latency screen->eyepiece p50/p95 ms and 1 Hz pulse dips per second (keyframe every 1 s squeezed by a tight buffer):
QSV default 44.2/53.2, dips 16/s; QSV `--vbv-ms=250` 44.6/54.1, dips 7/s; NVENC default 45.0/69.5 (max 154);
NVENC `--vbv-ms=250` 39.6/61.0. Same latency, half the pulse. Owner: latency first, then smoothness; the pulse was his
"compression problem every second". Keyframe interval STAYS 1 s (goggles cannot ask for a keyframe); bitrate stays 30.

## Steps
1. **V1 default.** Not given `--vbv-ms` -> the encoder's buffer = 250 ms of the CURRENT bitrate (`_encoder_args` in
   `eyepiece-pc/eyepiece_pc.py` ~176, `encoder_command` ~486; `VBV_MS_RANGE` ~1105; the tester's `--vbv-ms` still wins).
   Every encoder the plan has (nvenc, qsv, amf, x264 software, and whatever else `_encoder_args` builds); every restart
   of the encoder (autotune bitrate/fps steps) recomputes it from the new bitrate.
2. **V2 cap.** The buffer never exceeds the existing 1 MiB rule (`autotune.MAX_IDR_BYTES`, the note at autotune.py ~90:
   "Mbit/s x buffer / fps over 1 MiB makes keyframes the goggles drop"): read how that rule is computed today and make
   the 250 ms default obey it with margin (e.g. at 50 Mbit -> ~140 ms). One rule, not two copies of the number.
3. **V3 visible.** The existing encoder/start log line shows the buffer in ms and bytes and "(default)" or "(--vbv-ms)".
   The Mac native path (`macos-native/`) logs a buffer it does not apply: leave it, write one line in Status.
4. **Tests.** (a) defaults: the buffer is 250 ms of the bitrate for each encoder at 30 Mbit; (b) property over a grid of
   bitrates 5..120 Mbit x fps 30..120 x encoders x `--vbv-ms` given/not: the buffer bytes never exceed the rule's limit;
   (c) `--vbv-ms` given wins (in range); (d) autotune step recomputes. NEG for (a) and (b) against 7a8552b
   (`C:/Users/andri/.claude/skills/limit-safe-work/scripts/neg_control.py`). Then every test that reads
   `_encoder_args`/`encoder_command`/`vbv` (`git grep -l -e vbv -e encoder_command -e _encoder_args tests/`), ruff.
   Existing tests that pinned the old 2-picture default: update them to the new default only where the default is
   what they test; say which in Status.
5. **Self-test** of the real encoders on this PC (main PC: NVIDIA + whatever `--selftest`/the encoder self-test tool
   in the repo runs — find it via `docs/agent-map.md`; it must NOT open USB or goggles): nvenc and x264 IDR sizes at
   30 Mbit with the new default vs 7a8552b; QSV/AMF only unit-tested here (say so).

Python: `C:/dev/ggl-wt/venv313/Scripts/python.exe`. Never run the program/launcher against goggles or USB.

## Status
- [x] V1 (one commit with V2: a 250 ms default without the cap is 1.56 MB at 50 Mbit, an unsafe state). `vbv_size()`
  in `eyepiece_pc.py` is the one sizing rule, called by `_encoder_args` on every encoder start (steps re-size it).
  Default 250 ms (`VBV_DEFAULT_MS`) for nvenc, qsv, amf, x264, videotoolbox (vaapi has no buffer: CQP). The preset's
  `vbv_frames` (1/2 pictures) no longer sizes the buffer; pictures only when the user chose them: new
  `autotune.Plan.vbv_frames_set` (= `bool(o.vbv_frames)` after settings.json merge), read by `plan_encoder_numbers`.
  Follow-up (gui lane, not done here): the window in Auto still shows the preset's "buffer N pictures"
  (`gui/stream.py` `plan_settings`, `gui/home.py` 496) while the encoder uses 250 ms.
- [x] V2 cap = `vbv_cap_bytes()` = `IDR_CAP_BYTES` (eyepiece_pc.py, R22 guard, == `autotune.MAX_IDR_BYTES`) x
  `VBV_CAP_SHARE` 0.9 = 943718 bytes; applies to default, `--vbv-ms` and pictures. 0.9 not the lead's "~140 ms at 50":
  that needs 0.83 and cuts 30 Mbit to 233 ms, against test (a) and the measured 250 ms. Now 50 Mbit -> 151 ms,
  60 -> 126 ms, 120 -> 63 ms. `autotune.limits()` (pictures at 50 fps, no margin) left as is.
- [x] V3 `encoder_buffer_line()`: "encoder buffer 250 ms = 937500 bytes (7500000 bits) at 30 Mbit/s (default)" /
  "(--vbv-ms)" / "(N pictures chosen in the settings)" + ", cut to 943718 bytes: ..." when the rule cut it; said in
  `session()` `command()` at every encoder start where it changed (a step logs the new size). The tester line no
  longer prints bits (points to this line). Mac: `native_sck` path returns before it (VideoToolbox native command
  takes no buffer, so no line); `macos-native/` left untouched as the plan says.
- [x] V4 `tests/test_u164_vbv_default.py` 46 passed: (a) 250 ms at 30 Mbit for nvenc/qsv/amf/x264/videotoolbox at
  50 and 100 fps + the ffmpeg line, preset pictures -> 0, `autotune.plan` marks only a chosen buffer (settings.json
  too); (b) grid 5 encoders x 20 bitrates 5..120 x 8 fps 30..120 x 8 `--vbv-ms` (0 = not given) x 5 pictures: never
  over `MAX_IDR_BYTES`, the cut reached; (c) `--vbv-ms` wins in range, over the rule cut; buffer line text;
  (d) session with an autotune step 100 fps 30 Mbit -> 50 fps 20 Mbit: bufsize 7500000 -> 5000000, two lines.
  NEG vs 7a8552b (eyepiece_pc.py + autotune.py) for (a)+(b): NEG OK, 15 failed on old, 15 passed on new.
  Every test file with vbv/encoder_command/_encoder_args/plan_encoder_numbers/tester_encoder_line (git grep): first
  run 688 passed, 11 failed, 13 skipped; the 11 were in 4 files, updated, re-run of those + new file 128 passed;
  ruff clean. Updated where the default is what they test: `test_sender_wiring_w2.py` (plain bufsize 600000 ->
  7500000; plan pictures reach the encoder only with `vbv_frames_set`), `test_t3a_fix_b2.py` (1.4.0 commands
  compared with `_with_vbv`: bufsize = the new default), `test_native_sender.py` (without frame logging the one
  stats line is the buffer line), `test_u164q_keyframe_vbv.py::test_tester_line` (size moved to the buffer line).
  `test_defaults_unchanged` there passes `vbv_frames=2` explicitly: kept (chosen pictures).
- [x] V5 the repo's sender self-test (`eyepiece-pc/selftest.py` FakeReceiver on 127.0.0.1, no USB/adb/goggles),
  driven by a scratch copy of its `main()` that prints the largest IDR and the buffer line, sender module new vs
  7a8552b; main PC (RTX 4090), autotune plan 30 Mbit, 300 pictures, all selftest checks PASS in every run.
  Largest IDR bytes old -> new: nvenc test source 30255 -> 62392 (100 fps); x264 test source 67384 -> 129913
  (50 fps); nvenc desktop source 45448 -> 578239 (all under the 937500-byte buffer and the 1 MiB rule). Stream
  bytes, test source: nvenc 7006615 -> 11281644 (3 s; 30 Mbit = 11.25 MB), x264 15156492 -> 22832864 (6 s): the old
  2-picture buffer under-filled the bitrate. QSV/AMF: unit tests only (no Intel/AMD encoder on this PC).
  Not done here: the review + goggles-safety adversary below (the lead's agent).

## Review + goggles-safety adversary (one agent, after V5): verdict first line SHIP/HOLD
## Cost notes
- u164-vbv worker (06.12): most turns went to tracing who else pins the old buffer (GUI shows plan pictures, 1.4.0
  byte-for-byte test, native-sender "no stats line" test) and a 3.3 min run of every vbv-touching test file; a
  list of "tests that pin encoder command bytes" in docs/agent-map.md, and running only failing files first, would
  have saved ~4 turns. The old-module self-test needed orchestrator/ on sys.path (one wasted run).

## Fix stage after review HOLD (lead 34, review `C:/dev/ggl-wt/review-34/review-u164-vbv.md`)
First merge the adversary's tests: `git merge --no-ff u164-vbv-adv` (551e2cf, `tests/test_u164_vbv_adv.py`, 5 fail now).
- [x] M1 (eyepiece_pc.py `vbv_size` cap_steps: cut x STEP_DOWN**n, floor 0.5; `args.idr_cap_steps` counted where over_cap is popped; adversary test now passes cap_steps=1 for the stepped bitrate) over-cap step: after a keyframe over 1 MiB the -10 % step must shrink the buffer even when the cap cut it
  (`vbv_size` eyepiece_pc.py ~204, reaction ~2354-2371, autotune.py ~603-615): count over-cap events in the session and
  shrink the cut by `STEP_DOWN ** n` (or the smallest equivalent); the adversary's tests pass; NEG vs the lane head.
- [x] M2 (`VBV_LEGACY_ENCODERS`; golden fixture of 7a8552b commands, 256 rows, byte-identical test; QSV keyframe size at 30 and 50 Mbit measured on the laptop with candidate 3 (selftest, no goggles): NOT measured by this worker, no Intel here) lead's decision: the 250 ms default applies ONLY to encoders measured with it: `h264_nvenc`, `h264_qsv`
  (owner's laptop by camera) and `libx264` (self-test). AMF (`-enforce_hrd` absent, no AMD here) and VideoToolbox
  (`-bufsize` use unverified, no Mac) keep the 1.6.3 buffer exactly (byte-identical command vs 7a8552b for them —
  test). The cap applies to all as now. One line in Status: QSV keyframe size at 30 and 50 Mbit is measured on the
  laptop with candidate 3 (selftest, no goggles).
- [x] m GUI (`eyepiece_pc.buffer_ms_in_use`, `vbv_ms` in `plan_row` and the settings event; home.html/picture.html show "250 ms", the chip diff drops the buffer; keys picture.part_buffer_ms/part_ms x5 + sync_shell_i18n; tests/test_u164_vbv_gui.py) GUI: the window must not show the preset's "buffer N pictures" when the encoder uses the ms default
  (`gui/stream.py` plan_settings, `gui/home.py` ~496, `gui/ui/screens/picture.html` ~215-216 chip "picture buffer 1 -> 2"):
  show what the encoder really uses (e.g. "250 ms") or drop the buffer item from the chip; i18n in en/pl/ru/tr/uk via
  the repo's sync script; tests.
- [x] tests (1804 passed, 23 skipped; ruff clean; NEG OK for eyepiece_pc.py and for the GUI files vs a11322c) lane files + adversary file + GUI tests touched + every test reading these (git grep), ruff; NEG per fix.
- u164-vbv fix worker (06.12): most turns went to the GUI tests that pin chip strings (3 rounds of one page test) and a 5 min run; grepping tests for 'picture buffer' before editing the UI would have saved ~3 turns.
