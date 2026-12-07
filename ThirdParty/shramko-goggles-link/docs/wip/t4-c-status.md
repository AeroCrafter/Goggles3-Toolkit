# Lane t4-c: rework of PR #73 (experimental Goggles 2 path through goggles-bridge), status

The plan of this lane is `docs/wip/train-plan/t4-c-bridge-pr73.md` on branch `train-2`. This file is the working
status of the branch `intake/pr-73`; the lead removes it before the merge into `main`.

Sync ref (PR head `79fb84a` merged with `origin/main` `d6a67c0`): `ccbed7c`. Negative controls use it as `--ref`.

## Status

- [x] D11 to D19 confirmed by the lead (2026-12-03). N1 (heartbeat before the identity request) is NOT accepted:
  stage S7 does not run unless the lead says so.
- [x] S0 branch and sync: sync ref `ccbed7c`; the three commits of the author keep author and hashes
  (`ecea7ca`, `16cccc9`, `79fb84a`); `tests/test_bridge_goggles2.py` 24 passed, 4 skipped (needs_upstream)
- [x] S1 whole-packet guard and frame guard, NEG: `TEMPLATES`, `STAGE_TEMPLATES`, `parse_packets` (version 1,
  CRC-8, CRC-16), `check_outgoing(data, stage)`, `GuardedTransport(stage=1)` + `open_stage2()`, frame measured
  across writes by the last-fragment flag (video payload byte 2), first oversize frame raises and all later
  writes refused. `tests/test_bridge_guard_stages.py` 12 passed, 1 skipped (needs_upstream); NEG OK on `ccbed7c`
  (12 failed on the old guard); `tests/test_bridge_*.py` 64 passed, 5 skipped; ruff clean.
  Not verified here: simulator-mode flags byte `0x40` (ack 2, as heartbeat and identity) and "byte 2 of the video
  header = 1 on the last packet" (taken from `scripts/simulate_goggles2.py`); the needs_upstream test
  `test_upstream_packets_match_the_templates` checks both against goggles-bridge at the pin, CI only (D18).
- [x] S2 identity probe in the factory, simulator both ways, NEG: `IdentityRefused`, `incoming_packets`,
  `match_identity(reply, seq)` (D11), `probe_identity(inner, seq)` (one identity write through the stage-1
  transport, reads up to 1.5 s in 500 ms reads), `control_opener`, `transport_factory(..., open_inner=)` (counter
  in the closure, cap 3 across reconnects, another model stops at once, inner closed on every failed probe,
  stage 2 only after an exact match; once refused every later call refuses without opening), `run_probe` and
  `--bridge-probe` (`PROBE_FLAG`, `BRIDGE_FLAGS`, `parse_options()['probe']`), `run_bridge`: `transport` is now
  a dll -> fake inner link routed through guard and probe, refusal sets `stop_event` and is raised even if the
  engine swallows it, guard events reach the Reporter as a row (the PR passed `reporter` where
  `on_event(event, **fields)` is called: a TypeError on `frame_guard`). Simulator: own DUML decode/replies
  (no goggles-bridge import in `FakeLink`), `cold_identity` / `--no-cold-identity`, scene `no_cold_identity`,
  `wrong_identity` now expects one identity packet only. `tests/test_bridge_probe.py` 31 passed; NEG OK on
  `ccbed7c` (31 failed); `tests/test_bridge_*.py` 95 passed, 5 skipped; ruff clean on the 4 touched files.
  Old test changed: `test_parse_options_checks_values` (dict has `probe`).
  Not verified here: that the real engine does not retry `IdentityRefused` and retries the upstream
  `UsbTransportError` raised from `transport_factory` (no upstream on this PC, D18); the factory refuses every
  later open and `run_bridge` sets `stop_event`, so a retry sends nothing more either way. Simulator scenes
  with the real engine not run (never run as a program).
