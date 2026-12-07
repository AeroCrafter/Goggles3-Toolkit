# T3 web360 (DRAFT): head pose turns the 360 view inside deovr.com and youtube.com in a browser the program starts

Draft from the recon `C:/dev/ggl-wt/review-18/web360-recon.md` (2026-12-03) and its prototype
`U:/Temp/goggles-video/web360/` (CDP client, drivers, proofs). Code names below are from the lead clone
`C:/dev/shramko-goggles-link` at `bfd4314`; re-find by name on the train base. Read `00-common.md` first.

## The owner's requirement, verbatim (translated) and how each stage serves it
2026-12-01: "On DeoVR I want the user to be able to open DeoVR, open a video and watch it like in ordinary VR
goggles, using our gyroscopes... Can it also work with YouTube 360 video, turning the head?"
2026-12-03: "We had a clear decision to play video from the DeoVR site and from YouTube, not to look for files...
On DeoVR there is 10K video. We stream to the goggles, and when you turn your head the goggles turn the video in
these browsers. 2K resolution is garbage."
Latency: goal 30 ms, limit 60 ms, above 60 ms ships with a calm notice.

| Stage | Serves |
|---|---|
| 1 browser + CDP | "in these browsers": the site's own player at the site's own quality, no files |
| 2 site adapters | "turn your head, the video turns" on DeoVR and YouTube, 1:1 angles, no drift |
| 3 pose pump + session | "using our gyroscopes": the goggles' 100 Hz pose drives the page with no extra program |
| 4 sender/launcher flag + UI | "open DeoVR, open a video and watch": one menu item, the rest automatic |
| 5 self-test + latency notice | "not garbage": top quality chosen, delay measured, notice above 60 ms |

## Goal and what the user sees
- Program menu / flag `--web360[=deovr|youtube|<url>]`: our own Chrome (else Edge) opens full screen on the
  streamed monitor with its own profile; the user browses the site, picks a video, presses play.
- A 360 player is detected -> head tracking turns on by itself, top quality is selected (DeoVR 3840p, YouTube
  highres), the player goes full screen, field of view set so a head degree is a picture degree (YouTube fov 44;
  DeoVR minimum is vertical 30 -> player area 1.508:1 with side bars, or 50.9 deg at 16:9: decision below).
- R recentres yaw; Esc leaves full screen; closing the window ends the mode. One calm line if the monitor runs
  below 60 Hz or the DeoVR direct hook failed its self-check ("head turns are slower until we update").
- 3D VR180 on DeoVR shows one eye, mono (as the site does on desktop).

## Entry points (bfd4314)

| What | Where |
|---|---|
| Head pose in the sender | `eyepiece-pc/eyepiece_pc.py` `reader_loop` (1123): `stats['pose'] = pose` (1147), degrees, 100 Hz; `OpentrackForwarder` (1110) keeps working |
| One streaming session | `session` (1468), `run` (1854), `_stream_one` (1991); monitor choice `--monitor` (2118) |
| Sender options | `eyepiece_pc.parse_args` (2072) |
| Launcher flags and pass-through | `shramko_goggles_link.py` `PLAY360_FLAGS` (166), `STREAM_PREFIXES` (170), `play360_option` (255), `main` (1193) |
| Frozen build | `packaging/ShramkoGogglesLink-Setup.spec` `hiddenimports` (35-40): new modules must be listed |
| Existing 360 file player (unchanged) | `eyepiece-pc/vr360/` (`player.py` `Player360`, `pick_file`) |
| Prototype to port | `U:/Temp/goggles-video/web360/cdp.py`, `driver.py`, `deovr_adapter*.js`, `deovr_setup.py`, `yt_ready.py`, proofs |

## Technical decision
- Browser: own process, own profile `%LOCALAPPDATA%/ShramkoGogglesLink/web360-profile`, `--remote-debugging-port`
  random on 127.0.0.1, `--disable-backgrounding-occluded-windows`, `--autoplay-policy=no-user-gesture-required`.
  Never `--disable-gpu-vsync`/`--disable-frame-rate-limit` (YouTube stops drawing).
- CDP websocket: the frozen build has no websocket library; stage 1 writes a minimal stdlib RFC 6455 client
  (masking, text frames, ping) or adds one small pure-Python dependency after a licence check (AGPL-compatible).
- YouTube: `movie_player.setSphericalProperties({yaw, pitch, roll, fov})` (proven: error <= 0.074 deg, drift 0,
  pose -> drawn frame p50 8 / p95 10 ms paused, p95 32 ms playing at 30 Hz).
