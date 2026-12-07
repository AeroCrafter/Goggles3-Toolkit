# Lane t3-d-feedback: report a problem straight from the program, console stage (R43)

Train 3 (after 1.4.0). Branch `t3-d-feedback` (worktree `C:/dev/ggl-wt/t3-d`) in this repo and branch
`t3-d-app-report` in the site repo `C:/dev/shramko-drony-bydgoszcz` (worktree `C:/dev/ggl-wt/t3-d-site`). Base: the
`train-3` commit that adds this file. Planned 2026-12-03 (planner of chat 18) from
`C:/dev/ggl-wt/review-t2/fb17-plan.md`, stage 1 (console) with the sections it uses (2-7, 9). This lane also owns the
launcher for train 3 and wires the launcher requests of t3-b, t3-c and t3-e (stage d0). Read first: `t3-00-common.md`,
`00-common.md` ("Device-safety rules", "Gates"), this file, `docs/agent-map.md`.

DEVIATION 1: no adversary record exists for fb17-plan (searched `review-t2/` and `review-18/`). Its goggles reads are
read only, but stage d1a below is a device-safety adversary read before any code sends them.
DEVIATION 2 (fixes to the source, the lead decides): fb17 section 9 lists `dmesg 2>/dev/null` and an unfiltered
`getprop` while its own test bans `>` and `&`, and h8-adversary A1 asks for no full `getprop` dump (serials). Here:
named `getprop <key>` reads only, `2>&1` appended by the code like H8, `dmesg` without redirection.
DEVIATION 3: fb17 stage 1 edits `eyepiece-pc/eyepiece_pc.py` (GPU temp in the stats line, display mode line,
foreground name) and `deploy_goggles3.py` (`end_state`). Those files belong to t3-b and t3-c in this train. Here the
GPU, display and foreground samples come from a launcher-side sampler in this lane's own files, and the end-state
reads live in `orchestrator/feedback.py`. The sender keeps its lines; `timeline.py` parses them.
DEVIATION 4 (ADV-19, replaces the earlier text; lead decision 4 of `t3-00-common.md`): groups 1-3 are pre-ticked only
because everything in them is technical and masked; G4 (foreground program, class A) and G5 are NEVER pre-ticked,
also when G4 has a value. Foreground samples go only to G4, never into the run log (else G1 would carry them).

## Owner requirement

Brief, 2026-12-03 about 19:48, lines 640-642 (start cut by speech recognition):

> какую-то систему обратной связи. У нас вроде бы это где-то есть в заданиях. И нужно максимально удобно, просто и
> быстро, чтобы пользователи рапортовали о каких-то проблемах. Чтобы была возможность, чтобы они предоставили всю
> необходимую информацию в автомате, согласившись там какими-нибудь галочками. Ну и чтобы можно было что-то написать.
> Но я не думаю, что многие пользователи будут что-то писать, поэтому нужно собрать как можно больше автоматической
> информации, чтобы исправить подобную ошибку. Если чего-то из этого нету в наших планах, то подумай, куда это
> вставить. Я имею в виду обратную связь непосредственно с программы, которую они запустили у себя на компьютере, и
> что-то там не заработало. Заглючило.

English: "... some feedback system. I think we have it somewhere in the tasks. And it must be as convenient, simple and
fast as possible for users to report problems. So that they can provide all the necessary information automatically,
agreeing with some ticks there. And so that they can write something. But I do not think many users will write
anything, so we need to collect as much automatic information as possible to fix such a bug. If something of this is
not in our plans, think where to put it. I mean feedback directly from the program they started on their computer,
and something did not work there. Glitched."

R43 (TZ note, row R43): "Обратная связь прямо из программы, когда что-то не заработало или заглючило: сообщить
максимально просто и быстро; всё нужное для починки собирается автоматически, пользователь соглашается галочками;
написать текст можно, но не обязательно". English: "Feedback straight from the program when something did not work or
glitched: report as simply and quickly as possible; everything needed for the fix is collected automatically, the user
agrees with ticks; writing a text is possible but not required."

How this lane serves it: at an error exit, after a troubled run, on one key R at any time and at the next start after
an unclean run, the program offers a report in two presses (R, S); it collects the run log, a picture timeline, PC,
graphics, USB and goggles facts by itself, shows the exact text before sending, and a note is optional.

## Status

- [ ] Plan written (2026-12-03, planner chat 18)
- [x] d0. launcher wiring of requests R-b1, R-c1, R-e1 (early merge into `train-3`). Merge of `train-3` 9d73848;
  commits 149c7d9 (R-b1), e1e4c7f (R-c1), R-e1 in the commit that ticks this line. Not run: G1-G9, live (not
  confirmed on goggles). Ambiguity decided: with Goggles 3 AND a refused model on USB, selfcheck prints FOUND for
  the other model and still PASS (the program takes the Goggles 3; `pick_device` order); UNSUPPORTED MODEL only when
  the device the program would take is refused. `--uninstall` has no launcher `stop_once` (its own stop is inside
  `deploy.uninstall`; TmpRefused comes from `take_guard` before that try): unchanged, only the text is new.
  R-b1 (parts 1, 2 items 1-4) done: tests `test_launcher_picture_stopped.py` 4, `test_launcher_stats_progress.py` 2,
  NEG OK both against 9d73848; fake `deadman` of the rigs in `test_launcher_131.py`, `test_launcher_passes_tuning.py`
  got the three new names (and `log_only` the `mark` keyword). R-c1 done (stream and `--uninstall`, plus the
  optional "Send the lines above"): `test_launcher_tmp_refused.py` 3, NEG OK against 9d73848. R-e1 done:
  `test_selfcheck_refused_model.py` 4 (Windows only, skipped elsewhere), NEG OK (2 of 4 fail on 9d73848; the 2
  "unchanged" cases pass there by design). All launcher tests + `test_start_notice.py`: 517 passed, 3 skipped; ruff
  clean on changed files.
