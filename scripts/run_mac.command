#!/usr/bin/env bash
# Shramko Goggles Link on macOS (experimental). Double-click this file in Finder, or run:
#   bash scripts/run_mac.command [launcher options, e.g. --fps 60]
#
# First run sets up what is missing (asks first), then starts the launcher. Works on Apple
# silicon and Intel Macs; Homebrew is used when present, otherwise everything goes into
# work/mac-tools (Homebrew no longer installs on Intel Macs):
#   - Python 3.10+    Homebrew, or uv (https://docs.astral.sh/uv) which downloads its own Python
#   - libusb          Homebrew, or the libusb-package wheel (bundled libusb-1.0)
#   - ffmpeg          Homebrew, or the static Intel build from evermeet.cx (else imageio-ffmpeg)
#   - adb             Homebrew cask, or Google's platform-tools zip (Goggles 3 only)
#   - goggles-bridge  at the pinned commit (Goggles 2 / Integra)
#
# Cable: USB-A to USB-C. Over USB-C to USB-C the goggles take the USB host role and the Mac
# cannot see them. Screen Recording permission: System Settings > Privacy & Security.
#
# Part of Shramko Goggles Link (AGPL-3.0-or-later).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
tools="$root/work/mac-tools"
venv="$root/work/venv-mac"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$tools/platform-tools:$tools/ffmpeg:$PATH"

say() { printf '%s\n' "$*"; }
ask() { local yn; read -r -p "$1 [Y/n] " yn; case "${yn:-y}" in [Nn]*) return 1 ;; esac; }
pyok() { command -v "$1" >/dev/null && "$1" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; }
fetch_zip() {  # url dest_dir; returns non-zero instead of stopping the script
  local tmp rc=0; tmp="$(mktemp -d)"
  curl -fL --progress-bar -o "$tmp/x.zip" "$1" && mkdir -p "$2" && unzip -q -o "$tmp/x.zip" -d "$2" || rc=$?
  rm -rf "$tmp"
  return $rc
}

if [ "$(uname)" != Darwin ]; then
  say "This script is for macOS. On Windows run shramko_goggles_link.py or the installer."
  exit 1
fi
say "macOS $(sw_vers -productVersion), $(uname -m)"

if command -v brew >/dev/null; then
  # ---- Homebrew (Apple silicon) ---------------------------------------------------------
  missing=()
  { [ -e /opt/homebrew/lib/libusb-1.0.dylib ] || [ -e /usr/local/lib/libusb-1.0.dylib ]; } || missing+=(libusb)
  command -v ffmpeg >/dev/null || missing+=(ffmpeg)
  command -v adb >/dev/null || missing+=(android-platform-tools)
  pyok python3 || [ -x /opt/homebrew/bin/python3 ] || [ -x /usr/local/bin/python3 ] || missing+=(python)
  if [ ${#missing[@]} -gt 0 ]; then
    say "Missing: ${missing[*]}"
    ask "Install them with Homebrew now?" || exit 1
    for m in "${missing[@]}"; do
      if [ "$m" = android-platform-tools ]; then brew install --cask android-platform-tools
      else brew install "$m"; fi
    done
  fi
  py=""
  for c in /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
    if pyok "$c"; then py=$c; break; fi
  done
  [ -n "$py" ] || { say "Python 3.10 or newer is needed: brew install python"; exit 1; }
  if [ ! -x "$venv/bin/python" ]; then
    say "Setting up Python packages (first run)..."
    "$py" -m venv "$venv"
    "$venv/bin/pip" install -q --upgrade pip
  fi
  "$venv/bin/python" -c 'import usb' 2>/dev/null || "$venv/bin/pip" install -q 'pyusb>=1.2.1'
else
  # ---- no Homebrew: everything in work/mac-tools ------------------------------------------
  missing=()
  [ -x "$venv/bin/python" ] || missing+=("Python + pyusb + libusb (via uv)")
  command -v ffmpeg >/dev/null || missing+=("ffmpeg (evermeet.cx)")
  command -v adb >/dev/null || missing+=("adb (Google platform-tools)")
  if [ ${#missing[@]} -gt 0 ]; then
    say "No Homebrew here; this sets up, inside this folder only (work/mac-tools):"
    for m in "${missing[@]}"; do say "  - $m"; done
    ask "Download and set them up now?" || exit 1
  fi
  if [ ! -x "$venv/bin/python" ]; then
    if ! command -v uv >/dev/null; then
      say "Installing uv (Python manager, into ~/.local/bin)..."
      curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
    fi
    uv venv -q --python 3.12 "$venv"
  fi
  "$venv/bin/python" -c 'import usb, libusb_package' 2>/dev/null || {
    say "Installing pyusb + libusb..."
    uv pip install -q --python "$venv/bin/python" 'pyusb>=1.2.1' libusb-package
  }
  if ! command -v ffmpeg >/dev/null; then
    say "Downloading ffmpeg..."
    if fetch_zip https://evermeet.cx/ffmpeg/ffmpeg-9.1.zip "$tools/ffmpeg" 2>/dev/null \
        && [ -f "$tools/ffmpeg/ffmpeg" ]; then
      chmod +x "$tools/ffmpeg/ffmpeg"
    else
      # evermeet moves its files; the imageio-ffmpeg wheel on PyPI carries an ffmpeg for macOS too
      say "  evermeet.cx did not answer; taking ffmpeg from the imageio-ffmpeg package instead..."
      uv pip install -q --python "$venv/bin/python" imageio-ffmpeg
      mkdir -p "$tools/ffmpeg"
      ln -sf "$("$venv/bin/python" -c 'import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())')" \
        "$tools/ffmpeg/ffmpeg"
    fi
  fi
  if ! command -v adb >/dev/null; then
    say "Downloading adb (Android platform-tools)..."
    fetch_zip https://dl.google.com/android/repository/platform-tools-latest-darwin.zip "$tools"
  fi
  export SHRAMKO_FFMPEG="${SHRAMKO_FFMPEG:-$(command -v ffmpeg)}"
  export SHRAMKO_ADB="${SHRAMKO_ADB:-$(command -v adb)}"
fi

# ScreenCaptureKit (Goggles 2 / Integra) is built with Apple's command line tools
if ! xcode-select -p >/dev/null 2>&1; then
  say "Tip: 'xcode-select --install' adds Apple's command line tools; Goggles 2 / Integra then use"
  say "     ScreenCaptureKit (lower delay). Without them the screen is captured with ffmpeg."
fi

# goggles-bridge (Goggles 2 / Integra)
[ -f "$root/_upstream/goggles-bridge/goggles_bridge/engine.py" ] || bash "$root/scripts/fetch_upstreams.sh" goggles-bridge

exec "$venv/bin/python" "$root/shramko_goggles_link.py" "$@"
