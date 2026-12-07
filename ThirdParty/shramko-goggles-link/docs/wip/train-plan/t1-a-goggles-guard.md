# T1-A goggles-guard: nothing reaches the wrong goggles, everything can be undone

Branch `t1-a-goggles-guard` from the T1 contract commit. Read `00-common.md` first (file ownership,
contracts 1-3 and 5, device-safety rules). Requirements: R16, R18, R20 (refusal part), R30 (community guards).

## Entry points (f27650e)

| What | Where |
|---|---|
| Service mode loop, "Trying anyway" on non-Goggles-3 | `shramko_goggles_link.py` `reach_service_mode` (lines 529-541) |
| Launcher main, deploy call, stream args, no stop at exit | `shramko_goggles_link.py` `main` (568-644), `run` (683) |
| USB open picks the first `2ca3:0020` | `orchestrator/goggles_usb.py` `Goggles.open` (301; PID at 310, 350), `detect` (417) |
| Enable and the 16-candidate scan | `goggles_usb.py` `enable` (439), `_run_enable` (456); `orchestrator/duml.py` `candidates` (104), `MODELS` (161) |
| Goggles list, bus name | `orchestrator/winpnp.py` `list_goggles` (222), `_bus_name` (121), `goggles_name` (256), `mode` (320) |
| WinUSB bind by English entry name (fails on German Windows, issue #7) | `winpnp.py` `bind_winusb` (403; name match near 460) |
| Hard kill of DJI Assistant | `winpnp.py` `close_dji_assistant` (588) |
| SELinux write | `orchestrator/deploy_goggles3.py` `SELINUX_ADDRS` (33), `find_selinux_state` (136), `selinux_permissive` (184) |
| remount, push, chmod 777, inject, bridge start | `deploy_goggles3.py` `deploy` (221-260) |
| Manifest without `inject.sh`, never checked | `goggles-mods/dist/SHA256SUMS.txt` |
| Community code to adapt (read as data, rewrite, keep authorship) | Zethrus branch `explore-goggles-n3-video-port`: `orchestrator/device_profiles.py`, multi-device refusal and tests; IIIEBA fork: `verify_dist`; Timon-sys issue #7: driver match by INF not by name |

Authorship: one commit per adopted idea with `Co-authored-by: <login> <id+login@users.noreply.github.com>`
(ids in the GitHub recon note: Zethrus 8649594, IIIEBA 2098273, Timon-sys 179922313).

## Stages

1. **Device registry** (by spec). New `orchestrator/device_profiles.py`: zv902 supported, service mode
   allowed; zv901, zv900 path `bridge`, service mode never, supported False; zv300 refused with link
   to issue #7; unknown refused. `duml.MODELS` imports from it.
   Ready: `tests/test_device_profiles.py` asserts lookup for all five cases.
2. **Refuse before enable** (by spec, rule 2). `detect` no longer sends `duml.enable_plan` to every
   link. Order: (a) classify each node without opening it (stage 3); (b) a node known as zv902 gets the
   Goggles 3 handshake as today; (c) a node not known as zv902 gets only the identity request `00/ff`
   (type 28, id 1, payload `00`, as goggles-bridge sends to ZV900/ZV901) or is skipped; no other packet
   is allowed on it. In `reach_service_mode`: `lookup(device_id)`; not `service_mode_allowed` ->
   `Fatal` with model name and what is supported. Remove the candidate scan from `_run_enable` (keep
   only the documented 0x64 packet; scan only behind env `SHRAMKO_DEV_ENABLE_SCAN=1` and only for
   zv902). Extend `scripts/simulate_waiting.py` with scenes `n3_refused` and `integra_refused`; the
   fake device counts packets per node by `cmd_set/cmd_id`.
   Ready: both scenes print the refusal; the refused node recorded at most one `00/ff` and zero other
   packets (no `00/01`, `00/51`, `00/32`, `00/4f`, `0x64`).
3. **Pick the right device** (think). `Goggles.open(bus_name=None, port=None)`; `list_goggles` returns
   all DJI nodes with what Windows PnP knows before any open (bus name, instance id, port, interface
   layout: Integra/ZV900 shows MI_00 RNDIS + MI_02 Mass Storage + bulk MI_03-07 and no ADB, per the
   lead's brief; record the Goggles 3 layout read-only). On macOS/Linux the same from USB descriptors.
   The model comes from that classification; a node it cannot classify gets only `00/ff` (stage 2) and
   is classified by the reply (`E3T ZV90x` string). Check read-only on the laptop Goggles 3 that it
   answers `00/ff`; if not, unclassified nodes are skipped instead. Launcher picks the zv902 node;
   with two zv902 it asks for `--goggles <bus name>`. Decide how the libusb0 and WinUSB backends map a
   node to a handle (instance id path) and write both decisions here.
   Ready: simulate scene `two_dji_devices` (Integra first in the list) opens the Goggles 3 node and
   the Integra node records zero non-identity packets; read-only live check: `--selfcheck` lists both
   devices with model taken from PnP data (or `00/ff`) and sends the Integra nothing else (lead reads
   the packet log).
4. **SELinux guard** (think). Table `KNOWN_BUILDS = {firmware: address}` (1400: 0x17b6648; second
   address: find which build it belongs to from git log, else keep it as "table, unverified").
   Unknown build: `find_selinux_state` must give exactly one match. Known or unknown build alike
   (a matching firmware string does not prove the kernel layout): read 4 bytes at the address right
   before the write, expect `0x01000100`/`0x01000000`, else refuse with zero writes. Then exactly one
   single-byte write, read back byte +1 == 0. On a read-back mismatch never write again (no "write it
   back"): stop, print `notices.RECOVERY` (power-cycle), save the report. Restoring enforcing in
   stage 7 uses the same rule: pre-read must show the value this session wrote, else no write.
   Every refusal writes a read-only report (firmware, match count, address, bytes read) to the log
   for issue #6-style reports. Add `--scan-report` (read-only, never writes) for volunteers.
   Ready: `tests/test_deploy_guard.py` with `tests/fake_adb.py`: zero matches, two matches, wrong
   pre-read bytes on an unknown build, wrong pre-read bytes on a known build -> zero write calls;
   read-back mismatch -> exactly one write call, no second, RECOVERY printed; known build with right
   bytes -> exactly one write call.
   Live read-only: `SHRAMKO_SELINUX_SCAN=1 --scan-report` on the laptop Goggles 3 returns one address
   equal to the table.
5. **Verity, space, model gate before remount** (by spec). Before `remount,rw /vendor`: `mount` line of
   `/vendor` must not be a `/dev/block/dm-*` device and `ro.product.device` must be `e3t_zv902`;
   `df /vendor` free >= size of payload + 1 MB. Else refuse. All of it in one function
   `vendor_gate(adb, need_kb)` called by `deploy` and by `--uninstall` (stage 7, `need_kb=0`).
   After the writes: `mount -o remount,ro /vendor`, then `mount` must show `ro` for `/vendor`; if not,
   log it and say `/vendor` stays writable until power-off.
   Ready: fake adb tests for dm device, wrong product, low space -> no remount call (for deploy and
   for uninstall); the deploy command list ends with `remount,ro` and a `mount` check.
6. **Verified atomic push** (by spec). Add `inject.sh` to `SHA256SUMS.txt`; `verify_dist()` before push
   (IIIEBA idea); push to `<name>.tmp`, `sha256sum` on goggles, `mv`; skip files whose hash already
   matches. Replace `chmod 777` on our dirs with 755 (dirs) and keep `/data/local/tmp` as is.
   Ready: fake adb test: tampered local file -> no push; remote hash mismatch -> no `mv`.
7. **Stop and uninstall** (think). `stop_receiver(adb)` (contract 3): stop bridge (`fb_stop` path of
   `inject.sh`), restart `dji_glasses` without `LD_PRELOAD` if that is what `inject.sh` started, then
   restore enforcing only if this session wrote it and the address passed stage 4. Decide from
   `goggles-mods/dist/inject.sh` whether restarting stock `dji_glasses` live is safe; if not proven,
   leave it and print `notices.RECOVERY` (power-cycle). New `--uninstall`: stop, `vendor_gate`
   (stage 5), remount rw, `rm -rf` of the literal `/vendor/natartos` only (constant in code, compared
   before the call; never a variable path, never empty), remove our files in `/data/local/tmp`
   (`eyepiece.*`, `fb_*`, `natartos_inject.log`, pid files; list them), `sync`, `remount,ro` and
   `mount` check, read back with `ls`, print `notices.UNINSTALL_DONE`.
   Root ADB and service mode: find out read-only (`getprop` of `service.adb.root`, `ro.debuggable`,
   `init.svc.adbd`, the enable path in `duml.py`) whether either can be switched off without a
   reboot. If proven, do it in `stop_receiver`; if not, `--uninstall` and quit print: "root ADB and
   service mode stay on until the goggles are powered off; the PC driver is undone with
   `--restore-usb`". Record the finding here. The owner text says "files on the goggles are removed
   with one command; the rest resets on power-off", never "everything is removed".
   Check what `usb_away.sh` on the laptop goggles is (read-only `cat`) and record it; do not delete it.
   Ready: fake adb test of the exact command list (incl. gate, `remount,ro`, `mount` check, literal
   rm path); live gate G8 items 4-6.
8. **Health read** (think). `read_health(adb)` (contract 2): find read-only sources for SoC/panel
   temperature and battery (`/sys/class/thermal/*/temp`, `/sys/class/power_supply/*`, `dumpsys` if
   present) on the laptop goggles; thresholds from a 10-minute live baseline (warn = baseline + 10 C,
   stop = baseline + 20 C or the first trip point found in `thermal_zone*/trip_point_*`, whichever
   is lower; battery warn 15 %, stop 7 %). Write the chosen paths and numbers here. Fails closed
   (contract 2): missing path, timeout or exception -> `state='unknown'`, never `ok`. Env
   `SHRAMKO_HEALTH_STOP_C=<C>` lowers the stop threshold for the G8 forced-pause check.
   Ready: fake test for parsing; a probe that raises and one with a missing path -> `unknown`
   reported, not `ok`; live read returns numbers within 2 s.
9. **PC side** (by spec). `bind_winusb` matches the INF entry by hardware id / section, not by the
   localized description (Timon-sys). `close_dji_assistant`: `WM_CLOSE` first, wait 5 s, then terminate.
   Launcher: print `notices.BANNER` at start; before the first deploy on this PC show
   `notices.FIRST_RUN` and require typing `yes` (stored in `%APPDATA%\ShramkoGogglesLink\consent.json`,
   never sent); `--about` prints `notices.ABOUT`. Wire `args.on_stop`, `args.health_probe`.
   Ready: simulate scene `first_run_consent`; unit test of INF matching with a German-named sample.

## Negative control

For each new test: `python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-goggles-link --ref f27650e --files <changed sources> -- python -X utf8 -m pytest -q tests/<test file>`
must print `NEG OK`. For the simulate scenes the same with `scripts/simulate_waiting.py` as command.

## Live gate items for the lead (G8)

1. Integra stays plugged in (no owner action): accepted only if the stage 3 packet log shows the
Integra node got at most `00/ff`. 2. Deploy on Goggles 3, picture for 10 min.
3. Health numbers in the log every 10 s. 4. Quit: bridge stopped, `getenforce` = Enforcing, or the
recovery text was shown; `mount` shows `/vendor` `ro` after deploy. 5. `--uninstall`: `ls
/vendor/natartos` fails, our `/data/local/tmp` files gone, `mount` shows `/vendor` `ro`, the root
ADB/service mode line was printed. 6. Power-cycle (owner's hands: agents never reboot, rule 10; the
T1 owner request in the summary), deploy again from scratch, picture returns. Default if the owner is
not available that day: 1.3.0 ships with item 6 listed as not verified, item 6 runs first in the T2
camera session.

## Status
- [x] 1 registry (`tests/test_device_profiles.py` 6 passed, NEG OK vs train-1; paths: zv902 `receiver`,
  zv901/zv900 `bridge`, zv300/unknown `refused`; `code_of` refuses ambiguous ids)
- [x] 2 refuse (scenes `n3_refused`, `integra_refused` PASS: refused node got `00/ff x1`, nothing else;
  NEG OK vs train-1 (old code sent `00/01 x3, 00/32 x6, 00/4f x72, 00/51 x3`); G1 OK; ruff count on
  touched files unchanged 123. `Goggles._classify`: link without `model_code` gets one `00/ff`
  (dst 0x3C = type 28 idx 1), reply parsed by `duml.parse_identity`; until stage 3 sets `model_code`
  from PnP every link is unclassified, so a Goggles 3 must answer `00/ff` (stage 3 live check).
  Candidate scan only via `duml.dev_scan_candidates()` with `SHRAMKO_DEV_ENABLE_SCAN=1` on zv902.
  `simulate_waiting.py` now exits 1 on a failed scene)
- [x] 3 pick device (run 3; scene `two_dji_devices` PASS: Goggles 3 node got the handshake, Integra
  node (listed first, generic name `Goggles-SIMULATED`) got nothing; NEG OK vs 3d65485 (old code:
  Goggles 3 nothing, Integra `00/ff x1`); `tests/test_device_profiles.py` 10 passed, NEG OK vs
  3d65485; `n3_refused`/`integra_refused` still PASS; G1 OK; ruff on touched files 145 = before.
  Decisions: (1) model from PnP before any packet: `device_profiles.classify_usb(bus_name, tags)`;
  layout MI_00 `rndis` or MI_02 `storage` -> `not_zv902` whatever the name (nothing sent, refused);
  name `Goggles3` (not `Goggles30`) with any other layout -> `zv902` (handshake, no `00/ff`);
  `Integra`/`N3`/`Goggles2` names -> that model, `not_zv902`; else `unknown` -> one `00/ff`.
  (2) `winpnp.dji_devices()` lists every 2ca3:0020 device (bus name, instance id, serial, port =
  SPDRP_LOCATION_INFORMATION, layout, code, verdict); `pick_device` order: `--goggles` name/port,
  else the one zv902 (two -> `device_profiles.TwoGoggles` -> launcher Fatal asking for `--goggles`),
  else unknown goggles, else unknown, else not_zv902 (taken only to be refused with a message).
  (3) WinUSB backend: handle by instance id path (`interface_path(guid, MI_04 instance id)` of the
  chosen device). libusb0 backend: its nodes are `\\.\libusb0-NNNN`, no instance id, so they are
  matched by iSerialNumber == serial part of the parent instance id; with >1 DJI device a node with
  unreadable/missing serial is skipped, with one DJI device it is accepted. macOS/Linux: product
  string + interface classes (`_desc_tag`), choose by `--goggles` product substring or `bus-ports`.
  `--goggles <bus name>` sets env `SHRAMKO_GOGGLES`. `--selfcheck` prints every DJI device with
  layout and model from PnP only. NOT verified (no live runs in lanes, for G8): real Goggles 3 /
  Integra bus names and layouts on this laptop; libusb0 serial match on real hardware; the
  read-only `--selfcheck` listing with both plugged in.
  INCIDENT run 3: a worker ran `shramko_goggles_link.py --help` to smoke-test argv; the launcher has
  no `--help` and did a NORMAL RUN at 14:25:25 (log `run-20261201-142525.log`): the goggles were
  already in service mode, it set SELinux permissive, remounted /vendor, pushed, re-injected
  dji_glasses and streamed for ~3.5 min; killed by PID at ~14:29 (no stop hook ran; bridge left as
  after any 1.2.0 quit). The owner's own session log `run-20261201-121844.log` had stopped writing at
  14:24, no owner program or ffmpeg was running after the kill. Lead: tell the owner; never call the
  launcher with an unknown flag (stage 9 should make unknown flags exit).
- [x] 4 SELinux guard (run 4; `tests/test_deploy_guard.py` 11 passed with `tests/fake_adb.py`, NEG OK
  vs 88de74d; G1 OK; tests/ 21 passed). Decisions: `KNOWN_BUILDS = {'01.00.1400': 0x17b6648}`; the
  second toolya address 0x17e6888 has no build in toolya's git log (one commit "toolya 0.0.1") nor
  ours (229d0b2): kept as `UNVERIFIED_ADDRS`, reported by `--scan-report`, never written. Firmware
  from `firmware_of(adb)`: any getprop whose name has `version` and value `NN.NN.NNNN` (which prop
  holds it on Goggles 3 is NOT verified; if none matches, the structural search decides, which on
  1400 finds the same address per the 2026-11-29 note). Pre-read word 0x01000100 -> one write;
  0x01000000 (already permissive) -> zero writes, poll only; else refuse. Read-back mismatch ->
  `SelinuxWriteMismatch` (not RuntimeError, so the launcher's retry loop does not catch it; launcher
  turns it into Fatal with `notices.RECOVERY`), `SESSION['blocked']` stops any later write in the
  process. `SESSION['selinux_addr'/'selinux_wrote']` is for stage 7. Refusals log one
  `SELinux report (nothing written): firmware=.., source=.., matches=.., address=.., read=..` line.
  Launcher `--scan-report`: reach service mode, `deploy.scan_report` (read-only), return.
  NOT verified: live `SHRAMKO_SELINUX_SCAN=1 --scan-report` (G8, no live runs in lanes).
- [x] 5 verity/space (run 5; `tests/test_deploy_guard.py` 21 passed (10 new), NEG OK vs 7cad192;
  tests/ 31 passed; G1 OK; ruff on the two touched files 16 = before). `vendor_gate(adb, need_kb,
  log)` raises `VendorRefused` (a SystemExit, so the launcher reports it) when the `/vendor` line of
  `mount` is missing or a `/dev/block/dm-*`, `/dev/block/mapper/*`, `/dev/dm-*` device, when
  `getprop ro.product.device` != `e3t_zv902`, or (need_kb > 0) when `df -k /vendor` Available is
  unreadable or < need_kb + 1024. `need_kb=0` (stage 7 uninstall) skips only the space check.
  `deploy` passes `payload_kb()` (sum of the 7 pushed files, KB rounded up). After `touch enabled/*;
  sync`: `vendor_readonly(adb)` = `mount -o remount,ro /vendor` + `mount`; not `ro` -> log line
  "stays writable until the goggles are powered off" (stage 7 reuses it). The remount ro comes
  before the inject step: `inject.sh` only reads `/vendor` and logs to `/data/local/tmp`.
  NOT verified (no live runs): that the Goggles 3 `ro.product.device` is exactly `e3t_zv902`, the
  real `mount`/`df` line format of `/vendor`, that `remount,ro` succeeds while dji_glasses runs (G8).
- [x] 6 verified push (run 5; `tests/test_deploy_guard.py` 26 passed (5 new), NEG OK vs d03c3bc;
  tests/ 36 passed; G1 OK; ruff on the 3 touched files 16 = before). `SHA256SUMS.txt` now lists
  `inject.sh` (eol lf per .gitattributes, so the hash is stable). `deploy` starts with
  `verify_dist()` (before the SELinux step: a tampered tree sends nothing at all) -> `DistTampered`.
  `push_verified`: remote `sha256sum` equal -> skip; else push `<remote>.tmp`, `sha256sum` it, equal
  -> `mv -f`, else `rm -f <tmp>` and `PushMismatch` (old file stays). Pushes and `touch` sit in
  `try/finally: vendor_readonly`, so `/vendor` goes back to ro on any failure. Our 5 dirs get
  `chmod 755`; `chmod 777 /data/local/tmp` kept. `REMOTE`/`OUR_DIRS` constants for stage 7.
  NOT verified: that the goggles have `sha256sum` (toybox) and `mv -f` behaves on /vendor (G8).
- [x] 7 stop/uninstall (run 6; `tests/test_deploy_guard.py` 38 passed (12 new), NEG OK vs 168234d;
  tests/ 48 passed; G1 OK; ruff on the 3 touched files 15/77/1 = before). Decisions:
  (1) Restarting stock `dji_glasses` live is NOT proven: `inject.sh` does `stop dji_glasses` and runs
  `/system/bin/dji_glasses` in its own respawn loop; nothing shows `start dji_glasses` after killing
  the loop is safe. So `stop_receiver(adb, log, restore_selinux=True)` (contract 3, never raises):
  `busybox pkill -9 eyepiece_bridge; touch /data/local/tmp/fb_stop` (the overlay repaints the normal
  view and restarts dji_glasses inside the loop; same path the mac port uses), polls 5 s for fb_stop
  to be consumed, then `restore_enforcing`, then logs `STAYS_ON`. The loop and loaded mods stay until
  power-off. (2) `restore_enforcing`: only if `SESSION['selinux_wrote']`, not blocked, pre-read word
  == 0x01000000; one write `devmem addr+1 8 0x01`, read-back 1, mismatch -> blocked + RECOVERY, no
  second write. (3) `uninstall(adb, log)`: stop (no SELinux restore yet), `selinux_permissive`
  (guarded, as deploy: remount after permissive is the only proven order; False -> `VendorRefused`),
  `vendor_gate(adb, 0)`, literal check `OUR_DIRS[0] == '/vendor/natartos'`, remount rw,
  literal `rm -rf /vendor/natartos`, `cd /data/local/tmp && rm -f <OUR_TMP_FILES>` (explicit names,
  no globs: eyepiece.lock/.log, fb_shared, fb_stop, fb_override, fb_write.bin, natartos.log,
  natartos_inject.log, natartos_restart, screencap.bin/.log, found as strings in the .so/bridge and
  scripts), `natartos_inject.pid` removed only if its loop is dead (it guards a second loop), `sync`,
  in `finally` remount ro + `mount` check, `ls -d` read-back (leftovers -> `UninstallFailed`),
  restore enforcing if this process wrote it, then `notices.UNINSTALL_DONE` and `STAYS_ON`.
  Launcher `--uninstall`: reach service mode, `deploy.uninstall(adb, log=say)`, return.
  (4) Root ADB / service mode: `duml.py` has only the enable packet (0x64, payload 01), no documented
  disable; not switchable without reboot as far as proven -> `STAYS_ON` text ("Root ADB and service
  mode stay on until the goggles are powered off; the PC driver is undone with --restore-usb. Files
  on the goggles are removed with --uninstall; the rest resets on power-off.").
  NOT verified (no live runs in lanes, for G8): the read-only `getprop service.adb.root`,
  `ro.debuggable`, `init.svc.adbd`; `cat usb_away.sh` on the laptop goggles (where it lives and what
  it does: not recorded, not deleted); that fb_stop repaints the UI on the Windows build; that
  enforcing restored under the injected dji_glasses keeps the UI working (G8 item 4); that rm/remount
  in uninstall work as written. Stage 9 must wire `args.on_stop = lambda: deploy.stop_receiver(adb,
  log=log_only)` (contract 3); `--uninstall` is a known flag for the stage-9 unknown-flag check.
- [x] 8 health (run 7; `tests/test_deploy_guard.py` 46 passed (8 new, `-k health`), NEG OK vs
  e54c974; tests/ 56 passed; G1 OK; ruff on the 2 touched files 16 = before). `read_health(adb)`
  runs ONE read-only shell command `HEALTH_CMD` (`cat` of `/sys/class/thermal/thermal_zone*/temp`,
  `type`, `trip_point_*_temp`, `/sys/class/power_supply/*/type|capacity`, `df -k /vendor`) in a
  daemon thread joined for 2 s (adb timeout also 2 s). `temp_c` = hottest zone (millidegrees /1000,
  readings outside -20..150 C dropped); `battery_pct` = first supply of type `Battery`.
  Thresholds: `HEALTH_BASELINE_C = 50` is an ASSUMPTION (no 10-min live baseline possible in lanes):
  warn = 60 C, stop = min(70 C, lowest trip point >= 40 C, `SHRAMKO_HEALTH_STOP_C`; env only lowers);
  battery warn <= 15 %, stop <= 7 %. Fails closed: no readable temperature, timeout, exception or
  unparsable output -> `state='unknown'`, `why` names it. Decision: a missing battery alone does NOT
  make it `unknown` (Goggles 3 run from an external battery, likely no `Battery` supply); `why` then
  says "battery not readable". NOT verified (G8 / first live session): which thermal zones and
  power_supply entries the Goggles 3 have, whether `for`/`$(...)` work in their sh, the real idle
  baseline (replace `HEALTH_BASELINE_C`), and the live read within 2 s. Stage 9 wires
  `args.health_probe = lambda: deploy.read_health(adb)`.
- [x] 9 PC side (run 8; scene `first_run_consent` PASS ("no" -> refused, 0 service-mode calls, no
  file; "yes" -> stored; third run not asked), NEG OK vs 5788c29; `tests/test_device_profiles.py` 13
  passed (3 new: German winusb.inf sample, WM_CLOSE before terminate, unknown flag), NEG OK vs
  5788c29; tests/ 59 passed; G1 OK; ruff: launcher 154 -> 152, winpnp 46 -> 44, simulate 28 = 28,
  test 0). Decisions: (1) `winpnp.pick_inf_entry` matches winusb.inf by section (`WINUSB`, `ADB`)
  or hardware id (`USB\MS_COMP_WINUSB`, `USB\Class_ff&SubClass_42&Prot_01`, read from this PC's
  winusb.inf), via `SetupDiGetDriverInfoDetailW` (struct size 1584 = x64 SDK); never by the
  localized description. (2) `close_dji_assistant(wait_s=5)`: `WM_CLOSE` to every top-level window
  of the DJI processes, poll 5 s, then `TerminateProcess` only for what is left. (3) Launcher:
  `check_argv` rejects any unknown argument before the log starts (prints usage, exits 1, nothing
  started; fixes the run-3 `--help` incident); `--help`/`-h` print usage; `--about` prints
  `notices.ABOUT`; `notices.BANNER` (with `{version}` filled) replaces the old title line; stream
  options only as `--name=value`. `require_consent()` runs before `Adb` and before any service-mode
  packet for every goggles path (normal run, `--uninstall`, `--scan-report`): shows
  `notices.FIRST_RUN` (fallback text while t1-c's is empty), requires `yes`, stores
  `%APPDATA%\ShramkoGogglesLink\consent.json` {accepted, version, text_sha256, time}; a changed
  text asks again; EOF/other answer -> Fatal "Nothing was changed". `args.on_stop =
  deploy.stop_receiver(adb, log=log_only)`, `args.health_probe = deploy.read_health(adb)`.
  Co-authored-by Timon-sys for the INF idea. NOT verified (no live runs): bind on a real German
  Windows (G8 or a volunteer), that DJI Assistant 2 closes on WM_CLOSE within 5 s, the console
  consent prompt in the frozen build (G7/G8); eyepiece_pc on this branch ignores on_stop/
  health_probe until t1-b merges.
- [x] review fixes (run 9; `tests/test_deploy_guard.py` 63 passed (17 new), the 19 selected new or
  changed tests NEG OK vs 7bd6c61; tests/ 76 passed; G1 OK; ruff: deploy 30 -> 28 lines, launcher
  152 = 152, test file 1 = 1 finding). (1) `model_gate(adb)` (read-only `getprop
  ro.product.device` == e3t_zv902, else `VendorRefused`) is the first device command of `deploy`,
  `uninstall` and `stop_receiver` (stop on a wrong model logs and sends nothing else); `vendor_gate`
  (mount/getprop/df, read-only) now runs BEFORE `selinux_permissive`, remount,rw still after it.
  Wrong model or dm /vendor -> zero devmem writes, no fb_stop/pkill. (2) `deploy`: everything from
  the SELinux step to remount ro sits in `except BaseException: restore_enforcing; raise`; from
  inject on, `except BaseException: stop_receiver; raise` (`SESSION['receiver_started']`).
  `uninstall`: SELinux step to `ls` read-back in `try/finally: restore_enforcing`. (3) Launcher:
  `stop_once` (runs `stop_receiver` only if `receiver_started` or `selinux_wrote`) is both
  `args.on_stop` and the `finally` around the new `stream_rounds` loop, so quit, Ctrl+C and Fatal
  restore enforcing without t1-b's on_stop call. (4) `Adb.find_goggles`: a serial only if its
  `getprop ro.product.device` is e3t_zv902 (no 'dji'/'zv90'/pidof fallbacks); `--goggles
  Goggles3-<serial>` restricts to that adb serial; two zv902 without it -> `TwoGoggles` (launcher
  Fatal asks for --goggles; `reach_service_mode` now catches it around find_goggles too). (5) Stop
  text: "the goggles took the stop signal (fb_stop consumed)"; say "normal view" only after G8
  item 4. (6) `vendor_readonly(adb, log, warn)` never raises; not confirmed (also adb gone) ->
  `VENDOR_RW_WARNING` to the console (`deploy(adb, log=log_only, warn=say)`). NOT verified (no live
  runs, for G8): that the USB serial in the bus name equals the adb serial; that an Integra in ADB
  mode reports something other than e3t_zv902 (it must, but not seen); stop_once on a real quit.

## Cost notes
- Review fixes (run 9): ~16 turns; most went to reading deploy_goggles3.py and the test helpers
  whole once. Cheaper: an agent-map with the device-command order of deploy/uninstall/stop, and a
  launcher test helper (now `launcher()` in test_deploy_guard.py) reusable for later scenes.
- Stage 1 (run 1): ~12 turns; most went to finding the import style (flat sys.path modules) and what
  zv300 is (N3, from t4 plan). G3 `simulate_waiting.py` runs over 2 min: run it in background, and a
  `--scene` filter would make stage 2 checks cheaper.
- Stage 2 (run 2): ~17 turns; most went to reading the launcher loop and simulator to place the
  refusal, and one ruff round (new UP031 percent-formats). Scene names as argv already filter; a
  ruff config with the repo's accepted rules would save the findings diff.
- Stage 3 (run 3): ~30 turns; most went to fixing 18 new ruff findings (percent formats) and to an
  accidental live run (`--help` is not a flag of the launcher). Cheaper: write f-strings from the
  start; a committed script listing ruff findings on changed lines only; launcher rejecting unknown
  flags so a smoke test can never start a real run.
- Stage 4 (run 4): ~25 turns; most went to ruff UP031 rounds again (percent formats copied from the
  surrounding code) and one heredoc that ate a backslash. Cheaper: f-strings only in new code from
  the start, and fix test files with Edit, never a Python heredoc.
- Stages 5+6 (run 5): ~16 turns for both; most went to reading the plan/contracts and deploy code
  once and comparing ruff counts via stash. Cheaper: a committed ruff baseline per file; a deploy
  fake (`vendor_adb` in the test) existed from the start, reuse it in stage 7.
- Stage 7 (run 6): ~14 turns; most went to reading deploy/launcher/test helpers and finding which
  /data/local/tmp files our binaries write (strings scan). Cheaper: a list of on-goggles paths per
  binary kept in goggles-mods/dist, and the deploy fake already having file-existence state.
- Stage 8 (run 7): ~13 turns; most went to reading the contract, fake adb and Adb class once; cheaper: a fake-adb handler pattern for arbitrary command output documented in fake_adb.py's docstring.
- Stage 9 (run 8): ~17 turns; most went to reading the launcher main and simulator once to place consent and the scene. Cheaper: the launcher's main() taking injectable adb/reach hooks, so a scene does not patch six module globals.
