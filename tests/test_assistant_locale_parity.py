"""1.7.1 train I2: a locale that explains "DJI Assistant 2 still runs in the background" also explains the case where
Windows did not let the program end it (review 15 minor: zh-Hans had the first text but not the second, so a Chinese
window fell back to English exactly when the person must restart the PC)."""
import json
from pathlib import Path

import pytest

I18N = Path(__file__).resolve().parent.parent / 'gui' / 'ui' / 'i18n'
BACKGROUND, NOT_ENDED = 'py.texts.assistant_background', 'py.texts.assistant_not_ended'


def _locales():
    return {p.stem: json.loads(p.read_text(encoding='utf-8')) for p in sorted(I18N.glob('*.json'))}


def test_every_locale_with_background_text_has_not_ended_text():
    missing = sorted(name for name, table in _locales().items() if BACKGROUND in table and NOT_ENDED not in table)
    if missing:
        pytest.fail('%s without %s in: %s' % (BACKGROUND, NOT_ENDED, ', '.join(missing)))


def test_not_ended_text_never_without_background_text():
    orphan = sorted(name for name, table in _locales().items() if NOT_ENDED in table and BACKGROUND not in table)
    if orphan:
        pytest.fail('%s without %s in: %s' % (NOT_ENDED, BACKGROUND, ', '.join(orphan)))


def test_not_ended_text_keeps_the_english_layout():
    """The second line ('restart the PC') is indented like the English text; translations are not left empty."""
    tables = _locales()
    en = tables['en'][NOT_ENDED]
    for name, table in tables.items():
        if NOT_ENDED not in table:
            continue
        text = table[NOT_ENDED]
        if not text.strip():
            pytest.fail('%s: empty %s' % (name, NOT_ENDED))
        if text.count('\n  ') != en.count('\n  '):
            pytest.fail('%s: %s has %d indented lines, en has %d' % (name, NOT_ENDED, text.count('\n  '),
                                                                     en.count('\n  ')))


def test_zh_hans_has_its_own_not_ended_text():
    tables = _locales()
    if BACKGROUND not in tables['zh-Hans']:
        pytest.fail('zh-Hans lost %s' % BACKGROUND)
    if tables['zh-Hans'].get(NOT_ENDED, tables['en'][NOT_ENDED]) == tables['en'][NOT_ENDED]:
        pytest.fail('zh-Hans shows the English %s' % NOT_ENDED)
