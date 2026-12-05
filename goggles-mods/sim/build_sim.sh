#!/bin/bash
# Build the goggles simulator: eyepiece_bridge (natartos sources, optionally with
# the low-latency patches) + fake_hal.c, as a static x86-64 binary that runs on
# Linux or WSL2. Test tool only; never deployed to goggles.
#
#   SRC=<natartos checkout>  NDKBIN=<NDK llvm bin dir>  bash build_sim.sh [OUT]
#
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="${SRC:-/c/dev/_upstream/natartos}"
NDKBIN="${NDKBIN:-/c/dev/_tools/android-ndk-r26d/toolchains/llvm/prebuilt/windows-x86_64/bin}"
OUT="${1:-$HERE/out}"
mkdir -p "$OUT"
CLANG="$NDKBIN/x86_64-linux-android28-clang"
[ -x "$CLANG" ] || CLANG="$CLANG.cmd"
BR="$SRC/mods/eyepiece/bridge"
FAKE="-Ddlopen=fake_dlopen -Ddlsym=fake_dlsym -Ddlerror=fake_dlerror"
"$CLANG" -static -O2 -g -Wall -Wextra -Wno-unused-parameter -std=gnu11 $FAKE -I"$BR" \
  -o "$OUT/eyepiece_bridge_sim" \
  "$HERE/sim_bridge.c" "$HERE/fake_hal.c" "$BR/swdec.c" "$BR/hwdec.c" "$BR/dispout.c" \
  "$BR/yuv2fb.c" "$BR/fbout.c" "$BR/fbtext.c" "$BR/headtrack.c" -lm
echo "built $OUT/eyepiece_bridge_sim"
