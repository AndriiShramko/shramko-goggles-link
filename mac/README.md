# Shramko Goggles Link — macOS

Run Shramko Goggles Link on a Mac: mirror your Mac screen into **DJI Goggles 3** over USB and
fly an FPV simulator in the goggles, with head tracking, at ~100 fps / 1080p.

This development branch also offers **experimental DJI Goggles 2 / Integra
video** through stock Virtual Flight. The app detects the model and chooses the
connection. Goggles 3 uses Eyepiece; Goggles 2 / Integra receives USB video without
ADB or installing files on the goggles. Head tracking and automatic idle dimming
are available on the Goggles 3 path only. This integration still needs checking
on real Goggles 2 / Integra; upstream goggles-bridge reports Goggles 2 firmware
01.14 working.

Update, 2026-12-02: the owner confirmed a live picture on Goggles 2 with this Mac
build. Longer sessions, USB reconnection and Integra still need hardware checks.

This is an unofficial **macOS port** of the Windows tool. It reuses the same goggle-side code;
only the computer side is new — screen capture with **AVFoundation** and H.264 encoding with
**Apple VideoToolbox** (falling back to x264).

**Tested:** Apple Silicon Mac (M1 Pro), macOS 15+, DJI Goggles 3 firmware `01.00.1600`.
Intel Macs and other firmwares are likely fine but untested.

> **Goggles 3: temporary root / warranty.** To receive video, Goggles 3 are put into a temporary
> service (ADB) mode. It is **undone by powering the goggles off and on**, and nothing is
> written to their system partition. Even so, enabling debugging and running extra code on the
> goggles **may affect your DJI warranty or account**. That risk is yours to accept.

## Requirements

- Apple Silicon or Intel Mac, macOS 12 or newer
- [Homebrew](https://brew.sh)
- DJI Goggles 3 and a **USB-C data cable** (not a charge-only cable), or Goggles 2 /
  Integra with a **USB-A to USB-C data cable**. If your Mac has only USB-C ports,
  add a USB-C to USB-A adapter. A direct C-to-C cable can put Goggles 2 / Integra
  in the wrong USB role in Virtual Flight.

## Install

```
git clone https://github.com/<your-fork>/shramko-goggles-link.git
cd shramko-goggles-link
bash mac/setup.sh
```

`setup.sh` installs `ffmpeg`, `libusb` and `adb` via Homebrew and creates two small Python
environments: **`.venv`** runs the streamer, **`.venv-gui`** runs the app's dialogs (it must be
a Homebrew framework Python, which the script handles).

The first time you stream your actual desktop, grant **Screen Recording** permission:
System Settings → Privacy & Security → Screen Recording → enable Terminal (or Goggles).

## Use it

1. Plug the goggles into the Mac, **then power them on**.
   For Goggles 2 / Integra, open **More > DJI Virtual Flight** inside the goggles
   and leave that screen open. The app also shows this step after Start.
2. Double-click **`mac/Goggles.app`**. On first launch macOS blocks unsigned apps —
   right-click the app → **Open** → **Open** (just once).
3. The Goggles window opens. On the left is a preview of what the goggles will show; below it
   is a small picture of every display and every open window, plus a test pattern.
   - Click a picture to choose it. A window is streamed even when other windows cover it; it
     must stay on the current desktop and not be minimised.
   - **Zoom** (whole / 1.5× / 2×) applies to whole displays; the preview shows the cut.
   - Press **Start** (or Space). The line under "Goggles" says what is happening: looking for
     the goggles, setting them up, then "The picture is in the goggles." For
     Goggles 2 / Integra it says "Video is being sent. Check the picture in the
     goggles": their stock protocol has no display acknowledgement.
   - Source selection and zoom are locked while streaming or stopping. Other
     source pictures are dimmed, with **Stop to change screen or window** above
     the grid. Press **Stop**, wait for **Start**, choose the source or zoom,
     then press **Start** again. On Goggles 3, Stop restores the normal view
     through the guarded cleanup hook. On Goggles 2 / Integra, leave Virtual
     Flight and reopen it if the next session needs it; the app shows that step.
   - If the streamer ends by itself, a dialog explains the recovery action.
     **Open log** opens the full output in `/tmp/goggles-stream.log`.
   The pictures and the single-window capture come from the native helper
   (`macos-native/sgl-capture`, built by `setup.sh`; pictures need macOS 14 or newer). The app
   needs the **Screen Recording** permission for them; without it only "My screen" (the main
   display) and the test pattern are offered.

