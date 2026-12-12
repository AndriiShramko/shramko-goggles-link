#!/bin/bash
# Goggles Link #264 — the recording acceptance, reproducible.
#
# Records synthetic 1080p30 Annex-B H.264 (the issue's ffmpeg command) through gl-player
# at REAL-TIME pacing, sampling CPU and memory while it runs, then validates the artifact
# with ffprobe/ffmpeg independently of the recorder's own success status.
#
# r4 (R4-SCRIPT) correctness contract:
#   - a recording failure (a non-zero gl-player exit) fails this script;
#   - a failed ffprobe or ffmpeg decode check fails this script;
#   - a recorded picture count that differs from the input's fails this script;
#   - the monitored process is killed and reaped on every exit path (trap), success or
#     failure, so no gl-player is left running behind the script;
#   - an existing output is never silently replaced: remove it yourself or set
#     ALLOW_OVERWRITE=1 (which passes the explicit --overwrite to gl-player).
#
# usage: scripts/acceptance_run.sh <fixture.h264> <out.mp4> <samples.csv>
#        ALLOW_OVERWRITE=1 scripts/acceptance_run.sh ...
set -u
FIXTURE="${1:?fixture .h264}"
OUTPUT="${2:?output .mp4}"
SAMPLES="${3:?samples csv}"
BIN="$(dirname "$0")/../.build/debug/gl-player"
OVERWRITE="${ALLOW_OVERWRITE:-0}"

cd "$(dirname "$0")/.." || exit 1
swift build 2>/dev/null || { echo "acceptance: build failed"; exit 1; }

# r4: an existing output is refused here, loudly, instead of being destroyed.
if [ -e "$OUTPUT" ] && [ "$OVERWRITE" != "1" ]; then
    echo "acceptance: $OUTPUT exists; refusing to replace it." \
         "Remove it or rerun with ALLOW_OVERWRITE=1." >&2
    exit 1
fi

PASS=1
echo "start $(date -u +%FT%TZ)"
START=$(date +%s)
if [ "$OVERWRITE" = "1" ]; then
    "$BIN" record "$FIXTURE" --out "$OUTPUT" --overwrite &
else
    "$BIN" record "$FIXTURE" --out "$OUTPUT" &
fi
PID=$!
# r4: whatever happens next, the monitored process is cleaned up.
trap '[ -n "${PID:-}" ] && kill "$PID" 2>/dev/null; wait "$PID" 2>/dev/null' EXIT INT TERM
: > "$SAMPLES"
while kill -0 "$PID" 2>/dev/null; do
    ps -p "$PID" -o %cpu=,rss= >> "$SAMPLES" 2>/dev/null
    sleep 5
done
wait "$PID"
STATUS=$?
trap - EXIT INT TERM
END=$(date +%s)

echo "exit $STATUS after $((END - START)) s wall (real-time pacing)"
if [ "$STATUS" -ne 0 ]; then
    echo "acceptance: gl-player exited $STATUS — recording failure" >&2
    PASS=0
fi

# Input picture count, read independently of the recorder.
INPUT_FRAMES=$(ffprobe -v error -count_frames -select_streams v \
    -show_entries stream=nb_read_frames -of csv=p=0 "$FIXTURE") || {
    echo "acceptance: ffprobe could not read the input fixture" >&2
    PASS=0
    INPUT_FRAMES=""
}
echo "input:  $(ffprobe -v error -count_frames -select_streams v \
    -show_entries stream=nb_read_frames,avg_frame_rate,width,height -of csv=p=0 "$FIXTURE" 2>/dev/null)"
echo "recorded file: $(stat -f '%z bytes' "$OUTPUT" 2>/dev/null || echo "MISSING")"

# Recorded file: existence, probe, picture count and duration.
RECORDED_FRAMES=""
if ! ffprobe -v error -count_frames -select_streams v \
    -show_entries stream=codec_name,profile,width,height,avg_frame_rate,nb_read_frames \
    -show_entries format=duration,bit_rate -of default=noprint_wrappers=1 "$OUTPUT"; then
    echo "acceptance: ffprobe could not read the recorded file" >&2
    PASS=0
else
    RECORDED_FRAMES=$(ffprobe -v error -count_frames -select_streams v \
        -show_entries stream=nb_read_frames -of csv=p=0 "$OUTPUT")
fi

# Full decode of the recorded output: independent of the recorder's own status.
echo "decode check:"
if ffmpeg -v error -i "$OUTPUT" -f null -; then
    echo "  ffmpeg: all frames decode, exit 0"
else
    echo "  ffmpeg: DECODE FAILED" >&2
    PASS=0
fi

# r4: the counts must agree; a mismatch is an acceptance failure, not a note.
if [ -n "$INPUT_FRAMES" ] && [ -n "$RECORDED_FRAMES" ]; then
    if [ "$INPUT_FRAMES" != "$RECORDED_FRAMES" ]; then
        echo "acceptance: recorded $RECORDED_FRAMES of $INPUT_FRAMES pictures — FAIL" >&2
        PASS=0
    else
        echo "acceptance: recorded $RECORDED_FRAMES of $INPUT_FRAMES pictures — match"
    fi
fi

python3 - "$SAMPLES" <<'PY'
import statistics, sys
rows = [l.split() for l in open(sys.argv[1]) if l.strip()]
if not rows:
    print("samples: none collected"); raise SystemExit(0)
cpu = [float(r[0]) for r in rows]
rss = [int(r[1]) for r in rows]
print(f"samples: {len(cpu)} every 5 s (ps kernel-decayed CPU estimate)")
print(f"cpu %:   min {min(cpu):.1f}  median {statistics.median(cpu):.1f}  "
      f"mean {statistics.mean(cpu):.1f}  max {max(cpu):.1f}")
print(f"rss MB:  first {rss[0]/1024:.1f}  median {statistics.median(rss)/1024:.1f}  "
      f"last {rss[-1]/1024:.1f}  max {max(rss)/1024:.1f}")
PY

if [ "$PASS" -ne 1 ]; then
    echo "acceptance: FAILED" >&2
    exit 1
fi
echo "acceptance: PASS"
exit 0
