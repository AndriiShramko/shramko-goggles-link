"""The released zip of the AR program -> the block RELEASE of gui/argates_app.py.

    python -X utf8 scripts/argates_package.py <Shramko-FPV-AR-...-win64.zip>            checks it, prints the block
    python -X utf8 scripts/argates_package.py <Shramko-FPV-AR-...-win64.zip> --write    and writes it into the file

It looks at the zip as the program on a person's PC will (one folder, no name that leads out, package.json with our name, a
version and a start that is in it), and at one thing more: every file must fit into the 259 signs of a Windows path in the
folder of a person with a name of 20 signs, under the longest name the folder ever has there: `<version>.old.part`, on the way
out. Nothing is unpacked and nothing is started. Exit 0: fine; 1: refused, nothing written."""
import argparse
import hashlib
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gui import analog_channel as ch  # noqa: E402
from gui import argates_app as app  # noqa: E402

FILE = ROOT / 'gui' / 'argates_app.py'
URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/download/ar-gates-v%s/%s'
PERSON = 'C:/Users/' + 'n' * 20 + '/AppData/Local/ShramkoFpvAr/app/%s.old.part/'
MAX_PATH = 259


def look(path):
    """{'version', 'url', 'size', 'unpacked', 'sha256'} of a zip that may be released. Raises ValueError, PackageError."""
    path, h = Path(path), hashlib.sha256()
    size = path.stat().st_size
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    members = ch.check_zip(path, size, app.FOLDER + '/package.json', max_members=app.MAX_MEMBERS)
    names = [rel for _i, rel, _d in members]
    if any(n.split('/')[0] != app.FOLDER for n in names):
        raise ValueError('everything must lie in the one folder %s/' % app.FOLDER)
    with zipfile.ZipFile(path) as z:
        raw = z.read(app.FOLDER + '/package.json')
    about = json.loads(raw.decode('utf-8'))
    version = about.get('version')
    if app.key(version) is None:
        raise ValueError('package.json: the version %r' % (version,))
    if path.name != 'Shramko-FPV-AR-%s-win64.zip' % version:
        raise ValueError('the file is called %s, its version is %s' % (path.name, version))
    with tempfile.TemporaryDirectory() as d:            # start_of() as on the PC, with empty files in the place of ours
        folder = Path(d) / version
        folder.mkdir()
        (folder / 'package.json').write_bytes(raw)
        first = (about.get('start') or [''])[0]
        if '%s/%s' % (app.FOLDER, first) in names:
            (folder / first).parent.mkdir(parents=True, exist_ok=True)
            (folder / first).touch()
        if app.start_of(folder) is None:
            raise ValueError('package.json: its name or its start is not what Goggles Link starts')
    long = max(names, key=len)
    signs = len(PERSON % version) + len(long) - len(app.FOLDER) - 1
    if signs > MAX_PATH:
        raise ValueError('a path of %d signs on the PC of a person, %d fit: %s' % (signs, MAX_PATH, long))
    return {'version': version, 'url': URL % (version, path.name), 'size': size,
            'unpacked': sum(i.file_size for i, _r, _d in members), 'sha256': h.hexdigest(), 'signs': signs, 'files': len(names)}


def block(r):
    head, tail = r['url'].rsplit('/', 1)
    return ("RELEASE = {\n    'version': %r,\n    'url': %r\n           %r,\n    'size': %d,\n    'unpacked': %d,\n"
            "    'sha256': %r,\n}\n" % (r['version'], head + '/', tail, r['size'], r['unpacked'], r['sha256']))


def write(r, file=FILE):
    raw = Path(file).read_bytes().decode('utf-8')
    nl = '\r\n' if '\r\n' in raw else '\n'
    new, n = re.subn(r'^RELEASE = \{\n.*?^\}\n', lambda _m: block(r), raw.replace('\r\n', '\n'), flags=re.M | re.S)
    if n != 1:
        raise ValueError('no block RELEASE in %s' % file)
    Path(file).write_bytes(new.replace('\n', nl).encode('utf-8'))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument('zip')
    a.add_argument('--write', action='store_true')
    a = a.parse_args(argv)
    try:
        r = look(a.zip)
        if a.write:
            write(r)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ch.PackageError) as e:
        print('REFUSED: %s' % e, file=sys.stderr)
        return 1
    print(block(r) + '# %d files, the longest path %d signs%s' % (r['files'], r['signs'], ', written' if a.write else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
