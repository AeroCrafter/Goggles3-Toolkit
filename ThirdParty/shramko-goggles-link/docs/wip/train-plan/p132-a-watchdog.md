# P132-A watchdog: the goggles' watchdog survives the goggles leaving service mode

Branch `train-132` (from `train-2` at `137b18e`, base of patch release 1.3.2). Read `00-common.md` sections
"Device-safety rules" and "Gates" first. Evidence: `docs/wip/t2-s-live.md` (H7 raw lines), `docs/wip/t2-s-report.md`
(finding 1, Q2, H7). Code read at `137b18e`.

## Goal

- Today: when the goggles leave service mode by themselves during a session (issue #9 shows it every ~20 s on one
  PC), the eyepiece goes black and stays black, and SELinux stays permissive, until the user powers the goggles off
  and on. The watchdog that should bring the stock view back dies together with adbd.
- After the fix: in the same case the watchdog lives on, sees the receiver gone and within a few seconds brings
  back the goggles' own view, `/vendor` read-only and SELinux enforcing, as after a normal stop. If the PC finds the
  goggles again, the next setup starts from that clean state. The picture drops themselves are not fixed here.

## Facts and inferences

- Known (live read, fw 01.00.1400, `t2-s-live.md` H7): watchdog `sh`, `inject.sh` `sh`, our `dji_glasses` and both
  `eyepiece_bridge` pids sit in `2:cpuacct:/uid_0/pid_<adbd>`; `cpuset`, `memory`, `cpu` and the v2 line are `/`;
  each has ppid 1 and its own session (`setsid`). `cat /acct/uid_0/pid_<adbd>/cgroup.procs` was "Permission
  denied" for the root shell while SELinux was permissive (so a DAC or other reason, not known which).
- Known (code): `start_watchdog` runs `setsid sh /data/local/tmp/natartos_watchdog.sh &` from `adb shell`; a child
  inherits its parent's cgroup, `setsid` does not change it.
- Inferred, not from the pinned trees (`_upstream/` has nothing on adbd stop or cgroups; `toolya/cli/src/usbmode.rs`
  only says `setup_usb.sh` owns `sys.usb.config`): AOSP 9 init stops a service with `KillProcessGroup`, which
  SIGKILLs every pid in `/acct/uid_<uid>/pid_<pid>`; leaving service mode most likely changes `sys.usb.config` to a
  set without adb, whose `init.usb.rc` trigger runs `stop adbd`. Issue #9 fits (second setup finds SELinux
  permissive, screen black, no DJI logo). The kill was never provoked by us.

## Options and decision

| | A: watchdog leaves the group itself (chosen) | B: PC moves it after start | C: parent outside adbd | D: PC repairs on reconnect only |
|---|---|---|---|---|
| How | at start writes `$$` into the root `cgroup.procs` of each hierarchy where it sits in `/uid_*` | `adb shell echo <pid> > /acct/cgroup.procs` | an init service or zygote app starts it | next deploy restores enforcing first |
| Writes on goggles | one pid into `/acct/cgroup.procs` (fw 1400) | same | init rc file (persists) or a foreign app | none new |
| Survives power-off | no (kernel attribute) | no | rc file would: forbidden | n/a |
| Weakness | write may be denied | same rights as A, one more step, a window before it runs | breaks rule 1, foreign code | user who unplugs stays black and permissive |

Decision: **A**. Same rights as B, but no window and no extra PC step; C breaks rule 1; D leaves the user stranded
in the exact case. D is partly there already (`_adopt_permissive`), nothing to add.

Details of A (stage 1): after the one-instance check and `echo $$ > $PIDF`, before `echo watching`:
- read the shell's own `$PROC/self/cgroup` (shell redirection, not `cat`); for each line `N:ctrls:path` with
  `path` starting `/uid_`, find the mount in `$PROC/mounts` of type `cgroup` (v1, option list contains every ctrl)
  or `cgroup2` (ctrls empty); target = `${WD_CGROOT}<mountpoint>/cgroup.procs`; `WD_CGROOT` is empty on goggles.
