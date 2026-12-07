# T1-C texts: honest risks, legal notices, agent docs, CI

Branch `t1-c-texts` from the T1 contract commit (and branch `t1-c-texts` in the site repo
`C:/dev/shramko-drony-bydgoszcz`). Read `00-common.md` first (contract 1). Requirements: R16 (answers
in writing), R17, R26 (safety FAQ, contributor docs), R28 (repo part), R30 (root `CLAUDE.md`).
Not legal advice; the texts say so where a lawyer is mentioned.

Ready-made English text blocks (9) from the legal recon: `U:/Temp/goggles-video/recon-1201/L7/texts-en.md`
(local to the dev laptop; if missing, write from the findings below). Draft agent docs from the skills
recon: `U:/Temp/goggles-video/recon-1201/L8/draft-repo-CLAUDE-and-AGENTS.md`.

## Findings to fix (legal recon F1-F10, skills recon table 1)

| Id | Where | Fix |
|---|---|---|
| F1 | site `web/src/i18n/en.ts` ~491: "fully reversible", "restores the stock state" | remove; risk block, DJI non-affiliation line near H1 and footer |
| F2 | `SECURITY.md` "no permanent modification" vs files in `/vendor/natartos` | rewrite from the change table below |
| F3 | `docs/warnings.md` outdated (NVIDIA required, DJI Assistant required, Integra not built) | rewrite |
| F4 | site download needs the newsletter checkbox (`en.ts` 523-526, `GogglesPage.astro` 198-205) | download without e-mail; newsletter separate, unticked (owner default) |
| F5 | site data text omits Telegram, retention | add recipients and retention |
| F6 | installer ships ffmpeg and adb without licence files | `packaging/licenses/` + spec `datas` |
| F7 | no AGPL 5(d) notice in the program | `notices.py` BANNER/ABOUT (t1-a prints) |
| F8 | no inbound terms | `CONTRIBUTING.md`: DCO `git commit -s`, inbound=outbound AGPL |
| F9 | README offers "licensing" | "custom development and partnerships" |
| F10 | `NOTICE` "Goggles" as a trademark | exact list of DJI marks |
| D1 | root `CLAUDE.md` is a contributor's Mac handoff | move to `mac/HANDOFF-deanpayne.md`; root = pointer to `AGENTS.md` |
| D2-D7 | `AGENTS.md`, `AGENT_SETUP.md` (65, 67), `llms.txt`: Windows-only, "reboot removes receiver", missing two-devices rule, missing checks | fix |

## What the program changes (source for every text; safety recon table a)

Goggles: service mode, root ADB, SELinux permissive and the injected `dji_glasses` last until
power-off (unless t1-a stage 7 proves they can be switched off live; use its recorded finding);
files in `/vendor/natartos/` and `/data/local/tmp/` stay until `--uninstall`; `/system` never touched;
`/vendor` is remounted read-only after each write;
heat: the program pauses the picture when the goggles report high temperature (a temperature drop is
not measured until t1-b G8 item 6; do not claim protection); where the temperature is not readable it
says so and there is no heat pause;
`/vendor` on Goggles 3 is not under dm-verity (seen on fw 1400), other models are refused.
PC: WinUSB on one interface if no DJI driver (undo `--restore-usb`), DJI Assistant closed, logs in
`%LOCALAPPDATA%\ShramkoGogglesLink\logs`. Unknown: whether a DJI OTA installs with our folder present.

## Stages

1. **notices.py** (by spec). Fill `BANNER`, `FIRST_RUN`, `ABOUT`, `UNINSTALL_DONE`, `RECOVERY` from text
   blocks 1, 2, 5, 6; plain ASCII, <= 80 columns.
   Ready: `python -c "import notices"` from `orchestrator/` prints nothing and every constant is non-empty
   (G4 test `tests/test_notices.py`).
