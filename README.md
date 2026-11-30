# Shramko Goggles Link for macOS

See your Mac's screen inside **DJI Goggles 3**, over the USB-C cable, with head tracking.
Made for flying FPV simulators in the goggles: no capture card, no HDMI.

### [Download for Mac (DMG)](https://github.com/JF-Belanger/shramko-goggles-link-MacOS/releases/latest)

Signed and notarized by Apple. Nothing else to install. Free and open source.

## Install

1. Download the DMG from the [latest release](https://github.com/JF-Belanger/shramko-goggles-link-MacOS/releases/latest) and open it.
2. Drag **Shramko Goggles Link** into Applications and open it.
3. Connect the Goggles 3 to the Mac with a USB-C data cable, switch them on, and press **Start streaming**.
4. The first time, allow **Screen Recording** when macOS asks (System Settings > Privacy & Security), then quit and reopen the app.

## What you get

One small window:

- whether the goggles are connected and streaming;
- the frame rate the goggles really display, the bitrate, and the delay on the Mac and in the goggles;
- **Start/Stop streaming** and **Disconnect**;
- menus for encoder, frame rate and bitrate. The defaults are the right choice for most people.

Head tracking from the goggles is sent to [opentrack](https://github.com/opentrack/opentrack) on UDP `127.0.0.1:4242`.

## Performance

Measured on an Apple-silicon MacBook Pro with Goggles 3: about **90 frames a second** on the
goggles' display, with roughly 15 ms of delay on the Mac and 5 ms in the goggles.

For the best result in a simulator:

- run the game at **1920x1080**;
- plug the cable into the Mac itself, not a hub;
- if the picture stutters, choose a lower bitrate.

## Good to know

- **DJI Goggles 3 only.**
- The app switches the goggles into a temporary service mode while it runs. Switching the goggles
  off and on puts them back to normal. This is at your own risk and may affect your DJI warranty:
  read [the warnings](docs/warnings.md) first.
- If the app says **"The goggles are not answering"**, switch the goggles off and on. It continues by itself.
- Needs macOS 13 or newer for full speed.

Something not working? [Open an issue](https://github.com/JF-Belanger/shramko-goggles-link-MacOS/issues)
and attach the newest `app-*.log` from `~/Library/Logs/ShramkoGogglesLink`.

## For developers

Building from source, the command-line version, tests and the code layout are in
[docs/BUILDING.md](docs/BUILDING.md).

## Credits and license

This is the macOS version of [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link)
by **Andrii Shramko**, whose project is the Windows version: go there if you are on a PC. The
software that runs on the goggles comes from the projects credited in [NOTICE](NOTICE) and
[THIRD_PARTY.md](THIRD_PARTY.md).

Licensed under [AGPL-3.0-or-later](LICENSE). Not affiliated with DJI.
