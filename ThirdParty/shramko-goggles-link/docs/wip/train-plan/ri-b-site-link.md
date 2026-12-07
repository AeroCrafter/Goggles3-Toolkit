> SUPERSEDED 02.12.2026 by ri-min.md: kept for history, not a plan

# RI-B site: after the form, a short-lived GitHub link to the private files repo; every version listed

Site repo `C:/dev/shramko-drony-bydgoszcz`, new worktree on branch `ri-b-site-link` cut from the
site's `main` after the near-term "site versions" lane is deployed. Never inside the main checkout.
Read `00-common.md` "Owner's hands for RI" and "Accepted residuals of RI", and the names table of
`ri-a-ci-build.md` (MAIN, FILES, `FILES_READ`, contracts 15-18 as amended there). Nothing is deployed
by the lane; the lead deploys with `deploy/deploy.sh` after review.

Revision 3 (2026-12-02, rules П1-П7): there is no public downloads repository. The ready installer
lives only in the PRIVATE repo FILES. After the mandatory e-mail form the site server asks GitHub for
the asset with the read-only token `FILES_READ` and passes the user a one-time 302 to the short-lived
URL GitHub returns; the server never stores or streams the bytes (design B of П1). Design A (the file
on the server, as today) is the written fallback, chosen if probe TP1-TP4 of `ri-d-trial-run.md` fails.

Owner requirement R39: the user can choose a version; previous versions stay downloadable; each version
carries a short honest `lacks` note and a `withdrawn` flag.

## Who does what in the same files

| Lane | When | Does |
|---|---|---|
| site versions (near-term, not RI) | after 1.3.0 deploy | schema 2 with `delivery: "server"` only, "Previous versions" block, per-version signed link |
| ri-b (this lane) | after "site versions" is deployed; code may be written earlier on fixtures | `delivery: "github-private"`, the token call, link binding, counts, fallback A, verify-live |
| m-b | after ri-b | `macos-*` platforms in the same schema |

## Facts this lane relies on (sources in `ri-a-ci-build.md` "External facts")

- Get a release asset needs Contents read (F8); with `Accept: application/octet-stream` "The API will
  either redirect the client to the location, or stream it directly if possible" (F9). How long the
  redirect URL lives is not documented: probe TP2. That the call works on a private repo with a
  fine-grained token limited to that repo is probe TP1.
- Personal token rate limit 5,000 requests per hour (F12): one call per started download.

## The release file, schema 2 (amends contract 11)

```
{"product": "Shramko Goggles Link", "schema": 2, "linkTtlMinutes": 30, "maxDownloadsPerLink": 5,
 "platforms": {"windows-x64": {"namePattern": "ShramkoGogglesLink-Setup-{version}.exe", "versions": [
  {"version": "1.4.0", "date": "2026-12-20", "bytes": 53600000, "sha256": "<64 hex>",
   "delivery": "github-private", "filesTag": "windows-x64-v1.4.0", "assetId": 123456789,
   "build": "ci", "signed": false, "lacks": {"en": "", "pl": "", "uk": "", "ru": ""},
   "withdrawn": false, "withdrawnWhy": null},
  {"version": "1.3.0", "date": "2026-12-02", "bytes": 53544240, "sha256": "cbd33fde...a8676",
   "delivery": "server", "build": "laptop", "signed": false, "lacks": {"en": "<one sentence>", "...": "..."},
   "withdrawn": false, "withdrawnWhy": null}]}}}
```

Rules: required per version `version`, `date`, `bytes`, `sha256`, `delivery`, `lacks` (four languages,
each at most 240 characters), `withdrawn`. `delivery` is `server` (file in `$BASE/files/`) or
`github-private` (needs `filesTag` = `<platform>-v<version>` and an integer `assetId`); a reader that
does not know a value skips the version with one log line. No field holds a URL: the URL exists only
for the seconds of one redirect. Main button = highest non-withdrawn version (semver). Schema 1 is
still read as one `server` version.

## Stages

1. **Schema 2 reader with `github-private`** (think). `goggles_release()` validates the rules above;
   `installer_state` applies only to `server` versions.
   Ready: `api/tests/release_schema.py`: schema 1 -> one server version; `github-private` without
   `assetId`, with a `url` field, or with a `filesTag` not matching platform and version -> not
   offered; withdrawn -> listed, no link; main = highest non-withdrawn out of order; `lacks` missing a
   language -> not offered.
