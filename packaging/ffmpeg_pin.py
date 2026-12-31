"""Build-time guard: the installer bundles only the FFmpeg named in packaging/licenses/ffmpeg-SOURCE.txt.

Both build paths call it before anything is bundled: scripts/build_onefile.ps1 runs this file before PyInstaller
starts, and packaging/ShramkoGogglesLink-Setup.spec loads it and calls require_pinned() before Analysis (so a
direct `pyinstaller packaging/ShramkoGogglesLink-Setup.spec` passes through it too).

The build stops unless the ffmpeg.exe about to be bundled has exactly the SHA-256 written on the
`SHA-256 of ffmpeg.exe:` line of ffmpeg-SOURCE.txt, and it stops when that line is missing. Release 1.7.0 was
first built in a shell where SHRAMKO_FFMPEG named another FFmpeg (6.x, shared DLLs): the installer then carried
a build its licence file does not describe, and the Goggles 3 video plane ran at about 49 fps instead of 60.

Our changed copy (bt709/ffmpeg.exe) has its hash on its own line there; packaging/ffmpeg_bt709.py makes it from
the pinned file at every build and checks both.

This decides nothing at run time: which FFmpeg the program starts stays with orchestrator/_paths.py and
find_ffmpeg. No network.

    python packaging/ffmpeg_pin.py            # checks SHRAMKO_FFMPEG or the default path the spec uses
    python packaging/ffmpeg_pin.py <ffmpeg.exe>

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import hashlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SOURCE_TXT = os.path.join(HERE, 'licenses', 'ffmpeg-SOURCE.txt')
LINE_PREFIX = 'SHA-256 of ffmpeg.exe:'
BT709_PREFIX = 'SHA-256 of bt709/ffmpeg.exe:'       # our changed copy, made from the pinned file by ffmpeg_bt709.py


def _line(prefix):
    return re.compile(r'^%s[ \t]*([0-9A-Fa-f]{64})[ \t]*$' % re.escape(prefix), re.M)


def ffmpeg_to_bundle(root=ROOT, environ=None):
    """The ffmpeg.exe the spec bundles: SHRAMKO_FFMPEG, else the one of an earlier onedir build."""
    env = os.environ if environ is None else environ
    return env.get('SHRAMKO_FFMPEG') or os.path.join(
        root, 'installer-out', 'dist', 'ShramkoGogglesLink', '_internal', 'ffmpeg.exe')


def expected_bt709_sha256(source_txt=None):
    """The hash our changed copy must have (lower case). SystemExit when its one line is missing."""
    return expected_sha256(source_txt, BT709_PREFIX)


def expected_sha256(source_txt=None, prefix=LINE_PREFIX):
    """The pinned hash (lower case). SystemExit when the file or its one hash line is missing."""
    source_txt = source_txt or SOURCE_TXT
    try:
        with open(source_txt, encoding='utf-8') as f:
            text = f.read()
    except OSError as e:
        raise SystemExit(f'ffmpeg pin: cannot read {source_txt} ({e}); the build bundles no FFmpeg without it')
    found = sorted({m.lower() for m in _line(prefix).findall(text)})
    if len(found) != 1:
        why = 'has no' if not found else 'has more than one'
        raise SystemExit(f"ffmpeg pin: {source_txt} {why} '{prefix} <64 hex digits>' line; "
                         'the build refuses to bundle an FFmpeg it cannot match to its licence notice')
    return found[0]


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _path_pyinstaller_reads_differently(ffmpeg):
    """Why PyInstaller could bundle another file than the one hashed here, or None.

    PyInstaller joins a non-absolute `binaries` source to the spec folder (not to the current folder this guard
    opens it from) and expands it as a glob. So the guard accepts only a full path (with its drive on Windows)
    that has no glob characters: then both read the same file.
    """
    if os.path.normpath(ffmpeg) != os.path.abspath(ffmpeg):
        return 'is not an absolute path (PyInstaller would look for it next to the spec, not here)'
    if any(c in ffmpeg for c in '*?['):
        return 'contains * ? or [ (PyInstaller would read it as a glob pattern)'
    return None


def require_pinned(ffmpeg, source_txt=None):
    """Return the hash when `ffmpeg` is the pinned build; otherwise SystemExit with both hashes and the file."""
    source_txt = source_txt or SOURCE_TXT
    want = expected_sha256(source_txt)
    why = _path_pyinstaller_reads_differently(ffmpeg)
    if why:
        raise SystemExit(f'ffmpeg pin: refusing to build: {ffmpeg} {why}. Set SHRAMKO_FFMPEG to the full path '
                         f'of the pinned ffmpeg.exe (expected SHA-256 {want}, from {source_txt}).')
    if not os.path.isfile(ffmpeg):
        raise SystemExit(f'ffmpeg pin: refusing to build: {ffmpeg} does not exist (expected SHA-256 {want}, '
                         f'from {source_txt}). Set SHRAMKO_FFMPEG to the pinned ffmpeg.exe.')
    got = sha256_of(ffmpeg)
    if got != want:
        raise SystemExit(f'ffmpeg pin: refusing to bundle {ffmpeg}\n'
                         f'  found    SHA-256 {got}\n'
                         f'  expected SHA-256 {want} ({LINE_PREFIX} line of {source_txt})\n'
                         'Set SHRAMKO_FFMPEG to the pinned ffmpeg.exe (the gates use another FFmpeg; '
                         'do not build in their shell), or update ffmpeg-SOURCE.txt with the new build\'s notice.')
    return got


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    ffmpeg = args[0] if args else ffmpeg_to_bundle()
    try:
        got = require_pinned(ffmpeg)
    except SystemExit as e:
        print(e.code, file=sys.stderr)
        return 2
    print(f'ffmpeg pin: {ffmpeg} is the pinned build (SHA-256 {got})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
