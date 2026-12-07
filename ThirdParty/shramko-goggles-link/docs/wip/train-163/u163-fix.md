# Lane u163-fix: small fixes for 1.6.3 (lead 31, 06.12)

Base `train-163` (ade4759). Owned files: `tests/test_gui_u162_res.py`, `tests/test_web360_fixd6_nothing_after_stop.py`
(and, only if the failure is a product bug, the smallest product change it needs: write it in Status first),
`tests/test_feedback_offer.py`, `orchestrator/bridge_goggles2.py` (encoder choice and its user message only) and new
tests for it. Rules: `docs/wip/train-plan/00-common.md`; code map `docs/agent-map.md`.

## Items
1. F1 test isolation: `tests/test_gui_u162_res.py` writes the real `~/.config/shramko-goggles-link/settings.json` on
   Linux, so a second run fails 4 tests (TN000, PR #160 thread, 06.12). Every settings path in the test goes to
   `tmp_path` (monkeypatch the settings location the product uses); add a guard test that fails if any test in that
   file touches the real user settings path. Check the same pattern in the other `tests/test_gui_*` files with a grep
   and list (do not fix) other offenders in Status.
2. F2 `tests/test_web360_fixd6_nothing_after_stop.py::test_without_web360_the_exit_comes_right_after_the_stop_request`
   fails on main on this PC (3 of 3 on 06.12; passed in 1.6.2's G4 on 05.12 23:10): `after == []` — no "exit after
   0.x s" row strictly after "stop request". Find the cause (timestamp resolution/equality, ordering, environment)
   from the child's rows; fix the test if the product behaves as specified; if the product changed, say so and stop.
3. F3 CI flake `tests/test_feedback_offer.py::test_queue_flush_does_not_delay_start`: 1.49 s vs a 1.0 s bound on
   hosted Windows once (05.12); widen the bound only as much as the hosted runners need, keep the negative control
   meaningful (a real delay must still fail).
4. F4 bridge path (Goggles 2 / Integra, `orchestrator/bridge_goggles2.py`) on a PC without an NVIDIA or AMD hardware
   encoder (report A-20261205-0014: Intel Arc B580 only, 1.6.0 picked ddagrab+nvenc, "Capture ended", 0 pictures):
   read how 1.6.2 chooses and falls back (around ENCODERS, the NV_ENC_ERR_NO_ENCODE_DEVICE fallback); when neither
   nvenc nor amf can open, end with one clear line naming the video card(s) found and that this path needs NVIDIA or
   AMD today (the Goggles 3 path supports Intel), instead of a capture error. No change to what is sent to the goggles.
5. F5 (lead, 06.12, added during the lane): fix the settings leak listed under F1 in `tests/test_gui_u161_quality.py:191`
   and `tests/test_gui_u161_quality_page.py:37` (autotune reads/writes a temp settings file on Windows, Linux and
   macOS), extend the guard so these files fail if they touch the real settings path; fix the same-timestamp check in
   the web360 test of `tests/test_web360_fixd6_nothing_after_stop.py` (file order, assertion unchanged).

## Status
- [x] F1 `appdata` now patches `settings.settings_dir` (+ APPDATA, XDG_CONFIG_HOME) -> tmp_path on every OS; autouse
  guard `real_settings_untouched` fails a test that loads/saves the real file (or changes its mtime), with its own
  trip test; `tests/test_gui_u162_res_isolation.py` checks the fixture on linux/darwin/win32. 19 passed; NEG OK
  (old fixture: linux, darwin fail). Other offenders (not fixed): `tests/test_gui_u161_quality.py:191` and
  `tests/test_gui_u161_quality_page.py:37` set only APPDATA, while autotune (`eyepiece-pc/autotune.py:694-706`) reads
  and writes the tuning cache in `settings.settings_path()`: on Linux/macOS that is the real file (conftest stops
  redirecting once a test sets APPDATA itself). `test_gui_u161_quality_r1.py` is covered by its autouse `own_settings`.
- [x] F2 cause: timestamp resolution, product as specified. Child rows: `1238028.3590 stop request`, `1238028.3590
  the window was closed: asked the goggles...`, `1238028.3590 exit after 0.3 s`: the exit came within 0.1 ms, same
  `%.4f` stamp, so `t > t_stop` dropped it. The test now takes the rows after 'stop request' by file order (written
  under one lock); the assertion (exactly one row, `exit after 0.[0-5] s`) is unchanged. 3 of 3 runs pass, file 4
  passed; NEG OK (old test fails on the same product). Not fixed (out of scope): the web360 test's `late_bytes` uses
  the same `t > t_stop`, so a byte row with the same stamp right after the request would slip through (false pass).
- [x] F3 bound 1.0 -> 2.0 s (`START_BOUND_S`; hosted max seen 1.49 s, the fake POST stays 3.0 s). Negative control in
  the file: `test_queue_flush_bound_still_catches_a_flush_that_blocks_start` makes the flush join on the start path
  and asserts start then takes >= the bound (passes, so a real delay still fails the main test). neg_control.py not
  applicable: test-only change, product unchanged vs ade4759. File 24 passed, ruff clean.
- [x] F4 1.6.2 choice: upstream `default_windows_encoder` = nvenc if `System32\nvEncodeAPI64.dll`, amf if
  `amfrt64.dll`, else nvenc; the prewarm only varies fps/Mbps, never the encoder; the NO_ENCODE_DEVICE text
  (HYBRID_GPU_TEXT) is only for captures other than ddagrab. So on an Intel-only PC 1.6.2 ends with "The video encoder
  (NVIDIA NVENC) could not encode", 1.6.0 (no prewarm) with "Capture ended". Change (`orchestrator/bridge_goggles2.py`,
  messages only, the encoder choice untouched): `encoder_dlls()`, `video_cards()` (gpu_probe DXGI, render-only laptop
  cards included; fallback winpnp names, vendor unknown), `no_nvidia_amd()`, `NO_NVIDIA_AMD_TEXT`. run_bridge
  `hardware_check` (default = not simulated): (1) neither DLL and no NVIDIA/AMD card -> the line before any ffmpeg;
  (2) encoder test failed and every card known and none NVIDIA/AMD (left-over DLL) -> the line, 1.6.2 text to the log;
  (3) same for "Capture ended" with prewarm off (line without "Nothing was sent"). Tests
  `tests/test_bridge_163_f4_no_nvidia_amd.py` 16 passed; NEG OK (16 failed on ade4759: missing hook and functions,
  the old message). Bridge + gui_bridge tests 321 passed, 17 skipped; as an Intel-only PC with no DLL (pytest plugin
  in scratchpad) no other bridge test reaches the gate. Not verified: the real DXGI/ffmpeg strings on an Intel Arc PC
  (no such PC; device rule: the program is not run here).
- [x] F5 guard moved to `tests/settings_guard.py` (module-scoped autouse watch + per-test check; import it into a
  module): load/save of the real file, and every use of the default path checked under the Windows and Linux rules of
  `settings.settings_dir` on any PC (macOS rule reads the home folder: not simulated on Windows; `temp_settings`
  patches the folder itself). Used by `test_gui_u161_quality.py`, `test_gui_u161_quality_page.py`,
  `test_gui_u162_res.py` (+ trip test for an APPDATA-only redirect). Fixes: :191 takes conftest
  `program_settings_file`; the page's module `shell` fixture uses `temp_settings`. web360 test: `late_bytes` by
  file order after 'stop request'. 111 passed (the 4 gui files, r1, fixd6), ruff clean. NEG OK against an off-branch
  commit e6283f8 (guard + the two old redirects): exactly those 2 tests ERROR. web360 change: no NEG (the old
  check fails only when a byte row shares the request's 0.1 ms stamp; not reproducible on demand).

- [x] R review SHIP (review-31/review-u163-fix.md); minor 2 fixed by the lead: the guard's self-test shows the guard a
  decoy as "the real file" (a broken guard writes the decoy, never the owner's settings.json); the guard keeps the
  setup-time path for its mtime check. 49 passed; NEG by a plugin that breaks `is_real`: the self-test fails.
  Minor 1 (bridge_goggles2.py:1943, message only) left as a note.

## Cost notes
- u163-fix worker (06.12): ~30 replies. Most turns: F4 reading (upstream engine lives outside the worktree in
  `C:/dev/ggl-wt/integra-live/_upstream/`, found by ls) and F1's conftest autouse redirect that hid the guard; a line
  in `docs/agent-map.md` for "upstream goggles-bridge checkout + tests/conftest settings redirect" would save ~5.
