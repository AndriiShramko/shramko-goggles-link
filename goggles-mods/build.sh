#!/bin/bash
# Build the goggles-side Eyepiece receiver from natartos PR #5 sources using the
# Android NDK clang on Windows.
#
# Default (no N3):  output dist/  = loader + overlay/menu/zuim hooks + bridge,
#                   built from the pinned commit f51ba1d plus every
#                   patches/natartos-f51ba1d-fixes/*.patch (currently only the
#                   0001 double-free fix). This is the shared Goggles 3 / Goggles 2
#                   receiver and is byte-for-byte the v1.6.7 release build.
#
#   N3=1 bash build.sh
#                   output dist-n3/ = ONLY eyepiece_bridge, built from f51ba1d plus
#                   patches/natartos-f51ba1d-fixes/*.patch AND patches-n3/*.patch
#                   (adds 0002: the DJI Goggles N3 swdec -> ION NV12 -> VIDEO0 path,
#                   -K / -R modes). Used only by `--experimental-n3-stream`; never by
#                   the default Goggles 3 install. The six mod files are identical to
#                   dist/ and are not rebuilt here.
#
#   GENLOCK=1 bash build.sh
#                   output dist-genlock/ (not committed) = ONLY eyepiece_bridge, built from
#                   f51ba1d plus patches/natartos-f51ba1d-fixes/*.patch AND
#                   patches-genlock/*.patch (display sync for Goggles 3, off unless the bridge
#                   runs with EYEPIECE_GENLOCK=1). Nothing installs it. Not together with N3=1.
#
#   S3D=1 bash build.sh
#                   output dist-3d/ = ONLY eyepiece_bridge, built from f51ba1d plus
#                   patches/natartos-f51ba1d-fixes/*.patch AND patches-3d/*.patch
#                   (adds the -3 side-by-side stereo mode and -2). Used only by
#                   `--experimental-3d`; never by the default install. Not together with
#                   N3=1 or GENLOCK=1.
#
#   SRC  = optional: your own natartos source tree (built as is, no patches).
#   NDK  = Android NDK r26d for Windows (the committed dist/ is known for r26d only)
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
UPSTREAM="${UPSTREAM:-/c/dev/_upstream/natartos}"
PIN=f51ba1de3c288e4bd931928750f281b464577c9e
FIXES="$HERE/patches/natartos-f51ba1d-fixes"
N3FIXES="$HERE/patches-n3"
GENLOCKFIXES="$HERE/patches-genlock"
[ -z "${N3:-}" ] || [ -z "${GENLOCK:-}" ] || { echo "build: N3=1 and GENLOCK=1 change the same file, build them one at a time" >&2; exit 1; }
[ -z "${S3D:-}" ] || [ -z "${N3:-}${GENLOCK:-}" ] || { echo "build: S3D=1 is built alone (not with N3=1 or GENLOCK=1)" >&2; exit 1; }
S3DFIXES="$HERE/patches-3d"

# Patch set and output folder differ between the default build and the N3 build.
if [ -n "${N3:-}" ]; then
  PATCHDIRS=("$FIXES" "$N3FIXES")   # 0001 first, then the N3 0002 on top
  OUT="${OUT:-$HERE/dist-n3}"
  BUILD_MODS=0                      # N3 build: only the bridge differs from dist/
  echo "== N3 build: dist-n3/eyepiece_bridge (f51ba1d + fixes + patches-n3) =="
elif [ -n "${GENLOCK:-}" ]; then
  PATCHDIRS=("$FIXES" "$GENLOCKFIXES")   # 0001 first, then display sync on top
  OUT="${OUT:-$HERE/dist-genlock}"
  BUILD_MODS=0
  echo "== genlock build: dist-genlock/eyepiece_bridge (f51ba1d + fixes + patches-genlock) =="
elif [ -n "${S3D:-}" ]; then
  PATCHDIRS=("$FIXES" "$S3DFIXES")  # 0001 first, then the 3D 0002 on top
  OUT="${OUT:-$HERE/dist-3d}"
  BUILD_MODS=0                      # 3D build: only the bridge differs from dist/
  echo "== 3D build: dist-3d/eyepiece_bridge (f51ba1d + fixes + patches-3d) =="
else
  PATCHDIRS=("$FIXES")
  OUT="${OUT:-$HERE/dist}"
  BUILD_MODS=1
fi

if [ -z "${SRC:-}" ]; then
  [ "$(git -C "$UPSTREAM" rev-parse "$PIN^{commit}" 2>/dev/null)" = "$PIN" ] || { echo "build: $UPSTREAM has no commit $PIN (run scripts/fetch_upstreams.ps1)" >&2; exit 1; }
  SRC="$(mktemp -d)"
  trap 'rm -rf "$SRC"' EXIT
  git init -q "$SRC"
  git -c core.autocrlf=false -C "$UPSTREAM" archive --format=tar "$PIN" | tar -x -C "$SRC"
  echo "== patches on clean $PIN =="
  for dir in "${PATCHDIRS[@]}"; do
    for p in "$dir"/*.patch; do
      [ -e "$p" ] || continue
      git -C "$SRC" apply --check "$p" || { echo "build: patch $(basename "$p") does not apply to $PIN; nothing built" >&2; exit 1; }
      git -C "$SRC" apply "$p"
      echo "applied $(basename "$p")"
    done
  done
else
  echo "== SRC override: $SRC (no patches applied) =="
fi
NDKBIN="${NDKBIN:-/c/dev/_tools/android-ndk-r26d/toolchains/llvm/prebuilt/windows-x86_64/bin}"
CLANG="$NDKBIN/aarch64-linux-android28-clang.cmd"
STRIP="$NDKBIN/llvm-strip.exe"
mkdir -p "$OUT"

MOD_CFLAGS="-shared -fPIC -O2 -fno-builtin -nostdlib -I$SRC/include -I$SRC/mods"
BR="$SRC/mods/eyepiece/bridge"

if [ "$BUILD_MODS" = 1 ]; then
  echo "== loader =="
  "$CLANG" $MOD_CFLAGS -Wl,-soname,natartos_loader.so -o "$OUT/natartos_loader.so" "$SRC/src/natartos_loader.c"

  echo "== hook_overlay =="
  "$CLANG" $MOD_CFLAGS -Wl,-soname,hook_overlay.so -o "$OUT/hook_overlay.so" "$SRC/mods/overlay/mod.c"

  echo "== hook_menu =="
  "$CLANG" $MOD_CFLAGS -Wl,-soname,hook_menu.so -o "$OUT/hook_menu.so" "$SRC/mods/menu/mod.c"

  echo "== mod_zuim_eyepiece =="
  "$CLANG" $MOD_CFLAGS -Wl,-soname,mod_zuim_eyepiece.so -o "$OUT/mod_zuim_eyepiece.so" "$SRC/mods/eyepiece/mod.c"
fi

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
cd "$OUT" && ls | grep -v "^SHA256SUMS.txt$" | xargs sha256sum | tee SHA256SUMS.txt
