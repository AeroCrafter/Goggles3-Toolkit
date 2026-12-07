# Train 1 fix stage (t1-a side): D3, D4, D5, D9, D7, D8 from `train-1-g8.md`

Branch `train-1`, base `9c7882b`. Evidence: `U:/Temp/goggles-video/train-1/fix/`.

## Status

- [x] D3 (b7a1c18, b25f7fd) Cause: `selinux_permissive` returned at once when `getenforce` already said
  Permissive, so no address was recorded and `restore_enforcing` had nothing owed; second cause seen
  live: this Goggles 3 has no `NN.NN.NNNN` version property (`ro.dji.build.version` = 10.00.62.24,
  `05-getprop-version.txt`), so the table never applies and the search looked only for enforcing=1.
  Fix: `_adopt_permissive` (rule 4 address, search in the permissive shape, 4-byte pre-read must be
  0x01000000) makes the restore owed; else `unrestorable` -> RECOVERY via `warn` to the console
  (launcher stop hook now passes `warn=say`). Tests `tests/test_stock_restore.py` (NEG OK vs 9c7882b
  and vs b7a1c18). Live: run Q 15:56 (old loop detection) printed RECOVERY and stayed permissive (the
  honest path, `03-runQ.console.txt`); run Q2 15:58 from Permissive ended `Enforcing`, `/vendor` ro,
  stock dji_glasses (`06-`, `07-after-runQ2.txt`); `--uninstall` 15:59 from Enforcing wrote permissive
  once and set it back (`08-`, `09-after-uninstall.txt`).
