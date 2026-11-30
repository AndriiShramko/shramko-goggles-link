#!/bin/bash
# Build the goggles-side Eyepiece receiver from natartos PR #5 sources using the Android NDK clang
# on macOS. Output: dist/ (loader + overlay hook + bridge). Only needed to rebuild the receiver;
# the prebuilt binaries are committed in dist/.
#
#   SRC     natartos checkout (default: ../_upstream/natartos, see scripts/fetch_upstreams.sh)
#   NDKBIN  bin folder of the Android NDK r26+ toolchain (default: the newest NDK that Android
#           Studio installed under ~/Library/Android/sdk/ndk)
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="${SRC:-$HERE/../_upstream/natartos}"
if [ -z "${NDKBIN:-}" ]; then
  NDK="$(ls -d "$HOME"/Library/Android/sdk/ndk/* 2>/dev/null | sort | tail -1)"
  NDKBIN="$NDK/toolchains/llvm/prebuilt/darwin-x86_64/bin"
fi
OUT="${OUT:-$HERE/dist}"
CLANG="$NDKBIN/aarch64-linux-android28-clang"
STRIP="$NDKBIN/llvm-strip"
[ -x "$CLANG" ] || { echo "Android NDK not found (set NDKBIN to its toolchains/llvm/prebuilt/darwin-x86_64/bin)"; exit 1; }
[ -d "$SRC" ] || { echo "natartos sources not found at $SRC (run scripts/fetch_upstreams.sh)"; exit 1; }
mkdir -p "$OUT"

MOD_CFLAGS="-shared -fPIC -O2 -fno-builtin -nostdlib -I$SRC/include -I$SRC/mods"
BR="$SRC/mods/eyepiece/bridge"

echo "== loader =="
"$CLANG" $MOD_CFLAGS -Wl,-soname,natartos_loader.so -o "$OUT/natartos_loader.so" "$SRC/src/natartos_loader.c"

echo "== hook_overlay =="
"$CLANG" $MOD_CFLAGS -Wl,-soname,hook_overlay.so -o "$OUT/hook_overlay.so" "$SRC/mods/overlay/mod.c"

echo "== hook_menu =="
"$CLANG" $MOD_CFLAGS -Wl,-soname,hook_menu.so -o "$OUT/hook_menu.so" "$SRC/mods/menu/mod.c"

echo "== mod_zuim_eyepiece =="
"$CLANG" $MOD_CFLAGS -Wl,-soname,mod_zuim_eyepiece.so -o "$OUT/mod_zuim_eyepiece.so" "$SRC/mods/eyepiece/mod.c"

echo "== eyepiece_bridge =="
"$CLANG" -O2 -Wall -Wextra -Wno-unused-parameter -std=gnu11 \
  -ffunction-sections -fdata-sections -Wl,--gc-sections \
  -o "$OUT/eyepiece_bridge" \
  "$BR/eyepiece_bridge.c" "$BR/swdec.c" "$BR/hwdec.c" "$BR/dispout.c" \
  "$BR/yuv2fb.c" "$BR/fbout.c" "$BR/fbtext.c" "$BR/headtrack.c" \
  -ldl -lm
"$STRIP" "$OUT/eyepiece_bridge" 2>/dev/null || true

echo "== dist =="
ls -la "$OUT"
cd "$OUT" && rm -f SHA256SUMS.txt && shasum -a 256 * | tee SHA256SUMS.txt
