#!/system/bin/sh
# Shramko Goggles Link: dead-man watchdog. Runs on the goggles, started detached by deploy (setsid),
# one per session; it does not survive a reboot (no boot hook). When the PC goes away (window closed,
# process killed, PC asleep or crashed, cable pulled) it brings the goggles back to their stock state by
# itself: stop the receiver, start the goggles' own dji_glasses again, /vendor read-only, SELinux back to
# enforcing (only at the address the session checked, only if the 4 bytes read exactly the permissive
# pattern, one single-byte write, read back, never a second write). Then it exits.
#
# A PC client = an ESTABLISHED TCP connection on the receiver port 42420 (0x A5B4) in /proc/net/tcp; adbd
# holds it for the PC program through `adb forward` and closes it when the program or the cable goes.
# Frames flowing = a client is connected AND the receiver's read counter (/proc/<pid>/io rchar) grows.
# It never acts while frames flow. It acts when:
#   - the PC asked to stop (file natartos_watchdog.stop, written by the program as it is closed) and no
#     frames flow;
#   - a client was seen and none has been there for NOCLIENT s (default 20);
#   - no client ever came within GRACE s (default 90: deploy and the first connect);
#   - a client is connected but nothing arrived for STALL s (default 60: the PC sleeps with the link up).
# The PC program touches natartos_watchdog.alive through adb every few seconds while it runs; each touch
# resets the no-client, first-client and stall counters. So encoder probes without a client (up to 25 s
# each) and pauses that send nothing never trip it while the program and the cable are there; a killed
# program, a sleeping PC or a pulled cable stop the touches.
# The WD_* variables exist for the test harness only; deploy starts the script without them.
T=${WD_TMP:-/data/local/tmp}
PROC=${WD_PROC:-/proc}
KILL=${WD_KILL:-kill}
NOCLIENT=${WD_NOCLIENT:-20}
GRACE=${WD_GRACE:-90}
STALL=${WD_STALL:-60}
PORT_HEX=A5B4
PIDF=$T/natartos_watchdog.pid
LOG=$T/natartos_watchdog.log
STATEF=$T/natartos_watchdog.state
RESTORE=$T/natartos_watchdog.restore
STOPF=$T/natartos_watchdog.stop
ALIVEF=$T/natartos_watchdog.alive
INJECT_PID=$T/natartos_inject.pid
PERMISSIVE_WORD=0x01000000

log() { echo "$(date '+%H:%M:%S') $1" >> "$LOG"; }

# The command line as the shell's command substitution of cat gives it: the NUL bytes between the words are
# dropped, so `sh /x/inject.sh` arrives as `sh/x/inject.sh`. No tr here: toybox tr on the goggles spins
# forever when the process exits between the open and the read (live gate 4, 2026-12-02). Every pattern
# below needs no separator: `sh` glued to the path, the path at the very end. Glued is not yet checked on
# the goggles' sh, so each pattern also accepts one separator character there (`sh?/path`).
cmdline() { cat "$PROC/$1/cmdline" 2>/dev/null; }

is_watchdog() {
    case "$(cmdline "$1")" in *sh/*/natartos_watchdog.sh|*sh?/*/natartos_watchdog.sh) return 0;; esac
    return 1
}

# ESTABLISHED (st 01) connections whose local end is the receiver port
clients() {
    n=0
    while read -r sl loc rem st rest; do
        case "$loc $st" in *:$PORT_HEX\ 01) n=$((n + 1));; esac
    done < "$PROC/net/tcp"
    echo "$n"
}

# read counters of the receiver processes, as one string that changes when it reads anything
rx() {
    s=
    for p in $(pidof eyepiece_bridge); do
        r=
        while read -r k v; do
            [ "$k" = rchar: ] && r=$v
        done < "$PROC/$p/io"
        s="$s $p:$r"
    done
    echo "$s"
}

inject_loops() {
    for p in $(pidof sh); do
        [ "$p" = "$$" ] && continue
        case "$(cmdline "$p")" in *sh/vendor/natartos/inject.sh|*sh?/vendor/natartos/inject.sh) echo "$p";; esac
    done
}

ours_glasses() {
    for p in $(pidof dji_glasses); do
        grep -q natartos "$PROC/$p/maps" 2>/dev/null && echo "$p"
    done
}

stock_glasses() {
    for p in $(pidof dji_glasses); do
        grep -q natartos "$PROC/$p/maps" 2>/dev/null || echo "$p"
    done
}

