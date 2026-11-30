#!/usr/bin/env bash
# Shramko Goggles Link on macOS (experimental). Double-click this file in Finder, or run:
#   bash scripts/run_mac.command [launcher options, e.g. --fps 60]
#
# First run installs what is missing (asks before using Homebrew), then starts the launcher:
#   - Homebrew packages: libusb (USB link), ffmpeg (screen capture / encoding),
#     android-platform-tools (adb, Goggles 3 only)
#   - a Python virtual environment in work/venv-mac with pyusb
#   - goggles-bridge at the pinned commit (Goggles 2 / Integra path)
#
# Cable: USB-A to USB-C. Over USB-C to USB-C the goggles take the USB host role and the Mac
# cannot see them. Screen Recording permission: System Settings > Privacy & Security.
#
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

say() { printf '%s\n' "$*"; }

if [ "$(uname)" != Darwin ]; then
  say "This script is for macOS. On Windows run shramko_goggles_link.py or the installer."
  exit 1
fi

# 1. Homebrew packages
missing=()
{ [ -e /opt/homebrew/lib/libusb-1.0.dylib ] || [ -e /usr/local/lib/libusb-1.0.dylib ]; } || missing+=(libusb)
command -v ffmpeg >/dev/null || missing+=(ffmpeg)
command -v adb >/dev/null || missing+=(android-platform-tools)
pyok() { command -v "$1" >/dev/null && "$1" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; }
pyok python3 || [ -x /opt/homebrew/bin/python3 ] || [ -x /usr/local/bin/python3 ] || missing+=(python)
if [ ${#missing[@]} -gt 0 ]; then
  if ! command -v brew >/dev/null; then
    say "Missing: ${missing[*]}. Install Homebrew first, then run this again:"
    say '  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
    exit 1
  fi
  say "Missing: ${missing[*]}"
  read -r -p "Install them with Homebrew now? [Y/n] " yn
  case "${yn:-y}" in [Nn]*) exit 1 ;; esac
  for m in "${missing[@]}"; do
    if [ "$m" = android-platform-tools ]; then brew install --cask android-platform-tools
    else brew install "$m"; fi
  done
fi

# 2. Python with pyusb
# macOS's own python3 (Xcode tools) is 3.9; prefer Homebrew's
py=""
for c in /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
  if pyok "$c"; then py=$c; break; fi
done
[ -n "$py" ] || { say "Python 3.10 or newer is needed: brew install python"; exit 1; }
venv="$root/work/venv-mac"
if [ ! -x "$venv/bin/python" ]; then
  say "Setting up Python packages (first run)..."
  "$py" -m venv "$venv"
  "$venv/bin/pip" install -q --upgrade pip
fi
"$venv/bin/python" -c 'import usb' 2>/dev/null || "$venv/bin/pip" install -q 'pyusb>=1.2.1'

# 3. goggles-bridge (Goggles 2 / Integra)
[ -f "$root/_upstream/goggles-bridge/goggles_bridge/engine.py" ] || bash "$root/scripts/fetch_upstreams.sh" goggles-bridge

# 4. run
exec "$venv/bin/python" "$root/shramko_goggles_link.py" "$@"
