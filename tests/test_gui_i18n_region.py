"""issue #455: the window's language fallback reaches a same-language file from another region.

A Portugal-Portuguese Windows (pt_PT) has no pt-PT and no pt file, only pt-BR: the window used to show English
although a Portuguese text was there. match() now falls back to a same-language file from another region
(pt_PT -> pt-BR). Chinese stays as it is — ALIASES names it by script, so zh_TW must not get zh-Hans — a
language the user chose in the window still wins, and an exact region match is unchanged. Pure files: no
goggles, no adb, no USB, no launcher.
"""
import json

import pytest

from gui import i18n


@pytest.fixture
def langs(tmp_path):
    d = tmp_path / 'i18n'
    d.mkdir()
    (d / 'en.json').write_text(json.dumps({'language.name': 'English'}), encoding='utf-8')
    (d / 'pt-BR.json').write_text(json.dumps({'language.name': 'Português (Brasil)'}), encoding='utf-8')
    (d / 'zh-Hans.json').write_text(json.dumps({'language.name': '简体中文'}), encoding='utf-8')
    return d


def test_pt_PT_falls_back_to_pt_BR(langs):
    # the fix: a Portugal-Portuguese PC gets the Brazilian Portuguese text, not English
    assert i18n.match('pt_PT', i18n.codes(langs)) == 'pt-BR'
    assert i18n.resolve('', system='pt_PT', lang_dir=langs) == 'pt-BR'


def test_zh_TW_stays_english_not_zh_Hans(langs):
    # Traditional Chinese must not get the Simplified text (a different script): ALIASES keeps its own rule
    assert i18n.match('zh_TW', i18n.codes(langs)) is None
    assert i18n.resolve('', system='zh_TW', lang_dir=langs) == 'en'


def test_zh_CN_still_uses_zh_Hans(langs):
    # the ALIASES rule for Simplified Chinese Windows is unchanged
    assert i18n.resolve('', system='zh_CN', lang_dir=langs) == 'zh-Hans'


def test_a_chosen_language_still_wins(langs):
    # the user's choice in the window beats the Windows language and the fallback
    assert i18n.resolve('en', system='pt_PT', lang_dir=langs) == 'en'


def test_exact_region_match_is_unchanged(langs):
    # a Windows tag whose exact file exists needs no fallback
    assert i18n.resolve('', system='pt_BR', lang_dir=langs) == 'pt-BR'