# Lane t3-e-small: small fixes after 1.4.0

Train 3 (after 1.4.0). Branch `t3-e-small`, worktree `C:/dev/ggl-wt/t3-e`, base: the `train-3` commit that adds this
file. Planned 2026-12-03 (planner of chat 18) from the list in `C:/dev/ggl-wt/review-18/brief18-train3-plan.md`.
Read first: `t3-00-common.md`, `00-common.md` ("Device-safety rules", "Gates"), this file, `docs/agent-map.md`.

Item 2 decides which goggles get the Goggles 3 handshake: it is device-safety code and goes through an adversary read
before and after the code. Items 1 and 4 are launcher lines: the launcher belongs to t3-d in train 3, so this lane
writes the spec and the tests' expectations, and t3-d stage d0 implements them (requests R-e1, R-e4).

## Owner requirement

No owner words for this list; sources per item: issue #7 (venglov, 2026-12-03), intake of PR #100
(`C:/dev/ggl-wt/review-18/intake18.md`, block #100), PR #73 author's notes (same file, block #73), handoff of chat 16
(`C:/dev/ggl-wt/review-t2/handoff16.md` items 3-5) and `docs/wip/train-2-g8.md`. How this lane serves them: each item
is one named defect with its file, function and test, so people stop reading a refusal as success (1), a device not
proven to be Goggles 3 gets the identity request first on every platform (2), and the leftovers get a plan (5).

## Status

- [ ] Plan written (2026-12-03, planner chat 18)
- [ ] 1. `--selfcheck` and a refused model: spec + expectations here; code = R-e1 in t3-d d0
- [x] 2a. adversary read of the `classify_usb` change (before code): HOLD, `review-19/t3e-2a-adversary.md`
- [x] 2. `classify_usb`: dropped by the lead, see "Lead decisions" 1; docstring now says "by the name alone"
  and why (no code change; `tests/test_device_profiles.py` unchanged and passing)
- [x] 2b. dropped by the lead with item 2, see "Lead decisions" 1
- [x] 3. `mac/debug_usb.py`: ADB mode sends nothing, empty `links` prints `none - nothing will be sent`;
  4 tests in `tests/test_mac_debug_usb_adv.py`, 17 passed with `test_mac_debug_usb.py`; NEG OK x3 against de23b94;
  not run on a Mac, not confirmed on goggles. Sending places: see "Item 3: what the script sends" below
- [x] 4. dropped by the lead (PR #73 not merged), see "Lead decisions" 3
- [ ] 5. leftovers: "what must be found out first" answered or moved to a lane
- [ ] review of 2 and 3: `SHIP`/`HOLD`
- [ ] live scenario (lead, under the lock)

## Entry points (verified with `grep -n` on `origin/main` 79be78b, 2026-12-03)

| Item | What | Where |
|---|---|---|
| 1 | `selfcheck`, the `PASS  goggles on USB, mode: %s` line and `selfcheck: PASS` | `shramko_goggles_link.py` `selfcheck` (591), lines 653 and 663; `winpnp.dji_devices` (291), `list_goggles` (354), `mode` (433) |
| 2 | `classify_usb` (docstring says "name and layout"; code returns `zv902` on the name alone), `_name_code` (81), comment 78-80 (a Goggles 3 was seen with the Integra's bridge layout) | `orchestrator/device_profiles.py` `classify_usb` (95) |
| 2 | Callers | `orchestrator/goggles_usb.py` libusb-1.0 open (544, then `g3`/`unknown` order 549-551), identity request (619-640), `detect` (648), `enable` (681); `orchestrator/winpnp.py` `dji_devices` (310) |
| 2 | Tests today | `tests/test_device_profiles.py`, `tests/test_libusb0_device.py`, `tests/fake_pnp.py` |
| 3 | `hasattr(g, 'links')` always true; no `g.adb_mode` check | `mac/debug_usb.py:28` on main; PR #100 (head 5235413, our fix e370c31 on local `intake/pr-100-adv`) rewrites this file |
| 4 | `--bridge-seconds` | NOT on main: exists only in PR #73 (head 7400ed3) |
| 5 | F3 offer of the WinUSB setup | `shramko_goggles_link.py` `reach_service_mode` (955), `_bind_allowed` (948), `setup_winusb` calls 1019 and 1061 (t2-u-libusb0.md cited 1013-1042) |
| 5 | Autotune notice "first try ..." | `eyepiece-pc/autotune.py` 851-853; step policy `StepPolicy` (436), `down` (511); `eyepiece_pc.ask_step_down` (1256) |

## Stages

### 1. `--selfcheck` says PASS for a device that is then refused (issue #7, venglov; spec for R-e1)

Today an N3 (bus name with `N3`, `classify_usb` verdict `not_zv902`) gives `PASS  goggles on USB, mode: stock` and
`selfcheck: PASS`; people read it as success. Spec: for every DJI node with verdict `not_zv902`, print
`FOUND  <model name> on USB: this version works with DJI Goggles 3 only; nothing was sent to it` and no `PASS` line
for it; the last line becomes `selfcheck: FAIL (the connected DJI device is not supported)` with rc 1. A node with
verdict `unknown` keeps an `INFO` line "model not known from USB data; at start the program asks the device which
model it is" and does not change PASS/FAIL. No USB open, no packet: PnP data only, as today. Model: opus (it is the
text that tells people whether to plug their goggles in), implemented by t3-d in d0.
Test: `tests/test_selfcheck_refused_model.py` (new, `fake_pnp.py`): N3 node -> no `PASS  goggles` line, `FOUND`
line, final `FAIL`, rc 1; Goggles 3 node -> unchanged PASS; no node -> unchanged. Fails on 79be78b.
Live: none needed beyond G7 (`--selfcheck` on the exe without goggles: unchanged output).

### 2. `classify_usb` returns `zv902` from the name alone (intake of PR #100, "major"; device safety)

Today `code == 'zv902'` returns `zv902` before the layout is looked at, so on macOS and Linux a device whose USB
product name contains "Goggles3" gets no identity request in `detect()`/`enable()` even with the bridge layout
(rndis on MI_00 or storage on MI_02). Proposed change: name `zv902` AND not the bridge layout -> `zv902`; name `zv902`
with the bridge layout -> `unknown` (identity request `00/ff` first; the handshake only if the identity answers
`zv902`). The docstring stays "name and layout". Not `not_zv902`: the comment at 78-80 records a real Goggles 3 with
that layout (bus name `Goggles3-753XN9N702FSPF`), which must still work after the identity request.
- 2a (opus, adversary read, no code): what the Windows path does with `unknown` for a node that was `zv902` before
  (does `winpnp`/the launcher send the identity request and then go on, or refuse?), whether any path sends more than
  `00/ff` to an `unknown` node, whether the order `g3 or unknown or found` (goggles_usb 549-551) changes which device is
  chosen when two DJI devices are on USB. Findings: `C:/dev/ggl-wt/review-19/t3e-2a-adversary.md` (verdict HOLD).
- ADV-19 (2a): the bridge layout is our own Goggles 3's normal stock layout on Windows (`docs/wip/train-1-fix.md`
  D10; fixture `tests/test_libusb0_device.py` `_pnp` "as on our PC"), so the change makes identity-first the main
  Windows path, and 6 existing tests pin today's bytes. Do not code item 2 before the lead picks (a) drop item 2 with
  the reason recorded, or (b) code it with: `TwoGoggles` counted on name code `zv902` whatever the verdict (lead
  change in `winpnp.pick_device` and `goggles_usb._open_libusb1`), return `('zv902', 'unknown')` (code kept), the
  6 tests changed not deleted, tests T1-T8 of the findings, and a live proof on our unit in the bridge layout over
  WinUSB before ship.
- 2 (opus): the change in `classify_usb` only. Tests: extend `tests/test_device_profiles.py` (name G3 + rndis MI_00
  -> `unknown`; name G3 + storage MI_02 -> `unknown`; name G3 + Goggles 3 layout -> `zv902`; Integra name -> `not_zv902`)
  and a goggles_usb fake-backend test in `tests/test_libusb0_device.py` style: the bridge-layout "Goggles3" device
  gets exactly one identity request and the handshake only after a `zv902` identity answer. NEG on 79be78b.
- 2b (opus): adversary on the diff, the 2a questions answered by tests.
Live: Goggles 3 alone: one `short` run; `--selfcheck` first records the interface layout. ADV-19: our unit showed
the bridge layout in stock mode (train-1-fix D10), so with it the run is NOT unchanged: expect one identity request
answered `zv902`, then the handshake; record the firmware. With the Goggles 3 layout: unchanged.

### 3. `mac/debug_usb.py` (intake of PR #100, "minor"; conditional on PR #100 merged)

After PR #100 is merged (the lead's intake step), on top of it: skip the handshake when `g.adb_mode`; replace
`hasattr(g, 'links')` by a check of `g.links` being non-empty. Model: opus (the script sends DUML). Test: extend
`tests/test_mac_debug_usb_adv.py` (arrives with PR #100): a zv902 in ADB mode gets no handshake; NEG against the merged
PR head. If PR #100 is not merged when the train starts, this item waits (do not edit a file under intake).

#### Item 3: what the script sends (read of `mac/debug_usb.py` after the fix, 2026-12-04)

DUML bytes reach a device in two places only; the rest are standard USB requests or host-side calls:
1. Listing (`usb.core.find`, `get_active_configuration`, `is_kernel_driver_active`, `product_of` = `get_string`):
   every DJI device on the bus, always. Standard descriptor reads / host queries, no DUML.
2. `Goggles.open()` = `_open_libusb1`: the same descriptor reads per device, then classify by name and layout. No write.
3. `_each_open_link` -> `Link1.open` = `usb.util.claim_interface`: host-side claim, no packet. `_drain`: reads only.
4. `g._classify(link)`: the identity request `00/ff`, once per link, only when the link has no mark (verdict
   `unknown`: no model code in the name and no bridge layout). Never to a `not_zv902` link (marked, returns at once).
   Since this fix: not when `g.adb_mode`.
5. Handshake loop: the first 3 packets of `duml.enable_plan()['handshake']`, only when `_classify` returned `zv902`
   (name code `zv902`, or an identity answer `ZV902`). Since this fix: not when `g.adb_mode`.
No new finding beyond the known one the lead already ruled on (decision 1): a device named `Goggles3...` with the
bridge layout gets the handshake from the name alone, as in the launcher.

### 4. `--bridge-seconds` (PR #73 author's notes; conditional on PR #73 merged before the train)

No `Stopped` line after `--bridge-seconds` ends the run; the summary counts only the last session's frames. Spec for
R-e4 (launcher, t3-d): print the same stop line as Ctrl+C, and sum frames over all sessions of the run. Entry points
exist only on PR #73's branch; the worker reads them there after the merge. If #73 is not merged: item dropped from
this train.

### 5. Leftovers without a plan (what is known, what must be found out first)

| Leftover | Known (source) | Find out first |
|---|---|---|
| FAQ line "Unknown USB Device" | `docs/wip/train-2-g8.md` 152-156: cable in while the goggles were off, then power on -> Windows `Unknown USB Device (Device Descriptor Request Failed)` (`USB\VID_0000&PID_0002`, port 4); node restart and rescan did not help, the USB root hub restart (admin) did. `handoff16.md` item 5: the simpler hint for people "switch the goggles on, then plug the cable" is not tested. `docs/releases/1.4.0.md:56` already names it; `docs/FAQ.md` has no line (grep) | Whether a re-plug with the goggles already on clears it without a hub restart (live, lead; checks.md "Перед выпуском" p. 3: every step we ask people to do must be run here first). Then a sonnet text lane for one FAQ line |
| Request F3 to the launcher | `docs/wip/train-plan/t2-u-libusb0.md` 115-120: with two DJI devices whose strings cannot be read and a working `libusb0` on MI_04, do not offer the WinUSB setup; ask to unplug or switch off the other device. Lead's decision: follow-up, not reopened (`t2u-r2-review.md`) | Where the offer is today (`reach_service_mode`, `setup_winusb` at 1061, `NoDriver` path) and a fake-PnP test that reproduces the offer on 79be78b. Then a launcher change = request to t3-d (or the next train) |
| Autotune stepping 100 -> 50 fps on QSV under load | `train-2-g8.md` 85-100: in `short` and `long` with the ffplay `testsrc2` pattern the stream ran `ddagrab + h264_qsv` at 52-57 fps sent for a 100 fps target, in `latprobe` without the pattern 93-100; "the files do not say why the autotune stepped down". The notice says "first try h264_qsv" while the probes ran nvenc first (`autotune.py` 851-853). handoff16 item 3: "разобрать в линии автонастройки" | Whether the run log has a step-down reason line (`ask_step_down`, `StepPolicy.down`); whether the ffplay pattern load on the Intel UHD causes it (a PC-only run with and without the pattern, no goggles). Not found: any record of the cause |

## Test of done

| Item | Test file | Control |
|---|---|---|
| 1 | `tests/test_selfcheck_refused_model.py` (new; written and run by t3-d d0) | NEG on 79be78b |
| 2 | `tests/test_device_profiles.py` (extend), new goggles_usb fake-backend test `tests/test_classify_bridge_layout.py` | NEG on 79be78b (`--files orchestrator/device_profiles.py`) |
| 3 | `tests/test_mac_debug_usb_adv.py` (extend, after PR #100) | NEG on the merged #100 head |
| 4 | launcher test of the stop line and the summed frames (t3-d, after PR #73) | NEG on the merged #73 head |
| 5 | none (findings only); F3: a fake-PnP test that shows the offer on 79be78b | - |
G4 own tests: `test_device_profiles`, `test_libusb0_device`, `test_goggles_name`, `test_classify_bridge_layout`.

## Live scenario (lead, under `C:/dev/.goggles-lock`, Goggles 3 alone on USB)

Reference `checks.md`, "Живые сценарии", scenario 1. The goggles are at the laptop.
1. `--selfcheck` with our Goggles 3: `PASS  goggles on USB` as before. With an N3 (only if one is at hand, otherwise
   "not confirmed on goggles"): the `FOUND` line and `selfcheck: FAIL`.
2. Item 2: one `short` run with our Goggles 3 after the change: identity line (if the path now asks), handshake, clean
   stop; `state-after.txt` as before.
3. Item 5, FAQ: cable into the switched-off goggles, power on; if "Unknown USB Device" appears, re-plug with the
   goggles on and record whether it clears without the hub restart.

## File ownership

| File | Owner |
|---|---|
| `orchestrator/device_profiles.py` | t3-e |
| `tests/test_device_profiles.py` (extend), one new goggles_usb fake test for item 2 | t3-e |
| `mac/debug_usb.py`, `tests/test_mac_debug_usb_adv.py` (only after PR #100 is merged) | t3-e |
| `shramko_goggles_link.py` (items 1, 4) | t3-d: requests R-e1, R-e4 |
| `orchestrator/goggles_usb.py`, `orchestrator/winpnp.py` | read only; a change found necessary by 2a goes to the lead |

## Not in this lane

Making N3, Integra or Goggles 2 work; any FAQ text before the live answer of item 5; the autotune fix itself.

## Cost notes

- 2a adversary (2026-12-04): most turns went to tracing callers across four files; the decisive fact (our unit's
  bridge layout, D10) sat in `train-1-fix.md` and a test docstring. Cheaper: the plan citing the layout evidence of
  the unit, and running the existing tests under the proposal (pytest plugin) first.
- item 3 + docstring (2026-12-04): 12 turns; most went to reading `goggles_usb` slices to trace what `_classify` and
  `Link1.open` send. Cheaper: the plan naming `_classify`, `_each_open_link` and the fake's ADB layout up front.

## Lead decisions (2026-12-04, lead chat 19) on the adversary read `C:/dev/ggl-wt/review-19/t3e-2a-adversary.md`

1. Item 2 (`classify_usb`) is DROPPED from train 3. The adversary showed that the proposal rests on a false premise:
   the "bridge layout" is how our own Goggles 3 normally shows up on Windows in stock mode, so the change would put
   the identity request first on the main path of most Windows users, would stop the `TwoGoggles` choice from firing
   for two Goggles 3, and would leave a Goggles 3 whose firmware ignores the identity request waiting forever. Today's
   code is safe in the direction that matters: nothing is sent to a `not_zv902` device, an `unknown` device gets the
   identity request only, an Integra never gets the handshake. `classify_usb` stays as it is; its docstring is
   corrected to say what the code does (item 3's worker, one line, no behaviour change). Reopen only with a plan that
   changes `TwoGoggles` too and a live run on WinUSB.
2. Item 1 (selfcheck on a refused model): the last line is `selfcheck: UNSUPPORTED MODEL` with exit code 1 (decision 5
   of chat 18 in `t3-00-common.md`), not `FAIL`; the test and the code are written by t3-d in d0 (request R-e1).
3. Item 4 is dropped (PR #73 is not merged). Item 5 stays a list of things to find out; its FAQ line waits for the
   live step.
4. What is left for this lane's code: item 3 (`mac/debug_usb.py`) and the docstring line.
