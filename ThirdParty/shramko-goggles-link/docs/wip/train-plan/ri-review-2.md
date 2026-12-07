REVIEW: HOLD

Second independent review (2026-12-02) of the revised RI plan at `7ea2c02` (`ri-a-ci-build.md`,
`ri-b-site-link.md`, `ri-c-watch-sign.md`, `ri-d-trial-run.md`, `00-common.md` "Line RI" incl. "Owner's
hands for RI" and "Accepted residuals of RI"), against `ri-review.md` and `ri-review-response.md`.
The revision closes most of the first review in the plan text itself. It also adds a machine account
whose write access to the downloads repo opens a path to publication that never reaches the owner. That
path is the new blocker.

## Old findings

| Id | Status | Where it is (or is not) in the plan text |
|---|---|---|
| B1 | partly | `ri-d-trial-run.md` rehearses the chain on throwaway repos (T1-T12), and no real tag is used. But the private trial-downloads option cannot carry environments on GitHub Free (N4). T8 measures nothing in a bot-owned fork (N4). `rc_fetch.py --cleanup` is not one of the checks. |
| M1 | resolved | ri-a stage 2: "`workflow_dispatch` WITHOUT inputs ... `gh workflow run release-windows.yml --ref v<version>`", `rc_guard.py` checks `GITHUB_REF` and ancestry, `fetch-depth: 0`, `test_rc_guard.py`, trial T2. |
| M2 | resolved | ri-a stage 2 has three jobs: `build` (no env), `sign` (env `sign`, `if: vars.SIGNING`), `attest` (only job with `id-token`). Stage 5.3 adds env `publish` with a reviewer. Both are asserted in tests. |
| M3 | partly | Bot token and alerts (ri-c 1f), plus a second watcher (ri-c 2) and R4. But the bot token now has, in the downloads repo, the power the first review feared from the owner token (N1). The alerts are `notice`, so a forged release looks routine (N8). |
| M4 | resolved | ri-a stage 3 "Accounts": bot opens PRs, owner approves as code owner, T7 with fallback, R3 default. The gap on non-build paths is new finding N2. |
| M5 | resolved | ri-a stage 3: `check_repo_settings.py --profile main|downloads`, run daily in the watcher (ri-c 1f). A release that is not immutable gives `fail`. |
| M6 | partly | VERIFY.md and README rules plus `test_verify_doc.py` (ri-a stage 7): resolved. The rollback text in ri-b stage 6 and R1 claims rollback "caps it at the versions published so far", which is false while `publish.yml` keeps publishing every version (N6). |
| M7 | resolved | ri-c 1c and ri-b stage 5: tools fetch only through `/dl/`, leakage subtracts all server starts and tool downloads, HEAD counting is T12. |
| M8 | resolved | ri-c stage 3 has a "Reputation" paragraph and the no-dependency fallback. ri-b stage 4 puts the privacy sentence and the policy link before the form. |
| m1 | resolved | 00-common H6/H7: 1 click unsigned, 3 signed. |
| m2 | resolved | ri-c stage 1: laptop entries skip the release lookup; fixture in Ready; trial T11. |
| m3 | resolved | ri-b stage 5: test leads purged after 7 days, kept out of the CSV. |
| m4 | resolved | ri-a stage 2: no `actions/cache`, no `cache:`, asserted. |
| m5 | resolved | ri-a stage 2: `SOURCE_DATE_EPOCH` and `PYTHONHASHSEED=0` on every run, asserted. |
| m6 | resolved | ri-a stage 5.3: `MAIN_ACTIONS_READ` is the default; `GITHUB_TOKEN` only if T5 proves it works. |
| m7 | resolved | ri-b stage 2 `--check` against REST metadata; stage 7 has night deploy and server copies kept 30 days. |

Count: 13 resolved, 3 partly, 0 not resolved.

## New findings

### Blocker

N1. A stolen bot token publishes to the downloads repo without the owner's click.
- Where: ri-a stage 3, "downloads repo: ... ruleset on `main`: no force push, no deletion (no PR
  requirement ...)", "collaborators: only the bot". Same stage, bot token "classic PAT `repo` + `workflow`".
  Threat model rows "Stolen token / the agents' token (bot)": "publication still needs the owner's
  click". Row "Published file": "A NEW release with a new tag is possible only through `publish.yml`
  with the owner's click, or with an owner token".
