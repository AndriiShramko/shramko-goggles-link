# N3 receiver `n3_video0_rx` (DJI Goggles N3 PC screen, OpenN3Display)

`n3_video0_rx` is the standalone receiver of [OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) by nitinbngowda (GPL-3.0-or-later). `orchestrator/n3_video0.py` pushes it to `/data/local/tmp/odji/` on a DJI Goggles N3 and starts it on TCP 5572, only for `--experimental-n3-stream`. The default Goggles 3 install never touches it.

| File | What it is |
|---|---|
| `n3_video0_rx` | the receiver, aarch64 Android PIE, 38000 bytes, SHA-256 `e782bdf82ee717d8882f9449e1c7204262514e212f6c732b0b44a0d9e4f90689` |
| `src/n3_video0_rx.c`, `src/v0_link.h`, `src/v0_rx_serve.h` | its full source: OpenN3Display `device/video0-rx/` at commit `a5dc3e0a7d5b23c7fd529337a36161dfc95c0b5a` (tag v0.6.3), unmodified |
| `build.sh` | rebuilds the receiver from `src/` and checks it against the committed file |
| `LICENSE` | GNU GPL version 3, the license of the receiver and its source |
| `SHA256SUMS.txt` | SHA-256 of the receiver |

## Build it yourself

```bash
# Android NDK r26b (26.1.10909125) for Windows, from Google:
#   https://dl.google.com/android/repository/android-ndk-r26b-windows.zip
#   SHA-1 17453c61a59e848cffb8634f2c7b322417f1732e, SHA-256 a478d43d4a45d0d345cda6be50d79642b92fb175868d9dc0dfc86181d80f691e
export NDKBIN="<NDK r26b>/toolchains/llvm/prebuilt/windows-x86_64/bin"   # where you unpacked it
bash goggles-mods/dist-n3-video0/build.sh
```

The script checks the SHA-256 of both source files, runs one compiler command (the one in upstream `device/video0-rx/build.sh`):

```bash
aarch64-linux-android28-clang -O2 -Wall -Wextra -fPIE -pie -Wl,--export-dynamic n3_video0_rx.c -o n3_video0_rx -ldl
```

and stops with an error unless the result is byte for byte the committed `n3_video0_rx`. With `UPSTREAM=<an OpenN3Display checkout>` it first compares `src/` with that checkout at the pinned commit (`scripts/fetch_upstreams.ps1` clones one into `_upstream/OpenN3Display`).

Only NDK r26b gives these bytes. The receiver carries the compiler's id (`Android (10552028, based on r487747d) clang version 17.0.2`) and the NDK note `r26b 10909125`; NDK r26d builds a file of the same size with other bytes.

## How it was checked

23.12.2026 (lane 187-n3-whole): OpenN3Display at `a5dc3e0` (tag v0.6.3) was taken, and its three `device/video0-rx/` sources (`n3_video0_rx.c`, `v0_link.h`, `v0_rx_serve.h`) copied here unmodified. With NDK r26b (the same toolchain as the earlier v0.4.2 build) the command above built `e782bdf8…0689`. That is byte for byte the receiver OpenN3Display ships in `device/prebuilt/n3_video0_rx` and lists in its `device/prebuilt/SHA256SUMS.txt`, and the file committed here. No script of OpenN3Display was run; only the compiler. The bytes were not run on an N3 from this build; they are the same bytes OpenN3Display's users run on fw `01.00.0900`. (Earlier v0.4.2 build `ae4ce595…49eb` at commit `38f6c0d` is superseded.)

## Licensing

GPL-3.0-or-later, see `LICENSE`. The corresponding source of the binary is `src/` plus `build.sh` in this folder. Credited in [../../CREDITS.md](../../CREDITS.md), [../../THIRD_PARTY.md](../../THIRD_PARTY.md) and [../../NOTICE](../../NOTICE).