Goggles 3 needs receiver setup at the start; stopping restores its normal
services before the next start. Goggles 2 / Integra needs only Virtual Flight.
Both paths keep the display picker, window capture, zoom and test pattern.

To keep the app handy, drag `Goggles.app` to your Applications folder or Dock.

### Command line

```
.venv/bin/python mac/goggles_link_mac.py                  # stream your screen
.venv/bin/python mac/goggles_link_mac.py --detect         # read-only check, changes nothing
.venv/bin/python mac/goggles_link_mac.py --source test --zoom 1.5
macos-native/sgl-capture --list                           # displays and windows, with their IDs
.venv/bin/python mac/goggles_link_mac.py --window 1234    # stream one window
.venv/bin/python mac/goggles_link_mac.py --capture sck --display 1   # second display
.venv/bin/python mac/goggles_link_mac.py --goggles Goggles2-USBNAME # choose one pair
```

## Troubleshooting

- **No goggles detected / not on USB** — use a *data* cable, plug in *then* power on, try a
  different port, avoid hubs. On Apple Silicon, approve the USB accessory if macOS asks.
- **Frozen image in the goggles** — click **Stop** (or quit the app); it tells the goggles to
  restore their normal UI on the Goggles 3 path. For Goggles 2 / Integra, leave
  Virtual Flight. If needed, power the goggles off and on.
- **Goggles 2 / Integra waits for Virtual Flight** — open More > DJI Virtual
  Flight. If it is already open after a previous stream, leave it and open it
  again. Use an A-to-C cable with an adapter rather than a direct C-to-C cable.
- **Several goggles connected** — Goggles 3 is preferred automatically. To use
  another pair, unplug the others or use `--goggles <USB name>` in the CLI.
  Ambiguous pairs are refused instead of choosing the first USB device.
- **The app seems to do nothing on launch** — check `/tmp/goggles-menubar.log`; the app's own
  errors land there.
- **"unidentified developer"** — right-click `Goggles.app` → **Open** → **Open** (first launch
  only; the app is unsigned).
- **Different firmware** — the service-mode enable is proven on `01.00.1400` and `01.00.1600`;
  other firmwares fall back to a SELinux-address search and may need attention.
- **OLED care** — Goggles 3 use OLED panels, so avoid leaving a static frozen frame up for a
  long time. Stopping the stream blanks them back to normal.

## How it works

`mac/goggles_link_mac.py` identifies the selected goggles before starting ADB.
Goggles 3 enables service mode, deploys Eyepiece and streams over forwarded TCP.
Goggles 2 / Integra uses `orchestrator/bridge_goggles2.py` and the stock Virtual
Flight USB protocol. `eyepiece-pc/eyepiece_pc.py` supplies the common capture and
encoding; the native helper captures displays or individual windows. The stock
path checks every frame against a 56,000-byte limit and waits for a new keyframe
after a drop. On USB loss it waits for the same selected goggles to return.

The native Mac stock-video path targets **40 Mbit/s and 100 fps**. A single
frame clock encodes the latest captured image; a slower display or simulator
can supply fewer distinct pictures, so repeated pictures fill the remaining
ticks. Hardware load and frame retries can reduce the actual rate.

Each frame is measured before it leaves the native encoder. Pictures that fit
are passed through. An oversized picture is encoded again from the same raw
pixels at stronger compression, as a verified IDR so that subsequent H.264
references stay valid. Other pictures do not inherit a permanent low-quality
floor. A token budget also bounds average encoded data to the target rate.
For exceptionally complex noise that still exceeds the limit at maximum QP,
only that picture is softened and re-encoded at the same 1920x1080 dimensions.
The Python sender independently checks the 56,000-byte limit again.

This mode requires VideoToolbox per-frame QP support (verified on this Mac).
The Goggles 3 path retains its existing encoder and capture scheduling.
Errors show a short explanation; **Open log** opens diagnostic details.
If macOS interrupts window capture, the app tries to reconnect to that window
twice within the same USB session. If the window is gone, choose another source.

For the no-goggles check that the Mac can capture and encode a goggle-ready stream:

```
bash mac/selftest_mac.sh
python3 macos-native/selftest_budget.py  # synthetic source, no screen or goggles
```

License: **AGPL-3.0-or-later**, same as upstream. Mac port contributed by the community.
