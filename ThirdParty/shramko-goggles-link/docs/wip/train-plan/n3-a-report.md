# Lane n3-a: read-only N3 readiness report (`--experimental-n3-report`)

Brief: `C:/dev/ggl-wt/review-22/brief22-n3-a-report.md` (lead 22). Branch `n3-a-report` from `origin/train-3`.
Out of scope: how adb gets opened on an N3 (not read, not written about). The mode starts from an adb connection
that already exists. Not confirmed on goggles: nothing here was run against a real N3 or Goggles 3.

## Status

- [x] 1. Module `orchestrator/n3_report.py`: identity from the Windows USB list only (`refuse_before_adb`: exactly
      one device with code zv300, else refusal before any adb command); consent text and a Y before `adb devices`;
      no adb device in state `device` = one calm line (`NO_ADB`) and exit; two devices or another known model in
      `adb devices -l` or in `getprop ro.product.device` = refusal.
- [x] 2. Whitelist: one table `CHECKS` (28 checks, 25 distinct commands), verbs getprop, getenforce, mount, df,
      ls, ps, uname, cat, id, sha256sum (only our install paths); `command_problems()` checks each command before
      it is sent (no metacharacter, per-verb argument pattern).
- [x] 3. Checks mapped to the steps of `deploy_goggles3.deploy` (model gate, CPU architecture of
      `goggles-mods/dist` from the loader's ELF header, firmware/KNOWN_BUILDS, SELinux, /proc/iomem, /dev/mem,
      root and u:r:su:s0, busybox, sh/setsid/pidof/start/stop, dji_glasses binary, rc, service and process,
      /vendor not dm and ro, /acct cgroup cpuacct, free space /vendor and /data, /data/local/tmp, our folder and
      sha256sum, bridge libraries, linker64, /proc/net/tcp); verdict same as Goggles 3 / differs / unknown + raw line.
- [x] 4. Output: `%LOCALAPPDATA%/ShramkoGogglesLink/logs/n3-readiness-<time>.txt` and the screen; first line
      version + "N3 readiness report, read-only, nothing was written to the goggles"; masked with
      `feedback.sanitise` (+ the adb serial and serial/MAC properties hashed with the same salted `Ctx.h`); then the
      t3-d offer (`report_offer('user', N3_OFFER, ...)`), nothing sent unless R then S.
- [x] 5. Launcher: flag in `FLAGS` and usage; `main()` hands over right after the instance guard, before
      restore-usb, selfcheck, the start notice, `Adb`, service mode. Without the flag nothing changes (1.4.0
      refusal texts compared verbatim in a test).
- [x] 6. Tests `tests/test_n3_report.py` (38, fake adb `tests/fake_adb.py` subclassed), negative controls NEG OK,
      `ruff check` clean on the three changed source/test files.
- [x] 7. Review 22 (device-safety adversary, `C:/dev/ggl-wt/review-22/n3-a-review.md`): F1 model must name zv300
      before the rest, F2 a running adb server of another version is left alone, F3 control characters of device
      output replaced; `tests/test_n3_report_adversary_r22.py` (5, NEG OK each on 4aa3e94).

- [x] 8. Minors of review 22 (brief `C:/dev/ggl-wt/review-22/brief22-n3-minors.md`), one commit each, tests in
      `tests/test_n3_report_adversary_r22.py`, NEG OK on 3e61665:
  - [x] m2: a failed read (adb timeout, adb error line, empty answer) is "unknown" with the reason, never
        "differs"; a failed model read stops the mode (`MODEL_FAILED`).
  - [x] m1: one deadline for all reads (`DEADLINE_S` 90, each read gets at most what is left), nothing more is
        sent after a read that timed out, a progress line at most every 10 s; the report is still written and
        names the checks that did not run ("Not run (...): keys").
  - [x] m7: the first sentence of CONSENT says the program opens nothing on an N3, works only when the owner has
        already opened adb himself, and that the N3 is not supported.
  - [x] m8: the report (third line, `NEEDS_VERSION`) and the usage text name version 1.5.0 or later. The
        two-line instruction in `C:/dev/ggl-wt/review-22/n3-a-report.md` is outside the repo: the lead adds
        "1.5.0 or later" there when it is given out.
  - [x] m3: `command_problems` also requires the command to be in CHECKS (no `cat /proc/kmsg`, no free paths).
  - [x] m5: `ADB_SERVER_SOCKET` set = `SERVER_OTHER` (the 127.0.0.1 probe cannot see such a server).
  - Left: m4 (accepted by the review, same as the Goggles 3 path); m6 (`find_adb` in deploy_goggles3.py is the
    Goggles 3 path, not this lane's file; a timeout there needs its own handling and its own review).

Not verified: any run on real goggles (rule: no adb against a device on this PC); the paths of busybox, the DJI
libraries and the version property on an N3 or our Goggles 3 beyond what the code relies on (such checks answer
"unknown" when the path is not found, never "differs").

## Cost notes

- n3-a stage 1 (22): most turns went to finding the launcher hooks (main order, offer, test rig) in a 1960-line
  file; a "where the modes branch in main()" line in docs/agent-map.md would have saved two reads.
- review 22: most turns went to reading the Adb wrapper and the test rig to see how run() is fed; tests run only from
  the repo root (conftest path), which cost one failed run; a note of that in the lane file would have saved it.
- minors 22 (m1 m2 m3 m5 m7 m8): most turns went to the m2/m1 interaction (stop after a timeout hid a later
  check in the m2 test) and one test appended by heredoc that broke on `\n`; writing tests with Edit from the start
  and planning the shared read loop for both minors at once would have saved three turns.
