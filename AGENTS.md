# AGENTS.md — notes for AI coding agents

Shramko Goggles Link: a Windows tool that mirrors a PC screen / FPV simulator into **DJI Goggles 3** or **DJI Goggles Integra** over the USB cable (1080p, up to 100 fps), with head tracking on Goggles 3. Current version 1.7.0 (setup that loses the goggles over and over stops after the 5th time with a clear text, a hint after the 2nd short connection in a row, a longer wait for the receiver's loader and an end at once when adb loses the goggles, which changes texts, run-log lines and when setup stops or waits (only read-only commands were added), not run on goggles; texts for old NVIDIA cards (GTX 6, 7, 9, 10 series) that no longer say to update the driver to 610; a retry with `-refs 0` for cards like the GTX 1650, kept only when the stream has one reference frame, not run on such a card; Home notices; the window in French (@aircaine, #291); a pilots counter and a code ladder on the Community screen; `goggles-recv --stream` and Linux launcher tests (@Canaill51, #294, #297); live check pending; the spare FFmpeg moved to 1.7.1; the Goggles 3 receiver is the 1.6.7 one). Before it, 1.6.9 (on Goggles 3, an exclusive-fullscreen game that changes the screen mode: the capture restarts after 0.2 s instead of 1 s and the window says once to use borderless fullscreen or 1920x1080, not checked with a game; on Goggles 3, AMD cards named without "AMD" get the AMD encoder, not checked on an AMD card; clearer texts when adb lists the goggles offline or the goggles stop answering during setup; `--restore-usb` names what it found and restored; optional anonymous version statistics, off by default; Phone apps in Being built now; off by default: `--experimental-integra-native-capture` (console, with `--experimental-bridge`, NVIDIA only, sets the primary monitor to 1920x1080 for the session) and the N3 research tools (a window button only for the read-only N3 report), the N3 still not supported; the Goggles 3 receiver is byte for byte the 1.6.7 one). Before it, 1.6.8 (texts and window only, the code that talks to the goggles is the same as in 1.6.7: a "Being built now" list in the window, each item with its state and no dates: the Vista / Air Unit picture on Goggles 3 through DJI FPV Goggles V1 and a Mac, an experimental community project; a stream from the goggles to a PC or phone, in development; DJI Goggles N3, not supported yet, experimental, the community is testing it, with the page docs/n3-firmware.md; video and project page buttons in the analog FPV panel; Turkish fixes). Before it, 1.6.7 (the stream no longer goes from 100 to 50 just because a game draws fewer pictures; a Goggles 3 that calls itself `e3t` on USB is asked for its identity and goes the Goggles 3 path, not run on such goggles; clearer reasons when the picture does not start; the window in Hungarian; off by default: the native Windows sender `--capture=native`). Before it, 1.6.6 (8K 60 fps films much smoother in the goggles on a laptop with a fast screen, checked on one laptop; a window button about Shramko Analog Link, research only; a clearer "adb not found"; the window and README in Simplified Chinese; before it, 1.6.5 (Goggles 3: looking far down no longer turns the view, from replays of recorded head data, not yet checked with the goggles worn; centring like a VR headset, R optional and only turns the front; YouTube 360 plays past the first minute; Goggles 3 colour; automatic quality without the 100/50 swing; not verified: Mac/Linux with goggles, AMD, Intel-only PCs, other firmware than 01.00.1400). 1.6.4 was: the PC screen switched to 1920x1080 by default when larger or not 16:9; the program's browser on the high-performance GPU. 1.6.3 was: head look in the ShramkoGSFPV simulator on Goggles 3, none on Integra or Goggles 2; a clear message on a PC without NVIDIA or AMD on the bridge path; 1.6.2 was a Goggles 3 receiver double-free fix, an optional "Switch to 1920x1080 while streaming", Turkish): a double-click opens a program window (`--cli` or any option gives the console as before). Verified live on **Goggles 3**; **DJI Goggles Integra is supported** since 1.6.1 (run on our own Integra, no head tracking); **Goggles 2 is an experiment** (the window starts it only after a risk box; not checked by us on the released code); **the N3 is not supported** (experimental research tools, off by default). AGPL-3.0-or-later.

For a step-by-step build/deploy walkthrough and a copy-paste prompt, see [AGENT_SETUP.md](AGENT_SETUP.md).

