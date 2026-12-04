<p align="center">
  <img src="docs/icon.png" width="128" height="128" alt="Goggles Link for Mac icon">
</p>

<h1 align="center">Goggles Link for Mac</h1>

<p align="center">
  Your Mac's screen inside the <b>DJI Goggles 3</b>, over the USB-C cable.<br>
  A native macOS app built on <a href="https://github.com/AndriiShramko/shramko-goggles-link">Shramko Goggles Link</a>.
</p>

<p align="center">
  <img alt="License: AGPL-3.0-or-later" src="https://img.shields.io/badge/license-AGPL--3.0--or--later-blue">
  <img alt="macOS 14 or later" src="https://img.shields.io/badge/macOS-14%2B-black">
  <img alt="Swift 6" src="https://img.shields.io/badge/Swift-6-orange">
</p>

<p align="center">
  <a href="https://ko-fi.com/swissgenfpv"><img alt="Support me on Ko-fi" height="32" src="https://ko-fi.com/img/githubbutton_sm.svg"></a>
</p>

<p align="center">
  <img src="docs/screenshot-dark.png" width="520" alt="The main window of Goggles Link for Mac">
</p>

> **Unofficial.** Not made, tested or supported by DJI. It changes things inside the goggles (see
> [What it does to the goggles](#what-it-does-to-the-goggles)). Use at your own risk, without warranty.

## Features

- **1080p at up to 100 fps** into the goggles, encoded with Apple's hardware encoder (VideoToolbox)
- **Native app**: one window, a menu bar item, start and stop with one click
- **A whole screen or a single window** as the source, captured by the app's own helper (ScreenCaptureKit)
- **Picture framing** for screens that are not 16:9 (ultrawide, MacBook):
  show the whole screen with bars, or let a 16:9 part **fill the goggles** – drag the part in a live preview
- **Zoom** with a movable position
- **Display picker**, test picture, frame rate, encoder and bitrate settings
- **System check** that names what is missing and the command that installs it
- **Clean stop**: the goggles return to the DJI view when you stop, quit, or the app crashes
- **Session log** in `~/Library/Logs/Goggles Link/session.log`
- **No network access**: the app and its helper never connect to the internet

The interface is in English and German and follows the Mac's system language; other languages show English.
Translations are welcome (see [Roadmap](#roadmap)).

## Download

1. Open the [latest release](https://github.com/swissgenfpv/goggles-link-mac/releases/latest) and download
   `Goggles-Link-…-arm64.zip`.
2. Double-click the ZIP and drag **Goggles Link** into your **Applications** folder.
3. Open it. A short tutorial shows how to plug in the goggles.

Nothing else to install: the app brings Python, ffmpeg, libusb and adb with it. It is signed and
notarized by Apple, so macOS opens it without a warning. The download is for Macs with Apple Silicon
(M1 or later); on an Intel Mac, build it yourself (see [Build](#build)).

## Requirements

- macOS 14 or later, Apple Silicon
- DJI Goggles 3 and a USB-C **data** cable, plugged straight into the Mac (no hub)

To **build** the app yourself you also need [Homebrew](https://brew.sh) with:

```bash
brew install libusb
```

```bash
brew install --cask android-platform-tools
```

The build copies libusb and adb from Homebrew into the app, with their licence notices, and builds
ffmpeg from source (`scripts/build_ffmpeg.sh`, a few minutes the first time). It also needs Xcode or the
Command Line Tools.

## Build

Only needed if you want to change the app or run it on a Mac the download does not cover.

```bash
scripts/build_app.sh
```

The script fetches Python (a pinned build from
[python-build-standalone](https://github.com/astral-sh/python-build-standalone), checked against its
SHA-256) and `pyusb` (pure Python, pinned version), verifies the checksums of the receiver files, runs
all tests, builds the app with that Python inside and signs it ad hoc. Result: `dist/Goggles Link.app`.
`--offline` downloads nothing.

An app built this way is not notarized. It runs on the Mac it was built on; macOS asks for the Screen
Recording permission again after every rebuild. `scripts/release.sh` makes the signed, notarized ZIP and
needs your own Developer ID (see the top of that script).

## Use

1. **Quit DJI Assistant 2** and close browser tabs that talk to the goggles (WebUSB). They hold the USB
   connection and the goggles then do not answer.
2. Plug in the cable, **then** switch the goggles on.
3. Open the app, confirm the notes on first start, allow **Screen Recording**.
4. Click **Connect**. Setup takes about 20 seconds; leave the
   goggles' buttons alone meanwhile.
5. Click **Stop** and wait 5–15 seconds: the goggles return to the DJI view.

The source **Test picture** needs no permission and is good for a first try.

## What it does to the goggles

This is not an ordinary display driver. For the goggles to accept a picture over USB, the program reaches
into them:

1. It switches the goggles into the manufacturer's **service mode** (ADB with root). That lasts until the
   goggles are switched off.
2. It relaxes **SELinux** while streaming and restores it on stop.
3. It copies a small **receiver** to `/vendor/natartos`. `/system` is never written. The files stay after a
   restart but only run when the app starts them. Remove them with **⋯ → Remove receiver from the goggles…**.

When in doubt: **switch the goggles off and on again.**

Everything that writes to the goggles is unmodified upstream code with its safety checks (model check,
checksum of every copied file, verified restore). If the app and its helper both die, a watchdog on the
goggles cleans up after about 45 seconds.

## Tested

| What | Result |
|---|---|
| Full run with a real DJI Goggles 3, firmware 01.00.1600, Apple Silicon Mac | works |
| Unit tests, Swift core and Python backend | pass |
| Picture filters against real ffmpeg (3440×1440 → 1920×1080) | pass |
| Own capture helper (`gl-capture`), whole screen and single window, with real goggles | works |
| Finished app with its own Python, ffmpeg, libusb and adb (nothing from Homebrew) | works |
| Frame rate shown in the goggles' picture | not yet tested |

Known risks, from upstream's issue tracker:

- On some goggles with firmware 01.00.1600 the setup fails on a Mac
  ([#71](https://github.com/AndriiShramko/shramko-goggles-link/issues/71),
  [#124](https://github.com/AndriiShramko/shramko-goggles-link/issues/124)).
- After a session DJI Assistant 2 may only see the goggles again after removing the receiver and
  restarting the goggles.

## How it is built

```
app/         Swift package
  Sources/GogglesLinkCore   pure logic: events, state, settings, picture geometry (unit-tested)
  Sources/GogglesLink       SwiftUI app: window, menu bar, process control
  Sources/gl-capture        screen capture helper: ScreenCaptureKit -> VideoToolbox -> H.264 on stdout
backend/     Python helper: calls the upstream core, reports JSON events, frames the picture,
             swaps ffmpeg's screen grab for gl-capture
upstream/    Shramko Goggles Link, unmodified (commit in upstream/UPSTREAM_COMMIT)
scripts/     build_app.sh, make_icon.swift
```

The app starts the helper as a child process and reads one JSON event per line from it. The helper imports
the upstream modules as they are; `upstream.sha256` pins every file the app ships.

To update the core: review the new upstream state, replace `upstream/`, update `UPSTREAM_COMMIT` and
`upstream.sha256`, run `scripts/build_app.sh`.

## Tests

```bash
cd backend && python3 -m unittest discover -s tests
```

```bash
cd app && swift test
```

## Roadmap

- Further translations
- Change framing and zoom while streaming
- Head-tracked panning across a large screen
- Clear message when another program holds the goggles
- Download for Intel Macs

## Contributing

Bug reports and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).
Security issues: see [SECURITY.md](SECURITY.md).

## Licence and credits

[AGPL-3.0-or-later](LICENSE), like the project it builds on. See [NOTICE](NOTICE).

All credit for making the goggles accept a picture goes to **Andrii Shramko** and the contributors of
[Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link), including the macOS
groundwork by deanpayne-rgb, JF-Belanger and jonkers71, and the projects it contains: goggles-bridge
(Ammaar-Alam), toolya/natartos (grom-labs) and Eyepiece (zuim).

## Support

Goggles Link for Mac is free and stays free. If it is useful to you, you can
[buy me a coffee on Ko-fi](https://ko-fi.com/swissgenfpv). The hard part, getting a picture into the
goggles at all, is the work of [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link)
and the projects it builds on; please consider supporting them too.

## Disclaimer

- **Not affiliated with DJI.** This is an independent, unofficial project. It is not made, endorsed,
  tested or supported by SZ DJI Technology Co., Ltd. "DJI" and "DJI Goggles" are trademarks of their owner
  and are used here only to say which device the software works with.
- **No warranty.** The software is provided "as is", without warranty of any kind, as stated in sections 15
  and 16 of the [licence](LICENSE). The authors and contributors are not liable for any damage, data loss,
  broken or bricked devices, or any other harm that comes from using it.
- **You change your goggles at your own risk.** The app switches the goggles into the manufacturer's
  service mode, relaxes a security setting while streaming, and copies files onto them (see
  [What it does to the goggles](#what-it-does-to-the-goggles)). This is outside what the manufacturer
  intends and may affect your warranty or support. Firmware updates can break it at any time.
- **Not for flying.** The picture comes from a computer, with its own delay. Do not use it to pilot an
  aircraft, and do not use it where losing the picture could hurt someone.
- **Your responsibility.** You are responsible for following the laws and rules that apply where you are,
  and the terms of the devices and software you use.
- **Tested on few devices.** It works on the hardware listed under [Tested](#tested). Other firmware
  versions and other goggles may behave differently.
