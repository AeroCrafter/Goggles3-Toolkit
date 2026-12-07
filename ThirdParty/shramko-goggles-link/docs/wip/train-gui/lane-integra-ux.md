# Train GUI, lane gui-integra-ux (lead 26): the window with a DJI Integra says what to do and shows the picture

Task: `C:/dev/ggl-wt/review-26/gui-integra-ux.md`. Worktree `C:/dev/ggl-wt/gui-integra-ux`, branch `gui-integra-ux`
from `origin/train-gui` 6de0d2b (BASE). No push, no merge; the launcher and the window are never run (tests only).

## Status
- [x] 1 F4: `gui.report`, `gui.update`, `gui.links` in the spec's hiddenimports;
  `tests/test_gui_spec_lane_modules.py` (lane_handler modules of `host.build()` + every gui/*.py listed). NEG OK.
- [x] 2 F1/U5 Home: `goggles_on_usb()` classifies with the PnP layout (`iface_tag`) and `dispatch(..., experimental=True)`
  like `gui/goggles.py`; a bridge device -> status `ready` + `path: 'bridge'`, device `BRIDGE_DEVICE`, text
  `BRIDGE_HINT`; home.html shows the hint + "Open the Goggles screen" (data-nav), hides Start; `HomeApi.start` with
  the watch's last listing = bridge returns `fail('bridge', BRIDGE_HINT)` + `screen: 'goggles'` (nothing started),
  JS goes there. Goggles 3 alone / two Goggles 3 unchanged; Goggles 3 + Integra: `pick_device` keeps the Goggles 3
  (unchanged, not TWO_TEXT: that is only for two Goggles 3). `tests/test_gui_integra_home.py`, NEG OK (6 of 7 fail
  on BASE, the 7th is the unchanged-Goggles-3 guard). `test_gui_ui_rules.py` ready buttons: + `home-goggles`.
- [x] 3 F3 `gui/stream.py` Events per kind: kind 'bridge' uses `BRIDGE_STEPS` (starting 0/3, looking 1/3 "Waiting
  for DJI Virtual Flight on the goggles" hint `BRIDGE_WAIT_HINT` with `usual_s` 1, usb 1/3 with the USB hint only on
  the bridge's own "waiting for USB / left USB" lines, answered 2/3 on `[bridge] {'event': 'ready'`, confirmed 3/3 on
  READY with the 'picture' event from the plan line; stop request/receiver "Stopping the picture" / "Closing the link
  to the goggles"; STOP_TEXT / SECONDS_STOP_TEXT -> receiver). `[bridge] sent N fps` -> 'stats' send_fps (the bridge
  logs it every 6th stats row, ~6 s). Goggles 3 steps unchanged; a Goggles 3 step id in a bridge session is ignored.
  `tests/test_gui_bridge_steps.py` (recorded B4 run log), NEG OK (4 of 5 fail on BASE, the 5th = Goggles 3 guard).
- [x] 4 console `not_goggles3_text` bridge branch: new line `VIRTUAL_FLIGHT_LINE` "Before that, on the goggles open
  More > DJI Virtual Flight and keep that screen." right after the experimental-path sentence; N3 text unchanged.
  Test in `tests/test_gui_integra_home.py` (`-k console`), NEG OK.
- [x] 5 `pytest tests/test_gui_*.py tests/test_update_notice*.py tests/test_spec_hiddenimports.py`: 512 passed;
  `test_bridge_launcher.py test_n3_report.py test_goggles_name.py`: 70 passed; ruff on touched files: clean. NEG OK
  for items 1-4. Fix found by the suite (d3de99a): `HomeApi.devices` was public, so pywebview exposed DeviceWatch
  (run/start/stop) to the page and `test_gui_adversary`'s exposure walk blocked in `DeviceWatch.run`; now `_devices`.
- Not verified: the live window (no launcher, no goggles in this lane): the lead re-runs G8 B on the rebuilt exe.
  The built file's hiddenimports (F4) are checked only by parsing the spec, not by a PyInstaller build.
- Open for the lead: Goggles 3 + Integra together keeps `pick_device`'s choice (the Goggles 3, "DJI Goggles 3
  connected."), not TWO_TEXT (TWO_TEXT is for two Goggles 3 only); the bridge fps reaches the window only from the
  log line it writes every 6th stats row (~every 6 s), its console status line is not tapped.

## Review 26 (HOLD) fixes
Report `C:/dev/ggl-wt/review-26/gui-integra-ux-review.md`; its tests copied as `tests/test_gui_integra_ux_review.py`
(bodies verbatim; added an autouse fixture with the synthetic Goggles 3 + Integra PnP list of `test_gui_goggles.py`:
an Integra is on this PC's USB, and the fresh listing must never read the real bus in tests).
- [x] R1 + R2: `HomeApi.start` decides by a fresh read-only listing (`_start_path`): the table's choice by name
  (`goggles_on_usb(bus_name)` = `winpnp.list_goggles(bus_name=...)`, what `--goggles` takes), else the watch's
  `read()`. The watch lists in `ended` / `error` too (updates `seen`, emits nothing: the result stays).
  `home._devices` is `lambda: program.devices` (a test that sets `p.devices = None` gets no listing).
  Tests changed to the new rule: `test_gui_ended_result.py` (listing goes on while the result shows),
  `test_gui_u4_steps.py` (one read in 'ended'). NEG vs 4437674 (home.py, host.py): 4 of 4 review tests fail.
- [x] A1: `home.home_base()` drops `--experimental-bridge`, `--bridge-probe` and `--bridge-bitrate-mbps` /
  `--bridge-seconds` (both forms) from Home's base options; the bridge only via `start_bridge(risk_ack=True)`.
  `test_a1_home_start_drops_the_bridge_flags_of_the_window_start`, NEG vs e7c9f79 OK.
- [x] R3: the bridge's 'picture' event has `shown: None` (Details shows a dash; the bridge counts no shown frames).
- [x] R4: a 'bridge' session that gets the Goggles 3 hook step 'service' (launcher's `bridge_path()` False) switches
  to the Goggles 3 steps, hints and lines for the rest of the session. R5: "The USB link ended" -> 'looking' (VF hint).
  `tests/test_gui_bridge_steps.py` (R3 assert, R4, R5 tests), NEG vs c16dcf3 OK (3 fail).

- After the review fixes (c469c6e): lane suite 519 passed, launcher tests 70 passed, ruff clean on touched files.
  Note for tests: `host.build()` + `home.start()` lists the real PnP bus unless `program.devices` is None (an
  Integra was on this PC's USB during the run: one adversary test saw 'bridge' until it was routed through
  `program.devices`).

## Review 26 round 2 (HOLD, test-only)
- [x] R2-1: `tests/conftest.py` `_no_real_usb_bus_read` (autouse): `winpnp.usb_nodes` fails the test unless faked
  (also at teardown, for a call from a thread or one the program swallows). It caught 2 tests reading the real bus:
  `test_gui_adversary.py::test_every_page_call_starts_the_bridge_and_n3_only_through_their_risk_box` (7 reads via
  Home's start; fixture `exposed` now fakes `winpnp.dji_devices` with the table's DEVICES and the sweep asserts
  `home.start` reached a session) and `test_deploy_guard.py::test_find_goggles_two_zv902_needs_goggles_flag`
  (pre-existing, `--goggles` name lookup; empty fake bus). Review test A1 calls `start({})` and asserts a run
  (NEG vs e7c9f79 OK). Lane suite 519 passed, launcher tests 70 passed, ruff clean.
- Not verified: the whole `tests/` run (2605 tests). It reached ~88% with the guard (only the 2 tests above failed
  up to there), then stalled: `test_watchdog_cgroup.py::test_target_directory_write_fails_bound_of_120_ticks...`
  sits in `tests/watchdog_harness.py:196` for over 60 s on this PC, and the rest of the files after it did not
  finish within 170 s either. Whether the guard catches a test in the last ~12% is open (the lead's full gate run).

## Cost notes
- Most turns: the lane suite hung silently for 7 min (pywebview exposure walk calling a new public attribute); a
  per-test `-o faulthandler_timeout=60` from the first run would have named the hanging line at once.
- Review fixes: the fresh listing in Start hit the real USB bus in an older test (an Integra is plugged in here);
  a fixture that fakes `winpnp.usb_nodes` for every Home test by default would have caught it before the suite.
- Round 2: most turns went to a whole-suite run beyond the asked scope (stalls in the watchdog harness on Windows);
  a known list of slow/hanging files in docs/agent-map.md would have let me exclude them up front.
