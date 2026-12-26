"""Build-time guard: the Windows installer is built with Python 3.13 and holds Python 3.13.

The sending queue of Goggles 3 (1.8.6) tells a bunch of pictures from a slow link by the time between them. From Python 3.13
time.monotonic on Windows reads QueryPerformanceCounter; before that it steps by 15.6 ms, about one picture at 60 a second.
PyInstaller bundles the Python it runs under, so an installer built with the `python` of the PATH could hold 3.11.

scripts/build_onefile.ps1 runs this file before PyInstaller (the interpreter) and after it (the built program), and
packaging/ShramkoGogglesLink-Setup.spec calls require_python() before Analysis, so a direct `pyinstaller` run stops too.
Decides nothing at run time. No network.

    python packaging/python_pin.py                 # the Python that runs this
    python packaging/python_pin.py <built .exe>    # the Python inside a program built by PyInstaller

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import struct
import sys

WANT = (3, 13)
MAGIC = b'MEI\014\013\012\013\016'        # PyInstaller's archive cookie (PyInstaller/archive/readers.py)
COOKIE = struct.Struct('!8sIIII64s')      # magic, length, table offset, table length, Python (313), its DLL


def dotted(version):
    return '%d.%d' % tuple(version[:2])


def require_python(version=None):
    """SystemExit unless this interpreter is WANT; returns its version."""
    version = tuple(version or sys.version_info)
    if version[:2] != WANT:
        raise SystemExit('python pin: refusing to build with Python %s (%s): the installer needs Python %s. Install it, or set '
                         'SHRAMKO_PY to its python.exe.' % (dotted(version), sys.executable, dotted(WANT)))
    return version


def bundled_python(exe):
    """((3, 13), 'python313.dll') of a program built by PyInstaller; None when it is no such program."""
    with open(exe, 'rb') as f:
        data = f.read()
    at = data.rfind(MAGIC)
    if at < 0 or at + COOKIE.size > len(data):
        return None
    _magic, _length, _toc, _toc_length, number, dll = COOKIE.unpack_from(data, at)
    return divmod(number, 100), dll.split(b'\0')[0].decode('ascii', 'replace')


def require_bundled(exe):
    """SystemExit unless the built program holds WANT; returns the name of its Python DLL."""
    found = bundled_python(exe)
    if found is None:
        raise SystemExit('python pin: %s is not a program built by PyInstaller' % exe)
    version, dll = found
    if version != WANT or dll.lower() != 'python%d%d.dll' % WANT:
        raise SystemExit('python pin: %s holds Python %s (%s), not %s: do not publish it' % (exe, dotted(version), dll, dotted(WANT)))
    return dll


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    try:
        if args:
            print('python pin: %s holds %s' % (args[0], require_bundled(args[0])))
        else:
            print('python pin: building with Python %s (%s)' % (dotted(require_python()), sys.executable))
    except (SystemExit, OSError) as e:
        print(e.code if isinstance(e, SystemExit) else e, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