- [x] S3 one DJI device, checked at every open, NEG: `Refused(BridgeError)` base of `IdentityRefused` and the new
  `DeviceRefused`; `check_one_device(pnp, bus_name, port)` (PnP list: none = no attempt, upstream retry type;
  more than one, or one whose bus name or port differs from the launcher's pick, case and spaces ignored:
  DeviceRefused); `transport_factory(up, bus_name, port, on_event, write_size, *, pnp, open_inner, clock)` runs it
  first at every call, before `open_inner`, so a refusal opens and writes nothing and counts no attempt; refusal is
  for good (`state['refused_as']`). `device_selector(up)` counts 2ca3:0020 nodes with interface 4 ff/43/01 from
  cached descriptors (`is_control_node`; unreadable counts), more than one: DeviceRefused before upstream's
  selector runs; `control_opener(up, write_size)`. Removed: `port_number`, `location_fields`, strict branch,
  `_product_of` (the only `get_string`), `_location_of`, `strict` of `run_bridge` (now `pnp=`, default
  `winpnp.dji_devices`, simulated: `[dev]`); `--bridge-probe` checks the rule too. Launcher `bridge_path`: no
  `n_dji`, passes `pnp=winpnp.dji_devices`. `tests/test_bridge_one_device.py` 17 passed; NEG OK on `ccbed7c`
  (17 failed) and on `e9b560f` (16 failed; `test_simulated_run_defaults_to_the_device_alone` passes there: guard
  without NEG); `tests/test_bridge_*.py` 111 passed, 5 skipped; ruff clean on the 5 touched files.
  Old tests changed: selector tests of `tests/test_bridge_goggles2.py` (by name/port/location, strict, parsing)
  replaced by 2 control-node tests; `tests/test_bridge_probe.py` factory calls take `pnp=` (no `strict`).
  Not verified here (no upstream, no USB on this PC): that each node of upstream's libusb0 backend list shows
  only its own interface (so one Goggles 2 gives one control node; upstream's own "exactly one MI_04" rule,
  which worked live, implies it); that upstream `ControlUsb` lets an exception from `select_control_device`
  through (the PR's selector relied on the same); the real `winpnp.dji_devices` port and bus name staying equal
  across a replug in the same port.
- [x] S5 loader, manifest, frozen message, NEG: `orchestrator/goggles_bridge.sha256` (21 files of
  `goggles_bridge/` at `f153064`, hashes of the git blobs read with `git cat-file` + hashlib from a fresh clone in
  `C:/dev/ggl-wt/untrusted/goggles-bridge-pin/`, `rev-parse HEAD` = pin, nothing in it run or imported; disk files
  equal the blobs after CRLF -> LF, 0 mismatches). `read_manifest`, `verified_sources` (every file under
  `goggles_bridge/` hashed before any import, CRLF read as LF, `__pycache__` skipped; changed, missing or extra
  file: BridgeError), `_VerifiedFinder`/`_VerifiedLoader` on `sys.meta_path` serve the checked bytes only (no
  folder on `sys.path`, no bytecode read or written, package `__path__` = []), `load_pyusb` (`usb.core`,
  `usb.util`, `usb.backend.libusb0` first; a `usb` found inside the upstream folder refuses before import),
  `load_upstream(root, *, manifest=MANIFEST)`, frozen: `FROZEN_TEXT` before anything, `upstream_root()` ignores
  `SHRAMKO_GOGGLES_BRIDGE`, `upstream_commit()` = '', `selfcheck_lines` ends with FROZEN_TEXT (no powershell).
  `tests/test_bridge_loader.py` 17 passed; NEG OK on `ccbed7c` (17 failed; most of the non-frozen ones fail at
  the new `manifest=` keyword, the frozen ones on behaviour); `tests/test_bridge_*.py` 128 passed, 5 skipped;
  ruff clean on the 2 touched .py files. Guard without NEG of its own: `test_default_manifest_is_the_pinned_commit`
  (the file is new). Not verified here: the real goggles-bridge loading through the finder (needs_upstream, CI
  only, D18; `mac_capture.helper_path` and other `__file__` uses get the real path as `__file__`); PyUSB is in the
  user site of this PC, the tests use a fake PyUSB only.
- [x] S4 launcher side (Assistant, update check, selfcheck, console close, ffmpeg), NEG: launcher
  `check_argv` accepts `BRIDGE_ONLY_FLAGS` (`--bridge-probe`, = `bridge.BRIDGE_FLAGS`) only with the flag;
  `bridge_frozen_stop()` (Fatal with `FROZEN_TEXT`) runs first in `bridge_path` and in `main` before the start
  notice and the update check; `bridge_path` never calls `close_dji_assistant` (one line if
  `dji_assistant_processes()` lists one, no sleep); `main`: update check once per start (m1),
  `selfcheck(bridge=BRIDGE_FLAG in argv)`, the bridge lines only with the flag (m2). Bridge module: `BusyClaim(Refused)`,
  `BUSY_TEXT` (D17), `is_busy_claim` (errno EBUSY, libusb -6, "busy"/"in use", through `__cause__`/`__context__`),
  `control_opener` maps a busy `ControlUsb` to BusyClaim, the factory refuses every `Refused` from the open for good
  with no attempt counted; `install_console_close` (SetConsoleCtrlHandler: close, log-off, shutdown, Ctrl+Break;
  Ctrl+C left to KeyboardInterrupt) and `run_bridge(console_close=)`: the handler sets `stop` and waits up to
  `CLOSE_WAIT_S` 3 s for the engine (no-op when simulated); `find_ffmpeg` walks the absolute PATH folders and
  winget's links, no `shutil.which` (import removed). Simulator: upstream `tests` no longer on `sys.path`; own
  `avi_header`/`avi_chunk` replace upstream's `avi_fixture`. `tests/test_bridge_launcher.py` 17 passed; NEG OK on
  `ccbed7c` (16 failed) and on `63ac2a2` (15 failed); guards without NEG (pass on `63ac2a2`):
  `test_update_check_runs_once_on_the_bridge_path`, `test_other_open_errors_stay_retryable`.
  `tests/test_bridge_*.py` 145 passed, 5 skipped; with the launcher tests (`test_launcher_131`, `test_buttons_flag`,
  `test_device_profiles`, `test_goggles_name`, `test_notices`, `test_ep_protocol`, `test_flvdemux`,
  `test_idle_dim`) 253 passed, 5 skipped; ruff clean on the 5 touched files. Old test changed:
  `test_bridge_probe.py::test_open_failing_before_the_write_does_not_count` (its fake raised 'busy', which now
  stops at once by D17; it raises a non-busy open error now). Selfcheck "same lines as the parent main": the test
  compares with the lines written out from `d6a67c0`'s `selfcheck` under the same fakes (the function differs
  from `d6a67c0` only by the bridge block, `git diff d6a67c0 ccbed7c`), Windows only (skipped elsewhere).
  Not verified here: what upstream `ControlUsb` raises on a busy claim through the real libusb0 driver (errno 16
  from PyUSB's libusb0 backend is assumed; text match as a second line); that upstream's engine ends and stops
  its ffmpeg within 3 s of `stop_event` (no upstream on this PC); the real console handler (never installed in a
  test: the tests pass a fake installer); the simulator's own AVI header against upstream's AVI reader
  (simulator never run here); that `bridge_goggles2` is importable in the frozen bundle (if not, the flag in a
  frozen build ends with an ImportError instead of FROZEN_TEXT; spec untouched by D14).
- [x] S6 user texts, docs, licence note, NEG: help (`usage`) has no "Integra", lists `--fps=60|100` and `--bridge-probe`; `READY_TEXT` "the first frame was sent to the goggles"; `Reporter.on_frame_guard` now "Stopped: a frame of N bytes was over the L-byte limit. It was not sent, and nothing more was written to the goggles." (uses `frame_bytes`); refusal, no-reply and probe lines say "Only the identity request was sent"; Assistant line "This program does not close it ... close it yourself"; licence note sentence as the lead worded it; `docs/wip/goggles2-live.md` section "Reworked branch: live check"; agent-map row. `tests/test_bridge_texts.py` 11 passed; NEG OK on `ccbed7c` (9 failed); guards without NEG: help has no banned phrase, no README or site file in the branch diff. Old test changed: `test_bridge_launcher.py::test_bridge_path_does_not_close_assistant_up_front` (new wording). No logic changed; no request for the lead from S6. Not verified: real window output (never run as a program); `--fps=75|90` still accepted by `parse_options` (FPS_CHOICES unchanged, only the help hides them).
- [x] Fix of review round 1 (findings `review-t2/t4c-r1-review.md`, `t4c-r1-adversary.md` on 296e37b). New tests in `tests/test_bridge_review_r1.py` (12) and one in `tests/test_bridge_texts.py`; NEG OK on `296e37b` (12 failed, 1 passed = the guard `test_flag_without_probe_keeps_the_goggles3_path`). Reviewer scratch test 2 passed, adversary attack tests 29 passed on the fix.
  - B1: `bridge_path` refuses `--bridge-probe` right after `dispatch` when the path is not `bridge` (Goggles 3 by name, `unknown`, refused model; also Goggles 3 + Integra, where `pick_device` returns the Goggles 3) with `probe_not_bridge_text`: no run_bridge, no Assistant close, no driver, no `remember_device`. Two Goggles 3: already a Fatal from `wait_for_device`; no device: waits on PnP only, sends nothing. `main` also refuses the probe flag before the 1.3.1 path for any other reason (not Windows, `--scan-report`, `--uninstall`). `--experimental-bridge` WITHOUT the probe on a Goggles 3 still continues into the 1.3.1 path: kept, following the plan's lead text "Goggles 3 on USB: the 1.3.1 Goggles 3 path, unchanged; the bridge sends nothing" (pinned by the guard test). Not covered: `--bridge-probe --restore-usb` runs the explicit restore command first (a user command, not a fall-through).
  - M1 / m2 (a9): `STOP_TEXT` "Stopped. Nothing more is sent to the goggles."; `test_bridge_texts.py::test_ctrl_c_stop_text_says_nothing_about_what_the_goggles_do`.
  - m1: `FPS_CHOICES = (60, 100)`; tests for 75/90 refused and 60/100 accepted. No old test used 75 or 90.
  - m2: `bridge_frozen_stop` catches any import failure of `bridge_goggles2` -> Fatal `BRIDGE_UNAVAILABLE_TEXT` ("not available in this build. Nothing was sent").
  - adversary m1 (a8): `run_probe` turns a non-Bridge open error into BridgeError "... Nothing was sent." and a read error after the write into "... Only the identity request was sent." (link closed).
  - a8 and a9 were the causes above (m1, m2); both pass now.
  - Known limit (adversary m3): `dispatch` sends any nameless non-Goggles-3 device to the bridge and relies on `classify_usb` giving `not_zv902` with no code only for the bridge layout; harmless today (stage 1 sends identity only), not pinned by a test in this round.
  - Runs: `tests/test_bridge_*.py` + `test_launcher_131`, `test_buttons_flag`, `test_device_profiles`, `test_goggles_name`, `test_idle_dim`, `test_fps_choices`: 248 passed, 5 skipped; ruff on touched files clean; G6 PASS, LINKS PASS.
- [x] Follow-up after review round 2 (SHIP at e7b74c4): `check_argv` refuses `--bridge-probe` with `--restore-usb` / `--selfcheck` (main says why); `probe_not_bridge_text` per case (Goggles 3 / unknown / other named model); probe error text names the write; `tests/test_bridge_review_r2.py` 6 passed, NEG OK on `e7b74c4`; CI step in `.github/workflows/ci.yml` fetches goggles-bridge at the pin into `$RUNNER_TEMP`, fails on a different `rev-parse HEAD`, sets `SHRAMKO_GOGGLES_BRIDGE`. Not verified (no upstream on this PC): that the five needs_upstream tests pass in CI; the job installs pyusb 1.2.1 only, no libusb backend and no other upstream dependency, so an import error of goggles_bridge there would show up on the first CI run and the step list would need that package.
- [x] Live check on one Goggles Integra (answered `E3T ZV901 ...`), 03.12: steps 1-5 clean at 4447b61 with `--capture=ddagrab`, long run 1,246.9 s with a cable pull and automatic return, oversize 0. NOT verified: Integra back on Virtual Flight after Ctrl+C, `gfxcapture` + NVENC on hybrid graphics ("no encode device"), PyUSB 1.3.1, latency, other units/firmware/PCs/GPUs, Goggles 2. See "Live check on a Goggles Integra" in `docs/wip/goggles2-live.md`.
- [x] Capture hint after the live check (03.12): `capture_ended_hint` in `bridge_goggles2.py`; when upstream's
  `Capture ended. See <encoder log>` comes and the first 64 KB of that log contain `OpenEncodeSessionEx failed` or
  `no encode device` (case-insensitive) and the capture is not `ddagrab`, `run_bridge` adds `HYBRID_GPU_TEXT`
  (start again with `--capture=ddagrab`); no fallback. `tests/test_bridge_capture_hint.py` 5 (fixture: the real
  attempt-2 encoder log, cut); NEG OK on `6ed9542`; `tests/test_bridge_*.py` 180 passed, 5 skipped; help tests
  59 passed; ruff clean. Not verified live (goggles on USB, no runs).
- [x] Review of the capture hint (03.12): reviewer and device-safety adversary in one pass, SHIP at b691f65, no blocker
  or major; minor, left as is: the marker `OpenEncodeSessionEx failed` alone also matches NVENC failures that
  `--capture=ddagrab` does not fix (a second start then ends with the plain text); the log path taken from the
  error text is not checked against the program's log folder (read-only, capped at 64 KB). Not verified live.
- [ ] Review: reviewer and device-safety adversary SHIP
- [ ] Author's live run of `intake/pr-73` read (lead)
- [ ] S8 merge commit (lead)

### Rework r2 (lead 22, brief `review-22/brief22-b1-pr73-rework.md`), branch `intake/pr-73-r2` from `7400ed3`

- [x] B1 merge of `origin/main` `82e70b0` into `7400ed3`: no conflicted file (21 files from main: issue templates,
  i18n READMEs, macos-native bench, `mac/debug_usb.py` + tests, `test_resume_after_pause`, `test_validate_stream`;
  none of them touches the bridge path or the launcher). Author's commits keep their hashes (merge, no rebase).
- [x] R1 busy claim by code: `is_busy_claim` checks errno EBUSY, `winerror` 170 (ERROR_BUSY), PyUSB
  `backend_error_code` -6 (libusb1) or -16 (libusb0 -EBUSY), then libusb0's English claim prefix
  `could not claim interface` together with FormatMessage(170) in this Windows' language (`windows_message`;
  libusb0's bytes decoded from the ANSI code page, `ansi_encoding`); English words last. A claim that failed for
  another reason (device not connected) still waits. `tests/test_bridge_busy_claim.py` 14 passed; NEG on
  `7400ed3`: 9 failed (fr/de/ru texts direct and as a cause, libusb0 code, winerror 170, control_opener -> BusyClaim),
  5 guards passed (libusb1 code, errno, three "not busy" texts). Not verified: the libusb0 return code of a busy
  claim (its source maps unknown Windows errors to EIO, from memory, not read here); live on a non-English Windows.
- [x] R2 capture restarts on a still desktop. Cause (read in goggles-bridge f153064 `engine.py`, clone
  `U:/Temp/goggles-video/untrusted/goggles-bridge`, data only): with NVENC upstream defaults to `gfxcapture`, whose
  pacing filter (`select` + `setpts=N/(fps*TB)`) emits nothing on a still screen; after `SILENT_SECONDS = 5` the
  engine stops and starts ffmpeg and emits `capture_restart`; the next frame emits `streaming`, which our Reporter
  printed as "The picture is back." (11 times in 60 s in Canaill51's step 4). The lead's guess is confirmed by the
  upstream comment "FFmpeg 9.0 sends no pictures on a still screen". Fix (bridge path only, `bridge_goggles2.py`):
  `make_settings` asks for `DEFAULT_CAPTURE = 'ddagrab'` unless `--capture` is given (live evidence: Canaill51
  3,122 frames / 60 s, no restart; our Integra laptop 1,246.9 s); explicit `--capture=gfxcapture` still restarts
  (upstream engine, not changed), `on_capture_restart` counts it, says `STILL_SCREEN_TEXT` once and the next
  `streaming` stays silent. `test_bridge_capture_hint` default-capture test now passes `--capture=gfxcapture`.
  Launcher and Goggles 3 files untouched (`git diff 7400ed3 -- shramko_goggles_link.py` empty).
- [x] Minors: `SECONDS_STOP_TEXT` after a run ended by `--bridge-seconds` (not after a window close or a refusal);
  `on_session_ended` adds frames and bytes of every session. Not fixed (not cheap or not ours): fps below target
  with ddagrab (encoder side); defaults 100 fps / 32 Mbps above the test cap; start banner "Works with DJI Goggles 3"
  in bridge mode; libusb0 texts shown as raw bytes in the "USB link ended" line; simulator RIFF size 0;
  `test_watchdog_cgroup` picked by `-k bridge` on his PC.
  `tests/test_bridge_still_screen.py` 6 + capture hint 5: 11 passed; NEG on `7400ed3`: 4 failed (default ddagrab,
  no "picture is back" on restarts, Stopped line, summary sum), 2 guards + 5 hint tests passed.
  `tests/test_bridge_*.py`: 200 passed, 5 skipped; ruff clean. Not verified live: ddagrab as the default on
  Goggles 2 (itamarbeer ran gfxcapture), AMD/Intel, the still-screen text on goggles.

### B3 installer (lead 22, brief `review-22/brief22-b3-installer-bridge.md`), from `3a8d9e3`

Owner's decision 2026-12-04: the path ships in 1.5.0 usable from the installer; it replaces D7 (the frozen build
refused the flag) and the S5/S4 frozen text above (`FROZEN_TEXT`, `bridge_frozen_stop` are gone).

- [x] 1 bundle: `bridge_goggles2.bundle_datas(root, manifest)` = `verified_sources` (the loader's check) + the
  manifest's files and the manifest, under `goggles-bridge/`; the spec block `# --- goggles-bridge (begin) ---`
  takes `SHRAMKO_GOGGLES_BRIDGE` or `_upstream/goggles-bridge` and stops the build (`build stopped: ...`) on
  a changed, missing or extra file or a missing fetch. `upstream_imports` (ast of the checked bytes) -> hidden
  imports, those the build Python cannot find left out (macOS frameworks, `webview`). Licence: the existing
  `goggles-bridge-LICENSE.GPLv3.txt` and `goggles-bridge-SOURCE.txt` (now: installer carries the files unmodified,
  stays GPL-3.0, reviewed S6 sentence kept verbatim); row text in `THIRD_PARTY.md` (both copies) and `NOTICE.txt`.
- [x] 2 frozen loader: `upstream_root()` = `_MEIPASS/goggles-bridge`, `manifest_path()` = the bundled manifest,
  same `verified_sources` before PyUSB and before import; texts say `BUNDLE_HINT`, never powershell. Source: same.
- [x] 3 spec: `bridge_goggles2` in `hiddenimports` (the spec test failed on `3a8d9e3` for exactly this).
- [x] 4 `bridge_import_stop` keeps only the "module cannot be imported" refusal; notice and consent unchanged.
  `find_ffmpeg` frozen: `_paths.bundled_exe('ffmpeg.exe')` first; `run_bridge` frozen prefers it over the caller's.
- [x] 5 no flag, no import: `test_a_run_without_the_flag_imports_no_bridge_code[False|True]` (guard: passes on
  `3a8d9e3` too, the old code already met it). Launcher lines changed, none reachable without the flag:
  `selfcheck` block `if bridge:` (bundle line; `bridge` = flag in argv); `bridge_frozen_stop` -> `bridge_import_stop`
  (called only from `bridge_path` and from `main` under `if bridge_run:`, both need the flag).
- [x] 6 `bundle_line()`: frozen `PASS  goggles-bridge in this build: N files match the manifest of f153064` or one
  `FAIL` line (selfcheck returns 1); printed once by the launcher's `--selfcheck --experimental-bridge`.
  Tests: `tests/test_bridge_bundle.py` (new), frozen tests rewritten in `test_bridge_loader.py` and
  `test_bridge_launcher.py`. Bridge + spec tests 218 passed, 5 skipped; NEG on `3a8d9e3` (3 source files swapped):
  20 failed, 32 passed; ruff clean. Not verified: a real PyInstaller build and the built file (lead's), the real
  goggles-bridge files through the frozen finder (D18), live on goggles.

Order of stages: S1, S2, S3, S5, S4, S6 (one file, no parallel edits of `orchestrator/bridge_goggles2.py`).

## Requests to other stages or to the lead

- S1 to S2: `GuardedTransport` now starts in stage 1, so until S2 lands the engine's first heartbeat is refused
  (`ForbiddenPacket`) and the bridge path cannot stream; this is intended. S2's probe writes
  `build_packet('identity', seq)` through the stage-1 transport and calls `open_stage2()` only after
  `match_identity`; `transport_factory` must return the transport in stage 2. `scripts/simulate_goggles2.py:211`
  builds `GuardedTransport(goggles.open())` (stage 1): S2 must route it through the probe; its
  `only_allowed()` (line 83) still uses `ALLOWED` (kept, cmd -> name). A hook for S7 (N1): add `'heartbeat'`
  to `STAGE_TEMPLATES[1]` only inside the probe, never in the table for the engine.
- S1 to S6: `Reporter.on_frame_guard` (bridge_goggles2.py) still says "a write ... was not sent" and reads
  `dropped`; the guard now stops the stream at the first oversize frame (event fields `wire_bytes`,
  `frame_bytes`, `limit`, `dropped=1`). Reword the window line; `OVERSIZE_STOP` and `OVERSIZE_WINDOW_S` are gone.

- S2 to S4 (launcher): `shramko_goggles_link.check_argv` must accept `bridge.BRIDGE_FLAGS` (`--bridge-probe`)
  only with `--experimental-bridge` (FLAGS / BRIDGE_PREFIXES 157-167); until then the launcher refuses it as
  an unknown argument. `bridge_path` returns after `run_bridge` with the probe dict as summary (no change needed).
- S2 to S3: `transport_factory` now takes `open_inner=` (default `control_opener(up, bus_name, port, strict)`,
  which keeps the selector); the per-open device check goes into `control_opener` or before `open_inner` in
  `factory`, before the probe write, so a refused device counts no attempt.
- S2 to S6: window texts of the probe: `refused_text`, `no_reply_text`, the two `Identity probe:` lines of
  `run_probe`; the failed-probe retry message reaches `Reporter.on_waiting` as kind 'other' ("The USB link
  ended (no valid identity reply ...)"): reword if wanted.

- S3 to S6: window texts `two_devices_text` and the "Another DJI device is on USB now" line of
  `check_one_device`; `docs/agent-map.md` row may name "one DJI device, checked at every open (pnp + backend)".
- S3 to S4: `bridge_path` selector lines done (`pnp=winpnp.dji_devices`, `n_dji` gone); the rest is S4's.

- S5 to S4: in a frozen build `bridge_path` still prints the notice and waits for a device (PnP only) before
  `run_bridge` -> `load_upstream` refuses with `bridge.FROZEN_TEXT`; S4 can check `bridge._paths.frozen()` first
  in `bridge_path` and say `FROZEN_TEXT` at once. The launcher's `selfcheck` gets the frozen line from
  `selfcheck_lines`.
- S5 to the lead: `scripts/simulate_goggles2.py:158` still puts `upstream_root()/tests` on `sys.path` (not an S5
  file); `load_upstream` now needs PyUSB importable (D13), CI's needs_upstream job must have it.
  `C:/dev/ggl-wt/untrusted/goggles-bridge-pin/` (the pinned clone, data only) can be deleted or kept for review.

- S4 to S6: texts `BUSY_TEXT` and the "DJI Assistant 2 is open; it may hold the goggles..." line of `bridge_path`;
  `usage` does not list `--bridge-probe` yet (S6 owns `usage`).
- S4 to the lead: the simulator still runs the real goggles-bridge engine (by design), but no longer needs the
  upstream `tests` folder; the frozen-bundle import of `bridge_goggles2` should be checked with `--selfcheck`
  of the built file once.

## Cost notes

- S0 (lead): one merge without conflicts and one pytest run.
- S1: most turns went to finding the exact flags byte and the video last-flag without upstream on the PC (adversary
  table row 1a, n3 evidence hex, the simulator); a plan row listing the full template bytes would have saved ~4 turns.
- S2: few turns; the most went to the NEG first showing a collection error (module constant in a test default arg); writing tests with literals from the start, as the S1 note says, would have saved one round.
- S3: few turns; the most went to deciding how to count the backend list without upstream on the PC (per-node
  vs per-device entries); a plan line saying what one Goggles 2 looks like in upstream's backend list would have
  settled it at once.
- B3: ~25 turns; the most went to reading the launcher/test fixtures to rewrite the D7 frozen tests and to the reviewed licence sentence test; a brief line naming the tests that pin D7 texts and the S6 licence sentence would have saved two rounds.
- S5: few turns; the most went to the PyUSB question (not in requirements, but present in the user site, so a 'missing' test first passed); a plan line on where PyUSB comes from in source runs and CRLF in a Windows checkout would have saved two rounds.
- S4: few turns; the most went to reading the launcher and bridge slices and to writing fakes for main/selfcheck; a plan line with the upstream busy-claim exception type (errno, class) would have removed the only guess.
- S6 cost notes: Python via bash heredoc ate backslashes (one wasted turn); use Edit or Write for any text with a backslash.
- Fix r1: few turns; the most went to running the reviewers' out-of-tree tests (pytest rootdir at C:/ hit a PermissionError, needs `--rootdir`); findings with file:line and ready fakes made the rest direct.
- Follow-up r2: few turns; the most went to the heredoc eating a backslash in a Python patch again (use Edit); a grep of the review file for all three items first would have saved one read.
- Rework r2 (lead 22): ~25 turns; the most went to R2's cause, which lives in goggles-bridge's engine (not on this PC: cloned the pin as data) and to a NEG that first failed only on missing names (patches need `raising=False`); a brief naming upstream `engine.py` SILENT_SECONDS/`capture_restart` would have saved 3 turns. Report `C:/dev/ggl-wt/review-22/b1-pr73-rework.md`.
- Capture hint: few turns; the most went to finding where 'Problem: Capture ended' is built (launcher, then the upstream RuntimeError in the pinned clone); a brief naming the raising line (upstream engine.py read_encoder) would have saved one round.
