# Security and privacy

## Reporting a vulnerability

For this macOS fork, use GitHub's private vulnerability reporting on this repository (Security tab > Report a vulnerability), or open an issue that says only that you have a security report and how to reach you. Problems in the goggles-side receiver or the service-mode method belong upstream as well: see the original project, [AndriiShramko/shramko-goggles-link](https://github.com/AndriiShramko/shramko-goggles-link/blob/main/SECURITY.md).

## What this tool does to the goggles

- **Temporary root only (DJI Goggles 3).** ADB (USB debugging) is enabled on the goggles over the USB cable using a DUML command. This is a *temporary* root: it is **reset as soon as you reboot the goggles** (power off, then on). There is no permanent modification.
- **Never writes to `/system`.** The on-goggles receiver is placed only in `/vendor/natartos/` and `/data`. Writing to `/system` can brick DJI goggles beyond repair, so this tool never does it.
- **Built from source, not blindly executed.** The binaries that run in the goggles are cross-compiled from upstream sources (natartos PR #5) with the Android NDK — see `goggles-mods/build.sh`. Their SHA-256 hashes are in `goggles-mods/dist/SHA256SUMS.txt`. We do not run third parties' prebuilt binaries as root.
- **This may affect your DJI warranty or account.** The risk is yours to accept — see [docs/warnings.md](docs/warnings.md).

## What leaves your computer

- **Nothing about your screen or your goggles is sent anywhere by this tool.** Screen capture, encoding and the USB/TCP stream to the goggles are all local to your Mac; the head-tracking pose is sent only to opentrack on `127.0.0.1`.
- The installer downloads ffmpeg (the `static-ffmpeg` package), libusb (`libusb-package`), PyUSB and PyObjC from PyPI, and adb from Google (`dl.google.com`), once. The self-contained app build downloads the same things at build time and nothing afterwards.

## For contributors

- Do not commit build output, captures or local tool paths (see `.gitignore`).
- Do not commit device-unique identifiers (goggles serials, MCU IDs) — strip them from any logs or captures before adding a file.
- Run a secret scan before every push.
