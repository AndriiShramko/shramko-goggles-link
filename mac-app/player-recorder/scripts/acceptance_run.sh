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
# r5 (F-5) ownership contract:
#   - the recording is staged in a partial file owned by this execution (PID-unique,
#     same directory, same extension); the user-named output is written only after every
#     check has passed, so an interruption leaves no partial output behind;
#   - the exit trap removes only this execution's resources: the monitored process and
#     the partial file. Pre-existing user files, the finished output and intentionally
#     retained evidence are never touched;
#   - the destination is refused when it is a file *or a dangling symlink* (`-e` alone
#     follows links and misses a dangling one), and publishing never writes through a
#     symlink: a symlink at the destination is replaced as a link, its target is never
#     written to or deleted, and a directory is never deleted or written into.
#
# usage: scripts/acceptance_run.sh <fixture.h264> <out.mp4> <samples.csv>
#        ALLOW_OVERWRITE=1 scripts/acceptance_run.sh ...
set -u
FIXTURE="${1:?fixture .h264}"
OUTPUT="${2:?output .mp4}"
SAMPLES="${3:?samples csv}"
BIN="$(dirname "$0")/../.build/debug/gl-player"
OVERWRITE="${ALLOW_OVERWRITE:-0}"
PID=""
STAGED=""
INTERRUPTED=0

cd "$(dirname "$0")/.." || exit 1
swift build 2>/dev/null || { echo "acceptance: build failed"; exit 1; }

# r4/r5: an existing output — a file or a dangling symlink — is refused here, loudly,
# instead of being destroyed or written through.
if { [ -e "$OUTPUT" ] || [ -L "$OUTPUT" ]; } && [ "$OVERWRITE" != "1" ]; then
    echo "acceptance: $OUTPUT exists; refusing to replace it." \
         "Remove it or rerun with ALLOW_OVERWRITE=1." >&2
    exit 1
fi

# r5 (F-5): this execution's partial output. The PID makes it unique to this run, the
# same directory keeps the final move a rename, and the basename keeps the extension
# gl-player uses to pick the container.
STAGED="$(dirname "$OUTPUT")/.acceptance-partial.$$-$(basename "$OUTPUT")"
rm -f "$STAGED"

cleanup() {
    if [ -n "${PID:-}" ]; then
        kill "$PID" 2>/dev/null
        wait "$PID" 2>/dev/null
    fi
    # Only this execution's partial output is removed; nothing else is.
    if [ -n "${STAGED:-}" ]; then
        rm -f "$STAGED"
    fi
    return 0
}
trap cleanup EXIT
trap 'INTERRUPTED=1; cleanup' INT TERM

PASS=1
echo "start $(date -u +%FT%TZ)"
START=$(date +%s)
"$BIN" record "$FIXTURE" --out "$STAGED" &
PID=$!
: > "$SAMPLES"
while kill -0 "$PID" 2>/dev/null; do
    ps -p "$PID" -o %cpu=,rss= >> "$SAMPLES" 2>/dev/null
    sleep 5
done
wait "$PID"
STATUS=$?
PID=""
END=$(date +%s)

echo "exit $STATUS after $((END - START)) s wall (real-time pacing)"
if [ "$STATUS" -ne 0 ]; then
    echo "acceptance: gl-player exited $STATUS — recording failure" >&2
    PASS=0
fi
if [ "$INTERRUPTED" = "1" ]; then
    echo "acceptance: interrupted — this run's partial output was removed," \
         "no output was written" >&2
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
echo "recorded file (staged): $(stat -f '%z bytes' "$STAGED" 2>/dev/null || echo "MISSING")"

# Recorded file: existence, probe, picture count and duration (checked on the staged
# file, before anything touches the user-named output).
RECORDED_FRAMES=""
if ! ffprobe -v error -count_frames -select_streams v \
    -show_entries stream=codec_name,profile,width,height,avg_frame_rate,nb_read_frames \
    -show_entries format=duration,bit_rate -of default=noprint_wrappers=1 "$STAGED"; then
    echo "acceptance: ffprobe could not read the recorded file" >&2
    PASS=0
else
    RECORDED_FRAMES=$(ffprobe -v error -count_frames -select_streams v \
        -show_entries stream=nb_read_frames -of csv=p=0 "$STAGED")
fi

# Full decode of the recorded output: independent of the recorder's own status.
echo "decode check:"
if ffmpeg -v error -i "$STAGED" -f null -; then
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

# r5 (F-5): publish to the user-named output only after every check has passed.
if [ "$PASS" -ne 1 ]; then
    echo "acceptance: FAILED (the staged recording is discarded; $OUTPUT untouched)" >&2
    exit 1
fi
if [ -d "$OUTPUT" ] && [ ! -L "$OUTPUT" ]; then
    echo "acceptance: $OUTPUT is a directory — not replacing it" >&2
    exit 1
fi
if [ -L "$OUTPUT" ]; then
    # A symlink (live or dangling) at the destination is replaced as a link; its
    # target is never written to or deleted.
    rm -f "$OUTPUT" || { echo "acceptance: cannot replace the link at $OUTPUT" >&2; exit 1; }
fi
if [ -e "$OUTPUT" ]; then
    if [ "$OVERWRITE" = "1" ]; then
        mv -f "$STAGED" "$OUTPUT" || { echo "acceptance: cannot write $OUTPUT" >&2; exit 1; }
    else
        echo "acceptance: $OUTPUT appeared during the run; refusing to replace it" >&2
        exit 1
    fi
else
    mv "$STAGED" "$OUTPUT" || { echo "acceptance: cannot write $OUTPUT" >&2; exit 1; }
fi

echo "acceptance: PASS"
exit 0
