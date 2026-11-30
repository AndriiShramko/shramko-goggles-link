#!/bin/bash
# Launched inside the .app by the Terminal window. Runs the tool from the app's private Python
# environment, using whichever ffmpeg/adb the installer set up: bundled copies under Application
# Support (no-Homebrew install) take precedence, then anything already on PATH (e.g. Homebrew).
APP="$(cd "$(dirname "$0")/app" && pwd)"
SUPPORT="$HOME/Library/Application Support/ShramkoGogglesLink"
BIN="$SUPPORT/bin"
VENV="$SUPPORT/venv"
export PATH="$BIN:/opt/homebrew/bin:/usr/local/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1
[ -x "$BIN/ffmpeg" ] && export SHRAMKO_FFMPEG="$BIN/ffmpeg"
[ -x "$BIN/adb" ] && export SHRAMKO_ADB="$BIN/adb"
printf '\033]0;Shramko Goggles Link\007'
clear
if ! "$VENV/bin/python3" -c 'import usb' >/dev/null 2>&1; then
  echo "Setup is incomplete. Please run the installer from the download again."
  echo
  read -r -p "Press Enter to close this window..." _
  exit 1
fi
echo "Tip: the first time, allow Screen Recording for Terminal"
echo "     (System Settings > Privacy & Security > Screen Recording), then open the app again."
echo
cd "$APP" || exit 1
"$VENV/bin/python3" shramko_goggles_link_mac.py "$@"
echo
read -r -p "Press Enter to close this window..." _
