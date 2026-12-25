"""Every key of en.json is in the 8 maintained language files with the same {placeholders} (lane 171-analog, stage
6c-2; lead decision D4 14.12 for the community files).

test_gui_i18n checks that what a language file has is valid; this one checks that nothing is missing, so a new key
cannot ship in English only. The analog panel's texts must also be translated, not English copied in. Community
files (de it pt-BR nl cs es id hi) may lack keys (the window falls back to English), but never carry a key en.json does
not have, and every key they do have keeps the English {placeholders}.
"""
import json
import sys
from pathlib import Path

import pytest

from gui import i18n

I18N = Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'i18n'
LANGS = ('en', 'fr', 'hu', 'pl', 'ru', 'tr', 'uk', 'zh-Hans')            # maintained: every en key
COMMUNITY = ('de', 'it', 'pt-BR', 'nl', 'cs', 'es', 'id', 'hi')             # may lack keys (English fallback)
PRESENT_COMMUNITY = tuple(lang for lang in COMMUNITY if (I18N / f'{lang}.json').is_file())
EN = json.loads((I18N / 'en.json').read_text(encoding='utf-8'))
# a value that may equal the English one in some languages (only model names, a number and a placeholder)
SAME_AS_EN_OK = {'analog.fw'}


def _table(lang):
    return json.loads((I18N / f'{lang}.json').read_text(encoding='utf-8'))


def _placeholders(text):
    return sorted(i18n.PLACEHOLDER.findall(text))


def test_the_folder_holds_the_maintained_files_and_only_known_community_files():
    stems = {p.stem for p in I18N.glob('*.json')}
    assert set(LANGS) <= stems, sorted(set(LANGS) - stems)
    assert stems - set(LANGS) <= set(COMMUNITY), sorted(stems - set(LANGS) - set(COMMUNITY))


@pytest.mark.parametrize('lang', LANGS)
def test_every_english_key_is_there_with_the_same_placeholders(lang):
    table = _table(lang)
    missing = [k for k in EN if not isinstance(table.get(k), str) or not table[k].strip()]
    assert missing == [], (lang, len(missing), missing[:10])
    wrong = {k: (_placeholders(table[k]), _placeholders(v)) for k, v in EN.items()
             if _placeholders(table[k]) != _placeholders(v)}
    assert wrong == {}, (lang, wrong)


@pytest.mark.parametrize('lang', PRESENT_COMMUNITY)
def test_a_community_file_has_no_unknown_key_and_keeps_the_placeholders(lang):
    table = _table(lang)
    unknown = [k for k in table if k not in EN]
    assert unknown == [], (lang, len(unknown), unknown[:10])
    empty = [k for k, v in table.items() if not isinstance(v, str) or not v.strip()]
    assert empty == [], (lang, empty[:10])
    wrong = {k: (_placeholders(v), _placeholders(EN[k])) for k, v in table.items()
             if _placeholders(v) != _placeholders(EN[k])}
    assert wrong == {}, (lang, wrong)


@pytest.mark.parametrize('lang', [lang for lang in LANGS if lang != 'en'])
def test_the_analog_texts_are_translated_not_copied(lang):
    table = _table(lang)
    keys = [k for k in EN if k.startswith(('analog.', 'py.stream.analog_')) and k not in SAME_AS_EN_OK]
    assert len(keys) > 150
    copied = [k for k in keys if len(EN[k]) > 20 and table.get(k) == EN[k]]
    assert copied == [], (lang, copied[:10])


def test_the_check_catches_a_missing_key_and_a_lost_placeholder(monkeypatch):
    """The checks above are not empty: a table without a key, or with one placeholder lost, fails them."""
    good = dict(EN)
    key = next(k for k, v in EN.items() if i18n.PLACEHOLDER.search(v))
    lost = dict(good, **{key: i18n.PLACEHOLDER.sub('', EN[key])})
    short = {k: v for k, v in good.items() if k != 'analog.title'}
    for bad in (lost, short):
        monkeypatch.setattr(sys.modules[__name__], '_table', lambda lang, bad=bad: bad)
        with pytest.raises(AssertionError):
            test_every_english_key_is_there_with_the_same_placeholders('fr')


def test_the_community_check_catches_an_unknown_key_and_a_lost_placeholder_but_not_a_missing_key(monkeypatch):
    """A community table may lack keys; a key en.json does not have, or a lost placeholder, fails."""
    key = next(k for k, v in EN.items() if i18n.PLACEHOLDER.search(v))
    lost = {key: i18n.PLACEHOLDER.sub('', EN[key])}
    unknown = {'shell.analog_title': 'Analog FPV'}          # a key this lane removed from en.json
    for bad in (lost, unknown):
        monkeypatch.setattr(sys.modules[__name__], '_table', lambda lang, bad=bad: bad)
        with pytest.raises(AssertionError):
            test_a_community_file_has_no_unknown_key_and_keeps_the_placeholders('de')
    monkeypatch.setattr(sys.modules[__name__], '_table', lambda lang: {'analog.title': 'Analog-FPV'})
    test_a_community_file_has_no_unknown_key_and_keeps_the_placeholders('de')
