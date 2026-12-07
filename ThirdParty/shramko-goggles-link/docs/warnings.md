# How it works and safety

Everything there is to know about what Shramko Goggles Link does with your goggles, in one place. This page is the GitHub copy of the details page on the project site: <https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/safety/>.

Shramko Goggles Link is an unofficial tool made by an FPV pilot for other pilots. It is not made, endorsed or supported by DJI. This text is not legal advice.

## What the program does on the goggles

On DJI Goggles 3 the program uses the goggles' own service mode and puts a small receiver on them:

- **Service mode and root ADB.** It turns on USB debugging (ADB) through an undocumented DJI command. The debugging session runs as root and is open to anything on the USB link until the goggles are powered off. Connect the goggles only to a PC you trust.
- **SELinux permissive during the session.** While the picture runs, a security setting of the goggles (SELinux) is set to permissive in memory and the goggles' `dji_glasses` service is replaced by an injected copy. When the session ends, SELinux is set back to enforcing and the goggles' own `dji_glasses` starts again. If SELinux cannot be set back safely, nothing is written, the recovery steps are printed (or logged on the goggles) and it stays permissive until power-off.
- **Receiver files.** A small receiver is copied to `/vendor/natartos/` and `/data/local/tmp/`. These files stay until you run `--uninstall`. `/vendor` is remounted read-only after each write.
- **Goggles buttons** (1.3.1; experimental, off by default). By default the receiver is started as in 1.3.0: it does not take the goggles' buttons, they act on the goggles' own menu behind the picture as in 1.3.0, and there is no need to press them during the picture. What we saw on real goggles without the key (presses sent from the PC): 5D down and up opened no DJI menu over the picture; Back held for 2 seconds stopped the picture, and the program brought it back by itself about 35 seconds later (it sets the receiver up again, as after a lost connection). To stop the picture for good, close the program on the PC. Only with `--goggles-buttons` is it started with `-b`: it takes over the goggles' button inputs (`gpio_keys` and `omc_keys`) while it runs and swallows the 5D; Back (a short click, or held 1.5 s; ignored in the first 2 s) ends it. This was checked from the PC with simulated presses on real goggles; a finger on the buttons and the power button during the picture are not yet tried. If the goggles do not react to their buttons, close the program on the PC or unplug the USB cable. The buttons are held only as long as the receiver lives: when it ends for any reason (Back, program closed, PC gone), the watchdog starts the goggles' own `dji_glasses` again and the buttons are theirs. If a receiver ever stayed alive, the program says so, and a power cycle frees them.
- **One kernel attribute for the watchdog** (1.3.2 and later). The watchdog script writes its own process number into `/acct/cgroup.procs`, so that it leaves the process group of the USB debugging service: one attempt at its start, then at most one per watchdog tick (about one a second) on at most 120 ticks, and only while its own group still shows the old one (at most 121 writes of the same number). It does this only if `/acct` is a `cgroup` mount with `cpuacct`, the script's own group starts with `/uid_` and the file already exists; it never creates a file and writes no other pid and no other path. Nothing is stored: it ends with the process and at power-off. If the write is not allowed, the watchdog log says so and the watchdog works as before. Right after switching the goggles' protection to permissive, and before it changes anything else on them, the program reads the watchdog's group without writing, for up to 10 seconds, on every connection round, and says in the log whether it is outside the group, or that it may not outlive the USB service. It never refuses to go on because of it.
- **Never touched:** `/system`.
- **On the PC:** if no DJI driver is present, Windows' own WinUSB driver is set up on one USB interface of the goggles (one Windows confirmation, first run only). Undo it with `--restore-usb`.

