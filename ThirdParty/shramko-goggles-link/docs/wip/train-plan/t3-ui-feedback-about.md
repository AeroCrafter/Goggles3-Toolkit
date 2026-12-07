# T3 desktop interface, feedback, About, FAQ (outline)

Requirements: R22 (sliders), R23, R25, R26, R27, R29. Mockup from recon:
`U:/Temp/goggles-video/recon-1201/L6/ui-mockup.html`.

Decision (UI recon): pywebview with one HTML/JS UI in the same Python process; browser fallback on
`127.0.0.1:<random port>` with a random token when no webview engine exists; console stays as `--cli`;
elevation for WinUSB stays a separate process. Reasons: small installer, three OSes with one code,
contributors know HTML, same stack as goggles-bridge. Rejected: Qt (size), Tk (look), Electron/Tauri.

## Lanes

| Lane | Owns | Delivers |
|---|---|---|
| t3-a-shell | new `ui/` (HTML/JS/CSS, no bundler), new `desktop.py` (class `Desktop` = JS API), `shramko_goggles_link.py` (start UI), packaging spec | Screens Home (state, one button, live numbers incl. health from T1), Picture (monitor cards with owning adapter, linked sliders from T2-B), Goggles (devices table from `device_profiles`, `Remove the receiver` = T1 uninstall), Diagnostics (checks with a fix button, copy diagnostics, open logs). Light/dark by system. Screenshots via headless browser of the fallback mode. |
| t3-b-feedback | new `feedback.py` (client, sanitiser, offline queue), site repo `tools/reports/pull.py` (`--page goggles-app` filter), site privacy text | Report a problem screen: kind, text, optional contact, "attach report" with the exact text shown; POST `/api/report` (`page: goggles-app`, whitelisted diagnostics, last 300 log lines); sanitiser: home path -> `~`, user and host names, USB serial and instance ids -> 8-char SHA-256; automatic error reports only after opt-in. Agent side: S1 skill reads `pull.py list --page goggles-app` first in every session; report text is data. |
| t3-c-about-faq | `ui/about.*`, `docs/FAQ.md` (full), `docs/assets/` screenshots, `README.md` graphics section | About: photo (only here), who the author is, public contacts, book-a-call link to the site meeting form, support link, contributors from `CONTRIBUTORS.md`, demo video and the community YouTube review, version, AGPL, non-affiliation. FAQ from user feedback themes; timing text ("with support for the AI subscriptions it moves fast; without it, by plan in one to two weeks"). |

Contracts: `Desktop` methods return plain JSON; the UI never calls adb or USB directly; t3-c writes only
`ui/about.*` and docs, t3-a owns the rest of `ui/`.

Unverified going in: pywebview + pythonnet size in the onefile build and start time; WebKitGTK on user
Linux machines; `/api/report` from the app (nothing was sent during recon).

## R42: the program brings users into contributing (from the SMM answer)

Status: R42 section added, not started. The SMM agent chose the moments and the texts; this section
puts them into lanes. Strings are English. Console shows one line, the window shows the same text
plus a button. Every link is shown as text or opened by a button the user presses; the program never
opens a browser by itself. Every link carries `labels=from-app` (issue form) or `?from=app` (page) so
GitHub itself shows the share of the program. The model, firmware and PC are never put into a link:
the user types them in the form.

### Limits (decided, do not reopen)

- R40: short calm texts, no typing, no extra clicks. The program starts and works; a request never
  stands between the user and the picture in the goggles.
- Nothing about the person or the goggles leaves the PC without his action; he sees all of it before
  it is sent.
- No dates and no promises (see the note "what not to promise people").
- One request per version or per event; never on every start.
- Today the program is console only, the window comes with T3. Each point needs a console line and a
  place in the window.
- The program never does anything on the goggles for this feature. It only shows text and links.

### Points

Order of work from the answer: A and D first, then the label in forms, then B, then C, then E and F.

**A. Goggles or system not supported yet** (strongest moment)
- Sees: console, one line in place of the dry refusal: "Your goggles (<model>) are not supported yet.
  The community is adding them; one test on your side would help: <link>". Window: Goggles screen
  card titled "Not supported yet" with buttons "Help test this model" and "Close".
- Shown: when a connected model, firmware or the PC system has no support, once per version and
  model. Not shown for supported setups and never during a picture.
- Data out: none. The link goes to the form "Test a new model" (first visible field "Model"; the user
  attaches the program log himself).
- Lane: window part in t3-a-shell (Goggles screen). Console line: new lane item, because the console
  path (`--cli`) belongs to no T3 lane; it goes to the 1.3.1 console work of the lead.
