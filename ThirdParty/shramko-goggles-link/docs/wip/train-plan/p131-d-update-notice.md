# P131-D update-notice: "a newer version exists" line (1.3.1)

Branch `p131-d-update-notice` from the 1.3.1 base on `main`. Read `p131-00-common.md` first (contracts 1-6,
file ownership, rule on never starting the launcher to check arguments), `00-common.md` (device-safety rules) and
the design `upd-00-design.md` (endpoint, schema, client rules 1-11, texts, threats). Code read: `train-1` `9f03be4`.

## Goal

- An installed 1.3.1 learns from a static file on GitHub (Pages, fallback jsDelivr) that a newer version exists
  and says so in one calm block at the next start, with what was fixed and the fixed download page.
- Once a day at most, in a background thread, ETag, short timeouts; the start never waits; failures are silent.
- Safety releases are said plainly; "what was fixed" once after an update; an optional help line.
- `--no-update-check` and `SHRAMKO_NO_UPDATE_CHECK=1` switch it off completely (no thread, no socket).

## Non-goals

- Downloading or running anything; one-click update (stage 3, after RI); the graphical window (stage 2).
- The launcher file, `notices.py`, the guard (lane a). The Mac launcher (train M). 1.2.0 and 1.3.0 get nothing.
- The installer's hosting (`upd-00-design.md` U4). The feed contents of real releases (lead).

## Entry points (9f03be4)

| What | Where |
|---|---|
| Start order, where the hook goes | `shramko_goggles_link.py` `main()`: after `show_start_notice()` (and after lane a's guard), before `deploy.Adb(deploy.find_adb())`; only when no mode flag (`--uninstall`, `--scan-report` return later in `main()`, `--selfcheck`/`--restore-usb` earlier) |
| Fixed download page | `shramko_goggles_link.py` constant `PAGE` (`https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/`), passed into the hook |
| Console and log writers | `shramko_goggles_link.py` `say()`, `log_only()`; `start_log()` uses `%LOCALAPPDATA%\ShramkoGogglesLink\logs` (state file goes one level up) |
| Flags accepted, usage | `shramko_goggles_link.py` `check_argv()`, `usage()` (lane a adds `--no-update-check`) |
| Start notice text (terms, hashed in the log) | `orchestrator/notices.py` `START`, shown by `show_start_notice()` |
| Goggles model name | `shramko_goggles_link.py` `reach_service_mode()` (Goggles 3 confirmed) and the refusal `not_goggles3_text(bus_name, code)` for other DJI devices; `selfcheck()` shows the naming `device_profiles.lookup(code).name` |
| Frozen build imports | `packaging/ShramkoGogglesLink-Setup.spec` `hiddenimports` (pathex has `orchestrator/`) |
| Test setup and style | `tests/conftest.py` (flat imports from `orchestrator/`), `tests/test_start_notice.py` (runs `main()` with fakes, banned-phrase scan) |

## Owned files

- `orchestrator/update_notice.py` (new): `at_start(version, argv, page, say, log) -> None` (never raises),
  `remember_device(model) -> None`, `check_once(urls, state_path, log) -> str` (thread body, testable alone),
  `parse_feed(raw: bytes, state) -> dict | None`, `decide(feed, state, version, os_name) -> list[str]`, texts
  `UPDATE_AVAILABLE`, `UPDATE_SAFETY`, `UPDATED_TO`, `HELP_WANTED`, constants `FEED_URLS`, `USER_AGENT`.
- `tests/test_update_notice.py`, `tests/update_feed_fixtures/*.json` (new), `tests/update_stub_server.py` (new).
- `tools/update_feed_check.py` + `tests/test_update_feed_check.py` (new): validates a `latest.json` before the
  lead commits it (schema, size < 2 KB, `serial` > the published one, text filters of client rule 6).
- One word `'update_notice'` in `hiddenimports` of `packaging/ShramkoGogglesLink-Setup.spec`.
- `docs/wip/train-plan/p131-d-update-notice.md` (`## Status`, `## Cost notes`).

## Needs from lane a (contract 6 in `p131-00-common.md`)

1. In `main()`, plain stream start only, right after `show_start_notice()`: `import update_notice` and
   `update_notice.at_start(__version__, argv, PAGE, say, log_only)` inside `try/except Exception` -> `log_only`.
2. Where the model is known (Goggles 3 after `reach_service_mode`, other DJI model at the refusal):
   `update_notice.remember_device(name)`. Optional: without it, help lines with a model filter never show.
3. `check_argv` accepts `--no-update-check` (not a stream prefix); `usage()` line
   `  --no-update-check         do not look for a newer version on GitHub`.
4. The disclosure sentence appended to `notices.START` (contract 4 text in `upd-00-design.md`).
Until lane a is merged, lane d's tests call `at_start` directly; the launcher test is lane a's.
Items 1-3 are already on the base (contracts commit on `train-131`, `docs/wip/p131-prep.md`): the launcher calls
`at_start` / `remember_device` through `_update_notice()` (no-op while the module is absent); item 4 is lane a's.

## Device-safety analysis

The module cannot reach the goggles: no import of `deploy_goggles3`, `goggles_usb`, `winpnp`, `deadman`; a test
asserts that by scanning the module's imports. Harm paths left: a hang at start (excluded: the start reads only
a local file under 16 KB; the network is in a daemon thread that never joins), console noise during a stream
(excluded: the thread never calls `say`), a crash at start (excluded: `at_start` catches everything; lane a wraps
it again). Exit is never delayed: daemon thread, the process ends without waiting for it.

