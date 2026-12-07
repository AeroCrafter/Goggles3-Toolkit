# Train 1.6.1: the window works the way people use it (Integra, 360, Simulator, Report), then languages

Base: `origin/main` bd7463c (1.6.0). Branch `train-161`. Lead 27. Device-safety rules, gates, release order:
`docs/wip/train-plan/00-common.md` (unchanged). Evidence of the field bugs: lead folder
`C:/dev/ggl-wt/review-27/firststart/diag-a.md` (owner's own reports A-20261205-0005, his PC: Integra `e3t`,
Windows 11, Intel UHD + RTX 3070 Laptop).

## Owner's words (05.12, translated; verbatim Russian in the vault brief)
- New PC, 1.6.0, goggles connected, Virtual Flight opened, Start: the window acted as if it works, the goggles kept
  the DJI screen; only Stop + Start gave the picture. "Re-check this."
- DeoVR does not open with the Integra. With no gyro, YouTube/DeoVR must still open to watch any video; warn that 360
  has no head turning there, normal videos play. Why stop the stream to open the 360 tab? Same for all goggles: if the
  stream runs, the click just opens the site.
- Own video: tested on very small files; say it is a test function for small files.
- Texts with command-line keys ("Run with ...") are junk for users: remove.
- Report a problem: the red "problem" at the bottom left does nothing on click; it must open the report. Report must be
  a separate, clearly visible button on every screen, not a menu item.
- Simulator tab: Start says go to DJI Virtual Flight and activate it, although it is active.
- Integra is not experimental: we have it and it works. Goggles 2 stays experimental (not tested by us).
- If the order of steps matters (goggles off when plugged, then on), tell users where needed, only if it matters.
- The window in every language with a language picker; each language is a newcomer task.

## Lanes (one owner per file; at most 3 at once; each lane: plan file with `## Status`, `## Cost notes`)
| Lane | Stages | Owns files | Needs |
|---|---|---|---|
| `u161-ux` | S1 Integra flows: Simulator Start really starts an Integra; 360 tab while streaming on any goggles (Goggles 3: switch to the head-tracking 360 session by itself; Integra/Goggles 2/no gyro: open the site in the streamed desktop + note "no head turning, flat video fine"); Integra supported (no risk box, Goggles 2 keeps it). S2 Report button on every screen + clickable status line; remove CLI-key texts; own video = "test function, small files"; "before Start" steps per model (only steps that matter, from diag). S3 report model field (`orchestrator/feedback.py:310,465`). | `gui/**` except `gui/stream.py`; `orchestrator/feedback.py`; the web360 refusal/routing in `shramko_goggles_link.py` (1249-1252 region) | review + goggles adversary (S1 changes which path starts on which goggles); live acceptance A-UX |
| `u161-f1` | Integra first Start: the window must not say "showing" on the sending signal alone (honest text + what to do), and a fix candidate for the ignored first session after Virtual Flight opens (hypotheses in diag-a.md §2) | `gui/stream.py`, `orchestrator/bridge_goggles2.py` (after devilcg #148 is merged to main and pulled into train-161) | review + adversary; live on a real Integra (owner's hands: plug it here) |
| `u161-tn` | TN000 #159 (after his fixes) as merged-in PR, live G8 Goggles 3 per `review-27/intake/adv-tn000.md` | `orchestrator/eyepiece_pc.py`, `orchestrator/gpu_probe.py` (his) | adversary done; live G8 |
| `u161-i18n` | after `u161-ux` S2 merges: string table + picker + ru/uk/pl (plan: `review-27/i18n/plan.md`) | `gui/ui/**`, new `gui/i18n/**`, UI strings in `gui/*.py` | review; window screenshots per language |
| `u161-quality` | (owner 05.12 ~14:56) Quality screen: per chip a "what changes" line (was -> now: fps, Mbit/s, buffer, encoder preset) and what it leads to; a current-settings table while streaming with the last change and its reason (new `settings` event); "Manual settings" (collapsed, ranges only, warning, "Back to defaults", a "manual on" mark on Home); the chips also drive the bridge (Integra/Goggles 2: `--fps=`, `--bridge-bitrate-mbps=`); a line with the person's screen size. Never offer the 56,000-byte frame cap. Research: `C:/dev/ggl-wt/review-28/quality/stage-a.md` | `gui/ui/screens/picture.html`, `home.html`, `shell.html` (chip), i18n tables, `gui/home.py` (`quality_plan`, settings with range checks), `gui/goggles.py:start_bridge`, `gui/stream.py` (settings event), `gui/jsapi.py` (lead) | after `u161-i18n` merges; review + goggles adversary |
| next train `u162-res` | (owner 05.12 ~15:00) opt-in "switch the screen to 1920x1080 while streaming" (`--match-display`: web360's `DisplayHold` + the no-resize chain outside `--web360`): measured 4K->1080 CPU 39.4 ms/picture vs 1.45 ms on the no-resize chain (`review-28/quality/stage-a.md` §6). Off by default; live: Stop, window close, hard kill then next start, exclusive-fullscreen game, two monitors, 16:10 | `orchestrator/eyepiece_pc.py`, `web360/display.py`, `shramko_goggles_link.py` | own train behind a flag; does not hold 1.6.1 |

## Live acceptance A-UX (new, mandatory before 1.6.1; add to checks.md): the built installer, the real window, every
tab on every goggles we have: Home Start/Stop/Start; 360 tab (DeoVR, YouTube) while streaming and while stopped;
Simulator Start; Report button from each screen (report reaches the hub inbox, marked test); camera judges every
"showing" claim. Goggles 3 here; Integra when the owner plugs it in.

## Contracts between lanes (lead 27)
- C1 Goggles 2 consent: the launcher option `--goggles2-consent` (added by `u161-ux` in `shramko_goggles_link.py`,
  passed ONLY by the window's `start_bridge(True)` after the risk box on the Goggles screen) is handed to the bridge as
  `goggles2_consent=True`; `u161-f1` makes `orchestrator/bridge_goggles2.py` refuse a device whose identity answer says
  Goggles 2 when it is False, with "These are DJI Goggles 2 (experimental): open the Goggles screen and confirm the
  risk box first." Integra never needs it.
