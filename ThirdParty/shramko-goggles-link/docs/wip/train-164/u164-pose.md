# Lane u164-pose: level head = level view; R recentres pitch too (lead 32, 06.12)

Base `train-164` (65b9576). Rules `docs/wip/train-plan/00-common.md`; code map `docs/agent-map.md`; train plan
`docs/wip/train-164/00-plan.md` (owner's words 06.12 ~15:00). Contract with the simulator:
`docs/wip/train-163/00-plan.md` section "Contract with the simulator" (git show origin/train-163:...).

## Problem (owner, 06.12, Goggles 3 worn, 1.6.3)
"I put the goggles on level, and in the simulator I look at the floor, though I look straight ahead. The same with 360
video: I look at the horizon and see the lower part of objects." The yaw zero is the head at session start (R re-zeros
yaw); pitch and roll are "measured from level" (lead 30). So either the goggles' pitch has an offset (IMU/display mount
angle vs the wearer's straight-ahead), a sign/axis error, or the site adapters add one.

## Items
1. P1 Find the pitch path end to end with file:line: where the head pose comes from (the receiver on the goggles ->
   PC; which quaternion/Euler, which axes), `session.py` pose map, `posestep.py`, `predict.py`, the DeoVR adapter and
   the simulator adapter in `sites.py`. Check sign and axis order against the contract (pitch > 0 = head up).
2. P2 Data we already have: our G8 runs of 06.12 (goggles lying on the desk, not worn): run logs under
   `U:/Temp/goggles-video/train-163/` (find pose lines) and `%LOCALAPPDATA%/ShramkoGogglesLink/logs/` — what pitch/roll
   the goggles report lying flat. A flat goggles on a desk = level optics; if they report a large pitch there, that is
   the offset. Numbers in Status.
3. P3 Fix: (a) R and Shift+R recentre yaw AND pitch (roll stays absolute from level: a tilted horizon is worse than an
   offset) to the current head pose, in both the 360 sites and the simulator; (b) if P2 shows a constant offset or a
   sign error, fix it at the source so a level head gives a level view without pressing R; (c) the simulator contract:
   if `pitch` semantics change, write the new line for the contract (the simulator side is another project: the lead
   tells it).
4. P4 Tests: recentre of pitch, the offset/sign fix with real pose samples from P2, the 360 and simulator paths; NEG.

5. P5 (lead 32, 06.12): decisions on stage 1: the contract line is ACCEPTED as proposed (page side unchanged); the
   `PoseMap` edit in `sites.py` is APPROVED (no other train-164 lane touches `sites.py`). Do the same R/Shift+R
   behaviour (yaw AND pitch to the current head, roll from level) in the local 360 player `eyepiece-pc/vr360/player.py`
   (its recentre only), with a test and NEG; and put the accepted contract line into `docs/wip/train-164/00-plan.md`
   is the lead's: write it in Status only.

## Never
Run the program or the launcher with any args, adb, USB. No push, no PR, no stash.

## Status
- [x] P1 pitch path, end to end (no added offset and no sign flip on our side: contract pitch = goggles pitch):
  1. Goggles: MCU (imu:2) attitude quaternion, relayed by dji_media_server; `quat_to_ypr` ZYX in natartos f51ba1d
     `mods/eyepiece/bridge/headtrack.c:103-114` (upstream comment: "+pitch = up ... verified on the device";
     clone `C:/dev/_upstream/natartos`, not in our repo). `eyepiece_bridge.c:141-153` `on_pose`: yaw re-zeroed on the
     goggles, pitch and roll "gravity-referenced and kept" -> `EP_POSE` (`proto.h:63-71`, + pitch = up).
  2. PC: `ep_protocol.py:41,99-102` `parse_pose`; `eyepiece_pc.py:1683-1692` `reader_loop` -> `stats['pose']`.
  3. `web360/session.py:179-186` `read_pose`; `:691-693` engage re-zeros yaw only; `:813-822` `_send`: prediction,
     then `PoseMap.site`; `:857-860` R / Shift+R (`SIM_KEYS` `:64`) re-zeroed yaw only.
  4. `web360/predict.py:169,242`: pitch + a rate lead (0 at rest, no offset). `web360/posestep.py:92-100`: test-only
     yaw step, pitch always 0.
  5. `web360/sites.py:32` `HEAD_TO_SITE` pitch +1; `:63-75` `PoseMap.site`: clamp only; `:37` `SITE_TO_CONTRACT`
     pitch +1 -> `sim_event_js` `:229-234`: simulator pitch = head pitch. DeoVR direct `:329-331` beta = 90 + pitch
     (90 = level look); YouTube `setSphericalProperties` pitch (`:180`). The G8 probe confirms the identity on the page:
     head pitch -4.51 -> simulator forward y -0.08 = sin(-4.5 deg).