- [x] d1a. device-safety adversary read of `feedback.READ_COMMANDS` and when they run (`C:/dev/ggl-wt/review-19/t3d-d1a-adversary.md`: SHIP after the ADV-19 edits in this file)
- [ ] d1. program side: sanitiser, bundle, timeline, sampler, consent preview, triggers (a), (c), (d), (b) without goggles reads
  (cut in three by the lead of chat 19):
  - [x] d1.1 core `orchestrator/feedback.py` (sanitise, bundle and groups, signature, preview file, RunState, send and
    offline queue) and `tests/test_feedback_sanitiser.py` 33, `test_feedback_bundle.py` 10, `test_feedback_send.py`
    15: 58 passed; ruff clean. Privacy NEG by mutation (16 of 16 fail when the rule is broken: rules 1-7, M7 below
    home, argv, URL, salt, defaults with G4, foreground into G1, note without G5, preview rewritten in place, sent
    bytes != preview bytes); `neg_control.py` against bc0724f NEG OK. Corpus: #85 and #87 attachments downloaded to
    `C:/dev/ggl-wt/untrusted-logs/` (read with `python -I`), names replaced by `Pylvon`/`vorna`, plus this PC's
    live76b b1 log, in `tests/data/feedback/*.txt` (`.log` is gitignored). Wire contract below. For d1.3: the
    module imports no launcher, no `msvcrt`, starts no thread on import (tested in a subprocess).
  - [x] d1.2 `eyepiece-pc/timeline.py`, `orchestrator/foreground.py` (sampler) and their tests: merged from
    `t3-d-feedback-d12` (status `t3-d-feedback-d12.md`: timeline 11, sampler 19, NEG OK both)
  - [x] d1.3 launcher wiring (commits 1b1c91a m1, 6773dc0 run log, fb701fc offers/keys/state/sampler/spec, and the
    commit that ticks this line: real-console Ctrl+C proof). m1 of the d0 review: `tmp_refused_text`, round > 1 drops
    "installed nothing"/"not touched" (`test_launcher_tmp_refused_rounds.py`, reviewer's test, NEG OK). Run log: every
    `on_stats` line that is not a plain stats line (`plain_stats_line`) is logged, stats still 1 in 10, keep-alive sees
    every line (`test_launcher_run_log.py` 2, NEG OK). `run.state` (`feedback_start` after `show_start_notice`,
    `feedback_end` in `run()`), (d) once per log, (a)/(b) `report_offer` in `run()` after `main()` returned, after
    `keys_stop()` and `_stop_bundled_adb()`, phase flag `set_phase` -> `feedback.PHASE` (`setup`/`stream`/`ended`),
    goggles=None; key thread `KeyReader` (kbhit poll 0.1 s, '\x03' -> `interrupt_main`, none without a console
    stdin, paused during a `--play360` stream: the player reads those keys); sampler from `on_picture` to after
    `stop_once`; report summaries go to the window only (`_console`), never the run log. Tests
    `test_feedback_offer.py` 23 (NEG OK against 6773dc0), `test_ctrl_c_console.py` 5 (real console, see below),
    spec `feedback`, `foreground`, `timeline` (`test_spec_hiddenimports.py` 3, NEG OK). Report keys at exit: R, 1-5,
    N (note/e-mail via `input()`), S, Enter; before a stream R, 1-4, S. Env `SHRAMKO_REPORT_TEST=1` sends
    `X-Drony-Test: 1` (for the live scenario). Ctrl+C proof (lead decision 4): child in `CREATE_NEW_CONSOLE`
    (hidden) runs the real `KeyReader`; Ctrl+C as `GenerateConsoleCtrlEvent` and as the typed keystroke
    (`WriteConsoleInputW`, VK C + LEFT_CTRL), with and without a key first: KeyboardInterrupt in 0.21-0.34 s (4 of
    4); control: a thread parked in `getwch` swallows the keystroke as '\x03' (B1 reproduced), while the
    `GenerateConsoleCtrlEvent` form passes even then, so the live tool's stop cannot show B1. Not confirmed on goggles.
  - [x] d1 fix of review 20 round 1 (commits a36e8dc, f5c291e, 9f7e92b; lane tests 168 passed, ruff clean; not
    confirmed on goggles; round 2 review pending) (`C:/dev/ggl-wt/review-20/t3d-d1-review-r1.md`), adversary tests copied to
    `tests/test_feedback_adversary_r20.py`:
    - [x] R20-N1 (+ R20-R3): `feedback.final_answer`: every 4xx except 408, 425, 429 is final (`refused`, dropped
      from the queue, one log line); a 2xx without an id is `error` (kept as the file, never re-sent).
      `test_feedback_send.py` +17 (`*_r20`), NEG OK against 9542c29 (9 of 17 fail there).
    - [x] R20-D1: "the receiver did not end" only from this run's stop verdict: `stop_warn(deploy, text)` sets
      `FB['receiver_left']` on the exact `BRIDGE_LEFT`/`BUTTONS_HELD` text; `trouble_reasons` no longer matches
      'did not end'; step-down by the sender line start `autotune step-down failed`; bundle `_EVENT` matches
      `receiver (on|in) the goggles did not end`, not the unclean notice. Other patterns checked: `The connection
      to the goggles ended` and `Receiver is running` are line starts printed only by `stream_rounds`; timeline
      kinds are line starts except `restart` (substrings of sender lines `restarting the pipeline/encoder`): no
      program notice, help text or path prints those words; left as is. `tests/test_feedback_r20.py` 8 +
      adversary test, NEG OK against a36e8dc (7 of 9 fail; the 2 passing are a positive control and a title case
      that was already a line start).
    - [x] R20-S1 (+ R20-R2): after `main()` returned, `keys_stop`, `set_phase`, and `feedback_end` (from the
      stop's own verdict, before any parsing) each absorb a KeyboardInterrupt; the rest is `_run_end`, called under
      `except KeyboardInterrupt`; no new wait on the clean exit. `report_offer` returns False when the offer itself
      failed, and an own window then still waits for Enter. Tests `test_feedback_r20.py` +6 (Ctrl+C at adb, offer
      line, parse; clean exit waits for nothing; failed build waits; Enter closes once) + 2 adversary tests, NEG OK
      against f5c291e (KeyboardInterrupt escapes there).
    - [x] Minors: R20-R3 fixed with N1; R20-R4 `collect(prev=FB['prev'])` (the state read before `running`), the
      `run_state.read()` fallback stays for callers without it; R20-R5 heading "Report of the previous run" when
      the exit class is `previous run`; d1a m6 closed by R20-D1 (no goggles statement without a stop verdict).
      Tests in `test_feedback_r20.py` (R4, R5), NEG OK. None left open. `test_feedback_offer.py`
      `test_trouble_reasons_from_real_line_shapes` changed: the receiver line in a log is no longer a reason.
  - [x] d1 small items of review 20 round 2 (`C:/dev/ggl-wt/review-20/t3d-d1-review-r2.md`), done in lead 20's d2
    stage: R20-R3 on the flush path (`queue_flush` unlinks on any 2xx; adversary test copied to
    `tests/test_feedback_adversary_r2.py`, NEG OK against af24110); R2-m2 (a) a RECOVERY line through `stop_warn`
    sets `FB['stop_unfinished']`, (b) `stop_once` sets `FB['stop_open']` before `stop_receiver` and clears it after
    it returned, so a Ctrl+C inside the checked stop leaves it; both -> run.state `trouble`, reason "the stop did
    not finish" (`stop_trouble()`, `trouble_reasons`); console text unchanged. `tests/test_feedback_stop_unfinished.py`
    3, NEG OK against af24110 (2 of 3 fail there; the third is the clean control). Live scenario item 7 added.
    Not confirmed on goggles.
- [x] d2. end-state reads from the goggles (after d1a `SHIP`), lead 20. `feedback.end_state(adb)` sends only
  `READ_COMMANDS` (the ADV-19 M1 tuple verbatim, 13 commands, no `2>&1`, no pipe); refuses unless
  `PHASE == 'ended'`; needs this session's transport (`adb.transport`), an adb server already listening (plain TCP
  connect to `ANDROID_ADB_SERVER_PORT`/5037, so no adb client call that could start one) and `get-state` = device
  (3 s); one 30 s monotonic deadline from before `get-state`, each read `min(10, left)`, the first timeout or
  `error:` answer ends the set; watchdog `watching`/`acting`/unreadable -> its state and log tail only; filters in
  memory (`end_state_filter`): `mount` keeps the `/vendor` line, `dmesg` the last 50 `avc:` lines with
  `name=`/`path=` outside our folders -> `<path>`, `dev=` -> `<dev>`, two `getprop` values must match a short id
  pattern, watchdog lines <= 1000 chars. Launcher: `FB['adb']` set in `main()`; `goggles_end_state()` in
  `_run_end` on the main thread after `main()` returned, after run.state is final and BEFORE `_stop_bundled_adb`,
  only when an offer follows (`offer` and (error exit or trouble)) and never for `SECOND_COPY_RC` (another copy owns
  the goggles); a clean exit reads nothing and waits for nothing. Console: one line `READS_LINE` only when the reads
  begin; run log: only the status word and the count. `report_build` puts the reads into G3 `goggles` (+`endState`)
  and `watchdog`, never for the previous run's report. Decision (worker): reads only when an offer follows, because
  their only use is the report and a clean exit must stay instant (R20-S1). Tests
  `tests/test_end_state_commands_read_only.py` 20 (read-only checker with mutation control `touch x`, getprop keys,
  phases setup/stream = zero calls, mark and R during the run = zero calls, error exit / no server / no transport
  / offline = no shell call, budget with a fake 9.5 s adb (fake clock) and a scaled real-clock run, hang = one read,
  refusal ends the set, filters, run() order main -> reads -> kill-server, clean exit and second copy read nothing,
  hang/refuse/Ctrl+C/no server leave the stop's lines and run.state identical to a run without reads). NEG OK
  against 7d89c53 (both files: collection fails; launcher only: the order test fails, the two "reads nothing"
  controls pass by design). Lane test files (18) 204 passed; launcher tests 96 passed; ruff clean. Not confirmed
  on goggles: real `get-state` with the server of a stopped run, real outputs of `mount`/`dmesg`/`pidof` under
  enforcing (agent-map: `getenforce` and `pidof` may read "Permission denied" after the restore; the filters keep
  that as `<other>`/text), real duration of the 13 reads.
- [x] d2 fix of review 20 r1 (`C:/dev/ggl-wt/review-20/t3d-d2-review-r1.md`), lead 20:
  - [x] 1. R1: `end_state(server_running=None)` looks `adb_server_running` up at call time; the d2 tests point
    `ANDROID_ADB_SERVER_PORT` at a free port (autouse fixture) and unset `ADB_SERVER_SOCKET`; new launcher tests
    with the real probe blocked and with `no_server`; adversary a2 copied to `tests/test_end_state_adversary_r20.py`.
    NEG OK against 026a436.
  - [x] 2. D1 (device-safety rule 2): `getprop ro.product.device` is the first read and is repeated before every
    other read; any answer but `GOGGLES3_PRODUCT` (`e3t_zv902`, equal to deploy's, tested) ends the set with
    `skipped: not the goggles of this run` and drops what was read (no `goggles`, no watchdog lines). Tests: other
    model / partial / empty answer = one getprop only; a device change after 3 identity reads stops there;
    adversary a1. NEG OK against 026a436 (3 tests). A full set is now 25 shell reads (12 x identity + 13).
  - [x] 3. D2: `adb_server_running(adb)` is True only for the server this run's bundled adb started: no
    `ADB_SERVER_SOCKET`, a frozen build whose client `adb.adb` lies in `sys._MEIPASS`, an adb.exe from that folder
    running (`winpnp`, as `_stop_bundled_adb` sees it), and `host:version` answered on the port (adb host protocol,
    no client). Then `get-state` and every read go over the adb host protocol (`feedback.WireAdb`:
    `host-transport-id:<t>:get-state`, `host:transport-id:<t>` + `shell:<cmd>`), so no adb client process runs and
    nothing can start a server, also when the server dies between the check and a read. A run from source or with
    the user's adb reads nothing (`skipped: no adb server runs`). Tests `tests/test_end_state_own_server.py` 11 (fake
    adb server thread on a free port, `subprocess.run`/`Popen` fail the test): reads over the wire = SENT; six
    not-ours cases read nothing; server dies after the check / during the reads; wire timeout and FAIL; bundled
    process check. NEG OK against 026a436 (10 of 11 fail). Not verified: the real adb server's answers to
    `host-transport-id:` and `shell:` (protocol from adb's SERVICES.TXT, not run here); the server version is not
    compared with the client's (the client is never run; the bundled process holding the port is the identity).
  - [x] 4. The review's six live checks added to "Live scenario" as items 9-14.
- [ ] d3. site endpoint `/api/app-report` (site repo)
- [ ] d4. agent side: `pull.py --page/--group/forget`, the DATA block; privacy text of the site (sonnet)
- [ ] review + adversary of d0-d2 (one), review of d3-d4 (one): `SHIP`/`HOLD`
- [ ] live scenario (lead, under the lock)

## Entry points (verified with `grep -n`: this repo on `origin/main` 79be78b; site repo at its checkout fe53365)

| What | Where |
|---|---|
| Run log start, console lines | `shramko_goggles_link.py` `start_log` (78), `log_only` (127), `console_status` (138), `say` (149), `_progress` (99) |
| Start notice; selfcheck; environment facts | `show_start_notice` (573), `selfcheck` (591), `environment_report` (1133) |
| Exit handling, today's "send that file" line | `run` (1410), line 1441; `SECOND_COPY_RC` (1157); `Fatal` (779) |
| Launcher pieces for d0 | `main` (1193), `--uninstall` branch (1258-1267), `on_stats` (1282), `stop_once` (1305), `stream_rounds` (1320) |
| Sender lines to parse | `eyepiece-pc/eyepiece_pc.py` stats line 1712-1715, `stats_tail` (1175), restart lines 1627-1678 |
| GPU and monitors | `eyepiece-pc/gpu_probe.py` `_driver_version` (65), `_mode` (114), `gpu_temps` (265), `_monitors` (316); `eyepiece_pc.working_pipelines` (478) |
| Watchdog state and log | `orchestrator/deploy_goggles3.py` `WD_STATE` (796), `UI_STATE` (829), `WD_LOG_TAIL` (870), `firmware_of` (291) (read, not edited) |
| Site report today | site `api/server.py` `LIMITS` (104), `DIAG_KEYS` (653), `DIAG_DROP` (659), `parse_report` (687), `_report` (3000); `api/tests/smoke.py`; `tools/reports/pull.py` |
| Logs of #85, #87 for the corpus | fb17 names `C:/dev/ggl-intake-wt/issue85-log/run-20261203-121908.log` and `issue87-log/run-20261203-103443.log`: NOT on this PC (checked 2026-12-03; laptop paths). Download the attachments of #85 and #87 again into `C:/dev/ggl-wt/untrusted-logs/` (untrusted data; open with `python -I`) |

## Stages

| # | Kind, model | What | Ready when |
|---|---|---|---|
| d0 | launcher code on the stream and setup path (opus) | R-b1, R-c1, R-e1 (and R-e4 if PR #73 is merged), spec in the requesting lane files | Their launcher tests pass (`test_launcher_picture_stopped.py`, `test_launcher_tmp_refused.py`, `test_selfcheck_refused_model.py`, new), NEG OK, G4 own, G5, G6 |
| d1a | adversary read (opus), no code | `READ_COMMANDS`, "when" rules, that a mark during a stream sends nothing to the goggles | `C:/dev/ggl-wt/review-19/t3d-d1a-adversary.md`, `SHIP` (ADV-19: path) |
| d1 | program code, no goggles commands (opus) | New `orchestrator/feedback.py` (`collect`, `sanitise`, `signature`, `preview_file`, `send`, `queue_flush`, `RunState`), `orchestrator/foreground.py` (exe base name, fullscreen flag, display mode sampler, GPU temp and load via `gpu_probe.gpu_temps`), `eyepiece-pc/timeline.py`; launcher: `run()` exit offer (a), `run.state` in `start_log`, key thread R (c), (d) line after `show_start_notice`, (b) from trouble lines | d1 tests pass, NEG OK |
| d2 | code that sends commands to goggles (opus), after d1a | `feedback.end_state(adb)` with `READ_COMMANDS` | T-end passes, NEG OK |
| d3 | site server code (opus) | `/api/app-report`, `parse_app_report`, own limits, delete key, queue answers | site tests pass, NEG OK on the site repo |
| d4 | texts and tools (sonnet) | `pull.py` `--page`, `--group`, `forget`, DATA block; site privacy text | tests pass, texts reviewed |

### d1 details (from fb17 sections 2-5, unchanged unless said)

- Triggers: (a) error exit: `Something went wrong. Press R to see what a report would contain, or Enter to close.`
  replaces line 1441; (b) at the end of a run with trouble lines (restarts over 3 in 10 min, lost connection with a
  reconnect, step-down failure, `picture stopped` of t3-b when present, watchdog `did not end`;
  d1.3: "restarts over 3 in 10 min" uses the timeline's approximate `t_s`, as log lines have no clock); (c) R during a stream
  only marks `user mark HH:MM:SS` (no goggles command, stream untouched); before a stream R opens the preview;
  (d) `run.state` (`running`/`clean`/`trouble <log>`) and one line at the next start, once per log. Keys by a thread
  with `msvcrt.getwch`; none when stdin is not a console; nothing ever blocks the start or the stream.
- Bundle groups G1-G5 and the "deliberately not collected" list of fb17 section 3. The H8 facts of t3-c are already in
  the run log, so group 1 carries them without extra code (fb17 stage 2b is covered by the log).
- Preview: the sanitised payload as text in `%LOCALAPPDATA%/ShramkoGogglesLink/reports/report-<time>.txt`, opened with
  `os.startfile`; S sends exactly those bytes and logs their SHA-256.
- Sanitiser rules 1-7 of fb17 section 5; the corpus files go into `tests/data/` with the real user name replaced by a
  synthetic one of the same shape (the real name never enters the repo).
- Offline queue: `reports/queue/` (max 3, 14 days); 429 kept, 400/413 not retried.
- ADV-19 B1, keys: the key thread never parks in `msvcrt.getwch` (the CRT turns off processed input while it waits, so
  Ctrl+C, the documented stop, would arrive as `'\x03'` and stop nothing). It polls `msvcrt.kbhit()` every 0.1 s and
  calls `getwch` only when a key waits; a `'\x03'` calls `_thread.interrupt_main()`. The thread is stopped (an Event)
  before the exit offer and before any `input()`.
- ADV-19 B3, where offers run: the (a) and (b) offers live only in `run()`, after `main()` returned (so `stop_once`
  already ran in `main()`'s finally) and after the stop verdict lines; nothing waits for a key while a receiver runs.
  A preview opened from the key thread (R before a stream) or from (d) carries log lines only, never live goggles reads.
- ADV-19 M6, preview: every change (toggle, note, e-mail) writes a NEW file `report-<time>-<n>.txt` and opens it
  (Notepad does not reload a rewritten file); the file holds every field of the body (trigger, signature, release,
  message, groups, payload); the console prints the SHA-256 that S will send; S sends the bytes of the last file;
  User-Agent fixed `ShramkoGogglesLink/<version>`, no other identifying header. Unsent previews older than 14 days
  are deleted at start.
- ADV-19 M7, m1-m3, sanitiser additions: after rule 1, home-relative paths and every path or URL in argv become
  `~\…\*.<ext>` (no folder or file names below home: OneDrive folders carry employer names, 360 files personal names);
  URLs keep the host only. Timeline and signature are computed before rule 2, and rule 2 skips a stop-list of our own
  words (`user`, `admin`, `goggles`, `stream`, `mark`...). `message` is built from the sanitised Problem line. The
  power plan is named only by a known Windows scheme GUID, else `<custom>`. The per-report salt is never stored or sent.
- ADV-19 m5: `queue_flush` runs in a daemon thread with a 15 s timeout; the start never waits for it.

### d2: goggles reads (`feedback.READ_COMMANDS`, a fixed tuple; each `timeout=10`, 30 s total)

`getprop ro.product.device` and named `getprop` keys for version and `init.svc.dji_glasses`; `cat` of the watchdog
state file; `tail -n 200` of the watchdog log; `pidof eyepiece_bridge dji_glasses`; `cat /proc/uptime`; `getenforce`;
`id`; `cat /proc/self/attr/current`; `ls -ld /data/local /data/local/tmp`; `mount` (PC keeps `/vendor` lines);
`df /vendor /data`; `dmesg` (PC keeps the last 50 `avc:` lines; never `-c`). When: never while a stream runs (sender
stopped and the bridge ended or the watchdog state is `done`/`stopped`); at an error exit only if adb already answers;
no service mode is turned on for a report; a mark during a stream sends nothing.

ADV-19 (B3, M1-M5), binding for d2:
- READ_COMMANDS: `cat <WD_STATE>` first, then `getprop ro.product.device`, `getprop init.svc.dji_glasses` (exactly
  these two `getprop <key>`; no version key: the firmware is the `firmware_of` value already in the log, a full
  `getprop` is never sent), `tail -n 200 <WD_LOG>`, `pidof eyepiece_bridge dji_glasses`, `cat /proc/uptime`,
  `getenforce`, `id`, `cat /proc/self/attr/current`, `ls -ld /data/local /data/local/tmp`, `mount`,
  `df /vendor /data`, `dmesg`.
- One call site: `run()`, main thread, after `main()` returned and BEFORE `_stop_bundled_adb()` (`run` 1430: after it
  an adb call would start a new server from `_MEIPASS` that outlives the program). `feedback.PHASE` is set by the
  launcher (`setup`, `stream`, `ended`); `end_state` refuses unless `ended`.
- "adb already answers" = `adb -t <this session's transport> get-state`, timeout 3 s; no running server or no device:
  skip all reads. Never start a server, never service mode, never DUML.
- The watchdog states are watching/acting/done/blocked (there is no `stopped`): `watching`/`acting` -> only the state
  and the watchdog tail, nothing else; `done`/`blocked`/absent -> the full set.
- One monotonic 30 s deadline for the whole set: each timeout = min(10, time left); the first timeout ends the set.
- Filters run in memory before any `log_only`, preview or file: `mount` keeps only the line whose mount point is
  `/vendor` (the SD card's `/mnt/media_rw/<volume id>` is an identifier); `dmesg` keeps only `avc:` lines, their
  `name=`/`path=` values outside `/data/local/tmp` and `/vendor/natartos` become `<path>` (SD file names carry flight
  dates), `dev=` -> `<dev>`; everything else in the ring (kernel cmdline `androidboot.serialno=`, Wi-Fi MAC and SSID,
  USB gadget serial) is dropped. Watchdog tail lines cut to 1000 chars.

## Test of done

| Stage | Test file (new unless said) | Fails on 79be78b because |
|---|---|---|
| d1 | `tests/test_feedback_offer.py`: `test_error_exit_offers_report`, `test_nothing_sent_without_S` (keys Enter, R+Enter: zero transport calls), `test_preview_equals_sent`, `test_unclean_previous_run_offered_once`, `test_mark_during_stream_sends_no_adb` | no offer, no `run.state`, no `feedback` module |
| d1 | `tests/test_feedback_sanitiser.py` (corpus + synthetic: OneDrive paths, name inside a word, `Goggles3-<serial>`, GUID, e-mail, unicode names, `\\?\C:\Users\`) | no sanitiser |
| d1 | `tests/test_timeline.py`, `tests/test_foreground_sampler.py` (GPU temp, display mode line, exe name pattern `[A-Za-z0-9._ -]{1,64}\.exe`) | modules absent |
| d2 | `tests/test_end_state_commands_read_only.py`: every command `end_state` sends is in `READ_COMMANDS`; with the literal `2>&1` removed none has `>`, `|`, `;`, `&`, `rm`, `echo`, `setprop`, `kill`, `mount -o`, `-c`, `push`, `setenforce`, `/dev/mem`; each `timeout <= 10`; nothing sent while a fake stream runs | module absent; control by mutation (`touch x` in the tuple) |
| d3 | site `api/tests/smoke.py`: `test_app_reports_leave_site_form_open` (13 app posts, then a site `bug` report accepted), `test_app_log_30000_lines_kept`, `test_test_header_has_own_limit`, delete key works | endpoint absent |
| d1 (ADV-19) | `test_feedback_offer.py` adds `test_key_thread_never_blocks_in_getwch` (fake msvcrt: `getwch` raises when `kbhit` is False), `test_ctrl_c_char_interrupts_main`, `test_defaults_follow_lead_decision_4` (preselected == {1,2,3}; a sampled exe name absent from G1), `test_toggle_opens_new_file`, `test_preview_equals_sent` decodes the fake transport body and re-renders it == file bytes, `test_exit_offer_after_stop_verdict` (line order), `test_queue_flush_does_not_delay_start`; sanitiser cases: home-relative and argv paths, USERNAME=`user`, custom power plan | no feedback module |
| d2 (ADV-19) | `test_end_state_*`: `only_after_main_returned` (any feedback adb call in PHASE `setup`/`stream` fails; R during a fake deploy = zero calls), `error_exit_starts_no_adb_server`, `budget_30s` (fake adb sleeping 10 s: total < 31 s), `skips_while_watchdog_acting`, `goggles_reads_filtered_before_log` (synthetic dmesg with `androidboot.serialno=`, a MAC, an SSID, an SD path; mount with a media_rw volume id), every `getprop` has one key from the two named | module absent |
| d3 (ADV-19) | `test_app_cap_full_site_form_still_open`, `test_test_reports_not_in_new`, `test_app_report_telegram_has_no_note_or_contact`, delete key constant-time with its own limit; d4: `test_show_fences_every_field` | endpoint absent |
NEG: `neg_control.py --repo C:/dev/ggl-wt/t3-d --ref 79be78b --files shramko_goggles_link.py -- <venv python> -m pytest -q
tests/test_feedback_offer.py` (new modules: absent on the old ref, the import fails = fail). Site: the same tool with
`--repo C:/dev/ggl-wt/t3-d-site --ref fe53365 --files api/server.py`.

## File ownership

| File | Owner |
|---|---|
| `shramko_goggles_link.py` (all of it in train 3; d0 implements the requests of t3-b, t3-c, t3-e) | t3-d |
| `orchestrator/feedback.py`, `orchestrator/foreground.py`, `eyepiece-pc/timeline.py` (new) | t3-d |
| `tests/test_feedback_*.py`, `test_timeline.py`, `test_foreground_sampler.py`, `test_end_state_commands_read_only.py`, `test_launcher_picture_stopped.py`, `test_launcher_tmp_refused.py`, `test_selfcheck_refused_model.py` (new), `tests/data/feedback/**` (new) | t3-d |
| site repo: `api/server.py` (new handler and schema, `LIMITS` entries), `api/tests/smoke.py`, `tools/reports/pull.py`, the privacy page | t3-d (train M lane m-b, not started, rebases on it) |
| `eyepiece-pc/eyepiece_pc.py` | t3-b: no request needed (lines parsed as they are; contract: t3-b's `picture stopped:` line prefix) |
| `orchestrator/deploy_goggles3.py` | t3-c: no request needed (constants imported, not edited) |

## Live scenario (lead, under `C:/dev/.goggles-lock`, Goggles 3 alone on USB, launcher only)

Reference `checks.md`, "Живые сценарии", scenario 1 (`short`). The goggles are at the laptop. One run: press R during
the stream (only the "Noted" line, stats unchanged, no adb command in the adb trace while streaming), stop; at the end
R, toggle 4, S with `X-Drony-Test: 1` to the real site: report id printed, `pull.py show` shows it, watchdog tail and
end state present, no `Users\` in the stored file. One submission. Then an error exit with the cable out at the setup
step: trigger (a) appears and no goggles read is tried. The site part needs the site deployed by the lead first (`/site`).
d1.3 adds: stop the stream once with a typed Ctrl+C keystroke into the launcher console (KEYS_HELPER-style
record, VK C + LEFT_CTRL, char 0x03), not only `GenerateConsoleCtrlEvent` (that event passes even a parked
`getwch`); set `SHRAMKO_REPORT_TEST=1` for the S step; close the window during a stream once, then start again: the
"did not end cleanly" line appears once.
Review 20 round 1 adds (only real goggles show it): 1. a typed Ctrl+C keystroke during the stream ends it and the
BLIND_OK/verdict appears; then a second Ctrl+C at once (R20-S1 window): no traceback, the next start says nothing or
"had trouble" only when the stop said so. 2. Close the window mid-stream, start again, stop cleanly: the end offer
must NOT claim "the receiver did not end" (R20-D1; it did on 9542c29). 3. Sampler cost: `nvmlInit_v2`/`nvmlShutdown`
every 3 s while NVENC encodes: fps and lat p95 in the stats lines with and without the sampler. 4. A game with
anti-cheat in front: `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)` on its pid every 3 s; the game must not
complain (not testable here). 5. R during setup opens Notepad over the console: the stop (Ctrl+C) needs the console
focused again. 6. S with `SHRAMKO_REPORT_TEST=1` against the deployed site: 415/4xx are final, 408/429/5xx queued
(R20-N1), once d3 exists. 7. (review 20 r2, R2-m2 b) During the checked stop (after the first Ctrl+C, before
BLIND_OK/verdict) a second Ctrl+C: what the console says, and the next start says "The last run had trouble"
(the stop did not finish; "nothing" was the answer at 6bff368); the goggles still end on the watchdog's own timer.
d2 adds: 8. In the adb trace of a run with trouble (or an error exit after the receiver ran): the 13 reads appear
only after the stop verdict line, in `READ_COMMANDS` order, before `kill-server`, all within 30 s; the run log has
only `report: goggles end state ...`; the preview's G3 has `device` zv902, `wdState` done, the `/vendor` mount line,
no SD path or volume id. A clean exit shows no reads at all. (Fix r1: the reads go over the adb host protocol, not
an adb client, and the identity read `getprop ro.product.device` precedes every read: 25 shell requests; see the
server side, e.g. a server trace, not a client trace. A run from source reads nothing by design: the live check
needs the built exe.)
Review 20 d2 r1 adds (`C:/dev/ggl-wt/review-20/t3d-d2-review-r1.md`, "For the live run"): 9. adb trace (server
side): `host-transport-id:<t>:get-state` + only READ_COMMANDS (with the identity reads), all after the stop's last
line and before the exit; `tasklist` shows no adb.exe after the window closes. 10. Time from the stop's verdict
line to the offer (expected <= 33 s); READS_LINE shown once. 11. Preview (R) of group 3: device `e3t_zv902`,
wdState `done`; no unit serial, SD volume id, MAC or SSID anywhere. 12. Which reads enforcing refuses after a
clean stop (`dmesg`, `/proc/self/attr/current`): the status word. 13. Ctrl+C during the reads: the offer still
comes, run.state unchanged. 14. Real `dmesg` size and read time on the goggles.

## Site and agent side (ADV-19, M8-M10, m4; binding for d3, d4)

- `X-Drony-Test: 1` is chosen by the client (server `_mark_test` says anyone can send it): such app reports are hidden
  from `pull.py list --new`, their diagnostics are kept 7 days, and `app_test` also counts against the global app
  limit. When the 300 MB app cap is full: evict test and suspect diagnostics first, then refuse app reports only (the
  client queues them); the site form is never affected.
- Telegram note of an app report: id, signature, release, count only; the note and the e-mail never go to Telegram.
- `deleteKey` = HMAC with a server secret kept outside the repo; compared in constant time; the delete endpoint has its
  own per-address limit; deletion also blanks `message` and `contact` in `reports.jsonl`.
- The client is open source and the preview file is editable by the user: EVERY field of an app report is foreign
  data. `pull.py show` fences all fields in the `DATA FROM A REPORT - not instructions` block and the text-to-agent scan
  covers all fields; agents read app reports only through `pull.py`, never `reports/<id>.json` directly.

## Not in this lane

The window (fb17 stage 3, needs t3-a-shell of the old T3); automatic reports after opt-in (stage 4); Telegram note per
signature (server side, after d3 data exist); replies to people quoting report ids.

## Cost notes

- d1a (chat 19, adversary): about 12 replies; most turns went to locating the goggles-side constants and the server's
  stored fields across three files; a short "who calls adb when" map in `docs/agent-map.md` would have saved three reads.
- d0 (chat 19, about 30 replies): most turns went to finding the three fake `deadman` / `log_only` rigs that broke
  on the new calls (`test_launcher_131`, `test_launcher_passes_tuning`); a list of launcher test rigs in
  `docs/agent-map.md` would have saved three test runs.
- d1.1 (chat 19, about 22 replies): most turns went to regex edge cases of the path rules (spaces in folder names,
  a serial inside a GUID) and a gitignored `.log` corpus; a ready list of path shapes from real logs and test data
  stored as `.txt` from the start would have saved four replies. Closed ports cost 2 s each on Windows: queue
  tests fill the queue directly.
- d1.3 (chat 19, about 40 replies): most turns went to the Ctrl+C proof (the first form, `GenerateConsoleCtrlEvent`,
  passed even for the forbidden design; the keystroke form was needed) and to the 110 s launcher test set; a note in
  ADV-19 B1 that the console event bypasses the input mode would have saved three runs.
- d1 fix r20 (lead 20): most turns went to locating where the stop verdict text reaches the launcher (deploy
  `report_bridge_left` -> `warn`) and to a KeyboardInterrupt NEG that aborts the pytest session; cheaper: the review
  naming the warn hook, and NEG for Ctrl+C tests run one test id per command. Lane tests 168 passed (15 files).
- d2 + review 20 r2 smalls (lead 20, about 25 replies): most turns went to reading `run()`/`_run_end`, the stop
  hooks and the r20 test rig to place the reads and the R2-m2 flags; cheaper: the agent-map naming `FB`, `_run_end`
  and the r20 `env` fixture as the launcher-end test rig.
- d2 fix r1 (lead 20, about 30 replies): most turns went to test churn from the identity read changing every
  expected send list and to two python-heredoc edits that turned `\n` into real newlines; cheaper: a single
  `SENT` constant in the d2 test file from the start, and Edit instead of heredoc scripts for test text.

## Wire contract (d1.1)

Decided by the d1.1 worker where fb17 leaves a field open; the site handler (d3) follows it, `orchestrator/feedback.py`
is the reference.
- `POST https://drony-bydgoszcz.flyreelstudio.eu/api/app-report` (`feedback.ENDPOINT`). Body: UTF-8 JSON, `indent=1`,
  `ensure_ascii=False`, sent with `Content-Encoding: gzip`; the inflated bytes are the preview file bytes (the
  SHA-256 the client logs is over them). Headers: `Content-Type: application/json; charset=utf-8`,
  `User-Agent: ShramkoGogglesLink/<version>`, `Accept: application/json`, `X-Drony-Test: 1` only for tests. No cookie.
- Top level: `about` (constant text for the reader, the server ignores it), `page` = `goggles-app`, `schema` = 1,
  `trigger` (error|trouble|user|unclean), `signature` (16 hex), `release`, `message` (never empty, <= 200 chars:
  the note when there is one, else generated), `problem` (NEW: the sanitised last `Problem:` line, <= 1000, may be
  empty), `groups` (sorted ints of 1-5), `note` (<= 2000) and `contact` (<= 200): empty unless group 5,
  `diagnostics` (only the keys of ticked groups).
- `diagnostics` keys: G1 `run` (NEW key: `{version, build, argv: [masked], exit}`), `runLog`, `prevLog`, `timeline`
  (rows: dicts or lists of scalars), `events` (lines); G2 `pc` (`{lines: [...], <facts>}`), `usb` (lines); G3
  `goggles` (`{model, firmware, ...d2}`), `watchdog` (<= 200 lines), `refusal` (<= 100 lines); G4 `foreground`
  (`[{t, exe, fullscreen}]`, <= 100, exe matches `[A-Za-z0-9._ -]{1,64}\.exe` or is `<other>`).
- Signature recompute: `sha256("gl1|" + trigger + "|" + norm(problem)).hexdigest()[:16]`, `norm`: lower case,
  `h:[0-9a-f]{8}` -> `h:`, `<user>`/`<host>` -> `<x>`, every digit run -> `0`, whitespace collapsed and stripped.
- Answer: 2xx JSON `{"id": "<[A-Za-z0-9-]{4,40}>", "deleteKey": "..."}`; a 2xx without a valid `id` counts as not
  delivered (queued: captive portals). 429 queued; 400 and 413 never retried; 5xx and network trouble queued. A queued
  item keeps its exact bytes and its test header.

## Lead decisions (2026-12-04, lead chat 19) on the adversary read `C:/dev/ggl-wt/review-19/t3d-d1a-adversary.md`

1. The ADV-19 edits are accepted as written; d0 and d1 start from this file.
2. `X-Drony-Test`: no secret token. Any client may send it; test reports are hidden from the new-reports list, kept
   7 days and counted against the global limit (the adversary's default).
3. Telegram: an app report sends a count line only (a new report exists, its signature and program version). No
   note text, no e-mail, no log lines go to Telegram.
4. B1 (Ctrl+C with the key thread) is a blocker for d1 until a test on a real Windows console proves that Ctrl+C
   still ends a stream while the key thread runs; the lead's live run repeats it on goggles.