- write only if the mount point is absolute, has no space, and the target already exists as a regular file
  (never create a file); one `echo $$ >` per target, no retry, no other file.
- log one line per target: `cgroup: left <mountpoint>/<path>` or `cgroup: could not leave <mountpoint>/<path>
  (<reason>); if the goggles leave service mode, this watchdog ends with it`; nothing found: `cgroup: not in a
  service group`. Never exit, never change the rules: a failed write = today's behaviour plus that line.
- PC check (stage 2): after `watching`, read-only `p=$(cat <pid file>); cat /proc/$p/cgroup`; any `/uid_` path left
  -> one log line "the watchdog on the goggles may not outlive the USB service; if the goggles leave service mode
  by themselves, power them off and on to get their own view back" and `SESSION['wd_cgroup']='inside'`; else one
  quiet log line, `'outside'`; read error -> `'unknown'`, one log line. Never a refusal, never a second write.
- Which processes survive: **the watchdog alone**. The bridge must die (it holds the buttons with `-b`, has no PC
  after the drop, and its death is the trigger of the watchdog's "receiver ended" rule, which then acts within
  ~2 s); our `dji_glasses` dying is harmless (the watchdog runs `start dji_glasses`); `inject.sh` must not restart
  it. Moving more would widen the exception for nothing.

## Device-safety analysis

**Invariant: whenever no PC session is actively running a picture, exactly one watchdog of the latest session is
alive or has finished, and it is the only party that brings back the stock view, `/vendor` ro and enforcing; a
new setup never starts until that watchdog has reported `done` or `blocked` or was proven absent.**

**Exception for the lead to accept (rule 1).** The watchdog writes its own pid, once at start, into the root
`cgroup.procs` of a cgroup hierarchy it is in as `/uid_*`. On fw 01.00.1400 that is exactly
`/acct/cgroup.procs` (cpuacct v1). This is a process attribute held by the kernel in a pseudo-filesystem: nothing
is stored, it ends with the process and at power-off. No other cgroup path, no other pid, no file creation.
The adversary must check: the parser can never derive a target outside a `cgroup`/`cgroup2` mount; a missing or
odd `/proc/mounts` line writes nothing; the pid written is `$$` of the watchdog (not a child, not the PC shell);
the write cannot hit `/data` or `/vendor` by a crafted path; a v2 or other-firmware layout fails closed.

Harm review: (1) a surviving watchdog with no PC acts by its existing rules (receiver ended, no keep-alive 45 s,
grace 90 s); it cannot loop (acts once, exits). (2) It does not survive power-off (no boot hook; not in any rc).
(3) Root cpuacct group = accounting only, no limits: no CPU or memory effect.

Interplay with the PC loop of issue #9 (drop, re-enable service mode, setup again every ~20 s):
- After the drop the bridge is gone (cgroup kill), so the watchdog acts within ~2 s: kill leftovers, `start
  dji_glasses`, `/vendor` ro, one SELinux byte only if the 4 bytes read permissive. The PC needs several 0x64
  sends plus adb attach before deploy, so the watchdog usually finishes first.
- If the PC is faster: `deploy` calls `take_guard` before anything else (before `/vendor` rw and the SELinux step):
  `stop_by_watchdog` sees `acting` and waits for `done`/`blocked`, or `watching` and asks it to stop; `WD_STOP`
  waits up to 30 s while `acting`. So the old watchdog can never undo a fresh setup or leave `/vendor` rw behind a
  new push: the new session opens `/vendor` only after it. The marker is the state file plus the pid file (an old
  watchdog exits without acting once the pid file is not its own).
- The restore file is per watchdog (removed after one use; `write_restore` writes the new one only in
  `start_watchdog`, after the old one ended). A stale `SESSION['selinux_wrote']` in the same launcher process can
  give the new watchdog a restore file while SELinux is enforcing: its 4-byte check then writes nothing. Adversary
  confirms this with a harness case.
- New risk to check: the PC's keep-alive touches reach the old watchdog after re-attach; they do not stop the
  "receiver ended" rule (it acts even with keep-alives).
