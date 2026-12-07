# Lane u162-res: the PC screen at 1920x1080 while streaming (opt-in)

Worktree `C:/dev/ggl-wt/u162-res`, branch `u162-res` from `train-162`. Plan: `docs/wip/train-162/00-plan.md`.
Research (read §6 only, it is the design): `C:/dev/ggl-wt/review-28/quality/stage-a.md` lines 105-154.

## Why
The goggles show 1920x1080. A 4K desktop costs 39.4 ms of CPU per picture to shrink (37.8 pictures/s max on the
4090 PC); a 1080 source on the no-resize chain costs 1.45 ms. The 360 mode already switches the monitor
(`web360/display.py` `DisplayHold`, restore on Stop, exception, Ctrl+C, atexit, console close, log-off, shutdown,
state file + `restore_stale()` at the next start). This lane offers the same for the normal stream.

## Task
- Stage A (sender + launcher): flag `--match-display` (off by default) for the normal stream on Goggles 3 and the
  Integra/Goggles 2 bridge: the CAPTURED monitor goes to 1920x1080 at the highest refresh >= 60 Hz it offers for the
  session, with `DisplayHold` (reuse; do not copy it); the Goggles 3 sender takes the no-resize chain exactly as in
  `--web360` (`native_chain_on`); the bridge keeps its graph (its scale becomes a no-op at 1080). Monitor without a
  1920x1080 mode, or already 1920x1080: no switch, one line in the log and the window. Restore on every end the 360
  mode restores on; `restore_stale()` runs at every start (already for 360: check it covers this state file too).
  `--web360-display=keep` semantics stay; `--match-display` together with `--web360` = the 360 rules win.
  Tests: mock the Win32 calls (no real mode change in tests); restore on Stop, exception, window close; a stale
  state file restored at the next start; no switch when the flag is off; no switch on a 1920x1080 monitor.
- Stage B (window): Quality screen line from stage-a §6 (d) when the monitor is larger than 1920x1080 or not 16:9:
  "Your screen is WxH at R Hz; the goggles show 1920x1080. At 1920x1080 the PC does not shrink the picture and does less
  work." + toggle "Switch to 1920x1080 while streaming" (saved setting; Start passes `--match-display`). `home.monitors()`
  (`gui/jsapi.py`, today `not_ready` in `gui/home.py`) filled from the autotune monitor list. Strings in en, ru, uk,
  pl (`gui/ui/i18n/`); tr and others fall back to English by `t()`. Tests: the pattern of `tests/test_gui_u161_*`.
- Negative control for each stage (`neg_control.py` against `train-162`). `ruff check .`
  (`C:/dev/ggl-wt/venv/Scripts/python.exe -m ruff`). Never run `scripts/gates.py`, `scripts/simulate_waiting.py`, the
  launcher with any key, adb, or a real display-mode change: live checks are the lead's G8.

## Live (lead, G8 of the train)
R3 of `00-plan.md`: Start/Stop and window close on the 4K monitor, CPU per picture on/off. Hard kill: only through a
test harness that holds `DisplayHold` without goggles, then the next start restores (never kill a run with goggles).

## Status
- [x] A sender + launcher, tests (tests/test_u162_match_display.py, 13 pass), NEG OK. Bridge: primary monitor held in bridge_path (bridge capture output not verified = primary). Note: old tests t3a_B_adversary_r2 and t3a_review_b_adversary_r1 pin C:/dev/ggl-wt/t3-a-fixb and pollute later tests in one pytest process (not mine).
- [x] B window line + toggle (picture.html, shell.html prefs), i18n en/ru/uk/pl, home.monitors(), saved setting, Start flag; tests/test_gui_u162_res.py 13 pass, NEG OK. Not done: Goggles-screen start_bridge (gui/goggles.py, not owned) does not pass the flag; Goggles 2 risk-box starts ignore the toggle. Updated 3 old asserts (settings dict gained match_display; no-free-text rule allows the checkbox).

## Cost notes
- Cost: most turns went to reading wiring (launcher, bridge, GUI prefs) before editing; a function index for gui/home.py and shell prefs in agent-map would have saved ~6 replies.
- Fix round (review SHIP): bridge hold removed (bridge_match_display, finally-restore, home.py bridge flag); toggle hidden on a bridge device; restore_stale text generic. Goggles 3 sender unchanged.
- Cost (fix round): small; one reply to find all bridge spots by grep first.

