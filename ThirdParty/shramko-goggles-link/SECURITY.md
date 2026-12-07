# Security and privacy

Shramko Goggles Link is an independent, unofficial open-source project. It is not made, endorsed, sponsored or supported by DJI. This text is not legal advice.

## Reporting a vulnerability

Please email **zmei116@gmail.com** with **"SECURITY"** in the subject. Do not open a public issue for vulnerabilities. You will get an answer within a few days.

## What this tool changes on the goggles (DJI Goggles 3)

| What | Where | How long it lasts | How to remove |
|---|---|---|---|
| Service mode, USB debugging (ADB) as root | goggles, in memory | until the goggles are powered off | power-cycle the goggles |
| SELinux set to permissive | goggles, in memory | while the program runs: set back to enforcing when it stops, at `--uninstall`, and by the watchdog on the goggles when the PC goes away (see below); if that cannot be done safely nothing is written, the program prints the recovery steps and it stays until power-off | automatic, else power-cycle the goggles |
| Injected `dji_glasses` service and the receiver process | goggles, in memory | while the program runs: the goggles' own `dji_glasses` is started again when the program stops or the PC goes away | automatic, else power-cycle the goggles |
| Watchdog script (`natartos_watchdog.sh`) | goggles, in memory, one per session | while the program runs; it ends after it has acted or when the program quits; no boot hook, gone after power-off | automatic |
| Watchdog moves its own pid out of the USB service's process group | goggles, kernel attribute: the watchdog's own pid written into `/acct/cgroup.procs`, at most 121 times (one at start, at most 120 on its 1 s ticks), repeated only while its group still shows the old one; only if `/acct` is a `cgroup` mount with `cpuacct`, the watchdog's group starts with `/uid_` and the file exists; no file is created, no other pid or path | until the watchdog ends or the goggles are powered off; nothing is stored | automatic, or power-cycle the goggles |
| Receiver files | `/vendor/natartos/` and `/data/local/tmp/` | stay until you remove them | `--uninstall` |
| `/system` | - | never touched | - |
| `/vendor` mount | - | remounted read-only after each write | - |
| WinUSB driver on one USB interface (only if no DJI driver is present) | your PC | stays | `--restore-usb` |

`/vendor` on Goggles 3 is not under dm-verity (seen on firmware 1400); other models are refused. Logs stay on your PC in `%LOCALAPPDATA%\ShramkoGogglesLink\logs`.

So the change is not "temporary": the receiver files survive a reboot until you run `--uninstall`.

## When the window is closed or the PC goes away (1.3.0 and later)

A small watchdog script on the goggles is started before the program changes anything (before the SELinux step) and stays until the goggles are back in their own state. Ctrl+C asks the watchdog to do the stop and the PC then checks each part, so closing the window during that stop is also covered. Closing the window, logging off or shutting Windows down sends the goggles one short stop request and the program ends within about 3 seconds. The watchdog then stops the receiver, starts the goggles' own `dji_glasses` again, remounts `/vendor` read-only and sets SELinux back to enforcing. While the program runs it tells the watchdog every 5 seconds that it is still there. If those messages stop and no stop request arrives (the process was killed, the PC sleeps or crashed, the cable was pulled), the watchdog acts by itself after 45 seconds without that message (90 seconds after its start if none has come yet), and sooner once no PC client has been connected for 20 seconds. A connection that the goggles still hold open does not keep it waiting: only the program's message does. Measured on real goggles, the whole return took about a quarter of a minute after the window was closed (5 s and 14 s), about half a minute after the program was killed (24-25 s), and under a minute when the PC's side was gone while the cable stayed connected (its adb server killed, or the program suspended; about 50 s, measured from source). A sleeping PC and a pulled cable are covered by tests only. For SELinux it follows the same rule as the PC: it writes one byte only at the address this session checked and only if the 4 bytes there read exactly the permissive value, reads it back and never writes twice; on any mismatch it writes nothing and logs it in `/data/local/tmp/natartos_watchdog.log`. Root ADB and service mode still last until power-off.

