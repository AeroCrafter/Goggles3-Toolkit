> SUPERSEDED 02.12.2026 by ri-min.md: kept for history, not a plan

# RI-A release integrity: build from `main` in GitHub Actions, publish only after the owner's click

Line RI ("release integrity") protects the ready-made installer from being swapped. Lanes:
`ri-a-ci-build` (this file: build, publication, official record, threat model), `ri-b-site-link`
(site hands out a short-lived GitHub link after the form), `ri-c-watch-sign` (watchdog in its own
repo, SignPath, server audit, layer 7 for T3), `ri-d-trial-run` (rehearsal on public throwaway repos
plus one probe of the private files repo). Read `00-common.md` "Owner's hands for RI" and "Accepted
residuals of RI" first.

Revision 3 (2026-12-02) is a redesign by the lead's rules П1-П7 (vault note "Shramko Goggles Link —
ТЗ 01.12, требования и линии", entry 02.12 08:05), not a list of fixes; the answer to both reviews is
`ri-rev3-response.md`. The public downloads repository of revisions 1-2 is gone: no ready installer is
ever publicly reachable.

Fixed by the owner, not reopened: the e-mail form before download is mandatory; the main repo's
GitHub Releases carry no ready binaries; the site lets the user pick a version and past versions stay
available (R39); 1.3.0 ships by today's scheme; RI starts after 1.3.0 is merged into `main`.

Branch `ri-a-ci-build` from `main` after 1.3.0 (worktree `C:/dev/ggl-wt/ri-a`).

## Names used by every RI file (amends contracts 15-18 of `00-common.md`, see the end of this file)

| Name | What |
|---|---|
| MAIN | `AndriiShramko/shramko-goggles-link`, public. Holds the source, both workflows, environments `sign` and `publish`, the attestations and the official record. |
| FILES | `AndriiShramko/shramko-goggles-link-files`, PRIVATE, no collaborators, no workflows, one README commit. Holds one release per published version: tag `<platform>-v<version>`, one asset `ShramkoGogglesLink-Setup-<version>.exe`. |
| WATCH | `AndriiShramko/shramko-goggles-link-watch`, public, no collaborators. Holds only the watchdog (ri-c). |
| `release-windows.yml` | MAIN workflow, jobs `build` and `sign` (the job that makes the final bytes attests and encrypts them). |
| `publish.yml` | MAIN workflow, one job `publish` in environment `publish`. |
| `FILES_WRITE` | owner's fine-grained token, only repository FILES, permission Contents read and write. Secret of environment `publish` in MAIN, nowhere else. |
| `FILES_READ` | owner's fine-grained token, only repository FILES, permission Contents read. On the site server (ri-b) and in the lead's vault note (for `set_release.py`). |
| `RC_AGE_KEY` | private age key that decrypts candidates. Secret of environment `publish`; a second key for the lead's laptop sits in the vault's sensitive-data note. Public halves in `packaging/release/rc-recipients.txt`. |
| bot | machine user `shramko-ggl-bot`, write collaborator on MAIN only. No access to FILES or WATCH. |

## External facts (fetched 2026-12-02; anything not listed here is a numbered trial check in `ri-d-trial-run.md`)

- F1. `workflow_dispatch`: "This event will only trigger a workflow run if the workflow file exists on
  the default branch"; `GITHUB_REF` is the "Branch or tag that received dispatch"
  (docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows). That a
  dispatch on `main` runs the workflow file as it is on `main` is trial check T1/T2.
- F2. Environments: "a job cannot access environment secrets until one of the required reviewers
  approves it"; "Use deployment branches and tags to restrict which branches and tags can deploy to the
  environment"; with prevent self-review "users who initiate a deployment cannot approve the deployment
  job, even if they are a required reviewer"; "If you are using GitHub Free, environment secrets are only
  available in public repositories"
  (docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments). Hence every
  environment lives in the public MAIN; FILES (private) needs none.
