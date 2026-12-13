#!/bin/bash
# Goggles Link #264 r4 (extended r5, r6, r7) — negative controls for the acceptance harness and the CLI.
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

# r5 (F-3): a zero-picture recording with an explicitly authorised overwrite must fail
# and must NOT destroy the existing file (the r4 behaviour exited 0 with the file gone).
printf '\x00\x00\x00\x01\x41\x88\x11' > "$SCRATCH/junk.h264"
echo "user data" > "$SCRATCH/zero.mp4"
control "a zero-picture recording with --overwrite fails" fail \
    "$BIN" record "$SCRATCH/junk.h264" --out "$SCRATCH/zero.mp4" --overwrite
if [ "$(cat "$SCRATCH/zero.mp4")" = "user data" ]; then
    echo "PASS  the existing output survived a failed zero-picture overwrite"
else
    echo "FAIL  the existing output was destroyed by a zero-picture overwrite"
    FAILURES=$((FAILURES + 1))
fi
if ls "$SCRATCH"/.gl-player-partial-* >/dev/null 2>&1; then
    echo "FAIL  a staging file was left behind by the failed recording"
    FAILURES=$((FAILURES + 1))
else
    echo "PASS  no staging file was left behind by the failed recording"
fi

# r5 (F-5): a dangling symlink at the destination is refused without --overwrite
# (never written through), and with --overwrite the link is replaced while its
# dangling target is never created.
ln -s "$SCRATCH/no-such-target.mp4" "$SCRATCH/dangling.mp4"
control "a dangling destination symlink is refused without --overwrite" fail \
    "$BIN" record "$FIXTURE" --out "$SCRATCH/dangling.mp4"
if [ -L "$SCRATCH/dangling.mp4" ] && [ ! -e "$SCRATCH/no-such-target.mp4" ]; then
    echo "PASS  the dangling link survived and its target was never created"
else
    echo "FAIL  the dangling link was written through or replaced"
    FAILURES=$((FAILURES + 1))
fi
control "--overwrite replaces the dangling link and records" succeed \
    "$BIN" record "$FIXTURE" --out "$SCRATCH/dangling.mp4" --overwrite
if [ -f "$SCRATCH/dangling.mp4" ] && [ ! -L "$SCRATCH/dangling.mp4" ] \
   && [ ! -e "$SCRATCH/no-such-target.mp4" ]; then
    echo "PASS  the destination is now a real file; the dangling target still absent"
else
    echo "FAIL  the dangling symlink contract was not honoured"
    FAILURES=$((FAILURES + 1))
fi

# r5 (F-5): an interrupted acceptance run exits non-zero, removes its own partial
# output (owned by this execution only) and leaves no gl-player behind.
INTERRUPT_FIXTURE="$SCRATCH/interrupt.h264"
ffmpeg -v error -y -f lavfi -i testsrc2=size=640x360:rate=30 -t 3 \
       -c:v libx264 -bf 0 -g 30 -pix_fmt yuv420p "$INTERRUPT_FIXTURE" || {
    echo "negctl: cannot make the interruption fixture"; exit 1
}
OUT11="$SCRATCH/interrupted.mp4"
scripts/acceptance_run.sh "$INTERRUPT_FIXTURE" "$OUT11" "$SCRATCH/samples-interrupt.csv" \
    > "$SCRATCH/interrupt.log" 2>&1 &
ACCPID=$!
sleep 1
kill -TERM "$ACCPID" 2>/dev/null
wait "$ACCPID"
ISTATUS=$?
PARTIALS=$(ls "$SCRATCH"/.acceptance-run.* 2>/dev/null | wc -l | tr -d ' ')
LEFTOVER_PLAYER=$(pgrep -f "gl-player record $INTERRUPT_FIXTURE" | wc -l | tr -d ' ')
if [ "$ISTATUS" -ne 0 ] && [ ! -e "$OUT11" ] && [ ! -L "$OUT11" ] \
   && [ "$PARTIALS" = "0" ] && [ "$LEFTOVER_PLAYER" = "0" ]; then
    echo "PASS  an interrupted acceptance run exits $ISTATUS, no output, no partial, no process left"
else
    echo "FAIL  interrupted run: exit $ISTATUS, output $([ -e "$OUT11" ] && echo present || echo absent)," \
         "partials $PARTIALS, processes $LEFTOVER_PLAYER"
    sed 's/^/      /' "$SCRATCH/interrupt.log" 2>/dev/null
    FAILURES=$((FAILURES + 1))
fi