- DeoVR: direct path = CDP conditional breakpoint that runs the player's own camera function on our pose each
  frame (proven: error <= 0.064 deg, roll, drift 0, 2 frames). Fallback = the page's gyroscope path with synthetic
  `deviceorientation` (eased: t90 ~5 frames). The hook is located by code shape, not by line, and self-checked.
- No ad skipping, no login, no downloads in the product.

## Stages

| # | Kind | Files (new unless marked) | Ready test without goggles |
|---|---|---|---|
| 1 | by spec | `eyepiece-pc/web360/__init__.py`, `browser.py` (find Chrome/Edge, launch, profile, port, close), `cdp_ws.py` (stdlib websocket + CDP send/events); `tests/test_web360_cdp.py` | headless Chrome on `about:blank`: launch, `Runtime.evaluate` 1+1, 1000 fire-and-forget evaluates < 2 s, close leaves no process; unit tests of the frame codec |
| 2 | think | `web360/sites.py` (adapters YouTube, DeoVR direct, DeoVR gyro; detection of a 360 player; quality, zoom, fullscreen, gyroscope switch; sign and recentre conventions in one place); `web360/proof.py` (image-shift self-check) | on a local test page with a WebGL equirect sphere (no network): 1-10 deg steps measured by phase correlation within 0.1 deg, NEG (driver off) 0 px, drift after 120 s < 0.05 deg; live-site run as a manual gate (network) |
| 3 | think | `web360/session.py` (pose pump thread from `stats['pose']`, rate cap 100 Hz, R recentre, status line `web360: youtube 8K | yaw 12 pitch -3 | pose 98 Hz | draw p95 x ms`, monitor-Hz notice); `tests/test_web360_session.py` | fake pose source + local test page: pose -> drawn frame p95 <= 2 frames + 2 ms; recentre; stop on window close |
| 4 | by spec | `eyepiece-pc/eyepiece_pc.py` (marked: `--web360` in `parse_args`, session start/stop around streaming), `shramko_goggles_link.py` (marked: flag pass-through, menu text), spec `hiddenimports` (marked) | launcher `--web360=about:blank` dry run with fake goggles socket; `tests/test_spec_hiddenimports.py` green |
| 5 | think | `scripts/web360_selftest.py` (headless live-site check: YouTube and DeoVR, accuracy, NEG, delay, quality chosen; writes JSON); notice texts | manual gate before release: both sites pass; failure of the DeoVR hook shows the fallback notice |

Each stage: own tests, lint, the device-safety review is light (nothing touches the goggles; only the PC browser).

## Live scenario on real goggles (lead, later)
1. Laptop with goggles, monitor at its native refresh (note Hz). `ShramkoGogglesLink.exe --web360=deovr`.
2. Open https://deovr.com/00ypyv, press play. Expect: head tracking on, 3840p, full screen; turn head 90 deg left,
   right, up, down, tilt: picture follows 1:1, horizon tilts with the head (direct path), no drift after 2 min.
3. Same on a YouTube 8K 360 video (`--web360=youtube`), incl. an ad at start (left alone).
4. Record goggles view + PC console; measure head -> photon with the existing latency probe if available.
5. Break the DeoVR hook on purpose (`--web360-hook=off`): fallback notice, eased movement, nothing crashes.

## Decisions for the lead (defaults in force)
- DeoVR field of view at 16:9: default = player area 1.508:1 with side bars (1:1 angles); option 50.9 deg full width.
- Fallback when the DeoVR hook breaks: default = eased gyroscope path + notice (not a refusal).
- Send the "Message to DeoVR" from the recon: default yes, after the demo video.

## Not verified
Goggles; 60/120 Hz monitors; Edge; logged-in/premium DeoVR quality; YouTube IFrame-embed alternative; long sessions.

## Lead decisions (2026-12-04, lead chat 18)

1. DeoVR hook fragility: accepted as planned. A self-check at every start; on failure the eased gyroscope path with
   one calm line. A daily CI job (no goggles, headless browser) runs the self-check against the live site and opens
   an issue when it fails, so that we learn of a DeoVR deploy before the users do.
2. DeoVR field of view: head angle must equal picture angle AND the picture must fill the goggles. Default: the
   sender crops the centre of the captured window (44 of the 50.9 degrees across, 85.3 % of width and height) and
   scales it to 1920x1080. Side bars are the fallback only. Compare both on real goggles in the live scenario
   before the texts are written.
