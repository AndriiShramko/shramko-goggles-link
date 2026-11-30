#!/bin/bash
# Fetch the upstream sources at their pinned commits into _upstream/ (gitignored). They are only
# needed to rebuild the on-goggles receiver (goggles-mods/build.sh); the prebuilt one is in
# goggles-mods/dist/. Run from anywhere:  bash scripts/fetch_upstreams.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$ROOT/_upstream"
mkdir -p "$DEST"

fetch() {   # name url commit [pull request number]
  local name="$1" url="$2" commit="$3" pr="${4:-}"
  local path="$DEST/$name"
  [ -d "$path/.git" ] || git clone "$url" "$path"
  if [ -n "$pr" ]; then git -C "$path" fetch origin "pull/$pr/head"; fi
  git -C "$path" fetch origin "$commit" || true
  git -C "$path" checkout --detach "$commit"
  echo "$name -> $(git -C "$path" rev-parse --short HEAD)"
}

fetch goggles-bridge https://github.com/Ammaar-Alam/goggles-bridge.git b307f4d08f3c361a5b823094d487328dd7d08738
fetch toolya         https://github.com/grom-labs/toolya.git           62ad6ab50431ee711fc8c3356bfe6cfcd58458cf
fetch natartos       https://github.com/grom-labs/natartos.git         f51ba1de3c288e4bd931928750f281b464577c9e 5
echo "Upstreams ready in _upstream/"
