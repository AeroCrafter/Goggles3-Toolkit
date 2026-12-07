# Train 1, lane t1-e: `--goggles` with the name `--selfcheck` prints

Bug on built 1.3.0: `--selfcheck` prints `Goggles3-753XN9N702FSPF`; `--goggles Goggles3-753XN9N702FSPF`
never found the goggles in ADB mode and after 150 s said Windows did not attach them.
Cause: `deploy_goggles3.wanted_serial()` compared `753XN9N702FSPF` with the adb serial, which on this
unit is the descriptor serial `987654321ABCDEF` (shared with the Integra).

## Status

- [x] 1. Reproduction: `tests/test_goggles_name.py` (fake adb + fake PnP nodes `tests/fake_pnp.py`),
      scene `goggles_name_adb_mode` in `scripts/simulate_waiting.py`. Both fail on train-1.
- [x] 2. Fix: `Adb.find_goggles` + `Adb._tie_to_bus_name` (tie b, by exclusion); `wanted_serial` replaced
      by `wanted_bus_name`. Stock mode already selected by bus name (`winpnp.pick_device`): unchanged.
- [x] 3. Message after the 150 s wait: `adb_wait_text` in `shramko_goggles_link.py` (wanted name, bus
      devices with mode, adb devices with product). Two Goggles 3 with `--goggles`: "unplug the other".
- [x] 4. NEG OK (`neg_control.py --ref train-1 --files orchestrator/deploy_goggles3.py
      shramko_goggles_link.py -- pytest tests/test_goggles_name.py`: 12 failed on old code).
      `pytest tests`: 197 passed. ruff on the 7 changed files: all checks passed. New scene on old
      product code: FAIL ("not found in time"); on new: PASS (transport 7). Whole simulation
      `scripts/simulate_waiting.py`: rc 0, 237 lines, every scene line PASS, no traceback.
- Not verified: live run on real goggles (not allowed in this lane: no adb, no USB); off-Windows path.
- [x] 5. Usage text / module docstring updated; no user doc in docs/ or README describes `--goggles`
      (grep), so none changed.
- [x] 6. Adversary review (01.12, fixed by the t1-d worker): without a PnP list (macOS, Linux) `--goggles <name>`
      was silently ignored in ADB mode. Now `_tie_to_bus_name` prints once per name `NAME_NOT_CHECKED` (the name
      cannot be checked here; the single Goggles 3 over adb is used, two are still refused). Test
      `test_name_without_a_pnp_list_is_said_once_not_ignored`, NEG OK (old deploy_goggles3); whole `tests/` 198
      passed, ruff clean. Not verified off Windows (no macOS/Linux machine here).

## Evidence for the tie (a or b)

- Searched `%LOCALAPPDATA%/ShramkoGogglesLink/logs/`, `U:/Temp/goggles-video/train-1/g8-run3/`,
  `U:/Temp/goggles-video/latcam/` for `753XN9N702FSPF`: it appears only in PnP lists (bus name) and
  `--selfcheck` lines, never in a getprop line. The only getprop recorded is `ro.product.device`
  (`g8-run3/tools/state.sh`). `adb devices -l` there always shows `987654321ABCDEF device`.
- So (a) is not proven; (b) is used.

## Design (tie b)

With `--goggles <name>` and at least one adb device whose `getprop ro.product.device` is `e3t_zv902`:
- two such adb devices -> refused (`TwoGoggles`; the window says to unplug the other goggles);
- more than one bus device carrying the name (matched as `winpnp._chosen`: whole name or the part
  before `-`, case-insensitive, unchanged) -> refused;
- more than one bus device in ADB mode that could be a Goggles 3 (verdict zv902, or unknown with a
  'goggles' name) -> refused (one of them may not be on adb yet);
- taken only when exactly one bus device has the name, it is in ADB mode, and it is the only possible
  Goggles 3 in ADB mode. Otherwise not found (the loop keeps waiting).
An Integra (product not zv902) is never taken. Without `--goggles` nothing changed (the bus is not read).
Off Windows (`PNP_LIST` false) there is no bus list: only the single-zv902 rule holds.

## For the live gate

Run on real goggles (one Goggles 3, Integra may stay plugged in), from the built 1.3.x exe:

1. `ShramkoGogglesLink.exe --selfcheck` -> note the `DJI device Goggles3-...` name.
2. `ShramkoGogglesLink.exe --goggles <that exact name>` with the goggles already in service mode
   (second run after a normal run) and once from stock mode (after a power cycle).

PASS: both runs print `Service mode is on. Installing the receiver...` and then `Receiver is running`,
the log has no `TwoGoggles`/"not found in service mode" line, and with the Integra in ADB mode the
receiver goes to the Goggles 3 (log: transport id of the e3t_zv902 device).
Also once with a wrong name (`--goggles Goggles3-WRONG`): after 150 s the window lists "Looked for",
"On USB", "Over adb" with products, not "Windows did not attach them".

Record these read-only lines so that option (a) can be decided for good (goggles in ADB mode):
`adb -t <id> shell getprop ro.serialno`, `getprop ro.boot.serialno`, `getprop ro.product.serial`
(may be empty), `getprop | grep -i -e serial -e sn -e 753XN9N702FSPF`, and `cat /proc/cmdline | tr ' ' '\n' | grep -i serial`.
If one of them carries `753XN9N702FSPF`, a later change can compare it instead of the exclusion rule.

## Cost notes

- t1-e (2026-12-01, ~25 turns): most turns went to reading the waiting loop and the simulation runner
  to add an adb-driven scene; the whole simulation runs ~5 min and buffers its output. A shared fake
  PnP builder in tests (now `tests/fake_pnp.py`) and a scene hook for a real `Adb` would have saved ~4 turns.