2. **`set_release.py --from-official`** (by spec; runs on the lead's laptop with `FILES_READ` from the
   vault note). `--from-official windows-x64 1.4.0`: reads the MAIN release `v1.4.0` and its
   `official-record` block (contract 15); reads the FILES release `windows-x64-v1.4.0` with
   `FILES_READ` (asset id, name, size); downloads the asset once into a temp dir (one line in
   `data/tool-downloads.jsonl`); refuses unless SHA-256 = record = asset size match AND both
   `gh attestation verify` lines of `docs/VERIFY.md` pass on the file (build identity
   `release-windows.yml@refs/heads/main`, publish identity `publish.yml`, ri-a stage 5); then writes
   the entry (`delivery: "github-private"`, `filesTag`, `assetId`, `build: "ci"`, `signed`) and deletes
   the temp file. A local file path for a CI version is refused. `--lacks <json>`, `--withdraw
   <platform> <version> --why <json>` (also needs the `official.json` withdrawal on MAIN, owner click),
   `--deliver server|github-private <platform> <version>` (fallback A per version, stage 6), `--check`
   (server versions: file, size, hash; `github-private` versions: the FILES release by `filesTag`
   answers with that `assetId`, name and size, metadata only, nothing downloaded). The allowed FILES
   repo is `AndriiShramko/shramko-goggles-link-files`; `GOGGLES_FILES_REPO` overrides it only for the
   local trial (T12); a test reads the production compose file and fails if it sets it.
   Ready: `tools/goggles/test_set_release.py` with a fake GitHub API and a fake `gh attestation verify`
   (fixtures): record hash != file hash -> 1, JSON unchanged; attestation identity from a branch -> 1;
   publish attestation missing -> 1 (a release made by the bot without the owner's click); good -> the
   expected entry; `--withdraw` keeps the entry; today's plain call still writes a `server` version.
3. **Link after the form** (by spec). The form gains `version` (default main). The answer `download`
   lists the main version and the previous non-withdrawn ones of that platform, each with version,
   date, bytes, sha256, `lacks` and its own signed link `/dl/<name>?t=` (token signature over
   `lead.exp.<file name>`, so a 1.3.0 link never fetches 1.4.0).
   `/dl/<name>?t=` for a `github-private` version: valid token -> `record_download` (cap 5 starts,
   ranged continuations not counted; logs `delivery`, `version`, `test`) -> server calls `GET
   https://api.github.com/repos/<FILES>/releases/assets/<assetId>` with `Authorization: Bearer
   FILES_READ`, `Accept: application/octet-stream`, redirects NOT followed, timeout 10 s. Answer 302
   with a `Location` whose host is in the allow-list (`release-assets.githubusercontent.com`,
   `objects.githubusercontent.com`; the list changes only by a reviewed commit, TP3 records the real
   host) -> the server answers the user 302 to that `Location`, `Cache-Control: no-store`, and never
   logs the URL. Any other answer (200 stream, 401/403/404, other host, timeout) -> the user gets the
   form with "download temporarily unavailable, try again in a few minutes", one alert line to the
   lead's Telegram (site bot), and the version keeps its state (no automatic switch). HEAD on `/dl/`
   answers 302 to the form route without calling GitHub (nothing to count). `server` versions work as
   today; `/go/dl-goggles` keeps sending everyone to the form. `FILES_READ` lives only in the server's
   `.env` (mode 600, not in git, not in images, not in logs; the server audit of ri-c checks it).
   Ready: `api/tests/gate.py` (fake GitHub API): token for 1.3.0 on the 1.4.0 name -> form; good ->
   302 with `Location` equal to the fake API's redirect and one line in `downloads.jsonl`; fake API
   answering 200 with bytes -> no byte is sent to the user, form with the message; other host in
   `Location` -> refused; sixth start -> form `used`; withdrawn -> form; no file opened (the test
   removes `FILES_DIR`); the access log line contains no `X-Amz`/`sig=` parameters; empty e-mail ->
   refused.
4. **Page** (think). `GogglesPage.astro`, `goggles.ts`, `i18n/{en,pl,ru,uk}.ts`: main button for the
   newest version (name, version, date, size, SHA-256, link to `docs/VERIFY.md` of MAIN with the line
   "check the hash against the GitHub release, not against this page"); "Previous versions" block
   (date, size, SHA-256, `lacks`, link only after the form); withdrawn ones with the reason, no link.
   Before the form the HTML has no `/dl/` link and no `githubusercontent` or FILES URL. Always, outside
   the form: the privacy sentence and the `docs/CODE_SIGNING.md` link (ri-c stage 3); the SignPath line
   only when signed; the SmartScreen line only when unsigned.
   Ready: site build passes; the page test in four languages (every non-withdrawn version with hash and
   note, `required` on the e-mail input, no FILES name, no `/dl/` and no `githubusercontent` in the
   static HTML, the VERIFY link, privacy text outside the form, SignPath vs SmartScreen line by
   `signed`).
5. **Counts and misuse of the read token** (by spec). Admin view per platform and version: leads,
   started downloads (server 302s, real and test separately), tool downloads, and the FILES asset
   `download_count` (REST with `FILES_READ`, at most once an hour, cached; failure -> "unknown"). There
   is no public copy, so a gap = GitHub count minus all server starts minus tool downloads means either
   a forwarded short-lived URL or a misused `FILES_READ`. Whether the asset API call itself, or only
   the GET of the redirect URL, raises `download_count` is probe TP4; the formula is fixed after TP4.
   Rule (lead's call): a gap above 20 and above 10 % of real starts in 7 days -> the owner rotates
   `FILES_READ` (H-list, "on anomaly"), the lead puts the new value into the server `.env`. CSV gains
   `version`; test leads are not in the CSV and are purged after 7 days (day counts kept).
   Ready: `gate.py` admin case with a fake count: the row shows the five inputs and the gap; API
   failure -> "unknown"; a test lead older than 7 days is gone and its day count stays.
6. **Fallback A, per version or for all** (by spec). Design A (П1): the file sits on the server behind
   the form, as today. It is used (a) for every version if probe TP1-TP4 fails (the API streams
   instead of redirecting, or the redirect URL lives longer than 60 minutes, or a token limited to FILES
   cannot read the asset), or (b) for one version when GitHub delivery keeps failing (stage 3
   alerts). `set_release.py --deliver server <platform> <version>` downloads the asset with
   `FILES_READ`, checks SHA-256 against the MAIN record and both attestations, copies it to
   `installer/`, flips the entry; `deploy.sh --sync-files` puts it on the hub. In A the publication
   path of ri-a is unchanged (FILES stays the store of record); only the last hop changes, and a server
   root can then swap the file itself: the watcher's full GET (ri-c) and the user's check on MAIN
   (VERIFY.md) are the guard, and R5 widens. There is no public leak to "roll back" any more: both A and
   B keep every byte behind the form (N6 is void; the count of stage 5 only triggers a token rotation).
   Ready: `test_set_release.py`: fallback with a fake asset whose hash differs -> 1, nothing flipped;
   good -> entry `server`, file in `installer/` with the hash.
7. **Server stops storing, migration, live check** (by spec). `deploy/README.md` "A new installer
   version" rewritten for `--from-official`; `deploy.sh --sync-files` keeps only `server` versions
   (copies of switched versions stay 30 days, then go). `verify-live.mjs` block 6: for every listed
   version the offer is present; the newest version fetched in full by GET through its `/dl/` link (a
   test-lead start), the redirect host in the allow-list, bytes and SHA-256 equal to the JSON and to the
   MAIN record; withdrawn versions have no link; the doors-closed checks stay; the page before the form
   has no FILES name and no `githubusercontent`. Links issued in the 30 minutes before the deploy stop
   working (the token binds the name); deploy at the night low; `set_release.py --check` before every
   deploy.
   Ready: `node web/scripts/verify-live.mjs --only=gate` green after the lead's deploy.

## Negative control

`neg_control.py --repo C:/dev/shramko-drony-bydgoszcz --ref <site main> --files api/server.py
tools/goggles/set_release.py -- python -X utf8 api/tests/gate.py` must print `NEG OK`.

## Live gate items for the lead

0. Before deploy: T12 and probe TP1-TP4 of `ri-d-trial-run.md` decided B (else this lane ships stages
   1-5 and 7 with A only).
1. After deploy: four languages show the main button and "Previous versions"; form -> link -> the
   browser lands on a `githubusercontent` URL and saves the file; SHA-256 = JSON = MAIN record.
2. The same redirect URL, opened again after the lifetime measured in TP2, is refused by GitHub.
3. `$BASE/files/` holds only `server` versions (and switched copies younger than 30 days).

## Needs the owner

Only `00-common.md` "Owner's hands for RI" (the `FILES_READ` token; its rotation on anomaly).

## Status
- [ ] 1 reader  - [ ] 2 set_release from official  - [ ] 3 link after form  - [ ] 4 page  - [ ] 5 counts  - [ ] 6 fallback A  - [ ] 7 storage + verify-live

## Cost notes