3. Monitor refresh: the browser draws at the refresh rate of the monitor it is on, so the mode asks for 60 Hz or
   more and says so calmly when the monitor is slower. Measure head-to-picture time on real goggles at 60 Hz and at
   the highest rate the stand has; the owner's limit is 60 ms (goal 30 ms), above it the function ships only with
   the calm notice the owner approved on 2026-12-02.
4. YouTube: advertisements, sign-in and the page itself are never touched; only the player's own
   `setSphericalProperties` call and its fullscreen button.
5. The local file player `--play360` of 1.4.0 stays as it is and is not developed in this train.
6. The link to DeoVR in the program with the click count (requirement R24) goes into this lane's last stage; the
   letter to DeoVR (an official way to set the view without easing, a narrower minimum view) is drafted after the
   live demo on goggles and is sent by the mail session on the laptop.
7. Files of this lane are new (`eyepiece-pc/web360/**`, tests); the pose pump touches `eyepiece-pc/eyepiece_pc.py`,
   owned by t3-b in this train: this lane writes a request to t3-b or lands its sender change after t3-b's merge.

## Owner words of 2026-12-04 00:30 (verbatim) and lead decisions of chat 19

> Вижу, ты запускаешь 360 видео на Ютубе. Там начинается проигрываться реклама какая-то в начале, обычная плоская.
> И все зависает, и ты дальше ни хера не делаешь. Почему ты это не видишь? Почему ты это не исправляешь сам? Почему
> каждый раз тебе нужно что-то подсказывать? Ты уверен, что в очках у нас всего 44 градуса? Как-то очень странно.
> По-моему, там гораздо шире угол зрения. Перепроверь. На Deo VR есть какие-то приложения. Также есть кнопка
> «Посмотреть». Может, через какие-то приложения это сделать. Но это позже. Это, может быть, когда-то будем
> реализовывать позже. Если сейчас прототип работает непосредственно на сайте, то и отлично. Этого нам пока достаточно
> будет. Я не видел, чтобы ты проверил раскрытие на весь экран 360 видео на Deo VR и как это отображается в очках.
> Когда все перепроверишь, то откроешь мне Deo VR и подключишь очки. Я хочу посмотреть, как это выглядит в очках.

English: "I see you start a 360 video on YouTube. Some advertisement starts playing at the beginning, an ordinary flat
one. And everything hangs, and you do nothing further. Why don't you see it? Why don't you fix it yourself? ... Are
you sure the goggles have only 44 degrees? Very strange. I think the angle of view is much wider. Re-check. DeoVR has
some apps, and a 'Watch' button; maybe do it through apps. But that is later ... If the prototype works right on the
site now, fine, that is enough for now. I did not see you check the 360 video going full screen on DeoVR and how it
looks in the goggles. When you have re-checked everything, open DeoVR for me and connect the goggles. I want to see
how it looks in the goggles."

8. Advertisement. A flat advertisement before or inside a YouTube video is a normal state, not an error. The session
   prints `web360: advertisement, waiting` and keeps polling `detect`; it never clicks, skips, mutes or seeks the
   advertisement (decision 4 holds); when it ends the session goes on by itself (quality, full screen, head
   tracking). No step of the product and no check waits without a deadline: every wait has a time limit and a plain
   line, every check closes its browser in `finally`. Test on the local fixture: a page that reports an advertisement
   for some seconds and then the 360 player.
9. Field of view. 44 degrees is DJI's published number for one screen of Goggles 3; DJI does not say along which
   side. The lead measures it with the camera at the eyepiece. The code does not hard-code it: one named constant
   `GOGGLES_HFOV_DEG` (44.0 until measured), `--web360-fov=<deg>` (horizontal degrees of the scene across the full
   picture), keys in the browser window to widen and narrow in steps and one key for 1:1, all shown in the status
   line. DEFAULT VIEW: 70 degrees, not 1:1. Reason: the goggles draw 1920 px over about 40 degrees (48 px per degree),
   an 8K 360 video has 21 px per degree; at 1:1 it is magnified 2.2 times and looks soft, which the owner calls
   garbage; at 70 degrees it is close to pixel for pixel, and no crop is needed on DeoVR (its minimum is 50.9). This
   replaces decision 2 of chat 18 as the default. The centre crop in the sender is needed only for the 1:1 key on
   DeoVR and comes after the owner's demo. The owner compares the views on the goggles.
10. Full screen is part of "ready". On both sites the 360 picture fills the streamed monitor: no page around it, no
    control bar and no mouse pointer after a few seconds without input. A check proves it by a screenshot of the
    monitor, not only by `document.fullscreenElement`; DeoVR first.
