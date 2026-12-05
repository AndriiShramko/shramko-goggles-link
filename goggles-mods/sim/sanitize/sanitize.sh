#!/bin/bash
# Sanitizer and fuzz checks of the goggles receiver in the simulator (test tool, never deployed).
#
# Builds eyepiece_bridge (natartos f51ba1d, with or without patches) together with ../fake_hal.c for x86-64
# Linux / WSL2 with clang, in three builds: AddressSanitizer + LeakSanitizer + UBSan, ThreadSanitizer, and a
# plain build for valgrind. Each build runs the scenarios that bridge understands (sim_client.py), then
# fuzz_client.py (28 cases of malformed or edge-case Eyepiece messages; after each one the bridge must still
# answer).
#
#   SRC=<natartos checkout with f51ba1d> bash goggles-mods/sim/sanitize/sanitize.sh [options] [variants]
#     --stock         no patches: the receiver the installer ships
#     --patches DIR   apply DIR/*.patch on f51ba1d (default: goggles-mods/patches/natartos-f51ba1d)
#     variants        any of: asan tsan valgrind (default: all three)
#   OUT=<folder> keeps the logs there (default: a new folder under /tmp).
#   PORT=<tcp port> (default 42450). Never 42420: that is the goggles' port, which `adb forward` maps to the
#   PC; a harness bridge that cannot bind would then send these messages to real goggles.
#
# Needs bash (with /dev/tcp), coreutils timeout, tar, clang with its sanitizer runtimes, python3 and git;
# valgrind for that variant.
# Exit 0 only if every bridge starts on a free port, ends with status 0 (ThreadSanitizer build: 0 or 66), there
# is no AddressSanitizer / LeakSanitizer / UBSan report, no ThreadSanitizer error, no valgrind error, every
# scenario's client ends with 0 and no fuzz case breaks the bridge. ThreadSanitizer data races are listed
# (tsan_sum.py) but do not fail the run: the shipped f51ba1d already has some. Compare the lists of several
# runs before and after a change.
#
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
SIM="$(cd "$HERE/.." && pwd)"
REPO="$(cd "$SIM/../.." && pwd)"
SRC="${SRC:-$REPO/_upstream/natartos}"
BASE=f51ba1de3c288e4bd931928750f281b464577c9e
PATCHES="$REPO/goggles-mods/patches/natartos-f51ba1d"
PORT="${PORT:-42450}"
VARIANTS=()
while [ $# -gt 0 ]; do
    case "$1" in
        --stock) PATCHES="" ;;
        --patches)
            [ -d "${2:-}" ] || { echo "--patches needs a folder with *.patch files (got: '${2:-}')" >&2; exit 2; }
            PATCHES="$(cd "$2" && pwd)"; shift ;;
        asan|tsan|valgrind) VARIANTS+=("$1") ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
    shift
done
[ ${#VARIANTS[@]} -gt 0 ] || VARIANTS=(asan tsan valgrind)
case "$PORT" in
    42420) echo "PORT 42420 is the goggles' port (adb forward): use another one" >&2; exit 2 ;;
    ''|*[!0-9]*) echo "PORT must be a number: $PORT" >&2; exit 2 ;;
