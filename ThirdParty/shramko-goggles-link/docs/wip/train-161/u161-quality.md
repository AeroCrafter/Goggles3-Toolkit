# Lane u161-quality (train 1.6.1): the Quality screen says what changes; manual settings for advanced users

Owner 05.12 ~14:56 (verbatim Russian in the vault brief; translated): "Where we set the quality and click different
buttons, it would be good to understand what changed, which settings changed. For more advanced users, open an extra
menu with settings to type everything in by hand — but warn them that if they mess something up, nothing will work.
Now I click Auto and it is unclear what changed. Or when I click Minimal latency, I want to understand which settings
changed under the hood and what that led to."

Research (read first, it has file:line for everything): `C:/dev/ggl-wt/review-28/quality/stage-a.md` — §2 effective
values per chip and path, §3 what the window can know, §4 manual settings with safe ranges, §5 what "what it led to"
may honestly say, §7 proposed UI and files. Facts to keep: on Integra/Goggles 2 the chips change nothing today (bridge
always 100 fps 32 Mbit/s); Auto = Lowest latency on one GPU, Smooth on a hybrid laptop; the choice is not saved
(back to Auto after a restart); no latency number per preset was ever measured (never show one).

## Stage B1 (opus): show what changes, and make the chips work everywhere
1. `home.quality_plan(preset)` (in-process autotune plan; the bridge's own row for Integra/Goggles 2): per chip one line
   "what changes" and, on a switch, the difference "Lowest latency -> Sharpest: 30 -> 50 Mbit/s, buffer 1 -> 2
   pictures, NVENC p1 -> p4" + the §5 sentence of what it leads to; "Auto = <preset> on this PC (<why>)".
2. Current settings while streaming (Home details and Quality): preset, fps, Mbit/s, buffer, encoder + preset, chain,
   and the last change with its reason (autotune step-down, bridge prewarm fallback) from a new `settings` event in
   `gui/stream.py` (parse "Automatic tuning:", step-down lines, `BRIDGE_PLAN` with Mbps, prewarm choice).
3. The chips drive the bridge too (`gui/goggles.py:start_bridge` and Home's bridge start: `--fps=`,
   `--bridge-bitrate-mbps=` per chip, within the bridge's tested values; prewarm/fallback still decide at run time).
4. The chosen chip is saved and restored after a restart (the window's settings block, as the language is).
5. A line with the person's screen size when it is larger than 1920x1080 or not 16:9 (§6 (d) text, no switch button
   in 1.6.1): "Your screen is 3840x2160; the goggles show 1920x1080; the PC shrinks every picture."
All texts through `gui.i18n.tr` / `en.json` keys (ru/uk/pl added too); no decision on a shown text (codes only).

## Stage B2 (opus): manual settings
"Manual settings" (collapsed; Goggles 3 and bridge separately): only the §4 fields with their ranges (no free text),
validated in `gui/home.py` before writing the autotune `options` block; the warning "If a value is wrong the goggles may
show nothing. Back to defaults returns the automatic settings."; "Back to defaults" (all options -> null); a visible
"Manual settings on" mark on Home while any is set. Never offer the bridge's 56,000-byte frame cap or anything §4 marks
as able to strand the goggles. Range checks also in `autotune.limits()` against a hand-edited file only if §4 says the
sender accepts unsafe values today.

## Rules
You own `gui/ui/screens/picture.html`, `gui/ui/screens/home.html`, `gui/ui/shell.html` (chip save only),
`gui/ui/i18n/*.json` (new keys), `gui/home.py`, `gui/goggles.py:start_bridge`, `gui/stream.py` (settings event),
their tests. `gui/jsapi.py` contract: add the new method/event and say so in Status (lead approves at review).
Senders (`orchestrator/**`) only if §4 requires a range check there.

## Status
- [x] B1  - [x] B1 fix r1 (review 29)  - [x] B1 re-review (SHIP: `C:/dev/ggl-wt/review-29/quality/b1-r2.md`)
  - [x] B2  - [ ] B2 review + adversary  - [ ] live window check

B2 progress (stage B2 worker; commits 90b45e0, 5febb9c, 281d4e4, + fixture/status commits):
- [x] (1) round-2 guards copied: `tests/test_gui_u161_quality_r2.py` (names kept; ROOT = this checkout, `GGL_LANE`
  still overrides): 11 passed. **Lead, confirm:** `test_r2_m1_sender_diff_touches_only_encoder_words_and_encoder_args`
  now also allows `eyepiece-pc/autotune.py`, only inside `limits` and the new `MAX_KEYFRAME_S` line (B2's range check).
- [x] (2) r2-m1: `picture.html` reloads the plan on a `status` path flip only while the Quality screen is shown (a
  hidden screen reloads on its next visit, the existing `screen` listener); the `replug` page scenario now opens the
  screen first. r2-m2: `home.UNPINNED_LOG` + `home.log_unpinned()` (run log via `log_only`) when a chip / manual flag
  is dropped for a bridge row without a USB name (Goggles screen and Home); `quality_plan.named` False -> note
  `#pic-plan-noname` on the Quality screen. r2-m3: recorded below as a finding for a later train (launcher-owned).
- [x] (3) B2: `gui/home.py` `MANUAL_FIELDS` (section 4 only: Goggles 3 fps 50/100, Mbit/s 20-60 (20, 22.5, 25 ... 60),
  buffer 1-2, keyframe 1-3 s, encoder of this PC (`pc_encoders` = autotune.candidates), capture ddagrab/gdigrab;
  bridge fps 60/100, Mbit/s = BITRATE_CHOICES, encoder nvenc/amf of this PC, capture ddagrab/gfxcapture). Not offered:
  the bridge's 56,000-byte frame cap / VBV, size, B-frames, refs, profile, x264 threads, flv, IDR cap, NVENC presets;
  monitor (a saved number goes stale with the screens and the sender then stops; Home passes it per start).
  `validate_manual` before any write (free text, out-of-range, unknown field, encoder not on this PC, x264 + 100 fps,
  buffer over 1 MiB a picture, bridge Mbit/s above 24 without a manual 100 fps -> fail 'invalid', file unchanged).
  Goggles 3 values -> the autotune `options` block; bridge values -> the window block (`bridge_fps` ...), passed as
  `--fps= --bridge-bitrate-mbps= --encoder= --capture=` under rule A (pin only). Back to defaults: every option None
  (also preset/monitor by hand), no bridge value. Which wins (said in the window, `picture.manual_wins` + a note on the
  plan card while on): the manual value; Auto fields follow the chip; command-line options beat both. Bridge: a chip
  Mbit/s the manual fps cannot carry gives way to the bridge's own default at that fps (`bridge_numbers`); the plan
  rows show the effective numbers. Page: `<details id="pic-manual">` (selects only, warning, Save, Back to defaults,
  locked while streaming); Home `#home-manual` "Manual settings on" in every state (local `manual` event from the
  Quality screen's plan read / save). Sender (section 4 says nothing checks a hand-edited buffer / keyframe):
  `autotune.limits()` cuts the buffer to Mbit/s x buffer / 50 fps <= 1 MiB and the keyframe period to 3 s, one note
  each. 36 i18n keys en/ru/uk/pl (shell synced).
- **Contract (lead to approve), `gui/jsapi.py` docs updated:** `set_settings({'manual': {...}|None})` ->
  ok(manual={values, on}) | fail('invalid'|'busy'|'not_saved'); `quality_plan` answer gains `manual` {values, on,
  ranges} and `named`; bridge rows include the manual bridge values. Local page event `manual` {on} (not in EVENTS).
- Tests: `tests/test_gui_u161_quality_b2.py` (33), page `tests/test_gui_u161_quality_page.py` (+7: r2m1, r2m2, 5 x
  B2; fake scenarios `hidden noname manual manualfail manualon manualreset`). NEG vs 90b45e0 (pre-B2) per item: r2-m2
  Python NEG OK; B2 Python 29 failed / 1 passed (the busy refusal: the old code refused every setting while busy too)
  NEG OK; sender limits NEG OK; texts NEG OK; r2-m1 page NEG OK; r2-m2 page NEG OK; B2 page 5 failed NEG OK.
- `tests/test_gui_*.py`: **720 passed, 1 failed (94 s)**: `test_gui_host.py::test_wrong_token_on_the_api_is_403`,
  passes alone; not this lane (host untouched): it makes the wrong token as 'x' + token[1:], equal to the real
  `secrets.token_urlsafe` token whenever that starts with 'x' (1 in 64): flaky, for the lead. `ruff check .`: All
  checks passed.
- Not verified: the real pywebview window and any live Goggles 3 / Integra run (rule: no goggles, no launcher); that
  the sender really streams with a manual encoder / capture from the file (checked through `autotune.limits` /
  `options_from_settings` and `receiver_plan`, i.e. `autotune.plan`, not a sender run); `pc_encoders` on this PC's
  real `analyse()` (tests fake it).
- Finding for a later train (r2-m3, launcher-owned, older than this lane, not fixed here): a model-less Integra
  (`e3t-...`) caught half-enumerated by the launcher's `pick_device` classifies as `(None, 'unknown')` -> path
  `receiver`, so `main()` hands a pinned start's `--fps` to the 1.3.1 path (`_tie_to_bus_name` + the identity gate
  refuse the Integra there). Fix in the launcher: `wait_for_device` keeps waiting while a model-less device's layout
  is incomplete, or a bridge-only `--bridge-fps=`; also look at `_bind_allowed` allowing service-mode driver setup
  on `unknown`. Details: b1-r2.md "r2-m3".

B1 progress (worker 1 stopped at a clean point, ~45 replies):
- [x] item 3: `gui/home.py` `BRIDGE_CHIPS` = latency (100 fps, 32), fps/Smooth (100, 24), quality/Sharpest (60, 24);
  Auto passes nothing. Why: Sharpest = most bits per picture the tested values allow (400,000 vs 320,000 bits; 40 Mbit/s
  at 100 is outside the lead's 32/24/16); Smooth = 100 fps with less data per picture (less USB and encoder load).
  `bridge_flags()` in Home's Integra start; `gui/goggles.py chip_flags()` reads the SAVED chip in `start_bridge` (no
  signature change). `bridge_tries()` = the bridge's encoder-test order (test checks it against `prewarm_candidates`).
- [x] item 4 Python: `saved_preset()/save_preset()` (window block `preset`), `get_settings` returns `settings.preset`,
  `set_settings({'preset'})` (refused while busy). Page: `picture.html` saves on click, `shell.html` initLang restores
  it into `ggl.prefs.preset` and emits a local `prefs` event; `ggl.prefs.touched` keeps a click made before the answer.
- Tests `tests/test_gui_u161_quality.py` (8, NEG OK vs train-161 for home.py+goggles.py); updated pins in
  `test_gui_u161_integra.py:49` and `test_gui_i18n.py:300,302`. Left for item 4: a headless-Edge page test (restore
  after a restart, click calls set_settings) in the same file.
- [x] item 1 Python (worker 2): `gui/home.py` `quality_plan(preset)` -> ok(chosen, path, problem, receiver {'' (Auto)
  | preset: {preset, fps, mbit, vbv_frames, encoder, encoder_preset, may_step}}, auto {preset, why:
  option|settings|hybrid|one_gpu|default}, bridge {'' | preset: {fps, mbit, tries}}, step {fps, hot_c}, screen
  {width, height, refresh_hz, fit: [shrink] [bars]}); helpers `receiver_plan(base, analysis)` (= the sender's
  autotune.plan call, flags --monitor/--fps/--encoder/--capture/--preset from Home's base), `bridge_plan()`,
  `screen_fit()`. **Contract (lead to approve):** `gui/jsapi.HomeApi.quality_plan(self, preset)` documented;
  `tests/test_gui_contract.py PLANNED` has it.
- [x] item 2 Python: `settings` event, **contract:** added to `gui/jsapi.EVENTS` (payload documented there).
  `gui/stream.py`: `Events.settings_line` (called first in `Events.line`, consumes nothing: steps and texts unchanged)
  parses `TUNING_LINE`, `STEP_LINE` (step_down/step_up/idr_cap), `CAP_LINE` (sender cap without a plan),
  `BRIDGE_NUMBERS` (= BRIDGE_PLAN with Mbps), `PREWARM_TEXTS` (= bridge constants, pinned by a test);
  `Events.plan_settings(args.plan, capture, encoder, fps)` from `LauncherCore._chain.on_picture` (vbv_frames,
  encoder_preset of the encoder that opened). A new "Automatic tuning:" line (new round) clears `change`. No chain.
- [x] i18n keys for items 1, 2, 5 added in en/ru/uk/pl (46 keys, `keys_b1_items125.json` in the scratchpad), shell synced.
- [x] NEG item 1 (gui/home.py vs train-161: 3 failed, NEG OK), NEG item 2 (gui/stream.py: 2 failed, NEG OK).
- [x] page, item 1: `picture.html` card `#pic-plan` "What each choice sets on this PC" (one line per chip, the Auto line
  with its why, the diff + §5 sentences on a click, step rule (receiver) / bridge encoder-test order, the no-delay
  line), from `home.quality_plan` on load and on every visit of the screen.
- [x] page, item 2: `home.html` Details `#home-sets` "Current settings" (dl) + last change; `picture.html` `#pic-now`.
- [x] page, item 5: `picture.html` `#pic-screen` from `quality_plan.screen.fit` (shrink / bars / both).
- [x] headless-Edge `tests/test_gui_u161_quality_page.py` + `tests/u161_quality_fake_api.js` (6: item 4 restore ->
  Start, click saves, click before the answer wins; item 1 rows/diff/led/rule on the receiver and the bridge; item 5;
  item 2). Plan data in the page test comes from the real `home.receiver_plan` (desktop fixture). NEG item 4 page
  (picture.html + shell.html vs train-161): 3 failed on assertions, NEG OK; NEG items 1/2 page (vs 993aea7): NEG OK.
- [x] final run (worker 2): `tests/test_gui_*.py` 609 passed, 0 failed (82 s); `ruff check .` clean. The first run
  had 1 failure caused by this lane (NEG BAD on train-161 = ours): `test_gui_ui_rules.py` "every action button of lane
  A goes through ggl.act" counted the chip's `set_settings` (item 4, since 2959db1) and `quality_plan`. Fix: the chip's
  save now runs through `ggl.act(chip, ...)`; the rule test excludes `api.home.quality_plan(` like `about()` (a data
  read on load, not a button) — **lead: a one-line change in a rule test, please confirm at review.**
- Not verified: the real window (pywebview) and a live Goggles 3 / Integra run (no goggles in this stage: the
  `settings` event was checked on the sender's own line formats, pinned against `eyepiece_pc.py` /
  `bridge_goggles2.py` source); `quality_plan` against this PC's real `autotune.analyse()` was not called (tests use
  the desktop/laptop fixtures).
- [ ] B1 review + adversary (lead).

B1 fix r1 (review 29: `review-29/quality/b1-review-r1.md` M1 M2 m1-m5 n1 n2, `b1-adv-r1.md` A B; brief
`brief-b1-fix-r1.md`):
- [x] code + tests (commit eae4722). Tests: `tests/test_gui_u161_quality_r1.py` (the reviewers' failing tests with their
  names + the adversary's guards + one test per other finding), page tests M2/m2/m3 in `test_gui_u161_quality_page.py`
  (new fake scenarios `bridgeclick`, `savefail`, `replug`), pins updated in `test_gui_u161_quality.py`,
  `test_gui_u161_integra.py:51`, n1 in `test_gui_ui_rules.py`.
- [x] M1: `eyepiece_pc.encoder_words(encoder, preset)` = the words `_encoder_args` passes (it now takes them from
  there; argv identical to e864289 on 12,672 encoder x words x fps x Mbit/s inputs, scratch check); `home.plan_row` and
  `stream.Events.plan_settings` send them, so `encoder_preset` (contract, `gui/jsapi.py`) = "the words the sender
  passes" (NVENC Smooth = `p1 ull`, Sharpest `p4 ull`). Tests `test_r1_M1_*` (reviewer's + every encoder x words +
  Lowest latency -> Smooth changes only the buffer): NEG OK (31 failed on e864289).
- [x] M2: `picture.html diff()`: fps and Mbit/s both change -> frame time + data per picture (Mbit/s / fps) + data over
  USB per second (5 new keys, en/ru/uk/pl); `led_mbit_*` only at equal fps, `led_fps_*` only at equal Mbit/s.
  `test_r1_M2_bridge_sharpest_is_not_described_as_less_sharp` (page): NEG OK (assertion: "less sharp").
- [x] A (lead's ruling): chip flags only together with `--goggles <bus name>` of a row whose path is 'bridge' (Goggles
  screen: the chosen row, else the ONLY row, pinned by its bus name; Home: the table's choice, else the fresh listing's
  `bus_name`). Nothing nameable, a Goggles 3 chosen, an unreadable list: no chip flag. **Reading of "one row" (lead,
  confirm):** one Integra row is pinned by its bus name and gets the chip (else the chips would do nothing on a single
  Integra); unpinned it never gets one. `test_open_a1/a2_*`, `test_r1_a_a_goggles3_row_or_no_bus_name_gets_no_chip_flag`:
  NEG OK (3 failed). Pins updated: `test_home_start_on_an_integra_passes_the_chip`,
  `test_goggles_screen_start_takes_the_saved_chip`, `test_gui_u161_integra.py:51`.
- [x] B: `Events.line` calls `settings_line` in its own try; `settings_line` never raises. `test_open_b_*`: NEG OK.
- [x] m1: `plan_settings(..., mbit=args.mbit)` from `_chain`. `test_r1_m1_*` (reviewer's): NEG OK.
- [x] m2: the chip click reads the answer; refused -> the chip the file holds comes back, `r.error.text` under the
  chips (`#pic-save-err`); the other chips wait during the save. `test_r1_m2_*` (page, scenario `savefail`): NEG OK.
- [x] m3: heading names the device ("(DJI Goggles 3)" also with nothing plugged in / "(DJI Goggles 2 / Integra)");
  a `status` event whose path differs from the plan's reloads it (`load()`). `test_r1_m3_*` (page, `replug`): NEG OK.
- [x] m4: item 2 chain: `CHAIN_LINE` parses the sender's "Streaming with ... (capture[, on the screen's GPU, no copy])"
  -> `capture`, `chain` 'gpu'|'copy' (contract: added to the `settings` payload); shown in `#pic-now` and Home's
  Details ("Capture"). Bridge: `Session.run_session('bridge')` -> `Events.bridge_chip(opts)`: `preset` = the chip the
  start passed, '' = Auto (Home shows "Auto"). `test_r1_m4_*` (5): NEG OK; page `test_item2_*`: NEG OK.
- [x] m5: `receiver_plan` passes the sender's ffmpeg (`eyepiece_pc.find_ffmpeg`) to `autotune.plan`; rows carry
  `measured` (plan source 'cache'), the page says "measured on this PC (--tune-full)". `test_r1_m5_*`: NEG OK.
- [x] n1: `test_gui_ui_rules.py` checks `api.home.quality_plan(` only inside `picture.html`'s `function load()`.
  n2: docstrings (`gui/home.py`, `gui/jsapi.py`) say analyse() reads this PC's graphics cards and monitors.
- [x] The adversary's guards came along unchanged in `tests/test_gui_u161_quality_r1.py` (the chain line added to the
  milestone guard). `tests/test_gui_*.py`: **670 passed, 0 failed (85 s)**; `ruff check .`: All checks passed.
- Not verified: the real pywebview window and any live Goggles 3 / Integra run (rule: no goggles); that the sender's
  "Streaming with" line reaches `Events.line` in a real session (same log path as "Automatic tuning:", by reading);
  m5 with a real `--tune-full` cache (the test fakes a 'cache' plan and checks the ffmpeg passed); a launcher run with
  the new `--goggles` pin on one Integra (project rule: no launcher runs outside a live task).


B2 fix r1 (reviews `C:/dev/ggl-wt/review-29/quality/b2-review-r1.md`, `b2-adv-r1.md`; both SHIP, minors fixed):
- [x] R1 = A1 (+A2): `eyepiece-pc/settings.py` `_clean_option` skips non-finite floats (one condition + `import math`); Back to
  defaults then always clears and writes. Sender unchanged: old (3ba5b90) vs new `_clean_option` on 26 values x 8 keys and
  3,000 generated files through `load`: 3,208 compared, 0 differ; only NaN/inf/1e309 now read as absent.
- [x] home: `validate_manual` in its own `try` (only a refused value is `invalid`; any other error `not_saved`).
- [x] R2 = A3: bridge encoder checked against this PC (`'h264_' + enc in encoders()`, same text key).
- [x] A2: `gui/host.py:479` `allow_nan=False` (lead-approved one line); test in `tests/test_gui_host.py`.
- [x] R3: r2 sender guard compares `ast.dump` of every top-level node of autotune.py outside `limits` / `MAX_KEYFRAME_S`
  (old vs HEAD via `git show`); the reviewer's test adapted to fake `git show`.
- [x] N2: `picture.manual_wins` scoped to "For DJI Goggles 3" (en/ru/uk/pl, picture.html, shell.html). N4: docstring.
- Left: N1 (the 1 MiB window check stays as a defence, unreachable with offered values), N3 (the mark counts form fields only).
- Tests moved to tests/: `test_b2_review_r1.py`, `test_u161_quality_b2_adversary_r1.py`; NEG OK per fix (settings, home, host, r2 guard).

## Cost notes
- worker 1 (B1 items 3-4): most turns went to reading the stream/bridge/autotune plumbing (where the plan, step and
  prewarm lines are made and whether they reach `Events.line`); a §3 table in stage-a with the exact log-line formats
  and the call that carries them to the window would have saved ~8 turns.
- worker 2 (B1 items 1, 2, 5 + page test): ~30 replies; most went to reading the page plumbing (shell ggl.on/emit,
  i18n literal rules in test_gui_i18n, the ggl.act counting rule in test_gui_ui_rules found only by the full run);
  a "page rules a screen script must meet" list in docs/agent-map.md (keyed literals, explicit key maps, ggl.act per
  api.home call) would have saved ~4 turns and the second full run.
- worker 3 (B1 fix r1): ~30 replies; most went to reading the findings' code paths (encoder words, stream settings
  parser, start_bridge rows, picture.html) before the first edit; the reviewers' failing tests plus file:line made it
  cheap. Batching the NEG runs in one shell loop saved ~8 turns; a shared fake-api scenario list in the page harness
  (instead of each reviewer patching the JS by string replace) would save another 2.
- worker 4 (B2 + r2 minors): ~55 replies; most went to the UI rule tests found only after the first run (Home blocks
  need data-when, exactly-these-buttons per state, one `<b>` per result, icons on buttons/summary) and to a NEG that
  failed in the fixture instead of the tests (monkeypatch of a new attribute: use raising=False); a "Home/page rules"
  list in docs/agent-map.md would have saved ~5 turns.
- B2 fix r1: most turns went to heredoc quoting breaking Python/Edit text (backslash-n); a Write-tool patch from the start would have saved ~4.
