#!/usr/bin/env bash
# Spare FFmpeg for NVIDIA drivers whose NVENC API stops at 13.0 (train 1.7.0 I3 part 2).
#
# STATUS: DESIGN STAGE. This script was written in train 1.7.0 and has NOT been run yet; the spare is not
# shipped and not used by the program. It slips to 1.7.1 (docs/wip/170-l2.md, "Spare FFmpeg design").
#
# Why: the bundled FFmpeg 9.1 is built against NVENC API 13.1 (driver 610+). NVIDIA's drivers for GTX 900/10,
# TITAN X/Xp/V and Quadro M/P/GV end before 610, so on those cards NVENC does not open ("Required: 13.1 Found:
# 13.0") and the processor encodes. The same FFmpeg 9.1 source built against nv-codec-headers 13.0 asks only
# for API 13.0.
#
# Provenance rules (the public-surface rules of the project):
# - built here, from pinned upstream tags whose commits are checked below (a moved tag stops the build);
# - no third-party binary, nothing downloaded but the two upstream git repositories;
# - LGPL 2.1+ build: no --enable-gpl, no --enable-nonfree, no external libraries (checked after configure);
# - next to the binary: its SHA-256 and configure line (SOURCE file), the license texts, and the exact sources
#   (git archive of both pinned commits);
# - the SHA-256 printed here is then written into the program and the build script, which check it before use
#   (mismatch = stop and delete the file). That part is 1.7.1 work, after the checks in the status file pass.
#
# Runs on Ubuntu with mingw-w64 (apt: mingw-w64 make nasm pkg-config git xz-utils), as a script or as a CI job.
# Usage: scripts/build_ffmpeg_nvenc130.sh [OUT_DIR]   (default: ./ffmpeg-nvenc130-out)
set -euo pipefail

FFMPEG_REPO=https://github.com/FFmpeg/FFmpeg.git
FFMPEG_TAG=n9.1
FFMPEG_COMMIT=74e4393595cf2b5857f0da925c4e0dd74ea306e5      # git ls-remote, refs/tags/n9.1^{} (12.12.2026)
NVH_REPO=https://github.com/FFmpeg/nv-codec-headers.git
NVH_TAG=n13.0.19.1
NVH_COMMIT=88fee5c37318c991a8762d423530f91681e32e3a         # git ls-remote, refs/tags/n13.0.19.1^{} (12.12.2026)

OUT=$(realpath -m "${1:-ffmpeg-nvenc130-out}")
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$OUT"

fetch() {   # repo tag commit dir: shallow clone of the tag, stop unless HEAD is the pinned commit
    git -c advice.detachedHead=false clone --quiet --depth 1 --branch "$2" "$1" "$4"
    local head
    head=$(git -C "$4" rev-parse HEAD)
    if [ "$head" != "$3" ]; then
        echo "STOP: $1 tag $2 is $head, pinned $3" >&2
        exit 1
    fi
}

fetch "$NVH_REPO" "$NVH_TAG" "$NVH_COMMIT" "$WORK/nv-codec-headers"
fetch "$FFMPEG_REPO" "$FFMPEG_TAG" "$FFMPEG_COMMIT" "$WORK/ffmpeg"

make -C "$WORK/nv-codec-headers" PREFIX="$WORK/prefix" install >/dev/null
export PKG_CONFIG_PATH="$WORK/prefix/lib/pkgconfig"
NVH_VERSION=$(pkg-config --modversion ffnvcodec)
case "$NVH_VERSION" in
    13.0.*) ;;
    *) echo "STOP: ffnvcodec is $NVH_VERSION, not 13.0.x" >&2; exit 1 ;;
esac