- A drop during deploy before the new bridge starts: the new watchdog (now surviving) acts by grace/keep-alive;
  the next deploy stops it through `take_guard` first.

## Lead decisions (2026-12-02 19:45, eleventh lead chat): binding, they win over the text above and the stage table

**D1. The rule-1 exception is accepted, in a narrower form than asked.** The goggles' watchdog may write its own
pid (`$$`) into exactly one file: `/acct/cgroup.procs` (in the harness `${WD_CGROOT}/acct/cgroup.procs`). No
generic parser of hierarchies, no `cgroup2`, no other mount point, no other pid, no file creation. Reason for
accepting: the value is a process attribute held by the kernel in a pseudo-filesystem, nothing is stored, it ends
with the process and at power-off; without it the only safety net dies exactly when it is needed. Reason for
narrowing: a fixed path cannot be steered by the content of `/proc/mounts`; another layout means "no write, one log
line, today's behaviour", and the log tells us the layout. Rule 1 in `00-common.md` carries the exception from
this commit on; it is not a precedent for any other write.

**D2. Preconditions of the write (all must hold, else no write):**
- `$PROC/mounts` has a line whose mount point is exactly `/acct`, type exactly `cgroup`, and whose option list
  contains `cpuacct` as a whole option;
- the shell's own `$PROC/self/cgroup` (read by redirection) has a line whose controller list contains `cpuacct`
  and whose path starts with `/uid_`;
- `[ -f "${WD_CGROOT}/acct/cgroup.procs" ]` is true (never create the file).

**D3. Attempts are repeated on the watchdog's own 1 s ticks, bounded.** Live read on the goggles (fw 01.00.1400,
eleventh lead chat, read-only under the lock, SELinux enforcing, shell `uid=0`, `u:r:su:s0`, `CapEff
0000003fffffffff`): `ls -ldZ /acct/cgroup.procs` and `/acct/tasks` give `Permission denied`, while `/acct` itself
(`dr-xr-xr-x root root u:object_r:cgroup:s0`), `/proc/self/cgroup` and `/proc/mounts` are readable; own line
`2:cpuacct:/uid_0/pid_5009`; mounts `none /acct cgroup rw,nosuid,nodev,noexec,relatime,cpuacct 0 0`. With all
capabilities present that denial is SELinux, and `deploy` starts the watchdog in `take_guard`, BEFORE step `[1/6]`
makes SELinux permissive. So on a fresh session the `-f` test fails at the watchdog's start and a single attempt
would never write on real goggles while every harness case passes. Therefore:
- one attempt at start (before `echo watching`), then one attempt per tick of the main loop while the state is
  `watching` and the group is not left, for at most 120 ticks; after that one line `cgroup: could not leave
  /acct<path> (<reason>); if the goggles leave service mode, this watchdog ends with it` and no more attempts;
- an attempt = check D2, then one `echo $$ > target`, then read `$PROC/self/cgroup` again: success only when
  the `cpuacct` line no longer starts with `/uid_` (the exit status of `echo` is not the proof);
- log once on success `cgroup: left /acct<path> (attempt <n>)`; log the first failed attempt's reason once
  (`cgroup: not yet out of /acct<path> (<reason>), trying again`), not every tick; layout not as D2 at the start:
  `cgroup: not in a known service group` once and no attempts at all;
- the window before the move is harmless: until `[1/6]` the goggles are in their stock state (enforcing,
  `/vendor` ro, nothing injected), so there is nothing for a watchdog to restore. The adversary must confirm that
  no path changes the goggles before a point where the watchdog can leave (adopted permissive included).
- the harness gets a switch that makes the `-f` test fail for the first N attempts (models enforcing), with a
  case: 3 denied attempts, then `left ... (attempt 4)`; and a case for the 120-tick bound.

