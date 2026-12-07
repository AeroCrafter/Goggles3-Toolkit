<!-- SEO/GEO keywords: DJI Goggles 3 as a PC monitor, DJI Goggles 3 PC display over USB,
     fly an FPV simulator in DJI Goggles 3, mirror PC screen to DJI Goggles 3, head tracking,
     no HDMI input on DJI goggles, USB video to DJI goggles, NVENC H.264 1080p,
     use DJI goggles as a second monitor, DJI Goggles Integra PC screen (supported since 1.6.1), Goggles 2 (experimental),
     ShramkoGSFPV FPV drone simulator in goggles -->

# Shramko Goggles Link

> Shramko Goggles Link is an independent, unofficial open-source project. It is not made, endorsed, sponsored or supported by DJI (SZ DJI Technology Co., Ltd.) or any of its affiliates. DJI, DJI Goggles, DJI Goggles 3, DJI Goggles 2, DJI Goggles Integra and DJI Goggles N3 are trademarks of their owner; they are used here only to say which goggles this tool works with.

<img src="packaging/icon/shramko-goggles-link.png" alt="Shramko Goggles Link icon: goggles with a PC screen in the visor and a USB cable" width="96" align="right">

**Mirror your PC screen into DJI Goggles 3 over the USB cable — fly any FPV simulator in your goggles, with head tracking. Free and open source.** No HDMI input, no capture card: one launcher turns your monitor into a USB display for the goggles and streams it at 1080p, ~100 fps.

Translations of the user part: [Français](docs/i18n/README.fr.md) · [Nederlands](docs/i18n/README.nl.md) · [Türkçe](docs/i18n/README.tr.md) · [Italiano](docs/i18n/README.it.md) · [Español](docs/i18n/README.es.md).

**Works on DJI Goggles 3 today.** Pilots run it on firmware 01.00.1300, 1400 and 1600, and many pilots use it. Free and open source.

The program uses the goggles' own service mode and puts a small receiver on them. When you close it, the goggles return to the DJI screen by themselves. [How it works and what to know →](docs/warnings.md)

