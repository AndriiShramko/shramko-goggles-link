# Security and privacy

## Reporting a vulnerability

Please email **zmei116@gmail.com** with **"SECURITY"** in the subject. Do not open a public issue for vulnerabilities. You will get an answer within a few days.

## What this tool does to the goggles

- **Temporary root only (DJI Goggles 3).** ADB (USB debugging) is enabled on the goggles over the USB cable using a DUML command. This is a *temporary* root: it is **reset as soon as you reboot the goggles** (power off, then on). There is no permanent modification.
- **Never writes to `/system`.** The on-goggles receiver is placed only in `/vendor/natartos/` and `/data`. Writing to `/system` can brick DJI goggles beyond repair, so this tool never does it.
- **Built from source, not blindly executed.** The binaries that run in the goggles are cross-compiled from upstream sources (natartos PR #5) with the Android NDK — see `goggles-mods/build.sh`. Their SHA-256 hashes are in `goggles-mods/dist/SHA256SUMS.txt`. We do not run third parties' prebuilt binaries as root.
- **This may affect your DJI warranty or account.** The risk is yours to accept — see [docs/warnings.md](docs/warnings.md).

## What leaves your computer

- **Nothing about your screen or your goggles is sent anywhere by this tool.** Screen capture, encoding and the USB/TCP stream to the goggles are all local to your PC; the head-tracking pose is sent only to opentrack on `127.0.0.1`.
- The prebuilt installer is downloaded from the project's own site (<https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/>) behind an email form you fill in yourself.

## For contributors

- Do not commit build output, captures or local tool paths (see `.gitignore`: `work/`, `dist/` except `goggles-mods/dist/`, `_upstream/`, `platform-tools/`, `*.h264`, `*.mp4`).
- Do not commit device-unique identifiers (goggles serials, MCU IDs) — strip them from any logs or captures before adding a file.
- Run a secret scan before every push.
