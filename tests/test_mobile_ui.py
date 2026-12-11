"""The phone prototype UI (mobile/ui/): texts, languages, the project list and honest wording (lead 38, 11.12).

What it guards: the English text written in index.html equals i18n/en.json (index.html is the fallback when a browser
cannot read the JSON from disk); pl/uk/ru carry the same keys; every key the script uses exists; ecosystem.json has the
fields every app of the family reads; the prototype banner and the disabled Start stay; no banned phrase, latency
number or release date; nothing is loaded from the network. Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import importlib.util
import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / 'mobile' / 'ui'
LANGS = ('en', 'pl', 'uk', 'ru')
STATUSES = {'released', 'beta', 'alpha', 'experimental', 'community', 'in_development', 'research', 'prototype',
            'not_supported', 'open'}
TOKEN = re.compile(r'^(ISSUE|TODO):[a-z0-9-]+$')

_spec = importlib.util.spec_from_file_location('_start_notice', ROOT / 'tests' / 'test_start_notice.py')
_sn = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_sn)
BANNED, LATENCY_NUMBER, FUTURE_DATE = _sn.BANNED, _sn.LATENCY_NUMBER, _sn.FUTURE_DATE


class _Texts(HTMLParser):
    """data-i18n key -> the element's own text (data-i18n is only on leaf elements), plus data-i18n-aria keys."""

    def __init__(self):
        super().__init__()
        self.texts, self.aria, self._key, self._buf = [], [], None, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get('data-i18n-aria'):
            self.aria.append(a['data-i18n-aria'])
        if a.get('data-i18n'):
            self._key, self._buf = a['data-i18n'], []

    def handle_data(self, data):
        if self._key:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if self._key:
            self.texts.append((self._key, ' '.join(''.join(self._buf).split())))
            self._key = None


def html_texts(html):
    p = _Texts()
    p.feed(html)
    return p.texts, p.aria


def text_mismatches(html, strings):
    """(key, html text, json text) for every data-i18n element whose English text differs from the JSON."""
    texts, aria = html_texts(html)
    bad = [(k, v, strings.get(k)) for k, v in texts if ' '.join(str(strings.get(k, '')).split()) != v]
    return bad + [(k, '(aria)', None) for k in aria if k not in strings]


def wording_faults(text):
    low = text.lower()
    found = [b for b in BANNED if b in low]
    found += [m.group(0) for rx in (LATENCY_NUMBER, FUTURE_DATE) for m in rx.finditer(text)]
    found += re.findall(r'\d+\s*fps\b', text, re.I)
    return found


def _load(name):
    return json.loads((UI / name).read_text(encoding='utf-8'))


STRINGS = {lang: _load(f'i18n/{lang}.json') for lang in LANGS}
ECO = _load('ecosystem.json')
HTML = (UI / 'index.html').read_text(encoding='utf-8')
JS = (UI / 'app.js').read_text(encoding='utf-8')


def test_html_english_equals_en_json():
    assert text_mismatches(HTML, STRINGS['en']) == []


@pytest.mark.parametrize('lang', LANGS[1:])
def test_every_language_has_every_key(lang):
    en, other = STRINGS['en'], STRINGS[lang]
    assert sorted(set(en) ^ set(other)) == []
    assert [k for k, v in other.items() if not isinstance(v, str) or not v.strip()] == []


def test_every_key_the_page_uses_exists():
    en = STRINGS['en']
    used = set(re.findall(r"\bt\('([a-z0-9_.]+)'\)", JS))
    used |= {'status.' + s for s in STATUSES} | {'connect.a_title', 'connect.b_title'}
    for p in ECO['projects']:
        used |= {'platform.' + pl['id'] for pl in p.get('platforms', [])}
        used |= {'status.' + pl['status'] for pl in p.get('platforms', [])}
    assert sorted(k for k in used if k not in en) == []


def test_ecosystem_has_what_every_app_reads():
    ids = [p['id'] for p in ECO['projects']]
    assert len(ids) == len(set(ids)) and ECO['schema'] == 1
    for p in ECO['projects']:
        assert p['status'] in STATUSES, p['id']
        name = p['name'] if isinstance(p['name'], dict) else {'en': p['name']}
        assert name['en'].strip() and p['line']['en'].strip(), p['id']
        urls = [p['url']] + ([p['join']['url']] if 'join' in p else [])
        assert all(u.startswith('https://') or TOKEN.match(u) for u in urls), p['id']
        for pl in p.get('platforms', []):
            assert pl['status'] in STATUSES, p['id']
    assert sum(1 for p in ECO['projects'] if p.get('self')) == 1


def _all_texts():
    for lang in LANGS:
        yield from STRINGS[lang].values()
    for p in ECO['projects']:
        for field in (p['line'], p.get('name'), *(p.get('features') or []), (p.get('join') or {}).get('text')):
            if isinstance(field, dict):
                yield from field.values()


def test_no_banned_wording_numbers_or_dates():
    assert [(t, wording_faults(t)) for t in _all_texts() if wording_faults(t)] == []


def test_prototype_banner_and_disabled_start():
    for lang in LANGS:
        assert STRINGS[lang]['banner'].strip() and STRINGS[lang]['stream.start_note'] == STRINGS[lang]['banner']
    head = HTML.split('<main', 1)[0]
    assert 'data-i18n="banner"' in head        # outside <main>: on every screen
    assert re.search(r'<button class="btn primary big" type="button" disabled', HTML)
    assert STRINGS['en']['banner'] == 'Prototype: does not stream yet'


def test_nothing_loaded_from_the_network():
    css = (UI / 'styles.css').read_text(encoding='utf-8')
    assert not re.search(r'<(script|link|img|iframe)[^>]+(src|href)="(https?:)?//', HTML)
    assert not re.search(r'@import|url\(\s*["\']?(https?:)?//', css)
    assert 'fetch(' in JS and not re.search(r"fetch\(\s*['\"]https?:", JS)


def test_the_checks_catch_planted_faults():
    planted = '<p data-i18n="a">Hello</p><a data-i18n-aria="gone" href="#">x</a>'
    assert text_mismatches(planted, {'a': 'Hallo'}) == [('a', 'Hello', 'Hallo'), ('gone', '(aria)', None)]
    assert text_mismatches(planted, {'a': 'Hello', 'gone': 'G'}) == []
    assert wording_faults('Fully reversible, 20 ms latency, 60 fps')
