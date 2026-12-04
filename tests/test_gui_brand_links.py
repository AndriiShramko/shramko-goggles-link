"""Lane gui-andrey (lead 26, 04.12): the owner's words in the 1.6.0 window.

Item 1: the brand says "by Shramko Team" (header, About); the window title stays "Shramko Goggles Link".
No window, no goggles, no network: the files are read as text.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / 'gui' / 'ui'


def test_the_header_says_by_shramko_team():
    shell = (UI / 'shell.html').read_text(encoding='utf-8')
    assert '<small>by Shramko Team</small>' in shell
    assert '<b>Goggles Link</b>' in shell


def test_about_names_the_team_under_the_program_name():
    about = (UI / 'screens' / 'about.html').read_text(encoding='utf-8')
    assert 'by Shramko Team: Andrii Shramko and the community' in about
    assert about.index('<b>Shramko Goggles Link</b>') < about.index('by Shramko Team: Andrii Shramko')


def test_the_window_title_stays_the_program_name():
    host = (ROOT / 'gui' / 'host.py').read_text(encoding='utf-8')
    assert "webview.create_window('Shramko Goggles Link'," in host


def test_no_user_text_says_by_shramko_without_team():
    files = list(UI.rglob('*.html')) + list((ROOT / 'packaging').rglob('*.txt')) \
        + list((ROOT / 'packaging').rglob('*.iss')) + list((ROOT / 'packaging').rglob('*.nsi'))
    for path in files:
        text = path.read_text(encoding='utf-8', errors='replace')
        for m in re.finditer(r'\bby Shramko\b(?! Team)(?! Goggles Link)', text):
            line = text[:m.start()].count('\n') + 1
            raise AssertionError('%s:%d says "by Shramko" without "Team"' % (path.name, line))
