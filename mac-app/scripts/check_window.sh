#!/bin/bash
# What the goggles get of one window, on a Mac with a screen (no goggles): the capture helper of a built app takes a
# white window that minimises itself after 6 s and is gone after 14 s.
#
#   mac-app/scripts/check_window.sh "<path>/Shramko Goggles Link.app"
#
# Expected: white, then black (never the old picture) while the window is minimised, then the helper ends by itself with
# "the chosen window is not open any more".
#
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
set -euo pipefail

APP="$1"
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d)"
probe=""
trap '[ -z "$probe" ] || kill "$probe" 2>/dev/null || true; rm -rf "$WORK"' EXIT

swiftc -swift-version 5 -o "$WORK/probe" "$HERE/probe_window.swift" 2> "$WORK/swiftc.txt" \
  || { cat "$WORK/swiftc.txt"; exit 1; }
"$WORK/probe" > "$WORK/id.txt" &
probe=$!
for _ in $(seq 25); do [ -s "$WORK/id.txt" ] && break; sleep 0.2; done
id="$(head -1 "$WORK/id.txt")"
echo "window $id"

code=0
perl -e 'alarm 40; exec @ARGV' "$APP/Contents/MacOS/gl-capture" stream --window "$id" --fps 50 --mbit 20 \
  --keyframe-seconds 1 > "$WORK/out.h264" 2> "$WORK/err.txt" || code=$?
echo "gl-capture: exit $code, $(tail -1 "$WORK/err.txt")"
"$APP/Contents/Resources/bin/ffmpeg" -hide_banner -loglevel error -r 50 -i "$WORK/out.h264" \
  -vf "select='not(mod(n,50))',signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=$WORK/y.txt" -f null - || true
luma="$(sed -n 's/.*YAVG=\([0-9]*\).*/\1/p' "$WORK/y.txt" | tr '\n' ' ')"
echo "brightness, once a second of stream: $luma"

first="$(echo "$luma" | awk '{print $2}')"
last="$(echo "$luma" | awk '{print $NF}')"
[ "${first:-0}" -gt 60 ] || { echo "ERROR: the window was not captured"; exit 1; }
[ "${last:-99}" -le 20 ] || { echo "ERROR: the goggles would keep the old picture of a minimised window"; exit 1; }
[ "$code" = 1 ] && grep -q 'the chosen window is not open any more' "$WORK/err.txt" \
  || { echo "ERROR: the helper did not name the closed window"; exit 1; }
echo "ok  a minimised window is black, a closed one ends the capture with its own words"
