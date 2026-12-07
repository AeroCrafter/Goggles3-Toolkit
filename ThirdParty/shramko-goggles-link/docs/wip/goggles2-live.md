# goggles2-live: live check of the Goggles 2 bridge path (branch goggles2-bridge)

Date: 2026-12-02 / 2026-12-03. Owner at the goggles, agent at the PC. One live run at a time, DJI Assistant 2 closed.

## Setup

| Item | Value |
| --- | --- |
| PC | AMD Ryzen 7 5800X, NVIDIA GeForce RTX 3070 (driver 32.0.16.1742), Windows 11 Pro 10.0.26200 |
| Goggles | DJI Goggles 2, identity `E3T ZV900 AC Jun  5 2026|10:33:04`, firmware 01.13.00.00 (shown in the goggles' About screen) |
| USB | VID 2CA3 PID 0020, interface MI_04 (ff/43/01, bulk OUT 0x04 / IN 0x85) |
| Driver on MI_04 | DJI `libusb0_device` 5.0.0.7 (oem104.inf, `device_bulk.inf` from DJI Assistant 2 Consumer Drones Series 2.1.42); `C:\Windows\System32\libusb0_device.dll` SHA-256 `d2c16bd7…c3743` = goggles-bridge `VERIFIED_DLL_SHA256`. No WinUSB or Zadig binding. The previous DJI driver 4.8.13.0 (oem40.inf, `dji_bulk.inf`) stays in the driver store; "Roll Back Driver" in Device Manager restores it. |
| Other interfaces | MI_00 RNDIS, MI_02 mass storage, MI_03/05/06/07 "MIxx" nodes also on libusb0_device: all left alone, never opened |
| ffmpeg | 9.1 full build (Gyan, winget `Gyan.FFmpeg`), given to the launcher through `SHRAMKO_FFMPEG` |
| Upstream | goggles-bridge f153064 (0.3.2) in `_upstream/goggles-bridge`, unchanged |
| Fork | this branch at `16cccc9` (two commits over v1.3.1 `9413d76`) |
| Encoder | h264_nvenc, gfxcapture, `-bf 0`, VBV ≤ 56,000 bytes per frame (`check_settings` refuses anything else) |

Commands, from the fork's directory, `.venv` active, `SHRAMKO_FFMPEG` set:

```
python shramko_goggles_link.py --selfcheck
python shramko_goggles_link.py --no-update-check                                                   (no flag)
python shramko_goggles_link.py --experimental-bridge --no-update-check --bridge-seconds=30          (Virtual Flight closed)
python shramko_goggles_link.py --experimental-bridge --no-update-check --fps=60  --bridge-bitrate-mbps=16 --bridge-seconds=60
python shramko_goggles_link.py --experimental-bridge --no-update-check --fps=100 --bridge-bitrate-mbps=32 --bridge-seconds=120
python shramko_goggles_link.py --experimental-bridge --no-update-check                              (Ctrl+C after 20 s)
python shramko_goggles_link.py --experimental-bridge --no-update-check --bridge-seconds=90          (cable pulled)
```

Logs: `%LOCALAPPDATA%\ShramkoGogglesLink\logs\run-*.log` (launcher) and `bridge-*.jsonl` (every event and every outgoing control packet in hex).

## Ladder

| # | Step | Result | Owner saw | Log |
| --- | --- | --- | --- | --- |
| 1 | `--selfcheck` with goggles on USB | Lists the Goggles 2 as a bridge-layout device with the driver and DLL lines. Sends nothing (no `bridge-*.jsonl` written). | – | – |
| 2 | Launcher without the flag | Stops before touching USB: this PC has no adb, so 1.3.1 ends at "adb not found". The exact 1.3.1 "not Goggles 3" refusal text was therefore not shown live; it is covered by `tests/test_bridge_goggles2.py` (dispatch and `NotGoggles3` before any packet). | – | run-20261202-215838 |
| 3 | Flag, Virtual Flight closed, 30 s | Hint "On the goggles, open More > DJI Virtual Flight …" then "Still waiting …". No `ready`, no `streaming`, 0 frames, exit 0 after 30 s. Outgoing packets: heartbeat ×41, identity ×11, simulator mode ×31, nothing else. | Normal goggles menu, no picture | bridge-20261202-225322 |
| 4 | Flag, 60 fps, 16 Mbps, 60 s | READY in under 1 s, 2,681 frames, largest 49,346 bytes, 0 oversize, 0 guard drops, exit 0 | PC screen (a game) in the goggles | bridge-20261202-220539 |
| 5 | Flag, 100 fps, 32 Mbps, 120 s | 7,587 frames, largest 43,629 bytes, 0 oversize, 0 guard drops, exit 0 | Picture, then back to Virtual Flight | bridge-20261202-220657 |
| 5b | Ctrl+C after 20 s of streaming | Exit code 0 in 0.40 s, "Stopped. The goggles go back to their Virtual Flight screen by themselves.", no ffmpeg or python left behind | Back to Virtual Flight screen | bridge-20261202-220933, run-20261202-220932 |
| 6 | Flag, 90 s, cable pulled ~5 s at 17 s | "The USB link ended (… A device attached to the system is not functioning) … The goggles left USB (cable pulled or switched off). Waiting …", then "The goggles are back on USB." at 25 s, identity read again, "The picture is back." 3,995 frames over both sessions, largest 44,803 bytes, 0 oversize, exit 0 | Picture went, picture came back | bridge-20261203-000653 |

Totals over all streaming runs: 14,648 frames sent, largest frame 49,346 bytes (limit 56,000), oversize frames 0, frame-guard drops 0.

Outgoing control packets recorded in every bridge log (`control_send`): `00/00` heartbeat, `00/ff` identity, `0b/1a` simulator mode, nothing else. Video frames (`0b/53`) are not logged packet by packet but pass the same `GuardedTransport` allowlist and size guard. No service mode (`0x64`), no ADB, no scan, no file push: `GuardedTransport` refuses anything else before it reaches USB.

## Fix found by the live check

Run 4 at first never connected ("Waiting for the goggles on USB"). The DJI libusb0 nodes report iProduct "BULK Interface", not the goggles' bus name (`e3t`), so the strict name filter kept nothing. Commit `16cccc9`: with one DJI device on USB every libusb0 node is offered to upstream's own selector (which checks the interface class and the identity reply); with several DJI devices the nodes are matched to the chosen PnP device by the driver's `location` field or the hub port and a mismatch refuses.

## Not verified

- Goggles Integra (ZV901): no unit. Same code path, identity gate accepts it.
- Firmware other than 01.13.00.00. Upstream lists 01.12 and 01.14 as tested; 01.13 sits between them and worked here.
- AMD encoder (`h264_amf`): only nvenc was run.
- Several DJI devices on USB at once (strict selector): tests only (`tests/test_bridge_goggles2.py`, selector group).
- Oversize frames and the 3-in-10-s stop: never triggered live (largest frame 49,346 < 56,000); covered by `tests/test_bridge_goggles2.py` and `scripts/simulate_goggles2.py` scene `oversize`.
- Goggles switched off (not cable pulled) during a run; a lost link while Virtual Flight is closed on the goggles.
- Exact 1.3.1 "not Goggles 3" refusal text on the console (adb missing on this PC, see step 2).
- Runs longer than 120 s; thermal or memory behaviour over an hour.
- Audio, head tracking: not part of this path.
- Linux / macOS: the bridge path is Windows only (`check_settings` requires it).

## Reworked branch: live check

For the author, on `intake/pr-73`, with only his Goggles 2 on USB. Fetch the branch, run
`scripts/fetch_upstreams.ps1` (pinned commit), then:

1. `python -X utf8 shramko_goggles_link.py --selfcheck --experimental-bridge`. Send the output, plus `python --version` and `pip show pyusb`.
2. Goggles on, Virtual Flight closed: `... --experimental-bridge --bridge-probe`. Send the output.
3. Open More > DJI Virtual Flight: `... --experimental-bridge --bridge-probe` again. Send the output. (Steps 2 and 3 show what the goggles answer to the identity request in each state.)
4. Virtual Flight open: `... --experimental-bridge --bridge-seconds=60`. Is there a picture on the goggles (yes/no)?
5. Start again without `--bridge-seconds`, after a minute press Ctrl+C. Do the goggles show their Virtual Flight screen again by themselves (yes/no)?
6. Start again, pull the cable for 5 s and plug it back. Is the picture back by itself (yes/no)?
7. With DJI Assistant 2 open, start again. Expected: Assistant stays open; either the picture runs or the message "Close DJI Assistant 2, then start again". Which one?
8. Only with a second DJI device at hand (a remote controller is enough): plug it in and start. Expected: the refusal "Unplug the other DJI device". Skip otherwise.
9. At the end: unplug 10 s, plug back, open the normal menu and Virtual Flight without our program. Everything as before (yes/no)?

Send back the console text of every step and all `bridge-*.jsonl` and `run-*.log` files of the session.

Not asked: testing an Integra, filming the eyepiece, provoking the oversize stop, going above 32 Mbit/s, changing firmware or settings, running DJI Assistant updates, binding any driver, running as administrator, plugging in a Goggles 3.

## Live check on a Goggles Integra: one unit that answered `E3T ZV901 ...` (2026-12-03, branch intake/pr-73 at 4447b61)

Owner at the goggles, agent at the PC, one live run at a time, DJI Assistant 2 closed, Goggles 3 unplugged. Plan: steps 1-6 of the review plan for this branch. Clean pass of steps 1-5 at 12:31-12:35 (round 4), then a long run at 12:47:57-13:08:44 (below); earlier attempts at 12:01 and 12:06-12:17 are listed below because they found the item in "Found by the live check". Evidence folder: `U:/Temp/goggles-video/t4-c/integra/` (`round4/`, `longrun/`, `attempt1/`, `attempt2/`).

### Setup

| Item | Value |
| --- | --- |
| PC | Laptop, Intel Core i7-11800H with Intel graphics and an NVIDIA GeForce RTX 3070 (hybrid graphics), Windows 11 |
| Goggles | DJI Goggles Integra, identity reply `E3T ZV901 AC Feb 27 2025|04:28:11`; firmware version not recorded |
| USB | VID 2CA3 PID 0020, bus name `e3t-<serial>`, port `Port_#0004.Hub_#0001`; layout `MI_00=rndis MI_02=storage MI_03=bulk MI_04=bulk MI_05=bulk MI_06=bulk MI_07=bulk` |
| Drivers (`state-before.txt`) | MI_00 `usbrndis6`; MI_02 `USBSTOR`; MI_03, MI_04, MI_05, MI_06, MI_07 `libusb0_device` 5.0.0.7 (`oem109.inf`); parent `usbccgp` |
| Driver on MI_04 | `libusb0_device` 5.0.0.7 before and after every step (`state-stepN-pre/post.txt`, `state-after-steps45.txt`); not changed by us. `C:\Windows\System32\libusb0_device.dll` present, SHA-256 `d2c16bd7…c3743` |
| ffmpeg | 9.1 full build (Gyan), through `SHRAMKO_FFMPEG`; encoders listed by selfcheck: h264_nvenc, h264_amf, h264_qsv, libx264 |
| Engine | goggles-bridge at the pin `f153064`, loaded from a separate pinned checkout |
| PyUSB | 1.2.1 (the pin's `requirements.txt` asks for `PyUSB==1.3.1`; not upgraded on purpose, run on 1.2.1) |
| Launcher | `shramko_goggles_link.py` 1.3.2 from this branch (banner text) |

Commands (from the branch directory, `python -X utf8`; the launcher environment had only `SHRAMKO_GOGGLES_BRIDGE` and `SHRAMKO_FFMPEG` set for the run):

```
python -X utf8 shramko_goggles_link.py --selfcheck --experimental-bridge
python -X utf8 shramko_goggles_link.py --experimental-bridge --bridge-probe --no-update-check          (Virtual Flight closed)
python -X utf8 shramko_goggles_link.py --experimental-bridge --bridge-probe --no-update-check          (Virtual Flight open)
python -X utf8 shramko_goggles_link.py --experimental-bridge --bridge-seconds=20 --bridge-bitrate-mbps=8 --fps=60 --capture=ddagrab --no-update-check
python -X utf8 shramko_goggles_link.py --experimental-bridge --bridge-bitrate-mbps=8 --fps=60 --capture=ddagrab --no-update-check          (Ctrl+C after ~30 s)
```

Attempt 2 ran step 4 without `--capture=ddagrab` (default capture `gfxcapture`), see below.

### Ladder

Round 4 (12:31-12:35). Numbers are from the `stepN.result` files, the `bridge-*.jsonl` `stats` and `session_ended` rows and the run logs.

| # | Step | Result | Owner saw | Log |
| --- | --- | --- | --- | --- |
| 1 | `--selfcheck --experimental-bridge` | GO, exit 0, 0.4 s. One `INFO  DJI device ...` line, `-> not Goggles 3`; line "Goggles 2 / Integra path (experimental, --experimental-bridge)"; `PASS  goggles-bridge: at f153064`; `PASS  DJI driver 5.0.0.7 on MI_04 and libusb0_device.dll present`; `selfcheck: PASS` | not asked | `run-20261203-123134.log` |
| 2 | `--bridge-probe`, Virtual Flight closed (per the lead; no owner answer file for round 4) | GO, exit 0, 0.7 s. Reply `E3T ZV901 AC Feb 27 2025|04:28:11`; "DJI Goggles Integra: this path would stream to it. Only the identity request was sent." No `ffmpeg.exe` seen | not asked | `run-20261203-123213.log` |
| 3 | Same, Virtual Flight open (per the lead) | GO, exit 0, 0.7 s. Same reply and verdict | not asked | `run-20261203-123252.log` |
| 4 | 20 s, 8 Mbps, 60 fps, `--capture=ddagrab` | GO, exit 0, 20.8 s. READY at 0.025 s, streaming at 0.58 s. 1,168 frames, 7,233,005 bytes, discarded 0. Largest frame 27,825 bytes (limit 56,000), oversize 0, `frame_guard` rows 0, `guard_dropped` 0. Printed stats: 53.8 / 59.9 / 60.1 fps, `usb send p95` 4.13 / 2.79 / 2.49 ms. `ffmpeg.exe` gone in 0.01 s | nobody was looking | `bridge-20261203-123339.jsonl`, `.encoder-1.log`, `run-20261203-123339.log` |
| 5 | Same without `--bridge-seconds`, Ctrl+C after 30.2 s | GO, exit 0, 31.5 s. READY at 0.022 s, streaming at 0.41 s. 1,812 frames, 9,547,752 bytes, discarded 0. Largest frame 27,844 bytes, oversize 0, `frame_guard` rows 0, `guard_dropped` 0, sessions 1, lost 0, errors none. Printed stats at 5 s steps: 55.8 / 59.3 / 60.1 / 59.9 / 60.0 / 60.0 fps, `usb send p95` 4.56 / 3.16 / 3.13 / 3.28 / 2.89 / 2.62 ms. Stop line "Stopped. Nothing more is sent to the goggles."; `ffmpeg.exe` gone in 0.43 s | nobody was looking; whether the Integra returned to its Virtual Flight screen by itself: not recorded | `bridge-20261203-123446.jsonl`, `.encoder-1.log`, `run-20261203-123445.log` |
| 5L | Long run, same command, started 12:47:57, stopped by Ctrl+C at 1,246.3 s | GO, rc 0, 1,246.9 s; details in "Long run" below | the owner looked into the Integra and confirmed the PC desktop is visible; he pulled the cable during the run (see below) | `longrun/step5-console.txt`, `longrun/step5-bridge-20261203-124757.jsonl`, `longrun/step5-run-20261203-124757.log` |
| 6 | Unplug 10 s, normal menu and Virtual Flight without our program | not done in round 4. Attempt 2 (12:17): owner answer "everything as before" = no; the owner asked what it means, so the answer is not usable; MI_04 `libusb0_device` before and after | – | `attempt2/owner-answers.txt`, `attempt2/lead-note.txt` |

Packets sent to the goggles, counted from the `control_send` rows of each `bridge-*.jsonl` (small Python one-off, `-I`, evidence files only). Types were told apart by the command set and id bytes of each DUML frame (bytes 9 and 10 of the hex: `00/00` heartbeat, `00/ff` identity request, `0b/1a` simulator mode). Video frames are not logged packet by packet.

| Run | `00/00` heartbeat | `00/ff` identity | `0b/1a` simulator mode | Other types |
| --- | --- | --- | --- | --- |
| step 4, round 4 | 40 | 1 | 1 | none |
| step 5, round 4 | 62 | 1 | 1 | none |
| step 4, attempt 2 (failed) | 2 | 1 | 1 | none |

Earlier attempts (same plan steps):

| Attempt | Result |
| --- | --- |
| 1 (12:01) | Step 1 passed in fact (selfcheck exit 0, the Integra line is there). Our check tool stopped the run because it matched the text "not Goggles 3" as a Goggles 3 verdict. A parsing error of the check tool, not of the program. |
| 2 (12:06-12:17) | Step 1 GO; step 2 GO (Virtual Flight closed), step 3 GO (Virtual Flight open), both exit 0, 0.7 s, same identity reply. Step 4 failed after 1.7 s (below). Owner: no picture (expected, 0 frames), no freeze or black screen. End check: see step 6. |
| 3 (12:21) | Refused by our check tool before anything was sent (it mistook another agent's test command for a running launcher). |

### Long run

Same command as step 5 (60 fps, 8 Mbps, `--capture=ddagrab`, `h264_nvenc`), no `--bridge-seconds`. Numbers from `longrun/step5.result`, `step5-console.txt`, the `step5-bridge-20261203-124757.jsonl` rows and `step5-run-20261203-124757.log`.

- Run 12:47:57-13:08:44, 1,246.9 s (rc 0). Two sessions, one lost link, no errors in the program's own summary: 71,154 frames in total (61,777 + 9,377), discarded 0.
- Printed rates stayed at about 60 fps (the first stats line of each session 49-52 fps). Frame sizes: the largest frame per stats row was 22,448 to 27,837 bytes (limit 56,000), oversize 0 in every row, `frame_guard` rows 0, `guard_dropped` 0.
- The owner looked into the goggles and confirmed that the laptop desktop is visible.
- Cable pulled by the owner during the run (13:05, 1,031 s into the run). The engine reported a libusb0 reaping error ("device attached to the system is not functioning"), then "no DJI device on USB". By the owner's account the Integra went back to its Virtual Flight screen. After he plugged the cable back, the program found the goggles again by itself (attempt 58 at 1,088.6 s), sent the identity request again (reply `E3T ZV901 AC Feb 27 2025|04:28:11`) and printed "The goggles are back on USB." and "The picture is back." The log shows `streaming` again at 1,089.2 s; nobody recorded what the owner saw at that moment beyond his chat remark that the picture returned.
- Stop by Ctrl+C (a Ctrl+C event; `ctrl_c_rc` is `None` in `step5.result`, so the Ctrl+C time itself is not in the files). The program printed "Stopped. Nothing more is sent to the goggles."; the last bridge row `stopped` is at 1,246.26 s and the run ended at 1,246.9 s, rc 0. The line `STEP 5: STOP the USB link ended during the run` in `longrun/step5.result` is a label of our check tool for the pulled cable, not a failure of the program.
- After the run (`longrun/state-after-longrun.txt`): MI_04 still `libusb0_device` 5.0.0.7 (`oem109.inf`), the same five libusb0 interfaces, no `ffmpeg.exe`, no process of the program.

### Found by the live check

1. **gfxcapture with NVENC cannot start on this hybrid Intel + NVIDIA laptop; `--capture=ddagrab` works.** Attempt 2, step 4 (default capture `gfxcapture`, `h264_nvenc`, exit 1 after 1.7 s). The console said only: `Problem: Capture ended. See ...\bridge-20261203-121155.encoder-1.log`. The encoder log says `[h264_nvenc ...] OpenEncodeSessionEx failed: no encode device (1): (no details)`, then "Error while opening encoder", `frame=0`, "Conversion failed!". The input there was `gfxcapture=monitor_idx=0 ... d3d11` (frames on the device that captures them), so the encoder was given frames that live on the other GPU. With `--capture=ddagrab` (rounds 4 steps 4-5) the same machine streamed with 0 oversize frames. Proposal: the message says it in plain words (hybrid graphics: try `--capture=ddagrab`), or the program falls back to `ddagrab` by itself when the encoder log shows "no encode device". We have not tried either; the reason given above for the frame placement is our reading of the log, not something ffmpeg printed. Update: the hint is now added (when the encoder log shows `OpenEncodeSessionEx failed` or `no encode device` and the capture was not `ddagrab`, the window says to start again with `--capture=ddagrab`; no automatic fallback); not yet checked live.
2. **What the goggles got in the failed run, and what was left behind.** From `attempt2/step4-bridge-20261203-121155.jsonl`: `connected`, then 4 `control_send` rows: heartbeat ×2, identity ×1, simulator mode ×1; `ready` at 0.0236 s with identity `E3T ZV901 AC Feb 27 2025|04:28:11`; then `error` "Capture ended" at 1.106 s, `session_ended`, `stopped`. No `streaming` row, no `stats` row, frames 0, no video. `state-after.txt`: MI_04 still `libusb0_device`, no `ffmpeg.exe` and no process of ours left. The simulator-mode packet was sent before the encoder failed, so the goggles had received the Virtual Flight handshake without a picture; the owner's end check in this attempt is the one with the unusable answer (step 6), so whether the Integra was affected: not verified.
3. **Not a program fault:** attempt 1 (check tool parsing) and the 12:21 refusal (check tool saw another agent's process).

### Not verified

- Whether the Integra returns to its Virtual Flight screen by itself after a stop by Ctrl+C: nobody was looking at the goggles at that moment (the 30 s run and the long run). The return after the cable pull is the owner's account only.
- `--capture=gfxcapture` on this hybrid Intel + NVIDIA laptop does not start NVENC (`no encode device`) and the program only says "Capture ended"; only `--capture=ddagrab` was run successfully. Neither the clearer message nor a fallback exists yet.
- PyUSB 1.2.1 on this PC while the engine asks for 1.3.1; no run on 1.3.1.
- One Integra unit of one firmware (the version was not recorded); Goggles 2 were not tried on this branch at 4447b61.
- Latency was not measured.
- Other PCs, other GPUs, AMD (`h264_amf`) and Intel (`h264_qsv`) encoders: not run.
- Step 6 of the plan, the end check "unplug 10 s, normal menu and Virtual Flight work as before": not done in the clean pass; the one answer from attempt 2 was "no" with a question about what it means.
- Whether the owner saw a picture in the 20 s and 30 s runs: nobody was looking. A picture was seen only in the long run.
- The Integra's real frame limit (56,000 bytes is the Goggles 2 value; the largest frame sent was 27,844 bytes in rounds 4 and 27,837 bytes in the long run).
- What libusb0 and PyUSB put on the bus at `claim_interface` (read from the code, not observed); the behaviour with DJI Assistant 2 open (no run with Assistant open).
- A second DJI device on USB (the refusal was not run live on this PC).
- Runs longer than the long run (about 21 minutes).
