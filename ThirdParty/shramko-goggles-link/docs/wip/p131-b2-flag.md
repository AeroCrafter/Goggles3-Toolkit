# P131-B2: the button grab ships off by default, behind `--goggles-buttons`

Branch `p131-b2-buttons-flag` from `train-131` (`849bada`). Lead decision (chat 8, after G8 part PC run 2): lane b's
button grab (bridge `-b`) ships in 1.3.1 off by default, behind an explicit key; volunteers on GitHub test it.
H6/H7 (finger, power button during the picture) are not done.

## Decisions

- Key name: `--goggles-buttons` (free; fits the `--goggles <name>` family and the plain-flag style of `FLAGS`).
- `deploy(adb, log, warn, buttons=False)`: `-b` only with `buttons=True`; `SESSION['buttons']` records it. The
  launcher calls `deploy.deploy(adb, log=..., warn=...)` exactly as 1.3.0 without the key, adds `buttons=True`
  only with it.
- `stream_rounds`: without the key `ended_on_goggles` is never asked, so a lost link always redeploys as in 1.3.0
  (even an upstream `fb_stop seen (long-hold Back)` exit cannot end the program).
- READY line: without the key the 1.3.0 text (`READY_STOP`), with it the contract 4 text naming Back.
- `BUTTONS_EXPERIMENTAL` (notices.py, `{issues}` = launcher `ISSUES`), printed once at a stream start with the key.
- `BACK_STOPPED`: "...go back to their own menu; their own screen comes back in about 15 seconds..." (G8 H3/H4).

## Places that relied on "the bridge ends itself on Back"

- Watchdog `natartos_watchdog.sh` rule "the receiver ended on the goggles": armed by a receiver of this session
  that vanishes; also covers a crash or kill, so it stays as is and works without `-b` (Back simply never ends the
  bridge). Its `act()` WARNING "the goggles buttons may stay held" is a goggles-side log line, hedged with "may";
  left unchanged (no script change, SHA256SUMS untouched).
