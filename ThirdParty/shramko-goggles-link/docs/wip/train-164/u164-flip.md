# u164-flip: no 180-degree jump of the view when looking far down (lead 34, 06.12)

Base `train-164` 7a8552b, branch `u164-flip`, worktree `C:/dev/ggl-wt/u164-flip`. Commit after every step, no push.

## Why
S1o on the owner's laptop (1.6.4 candidate 2, owner wearing Goggles 3, vault b98bec3): looking down to about -70 deg,
the logged pose's yaw and roll jump by ~180 deg (look-down phase: yaw 167 sd 91, roll 177 sd 76; missed poses 7 -> 51).
The owner felt it ("перескакивание на какой-то угол") and asked that users never get it. Everything else about the
head was fine to him (horizons in 360). Recorded data: `C:/dev/ggl-wt/review-34/S1o-web360-pose.csv` (100 Hz,
columns t_dev_us,t_pc_rx_us,t_pc_send_us,yaw,pitch,roll; 6324 rows; phases in the vault note: level, up +56, level,
DOWN -70.8, level, left/right) — the first rows are already at pitch -69 with roll ~99: look at them.

## Steps
1. **F1 where.** Find the chain goggles pose -> yaw/pitch/roll -> consumers: the goggles' pose source (the receiver's
   pose message, its quaternion or angles), the PC-side conversion, `web360` (DeoVR player injection `web360/sites.py`,
   the simulator page, R recentre from u164-pose), `vr360` (`view_math.py`, `gl_view.py`). Start at `docs/agent-map.md`.
   Decide from the CSV and the code whether the jump is an Euler-angle branch flip (y,p,r) == (y+180, -180-p, r+180)
   near the gimbal region, a wrong axis order, or something else. Write the finding in Status with line numbers.