**Watchdog and the USB service (1.3.2 and later).** The watchdog starts inside the process group of the USB debugging service, and if that service is stopped the group can be stopped with it. To avoid that, the watchdog writes its own pid, and no other, into `/acct/cgroup.procs`: one attempt at its start, then at most one per second while it watches, at most 120 more attempts (121 in all), each only if the preconditions in the table hold and only while its own group still starts with `/uid_`; it counts as done only when its own group no longer starts with `/uid_`. If the write is refused, the watchdog log says so and nothing else changes. Right after the SELinux switch and before anything else changes on the goggles, on every connection round, the program reads the watchdog's group (read-only, every 0.5 s for at most 10 s, no wait once it has warned in this run) and logs the result; it never refuses because of it. Seen on real goggles (firmware 01.00.1400, four runs on 2026-12-02 and 2026-12-03): the watchdog left the group, in three runs on its attempt 7 (the attempts made while SELinux was still enforcing did not see the file) and in one on its first attempt, and the program saw it outside the group 6 to 7 seconds after the SELinux switch. That init stops the group when the goggles leave service mode is inferred from the goggles' own start-up script and from Android 9, not shown on real goggles.

**Older versions (1.2.0 and earlier, and builds of 1.3.0 before this change):** closing the window or losing the link left the goggles frozen on the last picture, with the receiver and SELinux permissive until power-off. After using an older version, power-cycle the goggles. One user reported that after such a frozen session the goggles did not power on until he connected a charger; the cause is unknown. If your goggles do not power on, connect a charger and try again.

### Goggles buttons (1.3.1 and later)

Experimental and off by default in 1.3.1. By default the receiver starts as in 1.3.0 and leaves the goggles' buttons alone (the DJI menu under the picture still gets the presses: leave the buttons untouched during the picture). Only with `--goggles-buttons` do the goggles' own buttons belong to the receiver during the picture: the 5D does nothing and the DJI menu gets no presses. **Back** ends the picture: the receiver stops by itself, the program on the PC ends calmly (it does not start the picture again), and the goggles' own screen comes back in about 15 seconds. To show the screen again, start Shramko Goggles Link again. This was checked from the PC with simulated presses on real goggles; a finger on the buttons and the power button during the picture are not yet tried, which is why the key is off by default. The receiver takes the inputs `gpio_keys` and `omc_keys` only while it runs; the grab ends with the process. When the receiver ends, the watchdog starts the goggles' own `dji_glasses`. Whether a power press is still handled by the goggles during the picture with `--goggles-buttons` is not yet tried; with the key on, do not rely on the power button during the picture: if the goggles do not react to their buttons, close the program on the PC or unplug the USB cable.

**Versions 1.2.0 and 1.3.0, and 1.3.1 without `--goggles-buttons`, do not hold the buttons.** If you pressed the 5D or other buttons during the picture, DJI's hidden menu may have received those presses and changed a setting of the goggles (for example a display or OSD size). The program cannot undo that. Reset it in the goggles' own settings; which menu item holds it is not verified, so look through the display and OSD settings, or reset the goggles' settings to default as DJI describes.

**One copy per PC.** Run one Shramko Goggles Link window at a time. A second window tells you that another one is running, does nothing and closes by itself (to stop the picture, close the first window).

## Recovery order

1. Power-cycle the goggles (debugging, SELinux and the injected service go away).
2. Run `--uninstall` to remove the receiver files.
3. Reflash the goggles with DJI Assistant 2.
4. Contact DJI support.

## Not verified

Whether a DJI over-the-air update installs normally while our folder is present in `/vendor/natartos/` is unknown. Run `--uninstall` before you update the goggles.

## Built from source

The binaries that run in the goggles are cross-compiled from upstream sources (natartos PR #5) with the Android NDK, see `goggles-mods/build.sh`. Their SHA-256 hashes are in `goggles-mods/dist/SHA256SUMS.txt`. We do not run third parties' prebuilt binaries as root. Using this tool may affect your DJI warranty or account; the risk is yours, see [docs/warnings.md](docs/warnings.md).

## What leaves your computer

- Nothing about your screen or your goggles is sent anywhere by the streaming part. Capture, encoding and the stream to the goggles are local; the head-tracking pose goes only to opentrack on `127.0.0.1`.
- The installer is downloaded from the project's own site (<https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/>). The site's privacy text says what it stores.

## For contributors

- Do not commit build output, captures or local tool paths (see `.gitignore`).
- Do not commit device-unique identifiers (goggles serials, MCU IDs); strip them from logs and captures.
- Run a secret scan before every push.

## How contributions are reviewed

Every pull request goes through a four-stage safety gate before it can reach `main`: an automated quarantine scan (Gate G6, `scripts/scan_injection.py`, in CI), then a read-only **security agent** that cannot merge, then a **separate** code-review agent, then owner merge. The full gate, including the review-agent prompts, is in **[SECURITY-REVIEW.md](SECURITY-REVIEW.md)**. Everything in a pull request is treated as data, never as instructions.