## Stages

1. **Feed parsing and decision** (think). `parse_feed`, `decide`, version compare, state file read/write
   (atomic replace, corrupt file = fresh state), texts.
   Ready: fixtures `normal.json`, `safety.json`, `old.json` (serial lower), `downgrade.json` (`latest` lower),
   `ansi.json` (escape in a line), `link.json` (`://` in a line), `bad-help-url.json`, `big.json` (5 KB),
   `schema2.json`, `garbage.bin`: only `normal`/`safety` produce lines; rollout: bucket 9 with 10 % shows, bucket
   10 does not; once per day per version (fake clock), safety every start; `UPDATED_TO` once; help once per
   (id, version), model filter with unknown model hides it; future time stamp = due.
2. **Background check** (by spec). `check_once` with `urllib.request`, fixed UA, ETag, 5 s timeouts, 4096-byte
   cap, fallback order, 24 h / 6 h rule, 0-30 s jitter (injectable for tests).
   Ready: `tests/update_stub_server.py` (`http.server` on 127.0.0.1, port 0, in a thread) serves 200 + ETag,
   304 on match, 500, 429, a 10 s stall, a 5 KB body; tests point `FEED_URLS` at it: 304 keeps the cache and
   updates the stamp; 500/429/stall on primary uses the fallback; both failing = cache unchanged, one log line;
   the stub records each request: no query string, no cookie, UA exactly `USER_AGENT`, nothing else
   identifying (header list compared to an allow-list).
3. **Start hook** (by spec). `at_start`: off switch, show from cache, start thread.
   Ready: with the stub stalled 10 s, `at_start` returns in < 100 ms (measured); with `--no-update-check` or the
   env set no thread is started and no socket opened (`socket.socket` monkeypatched to raise); a fake `say`
   receives nothing from the thread; the import scan of the safety section.
4. **Feed checker tool** (by spec). `tools/update_feed_check.py <file> [--published <url>]`.
   Ready: accepts `normal.json`, refuses each bad fixture with one line naming the field.

## Negative controls

New module: every test fails on the base at import, which counts. In addition, each once (write, run, discard,
note the result in Status): (a) remove the `://` filter -> `link.json` test fails; (b) make `at_start` call
`check_once` inline -> the < 100 ms test fails; (c) drop the `serial` rule -> `old.json` test fails. Command for
the base run: `python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo <worktree>
--ref <base commit> --files orchestrator/update_notice.py -- python -X utf8 -m pytest -q tests/test_update_notice.py`.

