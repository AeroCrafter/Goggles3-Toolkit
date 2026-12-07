# Lane fix-tmp-order: watchdog push refused in /data/local/tmp (hotfix on v1.5.0)

Base `eb5c37f` (= v1.5.0). Diagnosis: `C:/dev/ggl-wt/review-24/bugs/diag-1600.md` sections 0-3.
Issues: #131 #136 #85 #76 #128 #71 #79 #87 #122. Fake adb and the shell harness only; no device, no launcher run.

## Status
- [x] E: D12 (`file_contexts` lines naming /data/local/tmp, filtered on the PC before the line cap) and D13
      (`selinux_candidates` count) in the H8 read set (`tmp_refusal_report`; `scan_report` passes its count) - a553cbf
- [x] A: read-only probe `TMP_PROBE` = `ls -ld /data/local/tmp 2>&1` (`tmp_probe`); refused = `permissive_first`
      (SELinux write, then watchdog push + start), else the 1.5.0 order - a553cbf
- [x] A2: watchdog `act()` with `WD_CLOSED` removes pid/stop/alive and writes its final state before
      `restore_selinux`; PC `_closed_stop` + `_closed_watchdog_stop` (devmem read decisive) - a553cbf
- [x] A3: closed order + firmware not in KNOWN_BUILDS + != 1 match: refusal before any write, no unwind - a553cbf
- [x] Uninstall: same order; watchdog with `WD_CLOSED=uninstall` removes its own files before SELinux - a553cbf
- [x] chmod: mode recorded by the probe; `WD_TMPMODE` to the watchdog + `tmp_mode_back` on the PC; unknown mode = no chmod - a553cbf
- [x] tests `tests/test_fix_tmp_order.py` (26), golden `tests/data/fix_tmp_order_1_5_0.json`, harness snapshot - bce47d4
- [x] H8 tests know D12/D13 (`test_h8_tmp_refused*.py`: read count 20, D13 reads whitelisted by exact text);
      D13 reads capped at `H8_TIMEOUT_S` (`selinux_candidates(timeout=)`; normal path unchanged) - 21b123f
- [x] NEG control (neg_control.py, ref eb5c37f, files deploy_goggles3.py + natartos_watchdog.sh + SHA256SUMS.txt):
      `NEG OK`, junit: tests=26 failures=26 errors=0 skipped=0
