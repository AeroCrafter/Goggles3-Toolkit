# Train 1.6.3: head tracking in the simulator (Goggles 3), then the laptop picture quality

Base: `origin/main` 6e9967c (1.6.2). Branch `train-163`. Lead 30 (06.12). Device-safety rules, gates, release order:
`docs/wip/train-plan/00-common.md`. Lead's folder: `C:/dev/ggl-wt/review-30/` (`decisions.md`).

## Owner's words (06.12 ~01:10, translated; verbatim Russian in the vault brief)
- Integra + DeoVR: the video plays, no lag, but turning the head does nothing.
- "We have a simulator. I opened it. Everything works, but the gyroscope does not work in the simulator either. Is
  it the app or the simulator? ... In the simulator there must be a way to turn the goggles' gyroscope on or off. On
  by default." "The gyroscope works in DeoVR on Goggles 3; in the simulator it does not."
- On the laptop where the Integra was, Goggles 3 show compression problems every second (1.6.1); Integra clean.
  DeoVR on Goggles 3 lags badly; on the Integra no lag. "Think how to fix and fix it."

## Lead 30 decisions
- Simulator gyro = both sides. The simulator side (head look + a goggles-gyro toggle, default on) is a separate
  session on ShramkoGSFPV (owner allowed it); its result: `C:/dev/ggl-wt/review-30/gsfpv-headtrack-result.md`.
  This train does the program side.
- Integra has no head pose over USB (research `review-30/integra-headpose-research.md`); not in this train.
- Laptop quality (`review-30/laptop-g3-diag.md`: IDR every 1 s through a ~2-frame CBR buffer on QSV low_power;
  DeoVR page drawn slowly on the Intel GPU): lane `u163-q` after the laptop's A/B (vault task "задание ноутбуку,
  Goggles 3 качество и DeoVR (06.12)") picks the direction.

## Contract with the simulator (fixed by the lead; both sides implement it)
The program dispatches on the page's `window`, about 100 times a second:
`window.dispatchEvent(new CustomEvent('shramko-headpose', {detail: {yaw, pitch, roll, t}}))`; degrees; yaw > 0 head
turned right, pitch > 0 head up, roll > 0 tilt to the right shoulder; yaw zero = the head's direction at session start (the
program's recenter key R re-zeros it); pitch and roll are measured from level (lead 30, 06.12, after stage A); `t` = the page's `performance.now()` in ms. No events for > 0.5 s = no tracking.

## Lanes
| Lane | What | Owns files | Checks |
|---|---|---|---|
| `u163-simpose` | A site adapter for `gsfpv.flyreelstudio.eu` in `eyepiece-pc/web360/sites.py` that sends the contract event (no DeoVR hooks); the Simulator tab on Goggles 3 opens the simulator through the same head-tracking browser session the 360 tab uses (while streaming or by starting it), with the same refusals and restores; on Integra / Goggles 2 / no Goggles 3 it opens the page in the person's browser as today plus one line: head turning needs DJI Goggles 3 | `eyepiece-pc/web360/sites.py` (new adapter only), `gui/sim.py`, `gui/goggles.py` (only the routing the 360 tab already has, reused), `gui/ui/screens/sim.html`, i18n en/ru/uk/pl/tr keys, new tests | review (PC side; no goggles USB change); live G8: Goggles 3 + the simulator with its toggle on |
| `u163-q` | after the laptop A/B | tbd | review + goggles adversary if it touches the receiver path |
| `u163-fix` | small fixes (lead 31): test isolation of `tests/test_gui_u162_res.py` (writes the real `~/.config/shramko-goggles-link/settings.json` on Linux, TN000 in #160); `tests/test_web360_fixd6_nothing_after_stop.py::test_without_web360_the_exit_comes_right_after_the_stop_request` failing on main; CI timing flake `tests/test_feedback_offer.py::test_queue_flush_does_not_delay_start`; bridge path on a PC without an NVIDIA/AMD encoder: a clear refusal naming the video card (report A-20261205-0014, Intel Arc B580: "Capture ended", 0 pictures) | those three test files; `orchestrator/bridge_goggles2.py` (encoder choice and its message only) + its tests | review (one agent, with a goggles-safety section: bridge path) |
