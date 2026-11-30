# Warnings — what can go wrong, and the risks you accept

An honest list. Read it before you run Shramko Goggles Link on your own goggles.

## Goggles modification risk

- **Temporary root on DJI Goggles 3.** To receive video, the goggles are put into a temporary root state (ADB enabled over the USB cable). It is **reset on reboot** (power the goggles off and on) and nothing is written to `/system`. Still, enabling debugging and running extra code on the goggles **may affect your DJI warranty or your DJI account.** That risk is yours to accept.
- **Never `/system`.** The receiver is placed only in `/vendor/natartos/` and `/data`. Do not modify the deploy steps to write to `/system` — that can brick DJI goggles beyond repair.
- **Build from source.** The goggles binaries are cross-compiled from upstream sources (natartos PR #5), not taken from a stranger's prebuilt download. Check `goggles-mods/dist/SHA256SUMS.txt`.

## Hardware and software limits

- **DJI Goggles 3 is the only model verified live by this project.** The **DJI Goggles Integra / Goggles 2** path (v1.3.0) is built on goggles-bridge and passes an offline simulation, but has **not been run on real goggles by this project** yet. It changes nothing on the goggles (stock firmware, Virtual Flight mode), so the risk is that it does not work, not that it harms them.
- **macOS is experimental.** `scripts/run_mac.command` runs both paths on a Mac (libusb-1.0, AVFoundation / ScreenCaptureKit, VideoToolbox), but nothing has been run on real goggles from a Mac by this project yet. Use a USB-A to USB-C cable.
- **Encoder.** Goggles 3: NVIDIA, AMD, Intel or the processor. Goggles 2 / Integra: **NVIDIA or AMD only** (goggles-bridge's tested encoder settings), and **no head tracking**.
- **DJI Assistant 2 required.** It installs the DJI USB driver (`libusb0_dji.dll`) that this tool talks to. Without it the goggles are not reachable over USB. No Zadig / manual driver swap is needed or wanted.
- **Exact 1080p / timing.** The goggles' panel has no scaler, and the hardware decoder is strict (one reference frame, one slice per frame, Annex-B). Non-standard encoder settings will stutter or fail on the goggles.

## The installer and Windows SmartScreen

- **The installer is not code-signed.** When you run the installer (`ShramkoGogglesLink-Setup-<version>.exe`), Windows SmartScreen may show a blue **"Windows protected your PC — unknown publisher"** notice. To continue: **More info → Run anyway.**
- **Verify what you downloaded.** Check the installer's **SHA-256** against the value published on the download page before running it: `certutil -hashfile ShramkoGogglesLink-Setup-1.2.0.exe SHA256` (Windows) or `sha256sum` (Git Bash). If the hash does not match, do not run it.
- The installer is distributed only from the project's own site (<https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/>), not as a GitHub release.

## Unpredictable

DJI firmware updates, driver updates, antivirus software flagging an unsigned installer, and GPU/NVENC driver changes can all break a setup that worked yesterday. If it happens, open an issue with the goggles model, firmware version, GPU, and the launcher's log.
