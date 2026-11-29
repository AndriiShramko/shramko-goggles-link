# Status

Updated: 2026-11-29, version 1.1.0.

## In short

**Works today on DJI Goggles 3:** the PC screen shows inside the goggles over the USB cable, 1080p, about 100 frames per second on a graphics-card encoder (60 on the processor), with head tracking forwarded to opentrack. One file, `ShramkoGogglesLink-Setup.exe`, does everything and needs nothing else installed.

- Download (e-mail gate): https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/
- 35 s demo: https://youtu.be/kaMC9F0RkKg

**DJI Goggles Integra / Goggles 2:** the path is designed (see [ARCHITECTURE.md](ARCHITECTURE.md)) but not built or tested yet.

## Why 1.1.0 exists

Version 1.0 was tested on one PC only and failed on others. Three causes, each reproduced before it was fixed:

| Cause | What 1.0 did | 1.1.0 |
|---|---|---|
| DJI Assistant 2 was open. It keeps the goggles' control interface to itself | `no DUML pipe answered` | closes DJI Assistant 2 and goes on |
| DJI Assistant 2 from August 2023 on installs a renamed USB driver: `libusb0_device.dll`, not `libusb0_dji.dll` | "DJI Assistant 2 is not installed" although it was | uses whichever driver sits on the interface: old DJI, new DJI, stock libusb-win32 or WinUSB |
| No NVIDIA card | ffmpeg stopped, the window closed without a word | tries NVIDIA, AMD, Intel, then the processor; says what it chose |

Also new: no DJI software is needed at all (Windows' own WinUSB driver is bound on the first run, one Windows confirmation); the program waits for the goggles instead of quitting; it says READY only after the goggles report frames on their display; capture restarts after a resolution change; every run leaves a log in `%LOCALAPPDATA%\ShramkoGogglesLink\logs`.

## Tested 2026-11-29

Every row ran from stock goggles (freshly rebooted, service mode off) to the goggles' own report of frames on the display. PC: Windows 10 22H2, RTX 4090; goggles: DJI Goggles 3, firmware 01.00.1400. "Exe" is the published single file.

| State of the PC | Run | Result |
|---|---|---|
| Old DJI driver 4.8.13 (`libusb0_dji`), DJI Assistant 2.1.18 open | source | Assistant closed, picture, 3 344 frames shown in 60 s |
| New DJI driver 5.0.0.7 (`libusb0_device`), DJI Assistant 2.1.42 open | source | Assistant closed, picture, 3 427 frames |
| Only the new DJI driver, no `libusb0_dji.dll` (a PC that got DJI Assistant 2 recently) | exe 1.0 | fails: "DJI Assistant 2 is not installed" |
| Same | exe 1.1.0 | picture, 4 643 frames |
| No DJI driver at all, control interface without a driver | exe 1.1.0, started by double-click | Windows confirmation, WinUSB bound, picture |
| WinUSB on the control interface (as after Zadig) | source | picture, 3 142 frames |
| Encoder forced to the processor (`libx264`, as on a PC without a hardware encoder) | source and exe | picture at 60 fps, 0 frames dropped by the goggles |
| Screen grabber forced to GDI | source | picture |
| Temp folder with Cyrillic, Polish letters and a space | exe 1.1.0 | picture |
| Firmware address search forced (as on a firmware not in the table) | source | address found, picture |
| `--restore-usb` after a WinUSB bind | exe 1.1.0 | interface back on the DJI driver |

The picture itself, not only the counters: `scripts/roundtrip_frame.py` sends test frames and reads the decoded picture back from the goggles. Both NVIDIA and x264 frames (17 slices each) come back complete and correct.

## Not tested, said plainly

- AMD (`h264_amf`) and Intel (`h264_qsv`) encoders: built in, never run on real AMD or Intel hardware. If one fails to start or the goggles show nothing with it, the program moves on to the next encoder by itself.
- A second physical PC. The other-PC states above were produced on one machine by installing and removing the real driver packages.
- Other goggles firmware than 01.00.1400. For unknown firmware the SELinux address is searched for; the search finds the right address on 01.00.1400.
- Windows 11 and Windows 10 older than 2004.

## What changes on the PC and on the goggles

PC: nothing is installed. On a PC where the goggles' control interface has no driver, Windows' in-box WinUSB driver is assigned to that one interface. `ShramkoGogglesLink-Setup.exe --restore-usb` undoes it; installing DJI Assistant 2 later also takes the interface back.

Goggles: service mode (ADB, root) and SELinux permissive last until the goggles are switched off. The receiver files are copied to `/vendor/natartos/` (the `/system` partition is never written); they stay there after a reboot but are only started by this program.

## Not yet

1. Integra / Goggles 2 path (goggles-bridge).
2. Latency measured end to end (not measured; do not quote a number).
3. macOS, Linux.
4. Code signing of the installer (Windows SmartScreen shows "unknown publisher": More info, Run anyway).

## Build

- Goggles side: `bash goggles-mods/build.sh` (unmodified natartos PR #5 sources, pinned in `scripts/fetch_upstreams.ps1`).
- Installer: `powershell -ExecutionPolicy Bypass -File scripts\build_onefile.ps1` (PyInstaller, spec in `packaging/`).
- From source: `python shramko_goggles_link.py`.