2. **F2 fix at the source of the flip**, smallest change: e.g. carry the orientation as a quaternion/rotation to the
   point where each consumer needs angles, or pick the Euler branch continuous with the previous pose, or extract
   angles in the order the consumer uses so the singularity sits at +-90 of the consumer's pitch. Output for poses with
   |pitch| < 60 deg must stay as before within 0.01 deg (prove it on the CSV's level/up/left/right phases). R recentre
   keeps working (its tests).
3. **F3 tests.** A fixture cut from the CSV (the look-down phase plus a second of level before and after; keep it
   small, tests/data/) replayed through the fixed conversion: no sample-to-sample yaw or roll step > 20 deg while the
   head moves slowly, and the view direction (a unit vector from the angles) is continuous. NEG against 7a8552b. Then
   every test of the touched modules (`git grep -l` on them), ruff.
4. **F4 consumers.** If DeoVR's camera function or the simulator page get angles, check they render the same view for
   the fixed angles (a direction/rotation-matrix equivalence test, not a browser run).

Never run the program/launcher against goggles or USB; tests only. Python: `C:/dev/ggl-wt/venv313/Scripts/python.exe`.
Live check afterwards (not this lane): the laptop camera on DeoVR 360 while the goggles look down on the stand mount.

## Status
- [x] F1 where. The goggles send Euler angles (`ep_protocol.py:41,100`, pitch = asin, +-90); the receiver is a binary,
  not changed here. On the S1o CSV the angles are one continuous rotation in exactly the consumers' convention
  R = Ry*Rx*Rz (`vr360/view_math.py:29`): only one pose step > 10 deg, i=3721 after a 449.9 ms hole in the poses;
  other axis orders break (relabellings aside). So it is the Euler branch flip at the pole: the goggles' forward axis
  passed straight down (beside it by ~1.7 deg at i~3700..3720 and 0.56 deg at i=4063, pitch min -89.44). The
  look-down phase (169, -70, 177) is the same rotation as (-11, -110, -3): the goggles 20 deg past straight down,
  face direction -11..-17 = the level yaw. The rotation was never broken; the per-angle math on the PC made the jump:
  (a) the R pitch zero `pitch - pitch0` (`web360/sites.py:82` PoseMap.site, `view_math.py:124` Recenter.apply) is
  right only on the branch with |roll| < 90; on the flipped one it turns the view the wrong way: 13.91 deg excess
  view step at i=4063 with pitch0 -10; (b) the prediction leads yaw from its rate (`web360/predict.py` HeadAhead.lead,
  Predict.pose; `vr360/pose_predict.py:85`): 14.17 deg at 50 ms (i=4066, pitch0 0); (c) both predictors clamp pitch
  to +-90 before the pitch zero. Old chain with pitch0 0 and no prediction: excess 0.00 (DeoVR's own camera function
  composes the angles as a rotation; not checked in a browser). Fixed on the PC side, the receiver untouched.
- [x] F2 fix. `vr360/view_math.py` `PoleSafe` at the pose entry of web360 (`session._send`, reset with the
  predictor in the pump) and vr360 (`player._take_pose`): |pitch| < 60 passes unchanged; near the pole the yaw is the
  branch of the face direction (`face_off_yaw`, hysteresis 20; past straight down: yaw + 180, pitch beyond -90),
  slews at most 10 + 2 x head rotation per pose, pitch and roll refitted (`angles_with_yaw`); a hold worth > 5 deg
  of view goes to the exact yaw at once. Predictors: yaw (and vr360 roll) lead x `pole_fade` (1 below 60 deg, 0 at
  the pole); pitch lead through `lead_pitch` (a pitch past the pole is clamped by the consumer after its pitch zero).
  S1o CSV (scratch scripts, not in the repo): |pitch| < 60, 5492 poses: max difference 0 deg; output vs goggles'
  rotation max 2.92 deg (i=3720, the hold near the pole; > 1 deg on 3 poses); view through PoseMap, excess over the
  head's own step, old -> new: pitch0 0/-10/+5 no prediction 0.00/13.91/0.02 -> 0.32/1.89/0.02; 50 ms prediction
  14.17/14.08/14.14 -> 2.28/2.77/2.28 (2.28 at i=148, the goggles being put on, same before). Test
  `test_vr360_predict.py::test_clamps` fed pitch 95 (never sent by the goggles): now 75..90 for the lead clamp,
  plus a past-the-pole pitch that is not clamped.
- [x] F3 tests. Fixture `tests/data/u164_flip_s1o_lookdown.csv` (S1o rows 3594..4250, 657 poses, 25 KB: a second
  level, the look-down with both passes beside the pole and the 450 ms hole, a second level). `tests/test_u164_flip.py`
  (7 passed): fixture has the flip (raw slow-head yaw/roll steps > 80); PoleSafe output: slow-head (< 2 deg/pose)
  yaw and roll steps <= 20, forward-vector step <= head step + 2, rotation error <= POLE_MAX_ERR, past the pole the
  yaw stays -8..-21 (raw 166..172); |pitch| < 60 identical, a slow worn sweep to -85 and back within 0.01; real
  `Web360Session._send` (prediction 50 ms and off, R at a level that reads -10) and `Player360._take_pose` /
  `_view_pose` (50 ms, R at -10): view step beyond the head's step <= 5 deg. NEG against 7a8552b (the 5 source files
  swapped): the 3 chain tests fail on the assertion (e.g. 17.27 > 5), `NEG OK`. Ruff on the touched files: clean.
- [x] F4 consumers (`test_sim_contract_and_deovr_get_the_view_of_the_fixed_angles`, no browser): the fixed site
  angles of the fixture stay in yaw +-180, pitch +-90, roll +-180 (the ranges the sites were measured with); the
  simulator's contract event (`sim_event_js`, parsed back) is the same rotation as view_math renders (< 0.01 deg);
  the DeoVR gyroscope fallback's `toEuler` (Python copy) composes back to the rotation it is given on every pose
  (< 1e-4 deg); DeoVR direct gets alpha = yaw, beta = 90 + pitch in 0..180, gamma = roll, continuous at a slow head
  (<= 20 deg). Not verified: DeoVR direct's own camera function is the page's minified code (only its yaw and pitch
  signs are measured by the proof self-check); how it composes roll near straight down is for the live check.
