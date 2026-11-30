# Building and developing

Most people should just [download the DMG](https://github.com/JF-Belanger/shramko-goggles-link-MacOS/releases/latest).
This page is for building the app yourself or working on the code.

## Build the app

You need Apple's Command Line Tools (`xcode-select --install`) and an internet connection for the
build. No Homebrew.

| Goal | Command | Result |
|---|---|---|
| Self-contained app | `bash packaging/macos/build_offline_app.command` | `packaging/macos/dist/Shramko Goggles Link.app`, with Python, ffmpeg, adb and libusb inside |
| Signed, notarized DMG | `bash packaging/macos/notarize_and_dmg.command` | `packaging/macos/dist/ShramkoGogglesLink-<version>.dmg` (needs an Apple Developer ID) |
| Quick local install | `bash Install.command` | the app in `/Applications`, using tools kept in `~/Library/Application Support/ShramkoGogglesLink` |

Details of the first two: [packaging/macos/OFFLINE-BUILD.md](../packaging/macos/OFFLINE-BUILD.md).

An app you build yourself is signed only locally, so macOS treats each build as a new app and asks
for Screen Recording again. If it keeps asking, clear the old record and grant it once more:

```
tccutil reset ScreenCapture io.github.andriishramko.goggleslink.macos
```

## Command line

After `bash Install.command`:

```
~/Library/Application\ Support/ShramkoGogglesLink/venv/bin/python3 shramko_goggles_link_mac.py
```

`--selfcheck` lists what is missing. `--encoder vt_native | h264_videotoolbox | libx264`,
`--fps 60|90|100|120` and `--display 1` choose the pipeline, frame rate and screen.

## Tests and measurements

- `python3 eyepiece-pc/selftest.py` - the sender end to end against a fake receiver; needs only
  ffmpeg. Checks the protocol and that the stream decodes as 1080p with one reference frame and no
  B-frames, which the goggles' decoder requires.
- `bash macos-native/bench.sh` - the capture helper with different encoder settings: frames per
  second, encoder delay and frame size. Run it with something moving on screen.

## How it works

1. `orchestrator/` finds the goggles on USB, turns on their temporary service mode and installs the
   receiver over adb.
2. `macos-native/sgl-capture` captures the screen with ScreenCaptureKit, already scaled to 1080p,
   and encodes it with the Mac's hardware encoder.
3. `eyepiece-pc/` sends each encoded picture to the receiver as soon as it exists and passes head
   tracking on to opentrack.

If the capture helper is unavailable or the goggles do not display its stream, the app falls back
to ffmpeg with the hardware encoder, then to ffmpeg with software x264.

## Layout

```
shramko_goggles_link_gui.py      the app: window + background pipeline
shramko_goggles_link_mac.py      the same pipeline for the command line
Install.command                  quick local install
orchestrator/                    USB and goggles control
  macusb.py                        find the goggles, tell their mode
  goggles_usb.py  duml.py          read the model, turn on service mode
  deploy_goggles3.py               install and start the receiver over adb
eyepiece-pc/                     pipelines, sender, protocol, self-test
macos-native/                    capture helper (Swift), build and bench scripts
macos-app/                       the .app template used by Install.command
packaging/macos/                 self-contained build, signing, notarization, DMG
goggles-mods/                    the on-goggles receiver (prebuilt in dist/)
scripts/                         fetch pinned upstream sources; frame round-trip check
docs/                            warnings, this page, the original project's architecture notes
```

The original project's design notes, which still describe the goggles side and the protocol, are in
[ARCHITECTURE.md](ARCHITECTURE.md).
