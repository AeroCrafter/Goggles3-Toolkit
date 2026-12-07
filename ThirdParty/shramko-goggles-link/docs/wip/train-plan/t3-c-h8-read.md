# Lane t3-c-h8-read: when the first upload is refused, the program reads and names the facts (H8, stage 1)

Train 3 (after 1.4.0). Branch `t3-c-h8-read`, worktree `C:/dev/ggl-wt/t3-c`, base: the `train-3` commit that adds this
file. Planned 2026-12-03 (planner of chat 18) from `C:/dev/ggl-wt/review-t2/h8-plan.md` stage 1 only (sections 1-3, 5,
6), with the eight fixes A1-A8 of `C:/dev/ggl-wt/review-t2/h8-adversary.md` (`PLAN: SHIP`) applied below. The reply
fixes R1-R5 of that file are about texts to people, not this lane. Facts by case: `review-t2/people17/h8-cases.md`.
Read first: `t3-00-common.md`, `00-common.md` ("Device-safety rules", "Gates"), this file, `docs/agent-map.md`.

DEVIATION: the people of #71, #79, #85, #87 want the receiver installed. This lane does not make their goggles work:
it reads a fixed set of read-only facts at the refusal, puts them in the log and says plainly what this run did and
did not do. Ways around the refusal (h8-plan section 4, O1-O4) each change what the program writes and need their own
plan and adversary after the reports of this lane exist; the honest end may be "this unit cannot be set up".

## Owner requirement

