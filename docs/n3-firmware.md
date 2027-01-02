# DJI Goggles N3: which firmware, how to update or roll back

**The PC screen on the N3 is in beta, on firmware `01.00.0900` and `01.00.0400`.** The window has an N3 picture card on the Goggles
screen: it starts only after you accept its warning. Community testers got a picture on some N3 firmware; we have no
N3 and have not checked it ourselves. Versions 1.8.7 to 1.9.1 read the firmware number wrongly and refused every N3
on 01.00.0900; 1.10.0 repaired that and still refused PCs with a GeForce GTX 900 or GTX 10 card; 1.10.1 repairs that. If you try it, press **Report a problem** in either case, also when you got the picture.

This page is about the **DJI Goggles N3** (the model reports itself as `zv300`). It is not about the regular
DJI Goggles 3, which is a different model.

You do not need to change your firmware for this program. Nothing on this page asks you to run anything.

## The firmware gate (why the experimental N3 path can refuse before it starts)

The experimental N3 picture runs **only** on N3 firmware `01.00.0900` or `01.00.0400` -- the two where a
community tester actually got the picture. On **every other** N3 firmware, including a number nobody has
reported yet, the program **refuses before it touches the USB at all**: it does not open the device, send any
network traffic to it, or change anything on it.

Why: on firmware `01.00.1100` the experimental connection **crashed Windows** for a user (a Device Manager
"Code 28" on the goggles' network adapter and two blue screens in the Windows Remote-NDIS drivers
`usb80236.sys` and `RNDISMP6.sys`). Nobody has shown the path is safe on any firmware other than the two
above, so the program will not try it there.

The goggles cannot tell the program their firmware until later in the connection, so the program **asks you
for the firmware number first** (the window has a list to pick it from; the console version needs the number
too). If the number is not one of the two allowed firmware, the program says so and stops, and points you back
to this page.

To reach the N3 the program turns on the goggles' own developer access over the USB cable, the way OpenN3Display
does. This adds one more connection to the ones the goggles already have on USB, so Windows sees them connect again
when the picture starts. An earlier experimental build changed the USB connection in another way, and that crashed
Windows; that way has been removed.

## What the experimental N3 picture does on the goggles

When the firmware gate allows it, the experimental N3 picture follows the open-source project that N3 owners
tested for this: [OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) (fw `01.00.0900`). It sends
your PC screen to the goggles over their normal USB connection, the same way that project does:

- It turns on the goggles' developer access over the USB cable. It copies a small receiver program into the goggles'
  temporary storage and starts it there. Nothing is written to the goggles' system area, and nothing is set to
  start when the goggles are switched on.
- While the picture is showing, the DJI screen is paused. When you stop -- and also when you close the window,
  or the PC link drops -- the DJI screen comes back. Stop also removes the receiver. The receiver brings the DJI
  screen back by itself if the USB connection drops.
- **Developer access stays on after Stop**, over the cable, until you switch the goggles off. Until then, connect them
  only to a PC you trust. Switching the goggles off and on returns them to stock.

This is still experimental and has not been checked on an N3 on the maintainer's side.

### The receiver listens on port 5572 of the goggles

The receiver is OpenN3Display's own program, rebuilt by us from its source **byte for byte** (the exact bytes
are recorded in `goggles-mods/dist-n3-video0/SHA256SUMS.txt` and `scripts/reviewed-binaries.txt`, and the
program checks the file against that pinned value before it is copied over and again on the goggles before it
is started). We do not change how it behaves, and it listens on all of the goggles' network interfaces
(`0.0.0.0:5572`), as upstream wrote it.

