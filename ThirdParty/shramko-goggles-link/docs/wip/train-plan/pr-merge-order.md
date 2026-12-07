# Merge order: PR #13, the rest of PR #11, the rest of PR #12 (written 2026-12-02)

## Update 2026-12-03: lead decisions that replace parts of this plan

- Question 1 is decided (2026-12-02): the only Mac capture helper is `macos-native/sgl-capture` (in `main`). The base of the
  sender wiring is the SGLF path of PR #64 (mj-hwp): one option `--capture sck`, `SHRAMKO_SCK` for the helper path, macOS only,
  paired with `h264_videotoolbox`. Order: the sender part of #64, then #62, then what is left of #13. Where the sections
  below call PR #13 the base of the macOS capture, read #64.
- PR #72 (shkurdado-a) wires the same helper a second time (`--capture sgl`): not taken as a second path; it stays open
  until #64 lands, his live notes go to #64, and anything taken from it goes in under his name.
- PR #52 (guy111a, Linux X11) is merged through `intake/pr-52` after release 1.3.2; the Linux launcher gap of issue #69
  (one copy at a time, quick stop on SIGTERM) lands with it as an open item.
- PR #70 (LAP87): only the N3 version matrix is taken, into `docs/research/n3/`; the firmware encryption note stays in his fork.
- PR #73 (itamarbeer, Goggles 2 / Integra through goggles-bridge): `MERGE-AFTER-REWORK`; it becomes the base of the T4 bridge
  path after a staged guard (identity first), a refusal with more than one DJI device, and a hash-checked pin of goggles-bridge.

