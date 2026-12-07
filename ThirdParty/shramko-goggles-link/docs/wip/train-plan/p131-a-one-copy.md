# P131-A one-copy: one running copy of the program per PC

Branch `p131-a-one-copy` from the 1.3.1 base on `main`. Read `p131-00-common.md` first (contracts 1-5, file
ownership, rule on never starting the launcher to check arguments) and `00-common.md` (device-safety rules).
Code read: `train-1` `5b8c76b`.

## Goal

- One running copy of Shramko Goggles Link per PC, across all Windows user sessions.
- A second plain start prints `notices.ALREADY_RUNNING`, sends nothing to USB, adb or the goggles, exits rc 3 and
  closes its own console window after 10 s (no Enter to press).
- `--uninstall` beside a running copy prints `notices.UNINSTALL_WAITS`, waits (touching nothing) until the other copy
  is gone, then runs the 1.3.0 uninstall unchanged. Limit 10 min (Q6), Ctrl+C or close ends the wait, rc 3.
- `--selfcheck`, `--restore-usb`, `--scan-report` beside a running copy: `notices.BUSY_OTHER_MODE`, rc 3.
- Wiring for lanes B and C (contracts 2-4): Back-stop branch in `stream_rounds`, `--x264-threads` prefix and usage,
  READY line.

## Non-goals

- Detecting 1.3.0 or older copies (they take no guard; Q2). No goggles-side "another session" check.
- The Mac launcher `mac/goggles_link_mac.py` (train M) and the deploy CLI `deploy_goggles3.main()`.
- Any change in `deploy_goggles3.py`, `deadman.py` or the watchdog. The goggles-side behaviour of 1.3.0
  (`take_guard` take-over after a killed program) stays exactly as it is.
- The agents' lab lock `C:/dev/.goggles-lock` (a lab rule, not product code).

## Entry points (5b8c76b)

| What | Where |
|---|---|
| Start, flag dispatch, order of the first device contact | `shramko_goggles_link.py` `main()`: `--bind-winusb` first, `check_argv`, `--help`/`--about`, `start_log()`, `--restore-usb` -> `restore_usb()`, `--selfcheck` -> `selfcheck()`, `--version`, then `deploy.Adb(deploy.find_adb())`, `--scan-report`, `deadman.install(...)`, `--uninstall` -> `reach_service_mode` + `deploy.uninstall` |
| Exit code, "Press Enter" prompt, own-console test | `shramko_goggles_link.py` `run()`, `_owns_console()`, `_stop_bundled_adb()` |
| Redeploy loop, GogglesLost handling | `shramko_goggles_link.py` `stream_rounds()` (`except eyepiece_pc.GogglesLost`) |
| READY text | `shramko_goggles_link.py` `main()` inner `on_picture` |
| Stream options passed on | `shramko_goggles_link.py` `STREAM_PREFIXES`, `check_argv()`, `usage()` |
| Elevated helper start (a second process of the same exe, by design) | `shramko_goggles_link.py` `bind_winusb_elevated()`, `setup_winusb()` |
| Texts | `orchestrator/notices.py` constants (`START`, `UNINSTALL_DONE`, `RECOVERY`, ...) |
| What a second copy broke in run 4 | `deploy_goggles3.uninstall()` -> `take_guard()` -> `stop_by_watchdog()` stopped the other session's watchdog; the other copy's injected `dji_glasses`/keep-alive kept files; rc 1 "some receiver files are still on the goggles" |

## Device-safety analysis

How this lane could harm or strand the goggles: (1) a guard that blocks a copy which should run the stop (a close
handler or a `finally` waiting on the lock) would leave the goggles in receiver mode until the watchdog acts;
(2) a stale lock after a killed program would block every later start, including `--uninstall`, the documented way
back; (3) a guard that lets two copies through brings back run 4 defect 2; (4) taking the guard in the elevated
`--bind-winusb` child would make the driver bind fail and the parent hang.

