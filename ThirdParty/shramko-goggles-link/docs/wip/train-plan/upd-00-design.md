# UPD: "a newer version exists" notice, design (written 2026-12-02)

Frame: lead's decisions 1-10 of 02.12 (static file on GitHub's network, once a day, nothing personal, 1.3.1 shows
one calm line and a fixed link, one-click update only after RI, safety flag, staged rollout, optional help line).
Lane file for 1.3.1: `p131-d-update-notice.md`. Code read: `train-1` `9f03be4` (1.3.0). Plan only, no code.

## Endpoint: primary GitHub Pages, fallback jsDelivr

The feed is one file `latest.json` on an orphan branch `update-feed` of `AndriiShramko/shramko-goggles-link`
(only the file and `.nojekyll`; no code, no CI on it). The owner's server never takes part.
- **Primary**: `https://andriishramko.github.io/shramko-goggles-link/latest.json` (Pages, source branch
  `update-feed`, root). Pages is GitHub's CDN for public static content: published site <= 1 GB, **soft bandwidth
  limit 100 GB/month**, soft 10 builds/hour, abuse answered with HTTP 429; no per-IP request quota is published
  ([Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)).
  Load: 300 000 copies x 1 check/day x ~3 KB (body + headers, worst case every answer 200) = ~0.9 GB/day,
  ~27 GB/month; with ETag most answers are 304 (headers only), so far under the 100 GB.
