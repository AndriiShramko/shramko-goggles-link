# N3 receiver separation — byte-for-byte proof vs v1.6.7

The DJI Goggles **N3** live-video patch (`0002`, swdec → ION NV12 → VIDEO0) is built separately so that the
**shared** Goggles 3 / Goggles 2 receiver (`goggles-mods/dist/eyepiece_bridge`) stays byte-for-byte equal to
the `v1.6.7` release. This document is the proof and the exact re-check steps.

Earlier state (the leak lead 37 flagged): commit `6c7600b` put `0002` into
`goggles-mods/patches/natartos-f51ba1d-fixes/`, which `build.sh` applies to the single shared receiver, and
`d006549` rebuilt the committed shared binary with it (`b298f831…`). Now `0002` lives only in
`goggles-mods/patches-n3/` and its binary only in `goggles-mods/dist-n3/`.

## Known-good hashes

| File | SHA-256 | Source |
|---|---|---|
| `dist/eyepiece_bridge` (shared, default) | `e7bae1f726a9b5140e99f090fd8fd314b296929f9aafa56eeb7bb62ee9aebc43` | v1.6.7 release (`f51ba1d` + `0001`) |
| `dist-n3/eyepiece_bridge` (N3, experimental) | `b298f831cd203aa6daa395a63eaf4b6a45602c54f0b00b8322e5a6f2299550cc` | `f51ba1d` + `0001` + `0002`, NDK r26d |

The other six `dist/` files (`natartos_loader.so`, `hook_overlay.so`, `hook_menu.so`, `mod_zuim_eyepiece.so`,
`inject.sh`, `natartos_watchdog.sh`) are unchanged from 1.6.2 through v1.6.7.

## Proof A — binary identity (no toolchain; runs on any PC)

Every file in `goggles-mods/dist/` equals the `v1.6.7` tag, file by file:

```bash
git show v1.6.7:goggles-mods/dist/SHA256SUMS.txt                       # the 7 known-good hashes
cd goggles-mods/dist && sha256sum * | grep -v SHA256SUMS               # current bytes, compare line by line
```

The bridge is literally the same git object as v1.6.7 (strongest form of identity):

```bash
test "$(git hash-object goggles-mods/dist/eyepiece_bridge)" = "$(git rev-parse v1.6.7:goggles-mods/dist/eyepiece_bridge)" && echo IDENTICAL
```

Result on `wip/168-n3`: all 7 files MATCH; the bridge blob is `c49fc8f5…` (= v1.6.7); `b298f831` appears
nowhere in `dist/` or its `SHA256SUMS.txt`.

## Proof B — source recipe (no toolchain)

The default `build.sh` applies only `patches/natartos-f51ba1d-fixes/*.patch` (currently just `0001`) to a
clean `f51ba1d` — exactly the recipe v1.6.7 was built from. The N3 `0002` is applied only under `N3=1`
(→ `dist-n3/`):

```bash
ls goggles-mods/patches/natartos-f51ba1d-fixes/*.patch   # 0001 only  → used by the default build → dist/
ls goggles-mods/patches-n3/*.patch                       # 0002 only  → used by N3=1 build       → dist-n3/
```

A from-source rebuild of the shared receiver therefore cannot contain the N3 path.

## Proof C — reproducible build (needs Android NDK r26d; run on the laptop or in CI)

This PC has no Android NDK, so this step is for whoever does (the laptop tester, or CI). It re-confirms that
the committed bytes are what `build.sh` produces:

```bash
powershell -ExecutionPolicy Bypass -File scripts/fetch_upstreams.ps1   # the pinned sources, into _upstream/
export NDKBIN="<NDK r26d>/toolchains/llvm/prebuilt/windows-x86_64/bin"   # where your Android NDK r26d is

bash goggles-mods/build.sh
sha256sum goggles-mods/dist/eyepiece_bridge
#   expect: e7bae1f726a9b5140e99f090fd8fd314b296929f9aafa56eeb7bb62ee9aebc43   (= v1.6.7)

N3=1 bash goggles-mods/build.sh
sha256sum goggles-mods/dist-n3/eyepiece_bridge
#   expect: b298f831cd203aa6daa395a63eaf4b6a45602c54f0b00b8322e5a6f2299550cc
```

Same bytes are known for NDK r26d only; another NDK may build other bytes.

## Automated guard

`tests/test_n3_receiver_separation.py` (gate G4) pins all of the above: 0002 absent from the shared fixes
folder and present in `patches-n3/`, `dist/eyepiece_bridge` == `e7bae1f7…`, `dist-n3/eyepiece_bridge` ==
`b298f831…`, `build.sh` has an N3 path, and `n3_video` pushes from `DIST_N3`, not the shared `DIST`.
