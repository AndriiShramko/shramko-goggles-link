#!/usr/bin/env bash
# Fetch upstream sources at the commits pinned in THIRD_PARTY.md into _upstream/ (gitignored).
# macOS / Linux twin of fetch_upstreams.ps1. Run from anywhere:
#   bash scripts/fetch_upstreams.sh            # all three upstreams
#   bash scripts/fetch_upstreams.sh goggles-bridge   # only the one the Goggles 2 / Integra path needs
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
dest="$root/_upstream"
mkdir -p "$dest"

fetch() {  # name url commit [pr]
  local name=$1 url=$2 commit=$3 pr=${4:-}
  local path="$dest/$name"
  if ! command -v git >/dev/null || ! git --version >/dev/null 2>&1; then
    # no git (a "Download ZIP" copy on a fresh Mac): take GitHub's tarball of the pinned commit
    local slug=${url#https://github.com/}; slug=${slug%.git}
    rm -rf "$path" && mkdir -p "$path"
    curl -fsSL "https://codeload.github.com/$slug/tar.gz/$commit" | tar -xz -C "$path" --strip-components 1
    echo "$name -> ${commit:0:7} (tarball)"
    return
  fi
  [ -d "$path/.git" ] || git clone -q -c core.autocrlf=false "$url" "$path"
  [ -z "$pr" ] || git -C "$path" fetch -q origin "pull/$pr/head"
  git -C "$path" fetch -q origin "$commit"
  git -C "$path" checkout -q --detach "$commit"
  echo "$name -> $(git -C "$path" rev-parse --short HEAD)"
}

want=${1:-all}
pick() { [ "$want" = all ] || [ "$want" = "$1" ]; }
if pick goggles-bridge; then
  fetch goggles-bridge https://github.com/Ammaar-Alam/goggles-bridge.git b307f4d08f3c361a5b823094d487328dd7d08738
fi
if pick toolya; then
  fetch toolya https://github.com/grom-labs/toolya.git 62ad6ab50431ee711fc8c3356bfe6cfcd58458cf
fi
if pick natartos; then
  fetch natartos https://github.com/grom-labs/natartos.git f51ba1de3c288e4bd931928750f281b464577c9e 5
fi
echo "Upstreams ready in _upstream/"
