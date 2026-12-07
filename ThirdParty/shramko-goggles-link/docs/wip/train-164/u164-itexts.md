# u164-itexts: honest window texts on the Integra (bridge) path (lead 34, 06.12)

Base: `train-164` 5b4087a. Branch `u164-itexts`, worktree `C:/dev/ggl-wt/u164-itexts`. Commit after every step, no push.
Source: Integra live check of candidate 2, `C:/dev/ggl-wt/review-34/integra-164-c2.md` "Notes for the lead".
Rule behind it (`/goggles` checks.md "Перед выпуском"): every "the goggles show / are back" in the window comes from a
goggles signal; where there is none (Integra path) the text says what the PC does ("sending") and what to do.
Owned files: `gui/stream.py`, `gui/goggles.py`, `gui/texts.py`, `gui/ui/screens/home.html`, `gui/ui/screens/sim.html`,
`gui/ui/*.js` that render these states, `gui/ui/i18n/*.json`, `gui/ui/shell.html` (only if the i18n copy there is
generated from the json — use the repo's own generator/test, never hand-edit both), and tests for them. No device code.

## Steps
1. **I1 hint once.** While a bridge stream runs, Home shows "If the goggles still show the Virtual Flight screen, press
   Stop and Start again." twice: in the status title (`BRIDGE_STEP_TEXT['sending_check']` = SENDING + HINT) and in
   `#home-pic-hint`. Show it exactly once (keep `#home-pic-hint`; the title says only the sending text). Extend
   `tests/test_gui_bridge_honest.py` so it fails on the old code.
2. **I2 no claimed state after an Integra Stop.** On the bridge path the stop texts must not say the goggles went back
   ("Stopping: the goggles go back to their own state...", "Stopped. The goggles are back to their own state." are
   for the Goggles 3 path, where the watchdog state is read). Bridge path: "Stopping..." / "Stopped." (reuse existing
   strings and i18n keys where they exist; any new string in all five languages en/pl/ru/tr/uk, plain words). Test:
   bridge-path stop never emits the "back to their own state" texts; Goggles 3 path unchanged.
3. **I3 log the 360 refusal.** The 360 tab's refusal on non-Goggles-3 ("Your own 360 video needs the head tracking of
   DJI Goggles 3 ... Nothing was started.") is written by `goggles.py _log()` -> `log_only('360 tab: ...')`, which
   writes nothing when no session runs. Make such window-level lines reach a log a report carries (find where the
   window's report collects `runLog`/`prevLog`/events; the smallest honest route). If no such sink exists without a
   new file format, stop this step and write why in Status.
4. **I4 Integra hint after Stop.** The Simulator tab's Integra "before Start" hint shows only in state `ready`; show it
   also after a Stop (state `ended`/stopped) so the second start has the same guidance. Test.
Not in scope: the Simulator tab's static note "Your goggles show it." (a description of the streamed screen, not a
state claim — lead's decision).

## Checks
Touched tests + every test that reads these texts or i18n (`git grep -l -e stream.py -e home.html -e sim.html -e i18n
tests/`), ruff on touched files, negative control per step (`C:/Users/andri/.claude/skills/limit-safe-work/scripts/neg_control.py`).
Python: `C:/dev/ggl-wt/venv313/Scripts/python.exe`. Never run the program, the launcher or anything on USB.

## Status
- [x] I1 (hint once: title = sending text only; key sending_check removed; NEG OK)
- [x] I2 (bridge stop: "Stopping..."/"Stopped.", keys py.stream.stopping_bridge/stopped_bridge x5; NEG OK; STOP_LATE_TEXT/STOP_HINT still say goggles return by themselves - not in scope)
- [x] I3 (goggles._log appends to sl.LOG[path] when no session runs; no run yet = no log, nothing written; NEG OK)
- [x] I4 (sim.html keeps bridgeBefore; hint on ready+ended; node test; NEG OK)

## Cost notes
- Most turns: finding where bridge stop texts come from (STATE_TEXT fallback in Events); a heredoc python edit turned "\n" into a real newline (use Edit for backslashes).