- **Fallback** (only on a network error, 5xx, 429 or an invalid body from the primary):
  `https://cdn.jsdelivr.net/gh/AndriiShramko/shramko-goggles-link@update-feed/latest.json`. Multi-CDN with
  failover; branch files cached **12 hours**; GitHub packages up to 150 MB, files up to 20 MB (repo tree is
  4.2 MB) ([jsDelivr](https://github.com/jsdelivr/jsdelivr)). A fallback notice may be up to 12 h late: fine.
- **Rejected**: `raw.githubusercontent.com` falls under GitHub's unauthenticated per-IP limits since 2025-05-08
  ([changelog](https://github.blog/changelog/2025-05-08-updated-rate-limits-for-unauthenticated-requests/));
  no number is published, users report 429 near 60/h per IP ([discussion](https://github.com/orgs/community/discussions/159123)),
  and many copies behind one office or carrier NAT share an IP. The **Releases API** is 60 requests/hour per IP
  unauthenticated ([REST limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)).
  The `releases/latest` redirect gives only a tag (no safety flag, no rollout, no lines) and is github.com web
  traffic under the same unauthenticated limits.

## File schema 1 (`latest.json`, UTF-8, < 2 KB, refused above 4 KB)

```json
{"schema": 1, "serial": 12, "latest": "1.3.2", "date": "2026-12-20", "safety": false,
 "fixed": ["The picture no longer stops when the PC wakes from sleep",
           "Back on the goggles now ends the session at once",
           "Less delay with the processor encoder"],
 "rollout_percent": 10,
 "help": {"id": "h-2026-12-a", "text": "<wording from the recruiting agent>",
          "url": "https://github.com/AndriiShramko/shramko-goggles-link/issues/60",
          "models": ["Goggles N3"], "os": ["windows"], "below": "1.4.0"}}
```
Fields: `schema` (int; unknown schema = ignore file), `serial` (int, +1 on every change), `latest` (`X.Y.Z`
digits only), `date` (release day, shown nowhere, for people reading the file), `safety` (bool), `fixed`
(1-5 lines, each <= 100 chars), `rollout_percent` (0-100), `help` (optional; `models`/`os`/`below` optional
filters, all given ones must match). No download address in the file: the program shows its own fixed page.

## Client rules (stage 1, module `orchestrator/update_notice.py`)

1. Only in a plain stream start, after the one-copy guard and the start notice; never in `--selfcheck`,
   `--restore-usb`, `--scan-report`, `--uninstall`, `--help`, `--about`, `--version`, `--bind-winusb`.
2. Off when `--no-update-check` is given or `SHRAMKO_NO_UPDATE_CHECK=1` is set; then no thread, no socket.
3. What is shown comes only from the local cache (`%LOCALAPPDATA%\ShramkoGogglesLink\update-check.json`), so
   the start never waits for the network. The check runs in a daemon thread and only refreshes the cache for
   the next start; it never prints (the console status line belongs to the stream), only `log_only` lines.
4. At most one successful check per 24 h; after a failure, retry at the next start but not within 6 h. The
   thread first sleeps a random 0-30 s (jitter), then one GET per URL, timeout 5 s connect + 5 s read, body read
   capped at 4096 bytes, `If-None-Match` with the stored ETag per URL; 304 = only the time stamp is updated.
5. Request: GET, no query string, no cookies, fixed `User-Agent: ShramkoGogglesLink-update-check` (replaces
   `Python-urllib/3.x`), no version, no id. GitHub/Fastly/jsDelivr still see the IP address: said in the docs.
6. Validation, all or nothing: JSON object, `schema == 1`, `latest` matches `^\d{1,3}\.\d{1,3}\.\d{1,3}$`,
   `serial` > the highest serial ever cached (else ignore: rollback), every text line printable, no control or
   ANSI escape characters, no `://`, `www.` or `@`; help `url` must start with `https://github.com/AndriiShramko/`
   or the fixed site prefix `https://drony-bydgoszcz.flyreelstudio.eu/`. Invalid = log one line, keep old cache.
7. Show the update notice when `latest` > running version (tuple compare) and the local bucket
   (random 0-99, made once with `secrets`, never sent) < `rollout_percent`; at most once per calendar day per
   version, a safety notice at every start. Never when `latest` <= running version (no downgrade text).
8. "What was fixed" after an update: first start of a version equal to the cached `latest` prints the
   after-update line once (recorded per version).
9. Help line: shown once per (help id, running version), only when its filters match the running version, the
   OS (`sys.platform`) and the goggles model remembered from the last session (hook 2 of contract 6). An unknown
   model never matches a model filter.
10. Clock: a stored time stamp more than 1 day in the future counts as "check due"; feed dates are not compared
   with the local clock. Every error inside the module is caught and logged; `at_start` never raises.
11. Nothing in the module talks to USB, adb or the goggles; nothing is downloaded or run besides the feed.

## Stage 1 texts (exact, English; `{page}` = the launcher's fixed `PAGE`)

- `UPDATE_AVAILABLE`: "A newer version, {latest}, is out (you have {current}). What was fixed:" then each
  fixed line as "  - {line}", then "Download it when convenient: {page}"
- `UPDATE_SAFETY`: "Version {latest} fixes a goggles-safety problem (you have {current}). Please install it
  before you use the goggles with this program again: {page}" then "What was fixed:" and the lines.
- `UPDATED_TO`: "Updated to {current}. What was fixed:" then the lines.
- `HELP_WANTED`: "{text} {url}" (wording from the recruiting agent; one line).
- Disclosure, appended to `notices.START` by lane a (contract 4): "Once a day this program asks GitHub whether
  a newer version exists. Nothing about you or your goggles is sent. To switch this off, start it with
  --no-update-check."

## Threats

| Threat | Answer |
|---|---|
| Tampered file (repo account, CDN, MITM) | HTTPS with system certificates; the file carries no link to download or run; the page is fixed in the program; text lines filtered (rule 6: no links, no escapes, length caps); worst case = a wrong version number or a wrong line until the next fix. Stage 3 adds a signed feed |
| GitHub outage, Pages 429, jsDelivr down | Fallback, then silence; the cached notice still shows; stream unaffected (thread, timeouts) |
| Stampede on the owner's server after a release | Checks spread over each copy's own start times plus 0-30 s jitter; `rollout_percent` ramps 10 -> 50 -> 100 over 3 days; notices once a day; the human decides when to download |
| Clock skew | Only "24 h since last check" uses the clock; a future stamp = due; no expiry logic in stage 1 |
| Downgrade or old file served (freeze, rollback) | `serial` must grow; `latest` <= running = no text; at most a missed notice |
| Privacy | No query, no id, no version, fixed UA; bucket and model stay local; switch-off flag and env; the IP address seen by GitHub/jsDelivr is stated in docs |
| Notice during the stream | Never printed while streaming; nothing updates while a stream runs (stage 3 rule too) |

## UX stages

1. **1.3.1 console**: lines above under the start notice; nothing to type, no wait, no extra click.
2. **Window (with the graphical window)**: a quiet badge on the menu/about button plus a non-modal banner
   "Version X is out: what was fixed" with "Download" (opens the fixed page), "Later" (hidden for a day) and
   "Skip this version" (not for safety releases); "What's new" panel after an update; Settings checkbox
   "Check for new versions once a day" (on). Safety: banner stays until the update, no modal.
3. **One-click update, after RI** (`ri-min.md`): button "Update now" only when no stream runs. Feed schema 2
   signed with Ed25519 (offline key, public key in the program; TUF-style `expires` against freeze); installer
   from the fixed origin, SHA-256 from the signed feed and the release notes, attestation checked in CI; never
   a downgrade; on failure the old version stays and says so in one line.

## What other products do and what we take

| Product | Pattern | We take |
|---|---|---|
| Sparkle 2 ([publishing](https://sparkle-project.org/documentation/publishing/)) | appcast; EdDSA-signed items; `criticalUpdate`; `phasedRolloutInterval` (7 groups); `informationalUpdate` (notice that only links to a page); gentle reminders for background apps | informational stage 1; safety flag; local-group phased rollout; signed feed in stage 3 |
| WinSparkle ([repo](https://github.com/vslavik/winsparkle)) | Sparkle appcast on Windows, "Remind me later" / "Skip this version", EdDSA | Later/Skip in the window; skip never for safety |
| Velopack ([docs](https://docs.velopack.io/)) | static `releases.<channel>.json` next to packages, GitHub Releases as a source, delta packages | static feed, channels later if needed |
| Tauri updater ([docs](https://v2.tauri.app/plugin/updater/)) | static JSON `version, notes, pub_date, platforms{url, signature}`; signature cannot be switched off | schema shape; stage 3: no unsigned install path at all |
| Electron autoUpdater ([docs](https://www.electronjs.org/docs/latest/api/auto-updater)) | Squirrel; update.electronjs.org for open-source apps on GitHub Releases; install on quit | install only when no stream runs (on close) |
| VS Code ([FAQ](https://code.visualstudio.com/docs/supporting/faq)) | `update.mode` none/manual/start/default; release notes after update | switch-off setting; "What's new" after update |
| Chrome ([help](https://support.google.com/chrome/answer/95414)) | silent download; menu badge green/orange/red after 2/4/7 days | badge in the window; escalate only for safety, never nag for normal releases |
| Firefox / Obsidian | "What's New" page or in-app changelog after update | `UPDATED_TO` line now, panel later |
| TUF ([spec](https://theupdateframework.github.io/specification/latest/)) | signed roles, rollback and freeze protection, fixed trusted root | `serial` against rollback now; signature + `expires` in stage 3 |

## When the file changes (release chain)

1. Release X.Y.Z as today; RI: installer built in CI, attested, SHA-256 in release notes; site lane sets the
   installer live (`set_release.py`, `deploy.sh`).
2. Lead downloads the installer from the live site like a person and checks its SHA-256 (RI watchdog or by hand).
3. Only then: lead commits `latest.json` on `update-feed` (`serial`+1, `rollout_percent` 10, safety as decided),
   validated by `tools/update_feed_check.py` (lane d); `curl -sI` both URLs, Pages shows the new ETag.
4. Day 2: 50; day 3: 100 (one commit each), unless the site log shows a problem. Safety release: lead may go 100.
5. Help line: added or removed by its own commit, `serial`+1, any time.

## Not decided (each with my default)

- U1. Enable Pages on the main repo from branch `update-feed` (repo setting, lead with admin `gh api`). **Default:
  yes; if refused, primary = jsDelivr, fallback = raw.githubusercontent.com.**
- U2. Does a user-level custom domain redirect project Pages? **Default: lead checks once with `curl -sI`; a 301
  to a GitHub-served domain is fine, anything on the owner's server is not (then use U1's refusal path).**
- U3. Rollout ramp 10/50/100 over 3 days. **Default: yes; safety releases 100 at once.**
- U4. Serving the 53 MB installer: site bandwidth, the e-mail form per download, a CDN in front of the
  download, resume support, no binaries on GitHub (owner's rule). **Default: unchanged in 1.3.1; lead reads the
  site's download count per day during the first ramp and decides a CDN before the first 100 % day if needed.**
- U5. Disclosure in `START` (changes the hashed terms text). **Default: yes, contract 4 text above.**
- U6. Feed text in other languages. **Default: English only (program is English).**

## Status

- [x] Research (GitHub limits, Pages, jsDelivr fetched 02.12; Sparkle, Tauri, Chrome, VS Code from docs known
  to the author, links not re-fetched)
- [x] upd-00-design.md, p131-d-update-notice.md, p131-00-common.md additions; commit, push `plan-t2-m`

## Cost notes

- 2026-12-02, ~15 replies: most turns went to finding published numbers for raw/jsDelivr (jsDelivr docs page is
  a JS shell; the GitHub README has the numbers). Cheaper: keep a one-file "CDN limits" note in the vault.
