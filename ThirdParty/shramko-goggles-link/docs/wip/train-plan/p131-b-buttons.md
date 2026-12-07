# P131-B buttons: goggles buttons no longer reach DJI's hidden menu during the picture

Branch `p131-b-buttons` from the 1.3.1 base on `main`. Read `p131-00-common.md` first (contract 2 is yours to
provide, contract 4 gives your docs wording, Q1 decides stage 2b) and `00-common.md` (device-safety rules).
Code read: `train-1` `5b8c76b`. Cause analysis: vault note "Shramko Goggles Link — крупный OSD после сеанса (разбор
02.12)", sections "Кандидаты по вероятности" (candidate 1) and "Линия buttons (1.3.1)".

## Goal

- The bridge runs with `-b`: it grabs `gpio_keys` and `omc_keys` (`EVIOCGRAB`), swallows the 5D, and ends itself on
  a short Back click or Back held 1.5 s (ignored the first 2 s). DJI's hidden menu gets no presses while our
  receiver runs (candidate 1 of the large-OSD report).
- Back = a normal stop, on both sides: the watchdog sees the bridge gone and brings the stock state back at once;
  the PC sees `GogglesLost`, asks `ended_on_goggles(adb)` (contract 2) and ends calmly with rc 0 (lane A prints
  `BACK_STOPPED`), never redeploys, never prints RECOVERY.
- Docs of the train: buttons and Back, one copy per PC (texts of contract 4), the getenforce note (D3), and the site
  hint cards (D2, site repo, text only).

## Non-goals

- Forwarding any button to DJI or to the PC (the bridge forwards nothing; changing the binary is out of scope: no
  rebuild of `eyepiece_bridge`, its sha in `SHA256SUMS.txt` stays).
- Undoing settings a 1.2.0/1.3.0 user already changed by blind presses (docs tell how to reset them).
- Launcher code: the Back branch in `stream_rounds`, READY text and notices are lane A's (contracts 2 and 4).

## Entry points (5b8c76b)

| What | Where |
|---|---|
| Bridge start (no `-b` today) | `orchestrator/deploy_goggles3.py` `deploy()`, step `[6/6] start bridge + forward` (`setsid sh -c "exec %s -l /data/local/tmp/eyepiece.log"` with `BRIDGE_REMOTE`) |
| Every bridge kill | `deploy()` (earlier receiver; step 5), `stop_receiver()`, `uninstall()`: `busybox pkill -9 eyepiece_bridge`; watchdog `act()` |
| PC stop through the watchdog | `deploy_goggles3.stop_by_watchdog()` (returns False and logs "did not finish the stop" when the state is already `done`), `stop_receiver()`, `restore_stock_ui()` (defect E path), `restore_enforcing()` |
| Watchdog loop and rules | `goggles-mods/dist/natartos_watchdog.sh`: `rx()` (`pidof eyepiece_bridge` + `/proc/<pid>/io`), `clients()`, main `while` loop (rules: keep-alive, stop file, stall, no client, grace), `act()`; harness `tests/watchdog_harness.py`, tests `tests/test_watchdog_sh.py`, `tests/test_g8r4_review.py` |
| PC side of a lost link | `eyepiece-pc/eyepiece_pc.py` raises `GogglesLost` ("the goggles stopped answering (connection closed)") in its reader; launcher `stream_rounds()` (lane A) |
| Bridge behaviour with `-b` (binary strings, natartos `f51ba1d` `mods/eyepiece/bridge/eyepiece_bridge.c`) | log lines `back: buttons grabbed (gpio_keys%s)`, `back: key %s at +%.2f s`, `Back clicked` / `Back held` + `exiting`, `back: grab %d failed: %s`, `back: cannot open gpio_keys: %s`; on-screen text `PRESS BACK TO EXIT` (waiting screen); option `-b  exit on Back key (menu launches)` |
| Docs | `README.md` (Status line, usage), `docs/warnings.md` (sections "What the program does on the goggles", "How the goggles get back to normal"), `docs/FAQ.md`, `SECURITY.md`, `docs/STATUS.md`, `docs/agent-map.md` |

## Device-safety analysis

