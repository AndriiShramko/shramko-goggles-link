#!/bin/bash
# One-time setup for the Mac port. Needs Homebrew.
set -e
cd "$(dirname "$0")/.."
brew list libusb >/dev/null 2>&1 || brew install libusb
command -v ffmpeg >/dev/null || brew install ffmpeg
command -v adb >/dev/null || brew install android-platform-tools
if command -v uv >/dev/null || [ -x "$HOME/.local/bin/uv" ]; then
  UV=$(command -v uv || echo "$HOME/.local/bin/uv")
  "$UV" venv --python 3.12 .venv
  "$UV" pip install --python .venv/bin/python pyusb
else
  python3 -m venv .venv
  ./.venv/bin/pip install pyusb
fi
echo
echo "ffmpeg: $(ffmpeg -version | head -1)"
ffmpeg -hide_banner -encoders 2>/dev/null | grep -E "videotoolbox|libx264" || true
echo
echo "Screens ffmpeg can grab:"
ffmpeg -hide_banner -f avfoundation -list_devices true -i "" 2>&1 | grep -i "screen" || true
echo
echo "Done. Next: bash mac/selftest_mac.sh"

# Menu-bar app (Goggles.app) needs a framework Python to draw a menu-bar icon.
# uv's standalone Python can't, so make a small GUI venv from Homebrew's framework Python.
if [ -x /opt/homebrew/bin/python3.11 ]; then
  /opt/homebrew/bin/python3.11 -m venv .venv-gui
  ./.venv-gui/bin/pip install -q --upgrade pip
  ./.venv-gui/bin/pip install -q rumps
  echo "menu-bar app ready: open mac/Goggles.app"
fi
