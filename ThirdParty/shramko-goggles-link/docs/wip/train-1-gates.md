# Train 1 (release 1.3.0) gates, integrator run 2026-12-01

No push, no tag, no release, no deploy. No live run: no program start against the goggles, no USB
open, no adb against a device (owner on the Goggles 3, Integra on the same USB).

## Merges (all --no-ff, no conflicts)

| Commit | What |
|---|---|
| `b5a67de` | merge `t1-a-goggles-guard` (tip `5ccb524`) |
| `2d373c1` | merge `t1-b-stream` (tip `506bd3c`) |
| `4a7890f` | merge `t1-c-texts` (tip `e1ccf0b`) |
| `dd0be17` | `__version__ = '1.3.0'`; `packaging/licenses/ffmpeg-SOURCE.txt` records the ffmpeg that ships |

Release order (00-common.md) done up to step 4 "full check"; the live gate, tag `v1.3.0`, GitHub
release, `goggles-release.json` and the site deploy are NOT done (push/publish/live, out of scope).

## Gates on `dd0be17` (`python -X utf8 scripts/gates.py --base origin/main`, Python 3.13.3, ruff 0.17.6)

| Gate | Result |
|---|---|
| G1 DUML | PASS rc 0: `duml self-check OK; enable packet 550e04662a1b112740076401349d` |
| G2 sender | PASS rc 0 (3.3 s, libx264, 300 frames) |
| G3 waiting scenes | PASS rc 0 (162 s), includes `first_run_consent` scene |
| G4 unit tests | PASS rc 0: `124 passed` |
| G5 lint | FAIL rc 1: 251 findings (base `020b345`: 241). No ruff config in the repo; ruff 0.17.6 defaults. Per file vs base: `eyepiece_pc.py` 28 -> 35, `health.py` (new) 7, `tests/test_annexb.py` 1, `tests/test_deploy_guard.py` 1 (t1-b/t1-a); `deploy_goggles3.py` 18 -> 14, `winpnp.py` 23 -> 22, launcher 77 -> 76, `notices.py` 1 -> 0. New ones are style rules only (UP031, C408, RUF100, BLE001, RUF007, RUF059); with `--isolated --select E4,E7,E9,F` the repo has 13 |
| G6 injection scan | PASS rc 0: 0 hard, 5 notices (`.github/workflows/ci.yml`, `AGENTS.md`, `AGENT_SETUP.md`, `CLAUDE.md`, `llms.txt`); all changed only by this train's own commits `020b345`, `1cd2fc8`, `482ab18`, no foreign input |
| LINKS | PASS: 0 missing relative links |

## G7 build (on `dd0be17`)

- Builder: `scripts/build_onefile.ps1`, Python 3.11.9 (Store), PyInstaller 6.12.0, pyusb 1.3.1, Pillow 11.1.0.
  `SHRAMKO_ADB_DIR=C:/dev/_tools/platform-tools`.
- ffmpeg: extracted with PyInstaller's `CArchiveReader` from
  `ShramkoGogglesLink-Setup-1.2.0.exe` (79 members, one `ffmpeg.exe`), nothing downloaded.
  - SHA-256 `ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07`, 110590976 bytes
  - `ffmpeg version 9.1-essentials_build-www.gyan.dev Copyright (c) 2000-2026 the FFmpeg developers`
  - configure has `--enable-gpl --enable-version3`, `nonfree` count 0.
  - The licence note of t1-c named the dev-laptop ffmpeg 7.1; fixed in `dd0be17` to the shipped 9.1 build.
- Output: `installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`, 53531671 bytes,
  SHA-256 `01567556d76bd27854f3457314caa2795bfe2e67b9a90720338c618be0a2fac4`.
- Bundle listing (42 members): `ffmpeg.exe` (same SHA-256 as above), `adb.exe`, `AdbWinApi.dll`,
  `AdbWinUsbApi.dll`, `goggles-mods/dist/*` (7 files incl. `SHA256SUMS.txt`), `licenses/` with
  `LICENSE-AGPL-3.0.txt`, `NOTICE.txt`, `PLATFORM-TOOLS-NOTICE.txt`, `THIRD_PARTY.md`,
  `ffmpeg-COPYING.GPLv3.txt`, `ffmpeg-SOURCE.txt`.