How this lane could harm or strand the goggles: (1) the bridge holds the buttons; if it lives on after the session
(PC gone, PC not noticing Back, a hung bridge), the user has no 5D and no Back in the DJI menu; (2) if the power key
sits on `gpio_keys`, a grab could swallow a power-off by button (not known from code: power is most likely handled
by the MCU, verified only by G8 H6/H7); (3) a Back exit the PC reads as "goggles lost" would redeploy at once and
trap the user in the receiver; [item 2 revised below by the lead's input map] (4) a new watchdog rule that fires during deploy (bridge killed and restarted on
purpose) would undo a deploy half way; (5) a stop path that misreads the watchdog's finished stop prints the
RECOVERY text (reflash!) on a healthy stop (run 5 defect E).

**Item 2 after the input map (lead, 2026-12-02 10:13, read-only under the lock; facts in `docs/wip/p131-g8.md`).**
`gpio_keys` (event0) declares only KEY_ENTER (28) and KEY_BACK (158), no KEY_POWER (116): the risk "the power key
sits on `gpio_keys`" is ruled out by the bitmap. `ext_key` (event2) and `omc_keys` (event3) are virtual and declare
every key code, so their bitmap proves nothing. `-b` grabs event0 and event3 (upstream `eyepiece_bridge.c`
lines 180-232, acts only on KEY_BACK); `omc_keys` is a uinput device that `dji_glasses` itself creates, so a power
press `dji_glasses` handles is handled before our grab could see it. Still open: another process reading KEY_POWER
from `omc_keys`. **Lead decision: lane b is not redesigned; it does not ship without G8 H6/H7 (owner steps, stop
status OWNER).** G8 addition for lane b: during the whole lane-b live session, before asking for the owner's hand,
log `getevent -l` on `/dev/input/event0`, `event2` and `event3` (read-only, needs the live run: under enforcing
`getevent` gets "Permission denied"), so the owner's one power press also shows which device carries it. Lane b
starts in the second wave, with lane d.

**Invariant (rule): the goggles' buttons belong to the goggles whenever no PC session is actively showing the
picture; every way our bridge ends (Back, crash, kill, PC gone) leads to the stock `dji_glasses` through the
watchdog within seconds, without waiting for the PC; the PC only reads and confirms.** Consequences: the watchdog
acts on "bridge gone" only after a PC client was seen in its own session (never during deploy); the PC never
restarts a receiver after a Back exit; a bridge that survives `kill -9` is logged and reported with the power-cycle
line (the grab ends with the process or at power-off; no autostart exists, so a power cycle always frees the
buttons).

## Stages

1. **Watchdog rule "receiver ended"** (think). In `natartos_watchdog.sh`: after `seen=1` (a client was seen), an
   empty `pidof eyepiece_bridge` on two consecutive ticks -> `why="the receiver ended on the goggles"`; this rule
   sits after the keep-alive rule and before "never act while frames flow" (no bridge = nothing flows). In `act()`:
   after `pkill -9`, up to 2 s for `pidof eyepiece_bridge` to be empty; still there -> log "WARNING: the receiver did
   not end; the goggles buttons may stay held until power-off" and carry on with the restore (never loop). Update
   `SHA256SUMS.txt`. No `tr` on `/proc` (run 4 defect 1); reuse `rx()` output or one `pidof`.
   Ready: `tests/test_watchdog_sh.py` new cases through `tests/watchdog_harness.py`: (a) client seen, bridge pid
   vanishes, keep-alives continue -> `acting: the receiver ended on the goggles` within 3 s, state `done`;
   (b) no client ever (deploy window), bridge absent then present -> no act; (c) fake `kill -9` leaves the pid ->
   WARNING line once, restore still runs, state `done`; the existing cases all still pass. Style sample: the
   existing cases in `tests/test_watchdog_sh.py`.
