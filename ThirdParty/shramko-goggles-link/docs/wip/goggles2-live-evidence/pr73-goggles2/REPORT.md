# PR #73, reworked branch `intake/pr-73` at 8c54b4d: live check on a DJI Goggles 2 (2026-12-03, 23:11-23:35)

Owner at the goggles, agent at the PC. One run at a time. Only the goggles on USB (step 8 skipped). Steps as listed in
`docs/wip/goggles2-live.md`, section "Reworked branch: live check". Setup in `00-setup.txt`; console text of every step in
`stepN-*.txt`; every `run-*.log` and `bridge-*.jsonl` of the session in `logs/`.

| # | Step | Result | Owner's answer | Files |
| --- | --- | --- | --- | --- |
| 1 | `--selfcheck --experimental-bridge` | exit 1 only because adb is not installed on this PC (`FAIL adb`); every other line PASS: goggles-bridge at f153064, DJI driver 5.0.0.7 on MI_04 and `libusb0_device.dll` present, the Goggles 2 listed as bridge-layout device. Python 3.12.0, PyUSB 1.3.1. | – | `step1-selfcheck.txt`, `logs/run-20261203-231158.log` |
| 2 | `--bridge-probe`, Virtual Flight closed | reply `E3T ZV900 AC Jun  5 2026\|10:33:04`, "Only the identity request was sent.", exit 0 | VF closed | `step2-probe-vf-closed.txt`, `logs/run-20261203-231355.log` |
| 3 | `--bridge-probe`, Virtual Flight open | same reply, exit 0 | VF open | `step3-probe-vf-open.txt`, `logs/run-20261203-231300.log` |
| 4 | `--bridge-seconds=60` (100 fps, 32 Mbps, gfxcapture + nvenc) | READY 0.05 s, 1,580 frames, largest 43,117 B, oversize 0, guard 0, exit 0 | picture: **yes** | `step4-60s.txt`, `logs/*-231459.*` |
| 5a | no time limit; the agent's Ctrl+C helper did not stop it; owner closed the console window at 78 s | "the window was closed: stopping the engine", 2,173 frames, clean stop | goggles back to Virtual Flight by themselves: **yes** | `step5a-window-closed.txt`, `logs/*-23174*.*` |
| 5b | no time limit; owner pressed Ctrl+C after ~54 s | "Stopped. Nothing more is sent to the goggles.", 1,549 frames, largest 43,524 B, oversize 0 | back to Virtual Flight by themselves: **yes** | `step5b-ctrl-c.txt`, `logs/*-232034.*` |
| 6 | `--bridge-seconds=120`, cable pulled ~5 s at 40 s | link lost at 40.07 s, "no DJI device on USB", reconnected at 48.24 s (attempt 9), identity read again, streaming at 48.65 s; 5,750 frames in two sessions, largest 42,968 B, oversize 0, ended at 120.2 s | picture back by itself: **yes** | `step6-cable-pulled.txt`, `logs/*-232236.*` |
| 7 | DJI Assistant 2 (Consumer Drones Series 2.1.42) open | "DJI Assistant 2 is open. This program does not close it." then `Problem: Another program holds the goggles' USB link ... Close DJI Assistant 2, then start again. Nothing was sent to the goggles.` Bridge log: `starting`, `error`, `stopped`, no `control_send`. All four Assistant processes still running afterwards (same PIDs). | – | `step7-assistant-open.txt`, `logs/*-23302*.*` |
| 8 | second DJI device (a DJI remote controller) | skipped: Windows never enumerated it, probably a charge-only cable | – | `step8-skipped.txt` |
| 9 | end check without the program | unplug 10 s, plug back, menu and Virtual Flight | everything as before: **yes** | `step9-end-check.txt` |

Also in `logs/`: `run-20261203-232802.log` + `bridge-20261203-232802.jsonl`, a normal 30 s run started while Assistant had just been closed ("DJI Assistant running: no"; 1,338 frames, largest 42,865 B, oversize 0).

Outgoing control packets over all streaming runs of this session (`control_send` rows, bytes 9 and 10 of the DUML frame):
`00/00` heartbeat, `00/ff` identity, `0b/1a` simulator mode, nothing else. Exactly one identity and one simulator-mode packet per
session; the engine's first write of a session is a heartbeat, then identity, then simulator mode (the wrapper's own probe
before the engine is not in the jsonl but in the run log).

## Answers to the questions in the PR

1. **Identity first.** Yes: the Goggles 2 (firmware 01.13.00.00) answer `00/ff` with no heartbeat before it, both with
   Virtual Flight closed and open (steps 2 and 3, same reply `E3T ZV900 AC Jun  5 2026|10:33:04`).
2. **Two DJI devices.** This PC has only the goggles (port `Port_#0003.Hub_#0002`). The selfcheck output with the goggles on
   their port is in `step1-selfcheck.txt`; no hub variant and no second device were available, so the refusal was not run live.
3. **DJI Assistant 2.** In the first ladder (branch at 79fb84a) Assistant was closed before every run as a precaution from
   the task's rules; it was never seen to break a run. On the reworked branch the busy claim is detected and refused (step 7).
4. **Timing failures.** `tests/test_resume_after_pause.py::test_idle_dim_resume_continues_the_session` and
   `::test_health_pause_resume_continues_the_session`, on the 1.3.1 base 9413d76 and still on 8c54b4d (2 failed in 14 s on
   this PC: AMD Ryzen 7 5800X, Windows 11, Python 3.12.0). Both fail at the assertion on line 107.

## Small observations

- When `--bridge-seconds` ends a run, no "Stopped" line is printed; the prompt just returns (steps 4, 6).
- The run log's "bridge path summary" counts `frames` of the last session only (3,340 in step 6), while the two
  `session_ended` rows add up to 5,750.
- The agent's helper that attaches to the launcher's console and raises CTRL_C_EVENT stopped the first-ladder launcher in
  0.4 s but not the reworked one (5a); a real Ctrl+C typed by the owner works (5b). Not investigated further.

## Not verified here

Second DJI device (step 8), goggles behind a hub, `--capture=ddagrab`, AMD / Intel encoders, Integra, other firmware, runs
longer than 120 s, latency. The test suite was not re-run on 8c54b4d apart from `tests/test_resume_after_pause.py`.