- `exe --version` -> `1.3.0`, rc 0. `exe --about` prints the 1.3.0 about text.
- `exe --selfcheck --goggles NO-SUCH-DEVICE` (fresh `APPDATA`), rc 0, `selfcheck: PASS`: PASS ffmpeg
  (h264_nvenc, h264_amf, h264_qsv, libx264), PASS adb 1.0.41 (`adb version` only), PASS receiver files.
  Why the `--goggles` name: the Goggles 3 is on USB in ADB mode (read-only PnP check), and plain
  `--selfcheck` would call `goggles_usb.Goggles.open()`; a name that matches nothing makes
  `winpnp.list_goggles()` return no nodes (checked first from source: `nodes 0 mode absent`), so no
  USB device was opened. The PnP-only lines listed both DJI devices (Goggles 3 and a non-Goggles-3).
- No input on start (since t1-f; replaces the old `echo no | exe` consent check): `exe --goggles
  NO-SUCH-DEVICE < /dev/null` with an empty `APPDATA` must print the start notice (4 lines: version and
  "Works with DJI Goggles 3", service mode until power-off, the terms, the details URL) and go straight
  on to the device search: within 30 s the window shows `Waiting for the goggles: ...` (the program keeps
  waiting for goggles by design, so stop it after that line, e.g. `timeout 30`). FAIL: any question or
  "Press Enter" before that line, or an exit with `Problem:` (the old consent prompt ended that way on a
  closed stdin). No `consent.json` is written. (Lead, G7, frozen build only.)
- Simulation scenes: the plan has them only against the source (G3 monkeypatches the launcher); no
  scene in the plan targets the exe, so none run against it.

Result: G7 PASS (build, bundle listing, selfcheck), with the USB-open line of selfcheck not exercised.

## Review findings, checked in the merged code

- t1-a device-safety adversary (`C:/dev/ggl-wt/review/test_t1a_adversary.py`, 6 tests that passed
  while a path was open): pointed at the merged tree, 6 failed = all 6 paths closed. Five fail on the
  open-state assertions (devmem write on non-zv902, fb_stop on non-zv902, permissive left after a
  launcher failure / Ctrl+C / uninstall refusal). The Integra-first test fails because `find_goggles`
  now calls `product_of` (getprop) instead of trusting `adb devices -l`; the reviewer's fake has no
  getprop, so the call hit a non-existent `adb-not-run` binary (nothing ran). Closed by code reading
  (`deploy_goggles3.py` `find_goggles`) and `tests/test_deploy_guard.py` zv901/zv900 cases.
- t1-a review fixes (1)-(6) are in the merged code; contract 2/3 wiring now meets t1-b:
  launcher sets `args.on_stop = stop_once`, `args.health_probe = read_health(adb)` and calls
  `stop_once()` in its own `finally`; `eyepiece_pc.run` calls `on_stop` in `finally` and polls
  `health_probe`; `stop_receiver` clears `receiver_started` and `selinux_wrote`.
- t1-b review fix (health state in the 3 s stats line): present (`eyepiece_pc.py` stats tail
  `| health ...`).
- t1-c review fix (UNINSTALL_DONE without the stock-state claim; 'stock state' banned): present;
  grep of `stock state|fully reversible` in `notices.py`, README, `docs/warnings.md` = 0.

## Follow-up run 2026-12-01 (commits on `train-1`)

| Commit | What |
|---|---|
| `d052969` | `ruff.toml`: `select = ["E9", "F"]` (correctness only, no reformat); one unused import removed; 00-common.md: G5 = zero findings under the committed config |
| `43b9fa4` | t1-b/t1-c reviewer minors (from the workflow journal): `stats['paused']` stays bool, reason in `stats['pause_reason']`; consent text drops "in rare cases" and says root ADB is open on the USB link; README model wording = FAQ/warnings ("experimental or refused"); `ffmpeg-SOURCE.txt` notes the linked GPL libraries' sources are not mirrored yet and is not legal advice |
| `07156f2` | `--selfcheck --goggles <no match>` prints `no device named '<name>' is connected` |
| `402a513` | t1-c stage 7 done: owner decision 1.12.2026, download stays behind the e-mail form. Site repo `C:/dev/shramko-drony-bydgoszcz` local branch `t1-c-texts` commit `d831c83`: `EMAIL_OPTIONAL=false`, newsletter box separate and unticked, page says in en/pl/ru/uk the required e-mail is for safety and compatibility notices (critical update, withdrawn version), news only with the box; `npm run build` 38 pages, the new text in the 4 goggles pages. Not deployed, not pushed |

