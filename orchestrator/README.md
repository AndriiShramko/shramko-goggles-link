# orchestrator

USB and goggles control. Everything technical about the goggles (temporary service mode over DUML, the receiver install) lives here.

- `macusb.py` - is the goggles device on USB, in which mode, under what name (libusb through PyUSB).
- `duml.py` - the DUML protocol: CRCs, frames, the plan that turns on ADB. Ported from toolya. Self-check: `python3 duml.py`.
- `goggles_usb.py` - the DUML link over the goggles' bulk interface. `detect()` only reads model and firmware; `enable()` turns on ADB (temporary root, gone after a power cycle).
- `deploy_goggles3.py` - over adb: SELinux permissive, `/vendor` writable, push and inject the receiver, start the bridge, `adb forward tcp:42420`.
- `_paths.py` - where bundled files are, in the source tree and inside the built app.

Read the model without changing anything: `python3 goggles_usb.py` (needs PyUSB and libusb, which `Install.command` sets up).
