# p131 integration gates

## Status

- [x] merged c-x264 (115db72), b-buttons (434b6a8), d-update-notice (bc79d1b), a-one-copy (8630675), --no-ff, no conflicts
- [x] tests of all merged lanes' own files plus the other test files changed since main (41 files): 538 passed, 1 skipped, 1 failed (339 s)
- [x] the one failure: tests/test_start_notice.py::test_no_banned_phrases[README.md] (lane d's test against lane b's README line: "1.2.0/1.3.0 users: presses ... may" matched FUTURE_DATE). Fixed in README.md by rewording to "If you used 1.2.0 or 1.3.0, ... could have changed"; test_start_notice + test_notices: 19 passed
- [x] lane a tests again (test_instance_guard, test_launcher_131) plus test_bridge_back: re-run after merge, see commit
- Not run: G2/G3/G5/G6, full tests/ directory (lead's gates), no goggles, no launcher.

## Train gates (train 1.3.1, `python -X utf8 scripts/gates.py --base main`, log `C:/dev/ggl-wt/review-131/gates-train-G1-G6.log`)

- [x] G1 PASS: duml self-check OK; enable packet 550e04662a1b112740076401349d
- [x] G2 PASS (rc 0, 3.7 s): PASS no B-frames
- [x] G3 PASS (rc 0, 228.9 s): simulation window_closed: PC side ok, goggles side ok -> PASS
- [x] G4 PASS (rc 0, 308.1 s): 539 passed, 1 skipped
- [x] G5 PASS (rc 0): All checks passed!
- [x] G6 PASS (rc 0): scan_injection: 0 hard, 5 notice
- [x] LINKS PASS: 0 missing relative link(s); gates: 7 run, 0 failed
- [x] G7 build PASS: `scripts/build_onefile.ps1` (SHRAMKO_PY = Store Python 3.11, SHRAMKO_ADB_DIR=C:/dev/_tools/platform-tools, SHRAMKO_FFMPEG = ffmpeg from 1.2.0 at C:/dev/_tools/ffmpeg-1.2.0/ffmpeg.exe, SHA-256 ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07, 110590976 bytes). Log `C:/dev/ggl-wt/review-131/gates-train-G7-build.log`.
  - Installer: `C:/dev/ggl-wt/p131-int/installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`, 54152228 bytes, SHA-256 a788db937f0da2b79566c4926181a1672a99e9723703fa05b6cfc82a3d024988
  - [x] `--selfcheck --goggles NO-SUCH-DEVICE` (fresh APPDATA, stdin /dev/null) rc 0, `selfcheck: PASS` (ffmpeg encoders h264_nvenc, h264_amf, h264_qsv, libx264; adb 1.0.41; receiver files). Log `C:/dev/ggl-wt/review-131/gates-train-G7-selfcheck.log`. The USB-open line not exercised (no-USB option).
  - Not run: G8 (live, lead's).

## After the buttons flag and version 1.3.1

- [x] 1. Merged `p131-b2-buttons-flag` (3ded2d4) into `train-131` (849bada), --no-ff, no conflicts: `3694afe`
- [x] 2. Version 1.3.1: `__version__` in `shramko_goggles_link.py`; `README.md` status line (v1.3.1, installer name);
  `docs/STATUS.md` (Updated line, installer name in "In short" and in `--restore-usb`). `llms.txt`, `AGENTS.md`:
  no version named. 1.3.0 history, notes and "as in 1.3.0" sentences left. No test pins the version literal
  (tests use `sl.__version__`).
- [x] 3. `docs/releases/1.3.1.md`; `docs/STATUS.md` section "What 1.3.1 changes". Issue #48 author: @wolfik958
  (GitHub API). Installer size and SHA-256 not in the notes yet (written after the final build, step 6).
- [x] 4. `git diff --stat v1.3.0..HEAD -- orchestrator/goggles_usb.py orchestrator/duml.py`: empty (rc 0, 0 commits);
  same against `origin/main` (9a1118f). The service-mode path did not change since 1.3.0.
- [x] 5. `python -X utf8 scripts/gates.py --base main` on `b4c043d`, log `C:/dev/ggl-wt/review-131/gates-131-G1-G6.log`,
  gates: 7 run, 0 failed:
  - G1 PASS: duml self-check OK; enable packet 550e04662a1b112740076401349d
  - G2 PASS (4.5 s): PASS no B-frames
  - G3 PASS (229.5 s): window_closed: PC side ok, goggles side ok -> PASS
  - G4 PASS (326.3 s): 554 passed, 1 skipped
  - G5 PASS: All checks passed!
  - G6 PASS: scan_injection: 0 hard, 5 notice
  - LINKS PASS: 0 missing relative link(s)
  - After the hash went into the notes: G6 + LINKS again PASS, test_start_notice + test_notices 19 passed.
- [x] 5b. G7 build PASS (rc 0): same command and variables as the first run (SHRAMKO_PY =
  `C:/Users/andri/AppData/Local/Microsoft/WindowsApps/python3.11.exe`, SHRAMKO_ADB_DIR, SHRAMKO_FFMPEG = 1.2.0 ffmpeg),
  `powershell -ExecutionPolicy Bypass -File scripts/build_onefile.ps1`, built from `b4c043d` (code identical to the
  final top; later commits are docs only). Log `C:/dev/ggl-wt/review-131/gates-131-G7-build.log`.
  - Installer: `C:/dev/ggl-wt/p131-int/installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.1.exe`, 54154044 bytes,
    SHA-256 939506d76694baa3a4ba5a81729605b31678dad6467a4349fce1628d8e9e3785, build log `version 1.3.1`
  - [x] `--selfcheck --goggles NO-SUCH-DEVICE` (fresh APPDATA in the scratchpad, stdin /dev/null) rc 0,
    `selfcheck: PASS` (ffmpeg h264_nvenc, h264_amf, h264_qsv, libx264; adb 1.0.41; receiver files). Log
    `C:/dev/ggl-wt/review-131/gates-131-G7-selfcheck.log`. `--version` not run (task rule: only `--selfcheck`).
- [x] 6. Installer size and SHA-256 written into `docs/releases/1.3.1.md`.

## Cost notes

- Gates (~14 turns): the 5-minute G4 and 4-minute G3 ran serially in one background job; cheaper would be to start G7's ffmpeg extraction in parallel with gates (done) and to record the 1.2.0 ffmpeg path in ENV.md so no search or extraction is needed.

## Cost notes

- Integrator p131 (~8 turns): most time went to the 6-minute test run; cheaper would be running only the lanes' own files (not every test changed since main) and testing README banned phrases across lanes before merge.
- Integrator 1.3.1 (~20 turns): most went to waiting on the 5-minute G4 + 4-minute G3 and to finding the exact G7 command (the status recorded variables, not the command line). Cheaper: record the literal G7 build and selfcheck command lines in ENV.md.
