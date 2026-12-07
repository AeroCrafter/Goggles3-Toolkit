# M-A macOS package: build and self-check on GitHub-hosted macOS runners

Branch `m-a-build-ci` from `main` after 1.3.0 is merged and the macOS capture intake (PR #13 as the
base, SGLF framing from PR #12, lifecycle parts of PR #11; decision of 2026-12-01 in the PR intake
journal) has landed in `main`. Read `00-common.md` first (train M contracts 11-13).
Train M runs parallel to trains 2-5 because its files are different. Nobody on the team has a Mac: this
lane's CI is our own check, and the testers loop (m-c) is the only check on real goggles.

## What exists (origin/main, 2026-12-01)

| What | Where |
|---|---|
| Native capture helper (ScreenCaptureKit + VideoToolbox, SGLF records), author JF-Belanger | `macos-native/sgl-capture.swift`, `build.sh` (swiftc, target `<arch>-apple-macos13.0`), `bench.sh` |
| Stream validator from PR #11 (jonkers71), strict mode under `--rewritten` | `macos-native/validate.py`; `tests/test_validate_stream.py` |
| SGLF / FLV demux | `eyepiece-pc/flvdemux.py` `NativeDemuxer` (104); `tests/test_flvdemux.py` |
| Mac port of PR #8 (deanpayne-rgb): own launcher, menubar app, venv setup via Homebrew | `mac/goggles_link_mac.py` `main` (76), `mac/menubar_app.py`, `mac/setup.sh`, `mac/selftest_mac.sh`, `mac/Goggles.app` (a shell script that runs the repo's `.venv-gui`; not a package) |
| Sender capture choice on darwin | `eyepiece-pc/eyepiece_pc.py` `CAPTURES` (48: `avfoundation`), `encoder_command` (avfoundation branch ~140); the PR #13 integration adds `sck` |
| Common launcher with the train-1 guards (device profiles, first-run consent, notices, stop hook) | `shramko_goggles_link.py` |
| CI today | `.github/workflows/ci.yml`: matrix `ubuntu-24.04`, `windows-2022`, gates G1-G4, G6 |

Safety finding for this lane: `mac/goggles_link_mac.py` calls `goggles_usb` and `deploy_goggles3`
directly and skips the launcher's device-profile gate, first-run consent and stop hook, and
`mac/setup.sh`, `mac/Goggles.app` and `mac/menubar_app.py` reach it. Decision (this plan, not left to
the lane): `goggles_link_mac.py` becomes a thin wrapper that calls the launcher's `main` (its own USB
and deploy code is deleted); every entry under `mac/**` reaches a goggles write only through the
launcher; `mac/debug_usb.py` keeps only read-only descriptor listing (no DUML) or is deleted (stage 2).

## Stages

1. **Workflow** (by spec). New `.github/workflows/macos.yml` (own file: `ci.yml` is not touched),
   triggers: pull requests touching `mac/**`, `macos-native/**`, `eyepiece-pc/**`, `orchestrator/**`,
   `shramko_goggles_link.py`, `packaging/macos/**`; manual `workflow_dispatch` with input `rc` (makes a
   release candidate). Jobs per arch: `arm64` on `macos-14` (or the current arm64 label), `x86_64` on the
   newest Intel label GitHub still offers; if none is offered, build x86_64 on arm64 with
   `-target x86_64-apple-macos13.0` and PyInstaller `--target-arch x86_64`, and mark its self-check
   "ran under Rosetta" (or "not run" if Rosetta is absent on the image). Pinned actions by commit SHA,
   `permissions: contents: read`, no secrets used, no `curl | sh`.
   Fork pull requests run the PR's own copy of `macos.yml`, `build.sh` and `deps.lock`, so those paths
   get owners and a scan rule: new `.github/CODEOWNERS` puts the lead on `.github/**`, `packaging/**`,
   `macos-native/build.sh`, `packaging/macos/deps.lock`; `scan_injection.py` (G6) reports any edit to
   those paths as a hard notice that needs the lead's sign-off line (same mechanism as agent-steering
   files). The repo settings "require approval for fork PR workflows (all outside contributors)" and
   "require review from code owners" on `main` are a lead checklist item in m-c's
   `docs/testers/README.md`; RCs are built only from `main` commits.
   Ready: `actionlint` clean (run in the job); `tests/test_workflow_rules.py` on every file under
   `.github/workflows/`: a planted `curl ... | sh` line in a copy of the workflow makes G6 report it;
   every `uses:` is pinned to a 40-hex SHA; `permissions: contents: read` at top level; no
   `pull_request_target`; no `secrets.` reference; CODEOWNERS covers the four paths.
   `tests/test_scan_injection.py`: a diff touching `packaging/macos/deps.lock` -> hard notice; with the
   lead's sign-off line -> passes.
