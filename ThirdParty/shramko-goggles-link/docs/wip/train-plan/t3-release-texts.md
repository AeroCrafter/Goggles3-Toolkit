# t3 release texts (1.5.0)

Worker file of the release text stage (lead chat 21). Brief: `C:/dev/ggl-wt/review-21/brief21-release-texts.md`. Proof file:
`C:/dev/ggl-wt/review-21/rel21-claims.md`.

## Status

- [x] 1. `__version__` 1.5.0; release notes `docs/releases/1.5.0.md` (markers: installer, G8, feedback live, web360 latency)
- [x] 2. `docs/STATUS.md` (header, In short, "What 1.5.0 changes", "Not verified")
- [x] 3. `README.md` (status line, sections for `--web360`, report, new checks)
- [x] 4. `docs/FAQ.md`, `CONTRIBUTORS.md` ("In the 1.5.0 release")
- [x] 5. checks: ruff, 117 tests, LINKS gate; claims file written
- [x] pass 2 (lead 22): merge of origin/train-3 763a771; `web360 live` and `web360 latency` replaced by facts of the runs of 2026-12-04; D8, D9, UTM, bridge (#73), N3 report, open problems, CONTRIBUTORS, warnings/AGENTS/llms; proofs in `C:/dev/ggl-wt/review-22/rel22-claims.md`, markers in `rel22-markers.md`
- [ ] lead: replace the markers (`installer`, `G8`, `feedback live`, `release date`, `web360 camera`, `bridge live`) after the live series; stale translations fr, nl, tr (no convention to mark them)

## Not verified

- Nothing here was run on goggles. Live reports are those of earlier code (360 runs `db77e2d`, latency `4d855d4`, `3a78bd3`).
- README and FAQ cannot hold a number in ms (`tests/test_start_notice.py` LATENCY_NUMBER); the numbers are in STATUS and the release notes only.
- README line "low latency" in "What it does" was already there; not touched.

## Cost notes

- Most turns went to finding where each lane's user-visible facts live (statuses are 300+ lines of test counts). Cheaper: each lane file with a 5-line "What the user sees" block.
- Pass 2: most turns went to reading the three live reports and PR #73 comments for exact facts. Cheaper: each live report with a 10-line "facts for texts" block, and the bridge lane with a "what the user sees" block.
