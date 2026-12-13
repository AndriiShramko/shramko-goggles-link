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
#   - the recording is staged in a partial file inside a directory that this execution
#     created (see r7-F4 below); the user-named output is written only after every
#     check has passed, so an interruption leaves no partial output behind;
#   - the exit trap removes only this execution's resources: the monitored process and
#     that directory with everything in it, including any staging or retained
#     (`*.unpublished-*`) file the monitored recorder created there (r7: a recorder
#     whose publication is refused keeps the finished recording under a visible name
#     and reports it; the name lives in this run's own directory, so the trap leaves
#     nothing behind — the recorder's report itself goes to this run's output);
#   - pre-existing user files, the finished output and intentionally
#     retained evidence are never touched;
#   - the destination is refused when it is a file *or a dangling symlink* (`-e` alone
#     follows links and misses a dangling one), and publishing never writes through a
#     symlink: a symlink at the destination is replaced as a link, its target is never
#     written to or deleted, and a directory is never deleted or written into.
#
# r6 (C4) publication contract:
#   - publishing is a single atomic system call (link(2) create-only, or rename(2) with
#     ALLOW_OVERWRITE=1), so a destination that appears during the run — file, symlink or
#     directory — is refused or, with ALLOW_OVERWRITE=1, replaced as an entry, never
#     written through, and there is no moment at which an existing destination is absent;
#   - on any refusal the staged recording is discarded by the exit trap and the
#     destination is left exactly as it was;
#   - not covered: a crash of the machine or of this shell between the checks and the
#     publication (SIGKILL, power loss: the trap cannot run) leaves the destination
#     unchanged but leaves this run's hidden directory `.acceptance-run.XXXXXX` behind;
#     no later run removes it, and it is safe to delete by hand; and a filesystem
#     without hard links refuses the create-only path.
#
# r7-F4 ownership contract (replaces the PID-derived names and globs):
#   - ownership is established by creation, not by a name pattern: the script makes a
#     private directory with `mktemp -d` (mkdir(2) is create-only, so the directory is
#     brand new and empty, and 0700) next to the destination, on the destination's
#     filesystem, so the final publication stays a single link(2) or rename(2);
#   - the staged recording, the recorder's own hidden staging file and any retained
#     `*.unpublished-*` file all live inside that directory, so one removal of that
#     directory is the whole cleanup. No glob is applied to the user's directory:
#     pre-existing files that happen to look like staging or retained files, files
#     left by an interrupted earlier run, and files of a concurrent run with a reused
#     PID are never matched, listed or removed;
#   - the directory is removed only if this execution created it (the variable is set
#     only after `mktemp` succeeded) and it is still a real directory, not a link.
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

# r7-F4: this execution's private work directory, created next to the destination so the
# final publication stays on one filesystem. mktemp -d fails rather than reuse a name, so
# nothing that existed before can be inside it. The staged file keeps the destination's
# basename, so gl-player picks the same container from the extension.
OUTDIR="$(dirname "$OUTPUT")"
WORK="$(mktemp -d "$OUTDIR/.acceptance-run.XXXXXX")" || {
    echo "acceptance: cannot create a work directory next to $OUTPUT" >&2
    exit 1
}
STAGED="$WORK/$(basename "$OUTPUT")"

cleanup() {
    if [ -n "${PID:-}" ]; then
        kill "$PID" 2>/dev/null
        wait "$PID" 2>/dev/null
    fi
    # Only what this execution created is removed: its work directory (the staged
    # recording and anything the monitored recorder staged or retained inside it).
    # WORK is set only after mktemp -d created it; nothing outside it is matched.
    if [ -n "${WORK:-}" ] && [ -d "$WORK" ] && [ ! -L "$WORK" ]; then
        rm -rf -- "$WORK"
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
# r6 (C4): the publication step is one system call, with no check before it that could
# go stale. Without ALLOW_OVERWRITE=1 the staged file is hard-linked to the destination:
# link(2) creates the destination only if nothing exists there, atomically, and fails for
# any existing entry (file, live or dangling symlink, directory) without touching it.
# With ALLOW_OVERWRITE=1 it is renamed over the destination: rename(2) is atomic (the
# destination is the old entry or the new file, never absent), replaces a symlink as a
# link without following it, and refuses a directory instead of moving the file into it.
# Exit codes of the helper: 3 destination exists, 4 destination is a directory, 5 the
# filesystem cannot hard-link (no non-atomic fallback is attempted), 1 anything else.
PUBLISH_RC=0
python3 -I - "$STAGED" "$OUTPUT" "$OVERWRITE" <<'PY' || PUBLISH_RC=$?
import errno, os, sys
staged, out, overwrite = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
try:
    if overwrite:
        os.replace(staged, out)
    else:
        os.link(staged, out)
except OSError as e:
    print(f"acceptance: publishing failed: {e.strerror}", file=sys.stderr)
    if e.errno == errno.EEXIST:
        raise SystemExit(3)
    if e.errno in (errno.EISDIR, errno.ENOTEMPTY):
        raise SystemExit(4)
    if e.errno in (errno.EPERM, errno.ENOTSUP, errno.EMLINK, errno.EXDEV):
        raise SystemExit(5)
    raise SystemExit(1)
if not overwrite:
    try:
        os.unlink(staged)   # the destination now holds the only wanted link
    except OSError:
        pass                # a leftover staged name is removed by the exit trap
PY
case "$PUBLISH_RC" in
    0) ;;
    3) echo "acceptance: $OUTPUT exists or appeared during the run; refusing to replace it" \
            "(the staged recording is discarded; $OUTPUT untouched)" >&2; exit 1 ;;
    4) echo "acceptance: $OUTPUT is a directory — not replacing it" >&2; exit 1 ;;
    5) echo "acceptance: this filesystem cannot create-only publish (no hard links);" \
            "nothing was written to $OUTPUT; rerun with ALLOW_OVERWRITE=1 if replacing is intended" >&2; exit 1 ;;
    *) echo "acceptance: cannot write $OUTPUT" >&2; exit 1 ;;
esac

echo "acceptance: PASS"
exit 0
