# Train 1.6.4: laptop picture quality, CI flakes, clearer start errors

Base: `origin/main` 4267a0d (1.6.3). Branch `train-164`. Lead 32 (06.12). Device-safety rules, gates, release order:
`docs/wip/train-plan/00-common.md`. Lead's folder: `C:/dev/ggl-wt/review-32/` (`decisions.md`).

## Inputs
- Owner 06.12 ~01:10 (train-163 plan): on a hybrid laptop Goggles 3 show compression problems every second, DeoVR lags
  on Goggles 3 (Integra clean). Diagnosis `C:/dev/ggl-wt/review-30/laptop-g3-diag.md`; the laptop's A/B (vault task
  "задание ноутбуку, Goggles 3 качество и DeoVR (06.12)") picks the direction of `u163-q`.
- Reports 06.12: A-20261206-0002/0003 (1.6.2, stock Goggles 3, "adb not found; set SHRAMKO_ADB or install
  platform-tools" on a PC where the installer put adb.exe next to the program); A-20261206-0006 (1.6.3, hybrid laptop
  Intel + RTX 4060: autotune step-down loop, then "goggles stopped answering") = the `u163-q` class.
- CI 06.12: `tests/test_web360_selftest.py::test_pass_deovr_like_page_direct_hook` failed once on hosted Windows
  (adapter 'deovr-gyro (fallback)' instead of 'deovr-direct'); P0 selftest "driver off" 0.0503 deg against 0.05.

## Lanes
| Lane | What | Owns files | Checks |
|---|---|---|---|
| `u164-fix` | F1 web360 selftest flakes; F2 the adb lookup says why the bundled adb.exe did not start | `scripts/web360_selftest.py`, `tests/test_web360_selftest.py` (and only test fixtures/pages they load); `orchestrator/deploy_goggles3.py` `find_adb` and its message only, GUI text for that error if the GUI maps it (i18n en/ru/uk/pl/tr), new tests | review, one agent, with a goggles-safety section (F2 is in the deploy module: nothing sent to the goggles may change) |
| `u163-q` | after the laptop A/B (Intel QSV IDR every 1 s through a ~2-frame CBR buffer; DeoVR page on the Intel GPU) | tbd | review + goggles adversary if it touches the receiver path; G8 on Goggles 3 |

## Live checks owed before release (G8)
- Late-dropped during the head-tracking browser sessions: 1.6.3 G8 showed 54 (simulator) and 21 (DeoVR) while the
  browser renders on the same GPU. Compare with 1.6.2 on the same PC, same pages, one goggles power session.
- The full G8 list of `00-common.md`, including the path from power-on.

## Owner 06.12 ~15:00 (lead 32): the train's first priority (verbatim Russian in the vault brief)
On the laptop with Goggles 3 (1.6.3): the picture "blinks every second as with bad compression"; DeoVR 360 is smooth
on the PC screen but "jerks, mush, stutter" in the goggles; "do you lower the screen to Full HD before streaming? I
need minimal latency"; wearing the goggles level, the simulator looks at the floor and 360 shows the lower part of
objects; head tracking in the simulator lags 200-300 ms in the goggles, less on the PC screen. "Add it to the plan as
soon as possible: this bug does not let anyone watch 360 video in DeoVR."

Lead 32 decisions (order = priority):
| Lane | What | Owns files | Checks |
|---|---|---|---|
| `u164-q` | laptop flicker every second (QSV IDR every 1 s through a ~2-frame CBR buffer, `review-30/laptop-g3-diag.md`) + DeoVR stutter on the laptop: data from the laptop chat (vault task «задание ноутбуку…(06.12)», steps 2-3b), then the fix | tbd after data | review + G8 on the laptop (laptop chat) and on the main PC |
| `u164-res` | "Switch to 1920x1080 while streaming" ON by default for Goggles 3 when the PC screen is larger than 1920x1080 or not 16:9 (1.6.2 measured on our PC: 12 % vs 151 % of a core, 50-57 vs 30-37 pictures/s); the person can switch it off; web360 sessions keep their own switch (already on) | `gui/home.py` (the default of `match_display` only), settings default, Quality screen text (i18n 5 languages), `docs/FAQ.md`/STATUS lines, tests | review; G8 main PC (mode switches at Start, back at Stop/close/crash path) |
| `u164-pose` | level head = level view in the simulator and DeoVR: find where pitch zero comes from (goggles' pose -> `session.py` pose map, `posestep.py`, the simulator contract `shramko-headpose`), fix the offset or sign; R (and Shift+R) recentre yaw AND pitch to the current head | `eyepiece-pc/web360/session.py` (pose map, recentre), `posestep.py`, `sites.py` (simulator adapter only), tests | review; laptop S1/S2 numbers before and after; G8 |
| latency | measure the head-motion-to-picture delay in the goggles (laptop S1, main PC G9 with the GoPro when it is on); the structural fix (turning the picture on the goggles with their own IMU) is its own train behind a flag | — | — |

Owner 06.12 ~15:30 (to u164-q): the laptop stutter came from the browser drawing on the integrated GPU; switched to
the discrete one it was much better; "it would be good if it worked on the integrated one too; if not, tell the user
the frame rate is terrible now, so that you see it, and tell him how to switch to the proper card; I had changed it
before, why did it jump back?" -> u164-q items: (a) start the program's browser on the high-performance GPU / the GPU
that drives the streamed output (Chromium `--use-adapter-luid` or the per-app GPU preference with the person's
consent: decide after the laptop's step 3c facts); (b) a window line when the page's draw rate is low (`web360 lat`
draw fps/p95) with how to fix it; (c) why the person's setting did not hold (laptop step 3c).

Owner 06.12 ~16:20: "if the browser can be started on the powerful card automatically, always do that; do not make
the user change anything" and "why is the orientation always right in an Oculus Quest when you open a video? Think how
it is done there and do the same so the 360 orientation is always correct." Lead 32 decisions:
- u164-q: the program's browser is ALWAYS started on the high-performance GPU by the program itself (no setting for
  the person to change); the window line only when even that gives a low draw rate. Method chosen from the laptop's
  step 3c facts (Chromium adapter choice by LUID if it works there; else the per-app GPU preference written by the
  program for its own browser start, restored after).
- u164-pose P6: a Quest knows the fixed angle between its motion sensor and its screens (factory calibration) and
  measures tilt against gravity, so a level head gives a level horizon; yaw "forward" is set where you look when the
  video opens. We already do the yaw part; the pitch part needs Goggles 3's sensor-to-optics angle: measured once on
  worn goggles looking at the horizon (laptop S1), then a per-model constant (Goggles 3 only; measured, not guessed),
  applied at the source of the pose so every adapter gets it; R stays a manual fine adjustment.
