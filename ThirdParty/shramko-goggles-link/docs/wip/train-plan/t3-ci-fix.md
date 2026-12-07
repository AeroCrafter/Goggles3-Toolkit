# t3-ci: CI fix of train 3 (1.5.0), lead 22

Red run 47283475379 on `9638686` (same tests in `edcad60` = `origin/train-3`): Ubuntu G4 22 failed / 1736 passed;
Windows G4 hit its 900 s limit at 98 % (last test started `test_web360_sites.py::test_deovr_direct_hook_on_local_page`).

## Product (Linux, macOS)

- Normal run (no `--web360`) already does no Windows-only work elsewhere: `deadman.install` installs the console
  handler only under `os.name == 'nt'` (orchestrator/deadman.py:352), `bridge_goggles2.install_console_close` is a
  no-op off Windows (orchestrator/bridge_goggles2.py:1141), `display_startup` has no backend off Windows
  (eyepiece-pc/eyepiece_pc.py `_display_backend`). The CI line "console close handler not installed (no
  WINFUNCTYPE)" came from tests that simulate `os.name = 'nt'` on Linux, not from a normal run. Now proved on every
  OS by `tests/test_t3_ci_portable.py` (sys.platform / os.name simulated, a ctypes without WINFUNCTYPE).
- `--web360` off Windows was NOT refused (it went on to find a browser). Now: `eyepiece_pc.WEB360_OS =
  sys.platform == 'win32'`; `web360_check` refuses first with one line "--web360 (the 360 site mode) runs on Windows
  only for now: nothing was started" (parser error, exit 2). The launcher runs that parse before the instance guard,
  adb and USB. Reason: display modes, console handlers and finding our browser's processes are Windows-only or
  unverified elsewhere (Linux CI found no pid of a headless Chrome it started). `tests/conftest.py` sets it True so
  the logic tests of --web360 still run on every OS.
- Windows: `WEB360_OS` is True, the check is a no-op; a run without `--web360` never calls `web360_check`.

## Table (23 items of the red run)

| Test | Cause | Decision |
|---|---|---|
| deadman_m2::install_is_current_after_its_console_handler | rig simulates `os.name='nt'`; Linux ctypes has no WINFUNCTYPE | test: rig fakes WINFUNCTYPE when absent (portable) |
| deadman_m2::conftest_reset_still_fits | same | same |
| deadman_m2::without_a_hold_the_dead_man_path_is_1_4_0 | same | same |
| deadman_m2::without_a_hold_a_hanging_request_is_joined_2_7_s | same | same |
| end_state_own_server::not_this_runs_server_reads_nothing[nobody_listens] | Linux: `close()` does not wake the serving thread's `accept()`, the port keeps answering | test: `shutdown()` before `close()` in FakeAdbServer (portable) |
| t3a_A_adversary_r2::n1_control_exact_quoted_forms_still_match | Windows path is not absolute on Linux (`abspath`) | test: native path off Windows |
| web360_fix20a::p2_only_our_exact_profile_argument_matches | same | same |
| t3a_fix_b2::outside_web360_no_scale_d3d11...[nvenc], [amf] | ddagrab ladder | skipif not win32 |
| t3a_fix_b2::inside_web360_the_scale_chain_is_off...[nvenc], [amf] | ddagrab ladder | skipif not win32 |
| t3a_fix_b2::inside_web360_nvenc_on_a_1080p_screen... | ddagrab ladder | skipif not win32 |
| t3a_fix_b2::without_web360_the_ladder..._1_4_0[AMD], [NVIDIA] | "walk ran" clause wants the Windows-only scale_d3d11 probe | test: clause only on win32; the 1.4.0 equality still runs on Linux's own ladder |
| t3a_fix_b2::without_a_deadman_the_close_handler_restores... | console control handler | skipif not win32 |
| t3a_review_b_adversary_r1::console_close_display_handler... | console control handler | skipif not win32 |
| t3a_review_b_r1::restore_is_armed_before_the_mode_is_set | console control handler | skipif not win32 |
| web360_adv21b::a_reconnect_keeps_one_step | console control handler (`handlers[-1]` is deadman's) | skipif not win32 |
| web360_cdp::browser_launch_evaluate_burst_and_clean_close | browser found, our process tree by profile not found on Linux | skipif not nt (+ --web360 refused off Windows) |
| web360_cdp::close_when_browser_ignores_us_still_leaves_nothing | same | same |
| web360_display::restore_exactly_once_from_every_belt | console control handler | skipif not nt |
| web360_int21::pid_reused_by_another_process_is_a_dead_switcher | Linux start time in ticks since boot: `real - 10_000_000` < 0, the note is dropped as broken | test: another past start time on every OS |
| Windows G4 900 s | 98 % done at 900 s, browser tests slow on a software GPU | ci.yml: gate 1800 s, step 40 min, job 50 min |

No test deleted; no assertion weakened on Windows.

Found locally after the red run: `test_web360_session.py::test_helpers` (both OS) still expected deovr.com without
the utm marks that 142ea2e (in `edcad60`, not in `9638686`) adds; aligned with `tests/test_web360_utm.py:18`.

Local G4 on this PC (whole `tests`, one run, `--durations=40`, other sessions active, partly during my edits):
1552.6 s, 2022 passed, 1 failed (test_helpers above), 18 skipped. Slowest: web360_selftest 68.8 / 68.3 / 47.7 s,
watchdog_cgroup 63.6 s, watchdog_sh 59.3 s; 27 of the 40 slowest are web360 browser tests. No test hung.

## Status

- [x] worktree `C:/dev/ggl-wt/t3-ci`, branch `t3-ci-fix` from `edcad60`
- [x] product: `--web360` refused off Windows; normal run silent off Windows proved (9 tests, NEG OK on edcad60)
- [x] tests: table above; touched files locally 197 passed (Windows), ruff clean
- [x] ci.yml timeouts
- [x] local G4 time on this PC: 1552.6 s (log `U:/Temp/goggles-video/main-pc/t3ci-g4.log`)
- [x] pushed `551b32e` (step 1), then the head below with test_helpers
- [ ] CI run of the head: the lead's script waits; expected green on both OS (not verified: Linux not runnable here)

## Cost notes

- t3-ci (lead 22): most turns went to reading each red test's body one by one; a CI log with the assertion lines
  (pytest `-rA --tb=line` in G4) would have given the causes from one grep.
