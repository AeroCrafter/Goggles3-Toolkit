# Lane t1-f: calm notice, no typed consent (owner requirement R40)

Brief: `C:/dev/ggl-wt/tone-brief.md` (not in git). Branch `t1-f-calm-notice`, cut from `t1-d-deadman` f108250,
rebased onto `t1-d-deadman` 8447d3d (t1-d's watchdog move to /data/local/tmp; only overlap was a one-line stub
rename in `tests/test_deploy_guard.py`).
Details URL the program prints: `https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/safety/`
(`DETAILS = PAGE + 'safety/'` in `shramko_goggles_link.py`; the site lane creates the page).

## Status

- [x] 1. First-run prompt replaced: `show_start_notice()` prints `notices.START` on every start, logs
      version + SHA-256, asks nothing; `require_consent()`/`consent_path()` removed; old consent.json ignored.
- [x] 2. Texts: `notices.START` replaces `BANNER` + `FIRST_RUN`; `RECOVERY`, `UNINSTALL_DONE` calmer;
      refusals (`refuse_service_mode`, `not_goggles3_text`, `device_profiles` why/SUPPORTED_TEXT) calm, with
      where to follow the work. No condition, check, timeout or device-operation order changed (checked:
      `git diff f108250 -- shramko_goggles_link.py orchestrator/device_profiles.py` filtered to non-string lines
      shows only the consent function, the notice call, `DETAILS`, `ROADMAP`; no device module touched).
- [x] 3. Documents: docs/warnings.md = "How it works and safety" in the brief's order (AGPL 15-16 in full);
      README top = reassurance + one calm sentence with link + terms line, long risk block moved; FAQ rewritten;
      docs/releases/1.3.0.md and docs/agent-map.md follow. SECURITY.md unchanged: no sentence contradicted
      the new flow (it never mentioned typing yes).
- [x] 4. Details link derived from `PAGE`.
- [x] 5. Tests: `tests/test_start_notice.py` (no input on start path, <= 4 lines + terms + URL, log line,
      old consent.json untouched, banned-phrase scan of notices/device_profiles/launcher/README/warnings/FAQ);
      `tests/test_notices.py` updated; stub name in `tests/test_deploy_guard.py`; simulation scene
      `first_run_consent` -> `start_notice`. NEG control (old launcher + old notices.py): NEG OK, failed with
      "the start path read the keyboard". Ruff on changed .py files: all checks passed (also before).
- [x] 6. Status file final.

Results after the rebase onto 8447d3d: `pytest -q tests` 248 passed (rc 0); `scripts/simulate_waiting.py` rc 0,
no FAIL line, scene `start_notice` PASS (notice printed 2x, 0 questions, old consent.json untouched);
`scripts/scan_injection.py --diff t1-d-deadman`: 0 hard, 0 notice (run before the rebase).

## For the live gate

A first start on a PC with an empty `%APPDATA%` (and one with an old consent.json: same result) must show,
as the first lines of the window, with no question and no pause:

```
Shramko Goggles Link 1.3.0. Works with DJI Goggles 3.
It uses the goggles' service mode until power-off; close the program and they return to the DJI screen by themselves.
Free and open source (AGPL-3.0), not affiliated with DJI, provided as is; you use it at your own risk.
How it works and what to know: https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/safety/
```

then the usual waiting / service-mode lines and the picture, without any key press. The run log has the line
`start notice shown: version 1.3.0, text sha256 <64 hex>`. No `consent.json` is created. The old
`echo no | exe` check of train-1-gates.md no longer applies (nothing reads stdin before the picture).
Check the details URL opens once the site lane is live.

## For the release notes

The program no longer asks you to type "yes" before the first start: every start shows a short notice
(what it does, the terms, a link to the details) and goes straight on to the picture. All the details,
what stays on the goggles, how to remove it and the full terms, are on one page, "How it works and safety".

## Review

2026-12-01, independent reviewer. Device logic: none changed (every non-document hunk read: only strings,
the consent function replaced by `show_start_notice()`, the notice call moved to the former BANNER place,
`DETAILS`, `ROADMAP`; refusals still raise in `refuse_service_mode` before any command; the only `input(`
left is "Press Enter to close" after an error). Fixed: notice line 2 said service mode is "for this
session" but it lasts until power-off (now "until power-off"); FAQ/release notes said "three short lines"
for a four-line notice; warnings.md now says which ways of closing were checked live (window, Ctrl+C, kill
on 01.00.1400) and that PC sleep and a pulled cable were not; `--help` prints the terms line and the
details link (+1 test); README status line to v1.3.0; gate check in train-1-gates.md rewritten (the
program waits for goggles by design, so the check is "reaches `Waiting for the goggles` with stdin closed",
not "ends by itself"). Results: pytest tests 249 passed; simulate_waiting rc 0, 0 FAIL, `start_notice`
PASS; `ruff check .` all checks passed; NEG control (8447d3d launcher + notices.py) NEG OK.

REVIEW: SHIP

## Cost notes

- t1-f (2026-12-01, ~30 turns): most turns went to waiting on the 3-minute pytest and the simulation
  (run twice: once before, once after rebasing on t1-d's moved tip) and to a first NEG run that failed for
  the wrong reason (BANNER removed). Cheaper: name both files of a contract (launcher + notices.py) for the
  NEG control up front, and a fast pytest marker for the slow device-guard tests.
- t1-f review (2026-12-01, ~20 turns): most turns went to the 2-minute pytest plus the simulation and to
  restoring LF endings after a Python text-mode rewrite; cheaper: edit with the Edit tool only, and a fast marker.
