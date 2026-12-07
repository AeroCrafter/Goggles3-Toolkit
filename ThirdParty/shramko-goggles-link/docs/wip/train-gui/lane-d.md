# Train GUI, lane D: "Simulator" and "Community" tabs

Task: `C:/dev/ggl-wt/review-25/gui-d.md` (lead 25, 04.12). Spec: plan `review-24/gui-train-plan.md` §14, rules §13
U1-U4. Worktree `C:/dev/ggl-wt/gui-d`, branch `gui-d` from train-gui `e6541c8`. Read-only screens: no goggles, no
adb, no USB.

## Entry points
| What | Where |
|---|---|
| Simulator API | `gui/sim.py` `SimApi(session, emit)`: `links()`, `open(kind)`, `state()`; whitelist `LINKS` |
| Community API | `gui/community.py` `CommunityApi(session, emit)`: `feed()`, `open(url)`; `validate()`, `view()`, `fetch_published()`, `http_get()` |
| Contract | `gui/jsapi.py` classes `SimApi`, `CommunityApi`, `NAMESPACES` `sim` / `community`, `SIM_LINK_KINDS`, `COMMUNITY_FEED_URLS`, `COMMUNITY_KINDS`; `Desktop(..., sim=, community=)` |
| Wiring | `gui/host.py` `build()` (two `lane_handler` lines), `TYPES['.webp']` |
| Screens | `gui/ui/screens/sim.html`, `gui/ui/screens/community.html`; manifest + shell nav entries `sim`, `community` |
| Data | `gui/ui/community/snapshot.json` (bundled), `gui/ui/community/andrii-shramko.webp`; cache `%LOCALAPPDATA%\ShramkoGogglesLink\community.json` |
| Feed builder | `tools/community/build_feed.py` (CONTRIBUTORS.md + `docs/community/extras.json` -> snapshot) |
| Tests | `tests/test_gui_sim.py`, `tests/test_gui_community.py` |

## Owned files
`gui/community.py`, `gui/sim.py`, `gui/ui/screens/sim.html`, `gui/ui/screens/community.html`, `gui/ui/community/`,
`tools/community/build_feed.py`, `docs/community/extras.json`, `tests/test_gui_community.py`, `tests/test_gui_sim.py`;
in `gui/jsapi.py` the `sim` and `community` namespaces; in `manifest.json` / `shell.html` the two nav entries; icons
`sim`, `people`, `star` in `icons.svg`; spec block `# --- lane D: gui modules/datas ---`.

## Stages
1. Contract + Simulator tab (jsapi namespaces, host wiring, sim.py, sim.html, nav, icons, tests).
2. Community tab (community.py, schema, build_feed.py, snapshot, community.html, tests).
3. Spec block, `tests/test_gui_*` + ruff, NEG on e6541c8.

