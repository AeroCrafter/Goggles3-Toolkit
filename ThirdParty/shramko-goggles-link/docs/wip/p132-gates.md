# p132 train gates (release 1.3.2)

## Status

- [x] merged `p132-a-watchdog` (`cafe282`) into `train-132`, `--no-ff`, no conflicts: `2139b65`. Lane review:
  round 1 SHIP (review `C:/dev/ggl-wt/review-t2/w1-r1-review.md`, device-safety adversary
  `C:/dev/ggl-wt/review-t2/w1-r1-adversary.md`), lead decision D7 on the adversary's F1, round 2 SHIP on the fix
  (`C:/dev/ggl-wt/review-t2/w1-r2-review.md`), the round-2 minors closed by the lead (`cafe282`).
- [x] version 1.3.2 (`fb1d803`): `__version__` in `shramko_goggles_link.py`, README status line, installer name in
  `docs/STATUS.md`, "(1.3.2 and later)" in `docs/warnings.md` and `SECURITY.md`. `llms.txt`, `AGENTS.md`: no version
  named. Release notes and the "What 1.3.2 changes" section of `docs/STATUS.md` are written after the live check.
- [x] `python -X utf8 scripts/gates.py --base main` on `fb1d803` (2026-12-02 23:11-23:21), log
  `C:/dev/ggl-wt/review-132/gates-G1-G6.log`, gates: 7 run, 0 failed:
  - G1 PASS: duml self-check OK; enable packet 550e04662a1b112740076401349d
  - G2 PASS (3.3 s): PASS no B-frames
  - G3 PASS (229.3 s): window_closed: PC side ok, goggles side ok -> PASS
  - G4 PASS (359.0 s): 659 passed, 1 skipped
  - G5 PASS: All checks passed!
  - G6 PASS: scan_injection: 0 hard, 5 notice
  - LINKS PASS: 0 missing relative link(s)
- [x] G7 build PASS on `fb1d803`: `scripts/build_onefile.ps1` (Windows PowerShell; `SHRAMKO_PY` = Store Python 3.11,
  `SHRAMKO_ADB_DIR=C:/dev/_tools/platform-tools`, `SHRAMKO_FFMPEG=C:/dev/_tools/ffmpeg-1.2.0/ffmpeg.exe`, the
  ffmpeg of 1.2.0, nothing downloaded). Log `C:/dev/ggl-wt/review-132/G7-build.log`.
  - Installer: `C:/dev/ggl-wt/p132/installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.2.exe`,
    54159787 bytes, SHA-256 `bfd0dc4242670c43adef9ca281a573e9f37b1dec0dfd430ed1fd0216a6d0481c`
    (1.3.1 was 54154044 bytes).
  - [x] `--selfcheck --goggles NO-SUCH-DEVICE` (fresh APPDATA and LOCALAPPDATA, stdin /dev/null): rc 0,
    `selfcheck: PASS` (ffmpeg encoders h264_nvenc, h264_amf, h264_qsv, libx264; adb 1.0.41; receiver files).
    Log `C:/dev/ggl-wt/review-132/G7-selfcheck.log`. The USB-open line not exercised (no-USB option).
- [ ] G8 live check under the lock: `docs/wip/p132-g8.md` (prompt `C:/dev/ggl-wt/workflows/prompts/p132-g8.md`).
  This exe and no other is the one that is run.

## After D8 (the build that is released)

- [x] first G8 run (S0-S2 PASS on the build above; S3 refused by the goggles, S4 not run): `docs/wip/p132-g8.md`.
  It showed the watchdog leaving the group on its attempt 7, at the end of the 5 s wait of the PC.
- [x] lead decision D8 (`0108be4`): the wait is 10 s with the read-only memory touch between reads. Review round 3
  SHIP, 0 blocker, 0 major, 2 minor, 1 nit (`C:/dev/ggl-wt/review-t2/w1-r3-review.md`); closed by the lead in
  `0383c83`: the wait ends on a wall-clock deadline and when the nudge times out; stale comments. The adversary's own
  test of R3-1 models time with its own clock and stays red by construction; `tests/test_watchdog_cgroup_pc.py::
  test_r3_wait_ends_on_the_clock_and_on_a_nudge_that_timed_out` holds the same rule with the real clock patched.
- [x] `python -X utf8 scripts/gates.py --base main` on `0383c83` (2026-12-02 23:53 to 2026-12-03 00:03), gates: 7 run,
  0 failed: G1 PASS; G2 PASS (3.3 s); G3 PASS (228.3 s); G4 PASS (378.2 s): 661 passed, 1 skipped; G5 PASS; G6 PASS
  (0 hard, 5 notice); LINKS PASS. (A run started at 23:51 on `504c141` was stopped by the lead for the round-3 fix;
  its last lines are the first block of `C:/dev/ggl-wt/review-132/summary.txt` and are not a result.)
- [x] G7 build PASS on `0383c83`, same builder and inputs as above:
  - Installer: `C:/dev/ggl-wt/p132/installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.2.exe`,
    54158654 bytes, SHA-256 `675e57e89461b89f5ad1cfa4c7e039c7c1b27aaff999522249d0e95378600d7e`.
    The build of the first G8 run (SHA-256 `bfd0dc42...`) was deleted before this build.
  - [x] `--selfcheck --goggles NO-SUCH-DEVICE`: rc 0, `selfcheck: PASS`.
- [x] G8 step S5 on this build: PASS, two runs (prompt `C:/dev/ggl-wt/workflows/prompts/p132-g8b.md`): section S5 of `docs/wip/p132-g8.md`.

Runner: `C:/dev/ggl-wt/lead-tools/p132_gates.sh` (one background command: gates, build, selfcheck; summary
`C:/dev/ggl-wt/review-132/summary.txt`).