The table with every change, where it lives and how long it lasts is in [SECURITY.md](../SECURITY.md#what-this-tool-changes-on-the-goggles-dji-goggles-3).

## How the goggles get back to normal

- **Close the program** (close the window or press Ctrl+C). Since 1.3.0 the goggles return to the DJI screen by themselves: the receiver stops, the goggles' own `dji_glasses` starts again, `/vendor` is read-only and SELinux is enforcing again.
- **The watchdog.** A small script on the goggles starts before the program changes anything. If the PC goes away without a word (the process was killed, the PC sleeps or crashed, the cable was pulled), it does the same stop by itself. What we measured on real goggles (firmware 01.00.1400): after you close the window they are back within about a quarter of a minute; if the program is killed, in about half a minute; if the PC's side is gone while the cable stays connected (the program is stuck or its connection service died), in under a minute (measured from source). A sleeping PC and a pulled cable use the same watchdog but are covered by tests only, not yet tried on real goggles. If the goggles ever stay on the last picture, switch them off and on. The watchdog is meant to keep running if the goggles leave service mode by themselves (its group is left as described above, seen on real goggles with firmware 01.00.1400); the moment itself, the goggles leaving service mode, was not provoked on real goggles, and the repeated connection drops some users see are not explained by it.
- **Back on the goggles** (1.3.1, only with `--goggles-buttons`; experimental). Back ends the picture; the watchdog does the same stop as above, the goggles' own screen comes back in about 15 seconds, and the program on the PC ends with no error and does not start the picture again. Checked from the PC with simulated presses; a finger on Back and the power button during the picture are not yet tried. Without the key the program does not hold Back: held for about 2 seconds it still stops the picture (the receiver stops by itself on a long Back), and the program then brings the picture back by itself in about 35 seconds; a short Back without the key was not tried.
- **Power off and on.** A power cycle ends service mode, root ADB and everything that runs in memory. It is the first step whenever something looks wrong.

When you check by adb: right after the goggles' SELinux is set back to enforcing, the root adb shell can for a while answer `getenforce` with "Permission denied" and no longer see `dji_glasses` or `/proc/uptime` in `pidof` or `ps`. That means enforcing, not a fault. Confirm the stock `dji_glasses` by `getprop init.svc.dji_glasses` (`running`) and by `/data/local/tmp/natartos_watchdog.log`, not by its process maps.

**Versions 1.2.0 and 1.3.0, and 1.3.1 without `--goggles-buttons`, do not hold the buttons.** If you pressed the 5D or other buttons during the picture, DJI's hidden menu may have received those presses and changed a setting of the goggles (for example a display or OSD size). The program cannot undo that. Reset it in the goggles' own settings; which menu item holds it is not verified, so look through the display and OSD settings, or reset the goggles' settings to default as DJI describes.

**One copy per PC.** Run one Shramko Goggles Link window at a time. A second window tells you that another one is running, does nothing and closes by itself (to stop the picture, close the first window).

## What stays and how to remove it

- **Until power-off:** service mode and root ADB.
- **Until `--uninstall`:** the receiver files in `/vendor/natartos/` and `/data/local/tmp/`.
- **On the PC until `--restore-usb`:** the WinUSB driver, if the program set it up.
- **To remove everything:** close the program first, then run it with `--uninstall` (with the goggles connected) and switch the goggles off and on. Run `--restore-usb` only if you want DJI Assistant 2 to use its own driver again.
- **If something goes wrong, in this order:** power-cycle the goggles; run `--uninstall`; reflash the firmware with DJI Assistant 2; contact DJI support. This project cannot repair goggles.
- **DJI updates:** whether a DJI over-the-air update installs while our folder is present is not verified. Run `--uninstall` before you update the goggles.

## Which goggles and firmware are verified

- **Verified by us on real goggles:** DJI Goggles 3, firmware 01.00.1400, on a Windows laptop with an RTX 3070 (the 1.3.0 live gate).
- **Reported working by users:** DJI Goggles 3 on firmware 01.00.1300, 01.00.1400 and 01.00.1600.
- **Not verified:** other firmware versions, AMD and Intel hardware encoders on real hardware, a DJI update with our files present.
- **Other models are refused:** DJI Goggles Integra, Goggles 2, Goggles N3 and unknown devices get no service-mode command; the program says what it found and changes nothing. The one exception is the experimental flag `--experimental-bridge` for Goggles 2 and Integra (since 1.5.0; run by three people on two models on earlier code; no claim for other firmware). The N3 is not supported and the program opens nothing on it. Two DJI Goggles 3 on one PC need `--goggles <name>`.

## What users reported

- Many pilots use it on DJI Goggles 3 without problems.
- One report on an older version: after the window was closed, the goggles froze on the last picture, and later they did not power on until a charger was connected (cause unknown). With 1.2.0 and earlier, closing the window left the goggles frozen until power-off. Since 1.3.0 the goggles return to the DJI screen by themselves. After using an older version, switch the goggles off and on; if they do not power on, connect a charger.

## Heat, battery and comfort

- **Heat and battery.** The Goggles 3 firmware we tested reports neither its temperature nor its battery level, so the program cannot pause for heat or a low battery and does not promise to. It says so once when the picture starts. In long sessions give the goggles airflow, take breaks and stop if they feel hot.
- **Screens.** A picture that does not change for a long time can wear the panels; the program dims a static picture after 10 minutes (`--idle-minutes`).
- **Menus.** The goggles' own menu and anti-fog may be unavailable while the picture runs.
- **Buttons during a stream.** Leave the buttons on the goggles alone while the PC picture is on (unless you started the program with the experimental `--goggles-buttons`, see above). The DJI menu is hidden under the picture but still gets the presses, so a setting (for example the size of the on-screen display) can change without you seeing it. We read this from the code after one user report; it is not yet reproduced on our goggles: in the 1.3.1 live check, 5D presses sent from the PC opened no menu over the picture, and whether the hidden menu took them was not read. Back held for about 2 seconds stops the picture; the program puts it back by itself in about 35 seconds.
- **You.** Stop on discomfort, eye strain, dizziness or nausea. Do not fly a real aircraft with this tool: it shows your PC screen, not a drone feed.

## Hardware and software limits

- **Encoder.** NVIDIA, AMD and Intel hardware encoders are tried first; the processor (x264) is the fallback.
- **DJI Assistant 2** must be closed while the program runs; the program closes it when it finds it open.
- **Exact 1080p.** The goggles' panel has no scaler and its decoder is strict (one reference frame, one slice, Annex-B).
- **Updates elsewhere.** DJI firmware or driver updates, antivirus software and graphics driver changes can break a working setup. Open an issue with the goggles model, firmware, graphics card and the log.

## The installer and Windows SmartScreen

- The installer is not code-signed, so SmartScreen may show a notice. Choose **More info, Run anyway**.
- Check the SHA-256 shown on the download page: `certutil -hashfile <installer>.exe SHA256`.
- It is distributed only from the project's own site: <https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/>.

## Warranty and DJI

- Shramko Goggles Link is unofficial and not affiliated with DJI. DJI, DJI Goggles, DJI Goggles 3, DJI Goggles 2, DJI Goggles Integra and DJI Goggles N3 are trademarks of their owner.
- DJI's warranty excludes damage caused by unauthorized modification. Using this tool may affect your DJI warranty, DJI Care Refresh or your DJI account. Your statutory consumer rights against the seller are not changed by anything written here, but we cannot say how DJI or a seller will treat a modified device.
- Modifying a device you own for interoperability is lawful in many places, but rules differ. Check the law where you live.

## Terms of use

Using the program means accepting these terms. The program prints them in short at every start; the download page shows them next to the button.

Shramko Goggles Link is free software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public License, version 3 or (at your option) any later version ([LICENSE](../LICENSE)). It is provided as is and you use it at your own risk. Sections 15 and 16 of the license say:

> **15. Disclaimer of Warranty.** THERE IS NO WARRANTY FOR THE PROGRAM, TO THE EXTENT PERMITTED BY APPLICABLE LAW. EXCEPT WHEN OTHERWISE STATED IN WRITING THE COPYRIGHT HOLDERS AND/OR OTHER PARTIES PROVIDE THE PROGRAM "AS IS" WITHOUT WARRANTY OF ANY KIND, EITHER EXPRESSED OR IMPLIED, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE. THE ENTIRE RISK AS TO THE QUALITY AND PERFORMANCE OF THE PROGRAM IS WITH YOU. SHOULD THE PROGRAM PROVE DEFECTIVE, YOU ASSUME THE COST OF ALL NECESSARY SERVICING, REPAIR OR CORRECTION.
>
> **16. Limitation of Liability.** IN NO EVENT UNLESS REQUIRED BY APPLICABLE LAW OR AGREED TO IN WRITING WILL ANY COPYRIGHT HOLDER, OR ANY OTHER PARTY WHO MODIFIES AND/OR CONVEYS THE PROGRAM AS PERMITTED ABOVE, BE LIABLE TO YOU FOR DAMAGES, INCLUDING ANY GENERAL, SPECIAL, INCIDENTAL OR CONSEQUENTIAL DAMAGES ARISING OUT OF THE USE OR INABILITY TO USE THE PROGRAM (INCLUDING BUT NOT LIMITED TO LOSS OF DATA OR DATA BEING RENDERED INACCURATE OR LOSSES SUSTAINED BY YOU OR THIRD PARTIES OR A FAILURE OF THE PROGRAM TO OPERATE WITH ANY OTHER PROGRAMS), EVEN IF SUCH HOLDER OR OTHER PARTY HAS BEEN ADVISED OF THE POSSIBILITY OF SUCH DAMAGES.

Nothing here excludes liability that the law does not allow to be excluded.

## Contact

- Questions and problems: <https://github.com/AndriiShramko/shramko-goggles-link/issues> (attach the log named at the end of the run).
- Security reports: e-mail **zmei116@gmail.com** with "SECURITY" in the subject (see [SECURITY.md](../SECURITY.md)).
- Author: Andrii Shramko, <https://github.com/AndriiShramko>.