# What the sender uses on Windows (eyepiece-pc/eyepiece_pc.py, capture_win.py): ddagrab/gdigrab in, the GPU and
# CPU fit filters, h264_nvenc, raw H.264 / FLV / null out, -stats_enc_post, and trace_headers for the #300 check.
CONFIGURE=(
    --target-os=mingw32 --arch=x86_64 --cross-prefix=x86_64-w64-mingw32- --pkg-config=pkg-config
    --enable-static --disable-shared --disable-autodetect --disable-everything --disable-doc --disable-debug
    --disable-network --enable-w32threads --enable-d3d11va --enable-ffnvcodec --enable-nvenc
    --enable-encoder=h264_nvenc,rawvideo,wrapped_avframe
    --enable-decoder=h264,rawvideo,bmp
    --enable-parser=h264
    --enable-bsf=trace_headers,h264_metadata
    --enable-demuxer=h264,rawvideo
    --enable-muxer=h264,flv,null,framehash,rawvideo
    --enable-protocol=file,pipe
    --enable-indev=lavfi,gdigrab
    --enable-filter=ddagrab,hwdownload,hwupload,hwmap,format,scale,scale_d3d11,pad,crop,setpts,setparams,fps,testsrc2,null
)
(cd "$WORK/ffmpeg" && ./configure --prefix="$WORK/install" "${CONFIGURE[@]}" >"$WORK/configure.log")
if grep -Eq '^#define CONFIG_(GPL|NONFREE) 1' "$WORK/ffmpeg/config.h"; then
    echo "STOP: the configured build is GPL or nonfree; this spare must be LGPL" >&2
    exit 1
fi
for need in CONFIG_H264_NVENC_ENCODER CONFIG_DDAGRAB_FILTER CONFIG_TRACE_HEADERS_BSF; do
    grep -q "^#define $need 1" "$WORK/ffmpeg/config.h" || { echo "STOP: $need is off" >&2; exit 1; }
done
make -C "$WORK/ffmpeg" -j"$(nproc)" >/dev/null
make -C "$WORK/ffmpeg" install >/dev/null

cp "$WORK/install/bin/ffmpeg.exe" "$OUT/ffmpeg-nvenc130.exe"
cp "$WORK/ffmpeg/COPYING.LGPLv2.1" "$OUT/ffmpeg-nvenc130-COPYING.LGPLv2.1.txt"
cp "$WORK/ffmpeg/LICENSE.md" "$OUT/ffmpeg-nvenc130-LICENSE.md"
head -n 30 "$WORK/nv-codec-headers/include/ffnvcodec/nvEncodeAPI.h" >"$OUT/nv-codec-headers-LICENSE-header.txt"
git -C "$WORK/ffmpeg" archive --format=tar --prefix="ffmpeg-$FFMPEG_TAG/" HEAD | xz -9 >"$OUT/ffmpeg-$FFMPEG_TAG-src.tar.xz"
git -C "$WORK/nv-codec-headers" archive --format=tar --prefix="nv-codec-headers-$NVH_TAG/" HEAD |
    xz -9 >"$OUT/nv-codec-headers-$NVH_TAG-src.tar.xz"

SHA=$(sha256sum "$OUT/ffmpeg-nvenc130.exe" | cut -d' ' -f1)
{
    echo "Spare FFmpeg for NVIDIA drivers with NVENC API 13.0 (separate program, not linked)"
    echo "Built by scripts/build_ffmpeg_nvenc130.sh of Shramko Goggles Link"
    echo
    echo "FFmpeg:            $FFMPEG_REPO tag $FFMPEG_TAG commit $FFMPEG_COMMIT"
    echo "nv-codec-headers:  $NVH_REPO tag $NVH_TAG commit $NVH_COMMIT (ffnvcodec $NVH_VERSION)"
    echo "License: LGPL 2.1 or later (no --enable-gpl, no --enable-nonfree; checked in config.h)"
    echo "Sources: ffmpeg-$FFMPEG_TAG-src.tar.xz and nv-codec-headers-$NVH_TAG-src.tar.xz next to this file"
    echo "Compiler: $(x86_64-w64-mingw32-gcc --version | head -n 1)"
    echo "configure: ${CONFIGURE[*]}"
    echo
    echo "SHA-256 of ffmpeg-nvenc130.exe: $SHA"
    echo "Size: $(stat -c %s "$OUT/ffmpeg-nvenc130.exe") bytes"
} >"$OUT/ffmpeg-nvenc130-SOURCE.txt"
echo "SHA256 $SHA"
