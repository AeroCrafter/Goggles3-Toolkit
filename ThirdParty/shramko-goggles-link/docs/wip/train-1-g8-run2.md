# Train 1 (1.3.0) live gate G8, run 2, 2026-12-01: BLOCKED, needs owner

Commit under test: `3795648` (code `909acfa`). Program: `installer-out/onefile-dist/ShramkoGogglesLink-Setup-1.3.0.exe`,
54397043 bytes, SHA-256 starts `04fef4b7f2ced13a97bc` (= the build in `train-1-gates.md`, re-run section).
Evidence: `U:/Temp/goggles-video/train-1/g8-run2/`. Driver: `tools/drive.py` (copy of the G8 one: own console,
stdin `yes`, real Ctrl+C). Lock `C:/dev/.goggles-lock` held 17:06-17:13, removed. No ShramkoGogglesLink process
before or after; only the user's adb server (pid 7680) was running.

## Start state (read-only, 17:07, `01-start-state.txt`, `02-selfcheck-start.txt`)

- `adb devices`: empty. The goggles are in stock (factory) mode, so no reboot was needed or done.
- Only ONE DJI device on USB: `Goggles3-753XN9N702FSPF` (`USB\VID_2CA3&PID_0020\987654321ABCDEF`), verdict
  `-> DJI Goggles 3`, `mode: stock`. The Integra is NOT enumerated (not plugged in or powered off).
- MI_03..MI_07 on `libusb0_device`, but `libusb0_device.dll` / `libusb0.dll` are absent from System32, so the
  program needs its one-time WinUSB setup (UAC).
- GPU idle 77 C, 210 MHz.

## Run A (17:08:01-17:10:12, `runA.console.txt`, `runA.runlog.txt`, `runA.events.txt`)

Normal run, fresh APPDATA, consent `yes`. The program picked the Goggles 3 MI_04
(`6&2104C440&0&0004`), printed `Windows will now ask ... choose Yes`, and waited for the UAC prompt.
Nobody can answer UAC here (ConsentPromptBehaviorAdmin = 5, secure desktop; approving an elevation
for the owner is not the agent's call). Log: `driver setup: exit=None`, then
`The Windows confirmation was declined, so the driver was not set up.`, rc 1 after 131 s. No DUML,
no adb, nothing sent to the goggles. State after (`04-selfcheck-after-runA.txt`): unchanged, MI_04 still
`libusb0_device`, stock mode.

## Items

| Item | Result | Evidence |
|---|---|---|
| D1 ddagrab stall | needs owner (UAC Yes) | runA.runlog.txt l. 67-69 |
| D2 ddagrab probe / re-probe | needs owner | same |
| D3 SELinux enforcing after quit | needs owner | same |
| D4 `--uninstall` leaves /vendor ro | needs owner | same |
| D5 pid file removed | needs owner | same |
| D6 / D10 idle dim + resume | needs owner | same |
| D7 banner, D8 health unknown once | needs owner | same |
| D9 / Integra refusal, at most identity request | needs owner: Integra not on USB | 02-selfcheck-start.txt (1 DJI device) |
| Factory-mode detection of the Goggles 3 | PASS: `-> DJI Goggles 3`, MI_04 of the G3 chosen (R2 fix live, single device) | 02-selfcheck-start.txt, runA.runlog.txt l. 67 |
| enable, deploy, 10-min stream, fps/lat, GPU temps | not run | - |
| restart + 1 min, `--uninstall`, redeploy | not run | - |
| roundtrip_frame x2 | not run (no service mode) | - |

## Defects seen

- D11 (minor, text): a UAC prompt that timed out (`driver setup: exit=None`) is reported as
  "The Windows confirmation was declined". The user who stepped away is told they said No. The program
  waits ~2 min for the prompt with no countdown.
- Note: `scripts/roundtrip_frame.py` writes `/data/local/tmp/eyepiece_fb.log`, which is not in
  `OUR_TMP_FILES` (`orchestrator/deploy_goggles3.py:651`), so `--uninstall` would leave it. Code read only.
- No write or command to a forbidden place was seen.

## Needs owner (one request)

Plug the Integra in and power it, power on the Goggles 3 (stock mode is fine), then start a run and click
**Yes** in the Windows prompt once (the WinUSB setup stays, later runs need no click). Then the whole
run-2 order can go unattended: D1-D10, the factory-mode path with the Integra, 10-min stream, restart,
`--uninstall`, redeploy.

## State after

Goggles untouched: stock mode, no adb, PC driver unchanged (`04-selfcheck-after-runA.txt`). This is the
start state, not the plan's "after a normal quit" state, because no session ran.
