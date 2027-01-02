# Shramko Goggles Link — macOS

Run Shramko Goggles Link on a Mac: mirror your Mac screen into **DJI Goggles 3** over USB and
fly an FPV simulator in the goggles, with head tracking, at ~100 fps / 1080p.

This is an unofficial **macOS port** of the Windows tool. It reuses the same goggle-side code;
only the computer side is new — screen capture with **AVFoundation** and H.264 encoding with
**Apple VideoToolbox** (falling back to x264).

**Tested:** Apple Silicon Mac (M1 Pro), macOS 15+, DJI Goggles 3 firmware `01.00.1600`.
Intel Macs and other firmwares are likely fine but untested.

> **Temporary root / warranty.** To receive video, the goggles are put into a temporary
> service (ADB) mode. It is **undone by powering the goggles off and on**, and nothing is
> written to their system partition. Even so, enabling debugging and running extra code on the
> goggles **may affect your DJI warranty or account**. That risk is yours to accept.

**Prefer an app with a window?** [`mac-app/`](../mac-app/README.md): the Mac app by swissgenfpv, with the same core.

## Requirements

- Apple Silicon or Intel Mac, macOS 12 or newer
- [Homebrew](https://brew.sh)
- DJI Goggles 3 and a **USB-C data cable** (not a charge-only cable)

## Install

```
git clone https://github.com/<your-fork>/shramko-goggles-link.git
cd shramko-goggles-link
bash mac/setup.sh
```

`setup.sh` installs `ffmpeg`, `libusb` and `adb` via Homebrew and creates two small Python
environments: **`.venv`** runs the streamer, **`.venv-gui`** runs the app's dialogs (it must be
a Homebrew framework Python, which the script handles).

The launcher's FFmpeg VideoToolbox encoder needs FFmpeg 6.1 or newer for `-max_ref_frames`.
With an older FFmpeg, leave encoder selection automatic for the x264 fallback, or update FFmpeg
before forcing `--encoder h264_videotoolbox`.

The first time you stream your actual desktop, grant **Screen Recording** permission:
System Settings → Privacy & Security → Screen Recording → enable Terminal (or Goggles).

## Before the first start: one setting on the goggles

One of these two must be on, or the goggles are on USB and never answer the Mac:

- **OTG Wired Connection to Computer** (on the goggles: *Settings → About*, near the end of the list), or
- **Wireless Streaming**, with the goggles joined to a Wi-Fi network.

Set it with the USB cable unplugged: DJI greys the OTG setting out while the cable is in. The goggles keep it when they
are switched off. An owner found this on Goggles 3 with firmware `01.00.1600` ([#154](https://github.com/AndriiShramko/shramko-goggles-link/issues/154)):
with both off nothing came for days, with one of them on everything started. We have not checked it on our own goggles.

**DJI Goggles N3?** They get the picture from Windows today; the way from a Mac is still being worked on
([#7](https://github.com/AndriiShramko/shramko-goggles-link/issues/7)).

## Use it

1. Plug the goggles into the Mac, **then power them on**.
2. Double-click **`mac/Goggles.app`**. On first launch macOS blocks unsigned apps —
   right-click the app → **Open** → **Open** (just once).
3. A dialog checks for the goggles:
   - **Goggles connected** → choose **My screen** or **Test pattern**.
   - **No goggles detected** → plug in / power on, then **Check again**.
4. While streaming, a dialog offers **Stop**, **Zoom** (whole screen / 1.5× / 2×) and
   **Restart**. **Stop** runs the full receiver cleanup: bridge, stock UI, watchdog,
   `/vendor` state and SELinux. Zoom and Restart use a soft stop to reconnect quickly.

The first start of a session takes about 10 seconds to set the goggles up; after that,
start/stop and zoom reconnect in a second or two.

To keep the app handy, drag `Goggles.app` to your Applications folder or Dock.

### Command line

```
.venv/bin/python mac/goggles_link_mac.py                  # stream your screen
.venv/bin/python mac/goggles_link_mac.py --detect         # read-only check, changes nothing
.venv/bin/python mac/goggles_link_mac.py --stop-receiver  # checked full cleanup without starting a stream
.venv/bin/python mac/goggles_link_mac.py --source test --zoom 1.5
.venv/bin/python mac/goggles_link_mac.py --uninstall      # remove the receiver files from the goggles, no stream
```

## Remove our files from the goggles

In the [Mac app](../mac-app/README.md#remove-our-files-from-the-goggles) it is one menu item. From the Terminal:

1. Stop the picture and close the app, so that only one copy runs. Quit DJI Assistant 2.
2. Plug the goggles into the Mac, then switch them on.
3. In the folder of this repository, after `bash mac/setup.sh`, run
   `.venv/bin/python mac/goggles_link_mac.py --uninstall`
4. Wait for "Uninstall finished: the receiver files were removed from the goggles." Leave the cable in until then.
5. Switch the goggles off and on. That ends service mode.

It removes the files of this program and nothing of other programs. If it stops with another message, the files may still be
there: switch the goggles off and on and run it again. Up to 1.8.6 this launcher did not know `--uninstall` and set the
goggles up for a picture instead ([#436](https://github.com/AndriiShramko/shramko-goggles-link/issues/436)), so an older copy
or package cannot do it.

## Troubleshooting

- **The goggles are on USB but never answer**: see [the setting on the goggles](#before-the-first-start-one-setting-on-the-goggles).
- **No goggles detected / not on USB** — use a *data* cable, plug in *then* power on, try a
  different port, avoid hubs. On Apple Silicon, approve the USB accessory if macOS asks.
- **Frozen image in the goggles** — click **Stop** (or quit the app); it tells the goggles to
  repaint their normal UI. If ADB is already gone, power the goggles off and on.
- **The app seems to do nothing on launch** — it's dialog-driven (no window or menu-bar icon);
  a dialog appears a moment after launch. If in doubt, check `/tmp/goggles-menubar.log`.
- **"unidentified developer"** — right-click `Goggles.app` → **Open** → **Open** (first launch
  only; the app is unsigned).
- **Different firmware** — the service-mode enable is proven on `01.00.1400` and `01.00.1600`;
  other firmwares fall back to a SELinux-address search and may need attention.
- **OLED care** — Goggles 3 use OLED panels, so avoid leaving a static frozen frame up for a
  long time. Stopping the stream blanks them back to normal.

## How it works

`mac/goggles_link_mac.py` waits for the goggles on USB, enables service mode (DUML handshake),
deploys the receiver, and streams. `eyepiece-pc/eyepiece_pc.py` grabs the screen with
AVFoundation and encodes H.264 with Apple VideoToolbox. `mac/Goggles.app` is a thin dialog
wrapper around the launcher. Everything done on the goggles is temporary and cleared by a
reboot.

For the no-goggles check that the Mac can capture and encode a goggle-ready stream:

```
bash mac/selftest_mac.sh
```

## Help wanted

The other direction, the goggles' picture on the Mac, is not there yet:

- [#263](https://github.com/AndriiShramko/shramko-goggles-link/issues/263): what does your Mac see when Goggles 3 share their picture over USB? Ten minutes, no code.
- [#262](https://github.com/AndriiShramko/shramko-goggles-link/issues/262): record that picture on a Mac.
- [#264](https://github.com/AndriiShramko/shramko-goggles-link/issues/264): a player and a recorder for it. You can start without goggles.

In the analog project: [make its start script run from a Mac](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/29). The dry run needs no goggles.

License: **AGPL-3.0-or-later**, same as upstream. Mac port contributed by the community.