**D4. Stage 2 reads later.** The PC's read of the watchdog's group is not in `start_watchdog`: it runs once per
launcher process after step `[6/6]` of `deploy` (SELinux is permissive there and the move has had its ticks):
read-only `cat /proc/<pid>/cgroup` with the pid from the pid file. `cpuacct` line without `/uid_` -> quiet line,
`SESSION['wd_cgroup']='outside'`; still `/uid_` -> wait up to 5 s re-reading once per second, then the calm
warning line of the plan and `'inside'`; read error -> `'unknown'`. Never a refusal, never a write from the PC.
The uninstall path does not read it.

**D5. Review is split:** one independent review and one device-safety adversary (two agents), not the combined
form, because this lane adds a write on the goggles.

**D6. Live list additions for G8** (to the items of this file): a start from goggles that were just powered on
(factory mode, no ADB: the full path from zero); a launch while an earlier receiver still runs (stage 2b of lane
t2-s: the log shows the stop, "the earlier receiver has ended", then a normal start); the watchdog log of the
fresh session shows on which attempt it left the group (tells us whether enforcing lets the write through).

**D7. No change on the goggles after the SELinux write until the watchdog is seen outside the group**
(2026-12-02 22:58, after review round 1: finding F1 of `C:/dev/ggl-wt/review-t2/w1-r1-adversary.md`; it replaces
the place of the read in D4 and the sentence of D3 "the window before the move is harmless").
The watchdog can leave the group only on its first tick after `[1/6]`, and `deploy` went on to `remount,rw`
without waiting; a goggles that leave service mode in that second would be left as before this lane. So:

- `deploy` calls the read-only `watchdog_cgroup` right after `permissive_guarded` returned True, before the
  stale-receiver block and before `[2/6]`; nothing between the SELinux write and that read changes the goggles.
  The call after `[6/6]` is removed: one place.
- It runs in every `deploy` round (every round starts a new watchdog). Exception: a round after a result
  `'inside'` in this launcher process does not wait again (one read, no sleep, no second warning).
- Polling: first read at once, then every 0.5 s, at most `WD_CGROUP_WAIT_S` (5 s) in all. `'outside'` ends the
  wait at once. `'unknown'` never waits.
- Unchanged: read-only, never a refusal, never raises, never a PC write; the log and warning texts.
- Tests: the adversary's `test_f1_watchdog_move_confirmed_before_vendor_rw`
  (`C:/dev/ggl-wt/review-t2/test_p132-a-watchdog_adversary_r1.py`) moves into
  `tests/test_watchdog_cgroup_pc.py` (fails on `d3baca8`, passes after); a round after `'inside'` does not
  wait; `'unknown'` neither delays nor refuses; every round with a new watchdog reads again. NEG as before.
- Review minors of round 1 go into the same fix: the counts in the user texts (`docs/warnings.md`,
  `SECURITY.md`, `docs/STATUS.md`) must be the bound the code enforces (one attempt at start plus at most 120
  on ticks; the write is repeated only while the read-back still shows the old group), and the D3 line
  `cgroup: not in a known service group` gets an unconditional assertion in `tests/test_watchdog_cgroup.py`.
- Answers to the stage requests: the re-check on the next tick before an attempt counts as failed matches D3;
  the directory case (the `-f` test fails first, nothing is written) meets the intent; the NEG command of the
  plan runs with `--repo C:/dev/ggl-wt/p132-a`.

**D8. Margin for the wait of D7** (2026-12-02 23:49, after the first G8 run, `docs/wip/p132-g8.md`). Live on fw 01.00.1400 the
watchdog left the group on its attempt 7 in both runs: about 5 s after the PC saw permissive, and the quiet line
came 6.5 s after `[1/6]`, on the last reads of the 5 s wait. Cause (inference from the SELinux step, which has the
same effect): the byte is written through an uncached mapping and the CPU that runs the watchdog keeps the stale
enforcing value until its cache line is evicted; while the PC only waits, little evicts it. So: `WD_CGROUP_WAIT_S`
is 10 s, and between its reads the PC runs the read-only memory touch that `selinux_permissive` already uses
between its polls (`WD_CGROUP_NUDGE`, `busybox dd if=/dev/zero of=/dev/null`). Nothing else changes: read-only, never
a refusal, the warning once per launcher process. Tests in `tests/test_watchdog_cgroup_pc.py`; a second short live run
(step S5 of the G8 report) records the attempt number and the seconds with this change.