# r6 (C4): an entry that appears at the destination *while the acceptance run is in
# progress* must be refused (non-zero), left exactly as it was, and its target must be
# untouched; the run's partial file and process must not be left behind. The run takes at
# least one 5 s sampling interval, so the entry created after 1 s lands mid-run.
midrun_control() {
    # midrun_control <name> <kind: symlink|file|directory>
    local name="$1" kind="$2"
    local out="$SCRATCH/midrun-$kind.mp4" victim="$SCRATCH/midrun-$kind.victim"
    rm -rf "$out" "$victim"
    echo "user data" > "$victim"
    scripts/acceptance_run.sh "$INTERRUPT_FIXTURE" "$out" "$SCRATCH/samples-midrun-$kind.csv" \
        > "$SCRATCH/midrun-$kind.log" 2>&1 &
    local accpid=$!
    sleep 1
    case "$kind" in
        symlink)   ln -s "$victim" "$out" ;;
        file)      echo "user data" > "$out" ;;
        directory) mkdir "$out"; echo "user data" > "$out/keep" ;;
    esac
    wait "$accpid"
    local status=$?
    local ok=1
    [ "$status" -ne 0 ] || ok=0
    case "$kind" in
        symlink)   [ -L "$out" ] && [ "$(readlink "$out")" = "$victim" ] || ok=0 ;;
        file)      [ -f "$out" ] && [ ! -L "$out" ] && [ "$(cat "$out")" = "user data" ] || ok=0 ;;
        directory) [ -d "$out" ] && [ ! -L "$out" ] && [ "$(cat "$out/keep")" = "user data" ] || ok=0 ;;
    esac
    [ "$(cat "$victim")" = "user data" ] || ok=0
    [ "$(ls "$SCRATCH"/.acceptance-run.* 2>/dev/null | wc -l | tr -d ' ')" = "0" ] || ok=0
    [ "$(pgrep -f "gl-player record $INTERRUPT_FIXTURE" | wc -l | tr -d ' ')" = "0" ] || ok=0
    if [ "$ok" = "1" ]; then
        echo "PASS  $name (exit $status, entry untouched, no partial, no process left)"
    else
        echo "FAIL  $name (exit $status)"
        sed 's/^/      /' "$SCRATCH/midrun-$kind.log"
        FAILURES=$((FAILURES + 1))
    fi
}
midrun_control "a symlink appearing during an acceptance run is refused and untouched" symlink
midrun_control "a file appearing during an acceptance run is refused and untouched" file
midrun_control "a directory appearing during an acceptance run is refused and untouched" directory

# r6 (C4): with ALLOW_OVERWRITE=1 a symlink at the destination is replaced *as a link*
# (atomically) and its target is never written to.
echo "user data" > "$SCRATCH/ow.victim"
ln -s "$SCRATCH/ow.victim" "$SCRATCH/ow.mp4"
ALLOW_OVERWRITE=1 scripts/acceptance_run.sh "$INTERRUPT_FIXTURE" "$SCRATCH/ow.mp4" \
    "$SCRATCH/samples-ow.csv" > "$SCRATCH/ow.log" 2>&1
OWSTATUS=$?
if [ "$OWSTATUS" -eq 0 ] && [ -f "$SCRATCH/ow.mp4" ] && [ ! -L "$SCRATCH/ow.mp4" ] \
   && [ "$(cat "$SCRATCH/ow.victim")" = "user data" ] \
   && [ "$(ls "$SCRATCH"/.acceptance-run.* 2>/dev/null | wc -l | tr -d ' ')" = "0" ]; then
    echo "PASS  ALLOW_OVERWRITE=1 replaces a destination symlink as a link, target untouched"
else
    echo "FAIL  ALLOW_OVERWRITE=1 symlink replacement (exit $OWSTATUS)"
    sed 's/^/      /' "$SCRATCH/ow.log"
    FAILURES=$((FAILURES + 1))
fi