- F3. `run-name` "can include expressions and can reference the github and inputs contexts"
  (docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax). The approval page then
  shows version and hash.
- F4. Attestations: binaries need `id-token: write`, `contents: read`, `attestations: write`
  (docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations);
  public repos use "the Sigstore Public Good Instance"; an attestation records "The repository,
  organization, environment, commit SHA, and triggering event"
  (docs.github.com/en/actions/concepts/security/artifact-attestations). `gh attestation verify` flags
  `--signer-workflow` ("the workflow that signed the attestation matches"), `--cert-identity` ("the
  certificate's SubjectAlternativeName matches the provided value exactly"), `--source-ref`,
  `--deny-self-hosted-runners` (cli.github.com/manual/gh_attestation_verify, GitHub's official CLI
  manual). That the SAN carries `@refs/heads/main` for a run dispatched on `main` is trial check T3.
- F5. "GitHub CLI is preinstalled on all GitHub-hosted runners"
  (docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-github-cli).
- F6. Artifacts: "Read access to the repository is required" to download them; default retention 90 days
  (docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts). On a public repo
  read access is everyone's, so a candidate artifact must be encrypted (П1).
- F7. Fine-grained tokens: "Each token can be further limited to only access specific repositories";
  "Infinite lifetimes are allowed but may be blocked by a maximum lifetime policy"; they cannot be used
  "to contribute to repositories where the user is an outside" collaborator, and "Only personal access
  tokens (classic) have write access for public repositories" the user does not own
  (docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens).
  So the bot needs a classic token on MAIN; the owner's tokens for FILES are fine-grained.
- F8. Permissions per endpoint (docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens):
  get a release asset = Contents read; create a release = Contents write; review pending deployments =
  Deployments write; read run approvals = Actions read; read attestations = Attestations read.
- F9. Release asset download with `Accept: application/octet-stream`: "The API will either redirect the
  client to the location, or stream it directly if possible"; "API clients should handle both a 200 or
  302 response"; `download_count` and `digest` ("string or null") are listed without description; the
  lifetime of the redirect URL is not stated (docs.github.com/en/rest/releases/assets). Hence trial
  probe TP1-TP4 and design A as the written fallback (ri-b).
- F10. Immutable releases: assets protected, tag locked while the release exists, a release attestation
  is generated, title and notes stay editable, applies to future releases only
  (docs.github.com/en/code-security/supply-chain-security/understanding-your-software-supply-chain/immutable-releases;
  .../how-tos/secure-your-supply-chain/establish-provenance-and-integrity/prevent-release-changes).
  Whether it exists on private repos is not documented; RI does not rely on it for FILES.
- F11. Collaborators on a personal repo can push, merge and "Create and edit releases"; only the owner
  manages settings (docs.github.com/en/account-and-profile/reference/permission-levels-for-a-personal-account-repository,
  verified by `ri-review-2.md`). Hence the bot can make a release in MAIN; the design makes such a
  release worthless and loud (stage 5, ri-c).
- F12. REST rate limits: unauthenticated 60 per hour per IP; personal token 5,000 per hour;
  `GITHUB_TOKEN` 1,000 per hour per repository
  (docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api).
- F13. SignPath OSS: the unsigned file must first be uploaded as a workflow artifact, GitHub-hosted
  runners only (docs.signpath.io/trusted-build-systems/github; signpath.org/terms). This clashes with П1
  (stage 4).

## Stages

1. **Pinned inputs** (by spec, unchanged in substance). `packaging/windows/deps.lock` (JSON: per input
   `url`, `sha256` of the download, `files` with the SHA-256 of each extracted file): ffmpeg 9.1
   essentials whose `ffmpeg.exe` is `ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07`
   (stop and write in Status if no archive yields it); platform-tools `platform-tools_r<ver>-win.zip`
   with hashes of `adb.exe`, `AdbWinApi.dll`, `AdbWinUsbApi.dll`; the `age` Windows binary (release
   zip of FiloSottile/age at a fixed version, hash pinned) for stage 2; Python exact version through
   `actions/setup-python` pinned by SHA (recorded, not hash-pinned). `requirements-build.txt` with
   `--hash=sha256:` for every wheel, `pip install --require-hashes --no-deps --only-binary :all:`.
   libusb is not bundled. `scripts/fetch_deps.py` downloads, checks, extracts only listed files, checks
   `goggles-mods/dist` against `SHA256SUMS.txt`; exit 1 on any mismatch with nothing half extracted.
   Ready: `tests/test_deps_lock.py` (64-hex hashes; flipped byte in a fake archive -> 1 and empty
   `deps/`; flipped or extra file in `dist/` -> 1; no `libusb*` in the spec's binaries; `age` entry
   present).
2. **Build workflow** (think). `.github/workflows/release-windows.yml`:
   - Trigger: `workflow_dispatch` only, one input `version` (string). No `push`, no `pull_request*`,
     no `workflow_run`. The bot dispatches it ON `main`: `gh workflow run release-windows.yml --ref
     main -f version=1.4.0`. The workflow file that runs is `main`'s (F1, T1).
   - First step `scripts/rc_guard.py` (in the file from `main`, so the guard is not in an attacker's
     hands): refuses unless `GITHUB_REF == refs/heads/main`, `version` matches `^\d+\.\d+\.\d+$`, tag
     `v<version>` exists, the tag's commit is an ancestor of `origin/main` (`fetch-depth: 0`), and
     `__version__` at that commit equals `version`. Then it checks out the tag's commit for the build
     (`persist-credentials: false`).
   - `runs-on: windows-2022`; top-level `permissions: {}`; every `uses:` pinned to a 40-hex SHA; no
     `actions/cache`, no `cache:`; `SOURCE_DATE_EPOCH` = tag commit time, `PYTHONHASHSEED=0`.
   - Rule: the job that produces the FINAL bytes attests them and encrypts them; no other job holds
     `id-token: write`. Two jobs:
   - Job `build` (no environment, no secret; `contents: read`, and `id-token: write` +
     `attestations: write` only for its "seal" steps, which run `if: vars.SIGNING != 'on'`):
     setup-python -> `pip install --require-hashes` -> `fetch_deps.py` -> `build_onefile.ps1
     -DepsDir` -> `--version`, `--selfcheck` -> G1, G3, G4 -> SHA-256 -> seal (signing off): attest
     the exe (provenance, F4), write `rc-manifest.json` (version, platform `windows-x64`, name, bytes,
     sha256, tag commit, run id, signed, signer), encrypt exe + manifest with `age -R
     packaging/release/rc-recipients.txt` into `rc.age`, upload artifact
     `rc-windows-<version>-<run_number>` = `rc.age` + a plain copy of `rc-manifest.json` (hash only, no
     binary), retention 7 days. Job summary: name, bytes, SHA-256, signed yes/no, attestation URL.
     Unencrypted program bytes never leave the runner while signing is off (П1).
   - Job `sign` (environment `sign`, `needs: build`, `if: vars.SIGNING == 'on'`): stage 4; it does the
     same seal steps on the signed exe.
   - No release, no upload anywhere else, no secret except `SIGNPATH_API_TOKEN` in `sign`.
   Ready: `tests/test_workflow_rules.py` (shared with m-a: whoever lands first creates it):
   `release-windows.yml` has only `workflow_dispatch` with input `version`; pinned SHAs; top-level
   `permissions: {}`; `id-token: write` only in `build` (seal steps gated by `SIGNING != 'on'`) and
   `sign`; every `actions/upload-artifact` path
   is `*.age` or `rc-manifest.json`; no `actions/cache`/`cache:`; `runs-on` never `self-hosted`;
   `SOURCE_DATE_EPOCH`, `PYTHONHASHSEED` set; no workflow in the repo has `push: tags`,
   `pull_request_target` or `workflow_run`. `tests/test_rc_guard.py`: ref `refs/tags/v1.4.0` -> 1;
   branch other than `main` -> 1; tag missing -> 1; tag commit not in `main` -> 1; `__version__`
   mismatch -> 1; good -> 0.
3. **Who may change, approve and publish** (by spec; settings are the lead's checklist in
   `docs/release/SETTINGS.md`, files are the lane's).
   Why a machine account stays (П5): code-owner review needs a PR author other than the owner (the
   owner cannot approve his own PR; whether "require review from Code Owners" works with 0 approvals is
   T7), and an agent token carrying the owner's identity would carry his reviewer and admin identity
   too; a fine-grained owner token without Administration and Deployments permissions (F8) would
   remove approval and settings, but whether it still bypasses rulesets as the owner is not documented.
   So agents use the bot: classic token `repo` + `workflow` (F7: the only kind that writes to another
   user's public repo), write collaborator on MAIN only. It has no access to FILES or WATCH (П5:
   no write where the files live). It opens and merges PRs, pushes `v*` tags, dispatches both
   workflows, re-runs failed jobs (`gh run rerun`; the owner never presses Re-run, N5).
   MAIN settings (`SETTINGS.md`, one reason per line):
   - Ruleset on `main`: PR required, approvals 0, require review from Code Owners (fallback after T7:
     approvals 1), no force push, no deletion, bypass list empty.
   - CODEOWNERS `@AndriiShramko` on `.github/**`, `packaging/**`, `scripts/build_onefile.ps1`,
     `scripts/fetch_deps.py`, `scripts/rc_*.py`, `scripts/publish_check.py`, `goggles-mods/dist/**`,
     `docs/release/**`, `.github/CODEOWNERS`. G6 (`scan_injection.py`) flags these paths as a hard
     notice needing the lead's sign-off line.
   - Tag ruleset `v*`: no update, no deletion (creation stays with writers: a tag alone builds nothing,
     stage 2).
   - Release immutability on (F10): a MAIN release's tag cannot move.
   - Actions: "allow GitHub Actions to create and approve pull requests" off; fork PR workflows need
     approval for all outside contributors.
   - Environment `sign`: reviewer `AndriiShramko`, prevent self-review on, deployment branch `main`
     only, secret `SIGNPATH_API_TOKEN`. Environment `publish`: reviewer `AndriiShramko`, prevent
     self-review on, deployment branch `main` only, secrets `FILES_WRITE`, `RC_AGE_KEY`. A workflow on
     any other branch cannot deploy to them (F2); an environment created from a branch's workflow file
     has no secrets.
   - Variables: `SIGNING` (`off` by default), `FILES_REPO` (default `AndriiShramko/shramko-goggles-link-files`;
     the trial sets its own).
   FILES settings: private; no collaborators; Actions disabled; no deploy keys; release immutability on
   if offered (T-information only). Its state is proven by behaviour, not read (ri-c: every byte the
   site serves must match an owner-approved publish attestation).
   Under R3 (no bot): agents use an owner fine-grained token on MAIN without Administration,
   Deployments, Environments or Secrets permissions; prevent self-review is OFF on both environments
   (else nothing can ever be approved, N5); code-owner review cannot apply; R3 says so.
   Ready: `scripts/check_repo_settings.py --repo <owner/name> --profile main|watch` (read-only REST)
   prints `ok` / `MISSING` / `unreadable` per setting; exit 1 on `MISSING`; `unreadable` passes only
   with a named behavioural proof. `tests/test_repo_settings.py` on JSON fixtures. Trial T8 runs it
   with the bot token against the REAL MAIN and records which settings are unreadable.
4. **APPENDIX, NOT IN SCOPE UNTIL THE LEAD REOPENS IT (02.12 D2): signing.** SignPath needs the
   unsigned exe as a plain workflow artifact, which breaks П1, and SignPath approval is not granted;
   `SIGNING` stays `off`, no `sign` job runs, no owner click is spent on it. The text below is kept
   for the day the lead reopens it. (Think; waits for SignPath; off by default.) With `SIGNING=on`: `build` uploads the
   unsigned exe as a workflow artifact (SignPath requires this, F13), `sign` (env `sign`, owner click)
   submits it with `signpath/github-action-submit-signing-request` (pinned SHA, `github-artifact-id`,
   `wait-for-completion: true`), checks `Get-AuthenticodeSignature` = `Valid`, signer `SignPath
   Foundation`, `--version`, `--selfcheck`, deletes the unsigned artifact through the REST API
   (`actions: write` in `sign` only), then seals the signed exe (attest, manifest, `rc.age`, stage 2).
   The unsigned
   artifact is readable by anyone for the minutes between upload and deletion: this breaks П1 and is
   residual R2; signing is switched on only if the lead accepts R2 in writing (else the release stays
   unsigned with attestation, hash, layer 7 and the SmartScreen line). Nothing in RI depends on SignPath.
   Ready: `test_workflow_rules.py` (sign job in env `sign`, `wait-for-completion: true`, the delete step
   follows the submit step, `actions: write` only there); `tests/test_manifest.py` (`signed: true`
   without `signer` refused by `scripts/rc_manifest.py --check`).
5. **G8 on the candidate, then publication after the owner's click** (think).
   1. `scripts/rc_fetch.py --run <id>` (lead's laptop, bot token): downloads the artifact, decrypts
      `rc.age` with the laptop key, checks the manifest hash, runs `gh attestation verify <exe> -R MAIN
      --signer-workflow MAIN/.github/workflows/release-windows.yml --cert-identity
      https://github.com/AndriiShramko/shramko-goggles-link/.github/workflows/release-windows.yml@refs/heads/main
      --deny-self-hosted-runners`, prints `CANDIDATE OK sha256=<hex>`. The decrypted exe stays in
      `installer-out/` on the laptop only.
   2. G8 on that exe (lead, `C:/dev/.goggles-lock`, device rules). Report `docs/wip/g8/<version>.md`
      ends with `G8 PASS sha256=<hex> run=<id>` (a process record, not a security control: the bot
      can write it; what it cannot do is publish without the click).
   3. The bot dispatches `publish.yml` on `main` with inputs `platform` (choice `windows-x64`; m-c adds
      `macos-*`), `version`, `source_run_id`, `sha256`. `run-name: publish ${{ inputs.platform }}
      ${{ inputs.version }} sha256 ${{ inputs.sha256 }} by @${{ github.actor }}` (F3). The lead sends
      the owner one line: version, the first 12 hex of the hash, the run URL. The owner approves
      environment `publish` from his phone (H-list) only if the run name matches that line. Only then
      does the job start and receive `FILES_WRITE` and `RC_AGE_KEY` (F2).
   4. Job `publish` (`permissions: contents: write, actions: read, id-token: write, attestations:
      write`), every step in `scripts/publish_check.py` (unit-tested) or pinned actions:
      a. the source run: workflow path `.github/workflows/release-windows.yml`, `head_branch == main`,
         event `workflow_dispatch`, conclusion `success`, in this repo; else stop;
      b. download artifact `rc-windows-<version>-<run>` of that run (same repo) with
         `actions/download-artifact` (`run-id`, `github-token: ${{ github.token }}`, `actions: read`).
         Whether that works across runs is trial check T9. Fallback if it does not: `publish` becomes
         a last job of `release-windows.yml` itself (same run, `needs: build`/`sign`), waiting for the
         owner's click after G8; everything else in this stage stays. T9 decides; `SETTINGS.md`
         records the outcome;
      c. decrypt with `RC_AGE_KEY`; SHA-256 equals input `sha256`; equals the manifest;
      d. `gh attestation verify` as in 5.1 (identity pinned to `release-windows.yml@refs/heads/main`);
      e. `docs/wip/g8/<version>.md` on `main` carries `G8 PASS sha256=<same>`;
      f. MAIN has no release `v<version>` yet and FILES has no release `<platform>-v<version>` yet;
      g. upload: create release `<platform>-v<version>` in `vars.FILES_REPO` with `FILES_WRITE`
         (Contents write, F8), attach the exe, publish it, read it back: asset name, size and (when not
         null) `digest` equal the hash; else delete that FILES release and fail;
      h. attest the same exe again from this job (provenance; signer workflow `publish.yml`, environment
         `publish`, F4): this second attestation exists only if the owner clicked;
      i. create the MAIN release on the existing tag `v<version>` with `GITHUB_TOKEN`, title
         `Shramko Goggles Link <version>`, NO assets, notes = human text (hash, size, how to verify,
         "download only from the site page after the form", the site URL) and a fenced block
         `official-record` with JSON `{"schema": 1, "platform", "version", "name", "bytes", "sha256",
         "buildRun", "publishRun", "signed", "filesTag"}` (contract 15). The release reads back
         `immutable: true` (F10); else fail loudly (the lead fixes before telling anyone).
      Every published version stays (R39): no workflow or person deletes a FILES or MAIN release. A
      pulled version gets `withdrawn` in `docs/release/official.json` (code-owner path, owner click)
      and a "Withdrawn: <why>" line in the MAIN release notes.
   5. Nothing to clean: the artifact holds only ciphertext and expires in 7 days (`rc_fetch.py
      --cleanup` still deletes it after publication, tidy only).
   Ready: `tests/test_publish_rules.py` on `publish.yml`: only `workflow_dispatch`; the only job has
   `environment: publish`; `run-name` contains `inputs.version` and `inputs.sha256`; pinned SHAs; the
   verify steps come before the upload step; no repo name hard-coded except through `vars.FILES_REPO`
   and `github.repository`; no `actions/cache`. `publish_check.py` on fixtures: run from another
   workflow or branch -> 1; hash != input -> 1; attestation identity from another workflow or ref
   (fixture JSON of `gh attestation verify --format json`) -> 1; no G8 line -> 1; release already
   exists -> 1; all good -> 0.
6. **Laptop vs CI build** (think, a record): `scripts/compare_builds.py` unpacks both archives and
   reports identical / differs / only in one; exe hashes are expected to differ; ffmpeg, adb, DLLs,
   `goggles-mods/dist` and the module list must match. Report `docs/release/compare-<version>.md`;
   `tests/test_compare_builds.py`.
7. **How a person verifies without trusting the site** (by spec, П4). `docs/VERIFY.md`:
   `certutil -hashfile <exe> SHA256`; compare with the hash in the MAIN release `v<version>`
   (https://github.com/AndriiShramko/shramko-goggles-link/releases/tag/v<version>; this page has no
   file to download); `gh attestation verify <exe> -R AndriiShramko/shramko-goggles-link
   --signer-workflow AndriiShramko/shramko-goggles-link/.github/workflows/publish.yml` (proves the
   owner-approved publication) and the same with `release-windows.yml` (proves the build); the
   signature once signing is on; laptop builds 1.2.0 and 1.3.0 by the hashes in
   `docs/release/official.json`; what a mismatch means and where to report it (SECURITY.md). The page
   never names FILES, never gives an asset URL, never suggests trusting the hash shown on the site.
   README "Download" links only the site page and `docs/VERIFY.md`.
   Ready: `tests/test_verify_doc.py`: `certutil -hashfile`, both `gh attestation verify` lines with
   `-R AndriiShramko/shramko-goggles-link`, `/releases/tag/v`, no `shramko-goggles-link-files`, no
   `/releases/download/`; README has no `/releases/download/` and no FILES name.

## Threat model (short; the full per-credential table is in `ri-rev3-response.md`)

| Step | Who could swap what | After RI |
|---|---|---|
| Source | bot or a merged PR | build paths and `docs/release/**` need the owner's code-owner approval; other source merges on the lead's sign-off and the watcher sends a `notice` per merge with the changed files (ri-c). Not covered: a malicious non-build change the lead signs off (R6). |
| Build inputs | compromised download | hash pins. Not covered: the pinned upstream binaries themselves; Python from the tool cache. |
| Build | laptop | GitHub-hosted runner, `main`'s workflow file, tag in `main`, attestation pinned to `release-windows.yml@refs/heads/main`. |
| Tag on an unmerged commit | bot | no workflow triggers on tags; `rc_guard.py` (from `main`) refuses; an attestation made by a branch or tag workflow fails the pinned identity; the watcher raises `ALARM` (ri-c). |
| Candidate | anyone reading MAIN's artifacts | ciphertext only (П1); residual R2 only while signing is on. |
| Publication | bot, any agent | needs the owner's click on `publish` (the only holder of `FILES_WRITE`, the only signer of the publish attestation). |
| Official record | bot editing MAIN release notes | the record counts only together with the publish attestation of the same hash; the watcher, `set_release.py` and layer 7 require both; a mismatch is `ALARM`. |
| Delivery | site server root | can redirect to other bytes; the watcher fetches through the form and compares with the attested hash; users verify on MAIN (П4). Cloaking is R5. |
| User's copy | third-party repack | layer 7 "Verify this copy" (T3) reads MAIN. |

## Contracts amended by this revision (the lead copies them into `00-common.md` "Contracts for RI")

- 15. Official record: for CI builds, the MAIN release `v<version>` with the `official-record` block AND
  a publish attestation of that hash from `publish.yml@refs/heads/main`; for laptop builds and
  withdrawals, `docs/release/official.json` on MAIN `main` (`{"schema": 2, "laptop": [{"platform",
  "version", "name", "bytes", "sha256"}], "withdrawn": [{"platform", "version", "why": {en,pl,uk,ru}}]}`),
  code-owner path.
- 16. Verify this copy: as `ri-c-watch-sign.md` stage 5.
- 17. Windows candidate: artifact `rc-windows-<version>-<run>` = `rc.age` + `rc-manifest.json`; G8 line
  as before; `publish.yml` publishes only that hash after the identity-pinned attestation check.
- 18. FILES addresses: tag `<platform>-v<version>`, asset `ShramkoGogglesLink-Setup-<version>.exe`; no
  public URL exists; the site gets a short-lived URL per download (ri-b).

## Negative control

`neg_control.py --repo C:/dev/shramko-goggles-link --ref <RI base> --files scripts/fetch_deps.py
scripts/rc_guard.py scripts/publish_check.py -- python -X utf8 -m pytest -q tests/test_deps_lock.py
tests/test_rc_guard.py tests/test_publish_rules.py` must print `NEG OK`.

## Live gate items (lead)

0. Trial run `ri-d-trial-run.md` green (T1-T13; T13 decides whether R7 is closed by prevention) and probe TP1-TP6 (on a throwaway private repo, 02.12 D1) decided B or A. No real `v*` tag is
   used for a CI build before that.
1. First real candidate: `CANDIDATE OK`; G8 PASS; owner's click; FILES release exists, MAIN release
   `v<version>` has no assets and reads `immutable: true`; both `gh attestation verify` lines of
   `VERIFY.md` pass on the laptop; a one-byte-changed copy fails them.
2. A dry dispatch of `publish.yml` on the real MAIN for a version that does not exist: the owner rejects
   it (or it stops at check f); proves the real environment, variables and secrets are wired (n4).

## Needs the owner

Only `00-common.md` "Owner's hands for RI".

## Status
- [ ] 1 pinned inputs  - [ ] 2 build workflow  - [ ] 3 settings + bot  - [ ] 4 signing  - [ ] 5 G8 + publish  - [ ] 6 compare  - [ ] 7 VERIFY.md

## Cost notes
