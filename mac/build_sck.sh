#!/bin/bash
# Build the ScreenCaptureKit helper (lower-latency screen capture). Needs Xcode or the
# Command Line Tools (xcode-select --install). The streamer uses it automatically once built.
set -e
cd "$(dirname "$0")"
mkdir -p bin
swiftc -O -o bin/sck-h264 sck-h264/main.swift \
  -framework ScreenCaptureKit -framework VideoToolbox -framework CoreMedia -framework CoreVideo
echo "built mac/bin/sck-h264"