<sub>Using it means accepting the terms of use: free open-source software (AGPL-3.0), provided as is, used at your own risk. [Terms →](docs/warnings.md#terms-of-use)</sub>

**▶ Download the ready-to-run installer and see everything it does → https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/**

**▶ Watch it work — 35 s demo, DJI Goggles 3 plugged into a PC: https://youtu.be/kaMC9F0RkKg**

[![Shramko Goggles Link demo: the Windows desktop inside DJI Goggles 3 over USB](https://img.youtube.com/vi/kaMC9F0RkKg/maxresdefault.jpg)](https://youtu.be/kaMC9F0RkKg)

> **Status (v1.6.4; the notes are in [docs/releases/1.6.4.md](docs/releases/1.6.4.md); 1.6.3: [docs/releases/1.6.3.md](docs/releases/1.6.3.md); 1.6.2: [docs/releases/1.6.2.md](docs/releases/1.6.2.md)):** works live on **DJI Goggles 3** and on **DJI Goggles Integra**. The last full live check of a built installer on Goggles 3 is the 1.6.0 one (one unit, firmware 01.00.1400, 2026-12-05: from zero after a power cycle the window was ready in 3.8 s, Start to picture took 29 s, Stop 4.3 s; a series in one power cycle and two 5-minute sessions ended with the goggles back to their own state; details in [docs/releases/1.6.0.md](docs/releases/1.6.0.md) and [docs/STATUS.md](docs/STATUS.md)); a 1.6.1 candidate was run on the same Goggles 3 and passed the checks of the program window. Integra: the built installer showed a picture at 54-77 fps on our own Integra, so it is supported and no longer called experimental. **Goggles 2** stays **experimental**: the window starts it only from the Goggles screen after a risk box is ticked, and we have not checked it ourselves (see [below](#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161)). The PC monitor shows inside the goggles over USB, 1080p, 50 or 100 fps (99 sent per second in a 60 s run with 1.4.0; 40-50 received with a simulator in front); on Goggles 3 with head tracking, on Integra without. Requires **Windows 10/11 64-bit** and **no DJI software**; AMD and Intel graphics are not checked by us. The download is one file named with its version, `ShramkoGogglesLink-Setup-1.6.4.exe`.

> **🍎 macOS (unofficial port):** there is now a macOS version — mirror your Mac screen into DJI Goggles 3 using Apple's hardware encoder, at ~100 fps / 1080p with head tracking. Setup and usage are in **[mac/README.md](mac/README.md)**. Tested on Apple Silicon (M1 Pro), macOS 15+, Goggles 3 firmware 01.00.1600.

---

> **Community team:** macOS, Linux, Goggles 2 and N3 versions are being built by contributors (Integra is supported since 1.6.1; Mac, Linux, N3 and Goggles 2 become official after a check) — [meet the team](#build-it-with-us-the-team) and join.
>
> **🤝 Help build it with your AI agent — no programming needed.** Every open issue has a level: [$20 chat plan](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+20%24-chat%22) (research, tests on your goggles, translations), [coding agent ~$100](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+agent-100%22), [top-plan agent](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+agent-200%22), [pro](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+pro%22). Every contributor is credited. Start here: **[the guide](https://github.com/AndriiShramko/shramko-goggles-link/discussions/55)** and [CONTRIBUTING.md](CONTRIBUTING.md#start-here-contribute-with-your-ai-agent).

> **🆕 New sibling project — analog FPV on DJI Goggles 3.** Many pilots asked whether the goggles can also show plain **analog 5.8 GHz FPV**. There is now a parallel, **software-first** research project for exactly that: **[Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link)**. It reuses this project's goggles work and has the same contributor-friendly, safety-first setup (every pull request goes through an automated quarantine scan and a two-stage review before it reaches `main`). It is early research and honest about what is and isn't possible — [read the feasibility first](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/FEASIBILITY.md), then help push it forward.

## Reviews by other pilots

Independent videos and posts about Shramko Goggles Link, made by pilots on YouTube and Instagram:

| Review | Author | Language | Date | What it shows |
|---|---|---|---|---|
| [youtu.be/F5EI0GGxYas](https://youtu.be/F5EI0GGxYas) | FracTaL FPV | French | 2026-12-02 | The whole PC screen (simulators, desktop, videos) in DJI Goggles 3 over the USB cable |
| [youtu.be/_tWLOj29S60](https://youtu.be/_tWLOj29S60) | MichasWelt | German | 2026-12-01 | DJI Goggles 3 with simulators on the PC, flown through the program |
| [youtu.be/V4_hgj-oJ9I](https://youtu.be/V4_hgj-oJ9I) | FracTaL FPV | French | 2026-12-03 | Follow-up: getting DJI Assistant 2 to see the goggles again after a session (`--uninstall`, reinstall Assistant); tracked in [#103](https://github.com/AndriiShramko/shramko-goggles-link/issues/103) |
| [Instagram reel](https://www.instagram.com/reel/DgccTDNIjXO/) | misterg_fpv | English | 2026-12-02 | DJI Goggles 3 connected to the PC to fly FPV simulators in the goggles |
| [Instagram post](https://www.instagram.com/p/DgcuBMxjQj5/) | FracTaL FPV | French | 2026-12-02 | Post about the video review: the PC screen duplicated in the goggles over one USB cable, free and open source |
| [Instagram post](https://www.instagram.com/p/Dgalv1XR-OP/) | tmw.fpv | English | 2026-12-01 | Community macOS port based on the program: any FPV sim on a Mac through DJI Goggles 3 over USB, tested with VelociDrone, Uncrashed, TRYP FPV and The Zone (see [#58](https://github.com/AndriiShramko/shramko-goggles-link/issues/58)) |
| [Instagram post](https://www.instagram.com/p/DgaE7pOo8Kf/) | eynfpv | English | 2026-12-01 | Tutorial in 5 steps: TRYP FPV simulator in DJI Goggles 3 on a Windows PC |
| [Instagram post](https://www.instagram.com/p/DgY4LG6oNHu/) | eynfpv | English | 2026-12-01 | Flying the TRYP FPV simulator in DJI Goggles 3 with goggles and radio |
| [Instagram reel](https://www.instagram.com/reel/DgXqkUARrC-/) | tmw.fpv | English | 2026-11-30 | Community macOS port based on the program: Uncrashed, Velocidrone and The Zone in DJI Goggles 3 on a Mac (not the official version yet, see [#58](https://github.com/AndriiShramko/shramko-goggles-link/issues/58)) |
| [Instagram reel](https://www.instagram.com/reel/DgUxNGFoJsa/) | eynfpv | English | 2026-11-29 | Practising FPV in simulators through your own DJI Goggles 3 |

Made a video or a post about it? Open an issue or a discussion with the link and it goes here.

## Questions this answers

- **How do I use my DJI Goggles 3 as a PC monitor?** Plug the goggles into your PC with the USB cable and run Shramko Goggles Link. It makes the goggles a USB display and streams your Windows screen into them — no HDMI, no capture card.
- **Can I fly an FPV simulator in DJI Goggles 3?** Yes. Run your simulator (Liftoff, VelociDrone, our free [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV), or anything on screen) and it appears in the goggles, with the goggles' head tracking fed into the simulator.
- **DJI Goggles 3 PC display over USB with head tracking — is that possible?** Yes, that is exactly what this tool does today: 1080p, ~100 fps, 100 Hz head tracking forwarded to opentrack.
- **Do I need a capture card or an HDMI port on the goggles?** No. DJI Goggles 3 have no HDMI input; this streams hardware-encoded H.264 straight over the USB cable.
- **Can I get head tracking out of DJI Goggles 3 into a PC game or simulator?** Yes — the goggles' pose (yaw/pitch/roll, 100 Hz) is sent to opentrack (UDP 4242), so you can look around.
- **What do I need to run it?** Windows 10/11 64-bit and DJI Goggles 3 on a USB-C cable. Nothing else: no DJI Assistant 2, no particular graphics card. The program sets up the Windows USB driver by itself on the first run (one Windows confirmation).
- **Does it work with DJI Goggles Integra or Goggles 2?** Integra: yes, since 1.6.1 it is supported; we ran it on our own Integra (open *More > DJI Virtual Flight* on the goggles first; there is no head tracking on Integra). If the first Start shows nothing, press Stop and Start again; 1.6.1 should make that rarer, but this is not proven yet. Goggles 2: only as an experiment (the window starts it from the Goggles screen after a risk box), we have not checked it ourselves; see [below](#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161). N3 is not supported.
- **Why does my PC not see DJI Goggles 3 on USB at all?** Usually the goggles are asleep, switched off, or were switched on before the cable was plugged in — see [The window says "Waiting for the goggles"](#the-window-says-waiting-for-the-goggles) below.

## What it does

DJI goggles have no HDMI input, so you normally cannot show a computer monitor in them. Shramko Goggles Link makes the goggles a **USB display for your PC**: it captures the screen, encodes it to H.264 on your NVIDIA GPU (NVENC), sends it over the USB cable into the goggles, where a hardware decoder puts it on the lenses. The result is good enough to fly a simulator in: 1080p at 50 or 100 frames per second, with the goggles' head tracking sent back to the PC. The delay we measured, and what each number is, is in [docs/STATUS.md](docs/STATUS.md).

- **One launcher, no manual steps.** It detects the goggles model over USB and runs the right path for you.
- **DJI Goggles 3 (verified live):** a receiver runs in the goggles over USB-debug (ADB) root; a Windows sender (`eyepiece-pc`) streams NVENC H.264 and the Eyepiece protocol. The root and injected process last until the goggles are powered off; SELinux is set back to enforcing when the program stops (or it prints the recovery steps); files in `/vendor/natartos/` and `/data/local/tmp/` stay until `--uninstall`. It never writes to `/system`.
- **DJI Goggles Integra (supported since 1.6.1) and Goggles 2 (experimental):** through the goggles' built-in *DJI Virtual Flight* screen; no head tracking. Integra was run on real goggles with the built installer; Goggles 2 only by one contributor on earlier code.
- **Head tracking:** the goggles' orientation (100 Hz) is forwarded to opentrack (UDP 4242) so you can look around in a simulator.
- **Companion to our FPV simulator** — fly [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV) in your goggles.

## The program window (new in 1.6.0)

A double-click opens a window with our icon. Home shows only what you can use now. Screens: Home, Goggles (devices by their USB name; "Next start uses"), 360 (a Watch DeoVR 360 button), Report a problem (a preview before anything is sent), Simulator, Community, About.

- **Integra (supported) and Goggles 2 (experimental).** The window names them and tells you to open More > DJI Virtual Flight on the goggles. 1.6.0 starts both only from the Goggles screen after the risk box; since 1.6.1 an Integra starts with any Start button, and only Goggles 2 needs the risk box on the Goggles screen first. No service mode and no adb for them.
- **New-version notice.** One line on Home only when a newer version exists. The check is the same once-a-day request to GitHub as before; nothing about you or the goggles is sent.
- **Links to our own sites** carry campaign tags (`utm_source=shramko_goggles_link`, the screen, the button, the version) so the site's statistics show which button people used. Nothing else is sent, and nothing without your click.
- **Not checked:** other firmware than 01.00.1400, Goggles 2, other graphics cards than our NVIDIA, head turn in DeoVR in this check, the browser fallback page for PCs without WebView2. On the Goggles screen the Integra picture card shows no fps number (Home shows it).

## What 1.6.4 changes

Full list: [release notes](docs/releases/1.6.4.md). **Goggles 3, the picture on hybrid laptops (Intel + NVIDIA) and generally smoother.** While streaming a desktop, the PC screen now switches to 1920x1080 by default when it is larger than 1920x1080 or not 16:9 (an off-by-default option since 1.6.2; a saved "off" stays off; `--no-match-display`); a screen already at 1920x1080 gets the faster no-resize capture on NVIDIA by default. 360 sessions (DeoVR, YouTube, the simulator's head look) now also switch such a screen to 1920x1080 at its best refresh rate (never below the smaller of the current rate and 100 Hz; 1.6.3 switched only screens larger than 2560x1440 or below 60 Hz); `--web360-display=keep` keeps the mode. 100 pictures per second hold in 360 sessions: the automatic tuning no longer judges the first 15 s after the start, the browser start or a full-screen change (it used to step 100 -> 50 during the browser start, which dropped every 6th frame of a 60 fps film), lowers the bitrate before the frame rate in 360, and needs 12 s of low rate instead of 6; heat (GPU 87 C) still lowers the frame rate at once. The program's own browser (360 and simulator) starts on the high-performance graphics card (`--force_high_performance_gpu`), the log names the card the page draws on, and if the 360 page still draws fewer than about 45 pictures per second (or a screen below 50 Hz limits it) the window shows one line with the cause and the fix. The browser keeps its own profile across sessions and updates, separate from your Chrome, which is why a chrome://flags setting "jumped back" for some people; the 360 tab says "sign in here once, it remembers you". **Steady 60 on 60 Hz screens:** on a desktop whose screen runs at 60 Hz (or 50 Hz), below the stream's 100, the program captures at the screen's rate instead of swinging between 100 and 50; 1.6.4 switches the monitor to 1920x1080 at 60 Hz for Goggles 3 by default, so this is the common case; a 30 Hz desktop keeps 100 as in 1.6.3. The Quality screen shows the buffer the encoder really gets after the goggles' 1 MiB cut. For testers, console only, defaults unchanged: `--keyframe-interval=SECONDS`, `--vbv-ms=MS` (not a fix). The encoder buffer is now a quarter of a second's worth of the bitrate on NVIDIA, Intel QSV and x264 (it was 2 pictures), always under the goggles' 1 MiB keyframe rule; AMD (AMF) and Mac keep the 1.6.3 buffer (not measured). By camera on the owner's hybrid laptop: on Intel QSV the same delay with the squeezed keyframe "pulse" 3 times per second instead of 16, and a lower delay on NVIDIA NVENC. On DJI Goggles Integra the window says "Stopping..." and "Stopped." without claiming the goggles' state, the Virtual Flight hint shows once, and the Simulator tab keeps its Integra hint after Stop.

**Orientation:** R and Shift+R now re-centre turn and tilt (simulator and 360 player); roll stays from level. Worn on Goggles 3 with a 1.6.4 candidate (Andrii): level and up, down, left and right follow the head; R centres turn and tilt, and no fixed tilt correction is needed (the tilt offset seen with 1.6.3 was within the spread of the readings). Looking straight down can still turn the view by about 180 degrees, as in 1.6.3: Andrii saw it on a 1.6.4 candidate, and the fix we tried was worse than 1.6.3 on his recorded head data, so it is not in 1.6.4; a new one is being made for a later version.

**Clearer start errors:** "adb not found" says why the adb.exe that came with the program did not start (antivirus quarantine, missing file, exit code) and what to do; the Windows receiver check requires the bridge to LISTEN, so a leftover connection of an earlier session no longer counts as a running receiver (macOS and Linux launchers too; not run on a Mac or Linux with goggles). **From contributors:** macOS/Linux parts (#191: @K5ST3N, @kot-ezhva, @JF-Belanger, @IIIEBA), goggles-mods build docs (@TN000, #186), demuxer split tests (@jseiden12, #187), the N3 report (@plisek98, #190). The Mac package is not on the site until a "works on my goggles" report exists for that exact file. Short window checks of 1.6.4 candidates: on Goggles 3 on Andrii's hybrid laptop (Start, Stop, Start again, DeoVR 360 with R, Simulator with R, window close; the goggles went back to their own state after every Stop) and on DJI Goggles Integra on a desktop (Start, Stop, Start, 360 refusal, window close). Also on a desktop with the monitor on an NVIDIA RTX 4090 (Goggles 3: Start, Stop, Start again, Liftoff 5 minutes, DeoVR 360 with R, window close; the goggles went back to their own state after every Stop).

**Known open problems:** on the hybrid laptop DeoVR at 3840p drops pictures of the film (the graphics card's video decoder gets hot; numbers in the release notes); DeoVR opened from the window waits for Play; "Fly now in your browser" on the Simulator tab opens your own browser, without head tracking (use the window's Simulator start for head look); the "Sharpest" quality preset on a hybrid laptop (screen on Intel, NVENC) swings between 100 and 50 pictures per second; looking straight down can still turn the view by about 180 degrees, as in 1.6.3; the native Windows sender (#160) is not in 1.6.4. The camera measurement of the delay is in the release notes.

**Not verified for 1.6.4:** other firmware than 01.00.1400, Goggles 2, AMD, PCs with Intel graphics only, Mac and Linux with goggles, the slow-draw line on a real slow PC, Integra changes of 1.6.1 on a real Integra (Discussion #113). **Coming next (no date):** TN000's native sender (#160) after its live run; restarting the encoder at once when a picture arrives late.

## What 1.6.3 changes

Full list: [release notes](docs/releases/1.6.3.md). **New, Goggles 3: head look in the simulator.** While a Goggles 3 picture runs, the Simulator tab opens ShramkoGSFPV in the program's head-tracking browser window (the one the 360 tab uses) and sends the goggles' head pose to the page, so the simulator turns the FPV view with your head. In the simulator: Settings -> Camera -> "Goggles gyro (look around with your head)", on by default. Keys on the simulator page: R = back to the start and centre the view, Shift+R = centre only; every other key is the simulator's own. Without a running Goggles 3 picture (or without Chrome or Edge) the tab opens the simulator in your default browser as before, with one line saying head look needs a running Goggles 3 picture. Integra and Goggles 2 have no head pose over USB in their mode, so no head look there. Live, on our Goggles 3 (2026-12-06, live simulator): the pose reached the page about 100 times a second, R, Shift+R, P, B and F did what is written above, a scene change kept the view centre, the gyro switch worked, DeoVR head tracking in the same window was unchanged, the goggles were in their own state after every stop. <!-- G8: worn head turns -->

**Fixed (Goggles 2 / Integra path):** on a PC without an NVIDIA or AMD video card (for example only Intel Arc) the program says so in one line naming the cards it found, instead of "Capture ended" with no picture. That path still needs NVIDIA or AMD; Goggles 3 also works with Intel.

**Not verified for 1.6.3:** the view following real head turns while the goggles are worn, other firmware than 01.00.1400, Goggles 2, AMD and Intel graphics, the new message on a real Intel-only PC, Integra changes of 1.6.1 on a real Integra (Discussion #113). **Coming next (no date):** a picture-quality fix for hybrid laptops (Intel + NVIDIA) after a measurement on such a laptop; TN000's native sender (#160) after its live run.

## What 1.6.2 changes

- **Goggles 3 receiver fix (TN000, PR #174):** a double free in the receiver's video handler could stop the picture when the receiver cannot open its frame buffer. The program replaces the receiver on the goggles at the next Start. We could not reproduce the fault on goggles.
- **New, off by default: "Switch to 1920x1080 while streaming"** on the Quality screen (Goggles 3, shown when the PC screen is larger than 1920x1080 or not 16:9; `--match-display`). The screen goes black for a moment at Start and Stop and windows and icons on that monitor may move; the monitor's own mode comes back at Stop, at window close and at the next start after an abrupt end. On our PC (RTX 4090, a 3840x2160 monitor at 30 Hz, a live run on Goggles 3) the program used 12% of one CPU core with the option on against 151% with it off, and sent 50-57 pictures per second against 30-37; part of that comes from the 60 Hz mode the monitor gets at 1920x1080. No delay was measured for this option. Not for Integra or Goggles 2 in this version.
- **Turkish** in the window's language picker (kutsaltotem, PR #180); the six newest strings show in English.
- Integra is unchanged from 1.6.1 and has still not been run on a real Integra with these changes.
Live check of the installer of this version on our Goggles 3, 2026-12-05: from goggles that had been switched off and on, the first Start turned on service mode, put the new receiver on the goggles (its SHA-256 read on the goggles is the new one) and showed the picture in 33 s; a 5.5-minute stream with Liftoff: Micro Drones in a level; Stop and closing the window left the goggles in their own state (SELinux enforcing, /vendor read-only, none of our processes); the 1920x1080 option switched a 3840x2160 monitor to 1920x1080 at 60 Hz and back at Stop and at window close.

## What 1.6.1 changes

- **A Start/Stop bar on every screen**, a "Report a problem" button that opens the report with the screen you were on and the last error, and a "Build it with us" button. The report note names the screen it was opened from.
- **The window speaks English, Russian, Ukrainian and Polish**, with a language picker.
- **DJI Goggles Integra:** the encoder is warmed with the session's settings before the goggles are touched, which should make a first Start without a picture rarer (not proven yet: if the first Start shows nothing, press Stop and Start again). If the encoder fails, the Integra bridge falls back from 100 fps to 60 fps and then to 16 Mbit/s with one retry (older graphics cards such as a GTX 970). Integra is supported now.
- **Quality screen:** it says what each choice sets on this PC and what changes between choices, shows the current settings while streaming, the choices drive the Integra bridge too, the chosen choice is saved, and a line appears when the PC screen is larger than 1920x1080 or not 16:9. Advanced users get manual settings (safe ranges only, a warning, Back to defaults, and a "Manual settings on" mark). We have not measured a delay for any choice, so none is printed.
- **Not verified:** other firmware than 01.00.1400, Goggles 2, AMD and Intel graphics, whether the Integra first-start fix holds; 1.6.1 was checked live on Goggles 3 only, so its Integra changes are not yet run on a real Integra (reports welcome in Discussion #113).

- **Sender fixes from TN000 (PR #159):** the graphics card temperature is read outside the send loop, Intel QSV `low_power` on the copy paths, three follow-up fixes.

## Simulator and Community in the window (new in 1.6.0)

The Simulator screen is my free browser FPV simulator [ShramkoGSFPV](https://gsfpv.flyreelstudio.eu): fly your own scans made with a phone or a 360 camera (put the scan link in the simulator), build obstacles, fly by sound with eyes closed. No install. The button opens it in your browser, so it shows in the goggles while the picture runs.

The Community screen shows the author, the "Honor board of the week" (people with a contribution in the last 7 days of the list's date, no ranks), and everyone alphabetically with badges by kind of help. It says how to join without programming, and has a note: "Did I forget someone? I'm sorry in advance, please tell me." The list updates weekly from the project's update branch; offline the window uses the version's own list.

## 360 video from a website (new in 1.5.0)

`--web360` opens a 360 video site in a browser that the program starts itself, on the monitor that is streamed into the goggles. Turning your head turns the view of the site's own player.

- **Start:** `--web360` (DeoVR), `--web360=youtube`, or `--web360=<address>`. It needs Chrome or Edge on the PC; the program uses its own browser profile, not yours. Without a browser the start is refused and nothing is started.
- **You press play.** Advertisements and cookie questions are the site's: the program waits through an advertisement and says when head tracking is on again. DeoVR turns with the head only in full screen (press B in the browser).
- **Options:** `--web360-fov <deg>` (field of view, 20 to 120, default 70), `--web360-hook=off` (DeoVR: use the site's own gyroscope setting instead), `--web360-display=keep` (never change the monitor mode), `--web360-predict-ms=0` (send the raw head pose, no prediction). They work only together with `--web360`.
- **The monitor mode changes for the session.** With the default setting the program switches the streamed monitor to 1920x1080 at the highest refresh rate of at least 60 Hz that it offers, but only when the monitor runs below 60 Hz, is larger than 1920x1080 or is not 16:9, and puts the mode back at the end. `--web360-display=keep` never changes it.
- **Keys in the browser window:** Z narrower, X wider, G 1:1, R centre, B full screen, P raw pose or ahead. Closing the window ends the mode; the goggles go on showing the screen.
- **Delay.** The delay from a head turn to the picture is an estimate: it has not been measured with a camera and it is noticeable. The pieces we measured on our PC, and the piece we could not measure, are in [docs/STATUS.md](docs/STATUS.md) and the [release notes](docs/releases/1.5.0.md). Head prediction is on by default; the key P in the browser switches it. If you easily get motion sick, better not to try this mode yet.
- **If the site's player fails** (YouTube showed "Something went wrong" in one of our runs), the program says so in one line; press F5 in the browser window and head tracking comes back by itself when the video plays. The program never clicks or reloads anything on the site. This reload has not yet been run on the goggles.
- **Marks on DeoVR addresses.** An address on `deovr.com` that the program opens carries `utm_source=shramko_goggles_link&utm_medium=app&utm_campaign=web360`, unless the address has `utm_` marks of its own. DeoVR can see that the visit came from this program; nothing about you or your PC is in it. Addresses on YouTube are not changed.
- **What is confirmed:** on our own Goggles 3, **DeoVR** is confirmed: in three runs the session set 1920x1080 at 60 Hz and put the monitor's mode back, head tracking came on, and the head pose arrived at 100 per second; in a further run, closing the program's window ended the session cleanly. **YouTube is experimental.** Nobody wore the goggles in these runs: the picture in the eyepiece and the view turning with your head are not yet confirmed; they were not checked with a camera in the live series of the release. On 2026-12-04 the built installer of 1.5.0 was run on one Goggles 3: it streamed the desktop, ran the real Liftoff: Micro Drones simulator while streaming, and started from a power-off cold start, installing the receiver from nothing; the goggles read stock after each run. What is not listed in docs/STATUS.md is not yet confirmed on the goggles.

## Report a problem from the program (new in 1.5.0)

After an error, after a run with trouble, when you press R, and at the next start after a run that did not end cleanly, the program offers to show what a report would contain. Nothing is sent until you press S on a preview you have seen: the preview is a text file, and S sends exactly that file. Keys 1 to 5 tick or untick a group: the run log and picture timeline (1), the PC: Windows, graphics, monitors, USB (2), the goggles: model, firmware, state at the end (3), the program that was in front when the picture stopped (4), a note or an e-mail that you write (5). Groups 1 to 3 are ticked in advance because they are technical and masked; 4 and 5 are never ticked in advance. User name, computer name, home folder, web addresses, e-mail addresses, Wi-Fi names and serial numbers are masked before the preview is written. This has not yet been sent from the installed program to the live site.

<a id="experimental-goggles-2-and-integra-new-in-150"></a>

## Goggles Integra and Goggles 2 (new in 1.5.0, Integra supported since 1.6.1)

`--experimental-bridge` (or, in the window, Start for an Integra and the Goggles screen with its risk box for a Goggles 2) sends the PC screen to **DJI Goggles Integra or Goggles 2** in their own *More > DJI Virtual Flight* screen. The code is from pull request #73 by itamarbeer and uses the engine goggles-bridge (GPL-3.0, carried unmodified; pinned to one commit and checked against file hashes before it is loaded).

- **It needs:** Windows, DJI's own USB driver (it comes with DJI Assistant 2, Consumer Drones Series; the program does not change any driver), DJI Assistant 2 closed during the run (the program does not close it; if another program holds the goggles' USB link it says so and stops), and only one DJI device on USB.
- **It does not do:** head tracking; the 360 modes (`--play360`, `--web360`) are refused together with this flag. Options: `--fps=60|100`, `--bridge-bitrate-mbps=<n>`, `--bridge-seconds=<s>`; `--bridge-probe` sends only an identity request and prints the reply.
- **Who ran it:** itamarbeer on a Goggles 2 (firmware 01.13.00.00) and Canaill51 on an Integra (firmware 01.09.00.00), on earlier code. We ran the built 1.6.0 installer on our own Integra (picture 54-77 fps), which is why Integra is supported. Goggles 2 stays experimental: the released code and installer have not been run on it. No claim for other firmware.

`--experimental-n3-report` is for **DJI Goggles N3**, which is **not supported**: the program opens nothing on an N3. If you have already opened adb on your own N3, this mode asks for your consent, then only reads, and tells which steps of the Goggles 3 install would be possible. It writes nothing to the goggles. It has not been run on a real N3.

## New checks while it runs (1.5.0)

- If the goggles stop showing the picture while the PC keeps sending it, the program stops the stream, says so, and tries once to bring the picture back. Not yet confirmed on the goggles.
- If the goggles refuse the first file the program copies to them (the `Permission denied` of issues #71, #79, #85, #87 and #122), the program stops there, installs nothing, reads a fixed set of read-only facts into the log and names the report file to send us. It does not fix the refusal. Not yet confirmed on the goggles.

## Requirements

| Requirement | Needed | Notes |
|---|---|---|
| Windows 10/11, 64-bit | Yes | |
| Graphics card | Any | tried in order: NVIDIA (`h264_nvenc`), AMD (`h264_amf`), Intel (`h264_qsv`), then the processor (`libx264`, 60 fps). Tested live: NVIDIA and processor-only; AMD and Intel not yet tried on real hardware |
| DJI Assistant 2 | No | works with its old driver (`libusb0_dji`), its new one (`libusb0_device`, Assistant from Aug 2023 on) and without it: then Windows' own WinUSB driver is bound to the goggles on the first run. An open DJI Assistant 2 is closed automatically, because it keeps the goggles to itself |
| **DJI Goggles 3** | **Verified** | the only goggles tested working live today |
| DJI Goggles Integra | **Supported** (1.6.1) | run on our own Integra with the built installer; no head tracking; open *More > DJI Virtual Flight* on the goggles first |
| DJI Goggles 2 | Experimental | starts only from the Goggles screen after a risk box (or `--experimental-bridge`); not checked by us on the released code; firmware 01.13.00.00 was seen, no claim for others |
| Android NDK r26+ | Build only | only if you build the on-goggles receiver from source (see Quick start) |

## Quick start

The easiest way is the **one-click installer** from the [download page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/) — no build tools needed. It is not published as a GitHub release; it lives on the site.

**How to start:** download the installer, install, double-click the program. A window opens (no console) and guides you: plug the goggles in, press Start. While it connects it shows the step and the seconds; Stop ends with "Stopped. The goggles are back to their own state." If you want the console, run it with `--cli` or with any option.

To build and run from source instead:

```bash
# 1. Clone
git clone https://github.com/AndriiShramko/shramko-goggles-link
cd shramko-goggles-link

# 2. Build the on-goggles receiver from source (needs Android NDK r26+)
#    (first fetch pinned upstream sources: scripts/fetch_upstreams.ps1)
bash goggles-mods/build.sh

# 3. Plug your DJI Goggles 3 in over USB and run the launcher
python shramko_goggles_link.py
```

The launcher detects the goggles, enables the USB-debug path, installs the receiver and starts streaming. Full agent/developer walkthrough: [AGENT_SETUP.md](AGENT_SETUP.md). You can check the Windows sender on its own, without goggles, with `python eyepiece-pc/selftest.py`.

**Goggles buttons** (1.3.1, experimental, off by default): by default the receiver leaves the goggles' buttons alone, as in 1.3.0, so leave them untouched during the picture (DJI's hidden menu still gets the presses) and stop with the window on the PC. Started with `--goggles-buttons`, the receiver takes the goggles' buttons during the picture (the 5D does nothing) and Back on the goggles ends the picture; the goggles' own screen comes back in about 15 seconds; start the program again to show the screen. This was checked from the PC with simulated presses; a finger on the buttons and the power button during the picture are not yet tried. If you try it, please tell us how it went in the [issues](https://github.com/AndriiShramko/shramko-goggles-link/issues). Run one window per PC. If you used 1.2.0 or 1.3.0, presses during the picture could have changed DJI settings; see [docs/FAQ.md](docs/FAQ.md). 

**Reset:** power-cycle the goggles to end the root session; close the program, then run `python shramko_goggles_link.py --uninstall` to remove the files the program put on the goggles. Details and the recovery order: [docs/warnings.md](docs/warnings.md#what-stays-and-how-to-remove-it) and [SECURITY.md](SECURITY.md).

## The window says "Waiting for the goggles"

Then Windows does not see the goggles on USB at all, and no program can change that from the PC side. After 12 seconds the window says what it sees (a DJI device that is not goggles, a device Windows could not identify, whether these goggles worked on this PC before) and what to do. The causes we found on real DJI Goggles 3, most frequent first:

| What happened | What the PC sees | What to do |
|---|---|---|
| The goggles are asleep or off. Left alone they fall asleep, and after 10 minutes asleep they switch off | nothing | put them on; if the screen stays dark, switch them on: press the power button once, then press again and hold 2 seconds |
| The goggles were switched on **before** the cable was plugged in. Their USB-C port then stays in the mode meant for a phone | nothing, although the goggles are on and the cable is good | switch the goggles off and on again with the cable connected |
| The goggles are switched off but charging from the PC | the goggles are listed, but they answer nothing | switch them on; the window continues by itself |
| A charge-only cable, a hub, a loose plug | nothing, or "Unknown USB Device" | the USB-C cable from the goggles' box, a port on the PC itself |

You do not have to start things in any order: the window waits, and goes on by itself when the goggles appear. It also brings the picture back by itself after the cable was pulled or the goggles were restarted. You can read these messages without any hardware: `python scripts/simulate_waiting.py`.

## Fly our free FPV simulator in your goggles

Shramko Goggles Link is the companion to **ShramkoGSFPV**, our free, open-source FPV drone simulator that flies inside real Gaussian-splat scans of real places. Put it on your DJI Goggles 3 with head tracking and fly it like real FPV goggles.

- Simulator on GitHub: <https://github.com/AndriiShramko/ShramkoGSFPV>
- Try the simulator: <https://gsfpv.flyreelstudio.eu>

**Related open projects (the Shramko FPV family):**

- **[Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link)** — a sibling project researching how to view **analog 5.8 GHz FPV** video on DJI Goggles 3, software-first, with an honest map of what is and isn't possible. It reuses this project's goggles work; contributors welcome, no programming required.
- **[ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV)** — the free, open-source browser FPV simulator you fly in your goggles.

## For developers and AI agents

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — the two paths, the goggles protocol, the diagram.
- [docs/STATUS.md](docs/STATUS.md) — what works, what does not, the next step.
- [docs/warnings.md](docs/warnings.md) — how it works and safety: what the program does on the goggles, what stays and how to remove it, verified firmware, warranty, the terms of use.
- [THIRD_PARTY.md](THIRD_PARTY.md) — the open-source projects this builds on and their licenses.
- [AGENTS.md](AGENTS.md), [AGENT_SETUP.md](AGENT_SETUP.md), [llms.txt](llms.txt) — map and setup for AI coding agents.
- [SECURITY.md](SECURITY.md) — responsible disclosure and what the program changes and the recovery order.
- [`scripts/fetch_upstreams.ps1`](scripts/fetch_upstreams.ps1) — fetch dependency sources at pinned commits.

## Build it with us: the team

In the first days after release, these people from the FPV community took this project further: macOS, Linux, Goggles 2 / Integra and N3. Thank you all, you are part of the team. Code by deanpayne-rgb, JF-Belanger and jonkers71, the protocol tests by Mazen-alshryfy and the N3 research by Zethrus are on main; the device guards of Zethrus and the work of IIIEBA and Timon-sys is in the 1.3.0 safety release; jonkers71's test fix and igoromelchuk997's report in #76 are in the 1.4.0 release; mj-hwp's macOS ScreenCaptureKit sender base (PR #64) is on main; TN000's fix of the Pause picture text (#158), devilcg's Goggles 2 notes and bridge fixes (#143, #144, #147, #148) are in the 1.6.1 line, which also builds on Canaill51's Integra test; TN000's sender fixes (#159) and receiver double-free fix (#174) are in 1.6.1 and 1.6.2; the macOS/Linux parts of K5ST3N, kot-ezhva, JF-Belanger and IIIEBA (#191), jseiden12's demuxer tests and plisek98's N3 report are in 1.6.4; crosisca's two Mac/Linux fixes (#197, #198) are on main; the rest is in progress. Exactly who did what: [CONTRIBUTORS.md](CONTRIBUTORS.md). What you can take next: [the roadmap](https://github.com/AndriiShramko/shramko-goggles-link/discussions/18).

<table><tr><td align="center"><a href="https://github.com/deanpayne-rgb"><img src="https://github.com/deanpayne-rgb.png?size=100" width="64" height="64" alt="deanpayne-rgb"><br><sub><b>deanpayne-rgb</b></sub></a><br><sub>macOS version, live on fw 1600</sub></td><td align="center"><a href="https://github.com/jonkers71"><img src="https://github.com/jonkers71.png?size=100" width="64" height="64" alt="jonkers71"><br><sub><b>jonkers71</b></sub></a><br><sub>macOS stream validator</sub></td><td align="center"><a href="https://github.com/Zeyphers"><img src="https://github.com/Zeyphers.png?size=100" width="64" height="64" alt="Zeyphers"><br><sub><b>Zeyphers</b></sub></a><br><sub>macOS, fixed-in-space screen</sub></td><td align="center"><a href="https://github.com/JF-Belanger"><img src="https://github.com/JF-Belanger.png?size=100" width="64" height="64" alt="JF-Belanger"><br><sub><b>JF-Belanger</b></sub></a><br><sub>macOS native helper, fw 1300</sub></td><td align="center"><a href="https://github.com/IIIEBA"><img src="https://github.com/IIIEBA.png?size=100" width="64" height="64" alt="IIIEBA"><br><sub><b>IIIEBA</b></sub></a><br><sub>receiver checksums (1.3.0)</sub></td><td align="center"><a href="https://github.com/devilcg"><img src="https://github.com/devilcg.png?size=100" width="64" height="64" alt="devilcg"><br><sub><b>devilcg</b></sub></a><br><sub>Goggles 2 / Integra</sub></td></tr><tr><td align="center"><a href="https://github.com/wolfik958"><img src="https://github.com/wolfik958.png?size=100" width="64" height="64" alt="wolfik958"><br><sub><b>wolfik958</b></sub></a><br><sub>Linux, fw 1300 tests</sub></td><td align="center"><a href="https://github.com/Rockthecasbahh"><img src="https://github.com/Rockthecasbahh.png?size=100" width="64" height="64" alt="Rockthecasbahh"><br><sub><b>Rockthecasbahh</b></sub></a><br><sub>Linux (Rust, in progress)</sub></td><td align="center"><a href="https://github.com/fricsamuel"><img src="https://github.com/fricsamuel.png?size=100" width="64" height="64" alt="fricsamuel"><br><sub><b>fricsamuel</b></sub></a><br><sub>Linux</sub></td><td align="center"><a href="https://github.com/Zethrus"><img src="https://github.com/Zethrus.png?size=100" width="64" height="64" alt="Zethrus"><br><sub><b>Zethrus</b></sub></a><br><sub>N3 research pack, device guards (1.3.0)</sub></td><td align="center"><a href="https://github.com/Timon-sys"><img src="https://github.com/Timon-sys.png?size=100" width="64" height="64" alt="Timon-sys"><br><sub><b>Timon-sys</b></sub></a><br><sub>WinUSB fix (1.3.0), N3 tests</sub></td></tr><tr><td align="center"><a href="https://github.com/kot-ezhva"><img src="https://github.com/kot-ezhva.png?size=100" width="64" height="64" alt="kot-ezhva"><br><sub><b>kot-ezhva</b></sub></a><br><sub>macOS helper (PR #13)</sub></td><td align="center"><a href="https://github.com/MrPepon"><img src="https://github.com/MrPepon.png?size=100" width="64" height="64" alt="MrPepon"><br><sub><b>MrPepon</b></sub></a><br><sub>N3 logs</sub></td><td align="center"><a href="https://github.com/zoladkow"><img src="https://github.com/zoladkow.png?size=100" width="64" height="64" alt="zoladkow"><br><sub><b>zoladkow</b></sub></a><br><sub>N3 log, fw 1100</sub></td><td align="center"><a href="https://github.com/Mazen-alshryfy"><img src="https://github.com/Mazen-alshryfy.png?size=100" width="64" height="64" alt="Mazen-alshryfy"><br><sub><b>Mazen-alshryfy</b></sub></a><br><sub>protocol unit tests</sub></td><td align="center"><a href="https://github.com/TN000"><img src="https://github.com/TN000.png?size=100" width="64" height="64" alt="TN000"><br><sub><b>TN000</b></sub></a><br><sub>Goggles 3 receiver fix, sender fixes</sub></td><td align="center"><a href="https://github.com/crosisca"><img src="https://github.com/crosisca.png?size=100" width="64" height="64" alt="crosisca"><br><sub><b>crosisca</b></sub></a><br><sub>faster Mac/Linux start, Mac capture fix</sub></td></tr></table>

Join them, programmer or not: an AI coding agent with a top model is enough to make a real change. How to send work and who is on which lane: [CONTRIBUTING.md](CONTRIBUTING.md). Talk to the team: [Discussions](https://github.com/AndriiShramko/shramko-goggles-link/discussions/10). Everyone is credited in [CONTRIBUTORS.md](CONTRIBUTORS.md) and in the program.

## Author & working together

<img src="docs/assets/andrii-shramko.webp" alt="Andrii Shramko" width="120" height="120" align="left">

**Andrii Shramko** — I build the free [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV) FPV simulator and scan whole cities and buildings as 3D/4D Gaussian splats with drones and 360° cameras. I made this because there was no way to put a PC screen — and so my simulator — inside DJI Goggles 3, so I wrote one.

**Open to interesting people and ready to help teams build ambitious projects** — FPV, goggles and hardware integrations, splat pipelines, VR. I am open to custom development, partnerships and funding, and happy to build similar solutions for other goggles and gear. Get in touch:

- 📅 Book a call: <https://calendar.app.google/Ff729HqGk4RpzPNDA>
- 💼 LinkedIn: <https://www.linkedin.com/in/andrii-shramko/>
- ✉️ Email: zmei116@gmail.com
- 🐙 GitHub: <https://github.com/AndriiShramko>

<br clear="left">

## License

**AGPL-3.0-or-later.** This tool uses and modifies open-source projects under GPL-3.0 and AGPL-3.0 (see [THIRD_PARTY.md](THIRD_PARTY.md) and [NOTICE](NOTICE)), so it stays open under a compatible copyleft license. ffmpeg (used to capture and NVENC-encode the screen) is invoked as a **separate program** — mere aggregation under the GPL, not linked into this code. This is a standalone repository; it is not linked into the simulator's code and does not change the simulator's license. If you use it, please cite it — see [CITATION.cff](CITATION.cff).

Shramko Goggles Link is an independent, unofficial open-source project. It is not made, endorsed, sponsored or supported by DJI (SZ DJI Technology Co., Ltd.) or any of its affiliates. DJI, DJI Goggles, DJI Goggles 3, DJI Goggles 2, DJI Goggles Integra and DJI Goggles N3 are trademarks of their owner; they are used here only to say which goggles this tool works with.

This program is free software under the GNU AGPL-3.0-or-later and comes WITH NO WARRANTY, to the extent permitted by applicable law (sections 15 and 16 of the [LICENSE](LICENSE)). It is provided as is and used at your own risk; the full terms and everything the program does are in [docs/warnings.md](docs/warnings.md). Nothing here excludes liability that the law does not allow to be excluded.
