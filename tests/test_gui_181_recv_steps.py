"""Lane 181-recv: the "Goggles -> PC" help steps name DJI's settings as the goggles show them.

Seen on DJI Goggles 3, firmware 01.00.16.00, 18.12.2026: the menu item is "OTG Wired Connection to Computer"
(Settings -> About, last row, a submenu), and it is greyed out while the USB cable is in a computer, so the steps
start with "unplug". The shortcut tile is "Share Liveview to Mobile Device via Wi-Fi" (whether it must be on or off is
an open question, docs/goggles-to-device/RECEIVER-DESIGN.md section 2; the steps follow knpuma: turn it on). The old
words "OTG Wired Connection" and "LiveView sharing" are names the goggles do not show: no text may use them.
"""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / 'gui' / 'ui' / 'i18n'
SHELL = ROOT / 'gui' / 'ui' / 'shell.html'
LANGS = sorted(p.stem for p in I18N.glob('*.json'))
OTG = '"OTG Wired Connection to Computer"'
WIFI = '"Share Liveview to Mobile Device via Wi-Fi"'
OLD = re.compile(r'(?i)liveview sharing|OTG Wired Connection(?! to Computer)')
EN = json.loads((I18N / 'en.json').read_text(encoding='utf-8'))


def _texts(table):
    return {k: v for k, v in table.items() if k.startswith(('shell.rx_', 'shell.recv_'))}


def test_the_english_steps_say_unplug_first_and_name_the_otg_submenu():
    inline = re.search(r'<script type="application/json" id="i18n-en">(.*?)</script>',
                       SHELL.read_text(encoding='utf-8'), re.S)
    for table in (EN, json.loads(inline.group(1))):              # the file and shell.html's built-in copy
        steps = table['shell.rx_help_steps'].split('\n')
        assert len(steps) == 5, steps
        assert steps[0].startswith('Unplug the goggles from the computer') and 'while the cable is in' in steps[0]
        assert steps[1] == 'On the goggles: "Settings" → "About" → ' + OTG + ': open it and turn it on.'
        assert steps[2].startswith('Turn on ' + WIFI + ' (5D button backward, third tile)'), steps[2]
        assert 'over the cable' in steps[2]
        assert 'this PC' in steps[3] and 'USB-C data cable' in steps[3]
        assert table['shell.rx_help_no_picture'] == ('No picture after 10 seconds: switch that tile off and on '
                                                     'again, then press Start.')


@pytest.mark.parametrize('lang', LANGS)
def test_every_language_names_the_dji_settings_as_the_goggles_show_them(lang):
    assert len(LANGS) == 14
    table = json.loads((I18N / (lang + '.json')).read_text(encoding='utf-8'))
    old = {k: v for k, v in _texts(table).items() if OLD.search(v)}
    assert not old, old
    steps = table['shell.rx_help_steps'].split('\n')
    assert len(steps) == 5 and all(s.strip() for s in steps), steps
    assert [i for i, s in enumerate(steps) if OTG in s] == [1], steps      # the DJI names stay English, in quotes
    assert [i for i, s in enumerate(steps) if WIFI in s] == [2], steps
    note = table.get('shell.rx_help_no_picture', '')
    assert '10' in note and (lang == 'en' or note != EN['shell.rx_help_no_picture']), (lang, note)


def test_the_no_picture_line_sits_under_the_steps_in_the_panel():
    html = SHELL.read_text(encoding='utf-8')
    assert re.search(r'id="rx-help".*?<ol id="rx-steps"></ol><p class="rxnote" data-i18n="shell.rx_help_no_picture">'
                     r'[^<]+</p></details>', html, re.S)


def test_the_mac_tab_says_the_same_in_english_and_german():
    swift = (ROOT / 'mac-app/app/Sources/GogglesLink/ReceiveTab.swift').read_text(encoding='utf-8')
    german = (ROOT / 'mac-app/app/Resources/de.lproj/Localizable.strings').read_text(encoding='utf-8')
    assert not OLD.search(swift) and not OLD.search(german), (OLD.findall(swift), OLD.findall(german))
    joined = re.sub(r'\\\r?\n[ \t]*', '', swift)                   # Swift multi-line literals joined at the "\"
    de = dict(re.findall(r'^"(.*)" = "(.*)";\s*$', german, re.M))
    steps = ['Unplug the goggles from the computer: DJI greys out the next setting while the cable is in.',
             'On the goggles: “Settings” → “About” → '
             '“OTG Wired Connection to Computer”: open it and turn it on.',
             'Turn on “Share Liveview to Mobile Device via Wi-Fi” (5D button backward, third tile): in OTG '
             'mode it shares the picture over the cable, despite the name.',
             'Plug the goggles into this Mac with a USB-C data cable, then turn the drone on.',
             'Close DJI Assistant, then press Start here.',
             'No picture after 10 seconds: switch that tile off and on again, then press Start.']
    for line in steps:
        assert line in joined, line
        assert de.get(line) and de[line] != line, line
    assert '„OTG Wired Connection to Computer“' in de[steps[1]]
    assert '„Share Liveview to Mobile Device via Wi-Fi“' in de[steps[2]]


@pytest.mark.parametrize('rel', ['gui/recv/netsetup.py', 'gui/recv/usbnet.py', 'gui/recv/source.py',
                                 'gui/recv/__init__.py', 'gui/recv/live_protocol.py', 'gui/jsapi.py',
                                 'tools/goggles-recv/recv.py', 'tools/goggles-recv/setup-usb.ps1',
                                 'tools/goggles-recv/README.md', 'mac-app/backend/gl_receive.py'])
def test_backend_messages_and_the_recorder_use_the_real_setting_names(rel):
    text = (ROOT / rel).read_text(encoding='utf-8')
    assert not OLD.search(text), OLD.findall(text)
    if rel in ('gui/recv/netsetup.py', 'tools/goggles-recv/setup-usb.ps1', 'tools/goggles-recv/README.md'):
        assert OTG in text and WIFI in text                       # the error a user reads names both DJI settings