## Stages

| # | Stage | Kind | Model | Files | Ready (no goggles) |
|---|---|---|---|---|---|
| 1 | Watchdog leaves the service group | think | opus | `goggles-mods/dist/natartos_watchdog.sh`, `goggles-mods/dist/SHA256SUMS.txt`, `tests/watchdog_harness.py` (fixtures `proc/self/cgroup`, `proc/mounts`, `WD_CGROOT`), new `tests/test_watchdog_cgroup.py` | cases: (a) fw-1400 layout -> `cgroup.procs` under the fake `/acct` holds the pid from the pid file, log `cgroup: left`, state `watching`; (b) target is a directory (write fails) -> `could not leave` line, still `watching`, later acts as before; (c) all lines `/` -> `not in a service group`, no write; (d) mount line of type `ext4` or a path with a space, or target missing -> no write, no file created; (e) bridge gone after the move -> `acting: the receiver ended`, `done`; (f) stale restore file, memory enforcing -> nothing written. Existing `test_watchdog_sh.py`, `test_blind_stop.py`, `test_g8r4_review.py` still pass |
| 2 | PC reads the watchdog's group after start | by spec | opus | `orchestrator/deploy_goggles3.py` (`watchdog_cgroup(adb)`, call in `start_watchdog`, `SESSION['wd_cgroup']`), `tests/fake_adb.py` (answer for `/proc/<pid>/cgroup`, default outside), new `tests/test_watchdog_cgroup_pc.py`, pinned command lists in `tests/test_deploy_guard.py` if they change | outside -> one quiet line, `'outside'`; `/uid_0/pid_5009` line -> the warning line once, deploy goes on; adb timeout -> `'unknown'`, deploy goes on; command is read-only (no `>`, no `echo` into `/acct`) |
| 3 | Docs | by spec | sonnet | `docs/warnings.md` ("What the program does on the goggles"), `SECURITY.md`, `docs/agent-map.md` (one line: cgroup move, `SESSION['wd_cgroup']`), `docs/STATUS.md` | reviewer checks each sentence against code; G6 sign-off for `docs/agent-map.md` |
| 4 | Release 1.3.2 text and version | by spec | lead | `shramko_goggles_link.py` `__version__`, `docs/releases/1.3.2.md` | after review SHIP and G8 |

Ownership: the watchdog script, its `SHA256SUMS.txt` line and the harness belong to stage 1 only; the start
command and `start_watchdog` (unchanged command, new read after it) and `fake_adb.py` additions to stage 2; docs to
stage 3; version and release notes to the lead. Nobody else edits these files on `train-132`.

## Negative controls

- Stage 1: `python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/ggl-wt/p132
  --ref 137b18e --files goggles-mods/dist/natartos_watchdog.sh goggles-mods/dist/SHA256SUMS.txt --
  python -X utf8 -m pytest -q tests/test_watchdog_cgroup.py -k "layout or fails"` -> `NEG OK`. Cases (c), (d), (f)
  are must-not-write guards that pass on the base too: say so in Status, no NEG for them.
- Stage 2: `--files orchestrator/deploy_goggles3.py -- python -X utf8 -m pytest -q tests/test_watchdog_cgroup_pc.py`
  -> `NEG OK` (fails on the missing function and line).

## Live items for the lead's G8 (fw 01.00.1400, under the lock, normal launcher path)

1. Read-only before the run: `id -Z`, `grep Cap /proc/self/status`, `ls -lZ /acct/cgroup.procs`, `grep cgroup
   /proc/mounts`. Explains a failed write if item 2 fails.
2. After READY: `cat /proc/$(cat /data/local/tmp/natartos_watchdog.pid)/cgroup` has no `/uid_` path; watchdog log has
   `cgroup: left /acct/uid_0/pid_<adbd>`; `run.log` has the quiet line between `[1/6]` and `[2/6]` (D7),
   `SESSION['wd_cgroup']='outside'`.