- Touched-module tests (`git grep -l` on view_math, pose_predict, web360 predict/session, vr360 player, PoseMap;
  60 files, without test_vr360_gl.py), each file alone with a 150 s cap: 585 passed, 7 skipped, 0 failed. Not
  verified: `test_web360_fixd8_restore_bubble.py` and `test_web360_selftest.py` (they start a real browser) hit the
  cap with no failure before it; no browser process was left. test_vr360_gl.py not run (OpenGL).
- Live check (not this lane): DeoVR 360 and the simulator page, goggles looking down slowly past straight down and
  back, once with R pressed at level: the view must reach straight down and stay there, no turn of ~180 and no jump;
  turning the head while looking straight down turns the picture smoothly. vr360 player the same.

## Review (one agent, after F4): verdict first line SHIP/HOLD
## Cost notes
- Worker 06.12: most turns went to designing the pole rule (three rounds on the CSV: branch by continuity, then by
  the face direction, then the hold's error cap and the predictor's clamp before the pitch zero) and to the
  touched-module suite (one `timeout 600` run was cut at ~50 % with no summary; rerun per file). Cheaper: a plan that
  names the consumers' per-angle steps (pitch zero, prediction, clamps) up front, and running the web360 suite per
  file with a cap from the start.
- Fix worker 06.12: most turns went to the scratch harness (bends, roll case, S1o replay through `_send`/`_take_pose`
  against exported 81294c1/9780ca8 trees) and the m3 trial; the m2 seed threshold needed one extra round (> 90 broke
  S1o pose 0). Cheaper: the reviewer's replay harness committed in the repo (tools/ or tests/helpers), any ref.