The picture reaches that port through the USB cable. The goggles also have a network link to your PC over the same
cable (`192.168.60.2`), and as this program drives the N3 that is their **only active IP link**, so in practice only
your PC can reach the port. The risk, written down plainly: if the
goggles ever had another active IP interface up at the same time (for example some future Wi-Fi state), a
device on that network could also reach the receiver on 5572 and take over the picture. We do not rebind the
receiver (that would no longer be upstream's byte-for-byte binary) and this build does not add an automatic
check of the goggles' other interfaces before launch; it is documented here instead. Use the experimental N3
picture only on a direct USB link to your own PC.

## Firmware numbers: N3 or Goggles 3?

DJI uses the same style of number (`01.00.xxxx`) for both models, and they are easy to mix up.

- The **regular DJI Goggles 3** have numbers like `01.00.1300`, `01.00.1400` and `01.00.1600`. The community
  runs this program on Goggles 3 with `01.00.1600`. That is about Goggles 3, not the N3: we have no N3 test
  report on a firmware with that number.
- The **DJI Goggles N3** have their own series, for example `01.00.0500`, `01.00.0600`, `01.00.0900`,
  `01.00.1100` and `01.00.1300`. The table below is only about these N3 numbers.

## What the community has tested on the N3

These are notes from community testers who ran experimental test builds on their own N3. They are notes, not
support, and any DJI update can change them.

| N3 firmware | What testers saw |
|---|---|
| `01.00.0900` | Tested by the community. This is the firmware the experimental N3 work is built and tested on, and testers got furthest on it. |
| `01.00.0600` | Partly tested. The goggles answered, but the test did not finish because a driver was missing on the tester's PC. No confirmed picture, so the firmware gate refuses it: only `01.00.0900` and `01.00.0400` are allowed. |
| `01.00.1100`, `01.00.1300` | The goggles refuse the first step, so the test does not get further. On `01.00.1100` the experimental connection crashed Windows for a user (Code 28 on the network adapter, blue screens in `usb80236.sys` / `RNDISMP6.sys`). **Refused by the firmware gate above** -- the program will not touch the goggles on these. |
| `01.00.0400` | One community report (#293): activation and streaming worked with the test build v1.6.7-n3-test-9, on one device. |
| `01.00.0500` | Partly tested. One owner switched developer access on with an earlier test build, through the `libusb0` driver ([#7](https://github.com/AndriiShramko/shramko-goggles-link/issues/7)). Nobody has tried the picture on it yet, so the firmware gate refuses it. Up to version 1.10.3 this page said that nothing starts here; that was wrong. |
| any other number, for example `01.00.1000` | Not tested yet. Refused by the firmware gate: the program will not touch the goggles on a firmware nobody has confirmed. |

## How to see your N3 firmware version

- In the **DJI Fly** app on your phone: open the goggles' settings and look for *About* or *Firmware version*.
- Or connect the goggles to **DJI Assistant 2** (Consumer Drones Series) on a PC. It shows the installed version.

## How to update the firmware

Only with DJI's own tools:

- **DJI Fly** on your phone: when a new version is offered, follow the update in the app.
- **DJI Assistant 2** on a PC: connect the goggles and update from there.

DJI's official N3 downloads and release notes: <https://www.dji.com/goggles-n3/downloads>

This program never changes your firmware.

## How to roll back to an older firmware

This program cannot roll back firmware and does not try.

- If DJI Assistant 2 offers an older version for your N3 in its firmware list, choosing it there is DJI's own way
  back. We have not checked which versions it offers for the N3.
- From 01.00.1000 and newer to 01.00.0900: an
  [analysis of the firmware files by LAP87](https://github.com/LAP87/OpenDJI/blob/main/findings/firmware/zv300-firmware-matrix.md)
  (OpenDJI) found that the protection against older versions is switched off in every version up to 01.00.1300, and names
  DJI Assistant 2 as the way back. That comes from reading the files. We know of nobody who has reported doing it, and we
  have no N3 to check it on: this is information, not a promise.
- If DJI's tools offer no older version, there is no safe way back. Do not force an older version with unofficial
  tools: that can leave the goggles unusable.
- A new DJI update can change anything on this page.

## Want to help?

The N3 work happens in the open. If you own an N3 and want to help the community test it, or just want to follow
it, start at issue [#112](https://github.com/AndriiShramko/shramko-goggles-link/issues/112) (one place for
owners of Goggles 2, Integra and N3). Read what each step changes on the goggles before you start.
