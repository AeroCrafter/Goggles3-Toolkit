# Train 1.6.2: the shipped receiver's double free (#174), the PC screen at 1920x1080 while streaming, Turkish

Base: `origin/main` adb7d6e (1.6.1). Branch `train-162`. Lead 30 (05.12). Device-safety rules, gates, release order:
`docs/wip/train-plan/00-common.md` (unchanged). Lead's folder: `C:/dev/ggl-wt/review-30/`.

## Owner's words (05.12, translated; verbatim Russian in the vault brief)
- ~15:00: with a big PC screen the program spends time shrinking it for the goggles; could the PC's own screen be set
  to the resolution that lowers the delay and the load from the start? Maybe people already do this.

## Lead 30 decisions
- The receiver train keeps lead 29's order #174, then #161, then #172; #161 is stacked on #160 (TN000: "take it after
  #160"), and #160/#161 are large (+3651, +7462) and conflicting. So 1.6.2 carries #174 alone on the goggles side; #160,
  #161, #172 are the next car (1.6.3). The fix of a shipped bug does not wait for a big opt-in feature.
- `u162-res` is opt-in, off by default in 1.6.2: it changes the person's screen (black once at Start and Stop, icons
  move) and the restore after a hard kill is proven only by `restore_stale()` at the next start. The Quality screen
  offers it in one line when the monitor is larger than 1920x1080 or not 16:9. Default-on for big monitors is a later
  decision on field reports.
- #180 (Turkish, data only, two clean reads) merges to `main` on its own; the train absorbs `main`.

## Lanes (one owner per file; each lane: plan file with `## Status`, `## Cost notes`)
| Lane | What | Owns files | Checks |
|---|---|---|---|
| `u162-rx` | #174 TN000 merged in (merge commit keeps authorship); `build.sh` applies `patches/natartos-f51ba1d-fixes/*.patch` to a clean copy of natartos `f51ba1d`; `dist/` rebuilt with NDK r26d: only `eyepiece_bridge` changes, SHA-256 equal to TN000's `e7bae1f7...ebc43`; texts say the receiver is natartos `f51ba1d` plus the listed patches | `goggles-mods/**`, `THIRD_PARTY.md`, `NOTICE`, new tests `tests/test_receiver_build_*.py` | review + goggles adversary (one agent, the diff without the binary is small); live G8 |
| `u162-res` | `--match-display`: outside `--web360` the captured monitor goes to 1920x1080 (highest refresh >= 60 Hz) for the session with `web360/display.py` `DisplayHold`, and the Goggles 3 sender takes the no-resize chain; restore on every end; Quality screen line + toggle (en, ru, uk, pl; tr falls back) | `eyepiece-pc/eyepiece_pc.py` (session start only), `web360/display.py`, `shramko_goggles_link.py` (flag), `gui/home.py`, `gui/jsapi.py`, `gui/ui/screens/picture.html`, `gui/ui/i18n/{en,ru,uk,pl}.json`, new tests | review (PC side; adversary only if it touches the goggles path); live G8 |

## G8 for this train (Goggles 3, lead, once, under the lock)
- R1 upgrade: goggles with the 1.6.1 receiver on them (`sha256sum /vendor/natartos/apps/eyepiece/eyepiece_bridge`
  = the 1.6.1 hash) -> Start of the train build -> the new hash on the goggles, picture, Stop, goggles stock
  (enforcing, `/vendor` ro, no our processes).
- R2 a 5-minute stream with Liftoff, Stop and window close; no new lines in the bridge log beyond 1.6.1's.
- R3 `--match-display` on the 4K monitor: Start -> 1920x1080 >= 60 Hz, picture, Stop -> the monitor's mode back;
  same with window close; CPU per picture against off (sender stats line).
- R4 path from zero after a power cycle (owner's hands, one request) with the train build.
- Not on goggles: the double-free trigger itself (needs a missing framebuffer); TN000's ASan run in the simulator is
  the evidence, our check is the code read + the rebuilt hash.
