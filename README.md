# Shramko Goggles Link for macOS

Mirror your **Mac's** screen into **DJI Goggles 3** over the USB-C cable, with head tracking: fly an
FPV simulator in the goggles, with no capture card and no HDMI. 1080p, up to 100 fps.

This is a macOS-only fork of [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link)
by Andrii Shramko, which is the **Windows** version: go there if you are on a PC. The goggles side
(receiver, protocol, service-mode steps) is the original project's, unchanged; the Mac side is new.
Free and open source, AGPL-3.0-or-later. Not affiliated with DJI.

## What you get

A small app with one window: whether the goggles are connected and streaming, the frame rate they
actually display, the bitrate, the delay on the Mac and inside the goggles, and **Start/Stop
streaming** and **Disconnect** buttons. Menus choose the encoder, frame rate and bitrate.

Plug in the Goggles 3, switch them on, press Start. The app puts the goggles into a temporary
service mode (gone when you switch them off and on), installs the receiver, and streams the screen.
Head pose is sent to [opentrack](https://github.com/opentrack/opentrack) on UDP `127.0.0.1:4242`.

## Requirements

- **DJI Goggles 3** (the only model supported) and a USB-C **data** cable to the Mac itself.
- macOS 12.3 or newer for the low-latency pipeline (older systems use the ffmpeg pipeline).
- Read [docs/warnings.md](docs/warnings.md) first: this modifies the goggles temporarily, at your own risk.

## Install

Three ways, all described step by step in [`START HERE.txt`](START%20HERE.txt):

1. **Installer, no Homebrew** - `bash Install.command`. Uses the Mac's own Python, downloads ffmpeg,
   libusb and adb into the app's folder, compiles the capture helper, builds the app into
   `/Applications`. Needs the internet once.
2. **Self-contained app** - `bash packaging/macos/build_offline_app.command` packs Python, ffmpeg,
   adb and libusb inside the app, so the Mac that runs it needs nothing installed. See
   [packaging/macos/OFFLINE-BUILD.md](packaging/macos/OFFLINE-BUILD.md).
3. **Signed, notarized DMG** for handing out - `bash packaging/macos/notarize_and_dmg.command`
   (needs an Apple Developer account).

The first time you press Start, allow **Screen Recording** for the app in System Settings > Privacy &
Security, then open it again.

Command line, without the window: `python3 shramko_goggles_link_mac.py` (`--selfcheck` lists what is
missing; `--encoder vt_native | h264_videotoolbox | libx264`, `--fps 60|90|100|120`, `--display 1`).

## Frame rate and latency

Built for flying a simulator, where delay matters more than anything else.

- **Native capture and hardware encoding** (`macos-native/sgl-capture.swift`): ScreenCaptureKit
  delivers the screen already scaled to 1080p by the GPU, and VideoToolbox encodes it in its
  low-latency mode (one reference frame, no reordering).
- **Each picture is forwarded the moment it is encoded.** The encoder output is packet-framed
  (`eyepiece-pc/flvdemux.py`); a raw H.264 stream can only release a picture when the next one
  starts, which costs a whole frame interval (measured: 16 ms at 50 fps).
- **Fallbacks**: ffmpeg's screen grabber with VideoToolbox, then with software x264. The app uses
  the fastest pipeline the goggles really display, and remembers one they showed nothing with.

| Encoder menu | Pipelines tried, in order |
|---|---|
| Automatic | native capture + VideoToolbox, ffmpeg + VideoToolbox, ffmpeg + x264 |
| Hardware | the two VideoToolbox pipelines only |
| Software (x264) | ffmpeg + x264 only |

Tips that matter as much as the code:

- Run the simulator at **1920x1080** (ideally set the display itself to 1920x1080 while flying).
- A 60 Hz display gives 60 new pictures a second whatever the menu says; a 120 Hz display allows 100/120.
- If the goggles report dropped frames, try 25 Mbit/s.

## What is verified

- **On a Mac with Goggles 3:** connecting, service mode, receiver install and streaming with the
  ffmpeg + x264 pipeline (version 1.2 of this fork); the self-contained app build.
- **Without hardware** (`python3 eyepiece-pc/selftest.py`, needs only ffmpeg): the sender end to end -
  protocol, packet framing, keyframe flags, and that the stream decodes as 1080p with one reference
  frame and no B-frames, which is what the goggles' decoder requires.
- **Not yet confirmed on hardware:** the native capture helper and the VideoToolbox pipelines added
  in 1.3. If one does not work on your Mac or goggles the app falls back by itself; please open an
  issue with the log from `~/Library/Logs/ShramkoGogglesLink`.

## Repository layout

```
shramko_goggles_link_gui.py      the app: window + background pipeline
shramko_goggles_link_mac.py      the same pipeline for the command line
Install.command                  installer (no Homebrew)
START HERE.txt                   quick start
orchestrator/                    USB and goggles control
  macusb.py                        find the goggles, tell their mode (libusb)
  goggles_usb.py  duml.py          DUML link: read the model, turn on service mode
  deploy_goggles3.py               install and start the receiver over adb
eyepiece-pc/                     capture, encode and the Eyepiece protocol
  eyepiece_pc.py                   pipelines, sender, head tracking to opentrack
  flvdemux.py                      packet framing of the encoder output
  selftest.py                      loopback test without goggles
macos-native/                    ScreenCaptureKit + VideoToolbox capture helper (Swift)
macos-app/                       the .app template the installer assembles
packaging/macos/                 self-contained app build, signing, notarization, DMG
goggles-mods/                    the on-goggles receiver (prebuilt in dist/, build.sh to rebuild)
scripts/                         fetch the pinned upstream sources; frame round-trip check
docs/                            warnings; architecture notes of the original project
```

## Credits and license

The original Shramko Goggles Link is by **Andrii Shramko**
([AndriiShramko/shramko-goggles-link](https://github.com/AndriiShramko/shramko-goggles-link)).
The goggles-side software and the service-mode method come from the projects listed in
[NOTICE](NOTICE) and [THIRD_PARTY.md](THIRD_PARTY.md) (natartos, Eyepiece, toolya and others).
This fork keeps their authorship and the same license, **AGPL-3.0-or-later** ([LICENSE](LICENSE));
what it changed is in the git history. Security notes: [SECURITY.md](SECURITY.md).