- What goes wrong. The bot is a write collaborator on the downloads repo, `main` there needs no PR, and
  its token has the `workflow` scope. With that token alone a thief can do each of the following:
  (a) Push an edited `.github/workflows/publish.yml` that drops `environment: publish`, or names a new
  environment. "Anyone who can edit workflows can create an environment through a workflow file"; the
  new environment has no reviewer. The job then publishes any bytes with `GITHUB_TOKEN contents: write`,
  and no owner click is involved.
  (b) Skip the workflow and create the release directly: collaborators can "Create and edit releases".
  The tag ruleset `*-v*` blocks update and delete only, not creation.
  (c) Commit an `official.json` entry for that release. T3's "Verify this copy" (contract 16) then calls a
  repacked exe "Official copy", and the lead's next `set_release.py --from-official` accepts it, because
  it is immutable and its digest matches the forged entry.
  (d) Edit `watch/**` in the same push, so the GitHub watcher runs the new code and stays quiet.
  Only the laptop watcher is left, and it runs on the same machine the token is stolen from (N3).
- What to change. The bot gets NO write access to the downloads repo. The downloads repo has no write
  collaborator at all; its `main` ruleset requires a PR plus code-owner review by `@AndriiShramko` on
  `.github/**`, `watch/**`, `scripts/**`, `official.json`; and it has a tag ruleset "Restrict creations"
  on `*-v*`. Who may bypass that ruleset on a personal-account repo is not documented: try it in the
  trial. Trigger publication in one of two ways, and count the owner's click:
  - The owner presses "Run workflow" on `publish.yml`. In this case set "Prevent self-review" OFF on
    `publish`, or drop the reviewer, since the run itself is the click.
  - Or `publish.yml` runs with no inputs from a request file `release/request-<version>.json` in the main
    repo, made a code-owner path, so the owner's PR approval is the click.
  Rewrite both threat-model rows and add the case to T9/T11 as a negative check: a bot push to the trial
  downloads repo's `publish.yml` is refused.

### Major

N2. A tag on an unmerged commit gets a valid-looking attestation.
- Where: ri-a stage 3, tag ruleset "creation allowed to writers (a tag alone publishes nothing:
  `rc_guard.py` demands a commit in `main` ...)". Threat model row "Workflow file": "a rebuild runs the
  workflow file of the tag ... attestation pins the signer workflow path". Stage 5.3 `publish_check.py`.
- What goes wrong. The bot (or a thief holding its token) pushes a branch whose `release-windows.yml` has
  `rc_guard` removed, then tags that commit `v9.9.9`. The tag push runs the tag's own workflow file. Its
  `attest` job signs any bytes with signer workflow `.github/workflows/release-windows.yml` and source ref
  `refs/tags/v9.9.9`, which is exactly what `--signer-workflow` and `--source-ref` check. Env `sign`
  ("limited to tags `v*`") also accepts this tag. The guard lives inside the file the attacker controls.
- What to change.
  - `publish_check.py` reads the attested source commit (`sourceRepositoryDigest`) and refuses unless the
    compare API shows it is an ancestor of `MAIN_REPO`'s `main`.
  - `release-windows.yml` at that commit must equal the file on `main` (blob SHA).
  - Tag ruleset `v*`: "Restrict creations" (bypass: owner) if trial shows it works on a personal repo;
    else say plainly that the publish-side check is the only guard.
  - Watcher: a new `v*` tag whose commit is not in `main` gives `fail`, not `notice`.