2. **Bridge with `-b`, PC reading of a Back stop** (by spec). `deploy()`: `exec %s -b -l ...`. New
   `ended_on_goggles(adb)` per contract 2 (read-only: `pidof eyepiece_bridge`, `tail -n 20` of `eyepiece.log`;
   timeout 5 s; any exception -> False). `stop_by_watchdog()`: state already `done` at entry -> log "the watchdog on
   the goggles had already set their own state back" and return True (the state file is cleared by
   `start_watchdog` each session, so `done` is this session's).
   Ready: `tests/test_bridge_back.py` with `tests/fake_adb.py`: deploy's command list starts the bridge with `-b`
   before `-l`; `ended_on_goggles` True for log tail `Back clicked\n exiting` and no pid; False with a pid, with no
   Back line, with an adb timeout; `stop_by_watchdog` on `done` returns True with no "did not finish" line. Style
   sample: `tests/test_stock_restore.py` and `tests/test_uninstall_unfinished_stop.py`.
   **2b (only if Q1 = unfixed in 1.3.0, think):** `restore_stock_ui()`: when the root shell cannot see any
   `dji_glasses` but `init.svc.dji_glasses=running` and the watchdog state is `done`, accept as stock (log the
   reason), no `_recovery`. Ready: fake-adb case of run 5 defect E -> no RECOVERY text, return within 3 s.
3. **Docs** (by spec). `docs/warnings.md`, `README.md`, `docs/FAQ.md`, `SECURITY.md`: during the picture the
   goggles buttons are held by the receiver (5D does nothing), Back ends the picture and the goggles return to
   their own menu; 1.2.0/1.3.0 users: presses during the picture may have changed DJI settings, reset them in
   Settings (menu item not verified, say so); one copy per PC (contract 4 wording); D3 getenforce sentences in
   `docs/warnings.md` and `docs/agent-map.md`; `docs/STATUS.md` line. No timing promise beyond what G8 measures
   (Back -> stock "within a few seconds" until H3 gives a number). D2: site hint cards, branch `p131-d-site` in the
   site repo, text only (direction: Q5 default).
   Ready: `tests/test_notices.py`-style grep test is not needed; the reviewer checks every sentence against the
   code and G8; G6 sign-off for `docs/agent-map.md`.

## Negative controls

- Stage 1: `neg_control.py --repo <worktree> --ref <base> --files goggles-mods/dist/natartos_watchdog.sh
  goggles-mods/dist/SHA256SUMS.txt -- python -X utf8 -m pytest -q tests/test_watchdog_sh.py -k "receiver_ended or
  hung"` -> `NEG OK`.
- Stage 2: `--files orchestrator/deploy_goggles3.py -- python -X utf8 -m pytest -q tests/test_bridge_back.py` ->
  `NEG OK` (fails on import of `ended_on_goggles` and on the missing `-b`).
- Case (b) of stage 1 is a "must not act" test: it passes on the base too; it guards against an over-eager rule, so
  state that in Status instead of a NEG.

## What the adversary reviewer should attack

- Can the "receiver ended" rule fire during deploy, during a redeploy after `GogglesLost`, or during `uninstall`
  (which kills the bridge while its own watchdog watches)? Note `uninstall()` kills the bridge after `take_guard`;
  `seen` must be 0 there (no client in an uninstall session) - prove it with a harness case.
- A Back press in the first 2 s, a Back press while the PC is in an encoder probe (no client for up to 25 s): what
  does the PC print, does it redeploy?
- `ended_on_goggles` false positives (an old `Back clicked` line from a previous session: deploy removes
  `eyepiece.log` before the bridge start - check it still does) and false negatives (log not flushed: bridge exit
  vs `tail` race; allow one retry after 1 s).
- `stop_by_watchdog` returning True on a stale `done` after a failed `start_watchdog`.
- Docs: no promise the code or G8 does not back; menu item names of DJI marked unverified.

## Status

- [x] 1. watchdog rule + harness cases, SHA256SUMS, NEG. Rule `gone` (empty `rx()` two ticks, `seen=1`) sits
  after the keep-alive rule and before the flowing check (`why=${lost:-the receiver ended on the goggles}`);
  `act()` waits up to 2 s after `pkill -9` (one WARNING, never loops). 5 new cases in `test_watchdog_sh.py`;
  watchdog sh/blind_stop/deadman/deploy_guard/g8r4 tests: 173 passed. The two "never fires" cases (deploy
  window, uninstall session) are must-not-act guards: they pass on the base too, so no NEG for them; the NEG
  rests on cases (a), (a2) and (c). NEG (ref `train-131`, files watchdog + SHA256SUMS, `-k "receiver_ended or hung"`):
  `NEG OK`, 3 failed (a, a2, c), 2 passed (the must-not-act guards) on the base.
