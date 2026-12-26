#!/bin/bash
# Rebuild goggles-mods/dist-n3-video0/n3_video0_rx from the sources next to it (src/) and check that
# the result is byte for byte the committed file.
#
# Sources: src/n3_video0_rx.c, src/v0_link.h and src/v0_rx_serve.h are nitinbngowda/OpenN3Display
#          device/video0-rx/ at commit a5dc3e0a7d5b23c7fd529337a36161dfc95c0b5a (tag v0.6.3), unmodified,
#          GPL-3.0-or-later (LICENSE next to this script). Their SHA-256 are checked below.
# Toolchain: the official Android NDK r26b (Pkg.Revision 26.1.10909125) for Windows,
#          https://dl.google.com/android/repository/android-ndk-r26b-windows.zip
#          size 661624075, SHA-1 17453c61a59e848cffb8634f2c7b322417f1732e (Google's repository2-3.xml),
#          SHA-256 a478d43d4a45d0d345cda6be50d79642b92fb175868d9dc0dfc86181d80f691e.
#          Only r26b gives these bytes: the binary carries r26b's clang id (Android 10552028, clang
#          17.0.2) in .comment and the NDK note "r26b 10909125". NDK r26d builds other bytes.
# Command: the compiler line of upstream device/video0-rx/build.sh, without its manifest rewrite.
#
#   NDKBIN   = the r26b toolchain bin folder (default below)
#   OUT      = output folder (default: a temporary folder, removed afterwards; the committed
#              file is never overwritten)
#   UPSTREAM = optional OpenN3Display checkout (scripts/fetch_upstreams.ps1 puts one in _upstream/):
#              src/ is first compared with its device/video0-rx/ files at the pinned commit
# Part of Shramko Goggles Link (AGPL-3.0-or-later); the sources it builds are GPL-3.0-or-later.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
PIN=a5dc3e0a7d5b23c7fd529337a36161dfc95c0b5a
EXPECT=e782bdf82ee717d8882f9449e1c7204262514e212f6c732b0b44a0d9e4f90689
NDKBIN="${NDKBIN:-/c/dev/_tools/android-ndk-r26b/toolchains/llvm/prebuilt/windows-x86_64/bin}"
CLANG="$NDKBIN/aarch64-linux-android28-clang.cmd"
[ -e "$CLANG" ] || CLANG="$NDKBIN/aarch64-linux-android28-clang"

echo "== sources (OpenN3Display $PIN, device/video0-rx/) =="
(cd "$HERE/src" && sha256sum -c <<'SUMS'
4b6e9d99d6afe5912dfe4694f1a17795a27aefb879e8affed5aab0d172db1131  n3_video0_rx.c
aa92c347628f040d1aed3b07605076959aa5757353f60f001c7bf40109f39a65  v0_link.h
80ce10c071e77b06e8d4d8f413a5ff4d431cde2f2dc38c7b49f41b44e7e8b264  v0_rx_serve.h
SUMS
)
if [ -n "${UPSTREAM:-}" ]; then
  for f in n3_video0_rx.c v0_link.h v0_rx_serve.h; do
    git -C "$UPSTREAM" show "$PIN:device/video0-rx/$f" | cmp - "$HERE/src/$f"
  done
  echo "src/ equals $UPSTREAM at $PIN"
fi

echo "== toolchain =="
"$CLANG" --version | head -1

if [ -z "${OUT:-}" ]; then
  OUT="$(mktemp -d)"
  trap 'rm -rf "$OUT"' EXIT
fi
mkdir -p "$OUT"

echo "== n3_video0_rx =="
cd "$HERE/src"
"$CLANG" -O2 -Wall -Wextra -fPIE -pie -Wl,--export-dynamic n3_video0_rx.c -o "$OUT/n3_video0_rx" -ldl

GOT="$(sha256sum "$OUT/n3_video0_rx" | awk '{print $1}')"
echo "built     $GOT"
echo "committed $(sha256sum "$HERE/n3_video0_rx" | awk '{print $1}')"
if [ "$GOT" = "$EXPECT" ] && cmp -s "$OUT/n3_video0_rx" "$HERE/n3_video0_rx"; then
  echo "IDENTICAL: the committed n3_video0_rx is this build, byte for byte"
else
  echo "DIFFERENT: expected $EXPECT (NDK r26b); see README.md" >&2
  exit 1
fi