- [x] P2 G8 06.12, goggles on the desk, not worn: 71 `headLook()` probes (`U:/Temp/goggles-video/train-163/
  {g8-release,g8-simpose}/probes/*.json`): pitch min -6.38, median -4.40, max -3.88; roll min -11.36, median -10.00,
  max -7.36. Status lines in `%LOCALAPPDATA%/ShramkoGogglesLink/logs/run-20261206-{024432,043432,044355}.log`: pitch -4
  (91 lines), -5 (39), -6 (49). Reading: roll -10 shows the goggles did not lie level, so -4.4 cannot be split into a
  mount offset and the resting angle, and 4 degrees alone does not explain "I look at the floor". No constant offset
  and no sign error proven -> P3(b) not applied (a guessed constant would be an unmeasured number). The offset is
  measured only worn: laptop S1/S2 (vault task, step 3b), pitch at "straight ahead".
- [x] P3 (commit 887f5d7). (a) `sites.PoseMap` gets `pitch0`: `recentre(head_yaw, head_pitch=None)`; `site()` gives
  pitch - pitch0 clamped to +-90; roll untouched (from level). `session._key('recentre')` (R on the 360 sites; R and
  Shift+R on the simulator, `SIM_KEYS`) passes yaw and pitch of the current head; the line is now
  `web360: centre reset (yaw and pitch; head pitch from level %.1f deg)`, so a worn R logs the goggles' offset. The
  engage (start, a new page) still re-zeros yaw only (the goggles may lie on the desk then); the pitch zero of the last
  R survives a new page. The status line keeps the absolute head pitch (what S1 reads). (b) not applied, see P2.
  File note for the lead: `PoseMap` is in `sites.py` outside the simulator adapter (shared by all adapters); the plan
  names the pose map as this lane's, and one place keeps every adapter on the same zero.
  (c) Contract line, new text for the simulator side (replaces "pitch and roll are measured from level"): "pitch is
  measured from level until the person presses R or Shift+R in the program; from then on from the head pitch at that
  press (that head is straight ahead, pitch 0); the session start re-zeros yaw only; roll is always measured from
  level." Nothing changes on the page side (same event, fields, signs, rate).
- [x] P4 `tests/test_web360_pose_level.py` (3 tests: PoseMap with G8 samples desk -4.5136/-9.9013 and moved
  -3.96/-11.08; simulator session R: worn pitch -14 -> 0, -4 -> +10, roll 1.5 kept; 360 path through the session to the
  adapter: same numbers). NEG OK vs 65b9576 (3 failed on old `sites.py`, `session.py`). Exact R line asserted in
  `test_web360_simpose.py` and `test_web360_session.py` (YouTube stand, local fixture: 1 passed). Run here
  (venv313): pose_level + sites + simpose + predict + pump + lat + vr360_math 92 passed, 1 skipped; ruff on the 5 files
  clean. Not run: full G4, G1-G3, G6, G8, laptop S1/S2 (worn numbers before/after: the lead and the laptop chat).
- [x] P5 local 360 player: `vr360/view_math.Recenter` (used by `player.recenter`, R key) now also takes the head pitch at
  R (pitch0, clamped +-90); the first pose at start re-zeros yaw only; roll untouched. Test `test_vr360_math.py::
  test_recentre_key_rezeros_pitch_start_does_not`. Not run: the player itself (no program runs).

## Cost notes
- Lead plan named every file and the data folders; most turns went to finding the goggles-side pose code (natartos clone
  outside the repo) and the G8 probe numbers. A line in `docs/agent-map.md` naming `C:/dev/_upstream/natartos/mods/eyepiece/bridge/headtrack.c` as the pose source would save two turns.
- P5 was small: reading 887f5d7 and Recenter once was enough; no waste.