## community.json schema (1)
```
{"schema": 1, "generated": "YYYY-MM-DD",
 "author": {"name", "login", "url", "about"},
 "review_hosts": ["youtube.com", ...],            # only hosts the program also knows (community.KNOWN_REVIEW_HOSTS)
 "people": [{"login", "name", "url",
             "kinds": {"code": n, "goggles_test": n, "translation": n, "bug_report": n, "review": n,
                       "idea": n, "help": n},    # no "recommendation" since lane gui-andrey (04.12); an old feed with it is accepted, the kind ignored
             "latest": [{"date": "YYYY-MM-DD", "kind", "what", "link"}]}],
 "join": [{"action", "how", "link", "screen"}]}   # screen: optional, only "report" (a button to that tab)
```
Validation (`community.validate`): top level must be an object with `schema` 1 and a `people` list, else the whole
file is refused (next source). Unknown fields dropped; strings without control characters, capped (name 80, what
160, how 200, action 60, about 160); counts int 0..100000; at most 1000 people, 20 `latest` each, 12 `join`; dates
must be real `YYYY-MM-DD`; a URL stays only if `https`, no user/port, host `github.com` or a listed review host
(else it becomes ""). A person needs a login (GitHub rules) or a name. Steps by the person's own total: 1 =
Supporter, 3 = Contributor, 10 = Core (a label, never a place). Everyone = alphabetical by shown name,
case-insensitive. Board (lane gui-andrey, owner 04.12: "не нужно каких-то ежедневных ... за одну неделю
отличившихся"): the honor board of the week = people with a `latest` entry dated in the 7 days ending at
`generated` (inclusive; no valid `generated`: the newest entry date), one row per person with up to 3 of that week's
entries, newest first; people by their newest date, the same day alphabetical; at most 8 people; no ranks. The feed
is rebuilt weekly (line E) with `build_feed.py --date <today UTC>`, a release snapshot with `--date <release day>`:
`generated` is the build day, so a quiet week shows nobody (review M1, lead 26). Without `--date` it is the newest
entry date; `--check` ignores `generated`.

Sources in order: published (raw.githubusercontent `update-feed`), jsDelivr mirror; GET only, 3 s each, 256 KB cap,
https-only redirects; a valid one is cached; else the cache; else the bundled snapshot. The fetch runs in a worker
thread joined with a cap, at most once per 30 min per process.

## Decisions
- CONTRIBUTORS.md "In progress (not merged yet)" is not counted: no contribution has landed yet; lane E can add them
  from GitHub data. "Maintainer" is the author card, not a person on the board.
- Window links never navigate the window: buttons call `community.open(url)`, which opens only URLs of the data shown
  (validated) or the fixed GitHub links; `sim.open(kind)` takes a kind, never a URL.
- Avatars are initials in a coloured circle (no remote image in the window).

## Status
- [x] Stage 1: contract + Simulator tab. Lead-file touches (pins updated, report to lead): `gui/host.py` build() +
  `.webp` type, `tests/test_gui_contract.py` PLANNED + 10 screens + lane D, `tests/test_gui_ui_rules.py` nav main 6,
  `tests/test_gui_host.py` 10 screens. `tests/test_gui_sim.py` + affected gui tests: 108 passed; ruff clean.
- [x] Stage 2: Community tab + build_feed + snapshot (25 people from CONTRIBUTORS.md, dates from `git blame`: all
  2026-12-01..04 because the lines were last rewritten then). Spec block added. `tests/test_gui_community.py` +
  `test_gui_sim.py`: 54 passed; ruff clean; `node --check` of both screens' scripts OK. Found by the TTL test: a
  self-deadlock (`_show` under the lock), fixed.
- [x] Stage 3: `tests/test_gui_*.py` 322 passed (34 s); ruff clean on gui/, tools/community, touched tests. NEG on
  e6541c8: all lane D files -> `NEG OK` (collection fails: no gui.sim); only host/manifest/shell/icons/spec -> `NEG OK`
  (4 failed, 50 passed: wiring, nav icons, spec block).
- Not verified: nothing rendered (no window by task rules), so the look, the photo, initials, badges and the
  `screen`-event load are read, not seen; no real GET (the `update-feed` branch and its `community.json` are lane E's,
  until then every start falls back to the cache / snapshot); the GitHub links (Discussions, the `level: 20$-chat`
  label, `issues/new/choose`) are taken from CONTRIBUTING.md, not opened.
- Requests to the lead: (1) lead/lane-A files touched for the wiring: `gui/host.py` build() + `.webp`, pins in
  `tests/test_gui_contract.py`, `test_gui_ui_rules.py` (nav main = 6), `test_gui_host.py` (10 screens). (2) Before the
  1.6.0 build run `tools/community/build_feed.py --check` (exit 1 = rebuild the snapshot after CONTRIBUTORS.md moved).
  (3) A first-run pytest of this lane deadlocked on the bug fixed in stage 2 (background task `bzde79eld`); the main
  session stopped it after the report, nothing of it is left running.

## Cost notes
- Lane D (04.12): most turns went to reading the contract surface (jsapi, host, shell, rules tests, lane A notes) and
  one hung pytest (a self-deadlock, found only because the run had no timeout). Cheaper: always run new tests with
  `timeout N ... -o faulthandler_timeout=20` from the first run; a ready list of "files that pin the screen count /
  nav / namespaces" in lane-a.md would have saved two test rounds.

## Status (gui-community-note)
Done: "Did I forget someone?" note + LinkedIn/GitHub Discussions link buttons on Community, LINKS author_linkedin, test added. 423 gui tests pass.

## Cost notes (gui-community-note)
Few turns; reading the existing screen and test helpers once was enough.
