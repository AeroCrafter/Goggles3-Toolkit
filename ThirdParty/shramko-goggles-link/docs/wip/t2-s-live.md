# t2-s stage 3: live run on the Goggles 3 (2026-12-02, fw 01.00.1400)

Lock `C:/dev/.goggles-lock` 19:06:28 to the end (lead chat 10 worker). USB: only `Goggles 3 (zv902) |
Goggles3-753XN9N702FSPF | Port_#0004.Hub_#0001`; no ShramkoGogglesLink running. Evidence:
`C:/ShramkoU/Temp/goggles-video/t2/s3/{A,B}/` (console, `run.log`, `eyepiece.log`, `watchdog.log`, `state-*.txt`,
`h7-*.txt`); adapted tools in `C:/ShramkoU/Temp/goggles-video/t2/tools/` (`drive.py`, `state.sh`, `h7.sh`, `run.sh`).

## Goggles state

| | Before A 19:06:59 | After A 19:13:04 | After B 19:15:52 and 19:17 |
|---|---|---|---|
| ADB | already on (not power-cycled since earlier runs), `transport_id:1` | `transport_id:1` | `transport_id:1` |
| device / Android / adbd / dji_glasses svc | `e3t_zv902` / 9 / running / running | same | same |
| SELinux (`getenforce`) | Enforcing | Enforcing | `Permission denied` (see Deviations) |
| watchdog state | `done` | `done` | `done` |
| `/vendor` | `ext4 (ro,seclabel,relatime)` | same | same |
| our processes | none; dji_glasses 9175 stock | none; dji_glasses 32125 (ppid 1, `/uid_0/pid_32125`) | none; dji_glasses 2190 |

## Run A (default options, 300 s) and run B (`SHRAMKO_RX_METRICS=1`, 120 s)

Both: ffplay `testsrc2` 1920x1080 at 60 fps on the desktop; launcher `shramko_goggles_link.py` without options
from the worktree; stop by Ctrl+C from the driver; exit rc 0 (A after 305 s, B after 127 s). READY at about
26 s in both. Service-mode requests in the PC log: 0 in both (ADB was already on). `transport_id` 1 at every
read (before, 60 s, 240 s, after): constant. Stream `1920x1080 H264 @100 fps`, `ddagrab + h264_nvenc`.
- A: receiver fps (55 `[goggles] rx` lines) min 37.4, median 45.4, max 85.1; `dropped 99` from the first line on,
  no new drop. 23 `dispout` lines, last `pushed 13800, returned 13798, reclaimed (display drops) 0, errors 1`;
  the error is the start-up `push_frame vop#0: -1001`. Queue depth (pushed - returned - reclaimed) 2 in every line.
- B: rx fps (18 lines) min 44.0, median 50.9, max 52.4. Last `dispout: pushed 4200, returned 4198, reclaimed 0,
  errors 2` (two start-up -1001 lines, 22 us apart). Queue depth 2 in every line.
- Exit of both: "the watchdog on the goggles stopped the receiver and set their own state back", "bridge stopped",
  "SELinux state at 0x17B6648 reads enforcing; nothing written"; watchdog log `done: the goggles are back in
  their own state` (A 19:13:05, B 19:15:53).
- Issue #9 drop: did not show on this unit (ADB never left, transport id constant, no reconnect line).

## Display queue, run B (for the plan only, never published)

30 `dispout[M]:` lines (3 s windows, n = 4470 frames): push to latch p50 4.7 to 7.4 ms (median 5.8), p95 10.2 to
11.2 ms, max 11.1 to 15.0 ms except the second window (max 103.8 ms, refresh max 130.1 ms, at the start).
Refresh interval p50 19.95 to 20.00 ms, p95 29.99 to 30.60 ms, max 30.2 to 50.0 ms. Driver queue depth
2 of 6, no reclaim. This is display-side timing only, not latency.

## H7: do our processes die with adbd? Yes, by cgroup (not by process group or session)

Run A, 240 s (60 s read the same pids; B at 60 s: 6 of ours/adbd in `/uid_0/pid_5009`, init in `/`).
`/proc/<pid>/stat` pid, comm, state, ppid, pgrp, session, then the `cpuacct` line of `/proc/<pid>/cgroup`
(the `cpuset`, `memory`, `cpu` and v2 lines are `/` for all):

```
5009 (adbd) S 1 5009 0                         2:cpuacct:/uid_0/pid_5009
29285 (sh) S 1 29285 29285   watchdog sh       2:cpuacct:/uid_0/pid_5009
29434 (sh) S 1 29434 29434   inject.sh sh      2:cpuacct:/uid_0/pid_5009
29518 (dji_glasses) S 29434 29434 29434        2:cpuacct:/uid_0/pid_5009
29532 (eyepiece_bridge) S 1 29532 29532        2:cpuacct:/uid_0/pid_5009
29542 (eyepiece_bridge) S 29532 29532 29532    2:cpuacct:/uid_0/pid_5009
1 (init) S 0 0 0                               2:cpuacct:/
stock dji_glasses before: 9175 (dji_glasses) S 1 9175 0   2:cpuacct:/uid_0/pid_9175
```

Group and session: none of ours shares adbd's pgrp 5009 or session 0 (`setsid`, ppid 1). Cgroup: all of ours
are in adbd's per-service cgroup `/acct/uid_0/pid_5009`; `setsid` does not move a process out of it. Android 9
init stops a service with `killProcessGroup(uid, pid)` on that cgroup and kills every member. So when init stops
adbd (the goggles leave service mode), the watchdog, inject shell, bridge and our dji_glasses die with it: the
dead-man watchdog is gone in exactly the case it is for (fits U:131 + U:134). Fix direction for stage 4: the
watchdog must leave adbd's cgroup or be started by something outside it. Not observed directly (see below).

## Deviations

- `ps -A` on this unit does not list `dji_glasses`; pids came from `pidof` and `/proc/<pid>/cmdline` instead.
- Run A 60 s read missed the watchdog's stat/cgroup (a `grep` on binary output in `h7.sh`); fixed before the
  240 s read, which has it.
- After B, `getenforce` and `cat /sys/fs/selinux/enforce` give `Permission denied` (uid 0, `u:r:su:s0`), where
  before A and after A they printed `Enforcing`. A denial for uid 0 on a 0644 file is a MAC denial, which only an
  enforcing kernel gives, so the goggles are enforcing. Likely cause (inference): in permissive mode the kernel
  AVC caches denied accesses as granted; the byte write back to enforcing does not flush the AVC (a `setenforce`
  through selinuxfs would), so permissive-time grants stay until evicted. Safety note for the lead: after our
  restore, accesses granted during the permissive window may stay allowed for a while.
  `dmesg` and `logcat -d` are also denied, so no AVC line was read. No write was made; runs were already over.

## Not verified

- The kill of our processes when adbd stops: not provoked (no USB mode change allowed); inferred from cgroup
  membership and init's service stop path. `cat /acct/uid_0/pid_5009/cgroup.procs` is `Permission denied`.
- The AVC-cache explanation of the `getenforce` change (no AVC log readable).
- Stock view back on the screen: not seen (nobody looked); inferred from the stock dji_glasses service running.
- `/proc/uptime`: `Permission denied`, so no uptime before or after.