2. **SECURITY.md, warnings.md, FAQ safety part** (by spec). Four R16 answers with the change table,
   recovery order (power-cycle; `--uninstall`; DJI Assistant 2 reflash; DJI support), risk list
   (heat, battery, burn-in, anti-fog and DJI menu unavailable while streaming, root ADB open, OTA unknown).
   `docs/FAQ.md` starts with these. Ready: grep for `fully reversible|no permanent|everything is removed`
   in `README.md SECURITY.md docs/*.md` (not `docs/wip/`, whose plan files quote these phrases) and in
   the site repo `web/src` = 0.
3. **README, NOTICE, THIRD_PARTY (English), CONTRIBUTING, CONTRIBUTORS** (by spec). Disclaimer at top
   and bottom; DCO; authorship rule for adopted community work. Ready: links resolve (`scripts/gates.py`
   link check of relative paths).
4. **Agent docs** (by spec). Root `CLAUDE.md` = `@AGENTS.md` + 4 lines; Mac handoff moved; `AGENTS.md`
   map incl. `mac/`, `scripts/`, `packaging/`, `tests/`; rules: two devices on one VID:PID, device-safety
   rules of `00-common.md`, agent-steering files only in a separate PR; `docs/agent-map.md` with entry
   points per area. Ready: `scripts/scan_injection.py` on the diff reports zero hard findings, and its
   notices list exactly the agent-steering files t1-c owns (lead signs them off); a fresh agent can find
   `deploy` and `encoder_command` from `docs/agent-map.md` alone (lead spot check).
