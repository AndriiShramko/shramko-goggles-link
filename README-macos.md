# Shramko Goggles Link — macOS port

Mirror your **Mac's** screen into **DJI Goggles 3** over the USB‑C cable, with head tracking
(1080p, up to ~100 fps). This is a macOS port of the original Windows tool
([AndriiShramko/shramko-goggles-link](https://github.com/AndriiShramko/shramko-goggles-link)),
AGPL‑3.0‑or‑later.

It reuses the project's own cross‑platform core unchanged (the Eyepiece TCP protocol, the Annex‑B
splitter, the DUML/ADB‑enable logic, and the on‑goggles receiver in `goggles-mods/dist/`). Only the
parts that were Windows‑specific are replaced:

| Concern | Windows original | macOS port |
|---|---|---|
| Screen capture | `ddagrab` / `gdigrab` | **ScreenCaptureKit** helper (`macos-native/`), or ffmpeg `avfoundation` |
| Video encoder | NVENC / AMF / QSV → x264 | **VideoToolbox** (native low-latency, or via ffmpeg) → x264 |
| USB access | WinUSB / DJI `libusb0` forks via SetupAPI | **libusb‑1.0** via PyUSB — no driver to install |
| Device detection | Plug‑and‑Play (`winpnp.py`) | **`orchestrator/macusb.py`** (libusb + `system_profiler`) |
| `adb` / `ffmpeg` discovery | `.exe` under `C:\…` | Homebrew / Android SDK paths |
| Console launcher | `shramko_goggles_link.py` | **`shramko_goggles_link_mac.py`** |
| App UI | Windows console window | **`shramko_goggles_link_gui.py`** — a native Cocoa (PyObjC) window |
| Logs | `%LOCALAPPDATA%\…\logs` | `~/Library/Logs/ShramkoGogglesLink` |

The Windows files are left intact; `eyepiece-pc/eyepiece_pc.py` and `orchestrator/deploy_goggles3.py`
were made cross‑platform (they still behave exactly as before on Windows).

## The app window

`Shramko Goggles Link.app` opens a small native window (no Terminal): a status line, a "Goggles:
connected / not connected" indicator, a "Streaming: on / off" indicator, the live bitrate and frame
rate, and **Start/Stop streaming** and **Disconnect** buttons. The whole pipeline (find the goggles →
service mode → install receiver → stream) runs behind it and reports back to the window.

## Three ways to get it

1. **Installer (no Homebrew)** — `Install.command`; builds and installs the app locally. Needs
   internet once (pulls ffmpeg/libusb from pip, adb from Google). See `START HERE.txt`.
2. **Offline, self-contained app** — `packaging/macos/build_offline_app.command`, run once on a Mac,
   produces an app with Python, ffmpeg, adb and libusb all bundled inside: no installs, no internet to
   run. See `packaging/macos/OFFLINE-BUILD.md`.
3. **Command line** — run `shramko_goggles_link_mac.py` directly (see below).

## Repository layout (parallels the Windows original)

```
shramko_goggles_link.py          Windows launcher (unchanged)
shramko_goggles_link_mac.py      macOS console launcher
shramko_goggles_link_gui.py      macOS native-window app
Install.command                  macOS installer (no Homebrew)
START HERE.txt                   macOS quick start
README-macos.md                  this file
orchestrator/
  winpnp.py                      Windows device detection (unchanged)
  macusb.py                      macOS device detection
  goggles_usb.py  duml.py  deploy_goggles3.py  _paths.py   (cross-platform)
eyepiece-pc/                     capture + encode + Eyepiece protocol (cross-platform)
macos-native/
  sgl-capture.swift              native capture + encode helper (ScreenCaptureKit + VideoToolbox)
  build.sh                       compiles it (swiftc, from Apple's Command Line Tools)
goggles-mods/dist/               on-goggles receiver (unchanged)
macos-app/                       the .app template the installer assembles
packaging/
  ShramkoGogglesLink-Setup.spec  Windows PyInstaller spec (unchanged)
  macos/
    build_offline_app.command    builds the fully self-contained app
    OFFLINE-BUILD.md             guide for the offline build
docs/  scripts/                  unchanged from upstream
```

## Install (the easy way)

See `START HERE.txt`. In short: open Terminal, type `bash ` and drag `Install.command` in, then press
Return. **No Homebrew needed** — the installer uses the Mac's built-in Python and `curl`, pulls
ffmpeg and libusb from pip wheels (`static-ffmpeg`, `libusb-package`) and adb from Google, straight
into the app's own folder, then builds **Shramko Goggles Link.app** into `/Applications`, signs it
locally and clears the download quarantine — so afterwards it opens with a normal double-click, no
patching. It needs an internet connection this one time. (A ready-made, download-and-run app can't be
shipped: macOS blocks any unsigned app built on another machine — the `-47` error — unless it's
notarized with a paid Apple Developer account; building locally avoids that.)

When the app first runs, allow it to control Terminal (that's where it shows status) and grant
**Screen Recording** to Terminal (System Settings > Privacy & Security > Screen Recording), then open
it again.

## Install / run from the command line

If you'd rather skip the app (still no Homebrew — ffmpeg and libusb come from pip):

```bash
python3 -m venv ~/sgl-venv
~/sgl-venv/bin/pip install pyusb libusb-package static-ffmpeg
~/sgl-venv/bin/python shramko_goggles_link_mac.py            # the normal run
~/sgl-venv/bin/python shramko_goggles_link_mac.py --selfcheck
```

adb still needs to be on your `PATH` (download Google's platform-tools, or just use the installer,
which fetches it). If you do have Homebrew, `brew install ffmpeg libusb android-platform-tools` and a
plain `pip3 install pyusb` work too.

`--selfcheck` prints PASS/FAIL for ffmpeg, adb, pyusb + libusb, and the receiver files. Plug the
Goggles 3 in and switch them on, in any order; the launcher waits and tells you what it sees, enables
the goggles' temporary service mode, installs the Eyepiece receiver, and streams your desktop. When
the goggles report frames on their own display it prints `READY`. Head pose is sent to **opentrack**
on UDP `127.0.0.1:4242`. Power-cycling the goggles returns them to stock.

Useful flags:

```bash
python3 shramko_goggles_link_mac.py --encoder h264_videotoolbox   # try Apple hardware (~100 fps)
python3 shramko_goggles_link_mac.py --display 1                   # capture the second screen
```

If USB access is ever denied (rare on macOS for vendor interfaces), run once with `sudo`, or
unplug/replug the goggles.

## Performance: frame rate and latency (1.3)

Built for flying a simulator, where delay matters more than anything else. What changed from the
straight port:

- **Frames leave the Mac one frame earlier.** A raw H.264 stream has no end-of-picture marker, so the
  original sender could only forward a picture when the next one began. The encoder output is now
  packet-framed (`eyepiece-pc/flvdemux.py`), so each picture is forwarded the moment it is encoded.
  Measured: 16 ms earlier at 50 fps (one frame interval; 17 ms at 60 fps, 10 ms at 100 fps).
- **Native capture + hardware encode** (`macos-native/sgl-capture.swift`, built during install):
  ScreenCaptureKit delivers the screen already scaled to 1080p by the GPU, and VideoToolbox encodes
  it in its low-latency mode (one reference frame, no reordering) at up to 100/120 fps. This replaces
  ffmpeg's screen grabber, which copies the full Retina frame and scales it on the CPU.
- **Leaner ffmpeg paths** (used when the native helper is unavailable): the grabber is asked for
  NV12 with no input buffering, the picture is converted to the encoder's pixel format in the same
  pass as the scaling (it used to be converted twice), and VideoToolbox is asked for a single
  reference frame where the ffmpeg build supports it.
- **Numbers in the window**: frames per second actually displayed by the goggles, bitrate, time a
  frame spends on the Mac (capture to sent; native path) and inside the goggles (received to on the
  display, measured on the goggles' own clock).

The app picks the fastest pipeline the goggles really display, in this order, and falls back by
itself (a pipeline the goggles showed nothing with is remembered and skipped next time):

| Encoder menu | Pipelines tried |
|---|---|
| Automatic | native capture + VideoToolbox, then ffmpeg + VideoToolbox, then ffmpeg + x264 |
| Hardware | the two VideoToolbox pipelines only |
| Software (x264) | ffmpeg + x264 only: the stream verified on Goggles 3 with 1.2 |

Tips that matter as much as the code:

- Run the simulator at **1920x1080** (ideally set the display itself to 1920x1080 while flying):
  no scaling anywhere, and the simulator has less to render.
- On a 60 Hz display the Mac produces 60 new pictures a second whatever the menu says; a 120 Hz
  (ProMotion) display allows 100/120.
- A lower bitrate (25 Mbit/s) means smaller frames to move over USB and decode; try it if the
  goggles report dropped frames.
- Use a cable connection to the Mac itself, and stop other heavy apps while flying.

Command line equivalents: `--encoder vt_native | h264_videotoolbox | libx264`, `--fps 60|90|100|120`.

## What is verified vs. not

- **New in 1.3, verified off-device:** packet framing (measured one frame interval earlier, stream
  still decodes as 1080p, 1 reference frame, no B-frames, on both the x264 and the native record
  path), pipeline selection and fallback, the settings and restart logic of the app.
- **New in 1.3, to be confirmed on a Mac with goggles:** the Swift helper (written against the
  ScreenCaptureKit and VideoToolbox interfaces; it could not be compiled or run where this port was
  made) and whether the goggles display VideoToolbox's streams. If either does not work the app
  falls back to the next pipeline by itself.

- **Verified here (any OS, identical code path):** the whole PC→goggles sender with `libx264` —
  encoder settings, Annex‑B access‑unit splitting, the Eyepiece wire protocol, and keyframe flags.
  A 300‑frame loopback decodes to clean **1920×1080 H.264, 0 B‑frames, 1 reference frame** with every
  keyframe flag matching a real IDR — exactly the constraints the goggles' hardware decoder needs.
- **Should work, not tested on hardware by this port:** `avfoundation` screen capture and the
  `h264_videotoolbox` hardware encoder on a real Mac, and libusb access/DUML enable against live
  Goggles 3. If VideoToolbox's stream isn't accepted by the goggles' decoder (it manages reference
  frames itself, which the goggles are picky about), the launcher automatically falls back to
  `libx264`, which is the verified path — that fallback is built in (`--blind-seconds`).
- The goggles‑side receiver, the DUML ADB‑enable flow, and the deploy steps are the project's own,
  unchanged, and were verified on Goggles 3 by the upstream author.

## Notes / limitations

- Tested target is **DJI Goggles 3**, as upstream. Integra / Goggles 2 are not supported here.
- The hardware pipelines are new in 1.3 and are selected automatically only when the goggles
  display their frames; x264 remains the fallback that 1.2 was verified with.
- macOS keeps no cheap record of USB devices seen in the past, so the “seen before” hints and the
  automatic “close DJI Assistant 2” step from the Windows version are replaced by a plain message
  asking you to close any app holding the goggles.
- This port does not rebuild the on‑goggles binaries; it deploys the committed `goggles-mods/dist/`
  (same as the Windows launcher). To rebuild them from source see `goggles-mods/build.sh`.

Original project, author and license are unchanged — see `README.md`, `THIRD_PARTY.md`, `NOTICE`,
and `LICENSE`. This port keeps the same AGPL‑3.0‑or‑later terms.
