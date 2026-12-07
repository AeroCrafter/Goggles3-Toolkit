# RI-min: release integrity, minimal plan (02.12.2026)

Replaces `ri-a-ci-build.md`, `ri-b-site-link.md`, `ri-c-watch-sign.md`, `ri-d-trial-run.md` and
`ri-rev3-response.md` (kept for history). One lane: `ri-min`. Needs nothing from the owner.

## Goal and non-goals

Goal (owner's requirement R38, 01.12): "ready packages are protected from substitution on the server".
Here that means: every published installer is built by GitHub Actions from the release commit and has
a GitHub build attestation; its SHA-256 is public in the release notes; anyone can verify a file; a
scheduled watchdog notices within its period when the site hands out a different file.

Non-goals: protecting the e-mail form from bypass; preventing a substitution on the server (we
detect it); protecting against whoever controls the laptop or its GitHub credential; code signing;
any change to the site, its form, its version list or the owner's browser.

## The owner's words (Andrii, 02.12.2026, translated)

> "No need to go to such trouble about bypassing the e-mail form. Those who want to will find the file
> without it. The form is simply for people who want the most convenient way to get the file. If
> someone finds a way to download bypassing the form, no problem."

> "You ask too much of me: to log in somewhere, make tokens, something else. Do it yourself if you
> need it. And restore everything afterwards so that everything in my browser works as it did. If
> this is just fuss about whether my form can be bypassed, it is unneeded work and a waste of tokens."

## Design (decided by the lead)

1. Tag `v<version>` pushed from the laptop as today -> workflow `release-windows.yml` in the main repo
   builds the installer on a GitHub-hosted Windows runner from that commit, uploads it as a workflow
   artifact and creates a build attestation. Only the built-in `GITHUB_TOKEN`; no new secret,
   token, account, repository or environment.
2. Laptop release chain changes in one place: instead of `scripts/build_onefile.ps1` it runs
   `scripts/fetch_release.py <version>`: download the artifact with the credential the laptop already
   has, `gh attestation verify` (repo + signer workflow + tag), SHA-256, then the unchanged
   `tools/goggles/set_release.py` and `deploy/deploy.sh` of the site repo.
3. SHA-256 goes into `docs/releases/<version>.md` and the GitHub Release notes (still no binaries
   there); `docs/VERIFY.md` explains hash and `gh attestation verify` to a person.
4. `watch-release.yml` (schedule) gets the file as a person does (site form, test header), compares
   its SHA-256 with the attested digest and the release notes; mismatch = failed run + issue. GitHub's
   own e-mail about the failed scheduled run is the alert.

## Entry points on `train-1` (read-only, 02.12)

- `.github/workflows/ci.yml`: gates on push and pull request, `permissions: contents: read`, uses
  `actions/upload-artifact@v4`. The only workflow; no release workflow exists.
- `scripts/build_onefile.ps1`: version from `__version__` in `shramko_goggles_link.py`, output
  `installer-out\onefile-dist\ShramkoGogglesLink-Setup-<version>.exe`; interpreter from `SHRAMKO_PY`.
- `packaging/ShramkoGogglesLink-Setup.spec`: external binaries from env `SHRAMKO_FFMPEG` (ffmpeg.exe,
  GPL build with h264_nvenc + ddagrab) and `SHRAMKO_ADB_DIR` (adb.exe, AdbWinApi.dll,
  AdbWinUsbApi.dll); defaults are laptop paths (`installer-out\dist\...`, `C:\dev\_tools\platform-tools`).
- `goggles-mods/dist/` is committed (with `SHA256SUMS.txt`): CI needs no Android NDK.
- `docs/agent-map.md` row "Installer build"; release notes `docs/releases/<version>.md`.
- Site repo (read-only, not edited here): `tools/goggles/set_release.py` (`measure`, `main`, `--check`),
  `api/goggles-release.json` (version, bytes, sha256, namePattern), `deploy/deploy.sh --sync-files`
  (`read_goggles_release`), `api/server.py` `POST /api/lead` type `goggles` answers
  `{"download": {url, name, version, bytes, sha256, expires}}`, `GET /dl/<file>?t=`; header
  `X-Drony-Test: 1` leads are stored, not announced, hidden in `/admin/` unless `test=1`.

## Stages (one lane `ri-min`, in this order)

### Stage 1, think: CI build with attestation

Files: `.github/workflows/release-windows.yml` (new), `packaging/windows/deps.lock` (new: URL and
SHA-256 of the ffmpeg build, platform-tools zip, pinned Python and `requirements-build.txt`),
`packaging/windows/requirements-build.txt` (new), `scripts/fetch_deps.py` (new: download, check
SHA-256, unpack, print the `SHRAMKO_FFMPEG` / `SHRAMKO_ADB_DIR` values), `tests/test_release_workflow.py`.
The spec and `build_onefile.ps1` stay as they are (env overrides already exist).

Workflow rules: `on: push: tags: ['v*.*.*']`; job permissions `contents: read`, `id-token: write`,
`attestations: write` (F4 of `ri-a-ci-build.md`); refuse unless the tag commit is an ancestor of
`origin/main` and `__version__` equals the tag; `actions/attest-build-provenance` on the exe; artifact
`installer-<version>` holding only the exe.
The "think" part: which ffmpeg build to pin (the laptop's ffmpeg origin is not recorded; it must have
h264_nvenc and ddagrab and match what `p131-c-x264.md` expects) and whether its licence files land
in `packaging/licenses`.

Readiness: test asserts triggers, permissions, the ancestor and version checks, the pinned hashes;
`fetch_deps.py` refuses a file whose SHA-256 differs from `deps.lock`.
Negative control: `fetch_deps.py` on a copy of a dependency with one byte flipped exits non-zero
(test), and `neg_control.py` with the old (absent) workflow fails the workflow test.
Live proof (lead, first use): the next real version tag; the lead runs the G8 smoke test on the CI
file before stage 2 deploys it.

### Stage 2, by spec: laptop chain, release notes, VERIFY.md

Files: `scripts/fetch_release.py` (new), `tests/test_fetch_release.py`, `docs/VERIFY.md` (new),
`docs/agent-map.md` (row "Installer build" points to `fetch_release.py` and states the rule: every
`docs/releases/<version>.md` and its GitHub Release notes carry "SHA-256: <hex>"). The README link to `VERIFY.md` is the lead's
(README "Download" section stays lead-only).

`fetch_release.py <version>`: find the run of `release-windows.yml` for tag `v<version>`; download
artifact `installer-<version>`; run `gh attestation verify <exe> --repo AndriiShramko/shramko-goggles-link
--signer-workflow AndriiShramko/shramko-goggles-link/.github/workflows/release-windows.yml
--source-ref refs/tags/v<version>` (flags: F4); print SHA-256 and the exact next commands
(`set_release.py <exe> <version>` in the site repo, `deploy.sh`, the release-notes line). It never
deploys by itself and never builds. Exit non-zero on any failed check.
`VERIFY.md`: compute SHA-256 (PowerShell `Get-FileHash`), compare with the release notes; then the one
`gh attestation verify` line; what a mismatch means and where to report it. 1.2.0 and 1.3.0 are laptop
builds: hash only, no attestation, said so.

Readiness: test with a fake `gh` (subprocess stub) covers: OK path; attestation fails; hash differs
from the attested one; artifact missing. Negative control: the same test on a file with one byte
flipped must exit non-zero; `neg_control.py` against `train-1` (no `fetch_release.py`) prints NEG OK.

### Stage 3, by spec: watchdog

Files: `.github/workflows/watch-release.yml` (new), `scripts/watch_release.py` (new),
`tests/test_watch_release.py`.

`watch-release.yml`: `schedule` (every 6 hours) and `workflow_dispatch` with input `flip_one_byte`
(dispatch only); permissions `contents: read`, `issues: write`; no secrets beyond `GITHUB_TOKEN`.
`watch_release.py`: POST the site form like the page does (type `goggles`, address
`watchdog@flyreelstudio.eu`-style placeholder agreed with the site lane, header `X-Drony-Test: 1`),
follow `download.url`, hash the bytes; then (a) the hash equals `download.sha256`, (b) `gh attestation
verify` passes with the stage-2 flags for `v<download.version>`, (c) the hash equals the "SHA-256:"
line of release `v<version>` notes. Any failure, or a version with neither attestation nor a known
laptop hash: exit 1 and open (or comment on) one issue titled `RI watchdog: <version> mismatch`.
Laptop-built versions (1.3.0) are checked against the release-notes hash only, until the first CI
release replaces them as current.

Request to the site lane (their file, their edit, not part of this plan): confirm that leads with
`X-Drony-Test: 1` are not counted anywhere the owner reads as a lead or download (admin counts,
`downloads.jsonl` statistics, Telegram), that the form's "too fast"/honeypot rules do not block the
script, and that the per-address rate limit (`lead`: 8 per hour) allows 4 runs a day from GitHub's
runners. If any is not so, the site lane fixes it on its side.

Readiness: tests with a local fake site cover: OK; site answers another hash; attestation missing;
notes line missing. Negative control: `workflow_dispatch` with `flip_one_byte=1` on the live site must
fail the run and open the issue (and GitHub's e-mail arrives); `neg_control.py` against `train-1`
prints NEG OK for the unit test.

## File ownership

| Files | Lane |
|---|---|
| `.github/workflows/release-windows.yml`, `.github/workflows/watch-release.yml`, `packaging/windows/*`, `scripts/fetch_deps.py`, `scripts/fetch_release.py`, `scripts/watch_release.py`, `tests/test_release_workflow.py`, `tests/test_fetch_release.py`, `tests/test_watch_release.py`, `docs/VERIFY.md`, `docs/agent-map.md` row "Installer build" | ri-min |
| Release notes lines "SHA-256:", tags, deploy | lead (as today) |
| Site repo (`api/server.py` test-lead counting, if needed) | site lane, on request |

Shared with m-a later: `.github/workflows/**` and `scripts/scan_injection.py`; m-a rebases on ri-min.

## First-use checks (run on first use, record the answer in this file)

1. `gh` is not logged in on the laptop (`gh auth status` 02.12: "not logged into any GitHub hosts");
   pushes use git's credential helper. Can that credential be handed to `gh` for one process
   (`GH_TOKEN` from `git credential fill`) without changing anything the owner uses? If not: stage 2
   downloads through the REST API with the same credential; if that also fails, see "Left out".
2. Does an artifact download of a public repo need a token at all, and does that credential suffice?
3. How long the workflow artifact stays downloadable (repo default retention): the lead must deploy
   within it; `fetch_release.py` prints the expiry.
4. Can `gh attestation verify` run with only the runner's `GITHUB_TOKEN` (watchdog) and without any
   token on a person's PC (`VERIFY.md` wording depends on it)?
5. Does `actions/attest-build-provenance` record the tag ref so that `--source-ref refs/tags/v<version>`
   matches?
6. Is a scheduled workflow disabled after a period without repository activity? If yes, the date it
   would stop goes into this file and the lead's release checklist.
7. Does the site answer the GitHub runner's POST (rate limit, honeypot timing, geo or bot rules)?
8. Does the CI-built exe pass the lead's G8 smoke test on the goggles (ffmpeg build choice)?

## Accepted residuals

- Detection, not prevention: a substituted file on the server is served until the next watchdog run
  (up to 6 hours) and until the lead reacts to the issue/e-mail.
- Whoever controls the laptop or its GitHub credential can push a tag and get a genuine attestation
  for malicious code, or deploy any file: same as today.
- A server that answers the watchdog honestly and others falsely (cloaking) is caught only by people
  who verify with `VERIFY.md`.
- Unsigned installer (SmartScreen warnings as today).
- 1.2.0 and 1.3.0 have no attestation: hash in the release notes only.

## Left out, and what it would have given

- Owner-approval gate (environment with required reviewer): a release would need his click.
- Machine account for agents: agents without the owner's full credential.
- Separate files repository: files outside the site server, short-lived GitHub links.
- Signing (SignPath or paid certificate): no SmartScreen warning, publisher name in Windows.
- Telegram alerts: faster alert than GitHub's e-mail.
- Rest of the old design (CODEOWNERS gate, `official.json`, encrypted candidates, trial repos, server
  audit): stronger guarantees against a stolen credential, at the cost of owner actions.

## Status

- [x] Plan written 02.12.2026 (this file); older RI files carry the SUPERSEDED banner; `00-common.md`
  RI section points here.
- [ ] Stage 1 (after 1.3.0 is in `main`)
- [ ] Stage 2
- [ ] Stage 3 (needs the site lane's answer to the request above)

## Cost notes

- 02.12 rewrite (~12 replies): most went to locating the build inputs (spec env vars, committed
  `goggles-mods/dist`) and the site's test-lead handling; a one-line "external inputs" note in
  `docs/agent-map.md` would have saved two.
