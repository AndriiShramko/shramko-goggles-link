# Status

Updated: 2026-11-29.

## In short

**Works today on DJI Goggles 3:** the PC screen shows inside the goggles over the USB cable, about 100 frames per second at 1080p, with head tracking forwarded to opentrack. One file, `ShramkoGogglesLink-Setup.exe`, does everything: finds the goggles on USB, turns on their service mode (temporary root), installs the receiver and streams the desktop.

- Download (e-mail gate): https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/
- 35 s demo: https://youtu.be/kaMC9F0RkKg

**DJI Goggles Integra / Goggles 2:** the path is designed (see [ARCHITECTURE.md](ARCHITECTURE.md)) but not built or tested yet.

## Tested 2026-11-29 with the single file

| Check | Result |
|---|---|
| Freshly booted DJI Goggles 3 (fw 01.00.1400), stock: no ADB, SELinux enforcing | the installer turned on ADB over DUML (`cmd_id 0x64`), made SELinux permissive (seen by the kernel after ~1 s), installed the receiver, injected the loader into `dji_glasses`, started the bridge |
| Stream, measured on the goggles | rx ~100 fps at ~40 Mbit/s; display pushed 16 200 frames, 0 display drops; 273 frames dropped and 11 display errors in the first seconds (before the first keyframe), constant afterwards |
| Head tracking | ~100 Hz from the goggles (1002 packets / 10 s, 0 rejected), sent to opentrack (UDP 4242) |
| Clean Windows (Windows Sandbox: no Python, no network, no GPU, no DJI Assistant 2) | the file runs; bundled ffmpeg and adb pass the self-check; without DJI Assistant 2 it says so in plain words, with the download link, and the window stays open |
| PC used for the live test | Windows 10, NVIDIA RTX 4090 |

Self-check: `ShramkoGogglesLink-Setup.exe --selfcheck` prints one PASS/FAIL line per prerequisite (ffmpeg with NVENC and ddagrab, adb, DJI USB driver `libusb0_dji.dll`, goggles on USB).

## Fixed in this round

- **SELinux step on freshly booted goggles.** The kernel byte was cleared through `/dev/mem`, but the kernel kept reading its cached copy for a moment, so the one-shot check failed although the write had landed. Now the launcher checks first, writes once and polls (with a little memory traffic between polls) for up to 30 s.
- **Errors are readable.** A missing DJI Assistant 2, goggles not on USB or any other failure prints what to do next; when the file was double-clicked, the window waits for Enter instead of closing.
- **Output.** Text from the goggles' log is printed as UTF-8, one line at a time, so a redirected log no longer stops the head-tracking reader.
- **No leftovers.** On exit the adb server started from the installer's temporary folder is stopped, so Windows can remove that folder.

## What changes on the goggles

The service mode (ADB, root) and SELinux permissive last until the goggles are switched off. After a reboot the goggles came back with ADB off, as before. The receiver files are copied to `/vendor/natartos/` (the `/system` partition is never written); they stay there after a reboot but are only started by this program.

## Not yet

1. Integra / Goggles 2 path (goggles-bridge).
2. Latency measured end to end (not measured; do not quote a number).
3. AMD / Intel graphics (needs NVENC today), macOS, Linux.
4. Code signing of the installer (Windows SmartScreen shows "unknown publisher").

## Build

- Goggles side: `bash goggles-mods/build.sh` (unmodified natartos PR #5 sources, pinned in `scripts/fetch_upstreams.ps1`).
- Installer: `powershell -ExecutionPolicy Bypass -File scripts\build_onefile.ps1` (PyInstaller, spec in `packaging/`).
- From source: `python shramko_goggles_link.py`.
