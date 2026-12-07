# Lane u161-perf (train 1.6.1): smooth video playback in the goggles on laptops

Owner 05.12 ~12:50 (translated): "When a video plays in DeoVR, the computer shows a very bad, jerky picture: not
enough performance to show it in the goggles, although it is an RTX 3070 laptop. Only when I pause the video it plays
more or less. People made performance improvements and said it works much better for them: check the branches. Think
how to make it not stutter."
His PC: laptop, Windows 11 26200, Intel UHD + NVIDIA RTX 3070 Laptop (hybrid: the panel is usually driven by the Intel
GPU, encoding on NVIDIA), goggles = DJI Integra (bridge path: 100 fps, 32 Mbps, NVENC p1 per
`C:/dev/ggl-wt/review-27/f1/stage-a.md`). Related: problem registry P-16 (autotune 100→50 fps on an RTX 5070 laptop,
180 Hz panel), P-19 (NVENC fails with a virtual display), issue #29 (NVIDIA + Intel laptops, ddagrab + NVENC).

## Stage A (opus): measure, then choose — no goggles
1. Map both senders (Goggles 3 `orchestrator/eyepiece_pc.py`; Integra bridge) from capture to USB: capture API
   (ddagrab / gdigrab / WGC), which adapter captures, hwdownload/upload or cross-adapter copies, scaling, encoder,
   threads, queues, what happens when capture or encode falls behind (drops, restarts, autotune steps).
2. Offline benchmark on this PC (RTX 4090, single GPU — say what that cannot show): a browser playing a 4K/60 video
   full screen (local file in Chrome/Edge; DeoVR's player page if reachable without login) while the exact sender
   command lines run to a null sink: delivered capture fps, encode time per frame, dropped frames, GPU/CPU load, for
   1.6.0 main vs TN000's #159 (`pr-159` in `C:/dev/ggl-intake`; its code was read by an analyst and an adversary,
   running it locally against a null sink is allowed) and, if it builds with what is installed, #160 `--capture
   native` (read `C:/dev/ggl-wt/review-27/intake/tn000-160-161-triage.md` first; do not install toolchains).
3. Other people's performance work: search open/closed PRs and forks for capture/encode speedups on Windows
   (`gh pr list --state all --search "latency OR performance OR fps OR capture"`, forks with commits after 12-01:
   `gh api repos/AndriiShramko/shramko-goggles-link/forks`), list what each claims and with what numbers.
4. Hybrid laptop: what the code does when the display is on the Intel GPU (which adapter ddagrab uses, whether the
   frame crosses adapters every frame), and the cheapest fix (e.g. capture on the display's adapter and encode there
   with QSV, or force the app/browser to the NVIDIA GPU, or WGC capture with a shared texture), with evidence.
5. Write `C:/dev/ggl-wt/review-27/perf/stage-a.md` (≤150 lines): bottleneck with numbers, ranked fixes (gain,
   risk, which lane/PR carries it), what needs a hybrid laptop to confirm (the owner's laptop session).

## Status
- [x] A measure + choose (`C:/dev/ggl-wt/review-27/perf/stage-a.md`; evidence `U:/Temp/goggles-video/perf/`)  - [ ] B code  - [ ] review + adversary  - [ ] live (Goggles 3 here; owner's laptop)
- Stage A result: the Integra bridge's `-f lavfi -i ddagrab` + hwdownload + CPU scale (B0) loses the most video frames
  under a playing video (17 vs 2 in ~13 s, 4 gaps >50 ms vs 0, 2.18 vs 1.72 cores). B stage, in order:
  (1) a one-graph `-filter_complex` ddagrab for the bridge, through u161-f1's command wrapper;
  (2) gfxcapture on the RTX device (0.10 cores, no repeats) behind a test switch, with a ddagrab fallback;
  then the hybrid laptop session (stage-a §5).
  #159/#160 are Goggles 3 only. #160 is not built here (no cl.exe).

## Cost notes
- Stage A (opus, ~31 replies): most turns went to the bench (Edge --kiosk opened behind the foreground window, a wasted
  run; my `edge-prof` process kill matched my own bash line). Cheaper next time: start from ffplay `-fs -alwaysontop`,
  and kill only by PID.
