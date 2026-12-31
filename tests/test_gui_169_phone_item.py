"""1.6.9 (owner 11.12, phone-to-goggles launch): the "Phone apps (Android, iPhone)" item of the Being built now list in
Build it with us. It is announced as in development and as a prototype that does not stream, names the goggles of the
plan and says N3 is not supported yet, names no date and no number, and its one button opens the phone page of our
site through community.open (tagged by gui/links.py like every link of this tab; nothing else of that host opens).
The headless Edge run that presses every button of the list, this one included, is in tests/test_gui_168_building.py.
Texts and links only; no goggles."""
import json
import re
import urllib.parse

from gui import community
from gui import jsapi as js
from gui import links as utm
from test_gui_168_building import LANGS, NUMBERS, SOON, WORDS, _by_id, _inside, _table
from test_gui_ui_rules import SHELL, UI, parse
from test_start_notice import BANNED, FUTURE_DATE, LATENCY_NUMBER

PAGE = 'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/phone/'
KEYS = ('shell.building_phone_t', 'shell.building_phone', 'shell.building_phone_btn')
EN = {'shell.building_phone_t': 'Phone apps (Android, iPhone) — in development, prototype',
      'shell.building_phone': "Plan: your phone's screen in DJI Goggles 3 or Integra, for example a phone game. Today "
                              'there is only a clickable prototype of the screens: it does not stream and is not tested '
                              'on goggles. Contributors wanted: programmers, and people who '
                              'build with an AI agent.',
      'shell.building_phone_btn': 'Open the project page'}
# in every language the item says: a prototype, and it does not stream yet
PROTOTYPE = {'en': 'prototype', 'ru': 'прототип', 'uk': 'прототип', 'pl': 'prototyp', 'hu': 'prototípus', 'fr': 'prototype',
             'tr': 'prototip', 'zh-Hans': '原型',
             # 1.7.1: languages registered before their files land (PRs #316, #331, #340, #341, #345, #347, #348)
             'es': 'prototipo', 'id': 'prototipe', 'de': 'prototyp', 'it': 'prototipo', 'pt-BR': 'protótipo',
             'nl': 'prototype', 'cs': 'prototyp', 'hi': 'प्रोटोटाइप'}
NO_STREAM = {'en': 'does not stream', 'ru': 'не передаёт видео', 'uk': 'не передає відео', 'pl': 'nie przesyła obrazu',
             'hu': 'nem küld képet', 'fr': "ne diffuse pas d'image", 'tr': 'görüntü aktarmıyor', 'zh-Hans': '还不能推流',
             'es': 'no transmite', 'id': 'belum bisa streaming', 'de': 'streamt nicht', 'it': 'non trasmette',
             'pt-BR': 'não transmite', 'nl': 'streamt niet', 'cs': 'nestreamuje',
             'hi': 'स्ट्रीम नहीं करता'}
NO_N3 = {'en': 'not supported yet', 'ru': 'пока не поддерживаются', 'uk': 'поки не підтримуються',
         'pl': 'jeszcze nieobsługiwane', 'hu': 'még nem támogatott', 'fr': 'pas encore pris en charge', 'tr': 'henüz desteklenmiyor', 'zh-Hans': '暂不支持',
         'es': 'aún no es compatible', 'id': 'belum didukung', 'de': 'noch nicht unterstützt',
         'it': 'non è ancora supportato', 'pt-BR': 'ainda não é suportado', 'nl': 'nog niet ondersteund',
         'cs': 'zatím není podporován', 'hi': 'अभी समर्थित नहीं'}


def test_the_phone_item_is_in_the_list_after_the_goggles_to_pc_item_with_one_button():
    assert community.LINKS['phone_page'] == PAGE
    doors = community.BUILDING_DOORS
    assert doors.index('recv_issue') < doors.index('phone_page') < doors.index('n3_firmware')
    root = parse(SHELL)
    lst = _by_id(root, 'building')
    buttons = [n for n in root.iter() if n.attrs.get('data-built') == 'phone_page']
    assert len(buttons) == 1 and buttons[0].tag == 'button' and _inside(buttons[0], lst)
    item = next(n for n in lst.iter() if n.tag == 'li' and any(b is buttons[0] for b in n.iter()))
    text = ' '.join(item.text().split())
    assert text == ''.join(EN[k] for k in KEYS), text               # (text() joins the child elements as they are)
    keys = [n.attrs['data-i18n'] for n in item.iter() if 'data-i18n' in n.attrs]
    assert keys == list(KEYS)
    for path in sorted((UI / 'screens').glob('*.html')):           # the list stays in Build it with us only
        page = path.read_text(encoding='utf-8')
        assert 'building_phone' not in page and 'phone_page' not in page, path.name