Gates on `402a513` (`python -X utf8 scripts/gates.py --base origin/main`): `gates: 7 run, 0 failed`.
G1 PASS, G2 PASS (3.2 s), G3 PASS (162.1 s), G4 PASS `127 passed`, G5 PASS `All checks passed!`,
G6 PASS 0 hard / 5 notices (same 5 files as above), LINKS PASS 0 missing.

G7 on `402a513`: same builder and same ffmpeg (SHA-256 `ed8f66cb...62bc07`, extracted from 1.2.0).
`installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`, 53531865 bytes, SHA-256
`e8b67d512db563022232a3e4154a86b57841badcf7dbab80960454780314f00b`. Bundle: 42 members, `ffmpeg.exe`
SHA-256 equal to the source file, adb + 2 DLLs, `licenses/` 6, `goggles-mods/` 7 (incl. SHA256SUMS).
`--version` -> `1.3.0` rc 0. `--selfcheck --goggles NO-SUCH-DEVICE` (fresh APPDATA) rc 0
`selfcheck: PASS`: PASS ffmpeg (h264_nvenc, h264_amf, h264_qsv, libx264), PASS adb 1.0.41, PASS
receiver files, `INFO goggles: no device named 'NO-SUCH-DEVICE' is connected`; no USB device opened.
G7 PASS (USB-open line of selfcheck not exercised, as before).

Reviewer findings left open: t1-b #2 (style findings UP031/BLE001/RUF007 in eyepiece_pc.py,
health.py, test_annexb.py): not findings under the committed `ruff.toml`; fixing them is the
reformat the plan excludes. t1-c #5 partly: the source tarballs of the linked libraries are not
mirrored (needs downloads, release checklist item). Site privacy policy page not updated with the
safety-notice purpose (only the form text on the goggles page says it).

## Open

1. Closed by the follow-up run: G5 (ruff.toml), t1-c stage 7 (owner decision), reviewer reports
   (read from the workflow journal, see above), selfcheck message (item 5 below).
2. Not verified live (G8): Integra in ADB mode reports non-e3t_zv902; USB serial in bus name equals
   adb serial; stop hook on a real quit and on a stream drop/reconnect (on_stop runs per round, then
   redeploy); DJI Assistant 2 closes on WM_CLOSE; heat pause frame; idle-dim pose threshold;
   `--selfcheck` USB-open line.
5. Closed in `07156f2`: `--selfcheck --goggles <name that matches nothing>` names the device.

## Cost notes

- Integrator run: most turns went to finding a Python with PyInstaller (only the Store Python 3.11
  has it; `-I` hides its user site) and to making `--selfcheck` USB-safe while the goggles are
  plugged in. Cheaper: ENV.md naming the build Python, and a `--selfcheck --no-usb` flag.
- Follow-up run (2026-12-01, ~30 turns): most went to locating the build inputs again (pwsh missing, ffmpeg in an old scratchpad) and the site texts in 4 locales. Cheaper: ENV.md naming powershell.exe, the 3 build env vars and a durable ffmpeg path.

## Re-run 2026-12-01 on `909acfa` (tip of `train-1`)

`python -X utf8 scripts/gates.py --base origin/main`: `gates: 7 run, 0 failed`. G1 PASS (0.1 s), G2 PASS (3.4 s),
G3 PASS (225.9 s), G4 PASS `159 passed`, G5 PASS `All checks passed!`, G6 PASS 0 hard / 5 notices, LINKS PASS 0 missing.