11. DeoVR apps and its "Watch" button: not in this train (owner: later, maybe).
12. Files. Stage 4 adds its blocks to `eyepiece-pc/eyepiece_pc.py` and `shramko_goggles_link.py` now, marked
    `# web360:` and minimal; t3-b and t3-d keep ownership of the rest, the lead resolves the merges into `train-3`.
13. Order to the demo: stage 3, stage 4, the lead's live run on goggles (YouTube with an advertisement at start,
    DeoVR full screen, a snapshot of the monitor and the camera at the eyepiece), then the owner looks himself.
    Stage 5 comes after the demo.

## Status
- [x] Stage 1 browser + CDP: `eyepiece-pc/web360/{__init__,browser,cdp_ws}.py`, `tests/test_web360_cdp.py` (16 tests, 1000 evaluates 0.049 s)
- [x] Stage 2 site adapters: `eyepiece-pc/web360/sites.py` (YouTube, DeoVR direct hook by code shape + image
  self-check, DeoVR gyroscope fallback, `detect`, `open_adapter`, quality/zoom/fullscreen/gyro switch; conventions
  `SITE_SIGN`, `HEAD_TO_SITE`, `PoseMap` in one place), `eyepiece-pc/web360/proof.py` (pure Python: PNG decode,
  FFT, two-stage phase correlation on centre bands; no numpy, the frozen build has none), `tests/test_web360_sites.py`
  + local page `tests/web360_fixture/` (WebGL equirect sphere, YouTube-like API and DeoVR-shaped render loop with
  other names). 15 passed + 1 opt-in skipped; with stage 1 31 passed in 89 s.
  - Local page 960x720 headless, steps yaw/pitch 1,2,5,10,-5,-10: worst error YouTube 0.018 deg, DeoVR direct
    0.019, DeoVR gyro 0.019 (steps 1,5,10,-10); NEG driver off 0.000 px; NEG pose without hook 0 px; NEG wrong fov
    fails the self-check; drift 120 s (`GGL_WEB360_LONG=1`, 11129 / 11138 poses) 0.0000 deg both.
  - Live opt-in (`GGL_WEB360_LIVE=1`, 2026-12-04 00:22, `U:/Temp/goggles-video/web360-tests/live-20261204-002346.json`):
    YouTube tR8ZtyhSDYw windowed, highres 7680 wide, worst 0.017 deg, NEG 0 px. DeoVR 00ypyv headless: direct hook
    found and self-check PASSED (5 deg -> 5.009), worst 0.0095 deg, NEG 0; quality 3840p picked; gyro fallback
    worst 0.045 deg, NEG 0.
  - For stage 3/5: YouTube must run windowed (headless + paused 8K draws a black canvas); the live DeoVR bar has 6
    unlabelled buttons ['', '', '', '2160p', '', ''] (paused): buttons are found by the '<n>p' label and place.
    `HEAD_TO_SITE` = (-1, +1, +1) is NOT confirmed on goggles. Fullscreen (both sites) not exercised by any test.
    The live harness (test only) rejects the YouTube consent and pauses videos for still pictures; the product does not.
