#!/bin/bash
# Goggles Link #264 r4 — negative controls for the acceptance harness and the CLI.
#
# Every control *must fail*: each one drives a known failure (an invalid argument, an
# unreadable input, a recording that cannot be created, an unauthorised overwrite, a
# missing file for an external validator). A control that unexpectedly succeeds means
# either a defect has returned or the harness would report a false PASS — the script
# exits non-zero in that case. Each control is short (a couple of synthetic seconds),
# uses no goggles and no network, and deletes only its own scratch directory.
#
# Against the r3 predecessor several of these controls detect real defects (see
# FINDINGS-DISPOSITION.md): r3 exits 0 on invalid frame rates, destroys an existing
# output, and exits 0 when the recording cannot be finalised.
#
# usage: scripts/acceptance_negative_controls.sh
set -u
BIN="$(dirname "$0")/../.build/debug/gl-player"
SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/gl-player-negctl.XXXXXX")"
trap 'rm -rf "$SCRATCH"' EXIT INT TERM

cd "$(dirname "$0")/.." || exit 1
swift build 2>/dev/null || { echo "negctl: build failed"; exit 1; }

FAILURES=0

control() {
    # control <name> <expected: fail|succeed> <command...>
    local name="$1"; shift
    local expected="$1"; shift
    "$@" > "$SCRATCH/last.log" 2>&1
    local status=$?
    if [ "$expected" = "fail" ] && [ "$status" -ne 0 ]; then
        echo "PASS  $name (exit $status as required)"
    elif [ "$expected" = "succeed" ] && [ "$status" -eq 0 ]; then
        echo "PASS  $name (exit 0 as required)"
    else
        echo "FAIL  $name (exit $status, expected to $expected)"
        sed 's/^/      /' "$SCRATCH/last.log"
        FAILURES=$((FAILURES + 1))
    fi
}

# A short fixture: one second of the maintainer's synthetic stream.
FIXTURE="$SCRATCH/short.h264"
ffmpeg -v error -y -f lavfi -i testsrc2=size=640x360:rate=30 -t 1 \
       -c:v libx264 -bf 0 -g 30 -pix_fmt yuv420p "$FIXTURE" || {
    echo "negctl: cannot make the fixture"; exit 1
}

# C1: invalid frame rates must be refused (non-finite, zero, negative, unparseable).
control "--fps 0 is refused" fail "$BIN" record "$FIXTURE" --out "$SCRATCH/a.mp4" --fps 0
control "--fps -30 is refused" fail "$BIN" record "$FIXTURE" --out "$SCRATCH/a.mp4" --fps -30
control "--fps nan is refused" fail "$BIN" record "$FIXTURE" --out "$SCRATCH/a.mp4" --fps nan
control "--fps abc is refused" fail "$BIN" record "$FIXTURE" --out "$SCRATCH/a.mp4" --fps abc

# C2: an unreadable input must fail the run.
control "a missing input fails the run" fail "$BIN" record "$SCRATCH/no-such.h264" --out "$SCRATCH/b.mp4"

# C3: a recording that cannot be created must fail the run (output inside a directory
# that does not exist: the writer fails on the first key picture and finalisation fails).
control "an uncreatable recording fails the run" fail \
    "$BIN" record "$FIXTURE" --out "$SCRATCH/no-such-dir/out.mp4"

# C4: an existing destination is refused by default and must survive intact.
echo "user data" > "$SCRATCH/existing.mp4"
control "an existing output is refused without --overwrite" fail \
    "$BIN" record "$FIXTURE" --out "$SCRATCH/existing.mp4"
if [ "$(cat "$SCRATCH/existing.mp4")" != "user data" ]; then
    echo "FAIL  the existing output was modified without --overwrite"
    FAILURES=$((FAILURES + 1))
else
    echo "PASS  the existing output survived untouched"
fi

# C5: authorised overwrite is the only way through, and it must succeed.
control "--overwrite replaces the destination and records" succeed \
    "$BIN" record "$FIXTURE" --out "$SCRATCH/existing.mp4" --overwrite --fps 30

# C6: the external validators themselves must be part of the contract: a check script
# that ignores a failing ffprobe would report a false PASS.
control "ffprobe on a missing file fails" fail ffprobe -v error "$SCRATCH/no-such.mp4"
control "ffmpeg on a missing file fails" fail ffmpeg -v error -i "$SCRATCH/no-such.mp4" -f null -

# C7: the acceptance script refuses to replace an existing output itself.
control "acceptance_run.sh refuses an existing output" fail \
    scripts/acceptance_run.sh "$FIXTURE" "$SCRATCH/existing.mp4" "$SCRATCH/samples.csv"

echo ""
if [ "$FAILURES" -eq 0 ]; then
    echo "negative controls: all controls behaved as required"
    exit 0
fi
echo "negative controls: $FAILURES control(s) DID NOT behave as required"
exit 1
