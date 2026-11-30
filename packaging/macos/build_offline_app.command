#!/bin/bash
# Build a FULLY SELF-CONTAINED "Shramko Goggles Link.app" - run this ON A MAC.
#
# The result bundles Python, PyObjC, pyusb, libusb, ffmpeg and adb INSIDE the .app, so the Mac it
# runs on needs nothing installed and no internet. (PyInstaller can't cross-build, so this must run
# on macOS; it downloads the pieces once here, at build time, then packs them in.)
#
# Requirements to BUILD (not to run the result): a Python 3 (the macOS Command Line Tools one is
# fine - `xcode-select --install`) and an internet connection for this build only.
#
# Run it:  open Terminal, type  bash  and a space, drag this file in, press Return.
# Output:  packaging/macos/dist/Shramko Goggles Link.app   (and a .zip next to it)
#
# AGPL-3.0-or-later.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
BUILD="$HERE/build"
DIST="$HERE/dist"
STAGE="$BUILD/stage"
VENV="$BUILD/venv"

echo "== Building the offline Shramko Goggles Link.app =="
echo "(this downloads ffmpeg/adb once, at build time, and packs them in)"
echo

fail() { echo; echo "Build stopped: $1"; exit 1; }

PY=""
for c in python3 /usr/bin/python3 /usr/local/bin/python3 /opt/homebrew/bin/python3; do
  command -v "$c" >/dev/null 2>&1 && "$c" -c 'import venv' >/dev/null 2>&1 && { PY="$(command -v "$c")"; break; }
done
[ -n "$PY" ] || fail "no usable Python 3 (run: xcode-select --install)"

rm -rf "$BUILD" "$DIST"; mkdir -p "$STAGE"

echo "[1/5] build environment + packages..."
"$PY" -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet \
  pyusb libusb-package static-ffmpeg pyobjc-core pyobjc-framework-Cocoa pyinstaller \
  || fail "pip could not install the build dependencies (needs internet)"

echo "[2/5] fetch ffmpeg + ffprobe (static) ..."
"$VENV/bin/python" - "$STAGE" <<'PYEOF' || fail "could not fetch ffmpeg"
import os, shutil, sys
from static_ffmpeg import run
ff, fp = run.get_or_fetch_platform_executables_else_raise()
for src, name in ((ff, 'ffmpeg'), (fp, 'ffprobe')):
    out = os.path.join(sys.argv[1], name); shutil.copy2(src, out); os.chmod(out, 0o755)
print('  ffmpeg ready')
PYEOF

echo "[3/5] fetch adb (Google platform-tools) ..."
curl -fsSL -o "$BUILD/pt.zip" "https://dl.google.com/android/repository/platform-tools-latest-darwin.zip" \
  || fail "could not download adb (needs internet)"
"$PY" -c "import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$BUILD/pt.zip" "$BUILD"
cp "$BUILD/platform-tools/adb" "$STAGE/adb"; chmod 755 "$STAGE/adb"

echo "[3b] native capture helper (ScreenCaptureKit + VideoToolbox) ..."
HELPER=()
if bash "$ROOT/macos-native/build.sh" "$STAGE/sgl-capture"; then
  HELPER=(--add-binary "$STAGE/sgl-capture:.")
else
  echo "  !! the native helper did not compile - the app is built without it and uses its ffmpeg"
  echo "  !! pipelines. Please send the compiler messages above so it can be fixed."
fi

echo "[4/5] PyInstaller ..."
ICON="$ROOT/macos-app/AppIcon.icns"
"$VENV/bin/pyinstaller" --noconfirm --clean --windowed --name "Shramko Goggles Link" \
  --distpath "$DIST" --workpath "$BUILD/pyi" --specpath "$BUILD" \
  --icon "$ICON" \
  --osx-bundle-identifier io.github.andriishramko.goggleslink.macos \
  --paths "$ROOT/orchestrator" --paths "$ROOT/eyepiece-pc" \
  --hidden-import macusb --hidden-import goggles_usb --hidden-import deploy_goggles3 \
  --hidden-import duml --hidden-import eyepiece_pc --hidden-import ep_protocol \
  --hidden-import annexb --hidden-import flvdemux --hidden-import _paths \
  --collect-all libusb_package \
  --add-binary "$STAGE/ffmpeg:." --add-binary "$STAGE/ffprobe:." --add-binary "$STAGE/adb:." \
  ${HELPER[@]+"${HELPER[@]}"} \
  --add-data "$ROOT/goggles-mods/dist:goggles-mods/dist" \
  "$ROOT/shramko_goggles_link_gui.py" \
  || fail "PyInstaller failed"

APP="$DIST/Shramko Goggles Link.app"
[ -d "$APP" ] || fail "the .app was not produced"

echo "[5/5] sign (ad-hoc) + zip ..."
codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || true
( cd "$DIST" && ditto -c -k --keepParent "Shramko Goggles Link.app" "ShramkoGogglesLink-offline.zip" )

echo
echo "Done:"
echo "  $APP"
echo "  $DIST/ShramkoGogglesLink-offline.zip"
echo
echo "This .app is fully self-contained - it needs nothing installed and no internet."
echo "To use it: drag it to /Applications and open it (first launch: right-click > Open)."
echo "To hand it to other people without the first-launch warning, it must be signed and notarized"
echo "with a paid Apple Developer account (see packaging/macos/OFFLINE-BUILD.md)."
