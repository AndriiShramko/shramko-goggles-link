# Display sync (genlock) for Goggles 3

An opt-in patch for the Eyepiece receiver, kept **out** of `../patches/natartos-f51ba1d-fixes/` for the same reason as `../patches-n3/`: `../dist/` must stay byte-for-byte the v1.6.7 receiver. It also changes the same lines of `dispout.c` as the N3 patch, so in the shared folder it would stop the N3 build.

| File | What it is |
|---|---|
| `0002-eyepiece-display-sync-genlock-off-unless-EYEPIECE_GENLOCK-1.patch` | `git format-patch` on `f51ba1d` + `0001`: adds `genlock.inc` and about 15 lines in `dispout.c`. |
| `test_genlock.c` | Runs `genlock.inc` on the PC against a simulated panel and clock. `tests/test_genlock_patch.py` builds and runs it where a C compiler is present. |

## Build

```bash
powershell -ExecutionPolicy Bypass -File scripts/fetch_upstreams.ps1   # the pinned sources, into _upstream/
export NDKBIN="<NDK r26d>/toolchains/llvm/prebuilt/windows-x86_64/bin"   # where your Android NDK r26d is
GENLOCK=1 bash goggles-mods/build.sh
```

This writes only `goggles-mods/dist-genlock/eyepiece_bridge`. It is not committed and nothing installs it.

## What it does

The Goggles 3 panel refreshes at 237.6 MHz / (2135 x 1112) = 100.079 Hz on its own clock, while the PC sends 100.000 frames/s by its clock. The frame-to-refresh phase slides a whole refresh every ~12 s; at each crossing a frame is shown twice and the next one skipped. The bridge measures that slide from push->latch of every frame and keeps the panel on the htotal/vtotal pair closest to the PC's rate.

`EYEPIECE_GENLOCK` on the bridge: `1` = on, a number `2`-`6` = on with that low end of the phase window in ms (default 3.6), anything else or unset = off.

Limits:
- htotal within -8..+12 and vtotal within -2..+6 of stock (about 99.0-100.6 Hz), and never a pair that leaves no back porch. Pixel clock and active area are never touched. A PC rate more than 0.4% away (60 fps, for example) leaves the timing alone.
- After the first match, at least 20 s between changes, whatever the reason.
- Six changes within 5 minutes mean the stream is uneven: stock timing comes back and display sync stays off until the display is opened again.
- If the driver refuses a change, stock goes back at once and display sync is off.
- Stock also comes back on exit and in the crash handler. After `kill -9` nothing in the bridge can run; the next start logs the timing it finds (all ten fields) and treats a near-stock leftover as stock.
- Driver memory only: nothing goes to `/system` or to disk.

## How it was checked

On goggles, the **first version** (Stevenfrancis2's Goggles 3, firmware 01.00.1400, RTX 5070 Ti):
- test pattern paced at exactly 100 Hz, 8 min: locked in ~50 s (5 changes), then none; refresh interval p95 10.3-10.7 ms in all 139 windows after lock, 0 above 12 ms;
- a real Uncrashed flight, ~11 min: 29 changes, each a ~27 ms refresh that the pilot felt as stutter. That version had no gap between "move phase" changes and no ceiling.

**This version has not run on goggles.** In the simulation (`test_genlock.c`, address and undefined-behaviour sanitizers clean): a paced 10 min stream stays on, within 0.01 Hz of the PC and with at most 8 changes, in 20 of 20 runs; a stream whose phase jumps every 8 s ends back on stock timing in 20 of 20 runs, with at most 7 changes in 11 min. The price of the 20 s gap is a slower lock: in the simulated run the test prints, the last of 5 changes came after ~7 min, where the first version needed ~50 s on goggles.

Struct size: `timing_detail_get` in `libduml_hal.so` (Goggles 3, 01.00.1400) copies exactly 56 bytes to the caller and `timing_detail_set` reads 52. A get into a 0xAA-filled buffer on the goggles changed the same 56 bytes.

## Licensing

AGPL-3.0, like the natartos / Eyepiece code it changes. Author: Stevenfrancis2.
