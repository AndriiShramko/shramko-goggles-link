# Fixes for the shipped receiver (natartos f51ba1d)

Fixes for the **shared** Goggles 3 / Goggles 2 receiver, as `git format-patch` files on natartos `f51ba1d` (AGPL-3.0, like the code they change). Each one is small and changes only what its name says. Since 1.6.2, `goggles-mods/dist/` is built with every patch in this folder (see below). The low-latency patch set (`../natartos-f51ba1d/`) has the same fix inside its 0004.

The DJI Goggles **N3** live-video patch (0002) is **not** here: it is built separately into `goggles-mods/dist-n3/` and is used only by `--experimental-n3-stream`, so the default Goggles 3 receiver in `dist/` stays byte-for-byte equal to the v1.6.7 release. See [../../patches-n3/README.md](../../patches-n3/README.md).

| Patch | What it fixes |
|---|---|
| `0001-eyepiece-fix-a-double-free-in-the-EP_VIDEO-handler.patch` | An EP_VIDEO message was freed in the handler and again after the `switch` when video is off, or when it holds no access unit (a payload of 12 bytes or less, `sizeof(ep_video_t)`). Now only the free after the `switch` releases it. One line. |

**When it happens (the receiver of 1.6.1 and earlier):**
- **Video off, and the PC streams anyway.** At start the bridge turns video off when both of these happen, in this order:
  1. The overlay does not acknowledge `fb_gui_hide`: its `fb_gui_hidden` does not appear within one second, or the bridge cannot create or lock `fb_gui_hide`. The bridge logs "overlay has no fb_gui_hide → GUI made transparent through fb_shared". (Started with `-O fb`, as `scripts/roundtrip_frame.py` starts it, the bridge does not ask the overlay.)
  2. The bridge then cannot open its framebuffer (`fb_shared` in its temp folder). It logs "framebuffer unavailable → head tracking only" and goes on.

  When the overlay acknowledges, the bridge does not open `fb_shared`, and video stays on. With video off, the PC side does not read the `decoder` field of EP_INFO, so it keeps sending, and every EP_VIDEO is then freed twice. (`-V` also turns video off, but nothing in this repository starts the bridge with it.)
- **An EP_VIDEO with no access unit.** The PC side in this repository never sends one: every access unit starts with an access unit delimiter. It needs another sender on the bridge's port.

A double free corrupts the heap or aborts the bridge, depending on the allocator. Neither case was tried on goggles; both were reproduced in the simulator (below).

## Build `dist/` with the fixes

`goggles-mods/build.sh` builds `dist/` with every patch of this folder, and the project builds the shared receiver only this way. The script takes a clean copy of the pinned commit `f51ba1d` from your natartos checkout, applies the `*.patch` files of this folder in name order, and builds. A patch that does not apply stops it before anything is built. Run it with bash (Git Bash) from the repository root:

```bash
powershell -ExecutionPolicy Bypass -File scripts/fetch_upstreams.ps1   # the pinned sources, into _upstream/
export NDKBIN="<NDK r26d>/toolchains/llvm/prebuilt/windows-x86_64/bin"   # where your Android NDK r26d is
bash goggles-mods/build.sh
```

- `NDKBIN` has no default. The sources are taken from `_upstream/natartos`; `UPSTREAM=<folder>` names another checkout that has `f51ba1d`.
- The same bytes as the committed `dist/` are known for NDK r26d only; another NDK may build other bytes.
- It writes `goggles-mods/dist/` and its `SHA256SUMS.txt`. `OUT=<folder>` writes to another folder.
- `SRC=<source tree>` builds that tree as it is: the patches of this folder are not applied.
- `N3=1 bash goggles-mods/build.sh` builds the N3 bridge into `dist-n3/` instead (this folder's patches **plus** `../../patches-n3/`); see that folder's README.

## How it was checked

- NDK r26d: the current `dist/eyepiece_bridge` is the `0001`-only build, SHA-256 `e7bae1f726a9b5140e99f090fd8fd314b296929f9aafa56eeb7bb62ee9aebc43` — the same bytes the v1.6.7 release shipped. The other six `dist/` files are byte-identical to 1.6.2 through v1.6.7. The project's own build with `build.sh` reproduces these bytes, with no warnings.
- Goggles simulator (`goggles-mods/sim/`) and its sanitizer and fuzz harness (`goggles-mods/sim/sanitize/sanitize.sh`):
  - the shipped receiver (`--stock`): AddressSanitizer stops at a double free in `serve_client()` on an EP_VIDEO with a payload of 0 bytes. valgrind finds 3 invalid frees there, from the EP_VIDEO messages with payloads of 0, 5 and 12 bytes;
  - with `0001` (`--patches goggles-mods/patches/natartos-f51ba1d-fixes`): no AddressSanitizer, LeakSanitizer, UBSan or valgrind finding, and none of the 28 fuzz cases breaks the bridge. ThreadSanitizer lists the same kind of races as on the shipped receiver, none in the code this patch changes.
- No framebuffer: the shipped receiver's AddressSanitizer build, with `fb_shared` not writable, logged "overlay has no fb_gui_hide → GUI made transparent through fb_shared" (the simulator has no overlay) and then "framebuffer unavailable → head tracking only". A normal 30 fps stream from `goggles-mods/sim/sim_client.py` then hit the double free. The same with `0001`: no report.
- Not run on goggles.
