# N3 picture from the window — tester guide (draft, lane 172-n3)

Draft for community testers who own a **DJI Goggles N3** and want to try the experimental PC picture from the
program window (not the console flag). Not published here; the lead decides where/when it goes out. No dates,
no promises: the N3 is not officially supported, and any DJI firmware update can change what happens.

## Before you start

- A DJI Goggles N3 (the model that reports itself as `zv300`), charged, with a **data** USB-C cable.
- The N3 should be the **only** DJI device on USB. Unplug any Goggles 3 / Integra / drone / controller first:
  the program will refuse the N3 step if more than one DJI device is connected.
- Windows with the N3 libusb driver installed (Zadig -> libusb0 on the N3's DUML interface), as in the earlier
  console tests. If adb is already open on your N3, the program uses it; if not, it activates it over USB.
- Know your N3 firmware (DJI Fly -> goggles settings -> About, or DJI Assistant 2). The community has got the
  picture on `01.00.0400` and `01.00.0900`; on `01.00.1100` / `01.00.1300` and on `01.00.0500` and older the
  way in is closed and nothing is sent. See `docs/n3-firmware.md`.

## What to press

1. Open the program window and plug in the N3. The **Home** screen shows: "DJI Goggles N3 found… Open the
   Goggles screen", and an **Open the Goggles screen** button (Home has no Start for an N3 on purpose).
2. On the **Goggles** screen you will see two N3 cards:
   - **N3 readiness report - read only**: tells you what your N3 would do, changes nothing. Try this first.
   - **N3 picture - experimental**: read the consent text, then tick the box
     ("I understand this is experimental… Show my PC screen on it") and press
     **Show my screen on the N3 (experimental)**.
3. If it works, your PC desktop appears in the goggles (~50 fps target). Press **Stop** to end it: the DJI
   screen comes back.

## What it changes on the goggles (so you know the risk)

- It turns on **root ADB** on the goggles and sends your PC screen through the experimental N3 bridge.
- **Stop** brings the DJI screen back, but **root ADB stays on** until you switch the goggles off and on (a
  power-cycle). If the DJI screen does not come back, switch the goggles off and on.
- Nothing is written to `/system` or `/vendor`; everything is under `/data/local/tmp` and goes away on a reboot.

## What to report (please)

Open an issue (or add to the N3 owners' thread #112). Mask anything private (serial numbers, your PC name):

- N3 firmware version (e.g. `01.00.0400`), and the program version.
- Did the picture appear? Roughly what fps/latency did the Home numbers show?
- Did **Stop** bring the DJI screen back on its own, or did you need a power-cycle?
- Your PC: Windows version, graphics card, and whether you needed the Zadig/libusb0 driver step.
- The exact text of any message the program showed if it refused or stopped (copy it; a `body=d6` or "busy"
  line is useful).

Thank you — every N3 report is what moves official support closer.
