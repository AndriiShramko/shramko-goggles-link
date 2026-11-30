# Mac port — handoff notes for Claude Code

Goal: run Shramko Goggles Link on Dean's **M1 Pro Mac** (macOS) with **DJI Goggles 3**, so the Mac
screen (FPV simulator) shows in the goggles. Upstream is Windows-only. Branch: `mac-port`.
Keep explanations short and in plain English; Dean is casual and direct.

## What's done (in this branch)
- `eyepiece-pc/eyepiece_pc.py`: macOS support.
  - Screen grab: `avfoundation` (`Capture screen N:none`, cursor on).
  - Encoders on Mac: `h264_videotoolbox` (Apple hardware) first, then `libx264`.
  - Homebrew ffmpeg paths added.
- `eyepiece-pc/selftest.py`: `--encoder` / `--capture` flags; fixed a crash (missing callbacks)
  and the Windows-only `ffprobe.exe` lookup. Passes with libx264 on Linux.
- `mac/goggles_link_mac.py`: Mac launcher. No Windows driver code (`winpnp.py` not used) —
  macOS talks to the goggles through libusb-1.0, which `goggles_usb.Goggles.open()` already
  supports (`_open_libusb1`). Flow: wait for USB → DUML enable → adb → `deploy_goggles3.deploy` → stream.
- `mac/setup.sh` (brew: ffmpeg, libusb, android-platform-tools; venv with pyusb),
  `mac/selftest_mac.sh` (no goggles needed).

## Tested on the Mac (2026-11-30, M1 Pro, macOS 27.2.1, FFmpeg 9.1)
- setup.sh done (.venv with Python 3.12 + pyusb, libusb backend loads).
- selftest PASS: test pattern + h264_videotoolbox, test pattern + libx264, real screen (avfoundation).
- VideoToolbox output checked: refs=1, no B-frames, AUD before every frame, one slice per frame,
  SPS/PPS before each IDR. So it should suit the goggles' decoder.
- pyusb listed 0 USB devices with nothing plugged in. Watch this on the first `--detect`.

## Not tested yet (needs the goggles)
1. `bash mac/setup.sh`, then `bash mac/selftest_mac.sh`.
   - VideoToolbox options: `-max_ref_frames` needs FFmpeg 6.1+, `-constant_bit_rate` needs
     Apple Silicon + macOS 13+. If ffmpeg rejects an option, drop it and re-run.
   - Check output has 1 ref frame and an AUD per frame (`ffprobe -show_frames work/selftest.h264`).
   - Desktop grab needs Screen Recording permission for Terminal.
2. `./.venv/bin/python mac/goggles_link_mac.py --detect` — read-only, changes nothing.
   - If pyusb can't find libusb: `export DYLD_LIBRARY_PATH=/opt/homebrew/lib`.
   - If macOS claims the interface, may need `dev.detach_kernel_driver(...)` in `Libusb0Link.open`.
3. Full run: `./.venv/bin/python mac/goggles_link_mac.py`. If the goggles get frames but show
   nothing ("blind"), the launcher falls back to libx264 at 60fps by itself. That's the known
   risk: the goggles' decoder is strict (1 ref frame, 1 slice per frame, no B-frames, Annex-B, AUD).
4. Head tracking: forwarded to UDP 4242 (opentrack). Opentrack has a macOS build; check it works.

## Rules carried over from upstream (see docs/warnings.md)
- Never write to `/system` on the goggles. Everything is temporary; reboot the goggles to undo.
- Goggles 3 only. Integra / Goggles 2 not supported.
- License AGPL-3.0: keep it open, keep credits to Andrii Shramko and upstream projects.

## Later
- Proper `--display` choice for multiple screens; maybe ScreenCaptureKit for lower latency.
- Package as a simple `.command` or app once it works.
