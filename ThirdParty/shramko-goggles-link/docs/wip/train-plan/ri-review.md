REVIEW: HOLD

Independent review (2026-12-02) of `ri-a-ci-build.md`, `ri-b-site-link.md`, `ri-c-watch-sign.md`, with 00-common RI
contracts 11, 15-18 and the vault decision "Защита готовых пакетов от подмены". One blocker; the rest are text
changes. The shape (CI build, attestation, immutable release in a separate repo, server 302, external watchdog) is sound.

## Blocker

B1. ri-a stage 2 "Ready" and "Live gate items" 1: the publish path is never rehearsed before the real release.
- Evidence: the rehearsal is "a throwaway tag `v0.0.0-ri`", but the first step "refuses unless ... `__version__`
  equals the tag", so it stops at step one; `publish.yml` first runs on the real version. Immutable releases are
  permanent: "If you delete the immutable release, you can delete the tag, but you cannot reuse the same tag name"
  (docs.github.com/en/code-security/supply-chain-security/understanding-your-software-supply-chain/immutable-releases),
  and R39 forbids deletion. A wrong asset name, missing `SHA256SUMS` or bad notes burns `windows-x64-v<version>`.
- Change: (a) rehearse in a fork or on a throwaway branch where `__version__` = the test tag; (b) a public test repo
  `shramko-goggles-link-downloads-test` (immutability on) runs the whole chain `publish.yml` -> release ->
  `official.json` -> `watch/check.py` -> `set_release.py --from-official` -> local site redirect; `publish.yml`
  takes its target from `github.repository`, so the same file serves both. New live gate item 0: rehearsal green.

## Major

M1. ri-a stage 2 "`workflow_dispatch` with input `tag`": rebuilds fail as written.
- Evidence: environment tag rules match `GITHUB_REF` (docs.github.com/en/actions/reference/workflows-and-actions/
  deployments-and-environments); a dispatch from `main` has `refs/heads/main`, so env `sign` (tags `v*`) refuses, the
  attestation records `refs/heads/main` and `--source-ref refs/tags/v<version>` in `rc_fetch.py`/`publish.yml` fails;
  the workflow file also comes from `main`, not the tag.
- Change: drop the input; rebuild = `gh workflow run release-windows.yml --ref v<version>`; first step asserts
  `GITHUB_REF == refs/tags/v<__version__>`; ancestry check needs `fetch-depth: 0`.

M2. ri-a stage 3: the lead's decision "environments `sign` and `publish` need a required reviewer" is absent.
- Evidence: "environment `sign` holding `SIGNPATH_API_TOKEN`, deployment limited to tags `v*`": no reviewer; no
  environment on the publish job. A job referencing an environment waits before it starts (same docs page): with
  build and sign in one job the owner approves before anything is built, and while `SIGNING` is off `sign` guards nothing.
- Change: jobs build -> sign (env `sign`, skipped while off) -> attest; env `publish` with reviewer @AndriiShramko
  on the publish job; `check_repo_settings.py` checks both reviewers and "prevent self-review" OFF (sole reviewer).