N3. The bot and the owner do not form two trust domains on one laptop.
- Where: ri-a stage 3 "The owner approves in his own browser only; agents never click an approval, even
  where they could reach his session". 00-common "Owner's hands" preamble, R4. ri-c stage 2 "Second
  watcher ... the lead's laptop".
- What goes wrong. The agents run on the laptop and drive its Chrome, which holds the owner's logged-in
  GitHub session, through Chrome and computer-use tools. The bot token sits in the vault on the same
  machine, and so does the "outside GitHub" watcher. "Agents never click" is a rule agents follow, not a
  control: one prompt-injected agent holds the bot token, the owner session and the second watcher
  together. R4 states this residual but does not count it. Meanwhile the threat model says "Not covered
  silently: nothing".
- What to change. Owner approvals (H6/H7/H8) are made on GitHub Mobile or in a browser profile no agent
  drives. The agent-driven Chrome profile is logged out of github.com (one owner action, listed in H2).
  The second watcher runs outside the agents' laptop: the owner's other PC, or a free cron on another
  host with its own copy. R4 and the threat-model row say which machine holds what.

N4. Two trial checks cannot test what they claim.
- Where: `ri-d-trial-run.md` table, "`ggl-downloads-trial` ... private if GitHub offers release
  immutability on private repos (check T0)"; T8; T9; T10.
- What goes wrong.
  - On GitHub Free, "Users with GitHub Free plans can only configure environments for public
    repositories", and required reviewers and environment secrets are public-repo only. A private trial
    downloads repo of the free bot account has no env `publish`, no reviewer and no `MAIN_ACTIONS_READ`
    secret, so T5, T9 and T10 cannot run as written.
  - T8 runs `check_repo_settings.py` with the bot token on a fork the bot OWNS, so every admin endpoint
    reads fine. The `unreadable` list written into `SETTINGS.md` will be empty and wrong for the real
    repos, where the bot is a write collaborator.
- What to change.
  - Make the trial downloads repo always public and drop T0, or keep T0 only as information. Delete the
    repo the same day; that is already written.
  - Run T8 with the bot token against the REAL main and downloads repos. The calls are read-only, and
    that matches the conditions of the real release.
  - Add `rc_fetch.py --cleanup` with the bot token to T9.
  - Add a line saying Actions must be enabled on the bot's fork, because forks start with workflows
    disabled (not verified on the docs today, see below).

N5. The R3 default deadlocks every release.
- Where: ri-a stage 3 env `sign`/`publish` "Prevent self-review ON"; R3 "agents use the owner's account";
  ri-d "Without a bot account ... under the owner's account".
- What goes wrong. Without the bot, the owner's token pushes every tag and dispatches every
  `publish.yml`. With prevent self-review ON, "users who initiate a deployment cannot approve the
  deployment job", so no release can ever be approved. The same happens when the owner presses
  "Re-run" on a failed job: he becomes the one who triggered the run.
- What to change. `SETTINGS.md` and R3: under R3, prevent self-review is OFF on both environments, and
  the residual says so. Add one line: re-runs are started by the bot (`gh run rerun`), never by the owner.

N6. Rollback cannot do what R1 promises.
- Where: ri-b stage 6 "it stops NEW versions from going to GitHub ... it caps it at the versions published
  so far"; 00-common R1 "the lead flips new versions back to server delivery".
- What goes wrong. Rollback only changes the site's delivery. ri-a stage 5 still publishes every new
  version as a public immutable release, and layers 2, 5 and 7 depend on that. So the leak goes on for
  every new version, and the threshold leads to an action that does not reduce the measured leakage.
- What to change. Pick one and write it down in R1 and ri-b stage 6:
  - (a) After rollback, new versions are not published in the public downloads repo. Attestation stays in
    the main repo; `official.json` gets hash-only entries; layer 7 answers by hash; immutability is lost
    for them.
  - (b) Rollback does not reduce the leak, and the owner is told that the threshold only reports.
  Either way, tell the owner the cost in one line before the switch (step 5), because R1 is his accepted
  residual.

