# DJI Goggles N3 — which firmware works

This page is about the **DJI Goggles N3** (the model that reports itself as `zv300`). It is **not**
about the regular DJI Goggles 3, which this program already supports well.

> **N3 support is experimental.** Everything for the N3 is off by default and only runs when you add an
> `--experimental-n3-…` switch yourself. Your goggles are never changed permanently: the N3 path writes
> nothing to the system, and **switching the goggles off and on always brings back the normal DJI screen.**
> If your firmware is not one of the working ones below, the N3 feature simply won't turn on — your goggles
> keep working as normal.

## First, a note about firmware numbers

DJI uses the same style of number (`01.00.xxxx`) for different goggles, and the two are easy to mix up:

- The **regular DJI Goggles 3** run firmware like `01.00.1300`, `01.00.1400`, `01.00.1600`. You will see
  these numbers in the main README and the FAQ — **those are Goggles 3, not the N3.**
- The **DJI Goggles N3** have their own, lower series: `01.00.0112`, `01.00.0500`, `01.00.0600`,
  `01.00.0900`, `01.00.1100`, `01.00.1300`, and so on. The table below is only about these N3 versions.

So if someone says "it works on 1600", that is about the regular Goggles 3. It does not tell you anything
about the N3.

## Which N3 firmware works

| N3 firmware | PC video on the N3? | What testers saw |
|---|---|---|
| **`01.00.09.00` (0900)** | **Yes — works end to end** | Three testers reached a working state and live PC video ran on the N3 screen (~12 ms). This is the firmware the N3 live-video path was built and checked on. |
| `01.00.06.00` (0600) | Partly | The goggles answer correctly when the program turns on the USB debug link, but one tester could not finish because his **PC was missing the USB network (RNDIS) driver** — a PC problem, not the goggles. Full PC video has not been confirmed on 0600 yet. |
| `01.00.11.00` (1100) and `01.00.1300` (1300) | **Usually no** | On these the goggles answer with a "busy / blocked" code (`d6`) and the link does not open. One tester did get it working once on 1300, but only after a **fresh power-on of the goggles, fully closing DJI Assistant 2 (window and background service), and running the program as Administrator.** Treat 1100/1300 as not reliable yet. |
| `01.00.0500` (0500) and older | **No** | The command this program uses to switch on the debug link (the one that works on the regular Goggles 3) is not handled by these early N3 builds, so the link never turns on. |
| `01.00.1000` (1000) | Unknown | No tester has tried the N3 live path on 1000 yet. |

**Short version:** if you want the best chance of the N3 PC-video feature working, be on **`01.00.09.00`**.

## How to see your N3 firmware version

- In the **DJI Fly** app on your phone, open the goggles' settings and look for *About* / *Firmware version*, or
- connect the goggles to **DJI Assistant 2** (Consumer Drones Series) on a PC — it shows the installed version.

## How to update the firmware

DJI updates the N3 the normal way:

- **DJI Fly** (phone): when a new version is offered, follow the in-app update, or
- **DJI Assistant 2** on a PC: connect the goggles and update from there.

Official N3 downloads and release notes: <https://www.dji.com/goggles-n3/downloads>

Update only through DJI's own tools. This program never changes your firmware.

## About "rolling back" to an older firmware

**DJI does not offer an official way to downgrade the goggles**, and this program does not do it either.
There is no safe, supported path to force an older version onto the N3, and trying to do it with unofficial
tools can leave the goggles unusable. So:

- If you are on `01.00.09.00`, you are on the known-good firmware — nothing to do.
- If you are on `01.00.11.00` / `01.00.1300`, the N3 feature may not turn on yet. The safe choice is to wait
  for the project to support those firmwares, not to downgrade. The regular DJI Goggles 3 support and
  everything else in the app is unaffected.
- A newer DJI update could change any of the above in either direction.

## For the curious

The firmware-by-firmware technical findings live in
[docs/research/n3/](research/n3/) — in particular
[N3_VERSION_MATRIX.md](research/n3/N3_VERSION_MATRIX.md) (what differs between N3 builds),
[N3_0900_READINESS_REPORT.md](research/n3/N3_0900_READINESS_REPORT.md) (the 0900 run),
and [N3_D6_FW11_WALL.md](research/n3/N3_D6_FW11_WALL.md) (the 1100/1300 wall).
Those are research notes from the community; they are not promises of support.