- [x] 2. `-b`, `ended_on_goggles`, `stop_by_watchdog` on `done` + tests, NEG. `deploy()` starts
  `exec <bridge> -b -l /data/local/tmp/eyepiece.log` (log still removed first, so a Back line is this session's).
  `ended_on_goggles(adb, timeout=5)`: one read-only command `echo pid=$(pidof eyepiece_bridge); tail -n 20
  <log>`; True only with an empty pid and `Back clicked`/`Back held` in the tail; one retry after 1 s when the
  pid is empty but no Back line yet (flush race); any exception or an answer without `pid=` -> False.
  `stop_by_watchdog()`: state `done` at entry -> logs "the watchdog on the goggles had already set their own
  state back", returns True, sends no stop request (stale `done` after a failed `start_watchdog` is not possible
  unless its `rm -f` of the state file failed too). New `tests/test_bridge_back.py`: 13 passed; deadman,
  deploy_guard, stock_restore, uninstall_unfinished_stop, g8r4_review: 142 passed; ruff clean. NEG (ref
  `train-131`, file `orchestrator/deploy_goggles3.py`): `NEG OK`, 12 failed, 1 passed on the base (the passing
  one is the "no watchdog -> False" guard).
- [x] 2b. skipped: fixed in 1.3.0 by `bd8b9a3` (rule E: `restore_stock_ui` takes the watchdog's verdict via
  `_blind_verdict` when the shell is blind under enforcing; in `v1.3.0` and `origin/main`, pinned by
  `tests/test_blind_stop.py`; the local `main` ref is stale at `f27650e`). Per Q1 only the Back test was added:
  `test_quit_after_a_back_stop_with_a_blind_shell_prints_no_recovery` in `tests/test_bridge_back.py` (watchdog
  `done` + act "the receiver ended on the goggles", blind shell -> `stop_receiver` prints BLIND_OK, no RECOVERY).
  bridge_back + blind_stop: 31 passed; ruff clean. NEG (ref `train-131`, file `orchestrator/deploy_goggles3.py`,
  `-k back_stop_with_a_blind`): `NEG OK` (fails on the base: no `done` handling in `stop_by_watchdog`).
- [x] 3. docs: `docs/warnings.md` (receiver holds buttons, Back, D3 getenforce, old-version reset, one copy),
  `README.md`, `docs/FAQ.md`, `SECURITY.md`, `docs/STATUS.md` (Buttons 1.3.1), `docs/agent-map.md` (D3 + buttons).
  No timing number for Back (said: not yet timed, a few seconds); DJI menu item marked not verified; power button
  during the picture marked as awaiting G8 H6/H7. Request to lane A/lead: READY/BACK_STOPPED wording is paraphrased,
  not quoted; recheck against `notices.py` at review. D2: site repo branch `p131-d-site` (from main), commit
  `ff9658a`: only hint card with "вы" in the goggles block was `dlWaiting` ru/uk -> "ты"; pl/en unchanged (Q5);
  site not rebuilt, not deployed, not pushed.
