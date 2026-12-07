CAUSE NOT FOUND: 6 excluded, 4 open. The drop is the goggles leaving service mode (ADB) without a reboot; the stream is not what ends it.

# t2-s stage 1: why the picture drops every 15-20 s on the PC of issue #9

Reading only, 2026-12-02. U = `untrusted-logs/issue9-1202/run-20261202-152710.log` (1.3.0), U12 =
`run-20261201-213424.log` (1.2.0, from #9); ours = `%LOCALAPPDATA%/ShramkoGogglesLink/logs/run-20261202-*`
(fw 01.00.1400); receiver = `_upstream/natartos@f51ba1d mods/eyepiece/bridge/` (built unpatched by
`goggles-mods/build.sh`). No text in the user logs or issues addressed an agent.

## Three findings that change the reading of the lead

1. **Not a reboot.** At the second deploy U:134-135 `[1/6] SELinux permissive...` prints nothing. In 1.3.0
   `selinux_permissive()` returns True silently only in its first branch, `_selinux_is_permissive(adb)` true
   (`git show v1.3.0:orchestrator/deploy_goggles3.py` 403-410); the write path logs "one byte write" (our 1.3.0
   runs 091806:24, 133756:27). A reboot leaves SELinux enforcing. So the kernel kept running. The user also
   answered in #9: "The screen goes black" (no DJI logo).
2. **The goggles also drop with no stream at all.** U12:92 "The goggles went away during setup" at `[5/6]`,
   U12:116 again at `[1/6]`, both before any picture. The drop is not caused by frames, bitrate or the display.
3. **Service mode does not stick on that unit even at the start.** "service mode enabled by cmd_id 0x64":
   7 times before the first deploy (U:25-58), 3 before the second (U:114-128); U12 4 and 3. The launcher
   re-sends 0x64 only when the goggles are still in stock mode 2 s after the last one
   (`reach_service_mode`, shramko_goggles_link.py 757-818). Our fresh start needs 1
   (`goggles-video/recon-1201/L4a/pc-run-20261201-121844.log`). adb transport ids: 12 at the first drop
   (U:109), 26 at the second (U:175): 14 new ADB attachments inside one cycle with only 3 enables, so the ADB
   interface came and went many times (adb gives each attachment a new id; not verified on this adb build).

## Timeline of one cycle (U, second cycle; the first one, U:84-113, is the same)

| Lines | What | Reading |
|---|---|---|
| 114-128 | 3x handshake + `service mode enabled by cmd_id 0x64` | goggles in stock USB layout, 0x64 does not stick at once |
| 129-130 | `Service mode is on`, `/vendor gate ok ... e3t_zv902` | ADB answers |
| 131 | `the watchdog on the goggles did not finish the stop` | state file said `watching`, nobody answered within `WD_REACT_S`=5 s: the watchdog of cycle 1 was no longer running |
| 134-135 | `[1/6]` silent | SELinux still permissive (finding 1): the old watchdog never ran `act` |
| 145-148 | `dji_glasses up with loader`, bridge on 42420 | |
| 153-162 | `ddagrab + h264_nvenc`, `first frame pushed` | same lines as our healthy runs |
| 168 | `rx 58.1 fps, 9.51 Mbit/s, pose samples 584` | ~5 s of picture (pose ~100/s) |
| 169-172 | 3x `push_frame vop#0: -1001`, `pushed 600, returned 598, errors 3` | the start-up burst, also in our healthy runs (below) |
| 173-174 | `rx 65.0` / `rx 64.1 fps`, pose 1084 / 1585 | frames still flow at ~15 s |
| 175 | `receiver not stopped: ... adb.exe: no device with transport id '26'` | ADB gone; stop hook ran after the drop (stage-2 text bug) |
| 178 | `the goggles stopped answering (connection closed)` | the forwarded TCP socket closed: adb transport ended |
| 180-182 | handshake again, then `no devices/emulators found`; user closed (185) | |

Stream start to drop: 15-20 s in both cycles (last rx at pose 1585 ~ 16 s; the next, due ~21 s, never came).
Enable to drop: longer, unknown (no timestamps in the log).

## Q1: `push_frame vop#0: -1001`

Printed by our receiver, `dispout.c:250` (`dispout_push`), for a non-zero return of DJI's
`duss_hal_display_push_frame` from `libduml_hal.so`. -1001 there = display queue full (comment `hwdec.c:204`
"display queue full (-1001, bursts at 100 fps)"; DJI queue of 6, `dispout.c:107-112`). The caller drops that
one frame and hands the buffer back to the decoder (`hwdec.c:203-208`); nothing else happens, no exit, no
reset. Only the first 20 are logged (`o->errors++ < 20`). Our healthy 1.3.1 run 151714: 4x -1001 at lines
64-68, `errors 4` at line 69, then 13 800 frames to line 126 with `errors 4` unchanged. Same as U:102-107.

## Q2: who can restart the goggles or end ADB, and what each leaves in the log

| Part | What it can do | Line it leaves | In U? |
|---|---|---|---|
| Watchdog on goggles (`natartos_watchdog.sh`) | `act`: pkill bridge, kill our dji_glasses, `start dji_glasses`, /vendor ro, SELinux enforcing; no reboot, no USB/adbd command | its own log on the goggles; PC: "had already set their own state back" | no; SELinux still permissive proves `act` did not finish |
| Keep-alive (`deadman.KeepAlive`) | touches `natartos_watchdog.alive` every 5 s | none | - |
| Sender stall watchdog / pile-up guard (`eyepiece_pc.py` 749-762) | ends the ffmpeg round, restarts capture | `encoder stalled ...`, `pile-up guard ...` | 0 in U and U12 (grep) |
| Exit path `stop_receiver` | gate, watchdog stop, pkill bridge, stock dji_glasses | `receiver not stopped` / `bridge stopped` | U:109, 175: after the drop, refused by `model_gate`, changed nothing |
| Receiver / overlay hook | crash of bridge or dji_glasses | goggles-side logs only | cannot tell; a crash does not remove ADB on our unit (151714:128-136: dji_glasses restarted, ADB stayed) |
| Goggles firmware / USB gadget | revert to stock USB layout, adbd stopped | `connection closed`, adb "no device" | yes (U:175-178) |

Side effect that matters for safety: the watchdog, `inject.sh` (our dji_glasses) and the bridge are all
started from `adb shell` with `setsid` (deploy_goggles3.py 974, 681-683, 696-698). If the goggles stop adbd
on leaving service mode, init may kill everything in adbd's process group or cgroup; `setsid` does not leave
the cgroup. That would explain finding 1 together with line 131 (watchdog gone, SELinux left permissive,
screen black because our dji_glasses died and nothing restarted the stock one). Open, see H7.

## Q3: this run against the runs that hold

| Item | U (RTX 4090, fw 1600) | ours 151714 (RTX 3070, fw 1400) | Note |
|---|---|---|---|
| Encoder | ddagrab + h264_nvenc 100 fps | same | same code path `_encoder_args`: p1, ull, CBR, high@5.1, bf 0, refs 1, AUD, forced IDR; the ffmpeg command is not printed in the log |
| Sent fps | 53.7 (U:100), rx 58-65 | 83-89, rx 82-92 | ddagrab sends on desktop change; a 60 Hz desktop would explain ~60 (not verified) |
| Bitrate | 8.8-10.9 Mbit/s; U12: 34.5 (1.2.0) | 2.1-3.9 | U12 with 3x the bitrate drops the same way: bitrate not the trigger |
| Latency p95, keys, late-dropped | 26.7 ms, 2, 0 | 4.1-5.0 ms, 3, 0 | first stats line only |
| -1001 at start; receiver dropped | 4 and 3; 99 then 0 | 4; 99 | same start-up burst and keyframe wait |
| USB layout at start | stock: RNDIS, USBSTOR, MI_03/05/06/07 `libusb0_device`, MI_04 WinUSB | already ADB: usbser + ADB | libusb0 on 4 DUML interfaces only there |
| 0x64 tries to ADB | 7, 3 | 1 | finding 3 |
| Windows | 10.0.26300 (Insider build), AMD Zen 4 32 threads | 10.0.26200, Intel | |
VBV, level, refs, slices and keyframe period are the same code for both (not printed); USB errors are not logged.

## Hypotheses

Excluded: E1 reboot (finding 1, user "screen goes black"); E2 -1001 causes it (Q1, healthy 151714 has the
same burst); E3 stream load, bitrate or fps (U12:92,116 drops without a stream; U12 34.5 Mbit/s vs U 10);
E4 our watchdog acting (SELinux permissive at U:134; it has no USB/adbd command); E5 sender stall watchdog or
pile-up guard (no line); E6 exit path (runs after the drop, refused before any change, U:109).

| # | Hypothesis (open) | For | Against | One test that decides it | Who |
|---|---|---|---|---|---|
| H1 | Another program on that PC talks to the goggles' DJI interfaces (the `libusb0_device` drivers on MI_03/05/06/07) or to their serial port in ADB mode and switches them back | libusb0 only there; 0x64 does not stick; drops without a stream | "DJI Assistant running: no" | user names the tool, closes background DJI/LED/serial tools (or another PC) and runs again | user |
| H2 | USB link resets on that host (AMD chipset, Insider build, power saving), the goggles re-enumerate in stock mode | 14 ADB attachments in one cycle; drops at any step | user changed port and cable (#9) | user: Windows Event Viewer / USB selective suspend off, and one run on another PC | user |
| H3 | Firmware 01.00.1600 drops service mode by itself after some seconds on Windows | only 1600 users report it | guy111a, fw 1600, Linux, 170 s held (PR #52) | user on Linux or another Windows PC; we cannot (our unit stays on 1400) | user, contributor |
| H4 | Our hooked dji_glasses on 1600 resets the USB mode after a while | drop comes after inject | U12:116 drop at `[1/6]` before inject; guy111a held on 1600 | goggles-side log of a drop (needs adb after it, H7 kills it) | contributor on 1600 |
| H7 (consequence, safety) | leaving service mode kills watchdog, bridge and our dji_glasses (adbd cgroup) | U:131 + U:134 | none in the logs | stage 3: `cat /proc/<pid>/cgroup` for watchdog, bridge, dji_glasses vs adbd | we, fw 1400 |

## Display queue (t5-a stage 0, code part)

- Display queue depth: inside DJI's display driver, "queue of 6" (`dispout.c:107`, from upstream analysis);
  not set by the receiver, no option changes it. -1001 = full.
- Receiver queues: decode queue `QCAP 16` access units (`eyepiece_bridge.c:247`, compile time); decoder
  output frames `-F <n>` (default 12, `eyepiece_bridge.c:42,663`; U:91 "12x3346432 B frames"); stream
  buffers 8x1 MiB fixed (`hwdec.c` `nstrm = 8`); dispout slots 32 fixed (`held[32]`).
- Without rebuild: `-F` (frames), `-M` / `EYEPIECE_METRICS` (push to latch p50/p95/max and refresh interval
  every 3 s, `dispout[M]:` line), `-Q` / `EYEPIECE_QSYNC` (VRR, experimental), `EYEPIECE_DISP_TS`
  keep|zero|now. Deploy passes none of them today (deploy_goggles3.py 696-698: only `-b`, `-l`).
- Counters in a live run: `dispout: pushed N, returned M, reclaimed (display drops) R, errors E` every 600
  frames; ep stats to the PC `shown`/`dropped` and `q` depth (`hw_frame`, `g_qn`); `-M` latch times.
  Queue depth itself = pushed - returned - reclaimed (2 in every line of 151714).

## Checklist for the stage 3 live run (fw 01.00.1400, under the lock)

1. Lock `C:/dev/.goggles-lock`; Integra off; goggles on, ADB already on or fresh (note which).
2. Before: `getprop ro.build.version.release`, `getprop init.svc.adbd`, `cat /proc/uptime`, `getenforce`,
   `cat /data/local/tmp/natartos_watchdog.state`.
3. Launcher, normal path, default options, 100 fps, 5 min with moving content (video at 1080p on the desktop).
4. During, at ~60 s (read-only): `pidof adbd eyepiece_bridge dji_glasses`, then
   `cat /proc/<pid>/cgroup` and `cat /proc/<pid>/stat` (field 5 pgrp, 6 session) for adbd, the watchdog sh,
   the bridge, our dji_glasses, `inject.sh` sh (H7).
5. Record: PC log, `dispout: pushed` lines, rx fps, then `cat` of `eyepiece.log`, `natartos_watchdog.log`.
6. Display queue: a 2 min `-M` run only if the lead adds the flag to deploy; otherwise note it as needed.
7. Count 0x64 tries and `transport id` from `adb devices -l` at start and end (expect 1 and constant).
8. Stop with the program's own exit (Ctrl+C / window close); after: same reads as step 2,
   `init.svc.dji_glasses=running`, watchdog state `done`, SELinux enforcing.
9. Stop if: goggles leave ADB, SELinux read-back mismatch, owner streaming, a non-rule-10 command needed.

## For the user in #9 (at most five; plain steps, no promises)

1. Which tool installed the `libusb0` driver on the goggles (DJI Assistant, a goggles/firmware tool, other)?
   Is anything of it running in the tray or as a service while the picture drops?
2. Close RGB/LED tools (AURA/Armoury Crate), flight-controller or 3D-printer software and anything that opens
   COM ports; run again; does the drop still come after ~20 s?
3. In Device Manager, USB Root Hubs / Generic USB Hub, Power Management: untick "Allow the computer to turn
   off this device"; Windows power plan: USB selective suspend Disabled; run again.
4. If there is a second PC or laptop (any GPU): one run there, with the log.
5. Right after a drop, Event Viewer > Windows Logs > System: entries from "Kernel-PnP", "USBHUB3" or
   "USBXHCI" at that minute (copy the text).

## Not verified

- That `_selinux_is_permissive` never reads "permissive" on an enforcing kernel (not re-read here).
- That adb's transport id rises once per USB attachment (adb server internals, not checked on this build).
- H7: that init on the goggles kills adb-spawned `setsid` processes when adbd stops (no goggles in stage 1).
- The user's ffmpeg command, NVENC bitstream and monitor rate (not in the log); their goggles-side logs.
- `gh issue view` failed on token scopes; texts were read with `gh api` instead.
