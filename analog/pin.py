"""The pinned Analog FPV Link release. One release = one pull request: this file's bump.

Neither the zip nor the analog project's source is copied into this repo. The module refuses to open or
use the zip when its SHA-256 does not match the value below.

The release exists: https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.3.1-alpha
Its asset `analog-v0.3.1-alpha.zip` is published together with `analog-v0.3.1-alpha.zip.sha256`.
"""
import hashlib

RELEASE = 'v0.3.1-alpha'
ZIP = 'analog-v0.3.1-alpha.zip'
SHA256 = 'b3f54fe6d99ab7f2293df9c8b3fdf67b12b113417a621d14653c206d7bf0644e'

PLACEHOLDER = '0' * 64


def ok():
    """True when the pin is complete (release, zip name and a non-placeholder hash)."""
    return bool(RELEASE and ZIP and SHA256 and SHA256 != PLACEHOLDER and len(SHA256) == 64)


def sha256_file(path):
    """The SHA-256 of one file, read in chunks."""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def verify(path):
    """True only when the file at `path` is the pinned zip. A mismatch (or a missing file) means: refuse
    and run nothing. The caller reports the refusal; this function never opens or runs the zip."""
    if not ok():
        return False
    try:
        return sha256_file(path) == SHA256
    except OSError:
        return False
