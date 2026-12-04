#!/usr/bin/env bash
# Fetch goggles-bridge at the commit pinned in THIRD_PARTY.md into _upstream/goggles-bridge (gitignored).
# macOS / Linux twin of the goggles-bridge line in scripts/fetch_upstreams.ps1. Run from anywhere:
#   bash scripts/fetch_goggles_bridge.sh
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
dest="$root/_upstream/goggles-bridge"
commit=b307f4d08f3c361a5b823094d487328dd7d08738
mkdir -p "$root/_upstream"
if [ ! -d "$dest/.git" ]; then
    git clone -c core.autocrlf=false https://github.com/Ammaar-Alam/goggles-bridge.git "$dest"
fi
git -C "$dest" fetch origin "$commit"
git -C "$dest" checkout --detach "$commit"
echo "goggles-bridge -> $(git -C "$dest" rev-parse --short HEAD)"
