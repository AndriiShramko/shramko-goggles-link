# Third-party projects and licenses

This project stands on open work of the community. We use and modify it; authorship and licenses are kept. Commits are pinned (see `scripts/fetch_upstreams.ps1`).

| Project | Author | License | Role | Commit |
|---|---|---|---|---|
| [goggles-bridge](https://github.com/Ammaar-Alam/goggles-bridge) | Ammaar-Alam | GPL-3.0 | Path A: PC screen into Integra / Goggles 2 over USB (`--experimental-bridge`). Encoder front end for path B. The installer carries its `goggles_bridge/` files unmodified under `goggles-bridge/`, still under GPL-3.0 (`packaging/licenses/goggles-bridge-SOURCE.txt`) | `f153064` (0.3.2) |
| [toolya](https://github.com/grom-labs/toolya) | grom-labs | AGPL-3.0 | Goggles 3: enabling ADB over DUML (enable plan) | `62ad6ab` |
| [natartos](https://github.com/grom-labs/natartos) | grom-labs | AGPL-3.0 | Goggles 3: mods in `/vendor`, overlay | `f51ba1d` |
| Eyepiece (natartos PR #5) | zuim | AGPL-3.0 | Goggles 3 / Goggles 2: receiver in the goggles and the EP protocol. The shared shipped receiver (`goggles-mods/dist/`) is `f51ba1d` plus the patches in `goggles-mods/patches/natartos-f51ba1d-fixes/` (the fix for a double free in the EP_VIDEO handler is by TN000); corresponding source = the pinned commit + these patches. The experimental DJI Goggles N3 bridge (`goggles-mods/dist-n3/`, `--experimental-n3-stream` only) adds `goggles-mods/patches-n3/0002` (N3 swdec→ION→VIDEO0: koderkolyok); corresponding source = the pinned commit + 0001 + 0002 | branch `f51ba1d` |
| [goggles-link-mac](https://github.com/swissgenfpv/goggles-link-mac) | swissgenfpv | AGPL-3.0 | The Mac app with a window (`mac-app/`), imported with its history | v1.2.0 |
| [dji-goggles3-pc-display](https://github.com/suhocki/dji-goggles3-pc-display) | suhocki | MIT | Encoder lessons (macOS Eyepiece sender), reference H.264 settings; no code bundled | - |
| [dji_protocol](https://github.com/samuelsadok/dji_protocol) | samuelsadok | (no license file upstream) | Documentation of DJI protocols only; no code bundled | - |
| [DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP](https://github.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP) | E420Z | AGPL-3.0 (its `main`; earlier v1.4.1 was `f06f501`) | DJI Goggles N3 (zv300), experimental lanes only (`--experimental-n3-*`): reference for the blackbox command-channel protocol (cmd_set 0x19 / cmd_id 0x31, sender 0x0A) in `orchestrator/duml.py`, and its `probe_payload_sweep.py` (PR #4, unmerged) adapted in `orchestrator/n3_adb.py`. No E420Z binary or source file is bundled; readable reference and rewritten Python only | `f06f501` (v1.4.1) |
| [goggle-3-liveview](https://github.com/knpuma/goggle-3-liveview) | knpuma | MIT | Goggles 3: the LiveView UDP session (OTG / RNDIS path) ported to Python in `tools/goggles-recv/live_protocol.py` (with its test vectors), and its `Prepare-Usb.ps1` adapted as `tools/goggles-recv/setup-usb.ps1` and, for the PC's address, in the experimental N3 tool `orchestrator/n3_adb.py`; notice in `tools/goggles-recv/goggle-3-liveview-LICENSE.txt`, in the installer `licenses/goggle-3-liveview-LICENSE.txt` | `3edac3b` |
| [ffmpeg](https://ffmpeg.org/) | FFmpeg developers | GPL (build-dependent) | Separate program for screen capture and encoding; not linked into this code | see `packaging/licenses/` |
| [ModernGL](https://github.com/moderngl/moderngl) | Szabolcs Dombi, Einar Forselv | MIT | Python package bundled in the Windows build: OpenGL view of the 360 player | see `packaging/licenses/moderngl-LICENSE.txt` |
| [glcontext](https://github.com/moderngl/glcontext) | ModernGL contributors | MIT | Python package bundled in the Windows build: OpenGL context for ModernGL | see `packaging/licenses/glcontext-LICENSE.txt` |
| [Android Platform-Tools (adb)](https://developer.android.com/tools/releases/platform-tools) | Google | Platform-Tools terms (Apache-2.0 components) | Separate program used to talk to the goggles over USB | see `packaging/licenses/` |

Because this repository includes and modifies GPL-3.0 and AGPL-3.0 software, it is **AGPL-3.0-or-later**. Goggles-side code built from natartos / Eyepiece stays AGPL; toolya attribution is kept per their NOTICE. Ideas adopted from community forks are rewritten and credited with a `Co-authored-by` line in the commit and in [CONTRIBUTORS.md](CONTRIBUTORS.md).

Not affiliated with or endorsed by DJI. See [NOTICE](NOTICE).
