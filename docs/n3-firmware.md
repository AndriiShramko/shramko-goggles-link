# DJI Goggles N3 and this program

**This released version does not support the DJI Goggles N3 yet.** N3 support is **experimental** and is
being worked on and tested by the community. There is no release date — when it is ready it will arrive in a
normal update. This page explains where things stand and which firmware matters, so N3 owners who want to
help know what to check.

This page is about the **DJI Goggles N3** (the model that reports itself as `zv300`). The regular
**DJI Goggles 3** are already supported and are not affected by anything here.

## What this version does with an N3

If you connect a DJI Goggles N3, the program does not change it: there is no N3 picture in the released
version. The experimental N3 tools are off by default, and nothing is written to the goggles' system.
Switching the goggles off and on always returns them to the normal DJI screen.

## Helping test the N3 (for owners)

The community is testing a PC picture over USB on the N3. It is early, hands-on work, not a feature you can
simply switch on. If you have an N3 and want to help, the firmware on your goggles matters:

| N3 firmware | What the community has reported |
|---|---|
| `01.00.0900` | The one firmware an N3 owner's report covers so far — the community is trying the N3 path on it. |
| `01.00.0500` | The N3 path does not start on this firmware. |

These are reports from work in progress, not a statement that the N3 is supported. The N3 reports are
collected in [issue #7](https://github.com/AndriiShramko/shramko-goggles-link/issues/7); if you have an N3
and want to help, that is the place to add what your goggles do.

You may also see `01.00.1600` mentioned. That is a **DJI Goggles 3** firmware number — it comes up in
Goggles 3 reports, not N3 ones — and there is no report of it on an N3. Do not read it as an N3 firmware here.

## How to see your N3 firmware version

- In the **DJI Fly** app, open the goggles' settings and look for *About* / *Firmware version*, or
- connect the goggles to **DJI Assistant 2** on a PC — it shows the installed version.

## How to update the firmware

- **DJI Fly** (phone): follow the in-app update when one is offered, or
- **DJI Assistant 2** on a PC: connect the goggles and update from there.

Official N3 downloads and release notes: <https://www.dji.com/goggles-n3/downloads>

Update only through DJI's own tools. This program never changes your firmware.

## Rolling back to an older firmware

**DJI does not offer an official way to downgrade the goggles,** and this program does not do it either.
There is no safe, supported path to force an older version onto the N3, and unofficial tools can leave the
goggles unusable. If your firmware is not one the community is testing on, the safer choice is to wait for
support rather than to downgrade. A newer DJI update can change any of this.
