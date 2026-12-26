"""B-009: what the window says when an Integra has no USB driver: the three stops of bridge_goggles2 and Home's line, in
every language, naming the window's own button and screen, and asking nobody to install anything."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / 'orchestrator'):
    sys.path.insert(0, str(p))

import bridge_goggles2 as bridge  # noqa: E402
from gui import home, i18n, texts  # noqa: E402

LANGS = sorted((ROOT / 'gui' / 'ui' / 'i18n').glob('*.json'))


@pytest.mark.parametrize('path', LANGS, ids=lambda p: p.stem)
def test_the_window_says_it_in_every_language(path):
    table = json.loads(path.read_text(encoding='utf-8'))
    en = json.loads((path.parent / 'en.json').read_text(encoding='utf-8'))
    keys = ('py.texts.no_usb_driver', 'py.texts.nothing_changed', 'py.texts.usb_back_late', 'py.home.e3t_nodriver')
    for key in keys:
        assert table[key] and (path.stem == 'en' or table[key] != en[key]), (path.name, key)
        assert not re.search(r'assistant|zadig', table[key], re.I), (path.name, key)
    for key in ('py.texts.no_usb_driver', 'py.texts.usb_back_late'):       # they name the window's own button
        assert table['home.start'] in table[key] and table[key].count('\n  ') == 1, (path.name, key)
    home = table['py.home.e3t_nodriver']                       # the way to the Start that sets the driver up
    assert table['shell.goggles'] in home and table['goggles.start'] in home, path.name


def test_the_windows_sentences_are_the_launchers():
    assert (texts.NO_USB_DRIVER_TEXT, texts.NOTHING_CHANGED_TEXT, texts.USB_BACK_LATE_TEXT) == (
        bridge.NO_USB_DRIVER_TEXT, bridge.NOTHING_CHANGED_TEXT, bridge.USB_BACK_LATE_TEXT)
    en = json.loads((ROOT / 'gui' / 'ui' / 'i18n' / 'en.json').read_text(encoding='utf-8'))
    assert en['py.home.e3t_nodriver'] == home.E3T_NODRIVER_TEXT


def test_the_refused_stop_reaches_the_page_whole_in_the_windows_language(monkeypatch):
    monkeypatch.setattr(i18n, 'current', lambda: 'pl')
    table = json.loads((ROOT / 'gui' / 'ui' / 'i18n' / 'pl.json').read_text(encoding='utf-8'))
    said = '%s\n  %s' % (bridge.NO_USB_DRIVER_TEXT, bridge.NOTHING_CHANGED_TEXT)
    assert texts.localize(said) == '%s\n  %s' % (table['py.texts.no_usb_driver'], table['py.texts.nothing_changed'])
    assert texts.localize(bridge.USB_BACK_LATE_TEXT) == table['py.texts.usb_back_late']
