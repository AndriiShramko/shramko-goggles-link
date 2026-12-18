# DJI Goggles N3: which firmware, how to update or roll back

**The N3 is not supported in the released version of Shramko Goggles Link yet.** The N3 work is experimental:
the community is testing it. There are no dates. The window has an experimental N3 picture card on the Goggles
screen: it starts only after you accept its warning, community testers got a picture on some N3 firmware, and we
have not checked it on an N3 ourselves.

This page is about the **DJI Goggles N3** (the model reports itself as `zv300`). It is not about the regular
DJI Goggles 3, which is a different model.

You do not need to change your firmware for this program. Nothing on this page asks you to run anything.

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
| `01.00.0600` | Partly tested. The goggles answered, but the test did not finish because a driver was missing on the tester's PC. |
| `01.00.1100`, `01.00.1300` | The goggles usually refuse the first step with a "busy" answer, so the test does not get further. Not reliable. |
| `01.00.0400` | One community report (#293): activation and streaming worked with the test build v1.6.7-n3-test-9, on one device. |
| `01.00.0500` and older | Does not start on the early test builds: they do not answer the first step the test needs. `01.00.0400` is the exception above. |
| any other number, for example `01.00.1000` | Not tested yet. |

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
- If DJI's tools offer no older version, there is no safe way back. Do not force an older version with unofficial
  tools: that can leave the goggles unusable.
- A new DJI update can change anything on this page.

## Want to help?

The N3 work happens in the open. If you own an N3 and want to help the community test it, or just want to follow
it, start at issue [#112](https://github.com/AndriiShramko/shramko-goggles-link/issues/112) (one place for
owners of Goggles 2, Integra and N3). Read what each step changes on the goggles before you start.
