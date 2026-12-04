# DJI Goggles 2 / Integra: experimental path and live test report

Lane: Goggles 2 / Integra (devilcg), see [CONTRIBUTING.md](../../../CONTRIBUTING.md). Code: [`orchestrator/bridge_goggles2.py`](../../../orchestrator/bridge_goggles2.py), offline check: [`scripts/simulate_goggles2.py`](../../../scripts/simulate_goggles2.py).

Experimental. Not in the installer, not in the launcher (`shramko_goggles_link.py` is unchanged), nothing on the site or in the README.

## How it works

- The goggles take a PC picture in their own menu **More > DJI Virtual Flight** over the vendor USB interface MI_04 (`2ca3:0020`). Stock firmware, no root, no service mode, nothing written to the goggles.
- Protocol, session and encoder settings: [goggles-bridge](https://github.com/Ammaar-Alam/goggles-bridge) (GPL-3.0) at the pinned commit `b307f4d`, used as a dependency. Handshake heartbeat `00/00`, identity `00/ff`, simulator mode `0b/1a`, video `0b/53`.
- Added here: one `2ca3:0020` device at a time (Goggles 3 shares that id), identity must be `E3T ZV900` / `E3T ZV901` before the simulator command (goggles-bridge's session refuses anything else), a 56 000-byte frame guard on every OS (goggles-bridge applies it to Windows captures only), check of the pinned goggles-bridge commit, plain messages and a log file.

## Run it (from source)

```bash
bash scripts/fetch_goggles_bridge.sh          # Windows: scripts\fetch_upstreams.ps1
python -m pip install pyusb                  # macOS also needs libusb (brew install libusb, or the libusb-package wheel)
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

### What changed since that run (needs live test 2)

- USB now goes through goggles-bridge's own `ControlUsb` (libusb-1.0 on macOS), not the fork's `goggles_usb`.
- The 56 000-byte frame guard is **on by default**. With the 333 KB frames above, the guard would refuse frames and stop after three in 10 s with a bitrate hint. `--no-frame-guard` reproduces live test 1.

### Open questions for the lead

1. Frame limit on macOS: live test 1 showed 333 KB frames on Goggles 2 fw 01.11 without a freeze. Keep 56 000 bytes on every OS, or a Mac-specific limit after more live runs?
2. Device-safety rule 2 (identity `00/ff` only before identification): goggles-bridge sends heartbeats first and asks identity after a heartbeat reply. This path keeps upstream's order (N1 in the T4-C plan is still open). A Goggles 3 that is alone on USB gets heartbeats and one identity request, then the run ends.

## Live test 2 (to do)

Owner scenario, both with and without `--no-frame-guard`: power on, `--selfcheck`, open More > DJI Virtual Flight, 60 s picture, reopen Virtual Flight once, pull the cable for 5 s and plug it back, note the largest frame and any freeze. Integra: same, if one is at hand.