# hex value as 0x + upper-case digits, whatever case the prefix and digits came in
norm() { v=${1#0x}; v=${v#0X}; echo "0x$(echo "$v" | tr 'abcdef' 'ABCDEF')"; }

hex_ok() {
    case "$1" in
        0x*) r=${1#0x}
             [ -n "$r" ] || return 1
             case "$r" in *[!0-9A-F]*) return 1;; esac
             return 0;;
    esac
    return 1
}

restore_stock_ui() {
    loops=$(inject_loops)
    [ -n "$loops" ] && $KILL -9 $loops 2>/dev/null
    rm -f "$INJECT_PID"
    ours=$(ours_glasses)
    if [ -n "$ours" ]; then
        $KILL $ours 2>/dev/null
        i=0
        while [ $i -lt 5 ] && [ -n "$(ours_glasses)" ]; do sleep 1; i=$((i + 1)); done
        ours=$(ours_glasses)
        if [ -n "$ours" ]; then
            $KILL -9 $ours 2>/dev/null
            sleep 1
        fi
    fi
    [ "$(getprop init.svc.dji_glasses)" = running ] || start dji_glasses
    i=0
    while [ $i -lt 10 ]; do
        sleep 1
        if [ "$(getprop init.svc.dji_glasses)" = running ] && [ -n "$(stock_glasses)" ] \
                && [ -z "$(ours_glasses)" ] && [ -z "$(inject_loops)" ]; then
            log "the goggles run their own dji_glasses again"
            return 0
        fi
        i=$((i + 1))
    done
    log "WARNING: the goggles' own dji_glasses did not come back; power the goggles off and on"
    return 1
}

vendor_readonly() {
    mount -o remount,ro /vendor 2>/dev/null
    opts=$(mount | while read -r dev on mnt type fs o; do [ "$mnt" = /vendor ] && echo "$o"; done)
    case "$opts" in
        "(ro,"*|"(ro)") log "/vendor is read-only";;
        *) log "WARNING: /vendor could not be made read-only ($opts); it stays writable until power-off";;
    esac
}

restore_selinux() {
    if [ ! -f "$RESTORE" ]; then
        log "SELinux: no restore file (this session did not switch it, or the PC already set it back): nothing written"
        return 0
    fi
    read -r addr byte expect < "$RESTORE"
    rm -f "$RESTORE"            # used once: a second write can never come from this file
    addr=$(norm "$addr"); byte=$(norm "$byte"); expect=$(norm "$expect")
    if ! hex_ok "$addr" || ! hex_ok "$byte" || [ "$expect" != "$PERMISSIVE_WORD" ] \
            || [ "$(printf '0x%X' $((addr + 1)))" != "$byte" ]; then
        log "SELinux report (nothing written): restore file not valid (addr=$addr byte=$byte expect=$expect)"
        return 1
    fi
    w=$(busybox devmem "$addr" 32 2>/dev/null)
    w=$(norm "$w")
    if [ "$w" != "$PERMISSIVE_WORD" ]; then
        log "SELinux report (nothing written): address=$addr read=$w, expected $PERMISSIVE_WORD"
        return 1
    fi
    busybox devmem "$byte" 8 0x01
    b=$(busybox devmem "$byte" 8 2>/dev/null)
    b=$(norm "$b")
    if [ "$b" = 0x01 ]; then
        log "SELinux state at $addr set back to enforcing"
        return 0
    fi
    log "SELinux report (read-back mismatch): address=$addr read_back=$b; no second write. Power the goggles off and on"
    end=blocked
    return 1
}

act() {
    # 'blocked' (an SELinux write did not read back; the PC's own or ours below) stays until a restart
    end=done
    [ "$(cat "$STATEF" 2>/dev/null)" = blocked ] && end=blocked
    echo acting > "$STATEF"
    log "acting: $1"
    busybox pkill -9 eyepiece_bridge 2>/dev/null
    log "receiver stopped"
    restore_stock_ui
    vendor_readonly
    restore_selinux
    rm -f "$STOPF" "$PIDF" "$ALIVEF"
    echo $end > "$STATEF"
    log "$end: the goggles are back in their own state"
}

# -- one instance per session ---------------------------------------------------------------------
if [ -f "$PIDF" ]; then
    old=$(cat "$PIDF" 2>/dev/null)
    if [ -n "$old" ] && [ "$old" != "$$" ] && $KILL -0 "$old" 2>/dev/null && is_watchdog "$old"; then
        log "another watchdog runs (pid $old): this one exits without acting"
        exit 3
    fi
fi
echo $$ > "$PIDF"
echo watching > "$STATEF"
log "watching (pid $$): no client ${NOCLIENT} s, first client ${GRACE} s, stall ${STALL} s"

seen=0
idle=0
still=0
last=$(rx)
why=
while :; do
    sleep 1
    if [ "$(cat "$PIDF" 2>/dev/null)" != "$$" ]; then
        log "the pid file is not ours any more (a new session): exit without acting"
        exit 0
    fi
    c=$(clients)
    now=$(rx)
    flowing=0
    [ "$c" -gt 0 ] && [ "$now" != "$last" ] && flowing=1
    last=$now
    if [ "$c" -gt 0 ]; then
        seen=1
        idle=0
    else
        idle=$((idle + 1))
    fi
    if [ $flowing = 1 ]; then still=0; else still=$((still + 1)); fi
    if [ -f "$ALIVEF" ]; then               # the PC program is there (its keep-alive)
        rm -f "$ALIVEF"
        idle=0
        still=0
    fi
    if [ $flowing = 1 ]; then
        continue                            # never act while frames flow
    elif [ -f "$STOPF" ]; then
        why="the PC asked to stop"
    elif [ "$c" -gt 0 ]; then
        [ $still -ge "$STALL" ] && why="a PC client is connected but nothing arrived for $STALL s"
    elif [ $seen = 1 ]; then
        [ $idle -ge "$NOCLIENT" ] && why="no PC client for $NOCLIENT s"
    else
        [ $idle -ge "$GRACE" ] && why="no PC client came within $GRACE s"
    fi
    [ -n "$why" ] && break
done
act "$why"
exit 0
