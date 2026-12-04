"""Download the pinned macOS package tools (deps.lock), check SHA-256, extract one member each.

    python packaging/macos/fetch_deps.py --arch arm64 --out build/macos-deps

A SHA-256 mismatch, a missing member or a bad lock line exits non-zero with nothing extracted for
that tool. Prints one line per tool: name, url, sha256, bytes. Standard library only.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import hashlib
import os
import stat
import sys
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pkgmeta  # noqa: E402


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def fetch(dep, out, opener=urllib.request.urlopen):
    """Download dep['url'] into out/<name>.zip, check its SHA-256, extract dep['member'] as out/<name>
    (executable). Returns the extracted path. Raises SystemExit on any mismatch."""
    os.makedirs(out, exist_ok=True)
    archive = os.path.join(out, dep['name'] + '.zip')
    with opener(dep['url'], timeout=300) as r, open(archive, 'wb') as f:
        while True:
            block = r.read(1 << 20)
            if not block:
                break
            f.write(block)
    got = sha256_of(archive)
    if got != dep['sha256']:
        os.remove(archive)
        raise SystemExit(f"{dep['name']}: SHA-256 mismatch for {dep['url']}: got {got}, lock says {dep['sha256']}")
    target = os.path.join(out, dep['name'])
    with zipfile.ZipFile(archive) as z:
        try:
            data = z.read(dep['member'])
        except KeyError:
            raise SystemExit(f"{dep['name']}: {dep['member']} not in {dep['url']}") from None
    with open(target, 'wb') as f:
        f.write(data)
    os.chmod(target, os.stat(target).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(f"{dep['name']}: {dep['url']} sha256 {got} archive {os.path.getsize(archive)} bytes, "
          f"{dep['member']} {len(data)} bytes", flush=True)
    return target


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--arch', required=True, choices=pkgmeta.ARCHES)
    p.add_argument('--out', required=True)
    a = p.parse_args(argv)
    for dep in pkgmeta.deps_for(a.arch):
        fetch(dep, a.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
