> SUPERSEDED 02.12.2026 by ri-min.md: kept for history, not a plan

# RI revision 3: redesign by the lead's rules П1-П7 (answer to `ri-review-2.md`, HOLD)

Source of the rules: vault note "Shramko Goggles Link — ТЗ 01.12, требования и линии", entry 02.12
08:05. This is a redesign, not a list of fixes: the public downloads repository is gone, publication
happens only from the public MAIN behind the owner's click, the files live in a PRIVATE repo without
collaborators, the watchdog lives in a repo nobody but the owner can touch.

## Status
- [x] 1 ri-a rewritten (build from `main`, encrypted candidate, publish after the owner's click, record + publish attestation)
- [x] 2 ri-b rewritten (private files repo, short-lived link after the form, fallback A)
- [x] 3 ri-c rewritten (watchdog in its own repo, alert classes, layer 7)
- [x] 4 ri-d rewritten (public throwaway repos + probe of the private repo)
- [x] 5 00-common "Owner's hands for RI" and "Accepted residuals of RI"
- [x] 6 this file complete, grep proof, pushed
- [x] 7 `00-common.md` amended outside the RI sections of revision 3 (11 places), grep proof repeated
- [x] 8 lead decisions 02.12 D1 (probe on a throwaway private repo), D2 (signing off, appendix), D3 (check T13 against R7) applied to `00-common.md`, `ri-a`, `ri-c`, `ri-d`, this file

## Design chosen: B (private files repo + short-lived GitHub URL after the form), conditional; A is the written fallback

The shape in one line: bot dispatches `release-windows.yml` on `main` -> build from a tag in `main`,
attested, sealed as an age-encrypted artifact -> lead decrypts, G8 -> bot dispatches `publish.yml` ->
owner approves environment `publish` on his phone -> the job (only holder of `FILES_WRITE`) verifies,
uploads to the private FILES, attests the bytes a second time, writes the MAIN release `v<version>`
without assets with the `official-record` block -> site, after the form, asks GitHub with `FILES_READ`
for the asset and passes the 302 on.

Why B, and why only conditionally (П1, П7):
- Documented: getting a release asset needs only Contents read (permissions page, F8); a fine-grained
  token can be limited to one repository (tokens page, F7); with `Accept: application/octet-stream`
  "The API will either redirect the client to the location, or stream it directly if possible" (REST
  release assets, F9). So B is possible with a token that cannot write.
- Not documented: how long the redirect URL lives, and whether a private repo answers with a redirect
  rather than a stream (F9 says either). These are probe TP1-TP2 of `ri-d-trial-run.md`, run once on a
  throwaway private repo (lead decision D1) with a text file and a `probe-*` tag. B is taken only on `DESIGN B` (302, refused by 60
  minutes, write token works); otherwise A (file on the server behind the form, ri-b stage 6), with the
  same publication path.
- B beats A on the threat that matters: in B the site server never holds the bytes; in A a server root
  can swap the file itself. In both, the watcher and the user's own check on MAIN catch a swap.

All environments live in MAIN because "If you are using GitHub Free, environment secrets are only
available in public repositories" (deployments-and-environments page, F2); FILES needs none: nothing
runs there.

## Where each rule is satisfied

| Rule | Sections |
|---|---|
| П1 | `ri-a` names table (FILES private), stage 2 (only `rc.age` leaves the runner; test asserts every upload is `*.age` or the manifest), stage 5.4 g; `ri-b` intro, schema (no URL stored), stage 3 (302 only, no stream, no logging), stage 6 (fallback A); `ri-d` stub build and probe with a text file; R1, R2 |
| П2 | `ri-a` stage 2 (dispatch-only, `rc_guard.py` from `main`, tag commit in `main`), stage 3 (environments on `main` only, prevent self-review, code-owner paths, bot without FILES), stage 5.3-5.4 (`FILES_WRITE` only after approval, publish attestation only from that job, run name shows the hash) |
| П3 | `ri-c` intro and stage 1 (WATCH repo without collaborators, bytes through the form, compared with the attested hash), alert classes `RELEASE OK` vs `ALARM NO OWNER CLICK`, stage 2 (environment `watch`, dead-man read) |
| П4 | `ri-a` stage 7 (`VERIFY.md`: hash on MAIN release, two `gh attestation verify` lines), contract 15; `ri-c` stage 5 (layer 7 reads MAIN) |
| П5 | `00-common` "Owner's hands for RI" (one list, counts); `ri-a` stage 3 "Why a machine account stays" (bot on MAIN only, no write on FILES or WATCH) |
| П6 | `ri-d` (three public throwaway repos owned by the bot, tags `v0.0.x` on a fork, stub build; the probe section says why it is not a trial repo and how to decide without it) |
| П7 | `ri-a` "External facts" F1-F13 with docs.github.com pages (F4 also cites cli.github.com, GitHub's official CLI manual); everything else is T0-T12 / TP1-TP6 (list below) |

## Threat table: one stolen thing at a time

| Stolen | What the attacker can do | What stops or detects it | Rule |
|---|---|---|---|
| Agent token (= the bot's classic token; there is no separate agent token) | Push branches, merge PRs outside code-owner paths, push tags, dispatch both workflows, re-run jobs, create/edit/delete MAIN releases and attach a binary, disable MAIN workflows, write a G8 line | Cannot change code-owner paths (incl. both workflows) without the owner; cannot approve environments (Deployments write, F8; not a reviewer); cannot read `FILES_WRITE` (released only after approval, F2); has no access to FILES or WATCH; a release it makes has no publish attestation, so `set_release.py`, layer 7 and the watcher reject it (`ALARM NO OWNER CLICK`, `ALARM BINARY IN MAIN RELEASE`). Left: R6 (non-build source on lead sign-off), R7 (binary visible until deleted) | П2, П3, П5 |
| Bot token | Same row: the bot is the agents' only identity | Same | П5 |
| Owner's GitHub session on the laptop | After H3 there is none in any agent-driven profile; approvals only on the phone. If one exists anyway: everything the owner can do | MFA; `RELEASE OK` line after every approval shows an approval he did not make; Monday line and dead-man read if WATCH is silenced. Not prevented: R4 | П2, П3 |
| Site server root | Change pages and shown hashes, redirect `/dl/` to foreign bytes, read `FILES_READ` (download without the form), see leads | Cannot write FILES, MAIN or WATCH; the watcher fetches through the form and compares bytes with the owner-approved attested hash (`ALARM NO OWNER CLICK`); `VERIFY.md` tells users to compare with MAIN, not the site; layer 7 reads MAIN; token misuse shows as a count gap -> H13. Left: R5 cloaking, R1 | П3, П4 |
| `FILES_READ` (server or lead's vault) | Download every version without the form, list FILES releases | Read-only (Contents read, F8; TP5 proves a write is refused); count gap in ri-b stage 5 -> H13 rotation. No swap possible. R1 | П1 |
| A tag pushed on an unmerged commit | Its own workflow may run on the tag push and attest stub bytes under `...@refs/tags/<tag>` | No MAIN workflow triggers on tags (test); `rc_guard.py` in `main`'s file refuses the dispatch (commit not in `main`); verification pins `release-windows.yml@refs/heads/main` and `publish.yml` (T2, T3); watcher `ALARM TAG OUTSIDE MAIN` | П2, П3 |
| (extra) `FILES_WRITE` | Only usable inside a `publish` job after the owner's click; outside GitHub it is only in the vault note | A release made with it outside `publish.yml` has no publish attestation: the watcher's byte check raises `ALARM NO OWNER CLICK` | П2, П3 |
| (extra) Lead's age key | Read unpublished candidates | Leak only; R1 | П1 |

## Review findings -> answer of the new design

| Id | Finding | Answer |
|---|---|---|
| N1 | Bot token publishes to the downloads repo without the owner | There is no downloads repo the bot can write. FILES is private, no collaborators; the only writer is `FILES_WRITE` inside environment `publish` (owner click). The record counts only with the publish attestation, which only that job makes. A bot-made MAIN release is rejected everywhere and alarms. `ri-a` stages 3, 5; `ri-c` stage 1 |
| N2 | Tag on an unmerged commit gets a valid-looking attestation | Builds are dispatched on `main` only, by `main`'s file, from a tag whose commit is in `main`; identities are pinned to `@refs/heads/main`; tag outside `main` -> `ALARM`. `ri-a` stage 2, 5.1; `ri-c` stage 1; T2, T3 |
| N3 | Bot, owner session and second watcher on one laptop | Owner approves on the phone only, agent profile logged out (H3); the laptop watcher is removed; the watcher runs in WATCH, which the bot cannot touch. `00-common` H3, R4; `ri-c` intro |
| N4 | Trial checks on a private repo cannot run on Free | All trial repos are public (П6); environments live only in public repos; T8 runs against the real MAIN and WATCH; cleanup with a short-lived `delete_repo` token; T0 records the fork's Actions state. Private behaviour is the separate probe TP. `ri-d` |
| N5 | R3 default deadlocks with prevent self-review | Prevent self-review stays on only with the bot (bot triggers, owner approves); under R3 it is off on both environments; re-runs only by the bot. `ri-a` stage 3; R3 |
| N6 | Rollback cannot do what R1 promises | No public copy exists, so nothing leaks to roll back. Fallback A changes the last hop only; the count gap triggers a token rotation (H13), not a rollback. `ri-b` stages 5-6; R1 |
| N7 | Owner's list misses steps | New list H1-H14 includes the Workspace alias, bot MFA and token creation, his three FILES/watch tokens, the logout, the revocation (and the OAuth side effect), the trial bot sitting with `delete_repo`, WATCH merges, `SIGNING` and the SignPath secret, yearly renewal, rotation on anomaly. `00-common` |
| N8 | Forged release looks like a routine notice | Distinct first words: `RELEASE OK ... approved by AndriiShramko` only with publish attestation + approvals API + `main` dispatch + tag in `main`; everything else is `ALARM ...`; merges are `NOTICE MERGE` with files (source outside build paths is visible, R6). `ri-c` stage 1 |
| B1 (partly) | Trial could not test what it claimed | Public repos only, stub build, every open fact numbered (T0-T12, TP1-TP6), decision line B/A, cleanup verified by 404. `ri-d` |
| M3 (partly) | Bot holds the power feared from the owner token; alerts routine | Bot has no write where files live and no path to the record without the click; alerts split as in N8. `ri-a` stage 3; `ri-c` stage 1 |
| M6 (partly) | Rollback text false | Rewritten: no public copy, fallback A is a delivery switch only; `VERIFY.md` points at MAIN only. `ri-b` stage 6; `ri-a` stage 7 |
| n1-n6 | minors | n1/n2: watcher reads with `WATCH_GH_READ`, which token works is T11, no laptop watcher; n3: approval REST needs Deployments write (F8); n4: live gate 2 dry dispatch on the real MAIN; n5: owner invited with write; n6: F7 cites the token page |

## Owner's hands (complete; the table is `00-common.md` "Owner's hands for RI")

Once: H1 bot account (alias in admin.google.com, captcha, e-mail, MFA, classic token): 1 sitting; H2
three own fine-grained tokens (`FILES_WRITE`, `FILES_READ`, `WATCH_GH_READ`): 1 sitting; H3 logout of
the agent profile: 1 action; H4 revoke the setup credential: 1 click; H5 trial: 1 bot sitting + 5
clicks; H6 merge the watcher PR: 1 click; H7 Telegram bot: 1 sitting; H8 SignPath: not now (D2).
Per release: 1 click (H9). Per build-path PR or withdrawal: 1 (H11).
Per watcher update: 1 (H6). Yearly: H12 (1 bot sitting). On anomaly: H13 (2 clicks). Money: H14.

## Accepted residuals (full text in `00-common.md`)

R1 form bypass by a forwarded short-lived URL or a stolen read token, no swap; R2 the readable unsigned
artifact while signing is on (signing is off, D2); R3 no bot; R4 owner account or
session; R5 server cloaking; R6 non-build source on the lead's sign-off; R7 bot-made MAIN release or
binary until the owner deletes it (conditional: closed by prevention if T13 shows it, D3); R8 the G8 line is not a security control.

## Still not verified -> which check settles it

| Open fact | Check |
|---|---|
| Fork starts with Actions disabled | T0 |
| A dispatch on `main` runs `main`'s workflow file; a tag push runs the tag commit's file | T1, T2 |
| Certificate SAN of a `main` dispatch ends `@refs/heads/main`; tag-run attestation fails the pinned verify | T3 |
| A branch workflow cannot deploy to a branch-limited environment; a file-created environment has no secrets | T5 (F2 states the rule; T5 shows it) |
| Skipped `sign` job asks nobody; unsigned artifact window length | T6 |
| Code-owner review applies with 0 required approvals | T7 |
| Which settings endpoints the bot can read on MAIN and WATCH | T8 |
| `actions/download-artifact` across runs with `GITHUB_TOKEN`; asset `digest` format; MAIN release without assets reads `immutable: true` | T9 |
| Re-run of an approved job asks again or not | T10 |
| Which token reads MAIN approvals and attestations from WATCH; attestations by digest without a token (layer 7) | T11 |
| Site path end to end; `set_release.py` refuses a release without owner click | T12 |
| Private repo asset API answers 302 or 200 with a one-repo Contents-read token | TP1 |
| Lifetime of the redirect URL | TP2 |
| Redirect host | TP3 |
| What raises `download_count` | TP4 |
| `FILES_WRITE` can create and upload; `FILES_READ` cannot write | TP5 |
| Immutability offered on a private repo (information only) | TP6 |
| Whether a weekly `GITHUB_TOKEN` commit counts against the 60-day schedule disable | not a trial check: the dead-man read catches it |
| Whether the lead counts the TP probe on the real FILES as compatible with П6 | settled by D1: the probe runs on a throwaway private repo, not on the real FILES |
| Ruleset on all tags and immutable releases on MAIN close R7 | T13 |

## Amendments to `00-common.md` (done in revision 3b, 02.12)

The places that still described the public downloads repo of revision 2 were replaced in
`00-common.md`: train table row RI, "Line RI" preamble, "File ownership for RI" rows (MAIN
`publish.yml` and tests, WATCH files, FILES and WATCH creation for the lead), contracts 15-18 (text of
`ri-a-ci-build.md` "Contracts amended by this revision"), "Release order (RI)" steps 2-5 and 7, "Order of
implementation". 11 places in all (list in the commit message).

## Proof: no leftover of a public downloads repository

`grep -n -i -E "downloads repo|shramko-goggles-link-downloads|MAIN_ACTIONS_READ|laptop watcher"` over
`ri-a-ci-build.md`, `ri-b-site-link.md`, `ri-c-watch-sign.md`, `ri-d-trial-run.md` finds three lines,
each saying the old design is gone (ri-a 12 "The public downloads repository of revisions 1-2 is gone",
ri-b 9 "there is no public downloads repository", ri-c 12 "The laptop watcher of revision 2 is
removed"). The same grep over all files except `ri-review.md`, `ri-review-2.md`, `ri-review-response.md`
(run 02.12 after revision 3b) adds: `00-common.md` 328 (says there is no laptop watcher) and this file's
own lines 4, 71, 73, 82 (old-design wording inside findings and this proof). No line presents a public
downloads repository as the current design; `shramko-goggles-link-downloads` has no hit at all.

## Lead decisions 02.12

- D1. The probe TP1-TP6 (does a private repo redirect or stream a release asset, how long the link
  lives, what raises the download count, that the read token cannot write) runs on a THROWAWAY private
  repository `ggl-probe-private` created by the bot for the probe and deleted after it, with a text
  file and a `probe-*` tag, not on the real FILES (rule П6: no real repository, tag or immutable
  release is consumed before the first real release). Changed: `ri-d-trial-run.md` (repo table, probe
  section, TP6, Ready), this file (design B paragraph, open-facts table), `ri-a-ci-build.md` live gate
  0. Owner's hands: the probe adds no owner action; H5 stays "1 bot sitting + 5 clicks" (see D2, D3).
  Not verified by D1: any behaviour that differs between a throwaway private repo and the real FILES
  (recorded as such in the trial report).
- D2. Signing stays OFF. SignPath needs the unsigned exe as a plain workflow artifact, which breaks П1,
  and SignPath approval is not granted. The signing stage is kept as a marked appendix "not in scope
  until the lead reopens it" (`ri-a` stage 4, `ri-c` stage 3 and live gate 3, `00-common` release order
  7 and file-ownership row). Owner's clicks: per release 1 (H9); H10 removed; H8 marked "not now"; T6
  loses its `sign` click, so H5 is accept invitation, T7 PR, T9, T10, T13 = 5 clicks.
- D3. Residual R7 is attacked by prevention first: new check T13 in `ri-d-trial-run.md` tests (a) a
  repository ruleset restricting creation of ALL tags to the owner and to the `publish` job after the
  owner's approval, so that the bot can create neither a tag nor a release, and (b) immutable releases
  on MAIN so that assets cannot be added to an existing release. Whether either works as intended, and
  whether the `publish` job can be let through the ruleset, is to be settled by check T13; nothing is
  claimed as GitHub behaviour here. If both work, R7 is closed by prevention and the report names the
  setting that does it; if not, R7 stays an accepted residual with the 15-minute alarm
  (conditional text in `00-common.md` "Accepted residuals of RI"). Known knock-on, also for T13: today
  the bot pushes the tag `v<version>` before the build; under the ruleset that step may move to the
  `publish` job and ri-a stage 2 and the release order would be rewritten after T13.

## Cost notes
- Rev3 (one agent, ~25 replies, 13 doc fetches): the fetches were cheap and settled П7; most cost was reading the four old files whole once; writing each file with one Write kept edits few.