Phone apps (Android, iPhone; prototype) live in their own repository, [shramko-goggles-link-mobile](https://github.com/AndriiShramko/shramko-goggles-link-mobile) (page: https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/phone/); all our goggles projects: [docs/ecosystem.md](docs/ecosystem.md).

## Helping a first-time contributor

Many people who open this repo with an agent have never written code or sent a pull request. If the person you work for says so, or asks "what is a fork", work in this mode:

- **Explain each step in one or two plain sentences before you do it** (what it is, why, what changes on their computer or on GitHub). No jargon without a short explanation.
- **Ask before anything that publishes**: creating the fork, `git push`, opening the pull request. Local steps (clone, branch, edit, tests) need no extra question.
- **One issue, the smallest change that does what it asks.** No refactoring, no reformatting, no "while I'm here" fixes. Touch only the files the issue names.
- **Never talk to goggles in this mode**: no `adb`, no USB, no `shramko_goggles_link.py` live run, nothing from `orchestrator/` against a device. Tests and simulations only. Never download or run binaries from other projects.
- **Run the checks** before the pull request: `python -X utf8 -m pytest -q tests` (for docs-only changes: `python -X utf8 scripts/gates.py --only LINKS`). Show the person the result in plain words.
- **Show the diff and explain it line by line**; the person is the author and must be able to say what changed.
- Commit with `git commit -s` (sign-off, DCO) and a message like `docs: README in Polish (#88)`. Fill in `.github/pull_request_template.md`, including which agent and model helped.
- The person signs in to GitHub themselves (`gh auth login` in a browser). Never ask for their password or token, and never use someone else's account.

The usual flow with the GitHub CLI: `gh repo fork AndriiShramko/shramko-goggles-link --clone` → `git switch -c <short-branch-name>` → edit → checks → `git commit -s` → `git push -u origin <branch>` → `gh pr create --fill --web` (the person reviews the text in the browser and clicks Create). If `gh` or `git` is missing, explain how to install it for their system and wait.

After the pull request is open: tell the person that the maintainer answers in the pull request, and that a review with requested changes is normal. Offer to make those changes with them.

## Map

| Path | What |
|---|---|
| `shramko_goggles_link.py` | The single launcher. Detects the goggles model over USB, picks the path, deploys the receiver and starts streaming. One entry point for the user. |
| `orchestrator/` | USB + goggles control: model detect, DUML ADB-enable (temporary root), receiver install/inject, port forward, path selection. |
| `orchestrator/duml.py` | DUML protocol: CRC from polynomials, frame build, the ADB-enable plan (ported from toolya). Self-test: `python orchestrator/duml.py`. |
| `orchestrator/goggles_usb.py` | USB access via pyusb over the DJI libusb0 fork (no driver swap). `detect()` = read model only; `enable()` = turn on ADB. |
| `orchestrator/deploy_goggles3.py` | Goggles 3 deploy: SELinux permissive, `/vendor` rw, push + inject the receiver, start the bridge, `adb forward`. |
| `orchestrator/bridge_goggles2.py` | Integra and Goggles 2: the picture through the goggles' own DJI Virtual Flight screen (goggles-bridge), with a packet allowlist. No service mode, no adb. |
| `orchestrator/n3_*.py` | Experimental N3 tools, each behind its own `--experimental-n3-*` flag. `n3_adb.py` writes to the goggles; `n3_report.py`, `n3_check.py` and `n3_linux_report.py` only read. |
| `gui/` | The program window: Python side in `gui/*.py`, pages in `gui/ui/`, texts in `gui/ui/i18n/`. |
| `eyepiece-pc/` | The Windows H.264 sender + the Eyepiece protocol (this is the main original code — no public PC sender for Eyepiece existed). |
| `eyepiece-pc/eyepiece_pc.py` | Screen capture → NVENC H.264 1080p → Eyepiece over TCP (forwarded via adb); receives head pose → opentrack (UDP 4242). |
| `eyepiece-pc/ep_protocol.py` | The Eyepiece (EP) wire protocol (from natartos PR #5 `proto.h`). |
| `eyepiece-pc/annexb.py` | Splits the H.264 stream into access units at AUDs; IDR detection. |
| `eyepiece-pc/selftest.py` | Loopback self-test, no goggles: real sender → fake receiver → ffmpeg decode. `python eyepiece-pc/selftest.py`. |
| `goggles-mods/` | The on-goggles receiver, **built from source** (natartos PR #5) with the Android NDK — not shipped as a prebuilt binary we run blindly. |
| `goggles-mods/build.sh` | Cross-compiles the aarch64 Android receiver (loader + overlay + menu + eyepiece mod + bridge) into `dist/`. Needs NDK r26+. |
| `scripts/fetch_upstreams.ps1` | Fetch upstream sources (goggles-bridge, toolya, natartos) at the pinned commits in THIRD_PARTY.md. |
| `mac/` | The macOS port (menu-bar app, `HANDOFF-mac-port.md`, `selftest_mac.sh`). Separate from the Windows launcher. |
| `macos-native/` | Native Mac capture helper in Swift, with its benchmark and stream validator. |
| `linux/` | The Linux launcher, Goggles 3 only, experimental: X11, and Wayland through `--capture pipewire` (`portal_capture.py`). |
| `tools/goggles-recv/` | Goggles to PC, research: a recorder script for Goggles 3. Not a part of the installed program, not run on goggles yet. |
| `tools/community/` | Builds the feed of the Community tab from `CONTRIBUTORS.md`. |
| `scripts/` | Helper scripts: `fetch_upstreams.ps1`, `build_onefile.ps1`, `roundtrip_frame.py`, `simulate_waiting.py` (no-goggles check). |
| `packaging/` | PyInstaller spec, version info, icon and (stage 6) `licenses/` for the installer. |
| `tests/` | pytest tests, no goggles needed. Run `python -m pytest -q tests`. |
| `docs/` | `ARCHITECTURE.md` (two paths + Eyepiece protocol), `STATUS.md` (what works / next), `warnings.md`, `FAQ.md`, `agent-map.md` (entry points per area), `research/` (N3 research), `goggles-to-device/` (plan of the goggles to PC research), `i18n/` (README translations). |

## Rules that matter

- **Build the goggles binaries from source** (`goggles-mods/build.sh`); do not run anyone's prebuilt binary as root on the goggles. The dist is committed only so the launcher can deploy a known build; its SHA-256 is in `goggles-mods/dist/SHA256SUMS.txt`.
- **Never write to the goggles' `/system`.** The receiver goes only to `/vendor/natartos/` and `/data`. Writing `/system` can brick the goggles. Root, SELinux permissive and the injected process last until the goggles are powered off; files in `/vendor/natartos/` and `/data/local/tmp/` stay until `--uninstall`.
- **Pin upstreams at the commits in [THIRD_PARTY.md](THIRD_PARTY.md).** `fetch_upstreams.ps1` uses those; do not float them.
- **Build inputs are pinned, not taken from the shell.** The bundled FFmpeg must match the SHA-256 committed in `packaging/licenses/ffmpeg-SOURCE.txt` (`packaging/ffmpeg_pin.py` stops the build on any other), and the build command sets its own inputs instead of reading them from the shell. Tests may use another FFmpeg: never build in the shell or the script that ran them (1.7.0: the build picked up the test FFmpeg, and Goggles 3 got 49 fps instead of 60).
- **Encoder constraints are strict** (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) → encoder requirements): 1080p exact, one reference picture per frame (the SPS may allow up to 2 reference frames, as our `-refs 1` NVENC stream does), no B-frames, Annex-B with an access unit delimiter; `frame_num` as our encoders write it (8 bits on that stream, measured 2026-12-12, see ARCHITECTURE.md). Several slices per frame are fine (x264 with 17 slices decodes to the full correct picture, read back from the goggles with `scripts/roundtrip_frame.py`, 2026-11-29). Changing them must be re-checked on live goggles with that script.
- **Keep the AGPL obligations** (THIRD_PARTY.md / NOTICE). Goggles-side code from natartos / Eyepiece stays AGPL; toolya attribution is kept.
- **Two DJI devices can share one VID:PID (`2ca3:0020`)**, for example Goggles 3 and an Integra. Select every USB open by bus name or port; never scan or send to "the first DJI device". Service mode only for a device already identified as Goggles 3 (`zv902`); any other identity is refused.
- **Device-safety rules** (never `/system`, `/vendor` back to read-only after writes, checksums before and after push, `/dev/mem` only after a read-check, one live run at a time): [docs/wip/train-plan/00-common.md](docs/wip/train-plan/00-common.md). No live run against real goggles unless the task says so; use the simulation and fake adb/receiver tests.
- **Agent-steering files** (`CLAUDE.md`, `AGENTS.md`, `AGENT_SETUP.md`, `llms.txt`, `.claude/`, `.github/`) change only in a separate PR that says so, for the owner to review.
- **Build-path changes** (`packaging/`, `*.spec`, `scripts/build*`, `scripts/fetch_upstreams.ps1`, `scripts/gates.py`, `scripts/scan_injection.py`, `tests/conftest.py`, `.github/`, `requirements*`, `THIRD_PARTY.md` pins, `goggles-mods/dist*/`) go in their own PR and are not merged as they are: the maintainers take the change into their own PR once they can rebuild the installer from pinned inputs and compare it on real goggles with the previous release (from 1.7.1; until then such a PR waits). A green CI on such a PR is not enough: it runs the PR's own CI and gates.
- **Do not commit** build output (`work/`, `dist/` except `goggles-mods/dist/`, `_upstream/`, `platform-tools/`, `*.h264`, `*.mp4`) — see `.gitignore`.

## Checks before a PR

```bash
python orchestrator/duml.py                               # DUML CRC / frame self-test
python scripts/simulate_waiting.py                        # waiting / reconnect logic, no goggles
python -m pytest -q tests                                 # unit tests
python -m ruff check .                                    # lint
python eyepiece-pc/selftest.py --source test --frames 300 # sender: encode -> loopback -> ffmpeg decode, all PASS
bash goggles-mods/build.sh                                 # rebuild the receiver from source (NDK r26+)
python shramko_goggles_link.py                             # live: deploy + stream on a connected Goggles 3
```

Read `pytest -rs`: a skipped test did not pass. Take the exit code of the test command itself (`cmd > log; echo $?`), never after `| tail`. From 1.7.1 the maintainers' gates accept only skips whose reason is listed in `tests/skips-allowed.txt`.