3. Normal start and Ctrl+C stop unchanged: `done`, stock `dji_glasses`, `/vendor` ro, enforcing (as run A).
4. Cable pull as in train 1: the watchdog acts by its rule, `done`, stock view seen by a person.
5. Bridge and our `dji_glasses` still in adbd's group (only the watchdog moved).
6. Cannot be provoked by us: the goggles leaving service mode (no USB mode change allowed). Who: the user of
   issue #9 (fw 01.00.1600). Ask him to run 1.3.2 once as before and, after the first drop, say: does the DJI view
   come back by itself within a few seconds without power-off (yes/no), and send the log; in the log we look for the
   second setup's `[1/6]` line writing SELinux (not adopting permissive) and the line "had already set their own
   state back". If his adb still works after a drop, the content of `/data/local/tmp/natartos_watchdog.log`.

## Contents of release 1.3.2

- This lane (stages 1-3).
- From lane t2-s, reviewed (SHIP at `4461127`), already on this branch: adb error text is never shown as a model
  name; an earlier receiver must be gone before `/vendor` is opened (stage 2b); the measurement switch
  `SHRAMKO_RX_METRICS=1` (stage 2c, not a user option).
- Release notes, this fix: "If the goggles leave service mode by themselves while the picture runs, their safety
  watchdog now keeps running and brings back their own view and settings, as after a normal stop. This does not
  yet explain why some setups lose the connection every few seconds; that is still being looked into."

## What the adversary reviewer should attack

- The cgroup parser: can any `/proc/mounts` or `/proc/self/cgroup` content lead to a write outside the root
  `cgroup.procs` of a cgroup mount, to file creation, or to a write of another pid?
- `$PROC/self/cgroup` read by redirection gives the shell's own group; `cat` would give cat's (same, but prove it).
- Does the move happen before `watching`, so the PC's read is never too early?
- Order in `deploy` and `uninstall`: `take_guard` before `/vendor` rw and the SELinux step on every path,
  including the reconnect loop in `stream_rounds`; can an old surviving watchdog act after a new one started?
- `WD_STOP` still finds the moved watchdog (cmdline match, cgroup-independent).
- The warning line: calm, true, no promise; shown once per session, not per reconnect round.
- Is surviving adbd's stop ever harmful (e.g. `adb root` restarts adbd mid-session: the old watchdog now lives on
  and acts on its rules; is that correct?).

## Not verified

- That init kills adbd's group when the goggles leave service mode (inferred from AOSP 9, not from pinned sources,
  not provoked).