N7. The "Owner's hands" list misses admin-only and owner-only steps.
- Where: 00-common "Owner's hands for RI" (H1-H9), release order step 2 "the last use of admin rights by
  an agent", step 7 "`SIGNING=on`".
- What goes wrong. After H2 only the owner holds admin rights, yet these steps need admin or his login
  and appear nowhere in the list:
  - Set the repo variable `SIGNING=on` and put the `SIGNPATH_API_TOKEN` secret into env `sign`
    (step 7).
  - Every year when the bot's tokens are renewed: paste the new read-only token into the
    `MAIN_ACTIONS_READ` environment secret of the downloads repo, and update the agents' `gh`.
  - Give the bot token `delete_repo` "only for this stage" (ri-d). This means editing or creating a
    token while logged in as the bot, which needs the bot's MFA in the owner's app.
  - Create the Workspace alias for the bot's e-mail. This needs admin.google.com, which needs the
    owner's password and phone.
  - Any later change of settings, CODEOWNERS bypass or variable (`MAIN_REPO`).
  - The logout step of N3 and the publish trigger of N1.
  H2 "revoke the admin token" may in practice be the "GitHub CLI" OAuth authorization, which removes
  `gh` on the owner's other PC as well.
- What to change. Add these as H-lines with counts (once / yearly / per signing switch). Recount
  "Per release" after N1, which may turn the click into "Run workflow" or a PR approval.

N8. Alerts let a silent replacement pass as routine.
- Where: ri-c 1f "Alert class `notice` (one Telegram line, no failure) on: a new release ...; a new `v*`
  tag or `release-windows.yml` run".
- What goes wrong. A forged release (N1b), a tag on an unmerged commit (N2) and a legitimate release all
  produce the same `notice` line, the same line the owner sees at every release. A merge to the main
  repo's `main` that changes the shipped program's source (any non-build path: 0 approvals, bot merges,
  "code-owner review on `main`" in the "Source" row covers build paths only) produces no alert at all.
- What to change. A new release is `ok` only if:
  - it was created by a `publish.yml` run, and that run's `publish` deployment was approved by
    `AndriiShramko` (deployments API / `GET .../runs/{id}/approvals`); and
  - its source commit is in `main`.
  Anything else is `fail`. A merge to main without the lead's sign-off line in the PR body gives
  `notice`. Correct the "Source" row: non-build source changes need no owner approval.

### Minor

n1. ri-c 1f checks the main repo's tags, runs and settings with the downloads repo's `GITHUB_TOKEN`. The
    docs say "The token's permissions are limited to the repository that contains your workflow". Reads
    of another public repo through that token are not documented. Add this to T11, with an
    unauthenticated fallback whose rate limit is stated.
n2. The laptop watcher "needs no GitHub token". Several settings endpoints (environments, rulesets,
    immutability) may refuse unauthenticated calls, so its settings check would read `unreadable`
    rather than `ok`. Say so in ri-c stage 2.
n3. ri-a "External facts" says pending deployments can be approved through REST "by any listed reviewer's
    token". The REST page says: "Required reviewers with read access to the repository contents and
    deployments can use this endpoint". Classic tokens need `repo`; fine-grained tokens are not stated.
    Correct the wording and cite docs.github.com/en/rest/actions/workflow-runs.
n4. The trial copies the downloads repo, but the first real `publish.yml` run in the real repo still uses
    a never-run combination of environment, variables (`MAIN_REPO` default) and secrets. Before the first
    real dispatch, add a dry dispatch on the real repo that stops after `publish_check.py`; the owner
    cancels it, or it fails on a missing input.
n5. ri-d "The owner is added as a collaborator to both" trial repos: T7 needs the owner to have write
    access on the fork to act as code owner. Say "write".