esac
if [ -n "$PATCHES" ]; then
    ls "$PATCHES"/*.patch > /dev/null 2>&1 || { echo "no *.patch files in $PATCHES" >&2; exit 2; }
fi
git -c safe.directory="$SRC" -C "$SRC" cat-file -e "$BASE^{commit}" 2>/dev/null || {
    echo "$SRC has no commit $BASE: set SRC to a natartos checkout (README: Run it)" >&2; exit 2; }
OUT="${OUT:-$(mktemp -d /tmp/sanitize.XXXXXX)}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
FAIL=0
fail() { echo "  FAIL: $*"; FAIL=1; }
BPID=""
cleanup() { [ -n "$BPID" ] && kill -KILL "$BPID" 2>/dev/null; }
trap cleanup EXIT
trap 'echo "interrupted"; exit 130' INT TERM

# ---- sources: f51ba1d exported from SRC (not changed), patches applied in OUT/src ----
# OUT/src is made a git repository of its own, so that `git apply` works on it even when OUT is inside another
# work tree (there it would silently skip every path).
rm -rf "$OUT/src" && mkdir -p "$OUT/src"
git -c safe.directory="$SRC" -c core.autocrlf=false -C "$SRC" archive --format=tar "$BASE" | tar -x -C "$OUT/src"
G=(git -C "$OUT/src" -c user.name=sanitize -c user.email=sanitize@localhost -c commit.gpgsign=false)
"${G[@]}" init -q && "${G[@]}" add -A && "${G[@]}" commit -q -m f51ba1d || { echo "git init of $OUT/src failed" >&2; exit 2; }
if [ -n "$PATCHES" ]; then
    for p in "$PATCHES"/*.patch; do
        "${G[@]}" apply --whitespace=nowarn "$p" || { echo "patch did not apply: $p" >&2; exit 2; }
        echo "applied $(basename "$p")"
    done
    "${G[@]}" diff --quiet && { echo "the patches changed nothing in $OUT/src" >&2; exit 2; }
else
    echo "no patches (the shipped receiver)"
fi

# ---- builds: one object per source, so lsan_exit.h reaches only the bridge's own _exit() ----
BR="$OUT/src/mods/eyepiece/bridge"
FAKE="-Ddlopen=fake_dlopen -Ddlsym=fake_dlsym -Ddlerror=fake_dlerror"
W="-D_GNU_SOURCE -Wall -Wextra -Wno-unused-parameter -std=gnu11"
build() {   # name, flags...
    local name=$1; shift
    local obj="$OUT/obj_$name"; rm -rf "$obj" "$OUT/build_$name.log"; mkdir -p "$obj"
    clang -c "$@" $W $FAKE -I"$BR" -include "$HERE/lsan_exit.h" -o "$obj/sim_bridge.o" "$SIM/sim_bridge.c" \
        2>> "$OUT/build_$name.log" || return 1
    local f
    for f in "$SIM/fake_hal.c" "$BR/swdec.c" "$BR/hwdec.c" "$BR/dispout.c" "$BR/yuv2fb.c" "$BR/fbout.c" \
             "$BR/fbtext.c" "$BR/headtrack.c"; do
        clang -c "$@" $W $FAKE -I"$BR" -o "$obj/$(basename "$f" .c).o" "$f" 2>> "$OUT/build_$name.log" || return 1
    done
    clang "$@" -o "$OUT/sim_$name" "$obj"/*.o -lm -lpthread 2>> "$OUT/build_$name.log"
}
SAN_ASAN="-O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-sanitize=function"
rm -f "$OUT"/build_*.log
for v in "${VARIANTS[@]}"; do
    case $v in
        asan) build asan $SAN_ASAN || { echo "asan build failed, see $OUT/build_asan.log"; exit 2; } ;;
        tsan) build tsan -O1 -g -fsanitize=thread || { echo "tsan build failed, see $OUT/build_tsan.log"; exit 2; } ;;
        valgrind) build plain -O1 -g || { echo "plain build failed, see $OUT/build_plain.log"; exit 2; } ;;
    esac
done
echo "builds in $OUT (warnings: $(cat "$OUT"/build_*.log 2>/dev/null | grep -c 'warning:'))"

# ---- scenarios ----
SIMC="$SIM/sim_client.py"
FUZZ="$HERE/fuzz_client.py"
EPC="$REPO/eyepiece-pc"
BIN=""
patched() { "$BIN" -h 2>&1 | grep -q -- '-W MARGIN'; }
port_answers() { (echo > "/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; }

start_bridge() {   # name, bridge options...
    local name=$1; shift
    if port_answers; then
        fail "$name: something already listens on 127.0.0.1:$PORT; stop it or set PORT"; return 1
    fi
    if [ "$V" = valgrind ]; then
        valgrind --leak-check=full --show-leak-kinds=definite,indirect --errors-for-leak-kinds=definite,indirect \
            --error-exitcode=99 --log-file="$D/vg_$name.%p.txt" "$BIN" -p "$PORT" -l "$D/bridge_$name.log" "$@" \
            > "$D/stderr_$name.txt" 2>&1 &
    else
        "$BIN" -p "$PORT" -l "$D/bridge_$name.log" "$@" > "$D/stderr_$name.txt" 2>&1 &
    fi
    BPID=$!
    local i
    for i in $(seq 300); do
        kill -0 $BPID 2>/dev/null || break
        if port_answers && grep -q "listening on 127.0.0.1:$PORT" "$D/bridge_$name.log" 2>/dev/null; then
            return 0
        fi
        sleep 0.1
    done
    fail "$name: the bridge did not start (see $D/stderr_$name.txt)"
    kill -KILL $BPID 2>/dev/null; wait $BPID 2>/dev/null; BPID=""; return 1
}
ended_ok() {       # name, exit status: 0, or 66 from ThreadSanitizer when it reported races
    if [ "$2" -ne 0 ] && ! { [ "$V" = tsan ] && [ "$2" -eq 66 ]; }; then
        fail "$1: the bridge ended with status $2"
    fi
}
stop_bridge() {    # name
    if ! kill -0 $BPID 2>/dev/null; then
        wait $BPID 2>/dev/null; local rc=$?
        fail "$1: the bridge had already ended, with status $rc"; BPID=""; return
    fi
    kill -TERM $BPID 2>/dev/null
    # ThreadSanitizer stops every thread while it symbolizes a report, which can take tens of seconds
    local i wait_s=15
    [ "$V" = tsan ] && wait_s=60
    for i in $(seq $((wait_s * 10))); do kill -0 $BPID 2>/dev/null || break; sleep 0.1; done
    if kill -0 $BPID 2>/dev/null; then
        fail "$1: the bridge did not end within ${wait_s} s of SIGTERM"; kill -KILL $BPID
        wait $BPID 2>/dev/null
    else
        wait $BPID 2>/dev/null; ended_ok "$1" $?
    fi
    BPID=""
}
client() {         # name, sim_client options...
    local name=$1; shift
    timeout 120 python3 "$SIMC" --port "$PORT" "$@" >> "$D/client_$name.txt" 2>&1 || fail "$name: client exit $?"
}

for V in "${VARIANTS[@]}"; do
    D="$OUT/run_$V"; rm -rf "$D" "$OUT/tmp_$V"; mkdir -p "$D" "$OUT/tmp_$V"
    BIN="$OUT/sim_$([ "$V" = valgrind ] && echo plain || echo "$V")"
    export EYEPIECE_TMP="$OUT/tmp_$V"
    unset ASAN_OPTIONS UBSAN_OPTIONS TSAN_OPTIONS
    case $V in
        asan)   # ASan and UBSan write to one prefix
            export ASAN_OPTIONS="detect_leaks=1:halt_on_error=1:log_path='$D/asan'"
            export UBSAN_OPTIONS="print_stacktrace=1:halt_on_error=1:log_path='$D/asan'" ;;
        tsan)
            export TSAN_OPTIONS="halt_on_error=0:second_deadlock_stack=1:log_path='$D/tsan'" ;;
    esac
    T="${SECONDS_PER_RUN:-8}"
    echo "== $V"
    if start_bridge plain; then client plain --fps 100.3 --seconds "$T"; stop_bridge plain; fi
    if patched; then
        if start_bridge newest -W 2000; then client newest --fps 100.3 --seconds "$T"; stop_bridge newest; fi
        if start_bridge pacing -W 2000 -P 2; then
            client pacing --fps 240 --ref-every 2 --pacing 3 --keyint 100 --seconds "$T" --jitter-ms 2
            stop_bridge pacing; fi
        if start_bridge overload -W 2000 -P 1; then
            client overload --fps 360 --ref-every 2 --pacing 2 --seconds "$T" --bytes 80000; stop_bridge overload; fi
        if SIM_POSE=1 start_bridge window -W 2000 -X 16 -Y; then
            client window --stream 2304x1296 --view-ppd 44 --seconds "$T"; stop_bridge window; fi
        if start_bridge nice -W 2000 -R 10; then client nice --fps 100.3 --seconds 3; stop_bridge nice; fi
        timeout 10 "$BIN" -p "$PORT" -R 11 > "$D/stderr_nice11.txt" 2>&1
        rc=$?
        [ $rc -eq 2 ] || fail "nice: -R 11 was not refused (status $rc; 124: still running after 10 s)"
        RECONNECT="--pacing 3"; FUZZ_OPTS="-W 2000 -P 2"
    else
        RECONNECT=""; FUZZ_OPTS=""
    fi
    if start_bridge reconnect $FUZZ_OPTS; then
        for i in 1 2 3 4 5; do client reconnect --fps 240 --ref-every 2 $RECONNECT --seconds 1.5; done
        timeout -s KILL 1 python3 "$SIMC" --port "$PORT" --fps 240 --seconds 10 > /dev/null 2>&1   # killed sender
        sleep 0.5; client reconnect --fps 100.3 --seconds 2
        stop_bridge reconnect
    fi
    if start_bridge fuzz $FUZZ_OPTS; then
        # ThreadSanitizer runs the bridge 5-15 times slower: it gets 30 s per answer, the others 5 s
        ALIVE=5
        [ "$V" = tsan ] && ALIVE=30
        if FUZZ_ALIVE_S=$ALIVE timeout 900 python3 "$FUZZ" "$EPC" "$PORT" > "$D/fuzz.txt" 2>&1; then
            echo "  $(tail -1 "$D/fuzz.txt")"
        else
            fail "$(tail -1 "$D/fuzz.txt")"
        fi
        for i in $(seq 100); do kill -0 $BPID 2>/dev/null || break; sleep 0.1; done   # EP_OP_QUIT ends it
        if kill -0 $BPID 2>/dev/null; then
            fail "fuzz: the bridge did not end on EP_OP_QUIT"; stop_bridge fuzz
        else
            wait $BPID 2>/dev/null; ended_ok fuzz $?; BPID=""
        fi
    fi
    case $V in
        asan)
            reports=$(ls "$D" | grep -E '^(asan|ubsan)\.' || true)
            if [ -n "$reports" ]; then fail "asan: reports in $D: $(echo $reports)"; else echo "  asan/lsan/ubsan: no report"; fi ;;
        tsan)
            echo "  tsan: reports by place (count, variable, the two accesses):"
            python3 "$HERE/tsan_sum.py" "$D" > "$D/tsan_sum.txt" 2>&1
            rc=$?
            sed 's/^/    /' "$D/tsan_sum.txt"
            [ $rc -eq 0 ] || fail "tsan: ThreadSanitizer errors (not data races), see $D/tsan_sum.txt" ;;
        valgrind)
            errs=$(grep -hE "ERROR SUMMARY: [1-9]|definitely lost: [1-9]|indirectly lost: [1-9]" "$D"/vg_*.txt || true)
            if [ -n "$errs" ]; then fail "valgrind: $errs"; else echo "  valgrind: no error, no leak"; fi ;;
    esac
done
echo "logs: $OUT"
[ $FAIL -eq 0 ] && echo "sanitize: PASS" || echo "sanitize: FAIL"
exit $FAIL