- That the root shell may write `/acct/cgroup.procs` (the read of adbd's `cgroup.procs` was denied; reason unknown).
- Layout on fw 01.00.1600 (cgroup v1 `/acct` assumed; v2 handled by the parser only on paper).
- That the fix changes anything for issue #9: only the user can confirm.

## Status

- [x] 1. watchdog leaves the service group + harness cases, SHA256SUMS, NEG
  - Script: only target `${WD_CGROOT}/acct/cgroup.procs`; D2 checked on every attempt; start attempt before
    `watching`, then one per loop tick while watching, `WD_CG_TICKS` (default 120); proof = read-back of the
    own cpuacct line. A write whose read-back still shows `/uid_` is re-checked at the next tick before it
    counts as failed (the harness kernel shows the move one tick late; on the goggles it is at once). Log
    lines as D3 (`not in a known service group`, `not yet out of ... trying again` once, `left ... (attempt
    n)`, `could not leave ...` once). Only shell builtins, no new commands. SHA256SUMS line updated
    (`1f66bc6a...`, checked against the committed blob).
  - Harness: `Goggles.service_group(cgroup, mounts, target='file'|'dir'|None, deny=N)`, kernel model
    `sim/kernel.sh` sourced by the sleep stub, `WD_CGROOT` = the goggles folder in every run.
  - Tests `tests/test_watchdog_cgroup.py`: 17 passed (16 in 69 s + the 120-tick case in 83 s);
    `test_watchdog_sh.py`, `test_blind_stop.py`, `test_g8r4_review.py`: 64 passed (382 s). ruff clean.
  - NEG `-k "layout or fails"`: NEG OK, 5 failed on `137b18e` (the 1 that passed is the constant check
    `test_guard_layout_constant_is_the_live_one`, matched by "layout"). `-k guard` on `137b18e`: 12 passed,
    NEG BAD as planned: cases (c), (d), (f) are must-not-write guards that pass on the base.
  - Case (b) "target is a directory": D2's `-f` test means no write is ever tried at a directory; the test
    proves no write, the 120-tick give-up line, still `watching`, then acts as before.
- [x] 2. PC read of the watchdog's group + tests, NEG
  - `deploy_goggles3.watchdog_cgroup(adb)`, read-only `WD_CGROUP_CMD` (pid from the pid file, digits only,
    `cat /proc/$p/cgroup`); called in `deploy` after `adb.forward` of `[6/6]`, inside its try (Ctrl+C in the
    wait unwinds as before), only while `SESSION['wd_cgroup']` is None (once per launcher process, as D4;
    `start_watchdog` and `uninstall` unchanged). cpuacct path not `/uid_` -> quiet line, `'outside'`; `/uid_`
    -> re-read once per second up to 5 s, then `WD_CGROUP_WARN` once (log + warn), `'inside'`; no pid file,
    no cpuacct line, adb timeout text or an exception -> `'unknown'`, one line. Never raises, never refuses.
  - `tests/fake_adb.py`: answers `WD_CGROUP_CMD` from `adb.wd_cgroup` (text or list in turn; default
    `WD_CGROUP_OUTSIDE`; `cg_nopid` when no watchdog runs). Pinned lists in `test_deploy_guard.py` unchanged
    (uninstall does not read).
  - `tests/test_watchdog_cgroup_pc.py`: 8 cases; with the deploy/fake_adb test files 186 passed (4 s); ruff
    clean. NEG on `ea08aab` (stage-1 head): NEG OK, 8 failed. `test_blind_stop.py` not re-run (it never
    calls deploy; the fake_adb branch only matches commands with both `/cgroup` and the pid file name).
- [x] 3. docs (warnings, SECURITY, agent-map line, STATUS; no version bump, no release notes)
- [x] lead accepts the rule-1 exception, narrowed: section "Lead decisions" D1-D6 (`/acct/cgroup.procs`, own pid, bounded attempts)
- [x] lane gates on `train-132` (t2-gates, 2026-12-02): G3 PASS (simulate_waiting, 229.8 s), G4 PASS (25 passed: `test_watchdog_cgroup.py` + `test_watchdog_cgroup_pc.py`), G5 PASS (ruff on 5 changed .py files, HEAD and base both clean, 0 new findings), G6 PASS (scan_injection 0 hard, 0 notice); logs in `C:/dev/ggl-wt/review-t2/gates-p132-a-watchdog-G*.log`
- [x] review (normal + adversary) SHIP
- [x] SHIP: reviewed head 43b27fd4cfe735dd3f603c54ffc820db053e42c3; review files C:/dev/ggl-wt/review-t2/w1-r1-review.md, C:/dev/ggl-wt/review-t2/w1-r1-adversary.md; live notes: none
- [x] review round 1 fix (D7; adversary F1, review minors 1 and 2)
  - `deploy` calls `watchdog_cgroup` right after `permissive_guarded` returned True, before the stale-receiver
    block and `[2/6]`, every round; the call after `[6/6]` removed. Polling: first read at once, then every
    `WD_CGROUP_STEP_S` 0.5 s, at most `WD_CGROUP_WAIT_S` 5 s (10 sleeps, 11 reads); `'outside'`/`'unknown'` end
    at once; after an earlier `'inside'` in this launcher process: one read, no sleep, no warning. Ctrl+C in
    the wait unwinds through deploy's first `except BaseException` (stop_receiver).
  - Tests: `test_watchdog_cgroup_pc.py` 11 (F1 ported; inside polls; round after inside; every round reads;
    unknown no wait no refusal); `test_watchdog_cgroup.py` new `test_layout_not_as_d2_says_so_once_and_never_tries`
    (root groups, ext4 mount): the D3 line unconditionally, exactly once, no other `cgroup:` line.
    The 17 deploy/fake_adb test files with the PC file: 298 passed. `test_watchdog_cgroup.py`: 19 passed
    (127 s). ruff clean. `fake_adb.py` unchanged.
  - NEG vs `d3baca8` (`--files orchestrator/deploy_goggles3.py`): whole PC file NEG OK (6 failed, 5 passed:
    the unchanged-behaviour cases); `-k f1` NEG OK (1 failed).
  - Docs: counts are the bound (one at start plus at most 120 on ticks, 121 writes, repeated only while the
    read-back shows the old group); the PC read's new place in warnings, SECURITY, STATUS, agent-map.
    G8 item 2 now says where the quiet line sits. `natartos_watchdog.sh` untouched.
- [ ] G8 items 1-5 (lead); item 6 asked in issue #9
- [ ] 4. version 1.3.2 and release notes (lead)
- [x] review round 2 (the D7 fix, head 3970133): SHIP, 0 blocker, 0 major, 2 minor, 1 nit (C:/dev/ggl-wt/review-t2/w1-r2-review.md). The lead closed all three by hand: R2-1 the warned state of this launcher process is kept in SESSION['wd_cgroup_warned'] apart from the last result (inside, unknown, inside: no second wait, no second warning, and no wrong "could not read" line); R2-2 --uninstall calls the same read-only watchdog_cgroup after its SELinux step, before pkill and remount,rw (the pinned command list of tests/test_deploy_guard.py has the read); nit: docs/warnings.md says 120 ticks, not 120 seconds. Tests: both adversary tests of round 2 ported into tests/test_watchdog_cgroup_pc.py; that file and tests/test_deploy_guard.py: 79 passed; ruff clean on the changed files. Not run on the goggles.

## Cost notes

- Planning (p132-a): ~14 replies; most went to reading the 300-line watchdog script and the start/guard code in
  slices; cheaper: an agent-map line naming `take_guard` order and the harness fixture layout.
- Stage 1 (p132-a): ~16 replies; most wall time went to the shell harness on Windows (64 old tests 382 s,
  NEG 83 s, 120-tick case 83 s); cheaper: a pytest marker for the slow watchdog files so a stage can run
  them once in the background while writing the status, and the NEG repo path in the plan fixed to `p132-a`.
- Stage 2 (p132-a): ~10 replies; most went to finding how fake_adb models the watchdog and which tests pin
  deploy's command list; cheaper: an agent-map line for fake_adb's watchdog attributes and the pinned lists.
- Stage 3 (p132-a): ~5 replies; most went to reading the doc slices; cheaper: nothing, the stage was small.
- Gates t2 (p132-a, train-132): ~45 replies; most went to waiting for G3 (230 s real time) with one-liner polls, since
  background waits return at once and no Monitor tool is loaded; cheaper: gates.py printing a line per gate as it
  finishes, and a lane G4 target that names the lane's test files so the full suite is not the default.
- SHIP record (p132-a, t2-ship): ~4 replies; most went to reading the prompt and the status file; cheaper: the status file's SHIP line format given as a ready-made line in the task.
- G8 live (p132, lead chat 11 worker): ~30 replies; most went to adapting the t2 tools (READY-relative reads, a timestamped run-log tail added only after S1) and to the 4-minute wait after the refused `adb reboot`; cheaper: tools that already time the run log, and knowing beforehand that this firmware refuses `adb reboot` (S3/S4 need a person).
- Review r1 fix (p132-a, D7): ~16 replies; most went to the slow shell harness run (test_watchdog_cgroup.py, ~150 s) and finding the doc sentences; cheaper: D7 naming the exact doc lines and the harness file runnable by -k for the one new case.
