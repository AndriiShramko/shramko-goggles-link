#!/bin/bash
# Rebuild the pinned tinkerglass bundle (the zip in ../dist-tinkerglass/) from upstream source.
#
# Upstream: https://github.com/tinkerglass-org/tinkerglass (AGPL-3.0-or-later), commit f5042f0e659ed44044d432cf1161fec74ce1bbb6.
# The bundle is NOT byte-reproducible (its bundle.json carries a `built` time), so the zip committed in
# dist-tinkerglass/ IS the pinned artefact; a rebuild is for checking the source, not for replacing the zip.
#
#   WORK        = where the clone goes (default /c/dev/_upstream/tinkerglass)
#   ANDROID_NDK_HOME = Android NDK for Windows (default C:\dev\_tools\android-ndk-r26d)
#   needs: git, Node >= 24, pnpm
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="${WORK:-/c/dev/_upstream/tinkerglass}"
PIN=f5042f0e659ed44044d432cf1161fec74ce1bbb6
export ANDROID_NDK_HOME="${ANDROID_NDK_HOME:-C:\\dev\\_tools\\android-ndk-r26d}"

if [ ! -d "$WORK/.git" ]; then
  git clone https://github.com/tinkerglass-org/tinkerglass "$WORK"
fi
git -C "$WORK" fetch origin
git -C "$WORK" checkout --detach "$PIN"
cd "$WORK"
pnpm install --frozen-lockfile
# --mods=analog: analog is default:false upstream, so it is named; the core modules come with it
./tg dev build --no-cache --mods=analog
ZIP="$(ls -t out/tinkerglass-*-f5042f0.zip | head -1)"
cp "$ZIP" "$HERE/../dist-tinkerglass/rebuilt-$(basename "$ZIP")"
echo "rebuilt: $HERE/../dist-tinkerglass/rebuilt-$(basename "$ZIP")"
sha256sum "$ZIP"
echo "compare the file list and the per-file sha256 in bundle.json with the pinned zip (analog_menu.verify_bundle)"