# r7-F4: ownership of the acceptance script's cleanup. The script must remove exactly what
# this execution created and nothing that merely looks like it. Before each run, decoys
# are planted next to the destination: files named like the old PID-derived partial,
# staging and retained names (using the real PID of the run, by planting them from the
# process that then `exec`s the script), files named like the recorder's own staging and
# retained names for the destination, and a directory named like a run directory left by
# an interrupted earlier run. While the run is in progress this control confirms the run
# owns something (exactly one new entry, holding at least one file), then it requires:
#   success      exit 0, destination published, own entry gone;
#   refused      a file appears at the destination mid-run: exit non-zero, that file
#                untouched, own entry gone;
#   interrupted  SIGTERM mid-run: exit non-zero, no destination, no process, own entry gone;
# and in every case every decoy intact with its content, and the directory holding exactly
# the decoys (plus the destination where one is expected) — nothing else.
ownership_control() {
    # ownership_control <name> <scenario: success|refused|interrupted>
    local name="$1" scenario="$2"
    local d="$SCRATCH/own-$scenario" ok=1 why=""
    rm -rf "$d"; mkdir "$d"
    local out="$d/out.mp4"
    bash -c '
        d="$1"; b="$2"; stem="${b%.*}"; pre=".acceptance-partial.$$-$b"
        for f in "$pre" ".$pre.gl-player-partial-DECOY" "${pre%.*}.unpublished-DECOY.mp4" \
                 ".$b.gl-player-partial-DECOY" "$stem.unpublished-DECOY.mp4"; do
            echo "user data" > "$d/$f"
        done
        mkdir "$d/.acceptance-run.DECOY"; echo "user data" > "$d/.acceptance-run.DECOY/keep"
        shift 2
        exec scripts/acceptance_run.sh "$@"' _ "$d" out.mp4 \
        "$INTERRUPT_FIXTURE" "$out" "$d/samples.csv" > "$SCRATCH/own-$scenario.log" 2>&1 &
    local accpid=$!
    local decoys=(".acceptance-partial.$accpid-out.mp4"
                  "..acceptance-partial.$accpid-out.mp4.gl-player-partial-DECOY"
                  ".acceptance-partial.$accpid-out.unpublished-DECOY.mp4"
                  ".out.mp4.gl-player-partial-DECOY" "out.unpublished-DECOY.mp4"
                  ".acceptance-run.DECOY")
    sleep 1.5
    # in progress: exactly one entry that is not a decoy, a directory holding the work
    local extra
    extra=$(ls -A "$d" | grep -v -x -F -e "${decoys[0]}" -e "${decoys[1]}" -e "${decoys[2]}" \
            -e "${decoys[3]}" -e "${decoys[4]}" -e "${decoys[5]}" -e samples.csv)
    if [ "$(printf '%s\n' "$extra" | grep -c .)" != "1" ] || [ ! -d "$d/$extra" ] \
       || [ "$(ls -A "$d/$extra" | wc -l | tr -d ' ')" -lt 1 ]; then
        ok=0; why="$why; run did not own exactly one non-empty work directory while running ($extra)"
    fi
    case "$scenario" in
        refused)     echo "user data" > "$out" ;;
        interrupted) kill -TERM "$accpid" 2>/dev/null ;;
    esac
    wait "$accpid"
    local status=$?
    case "$scenario" in
        success)     [ "$status" -eq 0 ] && [ -f "$out" ] && [ ! -L "$out" ] \
                         && ffprobe -v error "$out" || { ok=0; why="$why; success scenario: exit $status"; } ;;
        refused)     [ "$status" -ne 0 ] && [ "$(cat "$out")" = "user data" ] \
                         || { ok=0; why="$why; refused scenario: exit $status"; } ;;
        interrupted) [ "$status" -ne 0 ] && [ ! -e "$out" ] && [ ! -L "$out" ] \
                         || { ok=0; why="$why; interrupted scenario: exit $status"; } ;;
    esac
    local f
    for f in "${decoys[@]:0:5}"; do
        [ "$(cat "$d/$f" 2>/dev/null)" = "user data" ] || { ok=0; why="$why; decoy $f lost or changed"; }
    done
    [ "$(cat "$d/.acceptance-run.DECOY/keep" 2>/dev/null)" = "user data" ] \
        || { ok=0; why="$why; decoy directory lost or changed"; }
    local expected actual
    expected=$( { printf '%s\n' "${decoys[@]}" samples.csv; [ "$scenario" != interrupted ] && echo out.mp4; } | sort)
    actual=$(ls -A "$d" | sort)
    [ "$expected" = "$actual" ] || { ok=0; why="$why; directory holds [$(echo $actual)]"; }
    [ "$(pgrep -f "gl-player record $INTERRUPT_FIXTURE" | wc -l | tr -d ' ')" = "0" ] \
        || { ok=0; why="$why; a gl-player process was left running"; }
    if [ "$ok" = "1" ]; then
        echo "PASS  $name (exit $status; decoys intact; own work directory removed)"
    else
        echo "FAIL  $name (exit $status)$why"
        sed 's/^/      /' "$SCRATCH/own-$scenario.log"
        FAILURES=$((FAILURES + 1))
    fi
}
ownership_control "success removes only this run's own resources; look-alike files survive" success
ownership_control "a refused publication removes only this run's own resources; look-alike files survive" refused
ownership_control "an interrupted run removes only this run's own resources; look-alike files survive" interrupted

echo ""
if [ "$FAILURES" -eq 0 ]; then
    echo "negative controls: all controls behaved as required"
    exit 0
fi
echo "negative controls: $FAILURES control(s) DID NOT behave as required"
exit 1