5. **Gates and CI** (think). `scripts/gates.py` (G1-G6), `scripts/scan_injection.py` with two output
   classes: hard findings (agent-addressed phrases, hidden/bidi Unicode, `curl|sh`, new binaries;
   exit code 1) and notices (edits to `CLAUDE.md|AGENTS.md|.claude/|.github/|llms.txt|AGENT_SETUP.md`;
   exit code 0, need the lead's sign-off). It skips `tests/fixtures/scan/**` and `docs/wip/**` in
   `--diff` mode; the test calls it on the fixture files directly. `.github/workflows/ci.yml` (ubuntu +
   windows, pinned ffmpeg with SHA-256 or distro package; decide and record), `.gitignore` +=
   `.claude/worktrees/`.
   Ready: `tests/test_scan_injection.py`: a fixture with a zero-width space and an agent-addressed
   override line -> hard findings; a clean fixture -> none; a diff touching `AGENTS.md` -> notice
   only, exit 0; a diff touching only `tests/fixtures/scan/` or `docs/wip/` -> nothing.
6. **Installer licences** (by spec). `packaging/licenses/`: AGPL, NOTICE, THIRD_PARTY, ffmpeg COPYING
   and the source URL of the exact build, Platform-Tools terms; spec `datas`. Record `ffmpeg -version`
   configure line; `--enable-nonfree` -> stop and report to the lead.
   Ready: G7 build lists `licenses/` in the bundle (lead).
7. **Site page** (by spec, site repo). Risk block, non-affiliation line, download without e-mail,
   separate unticked newsletter form, data text with Telegram and retention, mandatory "I have read the
   risks" tick before download (stored locally, not sent). Not deployed by the lane.
   Ready: site build passes; page text grep for "fully reversible" = 0.

## Negative control

Stage 1 and 5 tests: `python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-goggles-link --ref f27650e --files orchestrator/notices.py scripts/scan_injection.py -- python -X utf8 -m pytest -q tests/test_notices.py tests/test_scan_injection.py`
must print `NEG OK`. Text-only stages have the grep checks as their gate.

## Status
- [x] 1 notices (tests/test_notices.py 6 passed, NEG OK)  - [x] 2 SECURITY/warnings/FAQ  - [x] 3 README etc. (relative links checked by ad-hoc script: 0 missing; scripts/gates.py link check comes with stage 5)  - [x] 4 agent docs (CLAUDE.md pointer was in base; AGENTS/AGENT_SETUP/llms.txt fixed, docs/agent-map.md new; scan_injection check waits for stage 5)
- [x] 5 gates/CI (tests/test_scan_injection.py 6 passed, NEG OK vs train-1; gates.py on this branch: G1 G2 G3 G4 G6 LINKS PASS, G5 FAIL = base ruff findings; G6 = 0 hard, 3 notices AGENTS.md AGENT_SETUP.md llms.txt + ci.yml when committed)
  Decisions: CI ffmpeg = Ubuntu distro package via apt (signed archive), windows job skips G2 (no unpinned download); G5 runs as a non-blocking CI step until the lead commits a ruff config (request to lead); G6 base = PR base branch, HEAD~1 on push; actions pinned by major tag, not SHA (SHAs not verifiable offline: lead may pin). New binaries = added files only (modified binaries such as goggles-mods/dist are not hard findings). G3 takes ~150 s locally.
- [x] 6 licences (packaging/licenses/: AGPL, NOTICE, THIRD_PARTY, ffmpeg GPLv3 text (copied from Git's COPYING3, no network) + ffmpeg-SOURCE.txt with configure line, no nonfree; Platform-Tools NOTICE; spec datas -> licenses/. G7 bundle listing and release ffmpeg configure re-check are the lead's)
- [x] 7 site page DONE without the e-mail-optional variant. Reason: owner decision of 1 Dec 2026, the download STAYS behind the e-mail form, so F4 "download without e-mail" is dropped (no api/server.py change). The switch stays at EMAIL_OPTIONAL=false (e-mail required), the newsletter box stays separate and unticked, and the page now says in 4 languages what the required e-mail is for: safety and compatibility notices about this program (critical update, withdrawn version); news only with the separate box (site commit d831c83 on local branch t1-c-texts, build 38 pages OK, not deployed, not pushed). Earlier state: (site repo branch t1-c-texts (renamed from goggles-1.3-texts, local only, not pushed), commit e946a48 in C:/dev/shramko-drony-bydgoszcz; 4 languages; build 38 pages OK; grep fully reversible/stock state = 0 in web/src and web/dist; risk block + non-affiliation line (hero and footer) + mandatory local risk tick + separate unticked newsletter box; data text with Telegram and retention. Switch: const EMAIL_OPTIONAL=false in GogglesPage.astro, default = e-mail required; flipping needs a server change in api/server.py parse_lead/download_offer first (not done, api is outside the lane). Not deployed. web/dist is untracked/ignored. Site has no CLAUDE.md of its own: nothing to finish there.)

## Cost notes
- Run 1: stage 1 only; most turns went to reading plan files. Cheaper: lead pre-pastes the text blocks into the lane file.
- Run 2: stage 2 only; cheap (one read batch). Cheaper if the lane file lists which README phrases stage 3 must also fix.
- Run 3: stage 3 only; one read batch plus two edit scripts. Cheaper if the lane file listed the README sentences that claim 'temporary' and 'licensing'.
- Run 5: stage 5 only; most turns went to ruff findings on new files and to the Write tool turning \u escapes into literal hidden characters (scanner flagged itself). Cheaper: a committed ruff config and a note "build hidden-char sets from integers, never escapes".
- Run 4: stage 4 only; one read batch plus one edit script. Cheaper if the lane file said CLAUDE.md and the Mac move were already done in the base.
- Run 6: stage 6 only; the GPL text had no network source (used Git's COPYING3) and /tmp differs between bash and python. Cheaper: lane file names a local GPLv3 copy.
- Review (independent): 7 turns; most went to pulling the text diff apart from the 21k-line licence blobs. Cheaper: the lead's diff command excludes `packaging/licenses/*.txt` by default.
- Run 7: stage 7 only; a heredoc python script silently did not apply (cat > /dev/null swallowed it), cost two turns and a long build wait. Cheaper: always write edit scripts with the Write tool and check git status right after.
- Review fixes (UNINSTALL_DONE stock-state claim, stage 7 F4 open + site branch rename): 5 turns; cheap because the review named exact lines and fixes. Cheaper still: banned-phrase list kept in one place shared by tests and site grep.
