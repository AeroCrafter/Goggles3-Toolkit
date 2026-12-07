# Patch 1.3.1: common contracts (written 2026-12-02)

Read first: `00-common.md` (device-safety rules 1-11, gates G1-G9). They bind every 1.3.1 lane unchanged.
Code read: `train-1` = **`5b8c76b`** (2026-12-02 07:54, "G8 run 5: live smoke of the gate-5 fix"), read-only
through `git show train-1:<path>`. `train-1` may still get small fixes before 1.3.0 is merged; every entry point
below is named by function and file. Lanes branch from `main` right after 1.3.0 is merged (lead's base commit,
see "Release order"). Branch `fix-x264-args` = `7731f89`, merge base with train-1 `569231d`;
`git merge-tree --write-tree train-1 fix-x264-args` is clean (no textual conflict).

Sources: `docs/wip/train-1-g8-run4.md` (item 6, defects 1, 2, 4; on train-1), `docs/wip/train-1-g8-run5.md`
(defect E), vault note "Shramko Goggles Link — крупный OSD после сеанса (разбор 02.12)" (sections "Кандидаты"
and "Линия buttons"), lead handoffs of 01.12 night and 02.12 morning (1.3.1 list), issue #48.

## Scope

| Lane | File | What | Live part |
|---|---|---|---|
| `p131-a-one-copy` | `p131-a-one-copy.md` | One running copy per PC (OS mutex, released by the kernel when the process dies). Second start: calm message, exits, touches nothing. `--uninstall` beside a running copy: waits for that copy to close, then continues by itself. Also owns the launcher wiring of lanes B and C (contracts 2-4). | G8 items S1-S5 |
| `p131-b-buttons` | `p131-b-buttons.md` | Bridge starts with `-b` (goggles buttons captured, DJI's hidden menu gets no presses). Back on the goggles = a normal stop: watchdog brings stock back at once, the PC says so calmly and exits rc 0 instead of redeploying. Docs of the train (buttons, one copy, getenforce note). | G8 items H1-H7 (owner's hands) |
| `p131-c-x264` | `p131-c-x264.md` | Land `fix-x264-args` (one slice per frame, High profile, `--x264-threads`) on the train base, plus a real-ffmpeg stream test. | G8 item X1 |
| `p131-d-update-notice` | `p131-d-update-notice.md` | "A newer version exists" notice from a static GitHub feed (design `upd-00-design.md`): new module, once a day in the background, nothing personal, fixed download page. | G8 item N1 |
| small items | this file | D1 old-layout watchdog file, D2 site "ты" (site repo, text only), D3 getenforce note | D1 in G8 item P0/U1; D3 docs by lane B |

Non-goals of the whole train: the Mac launcher (`mac/goggles_link_mac.py`, train M owns it), the deploy CLI
`deploy_goggles3.main()` (dev tool), Integra/Goggles 2, any change of the SELinux write path, release integrity (RI).

## Small items

**D1. "`natartos_watchdog.sh` of the old layout".** Meaning (found): the first t1-d build (`e09d9e7`, branch
`t1-d-deadman` only, never in a release) pushed the watchdog to `/vendor/natartos/natartos_watchdog.sh`; `3b65220`
moved it to `/data/local/tmp` because a `/vendor` copy replaced under a running shell kept `/vendor` rw. 1.3.0
pushes only `VENDOR_PAYLOAD` (no watchdog) to `/vendor`, so nothing new creates the old file, but nothing in
`deploy()` removes it either; `uninstall()` removes it (`rm -rf /vendor/natartos`). Only the owner's dev goggles
can carry it, and live check 4 item 6 ran `--uninstall` with rc 0 at 05:01 on 02.12 (`/vendor/natartos` gone,
then a fresh deploy), so it is very likely gone already. **Decision: no code.** G8 item P0 reads
`ls -l /vendor/natartos/` (read-only, rule 10) and records whether the file is there; item U1 (uninstall) removes it
in any case. If P0 finds it, the lead notes it in the release notes as "dev-only leftover, removed by --uninstall".