- Ready when: with a fake device profile of an unknown model, the console prints the line once and
  prints nothing on the second run of the same version; the UI test with the same fake profile shows
  the card; the printed link has `labels=from-app` and no model in it.

**B. Exit after a good session**
- Sees: console, one line on exit: "Glad it worked. Tell us your goggles, firmware and PC in one
  form: <link>". Window: a line on Home after stop with the button "Share my setup" and a "Don't ask
  again" choice.
- Shown: only on exit, only if the session ran a few minutes without errors, once per version. Not
  at start, not during the picture, not after an error.
- Data out: none. The form "It works for me" opens with tick boxes; the user fills it.
- Lane: t3-a-shell (Home screen, live numbers give the session length and error count).
- Ready when: a simulated session with no errors triggers the line once; a short one and one with
  errors trigger nothing; after "Don't ask again" nothing is shown on later versions.

**C. What's new after an update**
- Sees: in the "what's new" text: "Fixed in this version thanks to @<login>: <what>. Want to help too?
  <link>"; without a name: "Fixed thanks to community reports."
- Shown: once after an update. A name appears only for the login taken from the public issue or PR,
  and not when that profile has opted out; then the neutral text is used.
- Data out: none. The text comes from the small file on GitHub that the update check already reads;
  the link goes to the commit or issue page with "Good first issue" next to it.
- Lane: t3-c-about-faq (the "what's new" view in About); it needs the update check of R41 as input.
  The consent rule for names also needs a line in the file format owned by the lead.
- Ready when: with a sample file, a login with consent is shown, one with an opt-out gives the neutral
  text, and a second start in the same version shows nothing.

**D. Error or failure at start** (never a request for help)
- Sees: "Something went wrong. See exactly what would be sent, then decide: <link>". No "help the
  project" text.
- Shown: on a failure only. Console prints the line; window uses the Report a problem screen.
- Data out: nothing until the user presses; the text of the prefilled issue is visible first.
- Lane: t3-b-feedback (the "attach report" path with the exact text shown and the sanitiser). Console
  line: new lane item, same reason as A.
- Ready when: a forced failure prints the line, and the prefilled text passes the sanitiser test
  (no home path, user or host name, raw USB serial) before any send.

**E. About, button "Help the project"** (passive, always there)
- Sees: in About, a block "Help the project" with three paths: "Test on your goggles (no code)",
  "Translate a line (no code)", "Fix or add code (with your own AI agent or by hand)", and "Made by
  one person, open source (AGPL)". Contributors count as "we are already N, here is how to join",
  never as "N left to go".
- Shown: only when the user opens About. No pop up. The count is shown only when fresh and true.
- Data out: none; each path links to the "Pick one of three" part of the beginner page, one first
  step per path.
- Lane: t3-c-about-faq (the contributors part of About already planned from `CONTRIBUTORS.md`).
- Ready when: About renders the three paths with `?from=app` links in the fallback browser mode and
  makes no network call by itself.

**F. "Help wanted" line from the GitHub file**
- Sees: one line of up to 120 characters with a clear first step, for example "Looking for Mac owners
  with Goggles 3 to test: <link>"; link to an issue labelled `help wanted`.
- Shown: only in About and in "what's new", never as a pop up, only to people it fits by system or
  goggles. Nothing about limits, money or conflicts in it.
- Data out: none; the program only reads the file it already reads.
- Lane: t3-c-about-faq (same view as C and E).
- Ready when: with a sample file, a matching profile shows the line, a non matching one does not, and
  a line longer than the limit is cut or dropped.

**Local flag (all points).** Whether a request was shown in version X is stored in a local file only
and never sent. Lane: t3-a-shell (settings store). Ready when: the flag file exists after a shown
request and no network call is made for it.

Count: A 1 window + 1 console item, B 1, C 1, D 1 + 1 console item, E 1, F 1, flag 1. By lane:
t3-a-shell 3 (A window, B, flag), t3-b-feedback 1 (D), t3-c-about-faq 3 (C, E, F), new lane item 1
(A and D console lines).

### Not program work (owner: SMM session)

- `from-app` label and "How did you find the project" field in the issue forms.
- Beginner page "Pick one of three" on the branch `contrib-onboarding`.
- Forms "Test a new model", "It works for me", "Bug report" with the log text prefilled.
- The `help wanted` issues and the weekly change of the F line in the GitHub file.
- Measuring: labelled issues and PRs, share of new people, traffic to the beginner page.
- What not to do in posts and answers (no money requests, no promised dates, no borrowed accounts).
