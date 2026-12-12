"""The pinned Analog FPV Link release. One release = one pull request: this file's bump.

Neither the zip nor the analog project's source is copied into this repo. The module refuses to open or
use the zip when its SHA-256 does not match the value below.
"""
RELEASE = 'v0.3.1'
ZIP = 'analog-fpv-link-%s.zip' % RELEASE
SHA256 = '0000000000000000000000000000000000000000000000000000000000000000'


def ok():
    """True when the pin is complete (release, zip name and a non-placeholder hash)."""
    return bool(RELEASE and ZIP and SHA256 and SHA256 != '0' * 64 and len(SHA256) == 64)
