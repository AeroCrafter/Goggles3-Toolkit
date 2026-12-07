# M-B site: download for several platforms

Work in the site repo `C:/dev/shramko-drony-bydgoszcz`, new worktree on branch `m-b-platforms` cut from
the site's `main` after the train-1 site branch (`t1-c-texts`) is deployed (never inside the main
checkout: another lane uses it). Read `00-common.md` first (train M contract 11).
The e-mail form stays required: `GogglesPage.astro` `EMAIL_OPTIONAL = false` (owner decision of
2026-12-01, "e-mail required") is not changed by this lane; a test pins it.
Nothing is deployed by the lane; the lead deploys with the site's own `deploy.sh` after review.

## What exists (site `main` / `t1-c-texts`, 2026-12-01)

| What | Where |
|---|---|
| One release file: version, bytes, sha256, `namePattern`, link TTL, downloads per link | `api/goggles-release.json` (today Windows 1.2.0 only) |
| Release tool: measure, copy to `installer/`, write the JSON; `--check` | `tools/goggles/set_release.py` `measure` (24), `main` (33), `VERSION_RE` accepts `-rc.N` style suffixes |
| Reader of the release file, validation, cache by stat | `api/server.py` `goggles_release` (1606) |
| Link for a stored goggles lead (signed, short-lived) | `api/server.py` `download_offer` (1678), `make_dl_token`, `installer_state` |
| Download log and per-link cap | `api/server.py` `_dl_counts` (1694), `record_download` (1705) -> `downloads.jsonl` |
| File route | `api/server.py` handler `_dl` (2452), routes `/go/dl-goggles`, `/dl/<file>?t=` (doc at 20-29) |
| Lead types (goggles lead: valid e-mail only) | `api/server.py` `LEAD_TYPES` (881), goggles validation (~897-904) |
| Owner's list | `api/server.py` `/admin/`: `ADMIN_KINDS` (1877), `ADMIN_TYPES` (1879), `admin_rows` (1906), CSV |
| Page and its script | `web/src/components/GogglesPage.astro` (form 212-216), `web/src/scripts/goggles.ts` (submit ~88-113), texts `web/src/i18n/{en,pl,ru,uk}.ts` goggles block |
| Tests | `api/tests/gate.py` (download gate), `api/tests/smoke.py` |

## Stages

Changed by line RI and R39 (2026-12-01): schema 2 is a per-platform `versions` list (contract 11 as
amended, shape in `ri-b-site-link.md`), landed by the near-term "site versions" lane and ri-b before
m-b branches. m-b then only adds the `macos-*` platforms (each with its own version list, `testedBy`
per version), `set_release.py --platform` for them (through `--from-official`), the platform field,
picker and admin column; the example below is the pre-RI shape, read it with that change.