**D2. Site hints addressed with "ты".** Text-only work in the site repo `C:/dev/shramko-drony-bydgoszcz`, branch
`p131-d-site` in that repo, owner: lane `p131-b-buttons` (it owns the train's user texts) or a text agent the lead
names; no code lane waits on it. Scope: the hint cards of the goggles page in every locale; one form of address
per locale, consistent with the rest of that page. Not read in this planning pass (instruction). Direction of the
change is an open question (Q5). Deploy of the site branch only after the 1.3.1 release, as in T1.

**D3. getenforce note (docs only, lane B).** Observation of live checks 4 and 5: after the watchdog or the PC sets
SELinux back to enforcing, the root adb shell (`u:r:su:s0`) for a while reads `getenforce` as "Permission denied"
and `pidof`/`ps` no longer see `dji_glasses` or `/proc/uptime`; both mean enforcing, not a fault. The stock
`dji_glasses` is then confirmed by `init.svc.dji_glasses=running` and the watchdog log, not by its maps. Lane B
adds this as two sentences to `docs/warnings.md` (section "How the goggles get back to normal", for people who
check by adb) and to `docs/agent-map.md` next to the device-safety pointer (for agents doing live runs). It is
also the cause of run 5 defect E (see Q1).

## Contracts between lanes

1. **Instance guard** (lane A, new `orchestrator/instance_guard.py`):
   `acquire(name='ShramkoGogglesLink') -> Guard | None`; `Guard.release()`; `wait_free(timeout_s, on_wait) -> Guard | None`.
   Windows: named mutex `Global\ShramkoGogglesLink-1` (all user sessions), created with an explicit DACL that
   grants SYNCHRONIZE to Authenticated Users and opened for SYNCHRONIZE only; access denied on it = another copy
   (None), never a fallback to `Local\` (review a r1 finding 1). macOS/Linux: `fcntl.flock(LOCK_EX|LOCK_NB)` on `<tempdir>/shramko-goggles-link.lock`.
   The kernel releases both when the process dies; there is no lock file to go stale and no time-out logic.
   Nothing in the guard talks to USB, adb or the goggles. No other lane imports it.
2. **Back stop** (lane B provides in `orchestrator/deploy_goggles3.py`, lane A calls in `shramko_goggles_link.py`):
   `deploy.ended_on_goggles(adb) -> bool`: read-only (rule 10 commands only, timeout 5 s, never raises): True only
   when no `eyepiece_bridge` runs AND the tail of `/data/local/tmp/eyepiece.log` holds the bridge's own Back line
   (`Back clicked` or `Back held`, strings of the shipped binary). Any error or doubt = False (old behaviour:
   wait and redeploy). Lane A: in `stream_rounds`, `except eyepiece_pc.GogglesLost`: if
   `deploy.ended_on_goggles(adb)`, print `notices.BACK_STOPPED` and `return` (the launcher's `finally: stop_once()`
   does the checked stop as today); else unchanged.
3. **x264 option** (lane C provides `--x264-threads` in `eyepiece-pc/eyepiece_pc.py`, lane A in the launcher):
   lane A adds `'--x264-threads'` to `STREAM_PREFIXES` and this usage line after the `--encoder=` line, verbatim
   from `7731f89`:
   `  --x264-threads=<n>        processor encoder only: 1 (default) = one slice per frame;` /
   `                            more is faster on a weak PC but may break the picture`.
   Lane A also takes `test_launcher_passes_option_on` from `7731f89:tests/test_x264_args.py` into its own test file.
4. **Texts** (lane A owns `orchestrator/notices.py`; wording rule R40: calm, nothing to type, no extra click):
   - `ALREADY_RUNNING`: "Shramko Goggles Link is already running in another window. This window does nothing and
     closes by itself. To stop the picture, close the other window."
   - `UNINSTALL_WAITS`: "Shramko Goggles Link is still running in another window. Close that window; the removal
     starts here by itself as soon as it is closed."
   - `UNINSTALL_NOT_DONE` (after the 10-minute wait ends without the other window closing, or Ctrl+C): "Nothing
     was removed, because the other window is still open. Close that window, then start the removal again."
   - `BUSY_OTHER_MODE`: "Shramko Goggles Link is running in another window, so {mode} was not started. Close that
     window first." (`{mode}` = `--selfcheck`, `--restore-usb`, `--scan-report`)
   - `BACK_STOPPED`: "You pressed Back on the goggles: the picture has stopped and the goggles show their own
     menu again. To show the screen again, start Shramko Goggles Link again."
   - READY line in `on_picture` (lane A): "Put the goggles on. Leave this window open; to stop, press Back on the
     goggles, close this window or press Ctrl+C."
   Lane B writes the docs sentences for both behaviours (one copy, Back) from these texts.
5. **Exit codes**: second copy = rc 3 (`ALREADY_RUNNING`, `BUSY_OTHER_MODE`); `run()` does not ask "Press Enter"
   for rc 3: it waits 10 s and closes when it owns its console. Back stop = rc 0. `--uninstall` after waiting = its
   own result (0 or 1, as 1.3.0).

6. **Update notice** (lane D provides `orchestrator/update_notice.py`, lane A calls in `shramko_goggles_link.py`):
   in `main()`, plain stream start only, right after `show_start_notice()`:
   `update_notice.at_start(__version__, argv, PAGE, say, log_only)` (never raises, never waits on the network;
   lane A still wraps it in `try/except Exception` -> `log_only`); where the model is known (after
   `reach_service_mode`, and at the not-Goggles-3 refusal) `update_notice.remember_device(name)`; `check_argv`
   accepts `--no-update-check` with usage line `  --no-update-check         do not look for a newer version on
   GitHub`; contract 4 gains the sentence appended to `START`: "Once a day this program asks GitHub whether a
   newer version exists. Nothing about you or your goggles is sent. To switch this off, start it with
   --no-update-check." Until D is merged, A's tests monkeypatch `update_notice`.

## File ownership (each file exactly one lane)

| File | Lane |
|---|---|
| `shramko_goggles_link.py` (guard call, rc 3 in `run()`, `stream_rounds` Back branch, `STREAM_PREFIXES`, usage, READY line) | a |
| `orchestrator/instance_guard.py` (new) | a |
| `orchestrator/notices.py` | a |
| `tests/test_instance_guard.py`, `tests/test_launcher_131.py` (new) | a |
| `tests/test_notices.py`, `tests/test_start_notice.py` (only if the new constants need the banned-phrase scan) | a |
| `orchestrator/deploy_goggles3.py` (`deploy` bridge start line, `ended_on_goggles` new, `stop_by_watchdog`, `restore_stock_ui` if Q1) | b |
| `goggles-mods/dist/natartos_watchdog.sh`, `goggles-mods/dist/SHA256SUMS.txt` | b |
| `tests/watchdog_harness.py`, `tests/test_watchdog_sh.py`, `tests/fake_adb.py` | b |
| `tests/test_bridge_back.py` (new) | b |
| `README.md`, `docs/warnings.md`, `docs/FAQ.md`, `SECURITY.md`, `docs/STATUS.md`, `docs/agent-map.md` | b |
| site repo `shramko-drony-bydgoszcz`, branch `p131-d-site` (D2, text only) | b (or a text agent the lead names; still one owner) |
| `eyepiece-pc/eyepiece_pc.py` (`_encoder_args`, `encoder_command`, `session`, `parse_args`) | c |
| `tests/test_x264_args.py`, `tests/test_x264_stream.py` (new), `docs/wip/fix-x264-args.md` | c |
| `orchestrator/update_notice.py`, `tests/test_update_notice.py`, `tests/update_feed_fixtures/`, `tests/update_stub_server.py`, `tools/update_feed_check.py`, `tests/test_update_feed_check.py` (all new) | d |
| `packaging/ShramkoGogglesLink-Setup.spec` (only `'update_notice'` in `hiddenimports`) | d |
| branch `update-feed` of the main repo (`latest.json`, `.nojekyll`; Pages source) | lead only |
| `docs/wip/train-plan/p131-<lane>*.md` (`## Status`, `## Cost notes`) | its lane |
| `__version__`, `goggles-release.json`, release notes, `docs/wip/p131-g8.md` (live report) | lead only |

A lane that needs a change in another lane's file writes the request into its own `## Status` and works against
the contract; it never edits that file.

## Release order

1. Lead: 1.3.0 merged to `main`; base commit `p131-base` on `main` (only if needed: nothing is planned in it).
2. Lanes A, B, C branch from that commit in parallel worktrees (`git worktree add`).
3. Merge order: **C** (smallest, already reviewed by its NEG run), then **B** (provides contract 2), then **D**
   (provides contract 6, touches no launcher code), then **A**
   (wires contracts 2-3; its tests monkeypatch `deploy.ended_on_goggles` until B is merged, then the lead runs them
   on the merge). Each merge needs a `SHIP` from one adversary review.
4. Once per train: G1-G6 on the merge, G7 build + `--selfcheck` of the exe, G8 list below, then release 1.3.1,
   then the site branch D2. Update feed: before the release the lead publishes `latest.json` with `latest`
   "1.3.1", `serial` 1 (baseline, no notice); for every later release the feed changes only after the installer
   was downloaded from the live site and its SHA-256 checked (`upd-00-design.md`, "When the file changes").

## Gates

| Gate | Lane A | Lane B | Lane C | Once per train (lead) |
|---|---|---|---|---|
| G1 DUML | - | - | - | yes |
| G2 sender `--encoder libx264` | - | - | yes (its encoder) | yes |
| G3 waiting scenes | yes (launcher changed) | - | - | yes |
| G4 tests: own new/changed files | yes | yes (incl. `test_watchdog_sh.py`, `test_g8r4_review.py`, `test_deploy_guard.py`) | yes | full suite |
| G5 ruff | changed files | changed files | changed files | repo |
| G6 injection scan | yes | yes (`docs/agent-map.md` is agent-steering: lead signs off) | yes | yes |
| G7 build + `--selfcheck` | - | - | - | yes |
| G8 live | - | - | - | yes, list below |

Rule for every lane (quoted, binding): "The launcher must never be started 'to check the arguments' with any
flags outside a task with a live run. Argument parsing is checked by tests and by `--selfcheck` of the built file.
Reason: an old version starts a normal live run on an unknown flag (permissive, remount of /vendor, stream into the
goggles)." Lanes do not touch goggles, adb or USB at all; only the lead's G8 does.

## G8: the one live-check list of 1.3.1

Lead only, once, on the built exe (G7), lock `C:/dev/.goggles-lock` held for the whole list, Integra unplugged or
off (rule 3). Evidence per step in `U:/Temp/goggles-video/p131/<step>/` (console + runlog of every program start,
`state.txt` = the read-only state poll of run 4: `getprop init.svc.dji_glasses`, `getenforce`, natartos maps count,
`pidof eyepiece_bridge`, `mount | grep vendor`, watchdog state and log). Steps H1-H7 are the owner's visit and run
back to back; all other steps need no one.

| Step | What | Pass |
|---|---|---|
| P0 | Before the owner: no program running, read-only state; `ls -l /vendor/natartos/` (D1) | state recorded; D1 file present or absent recorded |
| H1 | **Stock path from powered-off goggles** (owner: power-off, power-on, photo of Settings > Display), then the exe with no flags | READY <= 60 s from start; stats ~100 fps (hardware encoder) |
| H2 | During the picture, 5D presses (owner) | picture unchanged, no DJI menu appears; `eyepiece.log` has `5D: swallowed`-type lines or no key lines, and no `back:` exit |
| H3 | Short Back (owner) | eyepiece leaves the PC picture <= 3 s and the DJI home screen is back <= 20 s (the stock interface restarts; measured 13 s and 15 s); console prints `BACK_STOPPED`, rc 0, no RECOVERY text, no redeploy; `state.txt` +10 s stock (svc running, enforcing, no bridge, `/vendor` ro, watchdog `done`) |
| H4 | Lead restarts; Back held 2 s (owner) | as H3 (log line `Back held`) |
| H5 | Lead restarts, then closes the window (WM_CLOSE) without Back; owner moves the 5D and opens Settings > Display, photo | DJI menu moves (grab released); photo equal to H1's photo; stock state as H3 |
| H6 | Lead restarts; owner short-presses power once during the picture | same reaction as stock goggles (battery level shown, no power-off); picture continues; then lead Ctrl+C: rc 0, stock state |
| H7 | Lead restarts; owner holds power 2 s during the picture, waits 10 s, powers on again | goggles switch off as stock goggles do (the grab does not swallow power-off); after power-on stock state, no bridge, no watchdog process (reboot clears everything). If they do NOT switch off: stop the list, Back or close the program, mark `-b` as release blocker |
| X1 | `--encoder=libx264` | READY <= 60 s; `send_fps` 45-50 over 120 s; goggles `shown` counter grows >= 45/s; `eyepiece.log` no decoder error lines; console no "stopped answering"; Ctrl+C rc 0, stock state. Program log line `picture confirmed: ... + libx264 at 50 fps` |
| S1 | Copy 1 streaming (no flags); start copy 2 (no flags) | copy 2 prints `ALREADY_RUNNING` within 3 s of its start (runlog creation time), rc 3, its runlog has zero adb/USB lines; a copy that owns its console window then keeps it open 10 s so the text can be read (contract 5), so its process ends about 10 s later; copy 1 `shown` keeps growing, no GogglesLost |
| S2 | Copy 1 streaming; start `--uninstall` | uninstall prints `UNINSTALL_WAITS` and does nothing else (runlog: zero adb lines while waiting); lead closes copy 1 (WM_CLOSE); uninstall continues by itself: rc 0, `UNINSTALL_DONE`, `/vendor/natartos` absent (D1 file gone), no leftover watchdog shell (`ps` read-only, run 4 check), enforcing |
| S3 | Copy 1 streaming; `--selfcheck` | `BUSY_OTHER_MODE`, rc 3, copy 1 unaffected |
| S4 | Copy 1 streaming; `taskkill /F` copy 1 (both processes); start copy 2 at once | copy 2 gets the guard (no "already running"); its deploy takes over through `take_guard` as 1.3.0; READY; Ctrl+C rc 0, stock |
| S5 | End: fresh start, 60 s picture, Ctrl+C | rc 0, stock state, no RECOVERY text |
| N1 | Network adapter off (lead), plain start; then network on, fresh start | READY time within 2 s of S5; runlog has `update check:` lines (failed, then 200/304 from Pages), console shows no update line (feed = 1.3.1) |
| D3 | During S2/S5 stops: `getenforce` and `pidof dji_glasses` every 5 s for 60 s after the stop | recorded for the docs sentence (no pass/fail) |

Not live in this train (stated in the report): two Windows user sessions (needs a second account; unit-tested),
PC sleep with two copies, a hung bridge in D-state (harness only), a pulled cable.

## Owner's hands (one visit, about 12 minutes; the lead has everything running before calling)

Ask once, with this whole list. The lead starts and stops the program; the owner only touches the goggles and his
phone and says what he sees after each numbered step.
1. If the goggles are on: hold the power button 2 s to switch them off; wait 10 s. Switch on: press the power button
   once, then press it again and hold 2 s. Wait for the DJI home screen.
2. With the 5D button open Settings > Display, take a phone photo of the screen, press Back until the home screen.
3. Say "ready". The lead starts the program and says "picture is on" (up to 1 minute). Put the goggles on.
4. 5D: up 3 times, down 3 times, press in once. Say: did the PC picture stay, did any DJI menu show?
5. Press Back once, short. Say what you see within 3 seconds.
6. The lead says "picture is on" again. Hold Back for 2 seconds. Say what you see.
7. The lead says "picture is on", then closes the program. Move the 5D: does the DJI menu move? Open Settings >
   Display, phone photo, Back to home.
8. The lead says "picture is on". Press the power button once, short (not hold). Say what happened.
9. The lead says "picture is on" again. Hold the power button 2 s. Say whether the goggles switched off. Wait 10 s,
   switch on as in step 1 and wait for the home screen. Done; leave the goggles on and connected.

## Open questions for the lead (each has a default; lanes work on the default)

- Q1. Defect E of run 5 (false RECOVERY text after a stop the watchdog finished, because the enforcing root shell
  cannot see `dji_glasses`) is open on `5b8c76b`. The Back stop of lane B hits exactly that path. **Default: if 1.3.0
  ships with it unfixed, lane B fixes it in `restore_stock_ui` (trust `init.svc.dji_glasses=running` plus watchdog
  state `done` when `/proc` is unreadable) as its stage 2b; if 1.3.0 fixed it, lane B only adds the Back test.**
- Q2. Old versions do not take the guard (1.3.0 beside 1.3.1). **Default: accept; no goggles-side "another PC
  session" check** (the watchdog deletes its keep-alive file each second and adbd keeps dead forwards ESTABLISHED,
  so every goggles-side signal tested in this plan gives false positives after a killed program).
