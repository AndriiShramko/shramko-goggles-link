#!/bin/bash
# Build the EXPERIMENTAL low-latency Eyepiece receiver: natartos PR #5 @ f51ba1d plus the patches in
# patches/natartos-f51ba1d/ (EP_LATCH, -W newest frame wins, pacing and credits, receive without a copy,
# -X scan-out window steering). See patches/natartos-f51ba1d/README.md.
#
# Output: dist-lowlat/ with the same file names as dist/ and its own SHA256SUMS.txt. dist/ (the tested
# build the installer ships) is not touched. Only eyepiece_bridge differs from a dist/ build; the
# loader and the mods are built from the same unpatched sources, and inject.sh / natartos_watchdog.sh are
# copied from dist/. Deploying it is a test step: SHRAMKO_GOGGLES_DIST=<dist-lowlat> (see the README).
#
#   SRC    = natartos checkout that has commit f51ba1d (scripts/fetch_upstreams.ps1). It is not
#            changed: the sources at f51ba1d are exported to a temporary folder and patched there.
#   NDKBIN = as in build.sh
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="${SRC:-$HERE/../_upstream/natartos}"
OUT="${OUT:-$HERE/dist-lowlat}"
BASE=f51ba1de3c288e4bd931928750f281b464577c9e
PATCHES="$HERE/patches/natartos-f51ba1d"

# OUT is deleted and rebuilt below: never dist/ (the shipped build), this folder or any folder above it. -ef
# compares the folders themselves, so another spelling, letter case or a link to them is refused too.
if [ -e "$OUT" ]; then
    d="$HERE"
    for bad in "$HERE/dist" "$HERE/patches"; do
        [ "$OUT" -ef "$bad" ] && { echo "OUT must not be $bad" >&2; exit 2; }
    done
    while :; do
        [ "$OUT" -ef "$d" ] && { echo "OUT must not be $d or a folder above it" >&2; exit 2; }
        [ "$d" = "$(dirname "$d")" ] && break
        d="$(dirname "$d")"
    done
fi
git -C "$SRC" cat-file -e "$BASE^{commit}" 2>/dev/null || {
    echo "$SRC has no commit $BASE: run scripts/fetch_upstreams.ps1 or set SRC" >&2
    exit 2
}

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
# core.autocrlf=false: the sources keep LF whatever the user's git does on checkout
git -c core.autocrlf=false -C "$SRC" archive --format=tar "$BASE" | tar -x -C "$TMP"
n=0
for p in "$PATCHES"/*.patch; do
    git -C "$TMP" apply --whitespace=nowarn "$p"
    echo "applied $(basename "$p")"
    n=$((n + 1))
done
[ "$n" -gt 0 ] || { echo "no patches in $PATCHES" >&2; exit 2; }

rm -rf "$OUT"
mkdir -p "$OUT"
SRC="$TMP" OUT="$OUT" bash "$HERE/build.sh" >/dev/null
for f in inject.sh natartos_watchdog.sh; do
    cp "$HERE/dist/$f" "$OUT/$f"
done
cd "$OUT"
rm -f SHA256SUMS.txt
sha256sum -- * > "$TMP/sums" && mv "$TMP/sums" SHA256SUMS.txt
echo "== dist-lowlat ($n patches on natartos ${BASE:0:7}) =="
cat SHA256SUMS.txt