- [x] G4 PASS: 187 passed (pytest on test_watchdog_sh, test_bridge_back, test_g8r4_review, test_deploy_guard, test_blind_stop, test_deadman; log review-131/gates-p131-b-G4.log); G5 PASS: ruff on the 4 changed .py files, 0 new findings vs train-131 (all "All checks passed!"; log gates-p131-b-G5.log); G6 PASS: scan_injection 0 hard, 0 notice (log gates-p131-b-G6.log); review `SHIP`: not run by the gate runner
- [x] Review round 1 fixes (findings `review-131/b-r1-review.md`, `b-r1-adversary.md`), commits `23e69e6`, docs
  commit after it. All findings fixed, none rejected:
  - review #1 (major) + adversary F2: the "receiver ended" rule is armed only by a receiver pid that started after
    this watchdog (`pre` = pids at the start, cleared once none runs, so a reused pid counts as new), not by
    `seen`; a client on an earlier receiver never arms it; Back on the waiting screen before any client now acts.
    Tests (a)/(a2) now model deploy's kill + restart (`DEPLOY_RESTART`); 3 new harness cases. NEG (ref `69b9b89`,
    watchdog + SHA256SUMS, `-k "earlier or waiting_screen"`): `NEG OK`, 3 failed on the old code.
  - review #2, adversary F3, F4, F1 (`deploy_goggles3.py`): `_bridge_pids` (no own `pid=` line = doubt, False,
    never raises); `BACK_LINES` + `fb_stop seen (long-hold Back)`, pinned against the binary's `-> exiting`
    strings; pid + Back line = still exiting, up to 3 more reads 1 s apart; `report_bridge_left` after the PC's
    pkill in `stop_receiver` and `uninstall` (pidof only, 2 reads, one `BUTTONS_HELD` line through warn, never a
    second kill). `test_deploy_guard` exact uninstall list gets the two `BRIDGE_PID_CMD` reads. NEG (ref
    `69b9b89`, `deploy_goggles3.py`): `NEG OK`, 7 failed, 5 passed on the old code.
  - review #3: README, warnings, FAQ, SECURITY button/Back sentences carry "not yet tried on real goggles";
    test `test_button_behaviour_sentences_carry_the_not_yet_tried_mark` (the lead removes mark + test after G8
    H2-H5). NEG (ref `23e69e6`, 4 pages): `NEG OK`, 4 failed.
  - Checks: watchdog_sh, bridge_back, g8r4_review, deploy_guard, blind_stop, deadman, stock_restore,
    uninstall_unfinished_stop: 219 passed; one_restorer 8 passed; adversary + review r1 tests on this tree:
    5 passed; `ruff check .` clean. Not run: the whole G4 suite (lead's).
  - G8 gap for the lead: S4 should also check that copy 2's watchdog state is `watching` after READY and its log
    has no `acting:` line before Ctrl+C.
- [x] SHIP: reviewed head 3bd2c360732e2a2c8973e27eb21bb4db50e1fd0f; review files C:/dev/ggl-wt/review-131/b-r2-review.md, C:/dev/ggl-wt/review-131/b-r2-adversary.md (adversary: 0 blocker, 0 major, 1 minor R2-1); live notes: b: G8 S4 (taskkill /F copy 1, then start copy 2 at once) should also check: after copy 2 reports READY, the watchdog state is `watching` and natartos_watchdog.log has no `acting:` line before Ctrl+C; that shows an earlier receiver killed by deploy does not set off the "receiver ended" rule
- [ ] G8 (lead): `getevent -l` log on event0, event2, event3 for the whole live session; H6/H7 by the owner (no ship without them)

## Cost notes
- Gates G4-G6 (gate run, lane b): most time went to the 6-file pytest run (264 s); cheaper: the gate runner should take a lane-file list for G4 and a per-file ruff compare against train-131 built in, instead of a full `pytest tests` and a repo-wide `ruff check .` (241 base findings).
- Stage 1 (lane b): most turns/time went to the shell-harness runs (173 tests 4m44s, NEG 3m); cheaper: run only test_watchdog_sh.py plus the 2 script-pin files (blind_stop, g8r4) instead of deadman/deploy_guard for a script-only change.
- Stage 2 (lane b): 9 replies; most turns went to finding a fake-adb helper for a successful `deploy()`
  (it is `test_deadman.deploy_armed`); cheaper: name that helper in the lane file's style samples.
- Stage 2b (lane b): ~10 replies; most went to tracing where the defect E fix lives (local `main` is stale,
  the fix is `bd8b9a3` in v1.3.0/origin/main); cheaper: the prompt should say "check `origin/main` or `v1.3.0`".
- Stage 3 (lane b): ~12 replies; most went to finding the D2 hint card in the site repo (it is `dlWaiting` in `web/src/i18n/*.ts`); cheaper: the plan should name that key.
- SHIP record (lane b, r2): 4 replies; the lane file and the two review files were read in full, which was enough; cheaper: a SHIP run could read only the review verdict line and the adversary's result line.
- Review r1 fix (lane b): ~30 replies; most went to the 7-min shell-harness run and to the exact uninstall command list test that pins every adb call; cheaper: a fast `-k` subset of test_watchdog_sh listed in the lane file, and the pinned-list tests named in the ownership table.