- Q3. Second plain start: only the message, or also bring the first window to the front? **Default: message only**
  (bringing to front needs a pid/hwnd file and a Windows foreground-lock workaround).
- Q4. After Back: program exits (rc 0) or stays waiting for Enter to restart? **Default: exits** (R40: nothing to
  type; the user restarts it the way he started it).
- Q5. D2 direction: unify the hint cards to "ты" (reading of the handoff 01.12: "подсказки-карточки сайта на «ты»
  (сейчас вперемешку с «вы»)") or to "вы". **Default: "ты" in the hint cards of ru/uk, matching the handoff; pl/en
  unchanged unless they mix forms too.**
- Q6. `--uninstall` waiting for the other copy: time limit? **Default: 10 min, then exit rc 3 with
  `ALREADY_RUNNING`-style text; Ctrl+C or closing the window ends the wait without touching the goggles.**

## Status

- [x] Sources read (train-1 `5b8c76b`, `fix-x264-args` `7731f89`, run 4/5 reports, vault OSD note, handoffs)
- [x] p131-00-common.md
- [x] p131-a-one-copy.md
- [x] p131-b-buttons.md (G8 H7 power-off added to the common list after the safety analysis)
- [x] p131-c-x264.md
- [x] consistency pass (contracts 1-5 named in each lane, every touched file in one row of the ownership table), push

## Cost notes

- p131 planning (2026-12-02, ~30 replies): most turns went to locating behaviour across train-1 files (launcher
  flag order, uninstall/take_guard, watchdog loop, bridge strings) and to the vault notes; saving
  `git show train-1:<file>` copies to the scratchpad once and reading slices from them was the cheap part. Cheaper:
  a per-release "where the stop paths are" section in `docs/agent-map.md` (deploy, stop, uninstall, watchdog
  rules, bridge flags) would have saved about 6 reads.
