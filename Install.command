#!/bin/bash
# Shramko Goggles Link - one-time installer for macOS. NO HOMEBREW REQUIRED.
#
# Uses only what macOS already has (Python 3 from the Command Line Tools, curl, codesign) plus a
# one-time internet download of the pieces the tool needs:
#   - ffmpeg + libusb  : from pip wheels (static-ffmpeg, libusb-package) - no system install
#   - adb              : Google's official platform-tools (a single universal binary)
#   - pyusb            : from pip
# It then builds "Shramko Goggles Link.app" into Applications, signs it locally and clears the
# download quarantine - so afterwards it opens with a normal double-click, nothing to patch.
#
# To run it:  open Terminal, type  bash  and a space, drag this file in, press Return.
#
# AGPL-3.0-or-later.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
APPDIR="${SHRAMKO_APPDIR:-/Applications}"
APP="$APPDIR/Shramko Goggles Link.app"
SUPPORT="$HOME/Library/Application Support/ShramkoGogglesLink"
BIN="$SUPPORT/bin"
VENV="$SUPPORT/venv"

echo "== Installing Shramko Goggles Link for macOS (no Homebrew) =="
echo

fail() { echo; echo "Install stopped: $1"; echo; read -r -p "Press Enter to close this window..." _; exit 1; }

mkdir -p "$BIN"

# --- 1. Python 3 (from macOS Command Line Tools - not Homebrew) -----------------------------------
PY=""
for c in python3 /usr/bin/python3 /usr/local/bin/python3 /opt/homebrew/bin/python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import venv' >/dev/null 2>&1; then PY="$(command -v "$c")"; break; fi
done
if [ -z "$PY" ]; then
  echo "macOS needs its Command Line Tools (they include Python 3). A system dialog will open now -"
  echo "click Install, wait for it to finish, then run this installer again."
  xcode-select --install >/dev/null 2>&1 || true
  fail "Command Line Tools / Python 3 not available yet"
fi
echo "Using Python: $PY"

# --- 2. Private Python environment + pip packages (pyusb, libusb, static ffmpeg) ------------------
echo "Setting up the Python environment and downloading ffmpeg + libusb (one time)..."
if ! "$VENV/bin/python3" -c 'import usb, libusb_package, static_ffmpeg, objc' >/dev/null 2>&1; then
  rm -rf "$VENV"
  "$PY" -m venv "$VENV" || fail "could not create the Python environment"
  "$VENV/bin/python3" -m pip install --quiet --upgrade pip || true
  "$VENV/bin/python3" -m pip install --quiet pyusb libusb-package static-ffmpeg pyobjc-core pyobjc-framework-Cocoa \
    || fail "could not download the Python packages (needs an internet connection)"
fi

# --- 3. Put ffmpeg/ffprobe where the app looks (from the static-ffmpeg wheel) ---------------------
echo "Preparing ffmpeg..."
"$VENV/bin/python3" - "$BIN" <<'PYEOF' || fail "could not obtain ffmpeg"
import os, shutil, sys
dst = sys.argv[1]
from static_ffmpeg import run
ffmpeg, ffprobe = run.get_or_fetch_platform_executables_else_raise()
for src, name in ((ffmpeg, 'ffmpeg'), (ffprobe, 'ffprobe')):
    out = os.path.join(dst, name)
    shutil.copy2(src, out); os.chmod(out, 0o755)
print('ffmpeg ready at', dst)
PYEOF

# --- 4. adb (Google platform-tools, universal binary) --------------------------------------------
if [ ! -x "$BIN/adb" ]; then
  echo "Downloading adb (Android platform-tools)..."
  TMPZ="$(mktemp -d)"
  curl -fsSL -o "$TMPZ/pt.zip" "https://dl.google.com/android/repository/platform-tools-latest-darwin.zip" \
    || fail "could not download adb (needs an internet connection)"
  "$PY" -c "import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$TMPZ/pt.zip" "$TMPZ"
  cp "$TMPZ/platform-tools/adb" "$BIN/adb"
  chmod 755 "$BIN/adb"
  rm -rf "$TMPZ"
fi

# --- 4b. Native capture helper (optional; needs the Swift compiler from the Command Line Tools) ---
echo "Building the low-latency capture helper..."
if ! bash "$HERE/macos-native/build.sh" "$BIN/sgl-capture" >/dev/null 2>"$SUPPORT/helper-build.log"; then
  rm -f "$BIN/sgl-capture"
  echo "  (not built - the app will use its ffmpeg pipelines; details: $SUPPORT/helper-build.log)"
fi

# --- 5. Sign the downloaded binaries so Apple-silicon Macs will run them --------------------------
# Unsigned arm64 binaries are killed by the kernel; an ad-hoc signature (free, local) is enough.
xattr -cr "$BIN" 2>/dev/null || true
for b in ffmpeg ffprobe adb sgl-capture; do
  [ -e "$BIN/$b" ] && codesign --force --sign - "$BIN/$b" >/dev/null 2>&1 || true
done

# --- 6. Assemble the .app ------------------------------------------------------------------------
echo "Building the app..."
TMP="$(mktemp -d)"; B="$TMP/Shramko Goggles Link.app"
mkdir -p "$B/Contents/MacOS" "$B/Contents/Resources/app"
cp "$HERE/macos-app/Info.plist"          "$B/Contents/Info.plist"
cp "$HERE/macos-app/ShramkoGogglesLink"  "$B/Contents/MacOS/ShramkoGogglesLink"
cp "$HERE/macos-app/run.command"         "$B/Contents/Resources/run.command"
cp "$HERE/macos-app/AppIcon.icns"        "$B/Contents/Resources/AppIcon.icns"
( cd "$HERE" && tar --exclude='__pycache__' --exclude='.git' \
    -cf - shramko_goggles_link_mac.py shramko_goggles_link_gui.py orchestrator eyepiece-pc goggles-mods docs \
          README-macos.md README.md LICENSE NOTICE THIRD_PARTY.md ) \
  | ( cd "$B/Contents/Resources/app" && tar -xf - )
chmod 755 "$B/Contents/MacOS/ShramkoGogglesLink" "$B/Contents/Resources/run.command"

# --- 7. Install, sign, clear quarantine ----------------------------------------------------------
mkdir -p "$APPDIR"
rm -rf "$APP"
mv "$B" "$APPDIR/"
rm -rf "$TMP"
xattr -cr "$APP" 2>/dev/null || true
codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || true

echo
echo "Done. Installed:"
echo "  $APP"
echo
echo "Opening it now. Next time, just open it from Applications (or Launchpad)."
echo "When it asks to control Terminal, click OK, and allow Screen Recording for Terminal."
echo
open "$APP" || true
read -r -p "Press Enter to close this window..." _
