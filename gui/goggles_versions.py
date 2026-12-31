"""Which version of which open project our goggles parts match, one line per goggles model (1.10.4).

The data is gui/ui/goggles_versions.json and nothing else: the window's About screen shows lines(), docs/goggles-versions.md
holds page(). After a change of the data: python -m gui.goggles_versions   (writes the page again).
tests/test_1104_goggles_versions.py compares the data with the pins in scripts/fetch_upstreams.ps1, THIRD_PARTY.md and the
build files, so a new pin without a new line here fails.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import json
from pathlib import Path

from .i18n import tr

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(__file__).resolve().parent / 'ui' / 'goggles_versions.json'     # rides with gui/ui in the installer
PAGE = ROOT / 'docs' / 'goggles-versions.md'
CHECKED_TEXT = '{goggles}: as in {project} {version}, checked on goggles with {tested}'
CODE_TEXT = '{goggles}: as in {project} {version}, compared by code'
HEAD = """# Which versions our goggles parts match

This program puts a small receiver on the goggles, or speaks to one that is already there. Each comes from an open project.
This table says which release of that project our part matches, and whether we checked it on goggles or only in the code.
It is made from `gui/ui/goggles_versions.json`, the same file the window's About screen shows; do not edit it by hand.

| Goggles | As in | Our copy | Checked |
|---|---|---|---|
"""


def models():
    return json.loads(DATA.read_text(encoding='utf-8'))['models']


def lines():
    """The About screen's lines in the window's language; [] when the data cannot be read (a line less, never an error)."""
    try:
        return [tr('about.parts_checked', CHECKED_TEXT, goggles=m['goggles'], project=m['project'], version=m['version'],
                   tested=m['tested']) if m['checked'] == 'goggles' else
                tr('about.parts_code', CODE_TEXT, goggles=m['goggles'], project=m['project'], version=m['version'])
                for m in models()]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def page():
    rows = []
    for m in models():
        copy = '`%s`' % m['pinned'][:8] + (' (%s)' % m['pinned_version'] if m['pinned_version'] else '')
        rows.append('| %s | [%s](%s) %s | %s | %s |' % (
            m['goggles'], m['project'], m['url'], m['version'], copy,
            'on goggles, with %s' % m['tested'] if m['checked'] == 'goggles' else 'by code'))
    return HEAD + '\n'.join(rows) + '\n'


if __name__ == '__main__':
    PAGE.write_text(page(), encoding='utf-8', newline='\n')
    print('written: %s' % PAGE)
