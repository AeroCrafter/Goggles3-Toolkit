# p131-d feed set-up (lead's steps 1-2 of R41, lane d)

## Status

- [x] 1. Branch `update-feed` on origin: orphan, commit `fb34b250c5cba005c429da5276bde1da74d49518`
  (2026-12-02 09:31 UTC, "update feed: serial 1, latest 1.3.0"), tree = `.nojekyll` (empty) + `latest.json`
  (blob `d6e857e`, 368 bytes). Already present when this worker started; not rebuilt, no local worktree needed.
- [x] 2. Pages enabled: `GET repos/.../pages` = status `built`, source `update-feed` `/`, `build_type` legacy,
  `cname` null, `https_enforced` true. Branch protection on `update-feed`: force push off, deletion off,
  `enforce_admins` on, no PR review required, status checks empty (enforcement off).
- [x] 3. Both addresses measured (Facts).
- [x] 4. Facts committed here; pointer line in `train-plan/p131-d-update-notice.md` `## Status`.

## Facts

Published `latest.json` (byte-equal to the committed file on both addresses):
`{"schema": 1, "serial": 1, "latest": "1.3.0", "date": "2026-12-02", "safety": true, "fixed": ["Other DJI models are refused before any command is sent to them", "A watchdog on the goggles puts them back to the stock state when the PC goes away", "The stream no longer freezes when the encoder's error output fills up"], "rollout_percent": 100}`

**For lane d and the lead (deviation from the plan):** the published file already has `serial` 1 and
`safety` true (1.3.0's release notes call it a safety release). Consequences:
- The 1.3.1 baseline feed must carry **`serial` 2**, not 1 as `p131-d-update-notice.md` "Live part" and
  `p131-00-common.md` say; otherwise a copy that cached serial 1 rejects it as a rollback.
- `safety` true on 1.3.0 is harmless for 1.3.1 copies (`latest` 1.3.0 <= running version = no text, rule 7).

Primary, Pages `https://andriishramko.github.io/shramko-goggles-link/latest.json` (curl, 2026-12-02):
200, **0 redirects** (no custom domain, `cname` null; served by `Server: GitHub.com`, `Via: 1.1 varnish`),
`Content-Type: application/json; charset=utf-8`, `Content-Length: 368`, `ETag: "6b0fe584-170"` (strong),
`Cache-Control: max-age=600`, `Last-Modified: Wed, 02 Dec 2026 09:31:48 GMT`; `If-None-Match` with that ETag = **304**.

Fallback, jsDelivr `https://cdn.jsdelivr.net/gh/AndriiShramko/shramko-goggles-link@update-feed/latest.json`:
200, **0 redirects**, `Server: cloudflare`, `Content-Type: application/json; charset=utf-8`,
`etag: W/"170-7312753eee059bad"` (weak), `Cache-Control: public, max-age=604800, s-maxage=43200`, no
`Last-Modified`; `If-None-Match` with the weak ETag = **304**. Note for lane d: send the stored ETag verbatim
(including `W/`); ignore `max-age` (7 days) - the client's own 24 h rule decides, `urllib` caches nothing.

Redirect verdict (U2): no redirect on either address; nothing goes through the owner's server. Pages stays primary.

Not verified: that a normal (non-force) push to `update-feed` is accepted under the protection with
`enforce_admins` on (no push was made; empty required checks should not block); how fast Pages and jsDelivr
pick up a change (no change was published; jsDelivr branch cache is documented as 12 h, purge not tried).

## Cost notes

- Set-up worker 02.12: steps 1-2 had already been done by someone before me with no status file, so turns went
  to finding that out; a one-line status entry from whoever pushed `update-feed` would have saved 2 turns.
  Getting the token took an extra turn (`commands.md` points to a note whose value is a `$(git credential fill)`
  command, not a literal).