- `stop_by_watchdog` on `done` at entry: also the crash path, independent of `-b`; unchanged.
- `ended_on_goggles`: unchanged, but the launcher asks it only with the key.
- `report_bridge_left` (after the PC's kill -9): `BUTTONS_HELD` only when this session ran `-b`, otherwise the new
  `BRIDGE_LEFT` (power cycle, no buttons claim). `uninstall()` runs in a fresh process: always `BRIDGE_LEFT`.
- READY line and `BACK_STOPPED` fallback text in the launcher: see Decisions.

## Status

- [x] 1. Code + tests + NEG. Files: `shramko_goggles_link.py`, `orchestrator/deploy_goggles3.py`,
  `orchestrator/notices.py`; tests: new `tests/test_buttons_flag.py` (11), `test_launcher_131.py` (Back/READY tests
  moved to "with the key", BACK text), `test_bridge_back.py` (`-b` start and BUTTONS_HELD now with buttons),
  `test_notices.py` (`issues=` in the format check). Touched tests + deadman, deploy_guard, stock_restore,
  uninstall_unfinished_stop, blind_stop: 227 passed; ruff on the 7 files: All checks passed. NEG (ref `train-131`,
  the 3 code files, `tests/test_buttons_flag.py`): `NEG OK`, 10 failed, 1 passed on the old code (the passing one is
  the "with -b, BUTTONS_HELD" guard, which the old code also met).
- [x] 2. Docs: `docs/warnings.md`, `README.md`, `docs/FAQ.md`, `SECURITY.md`, `docs/STATUS.md`, `docs/agent-map.md`:
  experimental, off by default, the key; checked from the PC with simulated presses; not tried: finger and power
  button during the picture; "about 15 seconds" after Back; 1.3.1 without the key holds no buttons (leave them
  alone). SECURITY's "checked on real goggles before release" sentence replaced (no longer true). Test
  `test_button_behaviour_sentences_carry_the_not_yet_tried_mark` now asks each behaviour paragraph for the key,
  "experimental", "not yet tried" and "power button" (it caught one unmarked paragraph in warnings.md). NEG (ref
  `train-131`, the 4 pages, `-k not_yet_tried`): `NEG OK`, 4 failed on the old pages.
- [x] 3. Gates (log `C:/dev/ggl-wt/p131-b2-gates.log`): G4 touched = buttons_flag, launcher_131, bridge_back,
  notices, start_notice, deadman, deploy_guard, stock_restore, uninstall_unfinished_stop, blind_stop, g8r4_review,
  deploy_callers_keepalive, idle_dim: 254 passed, rc 0; G5 `ruff check .`: All checks passed, rc 0; G6
  `scan_injection.py --diff train-131...HEAD` (this lane's diff): 0 hard, 0 notice, rc 0. Not run: the whole G4
  suite and `test_watchdog_sh.py` (script unchanged; lead's), G7 build, G8 live.

## Round 1 fixes

Input: `review-131/b2-r1-review.md` (SHIP, 5 minor), `review-131/b2-r1-adversary.md` (0/0/3 minor). Base for NEG `8ee6a21`.

- [x] Adv 1: `BRIDGE_LEFT` (no `-b` in this session) gets "If this program ran with --goggles-buttons before, the
  goggles buttons may stay held until then."; `BUTTONS_HELD` unchanged with `-b`. Adversary test copied as
  `tests/test_bridge_left_after_buttons_run.py` (2 passed); `test_bridge_left_line_names_buttons_only_with_b` adjusted.
- [x] Adv 2: `BUTTONS_EXPERIMENTAL`: closing the program frees the buttons at once; an unplugged cable in about a
  minute, and while the program is open they are taken again when the cable is back. `stream_rounds`: on every
  round > 1 with the key one line "The receiver on the goggles holds the goggles buttons again (--goggles-buttons)."
  New test `test_every_new_bridge_with_the_key_says_the_buttons_are_held_again`.
- [x] Review 1: the notice names finger presses and the power button as not tried; test at the old :137 updated.
- [x] Review 2: `--help`: "the receiver on the goggles takes their buttons, Back on the goggles stops the picture".
- [x] Review 3: the notice test now also asserts it comes before "Installing the receiver" (test-only, code order was
  already right, so no NEG for this assertion). Review 4: covered by Adv 1 (the `BRIDGE_LEFT` "may" sentence).
  Review 5: covered by item 6 below.
- [x] Docs: `docs/warnings.md`, `docs/STATUS.md`: "Back does not end the picture/program" without the key replaced by
  "the buttons act on the goggles' own menu behind the picture as in 1.3.0, no need to press them during the
  picture" (whether the bridge without `-b` exits on a long Back is for the live run). FAQ/SECURITY already neutral.
  The docs' own "close the program or unplug the USB cable" advice was left as is (not in this round's list).
- Adv 3 (a plain `deploy` does not check that an old `-b` bridge died after `pkill -9`; also in the base):
  follow-up, not in 1.3.1.
- Checks: buttons_flag, bridge_left_after_buttons_run, notices, launcher_131, bridge_back, start_notice, deadman,
  deploy_guard: 198 passed; docs test file (`not_yet_tried_mark`): 27 passed; ruff on the 3 code + 2 test files:
  All checks passed. NEG (ref `8ee6a21`, the 3 code files): adversary test, `-k bridge_left_line`, `-k held_again`,
  `-k calm_and_says`: all `NEG OK`.

## Not verified

- On real goggles nothing of this lane (no live run by rule): the default start without `-b`, the notice, the new
  `BACK_STOPPED` text on screen.
- Whether the upstream bridge without `-b` still shows its waiting-screen text `PRESS BACK TO EXIT` (binary
  string; 1.3.0 started it without `-b` too, so the default looks as in 1.3.0).

## Cost notes

- Lane b2 (about 25 replies): most turns went to reading lane b's plan/status and the launcher/deploy slices to
  find every Back-dependent place; cheaper: lane b's status could list "places that assume -b" as one table.
- Round 1 fixes (about 12 replies): most went to locating the test rig and pinned strings; one extra run for the
  80-column notice limit in `test_notices.py`; cheaper: the prompt could name that width rule.
