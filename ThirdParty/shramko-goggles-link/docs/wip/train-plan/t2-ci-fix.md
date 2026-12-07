# t2-ci: CI fix 17 (`train-2` red on GitHub, local gates green)

Brief: `C:/dev/ggl-wt/review-t2/brief17-ci-fix.md`. Worktree `C:/dev/ggl-wt/t2-ci`, branch `t2-ci` from
`train-2` `27dd4ed`. No push.

## Findings (from the run artifacts `gate-logs-*`, G4.log)

| Run / runner | Failed tests | Cause |
|---|---|---|
| 47145371104 ubuntu | `test_encoder_command.py::test_working_pipelines_takes_the_gpu_path_first` | test assumes the Windows grabbers; on Linux `CAPTURES` is `['x11grab']` |
| 47145371104 ubuntu | `test_gpuload_cleanup.py::test_parent_dies` | `scripts/gpuload.py` kills its child on a dead parent only with a Windows job object (`_kill_on_close_job` returns None elsewhere) |
| 47145371104 ubuntu + windows, 47154003176 windows | `test_play360_args.py::test_good_video_reaches_the_sender_with_its_probe` | the launcher's OpenGL check runs in a spawned child process (stage 6); the test patched `gl_view.check_gl` in the parent, the child imports the real one and the runner has no `moderngl` |
| 47154003176 ubuntu ("hang") | none: no test ran | the `ffmpeg (distro package)` apt step took 19 min (16:43:49-17:02:51, normally 20 s), then the 20 min job limit cancelled the gates step 1 min in |

## Status

- [x] 1. Failing tests per runner found (table above).
- [x] 2. `scripts/gates.py`: a failed gate prints its FAILED/ERROR lines and the last 15 log lines; each gate
  has a time limit (`--timeout`, default 900 s), output goes to a file (no pipe a grandchild can hold), the
  whole tree is ended and the last started test (`pytest -v`) is named. `tests/test_gates_report.py` (4 tests,
  NEG OK against `train-2`). `ci.yml`: apt step 8 min limit with `--no-install-recommends` and retries, gates
  step 25 min, job 35 min.
- [x] 3. Repaired: encoder test pins `CAPTURES` to the Windows grabbers; play360 test hands
  `vr360_gl_children.fake_gl` to `sl.PLAY360_GL_CHECK` (the child path stays real; NEG OK: the old test fails in
  a clean venv with only pytest+pyusb, as on the runner); `test_parent_dies` skipped off Windows with the reason
  (the guard under test is a Windows job object; a Linux guard is a change of `scripts/gpuload.py`, not mine).
- [x] 4. Clean venv with the CI packages only (pytest 8.3.5, pyusb 1.2.1) on the laptop, whole suite on
  `train-2`: `1 failed, 1080 passed, 9 skipped`, the failure is the play360 test (the windows-runner red,
  reproduced). Touched tests after the fix, venv and C:/Python313: 7 passed each; test_gates_report 4 passed;
  ruff clean on all touched files. Not verified locally: the two Linux-only failures (no Linux here) and the
  ci.yml limits; the next CI run shows them, and any new failure is now named in the step log.
- Next: the lead runs the gates and the CI. Optional, not mine: a Linux dead-parent guard in
  `scripts/gpuload.py` (prctl PR_SET_PDEATHSIG) would let test_parent_dies run on Linux again.

## Cost notes

- Most turns: waiting for the 9.5 min clean-venv suite (two polling loops moved to the background). Cheaper:
  read the G4.log artifacts first (they named all failures at once) and start the venv run in the background
  before any editing, with one blocking wait.
