# N3-only receiver patch (DJI Goggles N3 live video)

This folder holds the patch that turns the Eyepiece receiver into the DJI Goggles **N3** live-video bridge. It is kept **out** of `../patches/natartos-f51ba1d-fixes/` on purpose: `build.sh` applies that folder to the shared Goggles 3 / Goggles 2 receiver (`../dist/`), and the N3 path must not change those bytes. Keeping 0002 here is what makes the default Goggles 3 receiver in `../dist/` byte-for-byte equal to the v1.6.7 release.

The N3 bridge is built **separately** into `../dist-n3/` and is pushed to goggles **only** by `--experimental-n3-stream` (off by default, like every `--experimental-n3-*` flag). The default Goggles 3 install never touches it.

| Patch | What it adds |
|---|---|
| `0002-eyepiece-add-swdec-ION-VIDEO0-scan-out-and-standalon.patch` | The DJI Goggles N3 live-video path (**koderkolyok**): software decode returns the I420 frame directly (`swdec_decode_img`), `dispout_ion` opens `libduml_hal` with only `/dev/ion0` + `/dev/dji_display`, allocates ION NV12 buffers, NEON-packs I420→NV12 and pushes straight to VIDEO0 — no `/dev/vdec0`, so it works under stock Enforcing SELinux. Adds `-K` (standalone VIDEO0 scan-out after `stop dji_glasses`) and `-R` (reverse-connect to `127.0.0.1:PORT` for `adb reverse`), and fixes `-D sw -O plane:1` flag precedence. |

## Build `dist-n3/`

```bash
export NDKBIN=/c/dev/_tools/android-ndk-r26d/toolchains/llvm/prebuilt/windows-x86_64/bin   # Android NDK r26d
export UPSTREAM=/c/dev/_upstream/natartos   # a natartos checkout with f51ba1d (scripts/fetch_upstreams.ps1)
N3=1 bash goggles-mods/build.sh
```

`N3=1` applies, on a clean copy of the pinned commit `f51ba1d`, first `../patches/natartos-f51ba1d-fixes/*.patch` (the 0001 double-free fix) and then `*.patch` of this folder (0002), and builds **only** `eyepiece_bridge` into `../dist-n3/`. The six mod files are identical to `../dist/` and are not rebuilt. A patch that does not apply stops the build before anything is written.

- Committed `dist-n3/eyepiece_bridge` SHA-256: `b298f831cd203aa6daa395a63eaf4b6a45602c54f0b00b8322e5a6f2299550cc` (NDK r26d). The same bytes are known for NDK r26d only; another NDK may build other bytes.
- `goggles-mods/build.sh N3=1` reproduces these bytes with no warnings.

## How it was checked

**0002 (N3 live video)** was not run in the simulator — it targets the N3's ION / VIDEO0 path, which the simulator does not model. It was verified on real hardware by its author (koderkolyok): DJI Goggles N3 `e3t_zv300`, firmware `01.00.09.00`, the `swdec → ION NV12 → dispout VIDEO0` path at ~12 ms device latency, YouTube running on the N3 OLED, no `/system` writes, fully reverted by a power-cycle. The PC side is `eyepiece-pc/reverse_relay.py` plus `eyepiece_pc.py`; the exact commands are in the `reverse_relay.py` docstring.

Not re-verified live on an N3 after this separation: the bytes in `dist-n3/eyepiece_bridge` are the same `b298f831…` build koderkolyok ran, moved unchanged out of `../dist/`. The only change is which folder it is built into and that `--experimental-n3-stream` now pushes it from `dist-n3/`.

## Licensing

AGPL-3.0, like the natartos / Eyepiece code it changes. AGPL-3.0 corresponding source for the N3 bridge = the pinned commit `f51ba1d` + `../patches/natartos-f51ba1d-fixes/0001` + this folder's `0002`. Author and attribution: koderkolyok, recorded in [../../NOTICE](../../NOTICE) and [../../THIRD_PARTY.md](../../THIRD_PARTY.md).
