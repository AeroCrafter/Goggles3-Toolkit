# Train GUI, lane C — Report a problem (front end over orchestrator/feedback.py)

Branch from `train-gui`. Contracts: `gui/jsapi.py` (`ReportApi`, `REPORT_TRIGGERS`, `REPORT_GROUPS`, event
`report_offer`), plan section 7. Reuse, do not rebuild: collection, scrubbing, preview files, sending and the
offline queue already exist and are reviewed (t3-d, ADV-19, r20). This lane does not edit `feedback.py` or the
launcher; a needed hook is a request to the lead.

## Entry points (v1.5.0)
- `orchestrator/feedback.py`: `ENDPOINT`, `PAGE`, `TRIGGERS`, `GROUPS`, `DEFAULT_TICKED`, `sanitise()`, `collect()`,
  `Report` (`toggle`, note/contact, `write_preview`), `fit()`, `sha256()`, `send()`, `queue_flush_async()`.
- Launcher: `shramko_goggles_link.report_build()`, `report_show()`, `report_send()`, `on_key()` (the console R/S),
  `feedback_start()`, `REPORT_URL`, `OFFER_ERROR` / `OFFER_TROUBLE` / `UNCLEAN_LINE`, `FB`.
- Site: `shramko-drony-bydgoszcz/api/server.py: parse_app_report()`, `_app_report()`; agent read `tools/reports/pull.py`.

## Owned files
`gui/report.py`; `gui/ui/screens/report.html`; `tests/test_gui_report.py`.

## Stages
- **C1 build, tick, preview** — `build(trigger)`, `toggle(group)`, `set_note(text, contact)`, `preview()`; the screen
  shows the exact preview text and its SHA-256; groups 4 and 5 never pre-ticked. Done: `test_gui_report.py` — shown
  text equals the preview file byte for byte; every change writes a new preview file; default ticks {1, 2, 3}.
- **C2 one consent, send / queue** — `send()` sends exactly the last preview through `report_send` / `feedback.send`
  with a local stub URL in tests (`REPORT_URL`); offline → queue. Done: nothing is sent without `send()`; a dead
  URL leaves a queue file; the payload passes the site's `parse_app_report` (run against the site function with a
  copied body, no network).
- **C3 offers** — the `report_offer` event where the console prints `OFFER_*` (error, trouble, unclean last run) →
  a banner with "See the report". Done: event payload test for each trigger.

## Live checks (lead, G8)
8. Report a problem → preview, Send, the report on the hub (`pull.py list`, page goggles-app), serials hashed, the
   ticked groups only.

## Status
- [x] C1 build/toggle/set_note/preview (gui/report.py), screen gui/ui/screens/report.html
- [x] C2 send via launcher report_send, queue, refused -> copy + GitHub issue fallback
- [x] C3 report_offer events (error, trouble, unclean) chained onto Session._emit_fn; banner "See the report"
- [x] tests/test_gui_report.py 11 passed; NEG OK (collection error on old ref). Session options: one line in gui/stream.py (Session.last_options)
- not verified: the screen in a real window (no live run by rule); javascript only read, not executed

### Stage 2 (UI): owner's rules U2-U4 on the report screen (lead 25, task review-25/gui-bc-stage2-ui.md)
- [x] `git merge gui-a-ui` (lane A 3b kit: icons.svg, `ggl.act` / `ggl.progress`): clean, merge cc8025c.
- [x] `report.html` in three steps (`data-stage`, shown only by `stage()`): start = one sentence + "Build the report"
  (no build before the click any more); built = Problem / Idea, What happened, Contact, Attach, the report under a
  closed "What will be sent" + Send; done = one result sentence (sent / saved in the queue, Python's own text) +
  "Build a new report". A failed send stays in built: one sentence + Copy the report + Open GitHub issue (only then).
  A failed build: one sentence under Build. Offer banner hidden until a `report_offer` event (replayed if it came
  before the screen loaded); its "See the report" builds that trigger. Build and Send go through `ggl.act` with their
  own progress blocks. Icons on every button, choice and summary. The "No network? ... next start" note dropped
  (a promise; the queued result text says it).
- [x] Tests `tests/test_gui_ui_rules_c.py` (8, static; helpers from lane A's `test_gui_ui_rules.py`): icons +
  labels, script icon names in the sprite, start = one sentence + only Build, form / report / Send only in built,
  no build before the click, done = one sentence + one button, fallback only in the failed-send branch, banner only
  in the offer handler, Build / Send through `ggl.act` with progress, no external URL, no HTML strings. NEG on
  cc8025c (`--files gui/ui/screens/report.html`): **NEG OK** (7 failed, 1 passed). `tests/ -k test_gui_`:
  **123 passed**; ruff clean; script passes `node --check`.
- Not verified: nothing rendered (no window by rule, no headless browser in venv313); clipboard and `window.open`
  of the GitHub fallback in WebView2 are read, not run.

## Cost notes
- stage 2 UI (B+C worker, ~20 replies): most turns went to my own static-test regexes (string literals inside the
  first argument of `setIcon`); cheaper: lane A exporting a ready `icons_in_script()` helper next to `has_icon`.
- worker 1 (~20 replies): most turns reading launcher/stream contracts; the lane doc naming where session options live would have saved them.