## Fix stage after review HOLD (lead 34, review `C:/dev/ggl-wt/review-34/review-u164-flip.md`)
First merge the reviewer's regression tests: `git merge --no-ff u164-flip-rev` (667b564, `tests/test_u164_flip_rev.py`,
3 fail on 81294c1, 3 pass on 9780ca8).
- [x] M1 (`vr360/view_math.py:199`): past ~30 deg beyond straight down the raw pitch rises above -60 and PoleSafe hands
  the flipped raw angles back one pose after the consumer clamped to -90 -> 28.6-29.9 deg jump (38.6-39.9 with R at -10,
  58.2 with 50 ms prediction); the same looking up past +120. Fix as the reviewer verified in a scratch copy: outside
  the pole zone stay on the other branch while `_past` is set and |raw roll| >= 70, release only on an upright pose
  (|raw roll| < 70 ... use the reviewer's exact rule from the review file). Required: the rev tests pass; bends to -125
  and -140 give <= 1 deg excess; S1o outputs bit-identical to 81294c1 except where M1 changes them (say where).
  Done: `view_math.py:200-209` (outside the zone, `_past` and `abs(wrap180(roll)) >= 90 - POLE_HYST`: yaw
  `wrap180(yaw + 180)`, pitch and roll from `angles_with_yaw`; `_past` drops only on an upright raw pose). Rev + flip +
  predict tests 16 passed. Scratch harness (real web360 `_send` and vr360 `_take_pose`, bends -125/-140/+125/+140 at
  6 s and at 300 deg/s peak, nod plane 1 deg off, jitter 0.02), largest view step beyond the head's, new / 81294c1 /
  9780ca8: no R no prediction 0.35-0.46 / 29.4-29.9 / 0.00; R at -10 (down) 1.90-2.21 / 39.4-39.9 / 4.3-14.6; 50 ms
  web 2.0-3.5 / 46.7-47.2 / 13.8-14.6; 50 ms vr 3.3-3.7 slow, 14.9-15.0 at 300 deg/s / 35.5-50.3 / the same 3.3-15.0
  (the vr 14.95 is the old predictor's overshoot, not PoleSafe). S1o replay (R at pose 300; web 0/50, vr 0/50 ms):
  6324 of 6324 poses bit-identical to 81294c1 in all four (S1o never goes 30 deg past the pole).
- [x] m2 the first pose after `PoleSafe.reset()` must not go out raw near the pole (seed the branch from it).
  Done: `view_math.py:199-210`: at `prev is None` the pose takes the other branch when it is in the zone (or tilted,
  |roll| >= 70, the M1 region) and `face_off_yaw > 90 + POLE_HYST` (the zone's own switch from the raw branch). A
  first try with `> 90` put S1o pose 0 (goggles on their side, face off 90.45) on the past branch: 102-300 poses
  differed, the view clamped 21 deg to straight down; with 110 S1o is again 6324/6324 bit-identical (web 0/50, vr
  0/50). `tests/test_u164_flip_fix.py` (6 passed): reset with the head 3/20/35 deg past straight down, still 0.3 s,
  then rising to level: view step beyond the head <= 1 deg and the still view spread <= 0.5 (PoleSafe and the real
  web360 `_send` after the pump's reset); level first poses pass raw. NEG against 1a7dc84 (view_math.py): 5 failed
  (29.87 > 1 at 35 past; the 3 deg case fails on the spread: the old yaw slewed to the face branch), NEG OK. NEG of M1:
  rev tests against 81294c1 (view_math.py): 3 failed, NEG OK.
- [x] m3 the pitch prediction fades near the pole like the yaw lead (`pole_fade`) — the ±115 roll case (goggles in the
  hand) must not get worse than 9780ca8; if that needs more than a small change, write why in Status and leave it.
  LEFT, not committed. Tried (scratch, reverted): `k = pole_fade(last pitch)` on the pitch lead too (web360
  `HeadAhead.lead` `out[1] * k`, vr360 `lead_pitch(pitch, k * rp * h)`). Harness (head at -82 rolling ±115, 2 cycles
  of 4 s), view step beyond the head's, fade / lane now / 9780ca8: 50 ms web 11.85 / 22.17 / 0.98, vr 9.74 / 11.81 /
  1.35; but no prediction 6.73 / 6.73 / 0.00 and R at -10 19.65 / 19.65 / 0.09 stay the same: the cause is the
  branch switch (face direction past 110) plus the consumers' ±90 clamp and pitch zero, not the lead, so "not worse
  than 9780ca8" needs another pole rule (more than a small change). On S1o 50 ms the fade changed 244 (web) / 182
  (vr) zone poses by up to 4.4 deg: max view excess 8.28 -> 7.45, but the zone prediction error against the chain's
  own 0 ms view 50 ms later rose from 0.87 to 1.03 deg mean (lag). Mixed on the real recording and it breaks the
  S1o identity, so left out. ±40 roll at -82 is as good as or better than 9780ca8 (0.00-0.56 vs 0.00-0.94).
- [x] tests: lane tests + rev tests + every test of the touched modules, ruff, NEG for M1 and m2.
  Only `vr360/view_math.py` changed (plus the new test file). Lane + rev + predict: 22 passed. Every test file that
  imports view_math/PoleSafe, web360 session/predict/sites or vr360 player/pose_predict (34 files, without
  test_vr360_gl.py and the two browser files), each alone with a 150 s cap: 337 passed, 7 skipped, 0 failed, none hit
  the cap. Browser files, 590 s cap each: test_web360_fixd8_restore_bubble.py 7 passed (160 s),
  test_web360_selftest.py 9 passed (274 s). test_vr360_gl.py not run (OpenGL). Ruff on view_math.py and
  test_u164_flip_fix.py: clean. NEG for M1 and m2: see above, both NEG OK.
  Per-pose cost (timeit, scratch): `feed` level pose 15.5-17.6 us vs 19.0 at 81294c1, near the pole 66-77 vs 82 (noise;
  no new work in the normal range). Finding 4 (matrix for every pose) not in this spec, left.

## Reverted from train-164 (lead 35, 06.12 ~22:40)
The owner's worn look-down R5 on candidate 4 (C:/dev/ggl-wt/review-35/r5-lookdown.md) FAILED: 6 view jumps of 145-180 deg. Replay on his live logs (review-35/flip-replay.md): PoleSafe is WORSE than 1.6.3 (lp4: 6 vs 2 jumps > 45 deg; run 2: 7 vs 0), better only on S1o. Code files back to 017135e^1, the three flip test files removed; S1o fixture and this file kept for the next lane (rotation-based, fixtures S1o + R5 logs, worn recheck), 1.6.5.
