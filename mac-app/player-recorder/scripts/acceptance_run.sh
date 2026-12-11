#!/bin/bash
# Goggles Link #264 — the maintainer's ten-minute recording acceptance, reproducible.
#
# Records ten minutes of synthetic 1080p30 Annex-B H.264 (the issue's ffmpeg command at
# -t 600) through gl-player at REAL-TIME pacing, sampling CPU and memory while it runs,
# then validates the artifact with ffprobe/ffmpeg independently of the recorder's own
# success status.
#
# usage: scripts/acceptance_run.sh <fixture.h264> <out.mp4> <samples.csv>
set -u
FIXTURE="${1:?fixture .h264}"
OUTPUT="${2:?output .mp4}"
SAMPLES="${3:?samples csv}"
BIN="$(dirname "$0")/../.build/debug/gl-player"

cd "$(dirname "$0")/.." || exit 1
swift build 2>/dev/null || exit 1

echo "start $(date -u +%FT%TZ)"
START=$(date +%s)
"$BIN" record "$FIXTURE" --out "$OUTPUT" &
PID=$!
: > "$SAMPLES"
while kill -0 "$PID" 2>/dev/null; do
    ps -p "$PID" -o %cpu=,rss= >> "$SAMPLES" 2>/dev/null
    sleep 5
done
wait "$PID"
STATUS=$?
END=$(date +%s)

echo "exit $STATUS after $((END - START)) s wall (real-time pacing)"
echo "input:  $(ffprobe -v error -count_frames -select_streams v \
    -show_entries stream=nb_read_frames,avg_frame_rate,width,height -of csv=p=0 "$FIXTURE")"
echo "recorded file: $(stat -f '%z bytes' "$OUTPUT")"
ffprobe -v error -count_frames -select_streams v \
    -show_entries stream=codec_name,profile,width,height,avg_frame_rate,nb_read_frames \
    -show_entries format=duration,bit_rate -of default=noprint_wrappers=1 "$OUTPUT"
echo "decode check:"
ffmpeg -v error -i "$OUTPUT" -f null - && echo "  ffmpeg: all frames decode, exit 0"

python3 - "$SAMPLES" <<'PY'
import statistics, sys
rows = [l.split() for l in open(sys.argv[1]) if l.strip()]
cpu = [float(r[0]) for r in rows]
rss = [int(r[1]) for r in rows]
print(f"samples: {len(cpu)} every 5 s (ps kernel-decayed CPU estimate)")
print(f"cpu %:   min {min(cpu):.1f}  median {statistics.median(cpu):.1f}  "
      f"mean {statistics.mean(cpu):.1f}  max {max(cpu):.1f}")
print(f"rss MB:  first {rss[0]/1024:.1f}  median {statistics.median(rss)/1024:.1f}  "
      f"last {rss[-1]/1024:.1f}  max {max(rss)/1024:.1f}")
PY