n6. The response table cites "from memory" for the fine-grained PAT limit. It is now confirmed (below);
    put the citation in ri-a stage 3.

## Checked and sound

- B1's core: no real `v*` tag and no real immutable release is spent before the trial (live gate 0,
  release order step 4).
- Fixed decisions of the owner hold in the text: the e-mail form is mandatory (ri-b stages 3-4, tests
  require `required` and no link before the form); the main repo's Releases carry no binaries (ri-a
  "Fixed", stage 7 test bans `/releases/download/` in README); the owner's part is a single list with
  counts (incomplete: N7).
- Facts verified against docs.github.com today:
  - Deployment tag rules match `GITHUB_REF`; with prevent self-review, "users who initiate a deployment
    cannot approve the deployment job"; on Free, required reviewers and environment secrets exist only
    on public repos (actions/reference/workflows-and-actions/deployments-and-environments;
    actions/how-tos/deploy/configure-and-manage-deployments/manage-environments). This matches the plan
    for the public real repos.
  - Immutable releases: assets are protected from modification and deletion, and the tag is locked while
    the release exists. Title and notes stay editable. A deleted release's tag name cannot be reused,
    even after the repo is recreated. A release attestation is generated. Immutability applies only to
    future releases (code-security/.../immutable-releases; .../prevent-release-changes).
  - Fine-grained PATs cannot "contribute to repositories where the user is an outside or repository
    collaborator", and classic tokens are the only type with write access to public repos you don't own.
    So the choice of a classic PAT for the bot is factually right
    (authentication/.../managing-your-personal-access-tokens). Its breadth is the problem (N1).
  - Machine account: "You may maintain no more than one free machine account in addition to your free
    Personal Account" (site-policy/github-terms/github-terms-of-service).
  - Collaborators on a personal repo can push, merge, act as code owner and "Create and edit releases";
    the owner alone manages settings (account-and-profile/reference/permission-levels-for-a-personal-account-repository).
    This is the basis of N1.
  - Only owner/admin can configure environments, but anyone who can edit workflows can create one from a
    workflow file (manage-environments). This is the basis of N1a.
  - `GITHUB_TOKEN`: "limited to the repository that contains your workflow"
    (actions/concepts/security/github_token). This supports m6's choice of `MAIN_ACTIONS_READ` as the
    default.
  - Rulesets have "Restrict creations" for tags, matching the pattern, for those with bypass
    (repositories/.../available-rules-for-rulesets).
- Contract names are consistent across files: jobs `build` / `sign` / `attest`; envs `sign` / `publish`;
  artifact `rc-windows-<version>-<run>`; tag `<platform>-v<version>`; `official.json` schema; threshold
  28 days / 50 % / 100 in ri-b stage 6 and R1; T1-T11 vs T12 gating in ri-a live gate 0, ri-d Ready and
  release order steps 4-5.

## Not verified

- Immutable releases on private repositories, and on which plans: the docs pages do not say (T0 asks; N4
  makes it moot).
- Whether "Require review from Code Owners" applies when the required approval count is 0: neither the
  rulesets page nor the protected-branches page says (T7 is right to test it).
- Who can be on a ruleset bypass list of a personal-account repo (owner role, GitHub Actions, deploy
  keys): not stated for user-owned repos.
- Whether a HEAD request raises `download_count`: not documented (rest/releases/assets lists the field
  only). The `digest` format is not documented ("string or null").
- Whether `GITHUB_TOKEN` can read another public repo through REST, and whether it can download another
  repo's artifacts: not documented beyond "limited to the repository".
- Whether prevent self-review exists on Free public repos as a separate note: the docs give no plan note
  for it beyond the required-reviewer availability.
- Whether forks start with Actions disabled (from general knowledge, not fetched).
- Where the "vault's sensitive-data note" with the bot token is stored, and whether it is in git.
