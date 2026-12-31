# AGENT_SETUP.md — protocol for an AI coding agent

Use this when a person asks their AI coding agent (Claude Code, Codex, Cursor, …) to "set up Shramko Goggles Link", "run it from source", "put my PC screen on my DJI Goggles 3" or "deploy the goggles receiver".

**Something is broken, or the person wants it different?** Then [docs/your-own-copy.md](docs/your-own-copy.md) is the page: it repairs the program on their own PC. This page only sets it up.

**What this sets up:** a Windows tool that mirrors the PC screen into **DJI Goggles 3** or **DJI Goggles Integra** over USB (1080p, up to 100 fps; head tracking on Goggles 3 only). Goggles 3 and Integra are supported; Goggles 2 is experimental; the N3 is in beta since 1.7.2: the PC screen starts from the window on firmware 01.00.0900; try it on yours and press Report a problem in either case, also when it works. The steps below deploy the receiver and are for **Goggles 3 only**: Integra and Goggles 2 get the picture through their own *More > DJI Virtual Flight* screen, and nothing is installed on them. Most users do **not** need this — the one-click installer at <https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/> already does everything. Run from source only when asked.

## Requirements to check first

- **The list with versions:** [docs/your-own-copy.md → What you need](docs/your-own-copy.md#what-you-need). Git, Python, four Python packages, FFmpeg, adb. The Android NDK is not needed: the files for the goggles are in `goggles-mods/dist/`, with their checksums.
- Another FFmpeg than the one in the list needs `ddagrab` and at least `libx264` (hardware encoders `h264_nvenc` / `h264_amf` / `h264_qsv` are used when the PC has them).
- **No DJI software needed.** The USB link works over DJI's old driver (`libusb0_dji`), DJI's new driver (`libusb0_device`) or Windows' own WinUSB, which the launcher binds itself when the goggles have no driver (`orchestrator/winpnp.py`).
- A real **DJI Goggles 3** connected by USB for the live deploy step.

## Copy-paste prompt for the agent

```
You are setting up "Shramko Goggles Link" (https://github.com/AndriiShramko/shramko-goggles-link),
a Windows tool that mirrors a PC screen / FPV simulator into DJI Goggles 3 over USB with head
tracking. It is AGPL-3.0-or-later. Do the following on this Windows machine and stop at the first
failure, reporting what failed:

1. Clone the repo and enter it:
     git clone https://github.com/AndriiShramko/shramko-goggles-link
     cd shramko-goggles-link

2. Read "What you need" in docs/your-own-copy.md and check each line of it. Ask me before you install
   anything. The Android NDK is not needed.

3. Make an environment inside this folder and install the packages with the versions of that list:
     python -m venv .venv
     .venv\Scripts\python.exe -m pip install <the packages, with their versions>
   Below, "python" is .venv\Scripts\python.exe.

4. Self-test the Windows sender WITHOUT goggles (encode -> loopback receiver -> decode with ffmpeg):
     python -X utf8 eyepiece-pc/selftest.py --source test --frames 300
   Every check must print PASS (1920x1080 H.264, STREAM sent first, keyframe flag == IDR,
   no B-frames). If ffmpeg is not found, set SHRAMKO_FFMPEG to the full path of ffmpeg.exe. If a line
   prints FAIL, run it once more before you believe it.

5. Ask me to plug my DJI Goggles 3 in over USB, then start the program; I press Start in its window:
     python shramko_goggles_link.py
   It detects the model over USB, enables ADB root (until power-off) (DUML over USB, never touches
   /system), pushes and starts the receiver, forwards tcp:42420, and streams the desktop. When it
   reports the goggles' receiver "ready" and rx fps, the monitor is visible inside the goggles.

Never run two goggles-side steps against two devices at once: if another DJI device is plugged in on the same USB ID, stop and ask the person. Put no other files on the goggles than the program does itself (goggles-mods/dist). Never write to
the goggles' /system. Report the sender self-test result and the live rx fps at the end.
```

## Deploy to the goggles (what step 5 does)

`python shramko_goggles_link.py` is the single launcher. Under the hood (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)):

1. `orchestrator/` — detect the model over USB (Goggles 3 = `E3T ZV902`), enable ADB over DUML (temporary root), bring up `adb`, push and inject the receiver (SELinux permissive, `/vendor` only), `adb forward tcp:42420`.
2. `eyepiece-pc/` — the Windows sender: screen capture → NVENC H.264 1080p → Eyepiece protocol over the forwarded TCP port; receives the head pose back and feeds opentrack (UDP 4242).

## Only if you change the receiver itself

Not for a set-up and not for a repair on the PC side. The receiver files in `goggles-mods/dist/` are built by us from source; whoever changes that source needs the Android NDK r26d and the pinned upstream sources: [goggles-mods/README.md](goggles-mods/README.md). A changed receiver is not something to try on a person's goggles: [why](docs/your-own-copy.md#what-you-may-change).

## Uninstall / reset

- **Power-cycle the goggles (power off, then on).** The root, SELinux permissive and the injected process are gone. The files in `/vendor/natartos/` and `/data/local/tmp/` stay until you run `python shramko_goggles_link.py --uninstall`. Nothing is written to `/system`. Full list: [docs/warnings.md](docs/warnings.md).
- To stop streaming without rebooting: close the launcher; the goggles stay rooted until the next power-off.
- On the PC: delete the cloned folder. If the program bound WinUSB to the goggles, undo it with `--restore-usb`. Logs are in `%LOCALAPPDATA%\ShramkoGogglesLink\logs`.

## Safety

- The goggles get root ADB over the USB cable; root lasts until power-off, SELinux is set back to enforcing when the program stops and at `--uninstall` (or the recovery steps are printed), the receiver files in `/vendor/natartos/` and `/data/local/tmp/` stay until `--uninstall`, and `/system` is never written (that can brick the goggles). This may affect your DJI warranty or account — see [docs/warnings.md](docs/warnings.md).
- Only the receiver files of this repository go to the goggles; never run anybody else's binaries there as root.
- Never commit build output, captures or local tool paths. See [SECURITY.md](SECURITY.md).
