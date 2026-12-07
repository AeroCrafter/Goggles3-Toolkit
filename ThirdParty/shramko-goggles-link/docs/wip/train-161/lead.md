# Train 1.6.1 — lead handoff (lead 28 → lead 29, 05.12 ~16:05)

Check state first: `bash C:/dev/ggl-wt/lead-tools/lead_start.sh`, then `git -C C:/dev/ggl-wt/train-161 log --oneline -8`,
the Status of each lane file here, `gh pr list -R AndriiShramko/shramko-goggles-link --state open`.
Lead 28's folder (briefs, findings, build/run logs): `C:/dev/ggl-wt/review-28/`. Lead 27's: `C:/dev/ggl-wt/review-27/`.

## Done (lead 28, 05.12)
- `u161-ux` S2 merged (`4d029f1`): review + adversary r1 HOLD (M1/A2 Goggles 2 consent bypass by bar Start, A1 press
  turning into the opposite action, A3, m1-m6) -> fixed; r2 HOLD (B1 guard disabled a shown Stop — lead's brief rule
  was wrong) -> lead fix `402be86` (guard only delays a Start; monotonic clock) with the r2 adversary tests.
- `u161-f1` merged (`aac9a16`): stage B + fixes (honest 5-s check bound to its session; F1 restart once) + stage C:
  the encoder is warmed with the session's exact settings BEFORE any USB open (leading cause of the owner's Integra
  first-start miss, ~50 %, not proven: cold FFmpeg after the goggles acked simulator mode —
  `review-27/f1/stage-a.md` "По журналам Андрея"); fallback 100 -> 60 fps -> 16 Mbit/s with one same-settings retry
  (P-20 GTX 970); `settle` removed; `restart` test-only. Review r2 SHIP, 5 minors fixed (`5ba8ab2..dccf1e0`).
- Adversary sweep tests updated to S1's rule (`79ec78a`, `95d89eb`); f1 r2 tests skip without goggles-bridge (`bd2a535`).
- Version 1.6.1 (`7f71bc4`). Gates on `7f71bc4`: all pass except 10 upstream-less tests (fixed in `bd2a535`).
- Candidate built: `U:/Temp/goggles-video/train-161/build-bd2a535/ShramkoGogglesLink-Setup-1.6.1.exe`, SHA-256
  `7b6c1bc46c0d31e5dacd73a909e259507a3216cf0b78b5ac120d0cbc063a6e79`, 63,905,425 bytes, selfcheck PASS
  (`review-28/build161-bd2a535/summary.txt`); also on the hub `~/goggles-candidates/1.6.1-bd2a535/` for the laptop.
- main: PR #64 (mj-hwp, Mac SCK sender base + our 2 minor fixes) merged `8a0c620`. #165 merged.
- GitHub answered: #153 #154 #11 #14 #27 #32 #159 #160 #64; D#113 table filled. Hub `pulled.txt` owner fixed.

## Done after 15:30 (lead 28)
- G8 A-UX of candidate `bd2a535` on Goggles 3: PASS (`g8.md` here, `88d9500`); D1 minor: 2nd/3rd report keeps the
  first report's note (`report.html` fills the note only when empty) — fix before release; O1: one DeoVR run had
  another app (Claude) in front, retry PASS — watch in the release G8.
- `u161-i18n` merged (`b23325e`): en/ru/uk/pl + picker; review r1 HOLD (major: `_switch_to_360` decided on a translated
  text -> code `nothing_runs`; ruff) all 12 fixed with NEG; tests pinned to English in conftest; Polish "Główna".
- Board row "A/B можно" (16:00) for the laptop; the owner was asked ONCE (lead 28's last message) to tell the laptop
  Claude to run the board rows and to do 3 cold starts on the Integra. His answer may arrive in lead 28's chat or
  yours; record it verbatim in the brief and the A/B result in `review-27/f1/stage-a.md`.

## Running when lead 28 stopped (agents of lead 28's chat; they write files, nobody needs to wake them)
- `u161-quality` stage B1 rest (items 1, 2, 5) in `C:/dev/ggl-wt/u161-quality` (items 3, 4 done `2959db1`: chips drive
  the bridge 100/32, 100/24, Sharpest 60/24, Auto = bridge default; chip saved). Status in its lane file. If it stopped
  with Status incomplete: next agent with the same task (lane file + `review-28/quality/stage-a.md`).
- PR #159 fixes: `C:/dev/ggl-intake-wt/fix-159` branch `intake/pr-159-fix` head `512441f` (main merged, 3 minors with
  TN000 co-author `95405751+TN000@users.noreply.github.com`, NEG OK, G1 G2 G5 G6 PASS); G3/G4 log
  `C:/dev/ggl-wt/review-28/pr159/gates-g34.log` (last line `rc=`). Then: push to TN000's branch (maintainer may modify),
  comment, live G8 on Goggles 3 (scenarios `review-27/intake/adv-tn000.md`), merge.
- UPDATE (lead 28, after the handoff): `u161-quality` stage B1 DONE (`993aea7`, `ef9a850`, `e864289` on top of `2959db1`): `quality_plan`, `settings` event, screen-size line, 46 keys en/ru/uk/pl, 609 GUI tests pass, ruff clean, NEG OK; one rule test in `tests/test_gui_ui_rules.py` changed by one line (`quality_plan` is a data read like `about()`) — the B1 review must confirm it. Next: B1 review + goggles adversary.

- UPDATE (lead 28): PR #159 fixes pushed to TN000's branch `lowlat-a-sender-fixes` (`512441f`, all gates PASS incl. G3 rerun, G4 2790 passed) and commented. Left: live G8 on Goggles 3 (scenarios `review-27/intake/adv-tn000.md`, scenario 4 should now pass), then merge.
## Next, in order
1. Owner's laptop A/B result -> if 3/3 picture: the Integra first-start fix holds; remove `SHRAMKO_BRIDGE_F1=restart`
   (test-only) in the release; tell him in one line. Any "VF": his laptop logs (Drive folder named on the board) +
   prewarm off/on comparison -> f1 stage D.
2. `u161-quality`: B1 finish -> review + goggles adversary -> B2 (manual settings) -> review + adversary -> merge.
3. D1 report note fix (`gui/ui/screens/report.html`: refill the auto part of the note per screen, keep the person's
   own text).
4. #12 parts (`C:/dev/ggl-intake` `intake/pr-12-parts` `0ec17e3`, all gates PASS): live G8 on the libusb0 driver (7
   checks in `review-27/intake/adv-macbase.md`) -> our PR co-authored JF-Belanger -> merge.
5. TN000 #159: if no push from him, our commits for the 3 adversary minors on his branch (told him in the PR), live G8.
6. Mac candidate from main (+ #153 signing fix in `m-a-build-ci`: ad-hoc re-sign before zip, CI `codesign --verify
   --strict` on every framework; page: quarantine workaround) -> testers (#153 #154 #10).
7. Release 1.6.1 (`/goggles` references/release.md): train absorbs main (#64), gates, build, G8 incl. path from zero
   (owner power-cycles Goggles 3), site: Integra supported; replies; credits line for mj-hwp.
8. Next train: `u162-res` (00-plan.md row), N3, line E (`community.json`).
