#!/usr/bin/env bash
# Fetch upstream sources at the pinned commits of scripts/upstreams.txt into _upstream/ (gitignored).
# Linux and macOS; Windows uses fetch_upstreams.ps1. No sudo:  bash scripts/fetch_upstreams.sh
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
dest="$root/_upstream"
mkdir -p "$dest"

# The list is read on descriptor 3, so that git cannot swallow the rest of it from standard input.
while read -r name url commit pr rest <&3 || [ -n "$name" ]; do
    case "$name" in ''|'#'*) continue ;; esac
    if [ -z "$pr" ] || [ -n "$rest" ]; then
        echo "scripts/upstreams.txt: expected 4 fields in the line of $name" >&2
        exit 1
    fi
    path="$dest/$name"
    if [ ! -e "$path" ]; then
        git clone -c core.autocrlf=false "$url" "$path"
    fi
    if [ "$pr" != - ]; then git -C "$path" fetch origin "pull/$pr/head"; fi
    git -C "$path" fetch origin "$commit"
    git -C "$path" checkout --detach "$commit"
    echo "$name -> $(git -C "$path" rev-parse --short HEAD)"
done 3< "$root/scripts/upstreams.txt"
echo 'Upstreams ready in _upstream/'