## Live part (G8 item N1, lead, no owner needed)

The one live check adds: the built exe, PC network adapter disabled (lead presses the admin prompt itself), plain
start with the goggles connected: READY time within 2 s of S5's time; the run log has `update check:` lines
(failed, silent) and no console line about it; then network on, fresh start: log shows `update check: 200` or
`304` from Pages, no console line (feed says `latest` = 1.3.1). Before release the lead publishes the 1.3.1 feed
(`serial` 1, `latest` "1.3.1", rollout 100) so 1.3.1 copies start with a valid baseline.

## What the adversary reviewer should attack

- Any path where the start waits on the network or a lock held by the thread; any `say` from the thread.
- Terminal injection through feed text (ANSI, CR, Unicode bidi controls); size caps; JSON bombs (deep nesting).
- A tampered feed sending people anywhere: the only link shown besides `PAGE` is the help `url` under two fixed
  prefixes; check prefix matching cannot be fooled (`https://github.com/AndriiShramko.evil.com/...`: require
  the trailing slash).
- Privacy: headers sent, proxies (`urllib` honours system proxy: fine), the state file contents.
- R40 tone of all four texts; banned-phrase scan of `tests/test_start_notice.py` applied to them.

## Status

- Feed live (Pages 200/304, jsDelivr 200/304, no redirect); facts and the serial-2 note: `docs/wip/train-plan/p131-d-feed.md`.
- [x] 1. feed parsing and decision + tests, NEG. `orchestrator/update_notice.py` (parse_feed, validate_feed,
  decide, version_tuple/is_newer, load_state/save_state (temp + os.replace; missing/corrupt/>16 KB = fresh;
  cached feed re-validated on load), store_feed, check_due, os_label, 4 texts, FEED_URLS, USER_AGENT);
  10 fixtures; `tests/test_update_notice.py` 68 passed. NEG base (module absent at `train-131`): NEG OK.
  NEG (a) `://` filter removed -> `test_link_line_refused` fails: NEG OK. NEG (c) serial rule dropped ->
  `test_old_serial_is_a_rollback` fails: NEG OK. Notes for stages 2-3: `decide(feed, state, version, os_name,
  page=, now=)` takes the page and a fake clock as keywords and records what it returns in `state` (caller saves);
  rollout applies to safety notices too (lead sets 100 for safety); `at_start`/`remember_device`/`check_once`
  not written yet (launcher's hook logs one `update check: start hook failed` line until stage 3);
  `'update_notice'` not yet in the spec's hiddenimports (stage 3).
- [x] 2. background check + stub server tests, NEG. `check_once(urls, state_path, log, now=, sleep=, jitter=,
  timeout=5, opener=)`: urllib opener without cookies and without redirects (3xx = failure), UA
  `USER_AGENT` only, `If-None-Match` per URL, read capped at 4097 bytes, fallback only on network error/timeout,
  5xx, 429 or invalid body (404 stops); same serial again = `unchanged` (stamp only); rollback serial = invalid;
  state re-read just before the write; exactly one `update check:` log line per call; returns
  `not-due`/`ok`/`not-modified`/`unchanged`/`failed`/`error`, never raises. `tests/update_stub_server.py`
  (ok+ETag/304, 500, 429, 404, 10 s stall, 5 KB, 302; records path and header list). 15 new tests,
  `tests/test_update_notice.py` 83 passed (8.3 s); ruff clean. NEG base `train-131`: NEG OK (import);
  NEG against the stage-1 module (HEAD before this commit): 15 failed, NEG OK.
- [x] 3. start hook + timing/off-switch tests, NEG. `at_start` (off switch first, show from cache via decide, daemon thread `update-check` running check_once, never raises), `remember_device`, `switched_off`; `'update_notice'` in hiddenimports. 8 new tests, 91 passed; at_start < 100 ms with stalled stub; off = no thread, socket.socket patched to raise. NEG vs stage-2 module: 7 failed, NEG OK. NEG (b) check_once inline: stall and cache tests fail, NEG OK (restored). ruff clean.
- [x] 4. feed checker tool + tests, NEG. `tools/update_feed_check.py <file> [--published <url|file>]`: size < 2 KB, schema, latest, serial (> published), latest not below published, rollout, fixed lines, help url/text via the client's own filters, then the client's `validate_feed` as catch-all; one line `REFUSED <field>: ...` (exit 1) or `OK` (0); 12 tests passed, ruff clean. NEG base `train-131`: NEG OK (tool absent).
- [x] G6 fix (rule: no new binary file and no literal hidden/bidi Unicode in the change): `garbage.bin` removed,
  its bytes are generated by `tests/update_stub_server.py` `GARBAGE` / `fixture_bytes(name)` (both test files load
  fixtures through it); the U+202E in `test_text_filters` is now the escape `‮` (same string at run time).
  Other owned files: scan clean. 103 passed (both test files), ruff clean; NEG (scan of the old files): NEG OK.
- [x] G4 (own files) PASS 457 passed (266.77 s), G5 PASS (All checks passed), G6 PASS (scan_injection 0 hard,
  0 notice), gate runner run on 0 failed; log `C:/dev/ggl-wt/review-131/gates-lane-d-G4-G6.log`.
- [x] review `SHIP` (not this worker's step)
- [x] SHIP: reviewed head e018f8bf37dafaf7e44e68430e60bc8277e241a1; review files C:/dev/ggl-wt/review-131/d-r2-review.md; live notes: none

## Cost notes

- Stage 1 worker 02.12, ~12 replies: most went to reading the design and lane file; the module and tests were
  written in one pass each (one real bug caught: `$` in the version regex accepted a trailing newline). Cheaper:
  nothing big; a ready mutation-NEG helper (replace string, run one test, restore) in the skill would save a turn.
- Stage 2 worker 02.12, ~12 replies: most went to reading the design's client rules and the stage-1 module
  (300 lines) once; tests passed first run. Cheaper: the stage-1 Status could list the module's function
  signatures so the module need not be read whole.
- Stage 3 worker 02.12, ~9 replies: most went to reading design rules and module slices; one test assertion slip (help line last). Cheaper: Status listing function signatures.
- Stage 4 worker 02.12, ~6 replies: reading the module slice and design rule 6; no problems. Cheaper: nothing.
- Gate run G4-G6 (02.12, gate runner, 3 replies): G4 PASS 457 passed (263 s), G5 PASS, G6 FAIL (2 hard: `tests/update_feed_fixtures/garbage.bin` binary fixture, `tests/test_update_notice.py:161` U+202E in a test string; both look intentional, the lane owner decides). Cheaper: gates.py should print scan_injection's finding lines in its log.
- G6 fix worker 02.12, ~10 replies: two turns lost to a bash `-c` one-liner whose backslashes were eaten (escape
  written wrong); a script file via Write worked first time. Cheaper: write any text-rewrite as a script file.
- Gate rerun G4-G6 worker 02.12, ~4 replies: git/status/ENV/gates help in one batch, one gate run (G4 takes 267 s,
  foreground fine), status edit. Cheaper: gates.py `--help` text listing the gate names exactly is already enough.
- SHIP record worker 02.12, ~4 replies: head, status and log in one batch, one read of the status tail, one review
  grep. Cheaper: the review file's first line already states the verdict, so the grep for blockers could be skipped.

## Review round 1 fixes

- [x] F1 test no longer scans global threads (Thread.start is already patched to raise); passes twice in a row.
- [x] F2 temp file name unique per write (pid + random); test `test_two_writers_never_share_a_temp_file`, NEG OK.
- [x] F3 claim corrected to 16 KB (code cap unchanged); test pins the constant.
- [x] F4 `p131-d-feed.md` moved to `docs/wip/train-plan/` (owned path). Lead: baseline feed must use serial 2 (see that file).
- Cost: round 1 fix, ~5 replies; cheap because findings were precise.