def test_the_button_opens_our_phone_page_tagged_and_nothing_else(tmp_path):
    opened = []
    api = community.CommunityApi(None, None, cache_dir=tmp_path, opener=lambda u: opened.append(u) or True)
    r = api.build_with_us('')
    assert r['ok'] and r['building']['phone_page'] == PAGE and list(r['building']) == list(community.BUILDING_DOORS)
    tagged = utm.tag(PAGE, community.CAMPAIGN, 'phone_page')
    assert api.open(PAGE) == js.ok(url=tagged)
    p = urllib.parse.urlsplit(tagged)
    q = dict(urllib.parse.parse_qsl(p.query))
    assert (p.scheme, p.netloc, p.path, p.fragment) == ('https', 'drony-bydgoszcz.flyreelstudio.eu',
                                                        '/en/dji-goggles/phone/', '')
    assert (q['utm_source'], q['utm_medium'], q['utm_campaign'], q['utm_content']) == (
        'shramko_goggles_link', 'app', 'community', 'phone_page')
    foreign = ('http://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/phone/', PAGE[:-1], PAGE + 'prototype/',
               'https://drony-bydgoszcz.flyreelstudio.eu/pl/gogle-dji/telefon/', PAGE.replace('drony-', 'x-drony-'),
               'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/', tagged, PAGE + '#x', '', None)
    for url in foreign:
        assert api.open(url)['ok'] is False, url
    assert opened == [tagged]                                       # nothing foreign reached the browser


def test_every_language_has_the_item_labelled_honestly_with_no_date_and_no_number():
    files = [p for p in LANGS if 'shell.analog_aria' in _table(p)]     # 1.7.1: the nav button's key, every language
    # every window language is registered here (a new file without its words fails); registered ones may still be on the way
    assert 'en' in {p.stem for p in files} and {p.stem for p in files} <= set(PROTOTYPE), {p.stem for p in files} - set(PROTOTYPE)
    for path in files:
        t, lang = _table(path), path.stem
        missing = [k for k in KEYS if not (isinstance(t.get(k), str) and t[k].strip())]
        assert not missing, (path.name, missing)
        title, body = t['shell.building_phone_t'], t['shell.building_phone']
        assert 'Android' in title and 'iPhone' in title and PROTOTYPE[lang] in title.lower(), (lang, title)
        assert PROTOTYPE[lang] in body.lower(), (lang, body)       # German writes the noun "Prototyp" capitalised
        # 187-n3-whole: the phone card no longer says "N3 is not supported yet" (that line is gone, the N3
        # picture is its own item); it still names Goggles 3 / Integra and that it does not stream.
        for must in ('Goggles 3', 'Integra', NO_STREAM[lang]):
            assert must in body, (lang, must)
        for k in KEYS:
            v = t[k]
            low = v.lower()
            assert not [b for b in BANNED if b in low], (lang, k, v)
            for rx in (LATENCY_NUMBER, FUTURE_DATE, NUMBERS):
                assert not rx.search(v), (lang, k, v)
            assert not [s for s in SOON if s in low], (lang, k, v)
    en = _table(UI / 'i18n' / 'en.json')
    assert {k: en[k] for k in KEYS} == EN
    assert not [v for v in EN.values() if WORDS.search(v)]
    assert not re.search(r'(?i)(?<!not )\b(?:works|working|supported)\b', ' '.join(EN.values()))
    inline = json.loads(re.search(r'<script type="application/json" id="i18n-en">(.*?)</script>',
                                  SHELL.read_text(encoding='utf-8'), re.S).group(1))
    assert {k: inline.get(k) for k in KEYS} == EN                  # the window's English fallback has them too
