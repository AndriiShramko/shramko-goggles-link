# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/).

## Part of Shramko Goggles Link

The app now lives in the Shramko Goggles Link repository, runs its core and carries its version; what changes from here on
is on its [releases page](https://github.com/AndriiShramko/shramko-goggles-link/releases). The versions below are the app's own releases by swissgenfpv.

## [1.2.0] – 2026-12-04

First public download: a signed, notarized app that needs nothing else installed.

### Added
- Own screen capture (`gl-capture`: ScreenCaptureKit and Apple's hardware encoder) in place of ffmpeg for
  screen grabs. Confirmed with real goggles; the sender falls back to x264 through ffmpeg if its
  probe of the helper fails.
- Source "Window": show a single window instead of a whole screen.
- "Show frame rate in the goggles" (advanced settings): the helper writes the rate of sent pictures into
  the top left corner of the picture. Not yet confirmed with real goggles.
- A short tutorial at the first start on how to plug in the goggles, with a live "connected" line.
  It opens again from the ⋯ menu.
- "Support the project…" in the ⋯ menu, a Ko-fi button in the README and a sponsor link for GitHub.
- Status light on the app icon in the window: green while goggles are connected, red while not.

### Changed
- Python is inside the app (CPython 3.13 from python-build-standalone, pinned by SHA-256): no
  `brew install python` any more.
- libusb and adb are inside the app too (copies from Homebrew on the build Mac, with their notices).
- ffmpeg is inside the app, built from source with x264 (`scripts/build_ffmpeg.sh`). The finished app
  needs nothing from Homebrew any more.
- `scripts/release.sh` makes a signed, notarized ZIP for people who do not build.
- New window layout: one card with the goggles' picture, settings as chips, rarely used settings in a
  popover, warm background and a serif headline.
- The start button is called "Connect".

### Fixed
- The capture helper no longer aborts when the source is a single window (`CGS_REQUIRE_INIT`); the
  sender had fallen back to the whole screen through ffmpeg.
- Long translated labels no longer squeeze the settings.
- The window no longer jumps while the status text changes during setup.

## [1.1.0] – 2026-12-04

### Added
- English interface; German as a translation. The language follows the Mac's system language, other languages
  show English.
- Picture framing: "whole screen" or "fill the goggles" (a 16:9 part of the screen, no bars), with a
  preview that can be dragged and position sliders.
- The zoomed part can be moved instead of always being the centre.
- Session log in `~/Library/Logs/Goggles Link/session.log`.
- Own app icon.

### Changed
- Refreshed window: status tile and badge, grouped settings, larger start button, live numbers as tiles.

### Fixed
- The helper no longer aborts on stop while the app still holds its pipe.
- Stop cannot be sent twice; quitting waits for the goggles to return to the DJI view.

## [1.0.0] – 2026-12-04

### Added
- Native macOS app (window and menu bar) around Shramko Goggles Link 1.4.0.
- System check, consent screen, display picker, zoom, frame rate, encoder and bitrate settings.
- Checked stop on quit, crash and lost connection.
