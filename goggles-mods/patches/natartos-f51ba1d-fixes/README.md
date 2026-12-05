# Fixes for the shipped receiver (natartos f51ba1d)

Fixes for the receiver that `goggles-mods/dist/` ships today, as `git format-patch` files on natartos `f51ba1d` (AGPL-3.0, like the code they change). Each one is small and changes only what its name says. They are for the receiver as it is. The low-latency patch set (`../natartos-f51ba1d/`) has the same fix inside its 0004.

| Patch | What it fixes |
|---|---|
| `0001-eyepiece-fix-a-double-free-in-the-EP_VIDEO-handler.patch` | An EP_VIDEO message was freed in the handler and again after the `switch` when video is off, or when it holds no access unit (a payload of 12 bytes or less, `sizeof(ep_video_t)`). Now only the free after the `switch` releases it. One line. |

**When it happens today:**
- **Video off, and the PC streams anyway.** At start the bridge turns video off when both of these happen, in this order:
  1. The overlay does not acknowledge `fb_gui_hide`: its `fb_gui_hidden` does not appear within one second, or the bridge cannot create or lock `fb_gui_hide`. The bridge logs "overlay has no fb_gui_hide → GUI made transparent through fb_shared". (Started with `-O fb`, as `scripts/roundtrip_frame.py` starts it, the bridge does not ask the overlay.)
  2. The bridge then cannot open its framebuffer (`fb_shared` in its temp folder). It logs "framebuffer unavailable → head tracking only" and goes on.

  When the overlay acknowledges, the bridge does not open `fb_shared`, and video stays on. With video off, the PC side does not read the `decoder` field of EP_INFO, so it keeps sending, and every EP_VIDEO is then freed twice. (`-V` also turns video off, but nothing in this repository starts the bridge with it.)
- **An EP_VIDEO with no access unit.** The PC side in this repository never sends one: every access unit starts with an access unit delimiter. It needs another sender on the bridge's port.

A double free corrupts the heap or aborts the bridge, depending on the allocator. Neither case was tried on goggles; both were reproduced in the simulator (below).

## Build `dist/` with the fixes

`dist/` and the installer are unchanged by this folder. To build the receiver with the fixes, run this with bash (Git Bash) from the repository root, with the paths set for your PC:

```bash
set -e
export NDKBIN=/c/dev/_tools/android-ndk-r26d/toolchains/llvm/prebuilt/windows-x86_64/bin   # as for build.sh
SRC=/c/dev/_upstream/natartos      # a natartos checkout with f51ba1d (scripts/fetch_upstreams.ps1)
OUT=$PWD/dist-fixes                # a new folder: not goggles-mods/dist
BASE=f51ba1de3c288e4bd931928750f281b464577c9e
TMP=$(mktemp -d)
git -C "$TMP" init -q              # so that git apply works in TMP even inside another work tree
git -c core.autocrlf=false -C "$SRC" archive --format=tar "$BASE" | tar -x -C "$TMP"
for p in goggles-mods/patches/natartos-f51ba1d-fixes/*.patch; do git -C "$TMP" apply "$PWD/$p"; done
mkdir -p "$OUT" && cp goggles-mods/dist/inject.sh goggles-mods/dist/natartos_watchdog.sh "$OUT"/
SRC="$TMP" OUT="$OUT" bash goggles-mods/build.sh
```

`build.sh` writes `SHA256SUMS.txt` for every file in `OUT`, so `inject.sh` and `natartos_watchdog.sh` are copied in first.

## How it was checked

- NDK r26d: with `0001`, only `eyepiece_bridge` differs from `dist/` (SHA-256 `e7bae1f726a9b5140e99f090fd8fd314b296929f9aafa56eeb7bb62ee9aebc43`), with no warnings.
- Goggles simulator (`goggles-mods/sim/`) and its sanitizer and fuzz harness (`goggles-mods/sim/sanitize/sanitize.sh`):
  - the shipped receiver (`--stock`): AddressSanitizer stops at a double free in `serve_client()` on an EP_VIDEO with a payload of 0 bytes. valgrind finds 3 invalid frees there, from the EP_VIDEO messages with payloads of 0, 5 and 12 bytes;
  - with `0001` (`--patches goggles-mods/patches/natartos-f51ba1d-fixes`): no AddressSanitizer, LeakSanitizer, UBSan or valgrind finding, and none of the 28 fuzz cases breaks the bridge. ThreadSanitizer lists the same kind of races as on the shipped receiver, none in the code this patch changes.
- No framebuffer: the shipped receiver's AddressSanitizer build, with `fb_shared` not writable, logged "overlay has no fb_gui_hide → GUI made transparent through fb_shared" (the simulator has no overlay) and then "framebuffer unavailable → head tracking only". A normal 30 fps stream from `goggles-mods/sim/sim_client.py` then hit the double free. The same with `0001`: no report.
- Not run on goggles.