2. **One entry point** (by spec, decision above). The package entry `packaging/macos/entry.py` runs
   the launcher's `main` from `shramko_goggles_link.py` (all train-1 guards, `notices`, `--uninstall`,
   `--selfcheck`; the launcher itself is not edited in M) with the macOS USB layer (stage 2b).
   `mac/goggles_link_mac.py` becomes a thin wrapper that calls the launcher's `main`; the menubar app
   (`menubar_app.py`) starts the launcher as a child process and shows its lines; the script inside
   `mac/Goggles.app` and the run line of `mac/setup.sh` start the launcher (or the wrapper), nothing else.
   Ready: `tests/test_mac_entry.py` (runs on every OS, imports and text only): for each entry
   (`packaging/macos/entry.py`, `mac/goggles_link_mac.py`, `mac/menubar_app.py`, the script in
   `mac/Goggles.app`, `mac/setup.sh`'s run line) deploy is reached only through the launcher's main
   with the first-run consent and device-profile gate in its path (a fake device_profiles that refuses
   -> nothing deployed); fails if any module under `mac/**` or `packaging/macos/**` imports
   `deploy_goggles3` or calls `goggles_usb`'s DUML functions directly.
2b. **macOS USB identity** (think, rules 2-3). `orchestrator/usb_identity_darwin.py` (new, m-a):
   the model from USB descriptors (vendor/product, interface layout, product string, bcdDevice) before
   any DUML packet; every open selects by libusb bus number + port path, never "first 2ca3:0020".
   `macusb` from PR #12 is foreign code: m-a owns its file in M and routes it through this module.
   The lead's pre-commit on `train-m` adds the one darwin call into it.
   Ready: `tests/test_mac_usb_identity.py` with a fake libusb holding two `2ca3:0020` devices (a zv902
   Goggles 3 descriptor and an Integra-shaped one): the Integra gets at most the `00/ff` identity
   request and nothing else, no `0x60-0x6F` scan and no `enable_plan` packet reaches it; the Goggles 3
   open selects by its bus/port. Negative control against the PR #12 `macusb` code as landed in the M
   base (must print `NEG OK`).
3. **Package** (by spec). New `packaging/macos/ShramkoGogglesLink-mac.spec` (PyInstaller, `.app`
   bundle, `CFBundleIdentifier` `eu.flyreelstudio.shramko.goggles`, `CFBundleShortVersionString` = the
   macOS package version, `NSScreenCaptureUsageDescription` text), bundled: Python, pyusb, libusb dylib,
   `sgl-capture` built by `macos-native/build.sh` for the job's arch, ffmpeg and adb as pinned
   downloads (URL + SHA-256 in `packaging/macos/deps.lock`, a mismatch fails the job), the receiver files
   checked against `goggles-mods/dist/SHA256SUMS.txt`, `packaging/licenses/**` plus the ffmpeg and adb
   licences for the macOS builds. Ad-hoc signature (`codesign -s -`, needed for arm64 binaries to start);
   no Apple Developer ID (owner decision pending, default unsigned). Archive with `ditto -c -k
   --keepParent` (keeps the signature): `ShramkoGogglesLink-macOS-<version>-<arch>.zip`. The job writes
   `rc-manifest.json`: file name, bytes, SHA-256, package version, core version and commit, runner image
   name and version, Xcode and Swift versions, ffmpeg and adb versions with their SHA-256.
   Ready: `tests/test_mac_package_name.py`: name and manifest built from a version and an arch; a
   version not matching `<major>.<minor>.<patch>` is refused, and a candidate number never appears in
   the zip name; `deps.lock` entries all have a 64-hex SHA-256.
4. **Self-check on the runner** (by spec). On the built `.app`, not on the source tree:
   `--version` (prints `Shramko Goggles Link macOS <pkg version> (core <core version>, <commit>)`),
   `--selfcheck` (no device: exit code for "no goggles" = 3, distinct from failure)
   (both come from m-a's `packaging/macos/entry.py`: it prints the version line itself and maps the
   launcher's selfcheck result plus an empty DJI device list to 3; the launcher keeps PASS/FAIL), the unit tests
   (G4) and G1, G3 from the source tree, G2 sender self-test with the bundled ffmpeg on the test source:
   `--encoder h264_videotoolbox` and, separately, `libx264`; `sgl-capture --check-options` (option
   parsing only); `macos-native/validate.py` on a committed recorded SGLF stream; `codesign --verify`;
   `spctl --assess` result recorded (expected: rejected, unsigned); quarantine simulation: `xattr -w
   com.apple.quarantine` on a copy and record what `spctl` says. All outputs uploaded as the job's log
   artifact.
   Ready: the job fails if any of those fails, except `h264_videotoolbox` on a runner without a hardware
   encoder (VMs may lack it): then the line says `videotoolbox: not available on this runner` and the
   release candidate's notes list it under "not checked by CI".
5. **Release candidate artifact** (by spec, contract 12). `workflow_dispatch rc=true version=<x.y.z>`
   on a commit of `main`: the package carries the final version `<x.y.z>` inside (so the tested file is
   the published file, m-c stage 4); the candidate number (run number) is only in the artifact name
   `rc-macos-<x.y.z>-<n>` and in the manifest field `candidate`. Two zips and their manifests,
   retention 30 days. The job summary prints the SHA-256 of each zip (testers compare
   it) and the m-c report link. No GitHub release, no tag, no upload anywhere else.
   Ready: a dry run on a fork or on a branch of this repo by the lead (pushing is lead-only) produces
   the artifact; the summary SHA-256 equals `shasum -a 256` of the downloaded zip (lead checks on Windows
   with `certutil -hashfile`).
6. **macOS user text** (by spec). `mac/README.md` "Install the package" (download from the site, unzip,
   first open: on macOS 15 and newer Control-click > Open no longer bypasses the warning; System
   Settings > Privacy & Security > Open Anyway; Screen Recording permission for the app; what to do when
   the permission was denied), and "Build it yourself" (`setup.sh` path kept for developers; after
   stage 2 it starts the common launcher with all guards, proven by `test_mac_entry.py`). The site
   page (m-b) links this text.
   Ready: `tests/test_mac_readme.py`: the README names the exact package name pattern and the
   Privacy & Security path; fails if it tells users to run `sudo` or `curl | sh`.

## What the hosted runners cannot check, and who checks it

| Not checkable on a GitHub-hosted macOS runner | Why | Who checks |
|---|---|---|
| Screen capture of a real desktop (ScreenCaptureKit, avfoundation) | needs the user's Screen Recording permission (TCC); a hosted VM has no prompt to answer | m-c testers, report item "picture in the goggles" |
| Goggles over USB: identity, deploy, stream, `--uninstall`, stop hook | no USB devices on hosted runners | m-c testers with Goggles 3 |
| VideoToolbox hardware encoder output the goggles accept (firmware 01.00.1300/1500/1600) | runner may have no hardware encoder; no goggles decoder | m-c testers; `validate.py` on their recorded stream |
| Low-latency rate control default (on in PR #13, off in PR #12; field data conflict) | needs real M-series Macs | A/B with `bench.sh` by kot-ezhva (M4) and JF-Belanger (M4 Pro), m-c |
| Gatekeeper first open of the unsigned app on a fresh user account | runner is not a fresh, quarantined user download | m-c testers, report item "first open" |
| Menubar app behaviour, sleep/wake, display off, lid closed | no logged-in GUI session | m-c testers |
| Colours (VUI range) in the goggles | no goggles | m-c testers (kot-ezhva asked for it) |
| x86_64 package on a real Intel Mac | possibly no Intel runner; Rosetta is not a real Intel Mac | m-c tester with an Intel Mac, else "arm64 only" on the site |

## Negative control

`python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-goggles-link --ref <M base> --files mac/goggles_link_mac.py -- python -X utf8 -m pytest -q tests/test_mac_entry.py`
must print `NEG OK` (the base entry deploys without the gate). Stage 2b: the same command with
`--files orchestrator/macusb.py orchestrator/goggles_usb.py -- ... tests/test_mac_usb_identity.py`. New packaging modules: import failure on
the base plus the behaviour assertion named in the stage.

## Live gate items

No live goggles run by the team (no Mac). The gate of this lane is the green `macos.yml` run on the
release candidate commit, with the job summary and manifest attached to the m-c tester request.

## Needs the owner or a contributor

- Owner: Apple Developer ID and notarization (99 USD a year): default unsigned + the README text.
- Contributors: the testers (m-c). PR #12's `notarize_and_dmg.command` waits for the owner's decision.

## Status
- [ ] 1 workflow + CODEOWNERS  - [ ] 2 one entry point  - [ ] 2b macOS USB identity  - [ ] 3 package  - [ ] 4 self-check  - [ ] 5 RC artifact  - [ ] 6 user text

### Lead 22, 2026-12-04: owner's decision (beta package today) replaces "no publication without a tester's report"

Re-check of "What exists" against `origin/main` = `82e70b0` (1.4.0 + merged PRs up to #126):
- `mac/`: same files as on 2026-12-01 (`goggles_link_mac.py` 150 lines, `menubar_app.py`, `setup.sh`,
  `Goggles.app`, `selftest_mac.sh`, `debug_usb.py`, README, HANDOFF). Since then only `debug_usb.py`
  changed (9efdd99, 5235413, e370c31: no handshake to non-Goggles 3, names every DJI device).
- `macos-native/`: as listed, plus `vtbench.swift`, `bench-vt.py`, `BENCHMARK.md` (4e3686f). The plan's line
  "the PR #13 integration adds `sck`" did NOT land: `eyepiece_pc.CAPTURES` on darwin is `['avfoundation']`
  only, nothing calls `sgl-capture`. So the package needs no Swift build; capture is ffmpeg avfoundation.
- `packaging/`: Windows spec only, no `packaging/macos/`. `.github/workflows/`: `ci.yml` only (actions by tag,
  not SHA). No CODEOWNERS.
- Open PR #118 (K5ST3N, `stop_receiver` lifecycle on macOS/Linux hard exits) touches `orchestrator/` stop
  path and the mac entry's exit; this lane does not edit `orchestrator/` or `mac/`, so no textual overlap.
  When #118 lands the package picks it up at the next build.

Stage A (answers by reading code on `82e70b0`):
1. What people run today: `bash mac/setup.sh` (Homebrew libusb, ffmpeg, android-platform-tools; `.venv`
   with pyusb; `.venv-gui` with pyobjc), then either `mac/Goggles.app` (shell script -> `.venv-gui` python
   -> `mac/menubar_app.py`, which spawns `.venv/bin/python mac/goggles_link_mac.py --source <s> --no-restore
   [--zoom z]`) or the CLI `.venv/bin/python mac/goggles_link_mac.py [--detect | --source test --zoom 1.5]`
   (mac/README.md 29-60). The real work is always `mac/goggles_link_mac.py main()`.
2. Model refusal: still NOT through the launcher (no consent, no start notice, no stop hook), but the
   Goggles-3-only guards are in the shared layers it calls, before anything that changes the device:
   `goggles_usb.Goggles.enable()` sends the enable plan only on a link classified `zv902` (others get the
   identity request only) and re-checks the handshake id with `device_profiles...service_mode_allowed`;
   `deploy_goggles3.Adb.find_goggles()` binds only a serial whose `getprop ro.product.device` is `e3t_zv902`
   (so `already_deployed`/`online()` never adopt another model); `deploy_goggles3.deploy()` calls
   `model_gate(adb)` as its first device command (VendorRefused for anything but `e3t_zv902`, before
   SELinux or `/vendor`). Verdict: the owner's hard condition holds on main; stage 2 skipped (see B).
   Weak spots, no device-changing write: `menubar_app.py` Stop runs `adb shell touch
   /data/local/tmp/fb_stop` without a serial (not in the beta package, which is CLI only); `goggles_link_mac`
   lacks first-run consent and the launcher's stop hook (open, stage 2 later).
3. Clean-Mac contents: Python runtime + pyusb (PyInstaller, pinned `pyinstaller==6.22.3`, `pyusb==1.2.1`);
   libusb dylib (Homebrew bottle on the runner, version and SHA-256 printed, NOT pinned: open); ffmpeg 9.1
   static GPL build by martin-riedl.de (libx264, videotoolbox, avfoundation) and adb from Google
   platform-tools r37.0.1 darwin, both downloaded with URL + SHA-256 in `packaging/macos/deps.lock`
   (SHA-256 equal to the publisher's `.sha256` files, checked 2026-12-04); receiver files from
   `goggles-mods/dist` (repo-built, checked against SHA256SUMS.txt by `verify_dist()` in `--selfcheck`).
   `sgl-capture` not needed (not wired).

B. Skipped: the guard is there (A2). The beta entry `packaging/macos/entry.py` delegates to
   `mac/goggles_link_mac.main()` unchanged (the code people confirmed) and only adds `--version`/`--selfcheck`.
C. See checklist line "C" below.

- [x] C beta: `.github/workflows/macos.yml` (push to `m-a-build-ci` + `workflow_dispatch`; arm64 on `macos-15`,
  x86_64 on `macos-15-intel` (label from GitHub docs, not seen run yet); actions pinned by SHA; contents: read),
  `packaging/macos/` (`entry.py`, `pkgmeta.py`, `fetch_deps.py`, `deps.lock`, `ShramkoGogglesLink-mac.spec`),
  `tests/test_mac_package.py` (31 tests; with the two mac debug_usb files 45 passed on Windows; NEG OK by import
  failure on origin/main; ruff clean). The job runs the BUILT file unzipped from the zip: `--version`
  (line must match), `--selfcheck` (must exit 3: ffmpeg encoders libx264 + h264_videotoolbox + avfoundation,
  `adb version`, receiver SHA256SUMS, libusb loads, DJI device list empty), `codesign --verify`, `lipo` arch,
  sender self-test with the bundled ffmpeg (libx264 must pass; videotoolbox line only), mac unit tests, size +
  SHA-256 into the job summary, artifact 30 days. Package = onedir CLI folder `ShramkoGogglesLink/`
  (`shramko-goggles-link`), not an `.app`; version = core version (1.4.0).
  `git diff origin/main --stat -- orchestrator eyepiece-pc shramko_goggles_link.py`: empty.
  When this lands on main, the trigger `branches: [m-a-build-ci]` (pinned by the test) must change.
  Pushed head sha: `a583e4a8b7dd28d6f82aef17aa59c0abb58af545` (CI run of `macos.yml` on it not yet seen). This
  status commit is local only (pushing it would start a second macOS run for a text change).

Open for later stages (not built now): CODEOWNERS, `scan_injection` rule on `packaging/macos/**` and
workflows, tester gate / "checked on goggles by <login>" mark, consent + stop hook through the launcher
(stage 2), USB identity by bus/port (2b), libusb pin, `.app` bundle + Screen Recording text, RC rules (5),
README "Install the package" (6).

### Stage D (lead 29, 2026-12-05): candidate from main + signing fix (issue #153)

Brief: `C:/dev/ggl-wt/review-29/brief-mac-candidate.md`. Cause (#153, Zeyphers; jonkers71 in Discussion #10):
PyInstaller signs `Python.framework/Versions/3.13/Python` as a bundle in its cache and copies only the binary,
so the zip had no `_CodeSignature/CodeResources`; CI verified only the main program.

- [x] D-a merge `origin/main` (`8a0c620`, #64 SCK sender) into `m-a-build-ci`: merge `689b4c6`, no conflicts.
  `--capture sck` needs `macos-native/sgl-capture`, which the package does not bundle (opt-in only; default capture
  stays avfoundation): not built here.
- [x] D-b `packaging/macos/codesign_tree.py`: `sign` = ad hoc, inside-out (loose Mach-O deepest first, each
  framework `Versions/<v>` deepest first, main program last; no `--deep`; symlinks untouched); `verify` =
  `codesign --verify --strict --verbose=2` on every Mach-O, every framework version and framework folder, main;
  exit 1 on any failure, on an empty folder or a missing `--require Python.framework`. `macos.yml`: records verify
  on the raw PyInstaller output (not gating), re-signs before `ditto`, verifies the unzipped package (gating), and
  a negative-control step removes the framework `_CodeSignature` from a copy and requires verify exit 1 naming
  Python.framework.
- [x] D-c local (venv313, Windows): `tests/test_mac_package.py tests/test_mac_codesign.py tests/test_mac_debug_usb.py
  tests/test_mac_debug_usb_adv.py` 55 passed; ruff clean. NEG OK twice (codesign_tree + workflow vs `ab43b86`; workflow
  alone, `-k workflow`). Main's `tests/test_mac_debug_usb*.py` failed alone after 740c3b6 (17 failed: the fake `usb`
  had no `usb.backend.libusb1`); test-only fix `fake_libusb1_backend` in the fakes, mac code untouched.
- [x] D-d pushed `f924a55`; `macos.yml` run https://github.com/AndriiShramko/shramko-goggles-link/actions/runs/47536740467
  success, both jobs (arm64 `macos-15`, x86_64 `macos-15-intel`), first try.
- [x] D-e both arches: raw PyInstaller output verify exit 1 (`_internal/Python.framework` and `Versions/3.13`: "code has
  no resources but signature indicates they must be present", the #153 message); sign 51 items inside-out; verify of
  the unzipped package 52 checked, 0 failed, `Versions/3.13/_CodeSignature/CodeResources` present; NEG step "NEG OK:
  1 framework seal(s) removed; the verify failed (exit 1)" ("invalid resource directory"); `--version` = `Shramko
  Goggles Link macOS 1.6.0 (core 1.6.0, f924a55)`; `--selfcheck` exit 3 (ffmpeg 9.1, adb 1.0.41, 7 receiver files
  match, libusb loads); mac unit tests 55 passed; videotoolbox self-test passed on arm64, not available on x86_64.
  Zips (CI's `shasum`): `ShramkoGogglesLink-macOS-1.6.0-arm64.zip` 42473817 bytes
  `b88aff027efaa7a0db7634d4c204f7c31ba3cdc0c58e95a3e1b4948ed04ade2b`; `ShramkoGogglesLink-macOS-1.6.0-x86_64.zip`
  47980123 bytes `7de336620485afe26b9d079097795e2aeaae2bedae109511ddb6dd1669bb7e3d`. Artifacts 30 days.
  Downloaded both artifacts on this PC (`gh run download`): sizes and `sha256sum` equal the CI lines above; the
  arm64 zip holds `ShramkoGogglesLink/_internal/Python.framework/Versions/3.13/_CodeSignature/CodeResources`.
  Not verified: Gatekeeper first open of the quarantined download on a real Mac and the goggles run (testers);
  the download page keeps the `xattr` workaround until a tester confirms. Nothing posted to #153 / Discussion #10.

## Cost notes
- 2026-12-04 lead 22 stage A+C: most turns went to locating pinnable macOS ffmpeg/adb builds and their SHA-256 (3 calls); a prepared deps list (URL + SHA) in the brief would save them. Stage A guard check was cheap via docs/agent-map.md entries.
- 2026-12-05 lead 29 stage D: most turns went to main's `tests/test_mac_debug_usb*.py` failing alone after the merge (fake `usb` without `usb.backend`, 3 bisect calls) and to a YAML step name cut at ` #153` (a plain-scalar comment); running the CI's own test file list right after a merge and never putting ` #` in a step name would save them.
