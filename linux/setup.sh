#!/usr/bin/env bash
# Linux setup: ffmpeg, adb, libusb, pyusb, and a udev rule so no root is needed.
# Then it names what --capture pipewire (Wayland screen share) still needs; it installs none of that itself.
#   bash linux/setup.sh --check-wayland   # only that check: nothing is installed or changed
set -e
cd "$(dirname "$0")/.."
SYSTEM_PYTHON="${SHRAMKO_SYSTEM_PYTHON:-/usr/bin/python3}"   # the helper runs under the system python3, not the venv

check_wayland() {
  echo "Wayland screen share (--capture pipewire):"
  if [ -x "$SYSTEM_PYTHON" ]; then
    "$SYSTEM_PYTHON" -I linux/portal_capture.py --check || true
  else
    echo "  no system python3 at $SYSTEM_PYTHON: install python3 to use --capture pipewire"
  fi
}

if [ "${1:-}" = "--check-wayland" ]; then check_wayland; exit 0; fi

if command -v apt-get >/dev/null; then sudo apt-get install -y ffmpeg adb libusb-1.0-0 python3-venv; fi
python3 -m venv .venv && .venv/bin/pip install pyusb==1.3.1 pyzmq==26.4.0
sudo cp linux/70-dji-goggles.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=usb --attr-match=idVendor=2ca3
check_wayland
echo "Done. Replug the goggles, then: .venv/bin/python linux/goggles_link_linux.py --detect"
