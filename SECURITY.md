# Security and privacy

Shramko Goggles Link is an independent, unofficial open-source project. It is not made, endorsed, sponsored or supported by DJI. This text is not legal advice.

## Reporting a vulnerability

Please email **zmei116@gmail.com** with **"SECURITY"** in the subject. Do not open a public issue for vulnerabilities. You will get an answer within a few days.

## What this tool changes on the goggles (DJI Goggles 3)

| What | Where | How long it lasts | How to remove |
|---|---|---|---|
| Service mode, USB debugging (ADB) as root | goggles, in memory | until the goggles are powered off | power-cycle the goggles |
| SELinux set to permissive | goggles, in memory | while the program runs: set back to enforcing when it stops and at `--uninstall`; if that cannot be done safely the program prints the recovery steps and it stays until power-off | automatic, else power-cycle the goggles |
| Injected `dji_glasses` service | goggles, in memory | until power-off (unless a later version proves it can switch it off live) | power-cycle the goggles |
| Receiver files | `/vendor/natartos/` and `/data/local/tmp/` | stay until you remove them | `--uninstall` |
| `/system` | - | never touched | - |
| `/vendor` mount | - | remounted read-only after each write | - |
| WinUSB driver on one USB interface (only if no DJI driver is present) | your PC | stays | `--restore-usb` |

`/vendor` on Goggles 3 is not under dm-verity (seen on firmware 1400); other models are refused. Logs stay on your PC in `%LOCALAPPDATA%\ShramkoGogglesLink\logs`.

So the change is not "temporary": the receiver files survive a reboot until you run `--uninstall`.

## Recovery order

1. Power-cycle the goggles (debugging, SELinux and the injected service go away).
2. Run `--uninstall` to remove the receiver files.
3. Reflash the goggles with DJI Assistant 2.
4. Contact DJI support.

## Not verified

Whether a DJI over-the-air update installs normally while our folder is present in `/vendor/natartos/` is unknown. Run `--uninstall` before you update the goggles.

## Built from source

The binaries that run in the goggles are cross-compiled from upstream sources (natartos PR #5) with the Android NDK, see `goggles-mods/build.sh`. Their SHA-256 hashes are in `goggles-mods/dist/SHA256SUMS.txt`. We do not run third parties' prebuilt binaries as root. Using this tool may affect your DJI warranty or account; the risk is yours, see [docs/warnings.md](docs/warnings.md).

## What leaves your computer

- Nothing about your screen or your goggles is sent anywhere by the streaming part. Capture, encoding and the stream to the goggles are local; the head-tracking pose goes only to opentrack on `127.0.0.1`.
- The installer is downloaded from the project's own site (<https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/>). The site's privacy text says what it stores.

## For contributors

- Do not commit build output, captures or local tool paths (see `.gitignore`).
- Do not commit device-unique identifiers (goggles serials, MCU IDs); strip them from logs and captures.
- Run a secret scan before every push.
