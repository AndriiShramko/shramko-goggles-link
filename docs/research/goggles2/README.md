# DJI Goggles 2 / Integra: experimental path and live test report

Lane: Goggles 2 / Integra (devilcg), see [CONTRIBUTING.md](../../../CONTRIBUTING.md). Code: [`orchestrator/bridge_goggles2.py`](../../../orchestrator/bridge_goggles2.py), offline check: [`scripts/simulate_goggles2.py`](../../../scripts/simulate_goggles2.py).

Experimental. Not in the installer, not in the launcher (`shramko_goggles_link.py` is unchanged), nothing on the site or in the README.

## How it works

- The goggles take a PC picture in their own menu **More > DJI Virtual Flight** over the vendor USB interface MI_04 (`2ca3:0020`). Stock firmware, no root, no service mode, nothing written to the goggles.
- Protocol, session and encoder settings: [goggles-bridge](https://github.com/Ammaar-Alam/goggles-bridge) (GPL-3.0) at the pinned commit `b307f4d`, used as a dependency. Handshake heartbeat `00/00`, identity `00/ff`, simulator mode `0b/1a`, video `0b/53`.
- Added here: one `2ca3:0020` device at a time (Goggles 3 shares that id), identity must be `E3T ZV900` / `E3T ZV901` before the simulator command (goggles-bridge's session refuses anything else), an optional 56 000-byte frame guard that drops a frame and resumes at the next keyframe without leaving the session (default on except macOS, see live test 2), check of the pinned goggles-bridge commit, plain messages and a log file.

## Run it (from source)

```bash
bash scripts/fetch_goggles_bridge.sh          # Windows: scripts\fetch_upstreams.ps1
python -m pip install pyusb libusb-package   # libusb-package: libusb for macOS without Homebrew
python orchestrator/bridge_goggles2.py --selfcheck
python orchestrator/bridge_goggles2.py       # then on the goggles: More > DJI Virtual Flight
```

- macOS: a **USB-A to USB-C** cable (or a C to A adapter). With C to C the goggles take the host role and the Mac sees no device. Allow Screen Recording for the terminal.
- Windows: goggles-bridge's own USB transport needs DJI driver 5.0.0.7 (it checks the DLL hash) and an NVIDIA or AMD encoder.
- Logs: `~/Library/Logs/ShramkoGogglesLink` (macOS), `%LOCALAPPDATA%\ShramkoGogglesLink\logs` (Windows).

## Live test 1: Goggles 2 on an Intel Mac (2026-11-30)

| Item | Value |
|---|---|
| Goggles | DJI Goggles 2, firmware 01.11, identity `E3T ZV900 AC` |
| Computer | Intel MacBook Pro (Touch Bar), macOS 26.5.2, no Homebrew |
| Cable | USB-A to USB-C through a USB 2.0 hub (C to C: `ioreg -p IOUSB` showed no device) |
| Capture / encoder | ScreenCaptureKit helper + VideoToolbox, 100 fps target, 20 Mbps (goggles-bridge Mac defaults) |
| Code | devilcg fork, branch `goggles2-virtual-flight` (same goggles-bridge commit and session; USB through the fork's `goggles_usb`) |
| Result | Picture in the goggles, 1080p, smooth to the owner's eye. No freeze seen. |
| Largest frame | **333 KB**, with no frame guard. goggles-bridge reports freezes above about 65 KB on Windows; this run did not freeze. |

Not measured: latency, a reopen of Virtual Flight, a 5 s cable pull. No GoPro at the eyepiece.

## Live test 2: same Mac and goggles, this branch (2026-12-04)

- libusb from the `libusb-package` wheel (no Homebrew). One `2ca3:0020` device seen. Identity `E3T ZV900 AC Dec 24 2024|12:34:04`. Virtual Flight closed at first: the message to open it came, then simulator mode was acknowledged.
- ScreenCaptureKit + VideoToolbox, 100 fps, 20 Mbps. **First keyframes 105 KB and 126 KB** (two runs).
- With the 56 000-byte guard as first written (refuse the frame, drop the session, reconnect), the reconnect sent `0b/1a` again and the goggles answered **`0b/1a` rejected, `d6`**; the run ended. A session must not be rebuilt to recover from one frame.
- Changed after this run: an oversize frame is dropped inside the session and the stream resumes at the next keyframe that fits (no reconnect). At this point the guard was off by default on macOS, because VideoToolbox keyframes of 105 to 333 KB made a 56 KB guard stop the picture. Since live test 4 the guard is on by default on every OS and macOS encodes with libx264 so that keyframes fit (below).

### Open questions for the lead

1. Frame limit on macOS: live tests 1 and 2 show VideoToolbox keyframes of 105 to 333 KB; test 1 displayed them on Goggles 2 fw 01.11 without a freeze. Is the ~65 KB freeze a Windows-driver write effect or the goggles' decoder? Resolved differently after the PR #134 review: the cap stays on everywhere and macOS uses an encoder whose keyframes fit (live test 4).
3. A second `0b/1a` right after a dropped session (cable still in) got `d6`; after a cable pull it was accepted (live test 3). So recover from frame problems inside the session, never by a reconnect.
2. Device-safety rule 2 (identity `00/ff` only before identification): goggles-bridge sends heartbeats first and asks identity after a heartbeat reply. This path keeps upstream's order (N1 in the T4-C plan is still open). A Goggles 3 that is alone on USB gets heartbeats and one identity request, then the run ends.

## Live test 3: after the change (2026-12-04)

Same Mac and goggles, default options of that day (guard off on macOS), ScreenCaptureKit + VideoToolbox, 100 fps target, 20 Mbps.

| Step | Result |
|---|---|
| Picture | READY, **52.3 fps sent**, queue p95 0.2 ms, send p95 4.9 ms, largest frame **260 KB** |
| Stutter or freeze | none seen by the owner |
| Close and reopen Virtual Flight | picture comes back |
| Cable out, then back in | the window asks to open Virtual Flight; after that the picture comes back at once (no `d6`) |

Not measured: latency (no GoPro at the eyepiece). Integra: not at hand.

## After the PR #134 review (2026-12-05)

### Identity without a heartbeat

`scripts/probe_goggles2_mac.py` (branch `goggles2-mac-identity-probe`, built on `main`) sends main's identity template through main's `GuardedTransport` in stage 1 and nothing else, on a device chosen by its USB location (here `20-4.3`) and checked again on every open.

| Goggles screen | Opens | Sent | Reply |
|---|---|---|---|
| Home screen | 1 | 1 identity request (`00/ff`) | `E3T ZV900 AC Dec 24 2024\|12:34:04` |
| Virtual Flight open | 1 | 1 identity request (`00/ff`) | `E3T ZV900 AC Dec 24 2024\|12:34:04` |

Goggles 2 fw 01.11 answers the identity request on a new open with nothing sent before it.

### Frame sizes on macOS (`scripts/mac_frame_sizes.py`, i7-1068NG7, scrolling screenshot 1080p60, 6 s)

| Encoder | Speed | Largest keyframe | Frames over 56 KB |
|---|---|---|---|
| VideoToolbox 20 Mbps (goggles-bridge settings) | 3.9x | 333 KB | 6 (every keyframe) |
| VideoToolbox 8 Mbps | 4.0x | 305 KB | 6 |
| VideoToolbox CBR | refused on this Mac | | |
| libx264 ultrafast, 8 Mbps, 56 KB buffer | 9.9x | 50 KB | 0 |
| libx264 superfast, 8 Mbps, 56 KB buffer | 6.1x | 52 KB | 0 |

Lowering the VideoToolbox bitrate does not make keyframes fit, so with the cap on every keyframe would be dropped. libx264 with its buffer capped at 56 000 bytes (as goggles-bridge caps NVENC) bounds every frame.

### Live test 4: cap on by default, AVFoundation + libx264 (2026-12-05)

Same Mac and goggles, ffmpeg from the `imageio-ffmpeg` wheel (no Homebrew), 100 fps target.

| Setting | Result |
|---|---|
| ultrafast, 8 Mbps | **100 fps sent**, send p95 1.8 ms, largest frame 53-54 KB, no frame dropped by the cap. Moving windows left trails. |
| Cable out and back in (twice) | `[Errno 5] Input/Output Error`, waits for the goggles, picture back each time |
| **superfast, 20 Mbps (default since)** | owner: better picture, no trails when moving windows |

The guard is now on by default on every OS; `--no-frame-guard` keeps the ScreenCaptureKit + VideoToolbox path. Not measured yet: end-to-end latency of libx264 against VideoToolbox.
