# Fixes for the shipped receiver (natartos f51ba1d)

Fixes for the shipped receiver, as `git format-patch` files on natartos `f51ba1d` (AGPL-3.0, like the code they change). Each one is small and changes only what its name says. Since 1.6.2, `goggles-mods/dist/` is built with them (see below). The low-latency patch set (`../natartos-f51ba1d/`) has the same fix inside its 0004.

| Patch | What it fixes |
|---|---|
| `0001-eyepiece-fix-a-double-free-in-the-EP_VIDEO-handler.patch` | An EP_VIDEO message was freed in the handler and again after the `switch` when video is off, or when it holds no access unit (a payload of 12 bytes or less, `sizeof(ep_video_t)`). Now only the free after the `switch` releases it. One line. |
| `0002-eyepiece-display-sync-genlock-off-unless-EYEPIECE_GENLOCK-1.patch` | Not a fix: display sync (genlock), **off unless the bridge is started with `EYEPIECE_GENLOCK=1`**. Adds `genlock.inc` and about 20 lines in `dispout.c`. With the variable unset the bridge only logs `genlock: off` and behaves as before. See *Display sync (0002)* below. |

**When it happens (the receiver of 1.6.1 and earlier):**
- **Video off, and the PC streams anyway.** At start the bridge turns video off when both of these happen, in this order:
  1. The overlay does not acknowledge `fb_gui_hide`: its `fb_gui_hidden` does not appear within one second, or the bridge cannot create or lock `fb_gui_hide`. The bridge logs "overlay has no fb_gui_hide → GUI made transparent through fb_shared". (Started with `-O fb`, as `scripts/roundtrip_frame.py` starts it, the bridge does not ask the overlay.)
  2. The bridge then cannot open its framebuffer (`fb_shared` in its temp folder). It logs "framebuffer unavailable → head tracking only" and goes on.

  When the overlay acknowledges, the bridge does not open `fb_shared`, and video stays on. With video off, the PC side does not read the `decoder` field of EP_INFO, so it keeps sending, and every EP_VIDEO is then freed twice. (`-V` also turns video off, but nothing in this repository starts the bridge with it.)
- **An EP_VIDEO with no access unit.** The PC side in this repository never sends one: every access unit starts with an access unit delimiter. It needs another sender on the bridge's port.

A double free corrupts the heap or aborts the bridge, depending on the allocator. Neither case was tried on goggles; both were reproduced in the simulator (below).

## Build `dist/` with the fixes

`goggles-mods/build.sh` builds `dist/` with every patch of this folder, and the project builds the receiver only this way. The script takes a clean copy of the pinned commit `f51ba1d` from your natartos checkout, applies the `*.patch` files of this folder in name order, and builds. A patch that does not apply stops it before anything is built. Run it with bash (Git Bash) from the repository root:

```bash
export NDKBIN=/c/dev/_tools/android-ndk-r26d/toolchains/llvm/prebuilt/windows-x86_64/bin   # Android NDK r26d
export UPSTREAM=/c/dev/_upstream/natartos   # a natartos checkout with f51ba1d (scripts/fetch_upstreams.ps1)
bash goggles-mods/build.sh
```

- The two paths above are the script's defaults; set them for your PC.
- The same bytes as the committed `dist/` are known for NDK r26d only; another NDK may build other bytes.
- It writes `goggles-mods/dist/` and its `SHA256SUMS.txt`. `OUT=<folder>` writes to another folder; the `SHA256SUMS.txt` there lists only the five built files (`inject.sh` and `natartos_watchdog.sh` are not built, they stay in `dist/`).
- `SRC=<source tree>` builds that tree as it is: the patches of this folder are not applied.

## How it was checked

- NDK r26d: with `0001`, only `eyepiece_bridge` differed from the `dist/` of 1.6.1 (SHA-256 `e7bae1f726a9b5140e99f090fd8fd314b296929f9aafa56eeb7bb62ee9aebc43`), with no warnings. The `dist/` of 1.6.2 has this file: the project's own build with `build.sh` gave the same bytes.
- Goggles simulator (`goggles-mods/sim/`) and its sanitizer and fuzz harness (`goggles-mods/sim/sanitize/sanitize.sh`):
  - the shipped receiver (`--stock`): AddressSanitizer stops at a double free in `serve_client()` on an EP_VIDEO with a payload of 0 bytes. valgrind finds 3 invalid frees there, from the EP_VIDEO messages with payloads of 0, 5 and 12 bytes;
  - with `0001` (`--patches goggles-mods/patches/natartos-f51ba1d-fixes`): no AddressSanitizer, LeakSanitizer, UBSan or valgrind finding, and none of the 28 fuzz cases breaks the bridge. ThreadSanitizer lists the same kind of races as on the shipped receiver, none in the code this patch changes.
- No framebuffer: the shipped receiver's AddressSanitizer build, with `fb_shared` not writable, logged "overlay has no fb_gui_hide → GUI made transparent through fb_shared" (the simulator has no overlay) and then "framebuffer unavailable → head tracking only". A normal 30 fps stream from `goggles-mods/sim/sim_client.py` then hit the double free. The same with `0001`: no report.
- Not run on goggles.

## Display sync (0002)

The Goggles 3 panel refreshes at 237.6 MHz / (2135 x 1112) = 100.079 Hz on its own clock, while the PC sends 100.000 frames/s by its clock. The frame-to-refresh phase slides a whole refresh every ~12 s; at each crossing a frame is shown twice and the next one skipped.

With `EYEPIECE_GENLOCK=1`, the bridge measures that slide from push->latch of every frame and keeps the panel timing on the htotal/vtotal pair closest to the PC's rate (`duss_hal_display_timing_detail_set`):
- only htotal/vtotal change, within ±15/±10 of stock; the pixel clock and active area are never touched;
- changes are at least 20 s apart and live in driver memory only, nothing goes to `/system` or to disk;
- stock timing comes back in `dispout_qsync_off()` (exit and the signal handler); a near-stock leftover from a killed bridge is taken as stock at the next start;
- it stays off when the panel timing is not the expected one or the timing calls are missing.

`EYEPIECE_GENLOCK=<ms>` (2-6) turns it on with that low end of the phase window (default 3.6).

**Why off by default** (Stevenfrancis2's Goggles 3, firmware 01.00.1400, RTX 5070 Ti):
- test pattern paced at exactly 100 Hz, 8 min: locked in ~50 s (5 timing changes), then none; refresh interval p95 10.3-10.7 ms in all 139 windows after lock, 0 above 12 ms;
- a real Uncrashed flight, ~11 min: the PC's phase never settled and it made 29 timing changes. Each change shows as one ~27 ms refresh, which the pilot felt as stutter.

So it helps a steadily paced stream and hurts a sim's uneven one. Nothing in this repository sets `EYEPIECE_GENLOCK` yet.

Checked: built with NDK r26d from `f51ba1d` + `0001` only, `eyepiece_bridge` is byte-identical to the committed `dist/` (the hash above); with `0001` + `0002`, it builds with no warnings. `dist/` is not changed by this patch (the project rebuilds it).