- [x] Stage 3 pose pump + session: DONE by the third worker (`9fc10cb`): full screen proven live on both sites
  (live 01:28, see the last notes below); open item: DeoVR took the gyro fallback in that run (below).
  Done: `eyepiece-pc/web360/session.py` (`Web360Session`), `sites.py` additions (`GOGGLES_HFOV_DEG` 44.0,
  `vfov_from_hfov`, `view_range`/`set_view` per adapter, DeoVR view by wheel, DETECT reports an ad first, the YouTube
  apply drops poses while `ad-showing`, `Adapter.set(extra=)`), fixture (`?ad=N`, YouTube-like bar with full-screen
  button, bar/pointer autohide, full-screen request counter, draw log), `tests/test_web360_session.py`
  (session + sites: 19 passed, 2 opt-in skipped, 129 s; ruff clean).
  - Local (headless 960x720, frame 33.3 ms = headless 30 Hz): pose -> drawn frame p95 own 44.8 ms, independent
    (page draw log) 44.9 ms, limit 2 frames + 2 ms = 68.6 ms; pump 90 Hz (cap 100, min gap >= 9 ms) from a 500 Hz
    writer (write max 0.11 ms). Ad 3 s: one `web360: advertisement, waiting`, 0 poses / 0 inputs reached the page,
    tracking after it (9.4 s from start); mid-video ad: [0, 0] reached, positive control [1, 4]. Keys Z/X/G/R
    checked; navigation yt -> deovr re-detects (DeoVR direct, 3840p picked); DeoVR view 70 by the wheel reads like
    YouTube fov 70 (11.0988 vs 11.0977 for a 10 deg step: the band measure reads 10 as 11.1 at 70 deg, compare like
    with like); G on DeoVR clamps with one line ("showing 56.9" at canvas 1258x622); reload re-detects; window close
    ends the session. Full screen: headless Chrome refuses it ("not granted", even with Browser.setPermission
    allowWithoutGesture) -> the test checks the session pressed the player's button (2 requests) and said so;
    bar hidden and pointer `cursor:none` after 3.6 s.
  - Keys chosen: Z narrower, X wider (5 deg steps), G 1:1 (GOGGLES_HFOV_DEG), R recentre; captured on window before
    the site, ignored in text fields and with Ctrl/Alt. Not in YouTube's documented shortcuts (j k l f m c t i w a s
    d, digits, + - [ ] , . < > /). Live scan of DeoVR's 40 scripts: 0 references; YouTube scan fetched 0 scripts (not
    verified).
  - This monitor runs 30 Hz (Win32_VideoController 30): the calm line fired correctly in both live runs.
  - Live visible run 00:53 (2 of 4 used; `U:/Temp/goggles-video/web360-tests/live-session-20261204-005317.json`):
    `session-deovr-20261204-005317.png`: NOT full screen; browser F11 full screen, page scrolled, player strip at top,
    page and side list visible, no ad. `session-youtube-20261204-005317.png`: NOT full screen; watch page with the
    360 player at 70 deg, side list and comments visible, no ad, 8K. Tracking on after 17.5 s / 10.9 s.
  - LEFT for the next worker (in this order): (1) DeoVR: engage only when the video plays (add `playing` to DETECT
    for deovr; before that say once "press play"); before play the wheel scrolled the page, the direct hook
    self-check failed and the gyro fallback was taken (live 00:53). (2) Player full screen in a visible window
    failed on both sites: call the button's own `.click()` through `Runtime.evaluate` with `userGesture: true`
    (YouTube `.ytp-fullscreen-button`, DeoVR last bar button), keep the coordinate click as fallback; check
    `document.fullscreenElement` and canvas == screen. (3) YouTube key scan: take base.js from `ytcfg` or
    Debugger.getScriptSource. (4) Re-run `GGL_WEB360_LIVE=1 ... -k live` once (2 visible runs left), Read both PNGs,
    write one phrase each here, tick stage 3.
  - Second worker: (1)-(3) of the list in code, local 4 passed + 1 opt-in skipped (80 s): DeoVR engages only while
    a video plays (`DETECT` 'playing' over DOM videos and every element whose `play()` ran, the session's page script
    wraps `HTMLMediaElement.play`; DeoVR's video is not in the DOM); before that one `web360: press play`
    (fixture `?play=2`: line once, nothing set, tracking after it; NEG OK on the old code). The cookie question
    (`ytd-consent-bump-v2-lightbox` visible, seen on a fresh profile 2026-12-04, or consent.* host) waits with one
    line and touches nothing (fixture `?consent=2`). Full screen: the button's `.click()` through Runtime.evaluate
    `userGesture: true`, fallback the trusted mouse click; success = `document.fullscreenElement` AND the biggest
    canvas == screen (`sites.FS_STATE`); headless still refuses both ("not granted", 2 requests). Esc: one line
    `FS_LEFT_LINE`, not reopened on that page (also not after a mid-roll ad), V reopens, the status line ends
    `| V full screen` while off; the next video opens full screen again. Pointer: the sites' own autohide, plus the
    session's page script after 3 s without mouse input in full screen sets `cursor:none` (document and the
    full-screen element); any mouse move shows it again. Full-screen key is B, not V: the scan of YouTube's player
    script read through the page (Debugger.getScriptSource; `ytcfg` PLAYER_JS_URL base.js, 2 762 566 chars) found
    `keyCode===86` (V) in a "keyboardserviceglobalkeydown" handler; Z X G R B: 0 key-handler hits (the `case 82/88/90`
    hits are protobuf field switches, read in context); DeoVR 40 of 927 scripts: 0 hits.
  - Live visible runs (2 of 3 used, each under 90 s, window closed, 0 pids left):
    01:04 (`live-session-20261204-010437.json`): DeoVR `press play` at 4.8 s, play pressed 5.2 s, tracking 22.1 s but
    gyro fallback; YouTube fresh profile: consent line at 4.5 s, nothing clicked, the question went away at ~59 s (not
    by the harness), `advertisement, waiting` 59.8 s, tracking 77.0 s with full screen reported OPEN (the only time).
    01:12 (`live-session-20261204-011209.json`): DeoVR press play 4.8 s -> DeoVRDirect, self-check passed on the playing
    picture, tracking 18.9 s, draw p95 44 ms, pose 88 Hz; YouTube ad line 3.7 s -> tracking 29.3 s, 8K, draw p95 45-48 ms.
    `session-deovr-20261204-011209.png`: NOT full screen: the page scrolled down, the player a cut strip at the top,
    description, side list and footer visible, no pointer, no ad. `session-youtube-20261204-011209.png`: NOT full
    screen: watch page with the 360 player (bar hidden), side list with a sponsored item, title and comments, the
    system pointer visible over the side list.
  - Full screen did NOT open in either visible run on either site, with the gesture `.click()` and with the trusted
    click (headless probe: DeoVR's button "Enter Fullscreen" does call `requestFullscreen` on its player DIV, so the
    click reaches the handler). The one success came after the window had got the OS focus by a click. Hypothesis
    (not verified): Chrome refuses element full screen while its window is not the foreground window. Added
    (untested live): `Page.bringToFront` before the attempts; `FS_STATE` now records `document.hasFocus()`.
  - LEFT for the next worker (in this order): (1) one visible run (the last allowed in this stage, or ask the lead
    for more): read `fs_check.focus`; if False, get the window foreground (Page.bringToFront was not enough ->
    `Browser.getWindowForTarget` + `Browser.setWindowBounds` windowState normal then fullscreen, or Win32
    AllowSetForegroundWindow / SetForegroundWindow on Chrome's window from the sender, which is foreground); keep
    the B key path. (2) DeoVR wheel scrolls the page when not full screen: zoom only after full screen, or
    `scrollTo(0,0)` after the wheel. (3) Read both PNGs, one phrase each, Esc/B check from the JSON, tick stage 3.
    Stage 4 contract changes so far: keys line now ends `B full screen`; new lines `press play`, cookie question.
  - Third worker, phase 1 (headless): the failing local test was not a code fault: with `Page.bringToFront` headless
    Chrome now GRANTS full screen (canvas 800x600 = its screen, 4:3), and at 4:3 DeoVR's minimum is 39.3 deg, so G
    (44) is allowed; the test now follows the canvas aspect (clamp tested with Z below 39.3). Local session 4 passed
    + 1 opt-in skipped. Probe `scripts/web360_fs_probe.py` (steps, fullscreenchange/error log, Windows foreground).
    FACT (headless probe `fsprobe-20261204-011939.json`): `requestFullscreen()` with `userGesture: true` rejects
    `TypeError: not granted` while `document.hasFocus()` is false (`visibilityState` visible, userActivation active
    false); right after `Page.bringToFront` `hasFocus()` is true and the same call returns `ok` (fs HTML); the next
    mouse move, wheel and screenshot do not leave it. Full screen in Chrome follows page FOCUS, not the gesture alone.
  - Third worker, phase 2 (visible, lock absent from 01:20; 2 local probes, 1 live run of 2 sites):
    (a) the browser SAYS `TypeError: not granted` (visible probe `fsprobe-20261204-012051.json`: dpr 1.5, screen
    2560x1440 CSS = 3840x2160, inner 2560x1440 (window already F11), visibility visible, `hasFocus()` false,
    userActivation false). (c) Chrome WAS the Windows foreground window (`GetForegroundWindow` -> chrome.exe, title
    of our page) at that moment: the OS foreground is not the cause; the page has no focus INSIDE Chrome after a CDP
    `Page.navigate` from about:blank (focus stays in the browser frame). `Page.bringToFront` -> `hasFocus()` true ->
    the same request `ok`; the YouTube-like button `.click()` likewise: refused before, `movie_player` full screen
    after (`fsprobe-20261204-012112.json`). The product starts Chrome the same way, so it sees the same thing whatever
    console starts it. (b) nothing of the session leaves full screen: mouse move, wheel, key b, `captureScreenshot`
    after entering: still full screen (probes); live, only the harness's `exitFullscreen` left it. (d) not needed
    (the sites' own buttons work once the page has focus); not tried.
    CAUSE: the page had no keyboard focus, so Chrome refused element full screen ('not granted') although the window
    was in front; the 01:04 success came after a real click had given the page focus.
    FIX (`9fc10cb`): `_focus_page()` (`Page.bringToFront`) right after the start navigation and before every
    full-screen attempt (the user may click into the location bar); DeoVR engages ONLY in full screen: no wheel (zoom,
    view) before it is confirmed, one `DEOVR_FS_LINE`, automatic retry every 10 s, B in the waiting state retries at
    once; view keys on DeoVR outside full screen say the line instead of wheeling; after B on DeoVR the view is set
    again. Local: 5 passed + 1 opt-in skipped with the wiring tests 26 passed (97 s); new test
    `test_deovr_waits_for_full_screen_and_never_wheels_before` (fixture `?nofs=1`: 3 requests, 0 wheels, one line;
    then a granting page: tracking and the wheel), NEG OK on `492e35b`.
    LIVE 01:28 (`live-session-20261204-012814.json`, visible 28.8 s + 57.4 s, 0 pids left): DeoVR press play 4.7 s,
    tracking 13.8 s, full screen DIV, canvas 2560x1440 = screen 2560x1440, ok; YouTube ad 3.8 s -> tracking 40.9 s, full
    screen HTML, canvas = screen, 8K. Esc (exitFullscreen) on both: `FS_LEFT_LINE`, not reopened by itself, B reopens
    ("full screen on" 3.2 s / 2.8 s later). System pointer hidden (showing False) on both.
    `session-deovr-20261204-012814.png`: the 360 picture fills the whole monitor; no bar, no page, no pointer, no ad;
    only the video's own burned-in subtitles and a small FPS/GPU/CPU/LAT overlay top right (a desktop overlay of this
    PC, also on the YouTube shot, not the site). `session-youtube-20261204-012814.png`: the 360 picture fills the
    whole monitor; no bar, no page, no pointer, no ad; YouTube's small 360 compass top left and the channel's round
    "subscribe" watermark bottom right (inside the player), the same desktop overlay top right.
  - OPEN for the lead (not full screen): this live DeoVR run took the GYRO FALLBACK ("DeoVR changed its player") while
    01:12 (no full screen) got the direct hook. Not diagnosed (budget): the self-check now runs right after the
    full-screen resize; `engage_info['self_check']` is not saved by the harness. Check before the demo: save it, and
    if the check fails on a settling canvas, wait for two equal canvas sizes before `open_adapter`. The harness's
    full-screen event log came back empty (listener not attached to the live page; not needed for the proof).
  - DeoVR gyro fallback in full screen: CLOSED (fix worker, `0f08c34` log, `1f11071` fix). CAUSE (fact, live
    01:32 and 01:33, `live-session-20261204-013219/013325.json`): the self-check ran ~0.6-2.7 s after full screen while
    the player drew nothing: the hook's condition ran 0 times (`hits` [0, 0]) and the two grabbed bands were
    identical (`band_diff` 0.000), canvas already stable (3840x2160 before and after); found + breakpoint resolved
    (asked col 31418, actual 31430). Live 01:35 (re-arm build): try 1 ran while the picture still changed (hook ran,
    `band_diff` 52.9, 7.39 deg for 5) -> try 2 after 1 s passed (4.9995). FIX: open_adapter = canvas stable (two equal
    readings) -> narrowest view -> arm -> wait until the hook has RUN (<= 4 s) -> canvas stable -> self-check; one re-arm
    after 1 s before the gyro path; every number in `engage_info['direct']` (canvas CSS/buffer, location, hook runs,
    player state: videos, rAF and runs in 0.5 s, check) and one session line `web360: deovr direct hook passed|NOT
    used (found, asked -> measured, error, canvas, try n)[: reason; gyroscope path]`; the live harness saves
    `engage_info`. Local `test_deovr_direct_hook_armed_after_full_screen_settles` (fixture `?stall=2000`: no drawing
    2 s after full screen, then new size + rebuilt camera object): direct, 5.009 deg, waited 1117 ms; NEG OK on
    `70444ce` (DeoVRGyro). Local session + sites: 21 passed, 2 opt-in skipped (pinned hook condition updated).
    LIVE 01:37 (`live-session-20261204-013717.json`, 4 of 4 visible runs used, 0 pids left): DeoVR DeoVRDirect in full
    screen, hook ran after 124 ms, self-check try 1 PASSED 5.0 -> 4.7756 (error -0.224, tolerance 0.75; video
    playing at 2.94 s, so content motion adds error), tracking 13.2 s, pose 88 Hz, draw p95 45 ms, canvas = screen
    2560x1440, Esc line + B reopens. `session-deovr-20261204-013717.png`: the 360 picture fills the whole monitor, no
    bar, page or pointer. YouTube NOT proven in this run: a 2-ad sequence of 6:05 ("Sponsored 2 of 2") held
    `advertisement, waiting` for the whole 65 s window (the session behaved right, touched nothing; the shot shows the
    watch page with the ad). YouTube code untouched by this fix; its last live pass is 01:28.
    Open: the self-check is measured on a PLAYING video (error up to 0.22 deg live vs 0.0005 on a quiet scene);
    a pause-free tighter check would need two grabs at the base pose to subtract content motion.

## Stage 4 contract (web360 session)
- Import: `from web360.session import Web360Session` (module `eyepiece-pc/web360/session.py`; add `web360.session`,
  `web360.sites`, `web360.proof`, `web360.browser`, `web360.cdp_ws` to spec `hiddenimports`).
- `Web360Session(target, pose, monitor=None, view_deg=70.0, say=print)`: `target` 'deovr' | 'youtube' | URL (bad
  value: ValueError at construction); `pose` = the sender's `stats` dict (reads `stats['pose']`, the
  `ep.parse_pose` dict, degrees) or a callable returning such a dict or (yaw, pitch, roll); `monitor` = the streamed
  monitor as {'left','top','width','height'} or (x, y, w, h) in Windows screen coordinates (DPI scaling: not
  verified), None = primary; `view_deg` from `--web360-fov`; `say` = the sender's log line function.
