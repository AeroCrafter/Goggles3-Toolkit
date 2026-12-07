# p131 prep: git base of train 1.3.1

Base: `origin/main` = `86264bf` (merge of PR #51, train-1 = 1.3.0). Branch `train-131`, worktree `C:/dev/ggl-wt/p131-int`.

## Status

- [x] 1. base: worktree p131-int on `origin/main`, plan files from `plan-t2-m` (00-common.md is the newer plan-t2-m copy; main's copy `d052969` is in its history)
- [x] 2. lane-b note from LEAD-NOTE.md (`p131-b-buttons.md`, `docs/wip/p131-g8.md`)
- [x] 3. contracts commit: hooks in `shramko_goggles_link.py` for lanes b, c, d; unit tests (`C:/Python313/python.exe -X utf8 -m pytest -q tests`): before 354 passed (base `6bb605b` = origin/main code), after 354 passed; `ruff check shramko_goggles_link.py` clean before and after. No new test (hook tests are lane a's stage 3)
- [x] 4. lane worktrees `C:/dev/ggl-wt/p131-{a,b,c,d}` (branches `p131-a-one-copy`, `p131-b-buttons`,
  `p131-c-x264`, `p131-d-update-notice`) at the tip of `train-131`; `fix-x264-args` = `7731f89ec6d1...` (ok);
  `C:/dev/ggl-wt/review-131` and `U:/Temp/goggles-video/p131` exist; ENV.md "Base" line added
- [x] 5. `git push -u origin train-131` (plain); lane branches not pushed

Note for lane c: `git cherry-pick -n 7731f89` now conflicts in `shramko_goggles_link.py` (the base already holds
that hunk); the plan's next step `git checkout HEAD -- shramko_goggles_link.py` resolves it.

## Hooks in `shramko_goggles_link.py` (contracts commit)

- `FLAGS`: `--no-update-check` (contract 6); `STREAM_PREFIXES`: `--x264-threads` (contract 3); `usage()`: the two
  usage lines verbatim (x264 from `7731f89`, update check from contract 6).
- `ended_on_goggles(deploy, adb)` (new): `getattr(deploy, 'ended_on_goggles')`, missing/error/non-True = False;
  called first in `stream_rounds` `except eyepiece_pc.GogglesLost`: True -> `notices.BACK_STOPPED` (fallback
  `BACK_STOPPED_TEXT`, contract 4 text) and `return` (contract 2).
- `_update_notice()`, `update_check_at_start(argv)`, `remember_device(name)` (new, never raise; no-op while
  `orchestrator/update_notice.py` is absent). `main()`: `update_check_at_start(argv)` right after
  `show_start_notice()` unless `--scan-report`/`--uninstall`; `reach_service_mode`: `remember_device` at the
  `NotGoggles3` refusal when the code is known; `stream_rounds`: `remember_device('DJI Goggles 3')` after the
  first `reach_service_mode` (contract 6).

## Decisions

- Ambiguity 1: contracts 2, 3, 6 say "lane A calls/adds"; the lead asked for the hooks in this commit. Done here;
  lane a's stage 3 then only adds the tests (`check_argv`, Back branch) and the READY line, `notices.BACK_STOPPED`
  and the `START` sentence (both in `notices.py`, lane a's). Lanes b, c, d need no edit of the launcher.
- Ambiguity 2: "no behaviour change today" vs. the two new accepted flags. Reading taken: no existing path changes.
  `--no-update-check` is accepted and does nothing (there is no update check yet). `--x264-threads=<n>` before lane
  c is merged: the launcher accepts it, `eyepiece_pc.parse_args` (argparse) refuses it with exit 2 before
  `reach_service_mode`, i.e. before any USB/adb/goggles contact (`Adb()` only stores the path; the deadman
  keep-alive acts only while a session is active). Merge order C first makes this window empty in a release.
- Ambiguity 3: model name for `remember_device`: the `device_profiles` name (`'DJI Goggles 3'`,
  `lookup(code).name` at the refusal); unknown code at the second refusal (PnP only) = nothing remembered.
- Lane d's tests monkeypatch `shramko_goggles_link._update_notice` (or `sys.modules['update_notice']`).

## Cost notes

- Prep 2026-12-02 (~20 replies): most turns went to waiting on the full unit suite (3.5 min, twice, background
  plus polling) and to deciding the "no behaviour change" reading of the new flags. Cheaper: a `-k launcher`
  subset named in ENV.md for launcher-only changes, and the contracts naming the base-commit hooks up front.
