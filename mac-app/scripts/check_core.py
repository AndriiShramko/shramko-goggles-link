"""check_core.py <Contents/Resources>: the app's Python finds its helper, its core and its tools inside the app.

Run by check_app.sh with the app's own Python and the environment the window gives the helper. Reads files only:
no USB device is opened, adb is only asked for its version.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import platform
import sys
from pathlib import Path

res = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(res / 'backend'))

import gl_backend  # noqa: E402

deps = gl_backend.load_deps()
import usb.backend.libusb1  # noqa: E402 - on the path since load_deps

for name in ('deploy', 'deadman', 'device_profiles', 'eyepiece_pc', 'goggles_usb', 'service_mode', 'tinkerglass_guard'):
    where = Path(getattr(deps, name).__file__).resolve()
    assert where.is_relative_to(res / 'upstream'), f'{name} comes from {where}'
assert Path(usb.__file__).resolve().is_relative_to(res / 'pydeps'), usb.__file__
assert Path(sys.prefix).resolve().is_relative_to(res / 'python'), sys.prefix
backend = usb.backend.libusb1.get_backend()
assert backend is not None, 'libusb did not load'
library = Path(backend.lib._name).resolve()
assert library == res / 'lib' / 'libusb-1.0.dylib', f'libusb comes from {library}'
deps.deploy.verify_dist()
for tool, path in (('adb', deps.deploy.find_adb()), ('ffmpeg', deps.eyepiece_pc.find_ffmpeg())):
    assert Path(path).resolve() == res / 'bin' / tool, f'{tool} comes from {path}'
print('ok  Python %s, pyusb %s, libusb, adb, ffmpeg and the core all come from the app'
      % (platform.python_version(), usb.__version__))
