# Warnings — what can go wrong, and the risks you accept

An honest list. Read it before you run Shramko Goggles Link on your own goggles.

## Goggles modification risk

- **Temporary root on DJI Goggles 3.** To receive video, the goggles are put into a temporary root state (ADB enabled over the USB cable). It is **reset on reboot** (power the goggles off and on) and nothing is written to `/system`. Still, enabling debugging and running extra code on the goggles **may affect your DJI warranty or your DJI account.** That risk is yours to accept.
- **Never `/system`.** The receiver is placed only in `/vendor/natartos/` and `/data`. Do not modify the deploy steps to write to `/system` — that can brick DJI goggles beyond repair.
- **Built from source.** The goggles binaries in `goggles-mods/dist/` are the original project's build of upstream sources (natartos PR #5), unchanged; their hashes are in `goggles-mods/dist/SHA256SUMS.txt` and `goggles-mods/build.sh` rebuilds them.

## Hardware and software limits

- **DJI Goggles 3 only.** This is the only model supported and verified.
- **A USB-C data cable to the Mac itself.** A charge-only cable or a hub is the usual reason the goggles are not found.
- **Screen Recording permission.** macOS asks for it the first time; without it the picture is black or missing.
- **Exact 1080p / timing.** The goggles' panel has no scaler, and the hardware decoder is strict (one reference frame, no B-frames, an access unit delimiter before each picture). The app only uses an encoder once the goggles really display its frames, and falls back to software x264 otherwise.
- **The native capture helper needs macOS 12.3 or newer**; older systems use the ffmpeg pipeline.

## The app and Gatekeeper

- **An app you build yourself** (`Install.command` or `build_offline_app.command`) is signed only locally. It opens normally on the Mac that built it; copied to another Mac it needs a one-time right-click > Open.
- **A DMG someone gives you** should be signed and notarized (`packaging/macos/notarize_and_dmg.command` does this for the person who builds it). If macOS says it cannot verify the developer, do not bypass that for a file from a stranger: build it from this source instead.

## Unpredictable

DJI firmware updates and macOS updates can break a setup that worked yesterday. If it happens, open an issue with the goggles' firmware version, your macOS version and Mac model, and the log from `~/Library/Logs/ShramkoGogglesLink`.
