> SUPERSEDED 02.12.2026 by ri-min.md: kept for history, not a plan

# RI-C watchdog in its own repo, Windows code signing, server audit, "Verify this copy"

Layers 4, 5, 6 of the RI decision and the hand-over of layer 7 to train 3. Read `00-common.md`
"Owner's hands for RI" and "Accepted residuals of RI", and `ri-a-ci-build.md` (names table, contract
15, threat model) first.

Revision 3 (2026-12-02, rules П1-П7). The watchdog does not live where the things it watches live
(П3): not on the site server, not on the laptop, not in MAIN or FILES. It is a scheduled workflow in
its own public repo WATCH (`AndriiShramko/shramko-goggles-link-watch`), which has NO collaborators: the
bot and the agents cannot edit, disable or re-run it. It fetches the real bytes the way a person does
(site form -> `/dl/` link -> GitHub's short-lived URL) and compares them with the owner-approved,
attested hash. The laptop watcher of revision 2 is removed.

Code changes to WATCH reach it only as a pull request from the bot's fork of WATCH, merged by the
owner (one click per watcher update, H-list). Clone for the lane: `C:/dev/ggl-watch` (the bot's fork),
PR to WATCH `main`.

## Facts (sources in `ri-a-ci-build.md` "External facts" unless given here)

- Scheduled workflows "will only run on the default branch"; the event "can be delayed during periods
  of high loads"; "scheduled workflows are automatically disabled when no repository activity has
  occurred in 60 days" (docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows).
  Whether a weekly `GITHUB_TOKEN` commit counts as activity is not documented: the weekly commit is the
  safe side, and the lead's dead-man read (stage 2) catches a disabled watcher.
- Run approvals readable with Actions read; attestations with Attestations read (F8); `gh` is on every
  hosted runner (F5); rate limits (F12). Whether a token from WATCH (its `GITHUB_TOKEN`, or the
  owner's public-read token `WATCH_GH_READ`) can read MAIN's approvals and attestations is trial check
  T11; `WATCH_GH_READ` is the default because "Tokens always include read-only access to all public
  repositories" (F7 page).
- SignPath terms and GitHub integration: signpath.org/terms, docs.signpath.io/trusted-build-systems/github
  (fetched 2026-12-01, unchanged in this revision): OSI licence, no malware or PUP, upstream OSS binaries
  may be inside but not signed with our certificate, privacy sentence or policy, MFA for the team, roles
  named publicly, every signing request approved, "Code signing policy" on the home and download pages,
  product name and version attributes, "a certain verifiable reputation" for executables.

## Stages

1. **Watchdog check** (think). `watch/check.py` in WATCH, Python standard library plus the runner's
   `gh`. Truth comes only from MAIN: releases `v*` with their `official-record` blocks, the publish
   attestation of each record's hash, the approvals of each record's `publishRun`, and
   `docs/release/official.json` (laptop builds, withdrawn). Config `watch/config.json` (site URL, MAIN,
   asset-host allow-list; committed, no secrets).
   a. Pages `/pl/gogle-dji/`, `/en/dji-goggles/`, `/uk/dji-goggles/`, `/ru/dji-goggles/`: 200; every
      non-withdrawn official version appears with its exact SHA-256; no other 64-hex string; no `href`
      to an executable or archive; no `/dl/`, FILES name or `githubusercontent` before the form.
   b. Form answer: one `POST /api/lead` (type `goggles`, header `X-Drony-Test: 1`, e-mail
      `watch+<run id>@flyreelstudio.eu`): every offered version has `sha256` and `bytes` equal to the
      record; each `/dl/` link answers a 302 whose `Location` host is in the allow-list.
   c. Real bytes (П3), each through its own `/dl/` link, following the redirect exactly as a browser
      does: every 3 hours the newest version per platform; once a day every offered version. SHA-256 of
      the received bytes must equal the record AND `gh attestation verify <file> -R MAIN
      --signer-workflow MAIN/.github/workflows/publish.yml` must pass. A `server` version (fallback A)
      is checked the same way.
   d. Doors: `/go/dl-goggles`, `/dl/<name>` without a token, `/files/<name>` give no file.
   e. Withdrawn versions: listed with no link; `/dl/` with the watch lead's token -> form.
   f. MAIN changes since the last run (state in `watch-state.json`, the previous run's artifact in
      WATCH): new or edited releases, new `v*` tags, merges to `main`, runs of `release-windows.yml`
      and `publish.yml`, readable settings (`check_repo_settings.py --profile main`, daily).
   Alert classes, each its own Telegram message with a fixed first word, so a forged release never
   looks like a routine one (N8):
   - `RELEASE OK <platform> <version> <hash12> approved by AndriiShramko run <url>`: a new MAIN release
     whose record hash has a publish attestation from `publish.yml@refs/heads/main`, whose
     `publishRun` approvals list `AndriiShramko` approving environment `publish`, whose run was
     dispatched on `main`, and whose tag commit is in `main`. The owner gets this line after every click
     he made; a line he did not expect means his account approved something he did not.
   - `ALARM NO OWNER CLICK ...`: a MAIN release, an edited record, or bytes served by the site, without
     that whole chain (bot-made release, notes edited to another hash, served hash not in any approved
     record, approval by anyone else). Repeated every hour until the state changes.
   - `ALARM TAG OUTSIDE MAIN <tag> <commit>`: a `v*` tag whose commit is not an ancestor of `main` (N2).
   - `ALARM BINARY IN MAIN RELEASE <tag> <asset>`: any asset on any MAIN release (the owner's rule: no
     binaries there; collaborators can upload one, F11).
   - `FAIL <check> expected <x> seen <y>`: site mismatches (a-e), `MISSING` settings, unreachable twice
     in a row.
   - `NOTICE MERGE <pr> <files>`: every merge to MAIN `main`, with changed paths; code-owner paths
     marked with who approved (N8: source changes outside build paths are visible, R6).
   Output: one JSON line per check; exit 0 ok, 1 mismatch or alarm, 2 unreachable.
   Ready: `watch/test_check.py` (local HTTP fixtures for the site and the GitHub API, a fake `gh`):
   honest state -> 0 and no message; one previous version's page hash changed -> `FAIL`; served bytes
   differ -> `ALARM NO OWNER CLICK`; release created without publish attestation -> `ALARM NO OWNER
   CLICK`; approval by another login -> same; notes edited to another hash -> same; tag outside main ->
   `ALARM TAG OUTSIDE MAIN`; asset on a MAIN release -> `ALARM BINARY IN MAIN RELEASE`; good new
   release -> exactly one `RELEASE OK`; merge -> one `NOTICE MERGE`; `Location` host outside the list
   -> `FAIL`; site down twice -> `FAIL`, once -> nothing. Negative control `NEG OK` on the empty repo.
2. **Schedule, alerts, staying alive** (by spec). `.github/workflows/watch.yml` in WATCH: `schedule:
   cron '7,22,37,52 * * * *'` plus `workflow_dispatch`; `ubuntu-24.04`; pinned SHAs; the job runs in
   environment `watch` (deployment branch `main` only, no reviewer) which holds `WATCH_TG_TOKEN`,
   `WATCH_TG_CHAT`, `WATCH_GH_READ`; `permissions: contents: read, actions: read`. Retries inside a run
   (60 s, 120 s) before a check counts; the same `FAIL` at most every 3 hours, `ALARM` every hour;
   recovery -> one "back to normal". `watch/alert.py` posts text only (never a token, never lead data)
   with a dedicated Telegram bot (not the site's bot: the server could delete its messages).
   Alive: every Monday 09:00 Europe/Warsaw: "watch alive: N checks, M alarms", the official hash of the
   newest version per platform, the WATCH `main` commit it runs. A separate weekly job commits
   `watch/last-alive.txt` (`contents: write` in that job only) against the 60-day disable.
   Dead-man read (not a watcher, П3 holds): at the start of every lead session the lead reads the WATCH
   runs list (public REST, no token) and tells the owner if the newest successful run is older than 2
   hours.
   Ready: `watch/test_alert.py` (no token pattern in any message; three equal failures -> one message;
   `ALARM` lines start with `ALARM`, `RELEASE OK` lines never do). Live: nobody but the owner can dispatch
   in WATCH, so the planted-hash check runs in the throwaway watch repo of the trial (T11): a config
   naming a wrong hash gives exactly one `ALARM` (seen in the run log).
3. **APPENDIX, NOT IN SCOPE UNTIL THE LEAD REOPENS IT (02.12 D2): SignPath application and code signing
   policy.** Signing is off in this plan (SignPath needs the unsigned exe as a plain artifact, breaking
   П1; no approval granted); do not start this stage and do not ask the owner for it. Kept as written:
   (think; the lane prepares, the owner submits).
   `docs/CODE_SIGNING.md` in MAIN: "Free code signing provided by SignPath.io, certificate by SignPath
   Foundation"; roles (committers: `AndriiShramko` and the bot as author of agent changes; reviewer and
   approver: `AndriiShramko`); the privacy sentence, true only if the program sends nothing unasked (the
   lane greps every network call on `main` and lists them; adb/USB and `127.0.0.1` are not "other
   networked systems"; layer 7 and T3-B feedback send only on the user's click). Draft answers in
   `docs/release/signpath-application.md`, including the risk said openly (service mode on the user's
   own goggles, `/vendor`, SELinux) and the reputation numbers with sources. Signing stays off unless
   the lead accepts residual R2 (the unsigned artifact SignPath needs is readable for minutes, ri-a
   stage 4). Fallback and default: unsigned + attestation + hash on MAIN + layer 7 + SmartScreen line;
   a paid certificate only by the owner's money decision (its signer replaces SignPath inside the same
   `sign` job; whether a local signer avoids the readable artifact is checked when that day comes).
   Ready: both files; `tests/test_code_signing_doc.py` (exact SignPath line, roles, privacy sentence,
   network-call list equals the grep).
4. **Server audit brief** (by spec; a separate agent runs it). `docs/wip/ri-server-audit.md`: scope =
   our site on the shared hub only (`$BASE`, `drony-web`, `drony-api`, our vhost, our deploy user).
   Checks: SSH logins and keys; who can run `deploy.sh`; owners and modes under `$BASE`; secrets
   (`.env` incl. `FILES_READ`, HMAC key, Telegram token, admin hash): mode, not in git, images or logs;
   access logs do not hold redirect URLs; `/admin/` limits, cookies, CSRF; containers non-root, image
   age; TLS and headers; backups of `data/`; cross-site reads of our volumes. Rules: read-only first;
   fix inside our site at once and recheck; never touch shared parts (write a finding); no secret values
   in reports; stop and report on signs of compromise without cleaning up.
   Ready: the brief exists; the audit is the lead's call, once before the first `github-private`
   delivery, then yearly.
5. **Layer 7 handed to train 3** (by spec, contract 16, П4). T3-C About window, "Verify this copy", on
   click only: SHA-256 of `sys.executable` (source checkout: "built from source: nothing to verify");
   unauthenticated GETs to MAIN only: the release `v<__version__>` (its `official-record` block),
   `docs/release/official.json` from `raw.githubusercontent.com/AndriiShramko/shramko-goggles-link/main/`,
   and the attestations by digest `GET /repos/AndriiShramko/shramko-goggles-link/attestations/sha256:<hex>`
   (whether it answers without a token is trial check T11; if not, this step is skipped and the answer
   says "record matches; for the full check run the command in VERIFY.md"). Answers: "Official copy
   <version> (<date>, built by GitHub Actions, publication approved)" (record hash = own hash AND a
   bundle whose certificate names `.github/workflows/publish.yml@refs/heads/main`: a text check, not a
   cryptographic one; VERIFY.md gives the full check); "Official copy <version>, built before CI"
   (laptop list); "Official copy <version>, WITHDRAWN: <why>, download <newest> from <page>"; "Not an
   official copy: do not run it, download from <page>"; "Could not check (offline)". Nothing else is
   sent.
   Ready (in T3): a test per answer with fake responses; the network call happens only in the button
   handler.

## Negative control

`neg_control.py --repo C:/dev/ggl-watch --ref <first commit> --files watch/check.py -- python -X utf8
watch/test_check.py` must print `NEG OK`.

## Live gate items (lead)

1. One week of `watch.yml` on the real site: no `ALARM`/`FAIL` on the honest state; the Monday line
   arrived; the first real release produced exactly one `RELEASE OK`.
2. Trial T11 showed the planted hash producing exactly one `ALARM`.
3. Appendix, not now (signing off, 02.12 D2). After SignPath approval (only if the lead reopens signing and R2 is accepted): publisher "SignPath Foundation" on the first signed
   candidate; the site shows the SignPath lines.

## Needs the owner

Only `00-common.md` "Owner's hands for RI" (WATCH repo merges, Telegram bot, `WATCH_GH_READ`,
SignPath). Default while the Telegram bot is missing: GitHub's failed-run e-mail to the owner account
(the job exits 1 on `ALARM`/`FAIL`) and the lead's dead-man read.

## Status
- [ ] 1 check.py + alert classes  - [ ] 2 watch.yml, alerts, alive  - [ ] 3 SignPath files  - [ ] 4 audit brief  - [ ] 5 layer 7 contract to T3

## Cost notes