- [x] D4 (b7a1c18, b25f7fd) Cause: the inject loop and its dji_glasses with our deleted loader mapped
  stayed running (`01-state-before.txt`), so `remount,ro` failed. Fix `restore_stock_ui`: kill -9 the
  loop (found with a shell `case`: toybox grep finds nothing in /proc cmdline, live), TERM then KILL the
  dji_glasses with our maps, `start dji_glasses` (the init service, `02-service.txt`), wait for a
  dji_glasses without our maps; in stop_receiver (quit), in uninstall before remount rw, and in deploy
  when an earlier receiver runs (run Q showed deploy's ro failing for the same reason). Live: Q2 from
  the G8-like state (loop + injected + a stock one) -> deploy ro confirmed, quit -> `ro`, one stock
  dji_glasses ppid 1 with 0 natartos maps; uninstall -> `ro`.
- [x] D5 (b7a1c18) Cause: the pid file was kept while its loop lived (always, see D4). Fix: removed by
  `restore_stock_ui` after the loop is killed; uninstall's `ls` read-back includes it. Live: absent
  after Q2 and after --uninstall (`07-`, `09-`).
- [x] D9 Checked every place: PnP `dji_devices`/`pick_device` group by parent instance id and choose by
  bus name / layout (ok, `serial` key now marked messages-only); WinUSB path is looked up by the chosen
  MI_04 child's instance id (ok); `other_dji` by instance id of the picked group (ok). Two faults:
  (1) libusb0 nodes were matched by USB serial (`_libusb0_links`): with the shared serial the Goggles 3
  either got no link (it has the generated id, serial '' -> strict skips all -> driver setup offered)
  or the Integra got the full Goggles 3 handshake (Goggles 3 has the serial id -> both match). Fix:
  match by USB product string = PnP bus name. Scenes `same_serial_integra_first` and
  `same_serial_g3_first` in `scripts/simulate_waiting.py`: old code FAIL both (Integra got
  00/01 x10, 00/32 x20, 00/4f x240, 00/51 x10; `11-sim-same-serial-oldcode.txt`), new PASS both,
  full simulation rc 0 (`10-`, `12-sim-all.txt`). (2) adb `-s <serial>` cannot reach one of two
  devices sharing a serial: `find_goggles` asks each `transport_id` and pins `-t` for every later
  command (`tests/test_same_serial.py`, both orders, NEG OK vs f432f3d). Live (read-only, 16:0x):
  `--selfcheck` now shows the swapped ids (Goggles 3 = `...\987654321ABCDEF`, Integra =
  `5&1F10FE4B&0&1`) and picks the Goggles 3 (`13-selfcheck.txt`); `--scan-report` through the pinned
  adb, nothing written (`14-scan-report.txt`). Real bus names differ after the dash
  (`Goggles3-753XN9N702FSPF`, `e3t-5VPDKCA00399NQ`); only the USB serial is shared. NOT verified
  live: the libusb0/WinUSB DUML path with both devices in stock mode (needs the owner's power-cycle).
- [ ] D7 search for a real temperature/battery source: NOT DONE, blocked by D10 (no ADB mode
  reachable this stage, see Findings 16:08). Ruled out so far only by G8 (`05-thermal-ls.txt`):
  /sys/class/thermal, /sys/devices/virtual/thermal, /sys/class/power_supply empty. Not yet searched:
  hwmon, platform/i2c nodes, /proc, debugfs, getprop, logcat, DUML telemetry. Ready-made read-only
  probe: `U:/Temp/goggles-video/train-1/fix/d7/probe.sh` (push not needed: `adb shell sh -s < probe.sh`
  or paste). Needs D10 fixed, or a run with the Integra unplugged / powered off.
- [x] D7 fallback (no source -> say so, promise nothing): banner now "No heat or battery pause: the
  goggles do not report their temperature or battery level on this firmware. Take breaks and stop if
  they feel hot." once, without the doubled "temperature not readable (temperature not readable ...)"
  of G8 runB; `parse_health` why reworded. Test `test_goggles3_firmware_says_once_no_heat_and_no_battery_pause`
  (G8-shaped empty sysfs output, NEG OK vs 9063d59), tests 145 passed, ruff clean on touched files.
  Texts that promised a heat pause, all corrected: `orchestrator/notices.py` FIRST_RUN risks,
  `docs/FAQ.md` "Can the goggles overheat?", `docs/warnings.md` Heat + Battery, site branch
  `t1-c-texts` `web/src/i18n/{en,pl,ru,uk}.ts` risk "Heat" (commit e31cc77 in shramko-drony-bydgoszcz).
  Checked, no promise: README.md (heat/battery as risk only), SECURITY.md (no mention), help text.
  Kept: `health.PAUSE_TEXT` (shown only when a pause really happens). Not verified live: the new
  banner on the goggles (no ADB mode this stage, D10).
- [x] D8 `t1-b-stream.md` G8 item 5 replaced by two runs (5a forced limit -> pause, 5b no variable ->
  no pause), resume after 60 s left to the unit test; precondition health != unknown, which this
  Goggles 3 firmware never meets, so on it the item is the "unknown once, never paused" check.

### Stream side (t1-b): D1, D2, -1001

- [ ] D1 code done, live confirm pending. Cause (reproduced without goggles, `fix/d1/a-nodrain.txt`):
  1.3.0 changed `-r 100 -fps_mode cfr` to `-fps_mode passthrough`; with ddagrab's microsecond
  timestamps frames collide in the encoder's 1/100 time base and ffmpeg prints "non monotonically
  increasing dts" ~2.3 KB/s (`b-passthrough.stderr.txt`); the session never read stderr, the 4 KB
  Windows pipe filled (4069 bytes read after kill) and ffmpeg blocked: AUs 394 in 5 s, then 0 for
  40 s, process alive, GPU 76 C 210 MHz. `-fps_mode vfr`: 0 stderr bytes, 88-101 AU/s for 20 s
  (`b-vfr.txt`, GPU 77 C). Fix: vfr; `StderrTail` thread drains stderr (last 40 lines for messages);
  watchdog `STALL_S` 5 s without an AU while not paused -> log "encoder stalled: no picture from
  ffmpeg ... restarting the pipeline" -> restart. Also: reader_loop marked every ended session
  `lost`, so any `restart` (pile-up, no keyframe, stall) became GogglesLost + full redeploy (likely
  D6's cause, not mine: lead to check). Tests `tests/test_sender_stall.py` (fake ffmpeg + fake
  receiver, NEG OK vs 0e0ff5b, all 3 fail), tests 148 passed.
- [ ] D2 code done, live confirm pending. Hypothesis proven locally (`fix/d2/a-off.txt`): display
  off by SC_MONITORPOWER (what the power-plan timeout does) -> the product's ddagrab probe fails at
  4 s and 8 s with the G8 run A error "Failed to configure output pad ... Operation not permitted";
  one mouse move -> probe ok. Fix: `KeepAwake` (SetThreadExecutionState CONTINUOUS|SYSTEM|DISPLAY
  for the whole stream, released in `finally`; macOS `caffeinate -d -i -w pid`; Linux nothing);
  `fallback_note` logs why ("Using gdigrab instead of ddagrab: ddagrab failed (...). The screen was
  probably off or locked ... Trying ddagrab again every 60 s."); `BetterCapture` thread re-probes
  ddagrab every `REPROBE_S` 60 s while on the fallback and the session restarts on it
  ("ddagrab works again; switching back to it."). Tests `tests/test_capture_fallback.py` (NEG OK vs
  20ab507, 3 fail), tests 151 passed, G2 7 PASS 0 FAIL.
- [x] -1001 at start: the sender does not flood, no change. The product's `session()` with real
  ddagrab + h264_nvenc against a local receiver, every video message timed
  (`fix/d1001/burst-vfr.txt`, GPU 77 C): first second 70 sends, every second max 5-7 sends in any
  50 ms (= 100-140 fps peak), min gap 6.0-9.7 ms, 0 gaps under 3 ms. The goggles log the 6-7 errors
  inside ~51 ms about 4 s after the first frame (recon L4a `goggles-eyepiece.log` 654578-654629,
  1.2.0-era cfr too) and never again; runA at 30 fps had 0. So it is the goggles' display queue at
  ~100 fps start, not a PC burst. Not verified: PC send times and goggles error times in one live run.
- Also measured (`fix/d1/c-*.txt`, 20 s each): vfr and passthrough with a 1 us encoder time base give
  the same 1821 AUs (91 fps, desktop-limited), so vfr loses no picture; cfr reaches 100 only by
  duplicating.
- LIVE BLOCKED (16:24, `fix/live/runF.console.txt`): only the Goggles 3 on USB (Integra absent per
  `--selfcheck`, `fix/d1/selfcheck.txt`), in stock mode; a normal run set up WinUSB on its MI_04 and
  then refused it as "unknown device" (D10: the stock layout verdict), rc 1, nothing sent. Undone
  with `--restore-usb --goggles Goggles3-753XN9N702FSPF` (rc 0, MI_04 back on libusb0_device,
  `fix/live/selfcheck-after.txt`). D1/D2 live confirmation needs D10 fixed or the goggles in ADB mode.
- Lead: the `lost` fix in D1 (reader_loop) probably is D6's cause; D6 was not re-tested.

### Stream side (t1-b): D6, D10 (idle dim)

- [ ] D6 code + test done, live confirm pending. Cause (G8 `runB.runlog.txt` 80-100): before the dim
  the log shows `send 0.0 fps` with `shown` frozen at 2519 for minutes while `paused False`, i.e.
  ffmpeg was already blocked on its full stderr pipe (D1). On resume the sender waited for an IDR that
  could never come -> `no keyframe after drop` -> restart -> reader_loop marked the restart `lost`
  -> GogglesLost -> full redeploy. Both halves were fixed by D1 (20ab507: stderr drained, restart not
  lost). New test `tests/test_resume_after_pause.py` (fake ffmpeg mode `gop`: IDR every 1 s, P between,
  noisy stderr; idle and health pause 1.5-3.5 s): first video after the pause is a keyframe within
  1.2 s, P slices flow on, session lasts until the receiver closes, no restart. NEG OK vs 0e0ff5b
  (`fix/d6-neg.txt`, both fail). The resume needs no encoder request: the next periodic IDR
  (`--keyframe-seconds 1`) comes within 1 s.
- [ ] D10 code + tests done, live confirm pending. Idle dim now = the picture has not changed for
  `--idle-minutes` (0 = off), not input/head. Measured (`fix/d10/a-framesizes-nvenc.txt`): encoded
  P-frame sizes after filler removal do NOT separate static from a moving pointer (static median
  4.2 KB, max 24 KB; mouse 4.8 KB). Keyframe thumbnails do (`fix/d10/b-idr-thumbs.txt`, 64x36 gray):
  static max cell diff 2-3, moving pointer 17-26, test pattern 78-105 -> change level 10. A
  long-running decoder held 2 keyframes back in every variant (`fix/d10/c-decoder-lag.txt`), so
  `KeyframeThumbs` runs one short ffmpeg per keyframe (1 a second, the newest replaces a waiting one;
  3 failures in a row -> one log line, never dims). `IdleWatch` compares against an anchor thumbnail
  (slow fades add up), fails open without fresh thumbnails, no --headtrack or input API needed (macOS
  too). Launcher passes `--idle-minutes=<m>` (listed in `--help`). Tests `tests/test_idle_dim.py`
  (synthetic timelines + real ffmpeg static colour vs testsrc2 through KeyframeThumbs); NEG vs 86fc610
  is only an import error (API changed), so it proves the new path exists, not the old behaviour.
  155 passed, G2 7 PASS, G3 rc 0, ruff clean on touched files.
- LIVE on goggles BLOCKED (17:xx, `fix/live-selfcheck-1.txt`): both devices on USB in stock mode, both
  `-> not Goggles 3` (the layout-verdict defect in Findings); a normal run would pick the Integra and
  set up WinUSB on it, so no run was started. Needs the t1-a verdict fix (trust `Goggles3-` bus name)
  or the goggles in ADB mode / the Integra unplugged.
- PC-side run instead (`fix/d10/d-pc-live.txt`, script `fix/d10/pc_live.py`: the product's `run()`,
  real ddagrab + h264_nvenc 100 fps, local receiver, `--idle-minutes 0.25`, GPU 80 C after): ONE
  receiver connection for 273 s (no restart, no redeploy, no `no keyframe after drop`) across 5 mouse
  cycles and one real dim -> resume; 40 s of pointer motion never dimmed. BUT the "static" desktop
  dimmed only once in ~230 s: something on the owner's screen changes a thumbnail cell by >= 10 more
  often than every 15 s (not identified: terminal output, Obsidian, clock all possible). The one real
  resume came 2.38 s after the mouse started (change seen at the next keyframe + one-shot decode +
  the next keyframe), not ~1 s.
- LEFT for the next worker (D6 + D10 stay open):
  1. Log per keyframe the number of changed cells and the max diff on the real desktop for 2-3 min
     (extend `fix/d10/thumb_probe.py`), then choose the rule: e.g. dim when fewer than k cells changed
     (a spinner or clock is still a static panel for the OLED) but resume on any change >= level
     relative to the thumbnail taken at the dim (so the pointer still wakes it). Update
     `IdleWatch.thumb` + tests (`tests/test_idle_dim.py` add: small animated corner still dims).
  2. Faster resume: on resume send the keyframe that showed the change if it is the newest queued AU
     (keep the last IDR seen while paused in session(); FreshQueue drops P until it), aiming <= 1.2 s.
  3. Live on goggles: 5 dim/resume cycles + 40 s motion with `--idle-minutes=0.25` once the device
     pick is fixed.

### Fix-round review problems (t1-a)

- [x] R1 SELinux bytes read permissive while getenforce said Enforcing: the code recorded a restore
  owed at an address shown to be wrong, and deploy's SystemExit path then wrote 0x01 there. Now a
  refusal (`_refuse`, nothing recorded, zero writes on every path). Tests
  `test_permissive_bytes_but_kernel_enforcing_is_refused`, `test_deploy_permissive_bytes_kernel_enforcing_never_writes`
  (NEG OK vs 0eeb042: old code wrote `devmem 0x17B6649 8 0x01`).
- [x] R2 device pick (Findings "D10 device safety"): stock Goggles 3 layout = Integra's -> both
  `not_zv902`, Integra picked, WinUSB bound on its MI_04 before the verdict. Fix: (b) `classify_usb`
  trusts a `Goggles3` bus name over the RNDIS/storage layout (adb still behind model_gate getprop);
  (a) `Goggles.open` raises `NotGoggles3` for a `not_zv902` pick before any open (launcher -> Fatal
  "nothing sent, driver not changed"), `NoDriver.verdict` carries the pick's verdict and the launcher
  calls `setup_winusb` only for `zv902`/`unknown`; the service-mode ADB bind is behind `_bind_allowed`.
  (c) scenes `both_stock_integra_first` / `both_stock_g3_first` (real bus names, MI_04 without
  driver): old code FAIL both (Integra first: setup on the Integra's MI_04 `8&INT&0&0004`, then
  refused; G3 first: setup on the G3, then refused as "unknown device"), new PASS both, Integra gets
  nothing, setup only on the G3 MI_04; full simulation rc 0. Unit tests in `tests/test_device_profiles.py`
  (NEG OK vs df064b5, 3 fail). 159 passed. NOT verified live (no live runs in this stage): both
  devices in stock mode on the owner's USB.

## Findings

- D10 (NEW, device safety, 16:08, `d7/runT.*`): with BOTH devices in stock mode the normal run chose
  the Integra. Cause (code read): this Goggles 3 in stock mode shows MI_00 RNDIS + MI_02 storage + bulk
  MI_03..07 (selfcheck 16:07 `-> not Goggles 3`), the same layout as the Integra; `classify_usb` gives
  any RNDIS/storage layout `not_zv902` even when the bus name says Goggles3, so both are `not_zv902`
  and `pick_device` takes the first (e3t). Effect: the PC-side WinUSB setup ran on the Integra's
  MI_04 (`USB\VID_2CA3&PID_0020&MI_04\6&76028E&0&0004`, parent `5&1f10fe4b&0&1` = e3t), then the run
  refused the device ("nothing is sent to it"), rc 1. No packet to the Integra seen in the log.
  Undone at 16:1x with `--restore-usb --goggles e3t-5VPDKCA00399NQ` (rc 0, both MI_04 back on
  libusb0_device, `d7/runR.console.txt`). The device-profile comment "Goggles 3 shows bulk MI_03..07
  in stock mode" is wrong for this firmware. Also: driver setup runs before the device verdict; it
  should run only after a Goggles 3 is chosen. Not fixed here (outside D7/D8); `--goggles Goggles3-...`
  would still be refused because the verdict comes from the layout.

- 15:50 read-only (`01-state-before.txt`, `02-service.txt`): after G8's --uninstall, `dji_glasses`
  pid 27002 has ppid 26511 = `sh /vendor/natartos/inject.sh` (the respawn loop, also the pid in
  `natartos_inject.pid`), maps `/vendor/natartos/natartos_loader.so (deleted)` and the mods, and has
  `LD_PRELOAD=/vendor/natartos/...`. `init.svc.dji_glasses` = `stopped`. Stock service
  (`/system/etc/init/dji_glasses.rc`): `service dji_glasses /system/bin/dji_glasses -g -f`, `disabled`,
  `user root`, started by `on property:dji.glasses_service=1`. inject.sh did `stop dji_glasses` and runs
  the same binary with the same arguments as root in its loop. So D4 and D5 have one cause: uninstall
  never ends the loop (the pid file is kept "while its loop lives") and the loader stays mapped.

## Open notes for the lead

- `notices.UNINSTALL_DONE` (t1-c text) still says SELinux permissive lasts until power-off; after D3 it
  is set back (or RECOVERY is printed). Needs a t1-c text change.
- `KNOWN_BUILDS` key `01.00.1400` never matches this goggles' properties; the product always uses the
  structural search here (one match at 0x17B6648 every time). Recorded, not changed.
- Live D4 for `--uninstall` started *while* a loop runs was not run (would need a killed run); the same
  `restore_stock_ui` ran live from that state in Q2's deploy and quit.

## Cost notes

- Fix stage (~45 replies): most turns went to two live surprises (toybox grep blind to /proc cmdline,
  no firmware property so the table never applies) and to heredoc-eaten backslashes in splice scripts.
  Cheaper: a read-only `scripts/goggles_probe.sh` that prints the process/service/SELinux picture in
  one call, and Edit-only changes (no python heredoc splices) on this laptop.
- D7/D8 stage (~35 replies): most turns went to the live run that picked the Integra (D10) and to
  undoing its driver change; the text sweep was cheap with one grep. Cheaper: run `--selfcheck` with
  both devices and check the verdict of each before any normal run; a lane note that the Goggles 3
  stock layout equals the Integra's.
- t1-b D1/D2 stage (~35 replies): D1 was cheap once reproduced without goggles (a 40-line script
  running the product's own command); most turns went to restructuring `_run` for the re-probe and
  to the live attempt that D10 blocked. Cheaper: run `--selfcheck` first and stop if the verdict is
  not "Goggles 3"; a committed `scripts/pipeline_probe.py` (product command, stderr size, AU rate,
  GPU temp) would replace three scratch scripts.
- t1-b D6/D10 stage (~40 replies): most turns went to choosing the "picture changed" signal (frame
  sizes failed, a persistent decoder lagged 2 keyframes, one-shot decode works) and to a PC-side live
  script, while the goggles were unreachable (both devices stock, verdict defect). Cheaper: fix the
  device verdict before handing out live stages; a committed `scripts/pipeline_probe.py` with a
  thumbnail-diff mode; measure the owner's real desktop before picking a threshold.
- Fix-round review (~9 replies): most went to reading the 2.6k-line diff (deploy_goggles3 and
  eyepiece_pc alone are 1.4k); neg controls of the stream tests vs 9c7882b only hit import errors.
  Cheaper: a per-defect file list in the status file and tests that keep the old API importable.
- Review-problems stage R1/R2 (~20 replies): most turns went to reading the simulation harness
  (Scene/per_node/fake_setup wiring) to build the both-stock scenes. Cheaper: a short docstring map at
  the top of `scripts/simulate_waiting.py` on how to add a WinUSB per-node scene.
- G8 run 2 (2026-12-01, ~14 replies): blocked in 2 min by the UAC prompt of the WinUSB setup (the fix
  stage had restored libusb0, whose DLLs are missing) and the Integra was not on USB. Cheaper: the lead
  checks `--selfcheck` (driver line + device count) and has the owner click UAC once before a live stage.

## Merge + small fixes round (2026-12-01)

- [x] Merge origin/main `1850ab8` (community work) into train-1, `--no-ff`: no textual conflicts;
      CONTRIBUTORS.md had the Co-authored-by sentence twice, now equal to main; community files equal to main.
- [x] D11: UAC prompt declined vs no answer vs unfinished vs failed (`winpnp.elevation_failure`,
      `elevation_message`), one wait line "click Yes ... waits about 2 minutes"; `tests/test_elevation_result.py`.
- [x] `eyepiece_fb.log` in `OUR_TMP_FILES` (`--uninstall` removes it); test checks the files `scripts/roundtrip_frame.py` writes.
- [x] `UNINSTALL_DONE` text vs SELinux behaviour (enforcing restored or recovery printed); same statement
      fixed in FAQ, SECURITY, warnings, README, AGENT_SETUP, STATUS; test in `tests/test_notices.py`.
- [x] Gates G1-G7 on `c92bb27` (7 run, 0 failed; G7 PASS), bundle compare with `909acfa`: see train-1-gates.md.
- Merge + fixes round (~30 replies): most turns went to the build inputs (ffmpeg extracted again from the last
  exe) and a gates run lost in a backgrounded subshell. Cheaper: a committed `scripts/bundle_diff.py` and a
  durable ffmpeg path in ENV.md; run gates in the foreground.
- Gates re-run (2026-12-01): most turns went to finding the Store Python 3.11 and the ffmpeg copy; cheaper: ENV.md naming both paths for G7.
