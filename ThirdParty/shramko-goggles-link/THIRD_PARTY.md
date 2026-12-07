# Third-party projects and licenses

This project stands on open work of the community. We use and modify it; authorship and licenses are kept. Commits are pinned (see `scripts/fetch_upstreams.ps1`).

| Project | Author | License | Role | Commit |
|---|---|---|---|---|
| [goggles-bridge](https://github.com/Ammaar-Alam/goggles-bridge) | Ammaar-Alam | GPL-3.0 | Path A: PC screen into Integra / Goggles 2 over USB (`--experimental-bridge`). Encoder front end for path B. The installer carries its `goggles_bridge/` files unmodified under `goggles-bridge/`, still under GPL-3.0 (`packaging/licenses/goggles-bridge-SOURCE.txt`) | `f153064` (0.3.2) |
| [toolya](https://github.com/grom-labs/toolya) | grom-labs | AGPL-3.0 | Goggles 3: enabling ADB over DUML (enable plan) | `62ad6ab` |
| [natartos](https://github.com/grom-labs/natartos) | grom-labs | AGPL-3.0 | Goggles 3: mods in `/vendor`, overlay | `f51ba1d` |
| Eyepiece (natartos PR #5) | zuim | AGPL-3.0 | Goggles 3: receiver in the goggles and the EP protocol. The shipped receiver is `f51ba1d` plus the patches in `goggles-mods/patches/natartos-f51ba1d-fixes/` (the fix for a double free in the EP_VIDEO handler is by TN000); corresponding source = the pinned commit + these patches | branch `f51ba1d` |
| [dji-goggles3-pc-display](https://github.com/suhocki/dji-goggles3-pc-display) | suhocki | MIT | Encoder lessons (macOS Eyepiece sender), reference H.264 settings; no code bundled | - |
| [dji_protocol](https://github.com/samuelsadok/dji_protocol) | samuelsadok | (no license file upstream) | Documentation of DJI protocols only; no code bundled | - |
| [ffmpeg](https://ffmpeg.org/) | FFmpeg developers | GPL (build-dependent) | Separate program for screen capture and encoding; not linked into this code | see `packaging/licenses/` |
| [ModernGL](https://github.com/moderngl/moderngl) | Szabolcs Dombi, Einar Forselv | MIT | Python package bundled in the Windows build: OpenGL view of the 360 player | see `packaging/licenses/moderngl-LICENSE.txt` |
| [glcontext](https://github.com/moderngl/glcontext) | ModernGL contributors | MIT | Python package bundled in the Windows build: OpenGL context for ModernGL | see `packaging/licenses/glcontext-LICENSE.txt` |
| [Android Platform-Tools (adb)](https://developer.android.com/tools/releases/platform-tools) | Google | Platform-Tools terms (Apache-2.0 components) | Separate program used to talk to the goggles over USB | see `packaging/licenses/` |

Because this repository includes and modifies GPL-3.0 and AGPL-3.0 software, it is **AGPL-3.0-or-later**. Goggles-side code built from natartos / Eyepiece stays AGPL; toolya attribution is kept per their NOTICE. Ideas adopted from community forks are rewritten and credited with a `Co-authored-by` line in the commit and in [CONTRIBUTORS.md](CONTRIBUTORS.md).

Not affiliated with or endorsed by DJI. See [NOTICE](NOTICE).