- Call `start()` once streaming runs (returns at once; the browser opens on its thread). Call `stop()` when streaming
  ends or the user quits (closes the browser, joins the thread, never raises, safe twice). `alive` turns False when the
  user closes the window (one line said); the sender may end the mode then. Nothing per pose: the session pulls the
  newest pose itself, at most 100 Hz.
- No Chrome or Edge: `start()` returns False after one line ("Google Chrome or Microsoft Edge is needed ..."),
  streaming goes on unchanged.
- `direct=False` (from `--web360-hook=off`) skips the DeoVR direct hook and takes the eased gyroscope path.
- Lines the session says by itself (the sender only forwards them): `web360: advertisement, waiting` (YouTube ad,
  nothing touched), the cookie question (YouTube consent dialog or consent.* host: waits, touches nothing),
  `web360: press play` (DeoVR before its video plays: nothing is set before play), the engage line whose keys part
  ends `B full screen` (Z narrower, X wider, G 1:1, R recentre, B full screen; V is YouTube's own key), Esc ->
  `FS_LEFT_LINE` and the status line ends `| B full screen` while the player is not full screen.
- [x] Stage 4 sender/launcher flag + UI: branch `t3-a-web360-s4` (`536cf56` sender, `873a668` launcher, spec, tests),
  merged into the lane (`1aa0bb1`); its worker file `docs/wip/train-plan/t3-a-web360-s4.md`. After the merge:
  `test_web360_wiring`, `test_web360_launcher_args`, `test_spec_hiddenimports`, `test_web360_session` 41 passed,
  1 opt-in skipped (57 s). Not run with a real browser or goggles (RULE 2).
- [ ] Stage 5 self-test + latency notice

## Cost notes
- Stage 1: 5 steps; the codec/fake-server test was the longest to write; a ready test helper for a fake ws server would be cheaper. Test run is ~29 s (PowerShell process scans in close()).
- Stage 2: ~35 turns; most went to the correlation (whitening of empty bins, candidate choice by NCC) and three live re-runs (YouTube black canvas headless). Cheaper: a synthetic-shift unit test before the browser tests, and a one-shot live probe that dumps canvas pixel range before measuring.
- Stage 3 (second worker): ~30 turns, not finished; most went to two visible runs that showed full screen refused in a visible window and to probing why (DeoVR button labels, canvas off the viewport). Cheaper: record `document.hasFocus()` and the fullscreenerror reason in the first visible run.
- Stage 3 (third worker): ~30 turns; diagnosis took 2 visible probes once a probe script logged `hasFocus()` and the
  rejection text; most turns went to the merge/test fixes and a dedupe bug in the new retry. Cheaper: log the
  rejection's name and `hasFocus()` in the very first visible run of any full-screen feature.
- DeoVR fallback fix worker: ~22 replies; the cause needed 2 live runs because the first log had no hook-run counter
  and no band change. Cheaper: log "hook ran N times" and "picture changed by X" in every image self-check from day one.
- Stage 3 (first worker): ~38 turns, not finished; most went to headless full screen (refused, 3 probes) and the DeoVR view check (the band measure is biased at 70 deg). Cheaper: know that headless Chrome never grants full screen and that the live DeoVR player needs play before wheel/hook; one 10 s visible probe of the full-screen click before writing the live test.
