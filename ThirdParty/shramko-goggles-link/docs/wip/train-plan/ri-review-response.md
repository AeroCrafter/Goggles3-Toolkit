# Response to the RI review (`ri-review.md`, HOLD, 2026-12-02)

Direction fixed by the lead (vault note "Shramko Goggles Link — ТЗ 01.12, требования и линии", entry
02.12 03:05): no clickable route README -> `VERIFY.md` -> downloads repo -> Releases; residual bypass
written down with the threshold; jobs `build` / `sign` / `publish` with approvers on the last two;
trial run on throwaway repos before the first release. Owner's fixed decisions are unchanged: e-mail
before download, no binaries in the main repo's Releases, owner gives only clicks, passwords, money.

## Status
- [x] 1 ri-a revised (M1, M2, M3, M4, M5, M6 verify path, M8 independence, m4, m5, m6) + new ri-d trial run (B1)
- [x] 2 ri-b and ri-c revised (M6 rollback, M7, M3 alerts, M5 watcher step, M8, m2, m3, m7)
- [x] 3 00-common RI parts (owner's hands, residuals, order, ownership) + response table + grep proof
- [x] 4 pushed

## Finding -> change -> where

| Id | What changed | File and section |
|---|---|---|
| B1 | New stage: the whole chain (tag build, dispatch rebuild, attestation, `rc_fetch`, `publish.yml`, immutable release, `official.json`, watcher, `set_release --from-official`, local site 302) runs on a bot fork + a throwaway downloads repo with tags `v0.0.1`, `v0.0.2`...; no real tag or real release consumed; repos deleted after; `publish.yml` takes target from `github.repository` and source from `vars.MAIN_REPO`. Live gate 0 = trial T1-T11 green before any real CI tag; T12 gates the ri-b deploy | `ri-d-trial-run.md` (whole file); `ri-a-ci-build.md` stage 5.3, "Live gate items" 0; `00-common.md` "Release order (RI)" steps 4-5 |
| M1 | `workflow_dispatch` has no inputs; rebuild = `gh workflow run release-windows.yml --ref v<version>`; `rc_guard.py` asserts `GITHUB_REF == refs/tags/v<__version__>` and ancestry; `fetch-depth: 0`; tested in `test_rc_guard.py` and trial T2 | `ri-a-ci-build.md` stage 2, "External facts" |
| M2 | Three jobs `build` (no env, no secret) -> `sign` (env `sign`, owner reviewer, skipped while off) -> `attest` (only job with `id-token`); publish job in env `publish` with owner reviewer; prevent self-review ON on both (runs triggered by the bot); asserted in `test_workflow_rules.py` / `test_publish_rules.py`; trial T6, T9, T10 | `ri-a-ci-build.md` stages 2, 3, 5.3 |
| M3 | Agents use the bot's write-only token (no admin, no reviewer); owner token revoked after setup (H2); a run started with an owner token cannot be approved by it (self-review); watcher alerts on every new release, new `v*` tag, `release-windows.yml` run, commit to `official.json` / `watch/**` / `.github/**`, settings change; Monday message lists official hashes and the watcher's tree hash; second watcher from a pinned copy on the laptop; residual R4 stated | `ri-a-ci-build.md` stage 3, threat model rows "Stolen token"; `ri-c-watch-sign.md` stage 1f, stage 2 "Alive" and "Second watcher"; `00-common.md` R4 |
| M4 | Machine user `shramko-ggl-bot` opens and merges PRs, so the owner can approve as code owner; approvals 0 + code-owner review only on build paths (trial T7, fallback approvals 1); default without the bot written as R3; owner's part = H1, H8 | `ri-a-ci-build.md` stage 3 "Accounts"; `00-common.md` H1, H8, R3 |
| M5 | `check_repo_settings.py --profile main|downloads` covers both repos (downloads: immutability, `main` no force push/deletion, tag ruleset `*-v*`, env `publish` reviewer, collaborators); `unreadable` settings must name a behavioural proof; runs before each release and daily in the watcher; `immutable` not true on any release -> fail; trial T8 lists unreadable endpoints | `ri-a-ci-build.md` stage 3 "Ready"; `ri-c-watch-sign.md` stage 1f; `ri-d-trial-run.md` T8 |
| M6 | `VERIFY.md` uses `certutil` vs the site hash and `gh attestation verify -R AndriiShramko/shramko-goggles-link`; no downloads-repo name, no `/releases`, no `gh release`; README links only the site; test fails if either file gains a route; `verify-asset` only in the downloads repo README; rollback text says published versions stay public; remaining bypass + threshold = R1 | `ri-a-ci-build.md` stage 7; `ri-b-site-link.md` stage 6; `00-common.md` R1, release order step 2 |
| M7 | Watcher never HEADs/GETs asset hosts except the daily full GET through `/dl/` (counted as a test-lead start); `verify-live` the same; `set_release.py --check` uses REST metadata only; leakage = GitHub count - all server starts - tool downloads; threshold uses that leakage; trial T12 measures whether HEAD counts | `ri-c-watch-sign.md` stage 1c; `ri-b-site-link.md` stages 2, 3, 5, 6, 7; `00-common.md` R1 |
| M8 | Plan works with `SIGNING` off end to end (trial and every release); application cites reputation numbers with sources; privacy sentence and policy link on the download page before the form; fallback unsigned + attestation + layer 7 + SmartScreen line, resubmit later, paid cert only by owner's money | `ri-c-watch-sign.md` stage 3; `ri-a-ci-build.md` stage 4; `ri-b-site-link.md` stage 4; `00-common.md` H4, H9 |
| m1 | Kept both reviewers (lead's decision of 01.12 stands): per release 1 click unsigned, 3 signed; dropping the `sign` reviewer once SignPath is on stays the lead's later call | `00-common.md` "Owner's hands for RI" |
| m2 | Laptop entries without a tag skip the release lookup; fixture added; trial `official.json` carries one | `ri-c-watch-sign.md` stage 1 and its Ready; `ri-d-trial-run.md` T11 |
| m3 | Test leads purged after 7 days, day counts kept; not in CSV; `X-Drony-Test` cloaking admitted | `ri-b-site-link.md` stage 5; `ri-c-watch-sign.md` stage 1c; `00-common.md` R5 |
| m4 | No `actions/cache`, no `setup-python cache:`; asserted in `test_workflow_rules.py` (and `test_publish_rules.py`) | `ri-a-ci-build.md` stages 2, 5 |
| m5 | `SOURCE_DATE_EPOCH` and `PYTHONHASHSEED=0` always set in CI, asserted by the test | `ri-a-ci-build.md` stage 2, stage 6, "External facts" |
| m6 | `MAIN_ACTIONS_READ` (bot's read-only token) is the default transport; `GITHUB_TOKEN` only if trial T5 proves it | `ri-a-ci-build.md` stage 5.3; `ri-d-trial-run.md` T5 |
| m7 | `set_release.py --check` verifies every `github` entry against REST release metadata (tag, name, digest, URL) before deploy instead of HEAD (M7); deploy at the night low, expired links answered by the form | `ri-b-site-link.md` stages 2, 7 |

## Owner's hands

Single list: `00-common.md` "Owner's hands for RI". Once: H1 bot account (captcha, e-mail confirm,
MFA, two tokens; token renewal yearly), H2 revoke the agents' old admin token (1 click), H3 trial run
(6 clicks), H4 SignPath application, H5 Telegram watchdog bot. Per release: H6 approve `publish` (1);
once signing is on, H7 approve `sign` + SignPath (2): 1 click unsigned, 3 signed. Per build-path PR:
H8 (1 click). Money: H9 paid certificate only if he decides.

## Proof of no leftover route (grep at commit time)

`grep -n -E "VERIFY\.md|v0\.0\.0-ri|input .tag|verify commands|no collaborators|HEAD follows|verify-asset"`
over the plan files (without `ri-review.md`): every `VERIFY.md` hit is either the rule "no route" or the
file's new content; `verify-asset` appears only for the downloads repo README, the lead's live gate
on the laptop and the external-facts line; no `v0.0.0-ri`, no dispatch input `tag`. Other plan files
(`m-*`, `t*`) do not mention the downloads repo.

## Still not verified

- How agents authenticate to GitHub today (owner token or not): the plan no longer depends on it (H2
  revokes whatever admin token exists), but H2's exact place is known only then.
- Fine-grained PATs not reaching another user's personal repos (hence a classic PAT for the bot):
  from memory of GitHub's docs, not fetched today.
- Whether collaborators on a personal repo can approve deployments only when listed as reviewers, and
  whether the bot can delete artifacts with write access (`rc_fetch.py --cleanup`): trial T9 / step 4.
- Everything listed as trial checks T0, T5, T6, T7, T8, T12 (immutability on private repos,
  cross-repo `GITHUB_TOKEN`, skipped env job asks nobody, code-owner review with 0 approvals,
  settings readable without admin, HEAD counting, digest format).
- Azure Trusted Signing availability to individuals in Poland; SignPath form fields; whether the
  goggles service mode reads as "circumvent security measures".
- Whether weekly `GITHUB_TOKEN` commits count as activity against the 60-day schedule disable.

## Cost notes
- Revision 2026-12-02 (opus agent, ~14 replies): most turns went to long exact-match Edits of whole
  stages; a fixed section split (one heading per stage) would let a stage be replaced by a single Write
  of a small file.