G7: `scripts/build_onefile.ps1` via powershell.exe, Python 3.11 Store, same ffmpeg (SHA-256 `ed8f66cb...`, from 1.2.0),
`SHRAMKO_ADB_DIR=C:/dev/_tools/platform-tools`. `installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`,
54397043 bytes, SHA-256 `04fef4b7f2ced13a97bc06b73c424ef1991cb0d46a50afaee5f0f82431e328ba`
(864 KB larger than the build on `402a513`; bundle not listed again). `--version` -> `1.3.0` rc 0.
`--selfcheck --goggles NO-SUCH-DEVICE` rc 0 `selfcheck: PASS`: PASS ffmpeg, PASS adb 1.0.41, PASS receiver files,
`INFO goggles: no device named 'NO-SUCH-DEVICE' is connected`. Note: selfcheck listed the plugged-in Goggles 3 over
the Windows device list (read only, no ADB, no stream).

## Merge of origin/main + 3 small fixes, gates on `c92bb27` (2026-12-01)

| Commit | What |
|---|---|
| `c496ae1` | merge origin/main `1850ab8` `--no-ff`: macos-native/, `eyepiece-pc/flvdemux.py`, 2 tests, CONTRIBUTORS, README team block + roadmap link. No textual conflicts; CONTRIBUTORS.md had one sentence twice after the auto-merge, now byte-equal to main; the 7 community files byte-equal to main; train-1's risk section and safety texts kept |
| `ef5f263` | D11: `run_elevated` returns declined / no-answer / unfinished / failed instead of None; wait line "click Yes. The program waits about 2 minutes"; `tests/test_elevation_result.py` (NEG OK) |
| `bda5d4d` | `eyepiece_fb.log` (written by `scripts/roundtrip_frame.py`) in `OUR_TMP_FILES`; test (NEG OK) |
| `c92bb27` | `UNINSTALL_DONE`: SELinux set back to enforcing or recovery printed; same statement in FAQ, SECURITY, warnings, README, AGENT_SETUP, STATUS; test (NEG OK) |

`python -X utf8 scripts/gates.py --base origin/main` (base now includes the merged main): `gates: 7 run, 0 failed`.
G1 PASS (0.1 s), G2 PASS (3.5 s), G3 PASS (225.9 s), G4 PASS `185 passed`, G5 PASS `All checks passed!`,
G6 PASS 0 hard / 5 notices, LINKS PASS 0 missing.

G7: `scripts/build_onefile.ps1` via powershell.exe, `SHRAMKO_PY` = Store Python 3.11
(`%LOCALAPPDATA%/Microsoft/WindowsApps/python3.11.exe`), `SHRAMKO_FFMPEG` = ffmpeg extracted from the `909acfa`
build (SHA-256 `ed8f66cb...62bc07`), `SHRAMKO_ADB_DIR=C:/dev/_tools/platform-tools`.
`installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`, 53544240 bytes, SHA-256
`cbd33fde0fea43bfeacdb602e8189fb7be5eb1a4c8dc0a677879e0219a7a8676`. `--version` -> `1.3.0` rc 0.
`--selfcheck --goggles NO-SUCH-DEVICE` (fresh APPDATA) rc 0 `selfcheck: PASS`: PASS ffmpeg (h264_nvenc, h264_amf,
h264_qsv, libx264), PASS adb 1.0.41, PASS receiver files, `INFO goggles: no device named 'NO-SUCH-DEVICE' is
connected`. The plugged-in Goggles 3 was again listed from the Windows device list (read only). G7 PASS.

Bundle compared with the `909acfa` build (`04fef4b7...`, PyInstaller `CArchiveReader` + PYZ, SHA-256 per member):
- top level: 83 members before, 42 now. Changed: `PYZ-00.pyz`, `shramko_goggles_link` (entry script),
  `base_library.zip`. Removed: `ucrtbase.dll` and 40 `api-ms-win-*.dll` forwarders (the 864 KB the `909acfa` build
  had over `402a513`; this build is back to the 42 members of `402a513`; why that build picked up the UCRT copies
  was not checked). Unchanged: `ffmpeg.exe`, `adb.exe`, both Adb DLLs, `goggles-mods/` 7, `licenses/` 6.
- inside `PYZ-00.pyz` (140 modules both): changed `deploy_goggles3`, `notices`, `winpnp`; nothing added or removed.
  The merged community files (macos-native/, flvdemux) are not in the bundle.

