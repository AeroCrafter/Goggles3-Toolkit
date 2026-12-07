# Train 3 (after 1.4.0): common contracts (written 2026-12-03)

Base: `main` = `79be78b` (1.4.0 released). Written by the planner of lead chat 18 from three reviewed plans in
`C:/dev/ggl-wt/review-t2/` (`sim17-diagnosis.md`, `h8-plan.md` + `h8-adversary.md`, `fb17-plan.md`) and the brief
`C:/dev/ggl-wt/review-18/brief18-train3-plan.md`. Rules, gates and device-safety rules of `00-common.md` hold in full;
this file adds only what is new for train 3. Not to be confused with the outline "T3" of `00-common.md` (desktop
window, 1.5.0) and its `t3-ui-feedback-about.md`: the window waits; this train takes the console part of feedback.

## Lanes

| Lane | Theme | Source | Device-safety weight |
|---|---|---|---|
| `t3-a-web360` | 360 video from the DeoVR site and YouTube with head tracking | planned by another agent (`brief18-web360.md`); its plan file adds its rows here | to be set by its plan |
| `t3-b-shown-guard` | The picture stops after it was confirmed; the program notices and gives the goggles back (#76) | sim17-diagnosis "Protection lane" | high: ends streams; stage 3 changes a pushed goggles script (gated) |
| `t3-c-h8-read` | At a refused first upload the program reads and logs read-only facts (#71, #79, #85, #87) | h8-plan stage 1 + adversary A1-A8 | high: new commands to goggles (read only, adversary `SHIP`) |
| `t3-d-feedback` | Report a problem from the program, console (R43); owns the launcher for train 3 | fb17-plan stage 1 | medium: end-state reads (adversary stage d1a first) |
| `t3-e-small` | Selfcheck on a refused model, `classify_usb` name and layout, `mac/debug_usb.py`, `--bridge-seconds`, three leftovers | brief list | item 2 high (handshake decision) |

Up to 3 code lanes at a time (`00-common.md`). Suggested waves: wave 1 t3-b, t3-c, t3-e; wave 2 t3-d (d0 can start as
soon as t3-b stage 1 and t3-c S1-d have their exception and text constants committed), t3-a.

## File ownership (one owner per file; other lanes write requests)

| File | Owner | Requests from |
|---|---|---|
| `eyepiece-pc/eyepiece_pc.py` | t3-b | t3-d: none (parses lines as they are; contract C1); t3-a: through its plan, to t3-b or after t3-b's merge with the lead's row |
| `orchestrator/deadman.py` | t3-b | - |
| `goggles-mods/dist/natartos_watchdog.sh` + its `SHA256SUMS.txt` line (t3-b stage 3 only, gated) | t3-b | - |
| `orchestrator/deploy_goggles3.py` (all of it in train 3) | t3-c | t3-b R-b2 (`stuck` state, after t3-b stage 3) |
| `tests/fake_adb.py` (refusal answers only) | t3-c | others: request to t3-c |
| `shramko_goggles_link.py` (all of it in train 3) | t3-d | t3-b R-b1, t3-c R-c1, t3-e R-e1 and R-e4; t3-a through its plan |
| `orchestrator/feedback.py`, `orchestrator/foreground.py`, `eyepiece-pc/timeline.py` (new) | t3-d | - |
| site repo `C:/dev/shramko-drony-bydgoszcz`: `api/server.py` (app-report handler, schema, limits), `api/tests/smoke.py`, `tools/reports/pull.py`, privacy page | t3-d | train M lane m-b (not started) rebases on it |
| `orchestrator/device_profiles.py` | t3-e | - |
| `mac/debug_usb.py`, `tests/test_mac_debug_usb_adv.py` (after PR #100 is merged) | t3-e | - |
| `eyepiece-pc/vr360/**` and new 360 web files | t3-a (its plan names them) | - |
| tests named in each lane file | that lane | - |
| `docs/wip/train-plan/t3-*.md` | its lane (`t3-00-common.md`: lead) | - |
| `__version__`, `goggles-release.json`, release notes, `CONTRIBUTORS.md`, `docs/FAQ.md`, `docs/agent-map.md`, `tests/conftest.py`, `.github/**` | lead only | - |

Not touched in train 3: `orchestrator/goggles_usb.py`, `orchestrator/winpnp.py`, `orchestrator/duml.py` (read only;
a change found by t3-e 2a goes to the lead), `eyepiece-pc/autotune.py`, `gpu_probe.py` (read only), `goggles-mods/**`
except the gated watchdog line above, `packaging/**`, `macos-native/**`.

## Contracts between lanes

- C1 (t3-b -> t3-d): the sender's stats line format (`eyepiece_pc.py` 1712-1715) does not change; t3-b's new line
  starts with `picture stopped:`; `PictureStopped` is a subclass of `StreamError`.
- C2 (t3-c -> t3-d): `TmpRefused(RuntimeError)` carries the summary; texts `TMP_REFUSED_TEXT` and
  `UNINSTALL_TMP_REFUSED_TEXT` live in `deploy_goggles3.py`; the H8 block goes to the run log under
  `goggles read-only facts (H8)`, so a feedback report carries it in group 1 with no extra code.
- C3 (t3-e -> t3-d): the selfcheck spec of t3-e item 1 is the test expectation of `test_selfcheck_refused_model.py`.
- C4: no lane sends anything to the goggles while a stream runs, except the sender itself.

## Outside PRs that touch the same files

| PR | Touches | Rule |
|---|---|---|
| #73 (Goggles 2 via goggles-bridge, OPEN) | `shramko_goggles_link.py` (bridge path, merge resolution `intake/pr73-mergefix.diff`) | if merged before d0 starts, t3-d rebases first and t3-e item 4 is in; otherwise item 4 is dropped and #73 rebases on train 3 later |
| #100 (venglov, `mac/debug_usb.py`, OPEN, HOLD until fix e370c31) | `mac/debug_usb.py` | t3-e item 3 starts only after #100 is merged |
| #64 (mj-hwp, SCK sender, HOLD) | `eyepiece-pc/eyepiece_pc.py` (conflicts with main) | not in train 3; rebases on train 3 after t3-b |

## Release order

0. The lead commits this folder on `train-3`, cuts lanes from it and pushes `train-3` (CI on every push). Not pushed
   by the planner.
1. t3-b stages 1-2, t3-c stages 1-3, t3-e item 2 (with 2a before and 2b after): each reviewed (`SHIP`) and merged into
   `train-3` in this order: t3-b, t3-c, t3-e.
2. Early merge t3-d d0 (launcher wiring R-b1, R-c1, R-e1, R-e4 if #73 is in): reviewed like a lane.
3. Live checks of t3-b, t3-c, t3-e on the merged `train-3` (one series, below).
4. t3-d d1a, d1, d2; the site part d3 deployed by the lead before t3-d's live check; t3-d merged; t3-d live check.
5. t3-a after its plan, merged last.
6. Full check G1-G7, G9 fake, G8 live series; release with a version chosen by the lead (see "Open choices").
t3-b stage 3 (watchdog) is not in the release unless 3a gave `SHIP` and the lead decided it; it never blocks 1-6.

## Gates

G1-G6 per lane on its worktree (G4 "own tests" lists are in the lane files), G7 once per train, G9 fake once,
G8 live by the lead. Site lane: the site repo's own `api/tests/gate.py` and `smoke.py`.

## Live scenarios the train needs

The goggles are at the laptop now (this PC has none). Every live run is the lead's, on the PC where the Goggles 3 are,
under `C:/dev/.goggles-lock`, Goggles 3 alone on USB (Integra off), through the launcher only. Order and tools:
`U:/documents/Obsidian/AndriiShramko/.claude/skills/goggles/references/checks.md`, section "Живые сценарии";
each next step only after `GO` and reading `state-after.txt`.
1. Scenario 1 (`short`, `long`, `latprobe`): no false `picture stopped`, H8 reads absent from a normal run, clean exit.
2. t3-c L1-L4 (`--scan-report` with the read set; before/after equality; a normal run; stage 1b paths).
3. Scenario 3 (display mode change) and 4 (GPU load): t3-b guard behaviour.
4. t3-e: `--selfcheck` and one `short` run after the `classify_usb` change.
5. t3-d: one run with a mark, a report sent with `X-Drony-Test: 1`, an error exit with the cable out at setup.
6. Scenario 5 (real simulator by the Steam command): the #76 scenario; guard line, goggles back without power button.
7. Scenario 6 (from zero: after power-cycle and after `--uninstall`): t3-c changes the `take_guard` path.
Steps 6 and 7 can leave the goggles needing the power button: last, and the owner is asked once, with recordings
already running, before step 6.

## Open choices for the lead (defaults in place)

1. Launcher owner: t3-d (default; one integrator of all exit texts). Alternative: t3-b owns it, t3-d writes requests.
2. Version: 1.5.0 (default: a new user feature, R43) or 1.4.1.
3. t3-b stage 3 (watchdog `stuck`): in this train only after 3a `SHIP`; default: next train.
4. t3-d consent: groups 1-3 ticked by default (fb17) vs all unticked.
5. t3-e item 1: `selfcheck: FAIL` with rc 1 for a refused model (default) vs a third word.

## Cost notes

- Planning (2026-12-03, about 30 replies): most turns went to verifying entry points per lane (launcher, deploy,
  sender, site) and discovering that source paths were laptop-only or PR-only. Cheaper: source plans citing
  `origin/main` lines and the PC each evidence path lives on; one-owner-per-file decided in the brief.

## Lead decisions (2026-12-04, lead chat 18; the owner told the lead to decide, 2026-12-04)

1. The launcher `shramko_goggles_link.py` belongs to t3-d for the whole train; t3-b, t3-c, t3-e and t3-a write requests.
2. The next version is 1.5.0: it carries a new user-visible function (360 video from the DeoVR site and YouTube).
3. The watchdog change (t3-b stage 3, a pushed goggles script) is NOT in this train. It goes to the next one, after an
   adversary read and a live reproduction of #76.
4. Feedback consent: a group is pre-ticked only when everything in it is technical and masked (program version,
   Windows version, graphics adapter, the program log with the user name and serial numbers removed). Anything that
   can identify a person (e-mail, free text, unmasked paths or serials) is unticked by default. The screen shows
   exactly what will be sent before the send key.
5. `--selfcheck` with a refused model ends with the line `selfcheck: UNSUPPORTED MODEL` and exit code 1, after a line
   that names the device and says the program works with DJI Goggles 3 only. It never prints `selfcheck: PASS` then.
6. t3-d takes the site's `api/server.py` before train M's lane m-b.
7. Goggles 3 and the GoPro stand are connected to the main PC since 2026-12-04 (not to the laptop, as the planner
   was told). Live checks run on the main PC under the lock. The main PC has one video card (RTX 4090, the display on
   NVIDIA): this is the stand condition of the #76 reporter, so the first live step of t3-b is an attempt to reproduce
   #76 here with a real simulator, before any code of the guard is trusted.
8. PR #100 is merged (through #106): `tests/test_mac_debug_usb_adv.py` is on `main`; t3-e item 3 is no longer waiting.
9. Python: lanes and gates run on 3.13.3 (`C:/dev/ggl-wt/venv313`). The two `test_resume_after_pause` failures seen
   on Python 3.11 and 3.12 are a test clock artefact, fixed by PR #107.