- [x] affected test files (42 files that import deploy_goggles3 / the harness): 758 passed, 15 failed, 4 skipped
      before the H8 test update; the 15 were the H8 exact-list tests (D12/D13), fixed in 21b123f; then
      h8 + h8_adv + fix_tmp_order + deploy_guard: 152 passed, 3 failed = the 3 launcher tests of
      test_deploy_guard.py, which return SECOND_COPY_RC because another lane's live `shramko_goggles_link.py
      --experimental-bridge` holds the machine-wide instance guard; the same 3 fail on eb5c37f now (neg_control
      run: "3 failed"), so not this change. Not re-run with the guard free.
- [x] gates run once (`scripts/gates.py --base origin/main`, at 21b123f): see "Gates" below

### Round 2 (adversary HOLD, review-24/fix-tmp-order-adversary.md, tests 4ff3cb7)
- [x] F1 - eedacb8. Watchdog with `WD_CLOSED`: no `done` written before `restore_selinux`; the state keeps
      `acting` through the one write, so the unchanged `WD_STOP` (waits while the state reads `acting`) cannot
      kill it before the write, from any sender (own stop, the next session's `take_guard`, the unwind); under
      enforcing its `cat` is refused and the wait ends by itself. Chosen over a new word `restoring`: a WD_STOP
      that waits on a second word changes its text, which the open-folder golden pins byte for byte, and
      take_guard sends WD_STOP before the probe, so a closed-only variant could not cover it.
      PC `_closed_watchdog_stop`: no state ends the wait while the devmem word does not read enforcing
      (`done`, `''` of the uninstall kind, anything); early end only on `watching` unanswered after WD_REACT_S;
      budget WD_FINISH_S (30 s) as 1.5.0. Past it with SELinux not enforcing the PC does NOT send WD_STOP: the
      watchdog is left running (only it writes enforcing), stop_receiver returns `left`, RECOVERY; --uninstall
      fails with "watchdog files were left". Uninstall kind still removes its state file before the write (no
      leftover file of ours); its guard is the PC's devmem wait. Its take_guard case (uninstall PC died mid-stop,
      next session within seconds): WD_STOP does not wait on a missing state file; the next session then finds
      permissive and adopts it (D3), so its own watchdog restores (= m4). Not changed.
- [x] F2 - eedacb8. `deadman.session_active` returns `UNGUARDED` (truthy) while `selinux_wrote and wd_pending`;
      the close handler still sends the request and says: "no watchdog was running on the goggles yet as far
      as this PC knows; SELinux stays permissive until the goggles are switched off: switch them off and on".
- [x] F3 - eedacb8. Closed --uninstall lists `/vendor/natartos` + our non-watchdog tmp files + inject pid
      right after its rm, while permissive (`_ours_left`); a leftover fails the uninstall after the stop. Text:
      "checked while SELinux was still permissive, right after the removal: /vendor/natartos and our receiver
      files in /data/local/tmp are gone. Not checked: the watchdog's own files there (its log, state and
      script); it removes them itself just before it sets SELinux back, and this PC cannot list that folder
      once SELinux is enforcing", then UNINSTALL_DONE. Open path: same final `ls -d` text as before.
- [x] m5 - restore_enforcing in the pre-guard window: "SELinux: no watchdog was started in this session, so
      nothing sets it back before the goggles are switched off; the PC writes nothing."
- [x] m6 - restore_stock_ui's 10-s wait, closed-folder sessions only: blind mid-wait (nothing visible +
      getenforce enforcing/denied) gives the rule-E verdict (BLIND_UNKNOWN on these units) instead of a false
      RECOVERY. Open path: no new command (golden unchanged). The order (PC first) is kept: request-first would
      make the PC blind for its UI check on every clean stop.
- [x] m7 - tmp_mode_back strips lines like tmp_probe.
- [x] m4 - pin test only (safe outcome: enforcing, PC wrote nothing, no RECOVERY). Text stays alarming ("did not
      finish the stop" + BLIND_UNKNOWN); no cheap safe fix (the PC cannot tell a closed folder while permissive).
- [x] tests `tests/test_fix_tmp_order_r2.py` (9), harness test now expects `acting` at the write; SHA256SUMS
      updated for the watchdog script
- [x] runs at eedacb8: lane + adversary + r2 = 40 passed; test_deadman, _m2, _progress, test_deploy_guard,
      test_h8_tmp_refused, _adv, test_uninstall_unfinished_stop, test_watchdog_cgroup, _cgroup_pc, _retry,
      test_watchdog_sh = 293 passed (the 3 launcher tests of test_deploy_guard passed: the guard was free);
      ruff on the changed files: all checks passed. Full gates.py not run (other lanes on this PC): lead.
- [x] NEG (neg_control.py, ref 16bb41c, files deploy_goggles3.py, deadman.py, natartos_watchdog.sh,
      SHA256SUMS.txt; r2 file minus the m4 pin, the 4 adversary tests, the changed harness test): `NEG OK`,
      junit tests=13 failures=13 errors=0, each for its own reason (kill before the write, 'ended' instead of
      'left', no UNGUARDED, old close text, ls after the stop, old m5 text, false RECOVERY, CRLF, 'done').

### Round 3 (live findings, review-25/fix-tmp-order-r3.md; live report r151 part 2, C11 F-acting, C12 F-statable)
- [x] 1 Probe = a write. `TMP_PROBE` = `ls -ld` + create/rename/remove of our own `/data/local/tmp/.ggl_probe_$$`
      (`touch`, `mv -f` to `.m`, `rm -f`; echo `tmp_write=ok|refused`). Closed = write refused OR ls denied with no
      listing; doubt (no answer) = 1.5.0 order, whose watchdog start then decides (2). The mv is in the probe
      because C12's push of `.tmp` landed while the mv did not (`natartos_watchdog.sh.tmp` left). Mode reads use
      `TMP_LS`; the closed order's mode read under permissive also removes a probe file a refused rm left
      (`TMP_MODE_READ`). Golden JSON untouched: the test filters the probe by `dg.TMP_PROBE`.
- [x] 2 Chosen: both halves, each where it applies. Open order: `start_watchdog(quiet=True)` False in take_guard =
      no SELinux write in that order; WD_STOP ends a late one, then the closed order (SELinux first, watchdog
      while permissive). Closed order: a watchdog not seen `watching` after the write = `SystemExit(WD_NOT_STARTED)`
      before /vendor; the unwind sends WD_STOP, then `restore_enforcing` with `wd_pending` calls `_pc_restore`:
      rule 4 as the permissive write (session address from table/one match, 4-byte read = permissive, one byte
      0x01, read-back; mismatch = blocked, RECOVERY, no second write). Why: the closed order cannot have a watchdog
      before the write, so "never switch" alone cannot cover it; rule 4 allows exactly this write, nothing touches
      /system, and rule A (one restorer) holds because the PC writes only when no watchdog of the session exists.
      Replaces m5's RECOVERY in the pre-guard window (push mismatch, refused push, Ctrl+C, start not seen).
- [x] 3 F-acting: `stop_by_watchdog` on a first read `acting` asks `WD_PROC` (read-only, WD_STOP's match + end
      marker `wd_check=done`); only a full answer with no watchdog skips the request and the 30-s wait. A living
      one, a cut answer or an adb error waits as before. Adversary r2 F1 tests green (their first read is `watching`).
- [x] 4 tests `tests/test_fix_tmp_order_r3.py` (18): sequences closed session-session, session-uninstall-session
      (C12), uninstall-uninstall, open session-session (after every stop enforcing, /vendor ro, no RECOVERY, no
      "did not finish"); fallback on start not seen under enforcing; never starts (closed/open x deploy/uninstall)
      = SystemExit + PC restore; restore read-back mismatch = one write + RECOVERY; F-acting dead/living/doubt.
      Fake `Cached`: stat and reads pass after a permissive period, a push lands, other writes refused.
      Changed lane tests (behaviour changed on purpose): pre-guard push mismatch now PC restore (was RECOVERY), m5
      text, adversary r1 F2 state after the unwind (enforcing now), A3 write filter skips the refused probe, 4 new
      probe cases, m7 CRLF on `TMP_LS`.
- [x] runs: 4 lane files + r3 = 66 passed; ruff on changed files: all checks passed.
- [x] NEG (neg_control.py, ref bfb310f, file deploy_goggles3.py; r3 file + PC-restore test + probe cases): `NEG OK`,
      15 failed, 17 passed (the passing: open sequence, living-watchdog waits, the old probe cases).
- [x] related run `pytest tests -k "deploy or watchdog or uninstall or tmp"` at 73e279d: 401 passed, 4 failed (8.5 min).
      The 4 pinned behaviour round 3 changes on purpose, updated: test_deadman `watchdog_not_starting_warns_on_console`
      (1.5.0 warned and streamed permissive with no watchdog; now SystemExit + PC restore), test_h8_tmp_refused
      `t3_refused_run_sends_nothing_to_undo[deploy|uninstall]` (write filter skips TMP_PROBE, its own file only),
      test_watchdog_cgroup_pc `no_pid_file_is_unknown` (a started watchdog whose pid file is gone, via `wd_cgroup`,
      since a never-started one stops deploy first). Those 3 files after the update: 96 passed; ruff clean.
- [x] release notes: one bullet in `docs/releases/1.5.1.md` "What changed" (a second run without a power cycle,
      e.g. after --uninstall; a watchdog that does not start stops the run with SELinux set back); "pending live
      check" kept

## Gates (2026-12-04, machine shared with other lanes: a live `--experimental-bridge` launcher and 2 full suites)
- G1 PASS, G2 PASS, G5 PASS (ruff: all checks passed), G6 PASS (0 hard, 0 notice), LINKS PASS.
- G3 FAIL rc=3 = SECOND_COPY_RC: "already running in another window" (the other lane's live launcher holds the
  global one-copy mutex). Not re-run with the guard free (no way to free it without touching their run).
- G4 hit the gate's 900 s limit at 90% (last test `test_web360_fix20a.py::test_m1_stop_during_launch_leaves_no_browser`):
  1904 passed, 19 skipped, 7 failed (`logs/gates/G4.log`). The 7: the 3 launcher tests of test_deploy_guard.py,
  2 of test_start_notice.py and 1 of test_stock_restore.py (all SECOND_COPY_RC; with the guard under a private
  mutex name, scratch plugin, all 6 pass), and `test_vr360_decode.py::test_decoder_thread_follows_the_clock`
  (fails on eb5c37f too under the same load). The last 10% of G4 did not run: **not verified**; lead: G4 and
  G3 again when the machine is free.

## Design as built (for the adversary)
- **Probe place.** Inside `take_guard`, after `stop_by_watchdog` + `stop_watchdog`, before the first write. Not
  before `take_guard` as the brief said: an earlier watchdog still watching keeps the goggles permissive, so a
  probe before its stop would pass, its stop then sets enforcing back and the push is refused (TmpRefused). After
  it, the probe sees the state this session writes into. Before the probe, as in 1.5.0: reads + `WD_STOP`.
- **Probe rule.** Closed = ls answers `/data/local/tmp: Permission denied` and gives no listing. No answer, an
  exception, any other text = doubt = the 1.5.0 order (a doubtful probe never moves the SELinux write earlier).
- **Open folder (our bench, the 1.5.0 live series).** The command list of deploy + stop and of uninstall is the
  1.5.0 list plus the one probe line: recorded on eb5c37f with the same fake (`gen_golden`, scratch) into
  `tests/data/fix_tmp_order_1_5_0.json`; the new code minus the probe is byte-for-byte equal (cmp: same) and a
  test pins it. The watchdog start command has no extra words there (`_wd_env` empty for mode 777).
- **Closed folder, deploy.** take_guard returns `'selinux_first'` → `[1/6]` → `selinux_permissive` (rule 4 as
  always: table or exactly one structural match, 4-byte pre-read, one byte, read-back) → rule-B read of the
  state file → probe again for the mode → `push_verified` (rule 6: .tmp, sha256sum, mv) → `start_watchdog`
  with `WD_CLOSED=deploy [WD_TMPMODE=nnn]` → `watchdog_cgroup` and the rest exactly as today.
- **A3.** With the closed order a firmware without a KNOWN_BUILDS entry and 0 or 2+ matches refuses with zero
  devmem writes, no push, no remount, no watchdog start, and deploy/uninstall do not run the unwind (nothing
  to undo); the only non-read sent is `WD_STOP` before the probe, as 1.5.0 sends it there. One match: goes on.
- **A2, watchdog.** Only with `WD_CLOSED` (from the start command, never a file, so nothing stale): after
  stock UI, vendor ro and the mode, it removes stop/pid/alive, keeps the state `acting` (round 2; round 1
  wrote `done` here, F1), then `restore_selinux`; a read-back mismatch leaves permissive, so its `blocked`
  write still lands (rule B).
  Without `WD_CLOSED` the 1.5.0 order stays: on open goggles the PC's `WD_STOP` kills at once on `done`, so a
  `done` before the devmem write would race the kill.
- **A2, PC.** `stop_receiver` on a closed session runs `_closed_stop`: if the devmem word still reads
  permissive the PC can see, so it does its own pkill / bridge check / `restore_stock_ui` / mode back first
  (the watchdog still guards meanwhile), then the stop request; the decisive check is `_devmem_read` reading
  enforcing (`_closed_watchdog_stop`), only then `WD_STOP`; `restore_enforcing` reads as always. No write by
  the PC to SELinux anywhere (rule A kept).
- **Uninstall, closed.** Same order; `WD_CLOSED=uninstall` makes the watchdog remove its log, state and its
  pushed script before its SELinux step (`LOG=/dev/null` after). The PC skips its own rm of the watchdog files
  (it would be refused) and says the folder is not checked; `/vendor/natartos` is checked by `ls -d` as today.
- **chmod 777.** The probe gives the mode. 777 (our bench) = nothing new. Another known mode = `chmod 777` as
  before, `SESSION['tmp_mode_owed']`, the watchdog gets `WD_TMPMODE` and sets it back in `act()` (before
  SELinux), the PC sets it back again and reads it (`tmp_mode_back`) at the stop. Unknown mode = the
  `chmod 777` part is not sent at all (a mode that cannot be set back is not changed). No new file, no new place.

## Pre-guard window (closed-folder goggles only; reverses train-1 t1d #2 there)
From the one SELinux byte write (`busybox devmem <addr+1> 8 0x00`; the session marks it owed just before) to
the `setsid sh .../natartos_watchdog.sh` of `start_watchdog`. In it: the permissive poll (live 1.2.0 on these
units: "permissive after 0.1 s"; bound 30 s), `cat` of the state file, `ls -ld`, `sha256sum`, one `adb push` of
the watchdog (about 20 KB) to `.tmp`, `sha256sum`, `mv -f`, the restore file `echo`. Estimate (not measured):
about 1-2 s. Nothing else happens there: no remount, /vendor stays ro, no inject, no receiver.
- Cable pulled / PC dies / adb dies in it: SELinux stays permissive, service mode and root adb stay on (they do
  in every version until power-off). At most an inert `natartos_watchdog.sh(.tmp)` in /data/local/tmp. Nothing
  persists: the SELinux state is a kernel RAM word, enforcing again at the next boot; service mode ends at
  power-off.
- The PC stays but a step fails (push mismatch, refused even under permissive, Ctrl+C): the unwind
  (`_closed_stop`, `wd_pending`) sends no stop request (no watchdog of this session), checks the UI, reads the
  devmem word, and prints RECOVERY (power-off) to the console. The PC never writes enforcing (rule A).
- Why no worse than 1.2.0: 1.2.0 made the same write first on the same units and had no watchdog at all, so a
  PC death at any point of a 1.2.0 session left permissive AND the injected receiver until power-off. Here the
  unguarded span is the 1-2 s before the watchdog runs, with nothing of ours started yet; after it the
  watchdog guards as in 1.5.0.

## Residual (known, not solved here)
1. Closed unit, the watchdog stopped by itself first (Back with `--goggles-buttons`, receiver crash): the PC's
   later stop hook finds enforcing back, cannot read the watchdog log, and says BLIND_UNKNOWN (not RECOVERY).
2. stream_rounds: if a round's stop failed to set the mode back (watchdog killed and PC fallback refused), the
   next round reads 777 and the original mode is lost.
3. `_closed_stop` lets the PC stop the bridge and restore the UI while the watchdog is still watching (two
   actors for a moment; the watchdog's own act then finds stock already).
4. TmpRefused stays for the case the probe passed (or was doubtful) and the push is still refused.
5. Docs not rewritten (SECURITY.md, docs/warnings.md, FAQ, ARCHITECTURE: "watchdog before the SELinux step");
   for the lead with the release notes.

## Round 3 residual and not verified
- Why a stat passes after a permissive period: my reading is the kernel's access cache keeping grants made while
  permissive (the devmem write does not flush it as setenforce would); not proved. The probe tries create, rename
  and remove as the shell; the push runs in adbd, `u:r:su:s0` too on C12, so the same checks, not proved on device.
  A permission the probe does not try is covered by (2), not by the probe.
- A probe whose create lands and whose rm is refused leaves `.ggl_probe_<pid>(.m)` (empty) until the next
  closed-order run (`TMP_MODE_READ`); the open order and its --uninstall do not look for it.
- The deadman close text of the pre-guard window (r2 F2, "stays permissive until switched off") is unchanged; it is
  right for a process that ends before the unwind; one that reaches the unwind now sets SELinux back by the PC.
- `_pc_restore` on a device: the PC's 0x01 write and 8-bit read-back under the closed order are not run live.

## Not verified
- Everything is fake-adb / shell-harness only. No refusing unit exists here; the G1 label guess is unproven.
- That `busybox devmem` reads work for `u:r:su:s0` under enforcing on refusing units (the PC's decisive check).
- That `chmod` of /data/local/tmp by the watchdog works on a stock-labelled folder while permissive.
- The window length (estimate, not measured).
- D13 on a real refusing unit: the 32 MB `dd` of /dev/mem is capped at 10 s (`H8_TIMEOUT_S`); a slow link logs
  "read failed" instead of the count.

## Cost notes
- 2026-12-04 lane worker: about 55 replies (over the 30 budget). Most went to waiting on gates on a loaded
  shared machine (G4 15 min, 6 wait turns) and to the instance-guard failures that looked like regressions.
  Cheaper: run G4 only when no other lane runs a launcher or a suite (check `Get-CimInstance Win32_Process`
  first), and a gates option that takes the one-copy guard under a private name for tests.
- 2026-12-04 adversary (review-24/fix-tmp-order-adversary.md, HOLD, tests 4ff3cb7): about 20 replies; most went to
  reading the stop path end to end (watchdog act, WD_STOP, _closed_stop, deadman). Cheaper: a one-page state table
  "who writes which state file when, under which SELinux mode" next to the design, since F1 hides in that ordering.
- 2026-12-04 round-2 worker: about 25 replies; most went to waiting on the 293-test related run (7.7 min, two
  wait turns because the tool moved it to the background) and to working out that a new `restoring` word would
  break the byte-for-byte golden via WD_STOP's text. Cheaper: start the long related run in the background right
  after the first commit and write Status meanwhile; note in the brief which command texts the golden pins.
- 2026-12-04 adversary round 2 (review-24/fix-tmp-order-adversary-r2.md, SHIP, tests f8f5bea, 44 passed): about 24
  replies; most went to tracing every WD_STOP sender again (take_guard, unwind, stale) and to tying the take_guard
  model to the real script so the NEG means something. Cheaper: the fake's watchdog model should take its state
  sequence from the shell harness once, so each round does not hand-build a new SlowAct unit.
- 2026-12-04 round-3 worker: about 30 replies; most went to reading the stop path again (take_guard, permissive_first,
  _closed_stop, restore_enforcing, the fake's watchdog model) and to working out from the C12 folder listing that
  the push landed and the mv did not. Cheaper: the live report names the commands that passed/failed per step, and
  the lane keeps one state table (who writes what, under which mode) as the r1 adversary asked.
- 2026-12-04 adversary round 3 (review-25/fix-tmp-order-adversary-r3.md, HOLD until fix-1, tests 6a1e002): about 40
  replies; most went to a 6-minute related run with the patch in place (blocked the revert) and to two old pins (m4,
  r2 open case) that fixed the behaviour the brief now forbids. Cheaper: pins of accepted residuals carry a marker
  (`# pin: residual <id>`) so a round that changes the residual finds them by grep, and the fake's watchdog act
  models `vendor_readonly` (the sweeps had to add it).
