"""1.7.1 analog lane, lead decisions 14.12 (2): the texts of D9 (the PC screen's refusals while an analog fact holds).

py.stream.analog_after_try: "switch the goggles off and on (or press End in Analog FPV), then press Check my goggles and
start again"; py.stream.analog_power_cycle: "switch the goggles off and on, then press Check my goggles and start
again"; the Keep refusal names Remove in Analog FPV as the way out. All 8 maintained locales (each names its own Check
and Remove button), the English copies in gui/stream.py and the console's in shramko_goggles_link.py.
"""
import json
from pathlib import Path

from gui import stream

ROOT = Path(__file__).resolve().parents[1]
I18N = ROOT / 'gui' / 'ui' / 'i18n'
MAINTAINED = ('en', 'fr', 'hu', 'pl', 'ru', 'tr', 'uk', 'zh-Hans')
AFTER_TRY = 'Switch the goggles off and on (or press End in Analog FPV), then press Check my goggles and start again.'
POWER_CYCLE = 'Switch the goggles off and on, then press Check my goggles and start again.'


def _locale(name):
    return json.loads((I18N / (name + '.json')).read_text(encoding='utf-8'))


def test_the_english_texts_say_the_way_out_of_d9():
    en = _locale('en')
    assert en['py.stream.analog_after_try'].endswith(' ' + AFTER_TRY)
    assert en['py.stream.analog_power_cycle'].endswith(' ' + POWER_CYCLE)
    assert 'open Analog FPV, press Remove' in en['py.stream.analog_keep']
    # the window's copies are the en.json values (stream._KNOWN maps them to their keys)
    assert stream.ANALOG_AFTER_TRY_TEXT == en['py.stream.analog_after_try']
    assert stream.ANALOG_POWER_CYCLE_TEXT == en['py.stream.analog_power_cycle']
    assert stream.ANALOG_KEEP_TEXT == en['py.stream.analog_keep']
    assert stream.ANALOG_GATE_TEXTS['after_try'] == stream.ANALOG_AFTER_TRY_TEXT


def test_the_console_copies_say_the_same_way_out():
    import shramko_goggles_link as sl
    t = sl.ANALOG_GATE_TEXTS
    assert 'Switch the goggles off and on (or press End in Analog FPV in the program window), then press Check my ' \
           'goggles and start again.' in t['after_try']
    assert 'Switch the goggles off and on, then press Check my goggles in Analog FPV in the program window and start ' \
           'again.' in t['power_cycle']
    # 172 item 2 follow-up (lead 38): the console's Keep refusal names --pause-analog, never "press Remove"
    assert sl.PAUSE_ANALOG_FLAG in t['keep'] and 'Remove' not in t['keep']
    for text in t.values():
        assert 'first, then start again' not in text and 'open Analog FPV and press Check my goggles' not in text


def test_every_maintained_locale_names_its_own_buttons_in_the_way_out():
    for name in MAINTAINED:
        d = _locale(name)
        check, remove = d['analog.btn.check'], d['analog.btn.remove']
        after, cycle, keep = (d['py.stream.analog_after_try'], d['py.stream.analog_power_cycle'],
                              d['py.stream.analog_keep'])
        assert check in after and check in cycle, name
        assert remove in keep, name
        # D9: the power cycle comes first, End (after a Try) in brackets, then Check my goggles
        assert ('(' in after or '（' in after) and after.index(check) > max(after.find('('), after.find('（')), name
        assert '(' not in cycle and '（' not in cycle, name


# -- D10 -----------------------------------------------------------------------------------------------------------------
# each maintained locale's words for "switch the goggles off and on" (the same in its power-cycle refusal)
POWER_CYCLE_PHRASE = {'en': 'switch the goggles off and on', 'fr': 'éteignez et rallumez les lunettes',
                      'hu': 'kapcsold ki és be a szemüveget', 'pl': 'wyłącz i włącz gogle',
                      'ru': 'выключи и включи очки', 'tr': 'gözlüğü kapatıp açın', 'uk': 'вимкни й увімкни окуляри',
                      'zh-Hans': '将眼镜关机再开机'}


def test_d3_the_installed_row_says_switch_off_and_on_after_its_remove_button():
    assert set(POWER_CYCLE_PHRASE) == set(MAINTAINED)
    for name in MAINTAINED:
        d = _locale(name)
        row, remove, phrase = d.get('analog.row.installed', ''), d.get('analog.btn.remove', ''), POWER_CYCLE_PHRASE[name]
        assert remove and remove in row, name
        assert phrase in row.casefold()[row.index(remove) + len(remove):], (name, row)
        assert phrase in d.get('py.stream.analog_power_cycle', '').casefold(), name


def test_the_backup_line_names_no_device_path_the_list_shows_the_declared_one():
    for name in MAINTAINED:
        text = _locale(name).get('analog.writes.backup', '')
        assert text and '/' not in text and 'shramko-analog' not in text, name
    shell = (ROOT / 'gui' / 'ui' / 'shell.html').read_text(encoding='utf-8')
    # the panel shows the declared path itself and adds this line under it (lead decision D1, 7k)
    assert "/^\\/data\\/shramko-analog(\\/|$)/.test(w)) ? [ggl.t('analog.writes.backup')]" in shell
    import test_analog_panel as tp
    assert tp.BANNED.search('/data/') and tp.BANNED.search('/vendor')       # the BANNED rule of the panel stays