1. **Release file for several platforms** (think). Schema version 2 of `api/goggles-release.json`:
   ```
   {"product": "Shramko Goggles Link", "schema": 2, "linkTtlMinutes": 30, "maxDownloadsPerLink": 5,
    "platforms": {
      "windows-x64":  {"version": "1.4.0", "bytes": N, "sha256": "...", "namePattern": "ShramkoGogglesLink-Setup-{version}.exe"},
      "macos-arm64":  {"version": "1.0.0", "bytes": N, "sha256": "...", "namePattern": "ShramkoGogglesLink-macOS-{version}-arm64.zip",
                       "testedBy": [{"report": "<issue URL>", "login": "<GitHub login>", "sha256": "..."}]},
      "macos-x86_64": {...}}}
   ```
   Each platform has its own version. A platform without an entry is not offered. Backwards
   compatibility: the server still reads schema 1 (top-level fields = `windows-x64`), so the file and
   the server can be deployed in either order. Decide whether `testedBy` is required for every
   non-Windows platform in the file (default: yes, the server refuses a macOS entry without a
   `testedBy` item whose `sha256` equals the entry's).
   Ready: `api/tests/release_schema.py` (new, plain asserts like `gate.py`): schema 1 file -> one
   Windows platform; schema 2 with a macOS entry lacking `testedBy` -> that platform not offered, one
   log line; sha256 of `testedBy` different from the entry -> not offered.
2. **set_release.py per platform** (by spec). `set_release.py --platform macos-arm64 <path> <version>
   --tested-by <report URL> --tester <login>`: measures the file, refuses when the report's SHA-256
   (given with `--report-sha256`, copied by the lead from the m-c gate output) differs from the file's,
   copies to `installer/` under the platform's name, writes only that platform's entry. `--check` checks
   every platform. Windows keeps working without `--platform` (default `windows-x64`, no `--tested-by`).
   Ready: tests in `tools/goggles/test_set_release.py`: a file whose SHA-256 differs from
   `--report-sha256` -> exit 1, JSON unchanged; Windows call without `--platform` -> same JSON as today
   for that platform.
3. **Link for the chosen platform** (by spec). The goggles lead form gets a `platform` field (one of the
   offered platforms, chosen on the page). `download_offer(rec)` returns the link for `rec["platform"]`
   (default `windows-x64`), plus the list of other offered platforms with version, bytes, sha256 (no
   links: a second platform needs a second form submit, so every file download has a lead and an e-mail).
   `record_download` logs `platform`. `/dl/<file>` accepts only names of offered platforms.
   Ready: `api/tests/gate.py` cases: lead for `macos-arm64` -> link to the macOS zip with its sha256;
   unknown platform -> 400; a token for the Windows file cannot fetch the macOS file; empty e-mail ->
   refused (pins the required e-mail on the server side).
4. **Page** (think). Platform picker on the goggles page: preselected from `navigator.userAgentData`
   (`platform`, `getHighEntropyValues(['architecture'])` where supported) or the user agent; Apple
   Silicon vs Intel cannot always be told apart in Safari, so the picker shows both macOS choices with
   "Apple chip (M1 and newer)" / "Intel" and a one-line "About This Mac" hint. Per platform: version,
   size, SHA-256, and for macOS the unsigned-app opening steps (link to `mac/README.md` "Install the
   package") and "tested on goggles by <login>" from `testedBy`. Texts in four languages. The e-mail
   field stays required (`EMAIL_OPTIONAL = false` unchanged).
   Ready: the site build passes; `api/tests/smoke.py` (or a new page test) checks the built page has the
   picker, the four-language texts, `required` on the e-mail input, and no macOS choice when the release
   file has no macOS entry.
5. **Admin view** (by spec). `admin_rows` shows the platform of each goggles lead and the downloads per
   platform and version (from `downloads.jsonl`); CSV gains a `platform` column at the end (old columns
   keep their order).
   Ready: `api/tests/gate.py` admin case: two leads (Windows, macOS) -> the CSV rows carry the platforms;
   the column order of the old columns unchanged.

## Negative control

The site repo has no `neg_control.py` setup in the plan; use it the same way:
`python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-drony-bydgoszcz --ref <site main> --files api/server.py tools/goggles/set_release.py -- python -X utf8 api/tests/gate.py`
must print `NEG OK` for the new gate cases (the old server gives the Windows link for a macOS lead).

## Live gate items for the lead

1. After deploy with only Windows in the file: the page shows no macOS choice, a Windows download
   works end to end (form, e-mail, link, file sha256 = the file's).
2. After the first macOS publication (m-c gate passed): a macOS lead gets the macOS zip, its sha256
   matches the report; the admin view shows the platform.

## Needs the owner or a contributor

- Owner: nothing (deploy is the lead's; the e-mail stays required as decided).
- Contributors: none.

## Status
- [ ] 1 schema 2  - [ ] 2 set_release per platform  - [ ] 3 link per platform  - [ ] 4 page picker  - [ ] 5 admin

## Cost notes