**Invariant (rule): the guard is decided once, before the first USB, adb or goggles contact, and only by an OS
object the kernel frees when its owner process dies; no stop path (deadman handler, `stop_once`, `stop_receiver`,
the watchdog) ever reads or waits on it.** Consequences: a killed copy frees the guard at once (abandoned mutex =
acquired; `flock` released on close), so the 1.3.0 take-over through `take_guard` still works; the watchdog's
"return by itself" never depends on the PC guard; modes that never touch a device (`--help`, `--about`,
`--version`) and the elevated `--bind-winusb` child (its parent holds the guard) never take it.

## Stages

1. **Guard module** (think). New `orchestrator/instance_guard.py` per contract 1. Windows: `CreateMutexW(None,
   False, r'Global\ShramkoGogglesLink-1')`, then `WaitForSingleObject(h, 0)`: `WAIT_OBJECT_0` or `WAIT_ABANDONED`
   = ours, `WAIT_TIMEOUT` = another copy. `ERROR_ACCESS_DENIED` on `Global\` -> `Local\` + one `log_only` line.
   The handle stays referenced for the process lifetime (module global); `release()` only for tests. POSIX:
   `flock` on `<tempfile.gettempdir()>/shramko-goggles-link.lock`, opened `0o666`. `wait_free(timeout_s, on_wait)`
   polls `acquire` every 1 s, calls `on_wait()` once, returns the guard or None (time-out, KeyboardInterrupt).
   Ready: `tests/test_instance_guard.py`: two `acquire()` in two child processes (`subprocess` + `-c`), second gets
   None; first child killed (`kill()`), next `acquire` succeeds (stale-lock case); `wait_free` returns a guard once
   the holder exits; on Windows the mutex name starts with `Global\`. Style sample: `tests/test_quick_edit_off.py`
   (ctypes kernel32 faked) for the `Local\` fallback; `tests/test_deadman.py` for process-level tests.
2. **Launcher placement and exit** (by spec). In `main()` right after `--version` and before `show_start_notice()`
   and `deploy.Adb(...)`: classify the mode. Stream (no mode flag) -> `acquire()` or `ALREADY_RUNNING`, rc 3.
   `--uninstall` -> `acquire()` or `say(UNINSTALL_WAITS)` + `wait_free(600, ...)`, None -> rc 3. `--selfcheck`,
   `--restore-usb`, `--scan-report` -> `acquire()` or `BUSY_OTHER_MODE`, rc 3: these three move below the guard
   (today `--restore-usb` and `--selfcheck` run before it; keep `start_log()` first). `run()`: rc 3 prints no
   report hint and no "Press Enter"; with its own console it sleeps 10 s, then returns. Texts in `notices.py`
   verbatim from contract 4.
   Ready: `tests/test_launcher_131.py` with `instance_guard.acquire` monkeypatched to None and `deploy`/`winpnp`
   replaced by fakes that record calls: plain start, `--uninstall` (wait time-out), `--selfcheck`, `--restore-usb`,
   `--scan-report` -> rc 3, zero calls to `Adb`, `find_adb`, `reach_service_mode`, `restore_usb`, `selfcheck`,
   `winpnp.*`; `--bind-winusb`, `--help`, `--version` never call `acquire`; uninstall with a guard after two waits
   calls `deploy.uninstall` once. Style sample: `tests/test_start_notice.py` (runs `main()` with fakes).
3. **Wiring of B and C** (by spec, contracts 2-4). `STREAM_PREFIXES` + usage line (contract 3); `stream_rounds`
   Back branch (contract 2); READY line (contract 4). **Already on the base** (contracts commit on `train-131`,
   see `docs/wip/p131-prep.md`): `--x264-threads` prefix and usage, `--no-update-check`, the Back branch through
   `ended_on_goggles(deploy, adb)`, the update-notice hooks of contract 6. Left to lane a: `notices.BACK_STOPPED`
   and the `START` sentence of contract 6 in `notices.py`, the READY line, and the tests below.
   Ready: in `tests/test_launcher_131.py`: `check_argv(['--x264-threads=2'])` is None and `['--x264-threads', '2']`
   is refused (taken from `7731f89`); a fake `eyepiece_pc.run` raising `GogglesLost` with
   `deploy.ended_on_goggles` -> True: `stream_rounds` returns after one round, prints `BACK_STOPPED`, never calls
   `deploy.deploy` again; -> False: second round as 1.3.0 (`reach_service_mode` called again).

## Negative controls

Each new test must fail on the base: `python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py"
--repo <worktree> --ref <base commit> --files shramko_goggles_link.py orchestrator/notices.py -- python -X utf8 -m
pytest -q tests/test_launcher_131.py` (expect `NEG OK`). `tests/test_instance_guard.py` imports a new module: on
the base it fails on import, which counts; additionally state in Status that the stale-lock test fails when
`acquire` is replaced by a plain lock file (write that variant once, run it, discard it).

## What the adversary reviewer should attack

- Any path that reaches `Adb(...)`, `find_adb()`, `winpnp`, `Goggles.open` or `reach_service_mode` before the guard.
- The onefile build: bootloader + child both alive; does the child alone hold the mutex, and does the elevated
  `--bind-winusb` (a new bootloader + child) stay outside it? Does `setup_winusb` waiting on the helper deadlock?
- `WAIT_ABANDONED` handled as acquired; handle not garbage-collected (a dropped handle frees the mutex silently).
- `Global\` from a standard user in session 2 (Fast User Switching); the fallback must still block two copies in
  one session.
- `--uninstall` waiting: does Ctrl+C during the wait reach any device code? Is `deadman.install` (it sends a stop
  request on close) installed only after the guard is ours?
- Texts: R40 tone (no "ERROR", nothing to type, no extra click), banned-phrase scan of `tests/test_start_notice.py`.

## Status

- [x] 1. guard module + tests, NEG (8d2abcf): `tests/test_instance_guard.py` 12 passed, 1 skipped (POSIX-only) on Windows; ruff clean. NEG OK vs train-131 (module absent, import error). Plain O_EXCL lock-file variant of `acquire`: stale-lock test `test_second_copy_gets_none_and_a_killed_copy_frees_the_guard` FAILED (variant run once, discarded). API beyond contract 1: keyword args `acquire(name, log=None, kernel32=None)`, `wait_free(timeout_s, on_wait, name, log, poll_s, sleep, clock)`; stage 2 should pass `log=log_only`. CreateMutexW failure other than access denied, or WAIT_FAILED, = another copy (None) with a log line.
- [x] 2. launcher placement, rc 3, texts + tests, NEG: `take_instance_guard(argv)` in `main()` right after `start_log()` + `--version`, before `--restore-usb`/`--selfcheck` (moved below it) and any `deploy`/`winpnp`; `run()` rc 3 = no report hint, no Enter, 10 s sleep only with its own console. `notices.ALREADY_RUNNING`, `UNINSTALL_WAITS`, `BUSY_OTHER_MODE` (contract 4 words, wrapped to 80 columns; `tests/test_notices.py::test_format_works` now passes `mode=`). Uninstall time-out/Ctrl+C prints nothing beyond `UNINSTALL_WAITS` (log line only), rc 3. `tests/test_launcher_131.py` 15 passed; 15 launcher-related test files 237 passed; ruff clean. NEG OK vs train-131 (10 of 15 fail on base; the 5 that pass are the no-guard modes and rc 1 regression checks).
- [x] 3. wiring of B, C, D (contracts 2-4, 6) + tests, NEG (this commit): `notices.BACK_STOPPED` (contract 4 words, 80 columns; the launcher prints it `.rstrip()`), `START` gains the contract 6 sentence as lines 5-6 (each <= 120 columns; `tests/test_notices.py` and `tests/test_start_notice.py` now allow up to 6 lines, the details link stays line 4), READY line per contract 4. `tests/test_launcher_131.py` +10 tests (25 passed): contract texts, `--x264-threads` (from 7731f89) + usage order, Back -> one round + `BACK_STOPPED`, no Back -> second `reach_service_mode`/`deploy` as 1.3.0, check error/missing/non-True = False, READY line through `main()`, `update_notice.at_start(__version__, argv, PAGE, say, log_only)` once right after START on a plain start, never in `--uninstall`/`--scan-report`, failure only logged. 44 passed in the three touched test files; 106 passed with `-k "launcher or notice or start or x264 or deadman or argv or usage"`; ruff clean. NEG OK vs 1189430 (stage 2): 4 of 25 fail (texts, Back, no-Back, READY; no-Back fails only on its `BACK_STOPPED` assertion); the x264 and update-hook tests pass on the old code because those hooks were already on `train-131` (contracts commit).
- [x] G3, G4, G5, G6 via `scripts/gates.py --only G3,G4,G5,G6 --base train-131` (2026-12-02, log review-131/gates-p131-a-G3-G6.log): G3 PASS, G4 391 passed 1 skipped, G5 PASS, G6 0 hard 0 notice; review `SHIP` still open
- [x] Review round 1 fixes (review-131/a-r1-review.md, a-r1-adversary.md), code only:
  - Finding 1 / A1 (access denied on `Global\` fell back to an empty `Local\`): fixed. `instance_guard` now creates the mutex with `CreateMutexExW(SYNCHRONIZE)` and `MUTEX_SDDL` (SYSTEM + Administrators full, Authenticated Users SYNCHRONIZE), so every user/elevation can wait on it; access denied on it = another copy (None), no `Local\` fallback anywhere. Contract 1 in `p131-00-common.md` updated. Tests in `tests/test_instance_guard.py`: fake-kernel access denied -> None and only Global tried; adversary tests ported (empty-DACL Global holder -> `acquire` None, `wait_free` waits and times out); our mutex DACL contains SYNCHRONIZE for AU. NEG OK vs HEAD 5601ad5 (4 failed on the old module).
  - Finding 2 (uninstall time-out left the "removal starts by itself" promise): fixed. New `notices.UNINSTALL_NOT_DONE` ("Nothing was removed, because the other window is still open. Close that window, then start the removal again."), said after the wait ends without the guard (time-out or Ctrl+C); added to contract 4. `test_uninstall_waits_then_times_out_with_rc_3` checks it. NEG OK vs 5601ad5 (1 failed).
  - Tests: test_instance_guard, test_launcher_131, test_notices, test_start_notice: 59 passed, 1 skipped; ruff clean on touched files.
  - Not verified: a real second Windows user or a real elevated first copy (no second account; launcher must not be started). G8 has no step for it: live_note asks for one.
- [x] SHIP: reviewed head 8d5333544fc625ac53fb85034316937ad9fa7e70; review files C:/dev/ggl-wt/review-131/a-r2-review.md, C:/dev/ggl-wt/review-131/a-r2-adversary.md; live notes: a: Add a G8 step S6: with copy 1 started via "Run as administrator" and streaming, double-click a normal (non-elevated) copy 2 in the same session; it passes when copy 2 prints ALREADY_RUNNING, exits rc 3 within 3 s, and its runlog has zero adb/USB lines and no "access denied" fallback.

## Cost notes
- Review r1 fix (lane a): 14 replies; most cost was the Windows DACL test (GetSecurityInfo by ctypes) and a failed heredoc edit; a findings file carrying a ready SDDL and the ported test would save two steps.
- Stage 3 (lane a): 14 replies; most cost was finding which wiring was already on the base, the START line limits in two other tests, and a Python heredoc whose `\n` the shell ate (use Edit for status files); a plan line "START grows to 6 lines, relax test_notices/test_start_notice" would save one run.
- Stage 1 (lane a): 6 replies; most cost was reading the contract and ownership slices; a ready-made sample of a child-process lock test would have saved one design step.
- Stage 2 (lane a): 13 replies; most cost was locating main()/run()/contract slices; a line-range index of `main()` in agent-map would save two reads.
- Gates G3-G6 run (gate runner): 3 replies; the 4-minute G4 suite was the only cost, nothing to cut; the gate-runner prompt could name the exact `--only` spelling (comma or space) to skip one guess.
- Ship record (lane a): 4 replies; most cost was reading the prompt and the status slice; a status line for the SHIP record in the prompt's example would save one check.