Plan for the lead, to run after release 1.3.0 (`train-1`, PR #43) is merged into `main`. Nothing here is
merged yet. Source of decisions: the intake journal ("Shramko Goggles Link — приём чужих PR (правила и
журнал)"), cited below as J-rules (section "Правила"), J-0112 (section "01.12.2026 вечер. Решение по
Mac-захвату"), J-later (the entries after it). State read on 2026-12-02: `train-1` = `4d7f73c`
(local, 13 commits ahead of `origin/train-1`), `origin/main` = `d62aec0`.

Out of scope, one line each: PR #50 (jonkers71, SwiftUI shell) stays a draft until a real adapter exists
(J-later, 02.12). PR #21 goes after #43.

## Status

- [x] Journal, train M plan, ownership table read
- [x] PR metadata, file lists, checks read (GitHub, read-only)
- [x] Trial merges against `train-1` in `C:/dev/ggl-intake` (merge-tree only)
- [x] Document written and committed

## PR #13 (kot-ezhva): base of the macOS capture

- Head `4d8cc0101943a2629a187022d3c93ffddff6aa14`, one commit, OPEN, not draft, base `main`,
  GitHub mergeable UNKNOWN, +349/-11 in 7 files. CI: "no checks reported".
- Already in `main`/`train-1`: nothing from this PR. CONTRIBUTORS lists kot-ezhva under "In progress".
- Files: `.gitignore` (`mac/bin/`), `eyepiece-pc/eyepiece_pc.py` (`find_sck()`, `sck` in
  `ALL_CAPTURES`/`CAPTURES` on darwin, `sck` branch in `encoder_command`, `scale_flags`, latency stats
  `stats['lat']`, `idle_flush` via `select` 2 ms, `--low-latency` / `SHRAMKO_LOW_LATENCY`),
  `mac/build_sck.sh`, `mac/menubar_app.py` (Homebrew on `PATH`), `mac/sck-h264/main.swift` (SCK +
  VideoToolbox, Annex-B to stdout), `mac/setup.sh` (builds the helper if `swiftc` exists),
  `orchestrator/deploy_goggles3.py` (`find_adb`: `/opt/homebrew/bin/adb`, `/usr/local/bin/adb`).
- Overlap with `train-1`: `train-1` changed `.gitignore`, `eyepiece-pc/eyepiece_pc.py`,
  `orchestrator/deploy_goggles3.py`, `mac/goggles_link_mac.py`. Trial merge `train-1` + `pr/13`:
  exit 1, conflicts in `.gitignore` and `eyepiece-pc/eyepiece_pc.py`; `deploy_goggles3.py` merges clean.
- Device safety: touches the adb lookup in `deploy_goggles3.py` (which adb binary runs against the
  goggles), so it needs the device-safety adversary. The new paths are added on every OS; on Windows they
  do not exist, so behaviour should not change (inferred), but J-0112 step 2 requires them under darwin
  only. The rest is Mac-only code (Swift helper, darwin branch of the sender) that we cannot run: no Mac.
  No USB, DUML, `/vendor`, SELinux or driver code.
- Security readings: analyst first pass "clean" (J-0112); adversary pass NOT done (J-0112, J-later
  01.12 #13 entry). Rules still require before any of its code runs or lands: the adversary pass on the
  full diff (J-rules 2, 3) and G6 on the integration branch; `mac/build_sck.sh` and `mac/setup.sh` are
  build paths, so the lead signs them off (00-common G6).
- Rework before merge (J-0112 "Граница кадра" and step 2, plus the 02.12 lead findings):
  1. Replace `idle_flush` (race: a large IDR split by a 2 ms pause) with SGLF records. `NativeDemuxer`
     (`eyepiece-pc/flvdemux.py`) and `macos-native/bench.sh` are already in `main` via PR #15, so what
     remains is the SGLF writer inside `main.swift` (format as in `macos-native/sgl-capture.swift`:
     `SGLF | u32 len | u8 flags | u64 time | AU`) and the `sck` branch reading through `NativeDemuxer`.
     Unit test: one IDR arriving in two chunks with a pause gives one AU (negative control on 4d8cc01).
  2. BT.709 explicitly: `main.swift` sets the SCK capture matrix (`cfg.colorMatrix`, line 240) but no
     VideoToolbox colour keys; set `kVTCompressionPropertyKey_ColorPrimaries`, `TransferFunction`,
     `YCbCrMatrix` = ITU_R_709_2 so the VUI carries them (jonkers71: VT writes no BT.709 without them).
  3. Never two IDR in a row: `encode()` forces a key by wall time (`ForceKeyFrame`, lines 117-121) while
     `MaxKeyFrameInterval`/`...Duration` (lines 102-103) also let VT insert its own; keep one keyframe
     source and skip the forced key when the previous output was an IDR. Add a check "no two consecutive
     IDR" to `validate.py` default mode (testable on Windows with a synthetic trace).
  4. SCK frame timestamp is not the capture time: `sgl-capture.swift:345` takes
     `CMSampleBufferGetPresentationTimeStamp`, which jonkers71 saw later than the frame's arrival. The
     SGLF time field written by the #13 helper is the host clock when the SCK callback receives the frame;
     document the field as "arrival time". t2-a's stale-frame rule (`t2-a-pipeline.md:124`) reads it.
  5. J-0112 step 2 list: 118-char latency line labelled "PC->goggles"; adb paths and `sck` choice under
     darwin only; `--low-latency` help per platform; cache `find_sck`; warning on non-integer
     `--keyint`/`--mbit`. Low-latency rate control default stays ON with the plain encoder fallback
     (J-0112 "Low-latency rate control"; confirmed J-later 02.12 #11 entry).
  6. Layout: helper stays at `mac/sck-h264/` (author's path) unless the lead picks otherwise (question 1).
- Authorship: merge commit, 4d8cc01 kept (maintainer_can_modify, J-0112 step 2); our commits carry
  `Co-authored-by` kot-ezhva, the SGLF writer also `Co-authored-by: JF-Belanger`; CONTRIBUTORS moves
  kot-ezhva from "In progress" to "Code on main".
- Tell the author: thanks, what changed and why (SGLF, BT.709, single IDR, time field), and the request
  from J-later 01.12 #13 entry: run the candidate on M4 / macOS 27.2 with `bench.sh` low-latency on/off
  and check colours; we tag them with file and SHA-256 (J-rules 10).

## PR #11 (jonkers71): the remainder

- Head `15899c4b73b94bdaa527bf614217b322b1fbfaa2` (3 commits, same head the intake used), OPEN, not
  draft, GitHub MERGEABLE against `main`, +1115/-34 in 11 files. CI: "no checks reported".
- Already in `main` (PR #16, merge `abf0569`): `3e45e60` (author jonkers71, `macos-native/validate.py`),
  `d7e24e7` (default-stream check, strict under `--rewritten`, `tests/test_validate_stream.py`),
  `6d2914f` CONTRIBUTORS. `intake/pr-11` holds exactly these three commits.
- Remains (list in `U:/Temp/goggles-video/intake/pr-11/integration.md`, "Deferred"): in
  `eyepiece-pc/eyepiece_pc.py` the `native_capture()` option checks before connecting, the select loop
  that notices a lost receiver, EOF flush, helper reaping with ordered socket shutdown, SIGTERM handling
  (helper only), `require_video_receiver` (INFO before STREAM), the `--telemetry-json` idea; helper stderr
  tail; `tests/test_native_backend.py` adapted to the #13 helper and SGLF (real-process tests
  `skipIf win32`); `eyepiece-pc/selftest.py` change; two lines over 120 chars. Not taken:
  `eyepiece-pc/macos/Capture.swift`, `LICENSE.suhocki`, `build.sh`, `NOTICE`/`THIRD_PARTY.md` edits that
  only serve `H264.swift`; `H264.swift` (SPS/slice rewrite) stays on his branch as the ready fix
  (J-0112 "Переписывание SPS"; J-later 02.12 #11: Zeyphers saw frame_num rejection on 1400).
- None of `require_video_receiver`, `telemetry`, `UsbTimeout` exist on `train-1` (git grep, 0 hits).
- Overlap with `train-1`: `eyepiece_pc.py`, `THIRD_PARTY.md`, `NOTICE`. Trial merge `train-1` + `pr/11`:
  exit 1, conflicts in `THIRD_PARTY.md` and `eyepiece-pc/eyepiece_pc.py`. The PR is not merged as is;
  parts are re-applied on top of #13 by us, so these conflicts only mark where the work goes.
- Device safety: `require_video_receiver` and the session lifecycle change what the sender sends over
  the Eyepiece socket and when it stops, in common code that runs on Windows. Needs the device-safety
  adversary and a live check on real goggles (G8). No DUML, `/vendor`, SELinux or driver code.
- Security readings: analyst "clean" (J-0112); adversary "clean" for the PR #16 part (J-later 01.12 #11
  merge entry). Not verified that this adversary pass covered the whole PR diff; require it on the
  re-applied commits before they run.
- Authorship: files taken as is with author jonkers71; re-applied code with
  `Co-authored-by: jonkers71 <48646705+jonkers71@users.noreply.github.com>`; extend his CONTRIBUTORS
  line. #11 is closed (not merged) with links to the commits (integration.md item 13).
- Tell the author: which lifecycle parts landed and where, `H264.swift` still on his branch as the fix if
  01.00.1600 shows decoder errors, invite `validate.py` and reconnect runs on his M1.

## PR #12 (JF-Belanger): the remainder

- Head `2b2b3dbfd4f3a223f33cef3866b1a7bde190f378` (8 commits), OPEN, not draft, GitHub CONFLICTING,
  +2961/-2566 in 47 files (makes the repo macOS-only). CI: "no checks reported".
- Already in `main` (PR #15, merge `2d84130`): `18849dd` author JF-Belanger
  (`macos-native/sgl-capture.swift`, `build.sh`, `bench.sh`, `eyepiece-pc/flvdemux.py`), `0e60f91`
  (11 demux tests), `eb343ad`, `0b874b9`. `intake/pr-12` holds those commits.
- Remains for this plan (J-0112 step 4): `UsbTimeout` and `_is_timeout` in `orchestrator/goggles_usb.py`
  with a test, for Windows and Linux too (Zeyphers' libusb errno 60, J-later 02.12 #10); selftest checks
  `malformed` and `refs==1` in `eyepiece-pc/selftest.py`; the latency line (J-later 01.12 #12 entry).
  Goes elsewhere: `FlvDemuxer` on Windows to t2-a; `orchestrator/macusb.py`, GUI `Backend`,
  `packaging/macos/notarize_and_dmg.command` to train M (m-a). Not taken: Windows removal, fork
  README/SECURITY/NOTICE/CITATION, foreign DMG link, deletion of `AGENTS.md`/`AGENT_SETUP.md`/`llms.txt`
  (J-rules 2 finding), `Install.command` with unpinned downloads.
- Overlap and trial merge `train-1` + `pr/12`: exit 1, 17 conflicted files including `AGENTS.md`,
  `AGENT_SETUP.md`, `llms.txt`, `docs/STATUS.md` (modify/delete), `.gitignore`, `README.md`, `SECURITY.md`,
  `docs/warnings.md`, `eyepiece-pc/eyepiece_pc.py`, `eyepiece-pc/selftest.py`, `macos-native/build.sh`
  (add/add), `orchestrator/deploy_goggles3.py`, `orchestrator/goggles_usb.py`, `orchestrator/winpnp.py`,
  `packaging/ShramkoGogglesLink-Setup.spec`, `scripts/simulate_waiting.py`, `shramko_goggles_link.py`.
  The PR can never merge as is; the remaining hunks are re-applied by hand on `goggles_usb.py` and
  `selftest.py` of `main`.
- Device safety: `goggles_usb.py` is the USB transport used on Windows; a timeout class changes how a
  stalled transfer is reported and handled. Needs the device-safety adversary and G8 on real goggles.
- Security readings: analyst "clean" (J-0112); adversary "clean, Windows unchanged" for the PR #15 part
  (J-later 01.12 #12 entry). Same gap as #11: require the adversary on the re-applied hunks.
- Authorship: commits with author JF-Belanger where hunks are taken as is, otherwise `Co-authored-by`;
  CONTRIBUTORS line extended. #12 closed with thanks and links after the M and t2-a parts also land
  (J-later 01.12 #12 entry), so it stays open after this plan.
- Tell the author: the timeout and selftest checks landed for all platforms, macusb and notarization
  follow in the macOS package line; invite him to run the candidate on M4 Pro (already agreed, J-later).

## Order

1. PR #43 into `main` (precondition, J-0112 step 1). Then refresh `C:/dev/ggl-intake` refs.
2. PR #13 integration. Reason: base of the Mac design; #11 lifecycle and SGLF tests depend on its
   helper and `sck` path. Branch the PR head, merge `main` into it (resolves `.gitignore`,
   `eyepiece_pc.py`), add rework 1-5 as separate commits, merge the PR with a merge commit. Verify:
   adversary on full diff; `scripts/gates.py` (G1-G6); a test that the Windows `encoder_command` /
   `CAPTURES` output is unchanged; frame-boundary test NEG OK; G8 not needed if the adversary confirms
   Windows paths unchanged (inferred). Then call kot-ezhva, JF-Belanger, jonkers71 to run it (J-rules 10).
3. PR #12 remainder (`UsbTimeout`, selftest checks). Reason: small, independent of the Mac path, but
   touches the Windows USB transport.
4. PR #11 remainder on top of step 2. Reason: needs `sck` + SGLF and the 1.3.0 `session()`.
   Steps 3 and 4 can be stacked on one intake branch and share one `scripts/gates.py` run at its top and
   one G8 live run on real goggles; they merge as two PRs in this order. Verify after each merge: G1-G6
   on `main`; after both: G8 checklist on Goggles 3, then Mac testers on a candidate.
5. Close #11 with links; leave #12 open for t2-a and train M parts; then `train-m` can be cut
   (00-common "Release order (train M)" step 1).

## Lead decision, 2026-12-02 (tenth lead chat): one Mac capture helper

Question 1 is decided against its default below. The only runtime Mac capture helper is
`macos-native/sgl-capture` (already in `main`). Reasons: two independent pull requests that arrived after
this document was written, #62 (IIIEBA) and #64 (mj-hwp), both wire that helper into the sender, and #64
reports a live run on Goggles 3; a second Swift helper for the same task would break J-rules 4.
`mac/sck-h264/` of PR #13 is not merged. From #13 we take its latency measurement, `--low-latency` and
the adb lookup paths, with the author's credit. Step 2 of "Order" changes accordingly: the base of the
Mac capture is the sender wiring of `sgl-capture` (which of #62 and #64 is the base, and one option name
for it, is decided after the #64 intake report `review-t2/pr64-intake.md`), then the parts of #13, then
the remainders of #12 and #11. Questions 2 and 3 keep their defaults.

## Open questions for the lead

1. Helper layout: `mac/sck-h264/` (#13) next to `macos-native/sgl-capture.swift` (#12) means two Swift
   helpers for one task (J-rules 4). Default: #13's helper is the only runtime path and stays in
   `mac/sck-h264/`; `sgl-capture.swift` stays as the bench/reference until m-a removes or merges it.
2. Merge `main` into the #13 branch (no force push, 4d8cc01 SHA kept) vs rebase (J-0112 says rebase;
   that needs a force push to the author's fork). Default: merge `main` into the branch.
3. Merge #13 before any macOS CI exists (`macos.yml` comes with train M), Swift never compiled by us.
   Default: merge; `setup.sh` falls back to avfoundation if the build fails, and authors test after.

## Not verified

- Whether the Swift code of #13 compiles or runs with the rework: no Mac, no macOS CI yet.
- Whether earlier adversary passes on #11 and #12 read the full PR diffs or only the taken files.
- PR descriptions and comments were not re-read for text addressed to AI agents in this pass; the journal
  records none except the hidden "PRIVATE DRAFT" note in #11 (author's own marker, not an instruction).
- Exact `selftest.py` and latency hunks of #12 still apply to `train-1` code: read by grep only.
- That `sgl-capture.swift` is not wired into the sender on `train-1`: inferred from zero hits of `'sck'`.
- Windows behaviour of the #13 `find_adb` paths: inferred from reading, not run.

## Cost notes

- 2026-12-02 planner: most turns went to locating what is already in `main` versus each PR; a brief that
  named the intake `integration.md` and the PR #15/#16 merge SHAs up front would have saved two reads.
