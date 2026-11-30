#!/bin/bash
# Compile the native capture helper (ScreenCaptureKit + VideoToolbox). Needs the Swift compiler from
# Apple's Command Line Tools (xcode-select --install). Usage: build.sh [output path]
# The helper is optional: without it the app uses its ffmpeg pipelines.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-$HERE/sgl-capture}"
SWIFTC="$(xcrun -f swiftc 2>/dev/null || command -v swiftc || true)"
[ -n "$SWIFTC" ] || { echo "no Swift compiler (run: xcode-select --install)"; exit 1; }
"$SWIFTC" -O -o "$OUT" "$HERE/sgl-capture.swift"
chmod 755 "$OUT"
echo "built $OUT"