## Integration of t1-d (watchdog), t1-e (bus name), t1-f (calm notice) and origin/main, 2026-12-02

| Commit | What |
|---|---|
| merge `t1-d-deadman` (`f5a8324`) | goggles-side watchdog `natartos_watchdog.sh`, close handler, one SELinux writer, rule B (no second write after a mismatch); lane live smoke r4 from source PASS |
| merge `t1-e-goggles-name` (`c0d9e49`) | `--goggles <bus name>` ties the adb device to the chosen bus name (ADB mode) |
| merge `t1-f-calm-notice` (`c73fbb5`) | short notice on every start, no typed consent (R40). `git diff t1-d-deadman...t1-f-calm-notice --stat`: launcher, notices, device_profiles texts only, simulate_waiting scene, tests, docs; no device logic |
| merge `origin/main` (`d62aec0`) | community: `tests/test_ep_protocol.py`, `docs/research/` (N3 pack), CONTRIBUTORS, README team table. No conflicts; the 47 files main changed are byte-equal to main except README.md (train-1's own texts; team table unchanged) |
| `c7e5bb1` | t4 plan: `docs/n3` -> `docs/research/n3` |
| `4a4244e` | release notes 1.3.0 updated |

`python -X utf8 scripts/gates.py --base origin/main` on `4a4244e`: `gates: 7 run, 0 failed`.
G1 PASS (0.1 s), G2 PASS (3.8 s), G3 PASS (229.5 s), G4 PASS `307 passed`, G5 PASS `All checks passed!`,
G6 PASS 0 hard / 5 notices, LINKS PASS 0 missing.

G7 on `4a4244e`: `scripts/build_onefile.ps1` via powershell.exe, `SHRAMKO_PY` = Store Python 3.11, `SHRAMKO_FFMPEG` =
the same ffmpeg (SHA-256 `ed8f66cb...62bc07`, extracted from 1.2.0), `SHRAMKO_ADB_DIR=C:/dev/_tools/platform-tools`.
`installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`, 53539629 bytes, SHA-256
`4330746d29e55be64482324a36c4271837f5787539d7f5cf963601f87c331cc6`. Bundle 43 members; `goggles-mods/dist` 8 files
(now with `natartos_watchdog.sh`). `--version` -> `1.3.0` rc 0. `--selfcheck --goggles NO-SUCH-DEVICE` (fresh
APPDATA, stdin closed) rc 0 `selfcheck: PASS`: PASS ffmpeg (h264_nvenc, h264_amf, h264_qsv, libx264), PASS adb
1.0.41, PASS receiver files, `INFO goggles: no device named 'NO-SUCH-DEVICE' is connected`. The plugged-in Goggles 3
was listed from the Windows device list (read only; no adb to it). G7 PASS. G8 (live gate on this installer) not run
here (no live runs in this stage).

CI on `2fe3a9d`: windows PASS, ubuntu FAIL (G4: 14 failed, all `tests/test_watchdog_sh.py`). Cause in the test
harness, not in the watchdog: the `sleep` stub sourced the hook with `. hook.sh "$t"`; dash (Ubuntu's `/bin/sh`)
ignores arguments to `.`, so every hook saw `$1 = 1`, the scripted world never changed and runs hit the tick limit.
Fix: `set -- "$t"` before `.` in `tests/watchdog_harness.py`. Reproduced here with Git's dash as watchdog and stub
shell: old harness 14 failed / 7 passed (the same 14 as CI), fixed harness 21 passed; with Git sh 21 passed.
Product code and the installer unchanged.

- Cost note (integration 02.12): most turns went to finding the build inputs (extracted ffmpeg in an old scratchpad).
  Cheaper: a durable ffmpeg path and the three build env vars in ENV.md.

## Gates after the gate-4 fix (defect A), 2026-12-02

Installer content is from `fd7cb20` (fix A `b3c8bd3`, `e933383`, `6bf679a`; texts `941110f`, `03c844e`); `739f492`
changes only `docs/releases/1.3.0.md` (not in the bundle). The old installer `4330746d...` is superseded and is not
the one to publish.

`python -X utf8 scripts/gates.py --base origin/main`: `gates: 7 run, 0 failed`. G1 PASS, G2 PASS (3.3 s), G3 PASS
(228.7 s, includes `window_closed`), G4 PASS `325 passed`, G5 PASS `All checks passed!`, G6 PASS 0 hard / 5 notices,
LINKS PASS 0 missing.

G7 on `739f492`: `scripts/build_onefile.ps1` via powershell.exe, `SHRAMKO_PY` = Store Python 3.11, `SHRAMKO_FFMPEG` =
the same ffmpeg (SHA-256 `ed8f66cb...62bc07`, extracted from 1.2.0; copy in this run's scratchpad `ff/ffmpeg.exe`),
`SHRAMKO_ADB_DIR=C:/dev/_tools/platform-tools`. `installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`,
53540724 bytes, SHA-256 `d04971d6ebbb8ffa5ff9cced828205aab3d6e39d208b15c27e09f063c781fe79`. Bundle 43 members;
`goggles-mods/dist` 8 files, each byte-equal to the source tree (SHA-256 compared via `CArchiveReader`).
`--version` -> `1.3.0` rc 0. `--selfcheck --goggles NO-SUCH-DEVICE` (fresh APPDATA, stdin closed) rc 0
`selfcheck: PASS`: PASS ffmpeg (h264_nvenc, h264_amf, h264_qsv, libx264), PASS adb 1.0.41, PASS receiver files,
`INFO goggles: no device named 'NO-SUCH-DEVICE' is connected`. No adb to a device, no program start against the
goggles. G7 PASS. G8 (fifth live check on this installer) not run here.

- Cost note (gate-4 integration): few turns; the ffmpeg was found by size under Temp. Cheaper still: a durable
  ffmpeg path in ENV.md.

## Gates after the gate-5 fixes (defects D and E), 2026-12-02

Installer content is from `d3d316d` (fix D `3c47ece`, keep-alive for the Mac launcher and the deploy CLI `7465c1b`,
QuickEdit off `6d35ef3`, rule E `bd8b9a3` + `e880a28`; texts `d3d316d`). The next commit changes only
`docs/releases/1.3.0.md` and this file (not in the bundle). The installers `4330746d...` and `d04971d6...` are
superseded and are not the one to publish.

`python -X utf8 scripts/gates.py --base origin/main` on `d3d316d`: `gates: 7 run, 0 failed`. G1 PASS (0.1 s),
G2 PASS (3.5 s), G3 PASS (228.2 s, includes `window_closed`), G4 PASS `354 passed`, G5 PASS `All checks passed!`,
G6 PASS 0 hard / 5 notices, LINKS PASS 0 missing.

G7 on `d3d316d`: `scripts/build_onefile.ps1` via powershell.exe, `SHRAMKO_PY` = Store Python 3.11, `SHRAMKO_FFMPEG` =
the same ffmpeg (SHA-256 `ed8f66cb...62bc07` re-verified, extracted from 1.2.0; copy in this run's scratchpad
`ff/ffmpeg.exe`), `SHRAMKO_ADB_DIR=C:/dev/_tools/platform-tools`.
`installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`, 53542201 bytes, SHA-256
`e386525f59aab46b44da2a7d1c34716b15326b625976d18c1d302c677ae7926f`. Bundle 43 members; `ffmpeg.exe` SHA-256 equal to
the source copy; `goggles-mods/dist` 8 files, each byte-equal to the source tree (SHA-256 via `CArchiveReader`).
`--version` -> `1.3.0` rc 0. `--selfcheck --goggles NO-SUCH-DEVICE` (fresh APPDATA, stdin closed) rc 0
`selfcheck: PASS`: PASS ffmpeg (h264_nvenc, h264_amf, h264_qsv, libx264), PASS adb 1.0.41, PASS receiver files,
`INFO goggles: no device named 'NO-SUCH-DEVICE' is connected`. No adb to a device, no program start against the
goggles. G7 PASS. G8 (sixth live check on this installer) not run here.

- Cost note (gate-5 integration): about 15 turns; most went to the text edits across five documents. The ffmpeg
  copy was still in the same scratchpad. Cheaper: one shared paragraph for the return times that the other docs link to.