Issues #71, #79, #85, #87: the receiver setup stops at the first upload into `/data/local/tmp` (`push
natartos_watchdog.sh -> /data/local/tmp/natartos_watchdog.sh.tmp failed: adb: error: stat failed ... Permission
denied`), and the log names no cause. Journal row of 2026-12-03 in `.claude/skills/goggles/references/checks.md`:

> #71, #79, #85, #87: установка приёмника отказывает на части очков, журнал не называет причину | на нашем стенде не
> воспроизводится; поймал бы сбор читающих данных при отказе | линия H8, стадия 1 (план `h8-plan.md`); обратная
> связь из программы (R43)

English: "#71, #79, #85, #87: the receiver installation is refused on some goggles, the log does not name the cause |
it does not reproduce on our stand; collecting read-only data at the refusal would have caught it | line H8, stage 1
(plan `h8-plan.md`); feedback from the program (R43)".

How this lane serves it: at the refusal the program itself reads eleven read-only facts (context, labels, SELinux
state, build, mounts, adbd's domain) and writes them into the run log and a summary, so one report from a refusing unit
decides between the candidates C1-C6 of h8-plan without asking the person to type commands.

## Status

- [ ] Plan written (2026-12-03, planner chat 18)
- [x] S1-a read set `H8_READS` and `TmpRefused` at the refused push (incl. A1, A2, A3, A7). `H8_READS` 19
  entries (the 9 getprops separate), D11 via `h8_adbd_read`, then `firmware_of(adb, timeout=10)` (its return value
  only). Tests T1 (+ budget cut), T2 (+ whitelist mutations), T2b, T7 in `tests/test_h8_tmp_refused.py`: 16 passed;
  NEG OK on 79be78b (9 failed); T7 mutation (catch every `RuntimeError`) MUT OK; `test_deploy_guard` still passes.
  T1 checks the "stop_once" part only through T3 (below): the launcher's `stop_once` is a closure in t3-d's file.
- [x] S1-b `selinux_read` and the `None` answer in `restore_enforcing` (incl. A6). Same command as
  `_selinux_is_permissive` (no new command), whole lines only; disagreeing lines = `None`. `take_guard`'s blind
  read (`_selinux_is_permissive`) unchanged, as planned. T4 (9 parse cases + 3 refused answers): NEG OK on eab8ecf
  (12 failed). Pinned list (T4): goggles in the stock state (svc running, stock dji_glasses, nothing of ours), each
  of the two `stop_receiver` calls sends exactly these start/kill-like commands: `WD_STOP`, then
  `busybox pkill -9 eyepiece_bridge 2>/dev/null`; `restore_stock_ui` itself sends none there (only `UI_STATE` and
  `rm -f /data/local/tmp/natartos_inject.pid`); no `remount`, `setenforce`, devmem write; RECOVERY twice.
- [x] S1-c refusal path sends nothing to undo: T3 (deploy and uninstall) passes; mutation "take_guard moved after
  `[2/6]` remount" MUT OK (deploy case fails). "stop_once sends nothing" is checked as its three SESSION flags all
  false after the refusal (`stop_once` is a closure in t3-d's launcher). Own tests G4 set: 164 passed; ruff clean.
- [x] S1-d `TMP_REFUSED_TEXT`, `UNINSTALL_TMP_REFUSED_TEXT` (each with a `{summary}` slot) after `TmpRefused`. T5a
  (2 texts + planted-cause control) reuses the tone lists of `test_start_notice.py` (that file scans only the
  launcher, notices and docs, so the constants are scanned by T5a); NEG OK on 79be78b (2 failed);
  `test_start_notice.py` 12 passed. Request R-c1 to t3-d written below ("Requests out").
- [x] S1-e `Adb.push` error: local file name only; the folder is also removed from adb's own stderr (`\`, `/`
  spellings). T6 (2 path spellings): NEG OK on 79be78b (2 failed). `Permission denied` still reaches `take_guard`.
- [x] S1-f `scan_report` calls `tmp_refusal_report(adb, log, firmware=rep['firmware'])` after its SELinux line
  (no second `getprop` dump); summary in `rep['h8']`. T8 in `test_deploy_guard.py`
  (`test_scan_report_sends_the_h8_set_and_nothing_else_new`): NEG OK on 79be78b (1 failed). G4 own tests:
  170 passed; `test_launcher_131.py` 25 passed; ruff clean on the 3 changed files.
- [x] review + device-safety adversary of the diff: `SHIP` (review 18, M1, M2, m1-m7)
- [x] fix round on review 18: M1 refusal matched only on the goggles' side (`H8_REMOTE_REFUSAL`: target under
  `/data/local/tmp/` or adb's "remote ...: Permission denied"); m1 each read's timeout cut to the time left of 60 s;
  m2 NULs dropped from fingerprint and firmware in the summary; m3 answer lines cut at `H8_MAX_COLS` 300. Both strict
  xfails now pass; new tests: line-length cap, two remote wordings still `TmpRefused`. Four test files: 141 passed;
  ruff clean. NEG OK on d451321 (adv file: 3 failed: M1, m2, m3). m1's tightened bound (<= 60) does not fail on the
  old code with 10 s steps (it lands on 60 exactly): not a negative control. Skipped: m4 (needs `Adb.push`
  path-prefix rule, widen later), m5 (scan_report order + launcher "lines above" text: t3-d's file), m6 (T5a widening,
  outside this round's list), m7 (wording note only). R-c1 now says: no merge without it, no retry of `TmpRefused`.
- [ ] live scenario L1-L4 (lead, under the lock)

## Entry points (verified with `grep -n` on `origin/main` 79be78b, 2026-12-03; same lines as `081b930`)

| What | Where (`orchestrator/deploy_goggles3.py` unless named) |
|---|---|
| `Adb.shell` (default timeout 60 s), `Adb.push` (full local path in the error) | `Adb` (96), `shell` (117), `push` (123) |
| First write of a run: the watchdog push, then its start | `take_guard` (1117): `push_verified` at 1134, `start_watchdog` at 1135; blocked check 1128-1133 |
| `take_guard` callers | `deploy` (688) at 701 (before the `try` and before `[1/6]`); `uninstall` (1305) at 1321 |
| SELinux reads | `_selinux_is_permissive` (227), `_shell_blind` (883), `restore_enforcing` (973), the `None`-blind read at 1001 |
| Firmware | `firmware_of` (291; sends a full `getprop` dump) |
| Read-only scan mode | `scan_report` (327); test `tests/test_deploy_guard.py::test_scan_report_never_writes` (158) |
| Old-watchdog stop and state reads | `WD_STOP` (817), `UI_STATE` (829), `stop_receiver` (1268) |
| Launcher (owned by t3-d) | `shramko_goggles_link.py` `stream_rounds` (1320, generic `RuntimeError` branch), `--uninstall` branch (1258-1267, catches only `SelinuxWriteMismatch`), `stop_once` (1305) |

## Stages

| # | Kind, model | What | Ready when |
|---|---|---|---|
| 1 | code that sends commands to goggles (opus) | S1-a, S1-c, S1-f | T1, T2, T2b, T3, T8 pass; NEG OK / mutation controls; G1, G4 own tests, G5 on changed files, G6 |
| 2 | code on the SELinux undo path (opus) | S1-b | T4 passes, NEG OK |
| 3 | texts and privacy (opus: texts of a refusal on goggles) | S1-d constants, S1-e | T5a, T6 pass, NEG OK |

### S1-a: read set at the refusal

`H8_READS`, a literal tuple, D1-D11 of h8-plan section 2: `id`; `cat /proc/self/attr/current`; `cat /proc/self/status`
(PC keeps `Cap*`, `NoNewPrivs`, `Seccomp`); `ls -ldZ / /data /data/local /data/local/tmp`; `ls -lZ /data/local`;
`getenforce`; `cat /sys/fs/selinux/enforce`; `getprop <name>` for `ro.build.fingerprint`, `ro.vendor.build.fingerprint`,
`ro.build.type`, `ro.debuggable`, `ro.secure`, `ro.adb.secure`, `ro.boot.selinux`, `service.adb.root`,
`init.svc.adbd`; `mount` (PC keeps lines with ` /data`); `cat /proc/uptime`; `pidof adbd`; `cat /proc/<pid>/attr/current`.
Each a separate `adb shell` call with `2>&1` appended, **timeout 10 s passed explicitly** (A3), whole set capped at
60 s (the rest skipped with a log line), output capped at 40 lines per command, filtering on the PC.
- A1: the firmware is taken by calling `firmware_of(adb)` and **only its return value** is logged; the raw `getprop`
  dump never enters the log or the summary.
- A2: D11 is built only from a `pidof adbd` answer matching `^[0-9]+$` (one pid); several pids or text = D11 skipped.
- A7: D8 (`mount`) and D11 (adbd's domain) are decisive reads, not optional; candidate C6 is "a filesystem mounted on
  `/data/local/tmp`, e.g. FUSE without `allow_other`". The adb `stat` of a push is done by adbd itself, not the shell.
`tmp_refusal_report(adb, log)` sends them and returns a short summary (shell context; `/data/local/tmp` statable
yes/no; enforce readable yes/no; fingerprint; firmware). In `take_guard`, around `push_verified` at 1134 only: a
`RuntimeError` whose text has `Permission denied` calls the report, logs it under `goggles read-only facts (H8)` and
raises `TmpRefused(RuntimeError)` with the summary. Any other push error goes the old way.

### S1-b: `selinux_read` and the doubt

`selinux_read(adb)` returns `'permissive'`, `'enforcing'` or `None`, matching whole words or lines only (`Enforcing`,
`Permissive`, `1`, `0`; never `endswith('0')` on output that keeps stderr) (A6). In `restore_enforcing` at 1001,
`None` is not "enforcing": `selinux_wrote` stays True and RECOVERY (power-cycle) is printed. Consequences, written
here as the adversary asked (A6): `stop_once` then runs `stop_receiver` a second time (`model_gate`,
`stop_by_watchdog`, `WD_STOP`, `pkill`, `restore_stock_ui`, the `/dev/mem` read; RECOVERY twice);
`deadman.session_active` stays True, so closing the window sends the stop request (`touch` in our folder);
`uninstall` keeps the watchdog files. No restore write, no remount. `take_guard`'s own blind read (1128-1133) is
unchanged in this stage (h8-plan: listed, not in stage 1).

### S1-c: the refusal path has nothing to undo

The refused push does NOT go through `stop_receiver`: before it only reads and `WD_STOP` ran; this session's watchdog
starts after the push; SELinux and `/vendor` are touched only after `take_guard`. Pinned by T3.

### S1-d: texts (constants here, wiring by t3-d)

`TMP_REFUSED_TEXT` (setup) and `UNINSTALL_TMP_REFUSED_TEXT` (A4) in `deploy_goggles3.py`. Setup text: the goggles
refused the first file the program copies, into `/data/local/tmp`; **this run installed nothing** (A5); this run did not
change SELinux or `/vendor`; files of an earlier version, if one ran, were not touched; service mode stays on until the
goggles are switched off; the summary lines; "send us the report file below: it has the facts we would otherwise ask
you to type". Uninstall text: this uninstall removed nothing; files of an earlier version, if any, are still in
`/vendor/natartos`; service mode stays on until power-off. Both: no "run this program again", no "nothing changed"
without "this run" (A8), no "it is SELinux" as a fact (A7). Request R-c1 to t3-d: in `stream_rounds` catch
`deploy.TmpRefused` before the generic `RuntimeError` (no retry round), and in the `--uninstall` branch, each giving
`Fatal` with the matching constant. Until R-c1 lands, `TmpRefused` (a `RuntimeError`) gets today's generic text with
the summary: safe, but it still says "run this program again".

### S1-e: privacy

`Adb.push` error carries the local file name only, not its folder (the Windows user name reached pasted logs).

### S1-f: `--scan-report`

`scan_report` also sends `H8_READS` (same caps), so the set can be read on our unit and on any unit without a failed setup.

## Test of done (`tests/test_h8_tmp_refused.py`, new; fake Adb as in `tests/test_deploy_guard.py`)

| Test | Checks | Control |
|---|---|---|
| T1 | refused push: `deploy` raises `TmpRefused`; the log has the H8 block; commands after the push equal `H8_READS` in order; every H8 read has `timeout <= 10`; set cut at 60 s; no `[ro.serialno]` text in the log block | NEG on 79be78b |
| T2 | static: each `H8_READS` entry with the literal `2>&1` removed first starts with `id`, `cat `, `ls -l`, `getprop `, `getenforce`, `mount`, `pidof ` and has none of `>`, `&`, `|`, `;`, backtick, `$(`, `/data/local/tmp/` as a target | mutation (`touch x` added must fail) |
| T2b | D11 built only from `^[0-9]+$`; two pids or text = skipped; the built string passes T2's whitelist | NEG on 79be78b |
| T3 | full command list of a refused run has no `remount`, `/dev/mem`, `devmem`, `setenforce`, `chmod`, `mkdir`, `mv`, `touch`, `start `, `setprop`; its only `rm`/`kill` is the literal `WD_STOP`; `stop_once` sends nothing | mutation (move `take_guard` after `[2/6]` in a scratch copy: must fail) |
| T4 | refused `getenforce` and `cat`: `selinux_wrote` stays True, RECOVERY logged; then `stop_once` sends no `remount`, `setenforce`, `/dev/mem` write, and no `start`/`kill` beyond the list `restore_stock_ui` sends today for the same goggles state (worker pins the exact list in Status; the reviewer checks it) | NEG on 79be78b |
| T5a | both text constants have their parts, "this run", no "run this program again", no "nothing changed" alone, no "SELinux" as a cause | NEG on 79be78b |
| T6 | push failure message has no parent folder of the local file | NEG on 79be78b |
| T7 | push failing with a timeout or `no devices`: no read set, the old `RuntimeError` | passes today: mutation (catch every `RuntimeError`) |
| T8 | `scan_report` sends `H8_READS` and no other new command (extends `test_scan_report_never_writes`) | NEG on 79be78b |
NEG: `neg_control.py --repo C:/dev/ggl-wt/t3-c --ref 79be78b --files orchestrator/deploy_goggles3.py -- <venv python>
-m pytest -q tests/test_h8_tmp_refused.py`. G4 own tests: `test_h8_tmp_refused`, `test_deploy_guard`,
`test_stock_restore`, `test_uninstall_unfinished_stop`, `test_model_gate_text`, `test_deploy_stale_bridge`.

## File ownership

| File | Owner |
|---|---|
| `orchestrator/deploy_goggles3.py` (all of it in train 3) | t3-c |
| `tests/test_h8_tmp_refused.py` (new), `tests/test_deploy_guard.py` (T8 only), `tests/fake_adb.py` (refusal answers only, if needed) | t3-c |
| `shramko_goggles_link.py` | t3-d: request R-c1 |
Requests out: R-c1 to t3-d (written 2026-12-04, S1-d): in `shramko_goggles_link.py` `stream_rounds`, add
`except deploy.TmpRefused as e: raise Fatal(deploy.TMP_REFUSED_TEXT.format(summary=e.summary)) from e` before the
generic `except (RuntimeError, SystemExit)` (no "goggles went away" retry round for it); in the `--uninstall`
branch, next to `SelinuxWriteMismatch`, `except deploy.TmpRefused as e: raise
Fatal(deploy.UNINSTALL_TMP_REFUSED_TEXT.format(summary=e.summary)) from e`. Optional: after `--scan-report` the
line "Send the line above" becomes "Send the lines above" (the H8 block now follows the SELinux line). Test idea for
t3-d: a fake `deploy` raising `TmpRefused('S')` gives `Fatal` whose text has `S` and no "run this program again".
Review 18 (M2): lane t3-c must not be merged without R-c1 in the same train, and the launcher must not retry a
`TmpRefused` round (no "goggles went away" retry, no second read set): without R-c1 the read set can run up to 5 times.
Requests in: R-b2 from t3-b (state `stuck` in `stop_by_watchdog`, only after t3-b stage 3); R-d1 from t3-d (none
needed if t3-d keeps its end-state reads in its own file; see `t3-00-common.md`).

## Device safety

Rules of `00-common.md` in full. No new write path, no new privilege; every added command only reads (h8-plan
section 6, adversary "13 of 13 read only"). Reads run only after a push refused with `Permission denied`, and in
`--scan-report`. Stage 1b (policy hashes, file-context lines) is NOT in this lane: it waits for L4.

## Live scenario (lead, under `C:/dev/.goggles-lock`, Goggles 3 alone on USB, Integra off, launcher only)

Goggles 3 on firmware 01.00.1400, setup works; the goggles are at the laptop. Reference: `checks.md`, "Живые сценарии",
scenario 1 for the normal run.
- L1 `--scan-report`: every D command answers; output saved (labels of `/data/local/tmp` on a working unit).
- L2 before and after L1, the same set plus `ls -lZ /data/local/tmp` and `sha256sum` of our files there: identical
  except `/proc/uptime` and pids (the set changes nothing on hardware).
- L3 one normal `short` run after L1 goes through `[1/6]-[6/6]` and stops as before.
- L4 do the stage 1b paths exist on 1400? Result into Status; 1b is a later lane.
Not provable here: the refusal itself, the text a refusing unit gets, the cause.

## Not in this lane

Stage 1b; options O1-O4; replies to #71, #79, #85, #87 (fixes R1-R5 of the adversary, people-side work);
`take_guard`'s blind read (1128-1133); attaching the facts to a feedback report (t3-d, stage 2b there).

## Cost notes

- 2026-12-03 S1-a..c worker: ~17 turns; most went to reading `deploy_goggles3.py` and test helpers in slices to
  learn how `FakeAdb` answers; a short "how to drive deploy against FakeAdb" note (handlers needed for
  model/vendor gates, push override) in `tests/fake_adb.py`'s docstring would save 3-4 turns. Mutation controls
  used a scratch replace-and-restore script (pairs of text files); `neg_control.py` cannot do mutations.
- 2026-12-04 S1-d..f worker: ~12 turns; most went to reading context (4 plan files) and the launcher's exit
  branches for R-c1; the tone test scans a fixed file list without `deploy_goggles3.py`, found only by reading it.
  Cheaper: the plan naming the launcher line numbers of the `Fatal` branches and that the tone test must be reused.
- 2026-12-03 reviewer/adversary (chat 18): ~17 turns, SHIP with M1/M2; most went to one mutation retry because
  asserts inside a fake `shell` are swallowed by the report's `except Exception` (record violations instead).
  Cheaper: a reusable mutation script beside `neg_control.py`.
- 2026-12-03 fix round (review 18): ~12 turns; one turn lost to a heredoc Python replace script whose escapes broke
  (`\x00` in a heredoc). Cheaper: write replace scripts with Write from the start.