M3. Threat "stolen maintainer token" (ri-a threat model, rows "Workflow file", "Published file"): one token passes all.
- Evidence: an owner-account token (what agents' `gh` likely uses) can push `v*` tags (admin = ruleset bypass),
  approve pending deployments via REST (`POST /repos/{o}/{r}/actions/runs/{id}/pending_deployments`), dispatch
  `publish.yml`, commit `official.json` and edit `watch/check.py`: truth and watcher share one trust domain. "MFA
  required" protects logins, not issued tokens. Only the SignPath approval is independent, and only once signing is on.
- Change: (a) `check.py` alerts on every new release and every commit to `official.json` or `watch/**` (free);
  (b) the Monday alive message lists current official hashes; (c) agents' token = fine-grained PAT on the two repos
  without Administration/Environments rights; approvals only in the owner's browser. State the residual in the table.

M4. ri-a stage 3 "code-owner review" with a single account.
- Evidence: GitHub does not let an author approve his own PR. If lanes open PRs as AndriiShramko, the ruleset blocks
  every merge, admin bypass becomes routine and layer 1 ("Workflow сборки правит только владелец") is decorative.
- Change: a machine user for agents (also gives M3(c)), or ruleset = PR required, no force push, no deletion, no
  approval count, and say that the G6 hard notice + lead sign-off is the control. Write the choice in `SETTINGS.md`.

M5. 00-common RI order step 2, ri-a stage 3: the downloads repo's settings are never checked.
- Evidence: `SETTINGS.md`/`check_repo_settings.py` cover the main repo only; the downloads repo gets immutability once
  by hand. A force-push of its `main` rewrites `official.json` history; immutability is a toggle an admin can turn off.
- Change: run `check_repo_settings.py` on both repos; downloads repo: immutability on, `main` no force push/no
  deletion, tag ruleset `*-v*`; `check.py` also fails when the repo setting reads off.

M6. Form bypass beyond what the owner accepted (ri-a stage 7, ri-b stage 6, vault "Цена решения").
- Evidence: the owner accepted a repo found only by "те, кто ищет специально". But `docs/VERIFY.md` names the downloads
  repo and README "Download" links it: Facebook -> main repo -> README -> VERIFY -> downloads Releases, no form. The 302
  `Location` exposes a URL whose pattern (contract 18) predicts every future version. Rollback (ri-b stage 6) only
  re-routes the site; under R39 every published asset stays public, so rollback cannot close the leak it measures.
- Change: VERIFY.md uses `certutil` vs the site hash and `gh attestation verify <exe> -R AndriiShramko/shramko-goggles-link
  --signer-workflow ...` (attestations live in the main repo), no downloads-repo name; `gh release verify-asset` only in
  the downloads repo README. ri-b stage 6 says: rollback stops new versions going to GitHub; published ones stay open.

M7. ri-b stage 5 vs ri-c stage 1c: our own tools inflate the leakage count.
- Evidence: the watcher downloads "the newest version per platform ... in full" daily from GitHub, verify-live too:
  ~30+ GitHub downloads per 28 days per platform with no server start, a third of "more than 100" and over 50 % alone
  at low traffic.
- Change: the watcher fetches through the site `/dl/` link (logged as test), or `watch-state.json` counts its own
  downloads and the admin view subtracts them; same for verify-live.

M8. ri-c "External facts": a SignPath condition is missing.
- Evidence: https://signpath.org/terms: for executables "we require a certain verifiable reputation"; the privacy
  terms "must be described on its download page". A form-gated download shows no public counter.
- Change: `signpath-application.md` cites reputation (stars, forks, outside PRs merged, contributors, lead counts,
  posts); ri-b stage 4 puts the privacy sentence and "Code signing policy" link on the page itself.

## Minor

m1. Owner clicks per release: env `sign`, SignPath, env `publish` for one decision. SignPath already "needs manual
    approval"; the lead may drop the `sign` reviewer once SignPath is on (his decision stands until then).
m2. ri-c stage 1: laptop entries 1.2.0/1.3.0 in `official.json` have no tag; `check.py` must skip the release
    lookup for them; add a fixture.
m3. ri-c stage 1b: 96 test leads a day in the lead store; purge test leads after 7 days. `X-Drony-Test` lets a
    cloaking server spot the watcher (admitted).
m4. ri-a stage 2: forbid `actions/cache` and `setup-python cache:` in `release-windows.yml` (tag runs read caches
    written by `main` runs); assert in `test_workflow_rules.py`.
m5. ri-a stage 6: PyInstaller documents `SOURCE_DATE_EPOCH` for the PE timestamp and `PYTHONHASHSEED`
    (pyinstaller.org/en/stable/advanced-topics.html); set both always in CI.
m6. ri-a stage 5: `GITHUB_TOKEN` cross-repo artifact download is unconfirmed; actions/download-artifact README uses a
    PAT "with actions:read permissions on target repo". Make `MAIN_ACTIONS_READ` the default path.
m7. Rollout, user view: links issued in the 30 min before the ri-b deploy die (token now binds the file name), the
    user re-submits the form; a `github` entry with a wrong-but-valid tag gives a GitHub 404. `set_release.py --check`
    must HEAD every `github` URL before deploy; keep the previous server copy 30 days (planned).

## Checked and sound

- Required reviewers exist on public repos on every plan; protection rules hold the job before it starts.
- Immutable releases: assets and tag locked, deletion possible but tag name retired; draft-then-publish advised.
- No `pull_request*` triggers, `permissions: {}`, SHA pins, `persist-credentials: false`: no secret reaches fork PRs.
  Attest after sign names the published bytes. Pull-model publish with hash = G8 hash = attested hash.
- Server no longer holds the file; 302 `Location` checked byte for byte from outside; cloaking admitted.
- No contradiction with the owner's decisions: form mandatory, separate downloads repo, nothing in the main repo's
  Releases, 1.3.0 by today's scheme; the rollback threshold in ri-b stage 6 matches the lead's numbers.

## Not verified

- How agents authenticate to GitHub today (owner token or not): M3/M4 depend on it.
- SignPath apply-form fields; whether the goggles service-mode feature reads as "circumvent security measures".
- Whether weekly `GITHUB_TOKEN` commits count as activity against the 60-day schedule disable.
- Asset `digest` format; whether HEAD requests raise `download_count`.
