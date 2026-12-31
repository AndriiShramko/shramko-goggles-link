"""Train 1.7.0 lane 3 (a2): the stop and hint texts of lanes 1 and 2 reach the window in its language.

gui/texts.py keeps each launcher / deploy / bridge sentence in braced form (FORMS); localize() finds them at a line
start inside the whole stop text and leaves adb rows, the facts in brackets and log lines as they are. review-l1 m1:
after the 5th short connection the window no longer says the picture comes back by itself. Fakes only."""
import json
from pathlib import Path

import pytest

import shramko_goggles_link as sl
from gui import i18n, stream, texts
from test_link_drops import counted, lasting  # noqa: F401 - counted is the fixture
from test_screen_held import rig  # noqa: F401 - the fixture counted needs

ROOT = Path(__file__).resolve().parent.parent
LANGS = ROOT / 'gui' / 'ui' / 'i18n'
EN = json.loads((LANGS / 'en.json').read_text(encoding='utf-8'))


def dg():
    import deploy_goggles3
    return deploy_goggles3


def bg():
    import bridge_goggles2
    return bridge_goggles2


# ---- the braced forms are the launcher's sentences --------------------------------------------------------------------
def test_each_form_is_the_launchers_sentence():
    assert sl.ADB_NOT_LISTED_TEXT == texts.ADB_NOT_LISTED_TEXT
    assert sl.SETUP_LINK_LOST_TEXT == texts.SETUP_LINK_LOST_TEXT
    assert sl.SETUP_LOST_LINE % 3 == '  ' + texts.SETUP_LOST_LINE.format(n=3)
    assert sl.REPORT_LINE == '  ' + texts.REPORT_LINE and sl.REPORT_FW_LINE == '  ' + texts.REPORT_FW_LINE
    assert sl.LINK_DROP_HINT == texts.LINK_DROP_HINT and sl.LINK_DROP_LAST == texts.LINK_DROP_LAST
    assert sl.LINK_DROP_TEXT % 5 == texts.LINK_DROP_TEXT.format(n=5)
    assert sl.WTFOS_LINK_LOST_TEXT == texts.WTFOS_LINK_LOST_TEXT
    src = (ROOT / 'shramko_goggles_link.py').read_text(encoding='utf-8')
    assert "'%s %%s\\n" % texts.SETUP_FAILED in src and "'  %s\\n'" % texts.SETUP_AGAIN in src


def test_each_form_is_the_deploy_and_bridge_sentence():
    d, b = dg(), bg()
    assert b.SESSION_HELD_END_TEXT == texts.SESSION_HELD_END_TEXT
    assert d.SILENT_BLOCK_TEXT == texts.SILENT_BLOCK_TEXT and d.LOADER_FAILED == texts.LOADER_FAILED
    assert d.ADB_LOST_SETUP % ('[4/6]', 'error: device offline') == texts.ADB_LOST_SETUP.format(
        where='[4/6]', words='error: device offline')
    for inst in ('', ' (installed: 456.71)'):
        assert b.NVENC_OLD_CARD_TEXT % ('610', 'GeForce GTX 1060', inst) == texts.NVENC_OLD_CARD_TEXT.format(
            need='610', card='GeForce GTX 1060', installed=inst)
    assert b.ONLY_IDENTITY_SENT == texts.ONLY_IDENTITY_SENT
    assert (b.NO_NVIDIA_AMD_MODEL_TEXT % ('DJI Integra', 'ZV901', 'Intel UHD 630', '')
            == texts.NO_NVIDIA_AMD_MODEL_TEXT.format(model='DJI Integra', code='ZV901', cards='Intel UHD 630'))


# ---- localize() in another language --------------------------------------------------------------------------------
FORM_KEYS = {'py.texts.adb_not_listed': (), 'py.texts.setup_failed': (), 'py.texts.setup_again': (),
             'py.texts.setup_link_lost': (), 'py.texts.setup_lost_line': ('n',), 'py.texts.report_fw_line': (),
             'py.texts.report_line': (), 'py.texts.link_drop_hint': (), 'py.texts.link_drop_stop': ('n',),
             'py.texts.link_drop_last': (), 'py.texts.service_mode_stop': ('n',),     # review-39 F1
             'py.texts.wtfos_link_lost': (),                                           # B-135
             'py.texts.no_answer': (), 'py.texts.still_starting': (),                  # B-084 (1.8.5)
             'py.texts.session_held_end': (),                                          # train 1.8.6
             'py.texts.no_usb_driver': (), 'py.texts.nothing_changed': (), 'py.texts.usb_back_late': (),   # B-009
             'py.texts.silent_block': (), 'py.texts.adb_lost_setup': ('where', 'words'),
             'py.texts.loader_failed': (), 'py.texts.nvenc_old_card': ('card', 'installed', 'need'),
             'py.texts.no_nvidia_amd_model': ('cards', 'code', 'model'), 'py.texts.only_identity': (),
             'py.texts.uninstall_left': (), 'py.texts.restore_failed': ('n',),          # 1.10.3 (1103-remove-button)
             'py.texts.n3_lost': (), 'py.texts.n3_step': ('n',),                       # B-130
             'py.texts.removal_gone': ('name',)}                                       # 1.10.4: the named pair left USB


def test_the_end_after_a_refused_session_is_in_every_language():
    """Train 1.8.6: the sentence names the button of the window, in the words of that language."""
    said = set()
    for path in sorted(LANGS.glob('*.json')):
        table = json.loads(path.read_text(encoding='utf-8'))
        text = table['py.texts.session_held_end']
        assert table['home.start'] in text and text.count('\n  ') == 1, path.name
        said.add(text)
    assert len(said) == len(list(LANGS.glob('*.json'))) == 16


def test_the_forms_are_these_keys():
    assert {k: tuple(sorted(set(texts._FIELD.findall(e)))) for e, k in texts.FORMS.items()} == FORM_KEYS


@pytest.fixture
def xx(tmp_path, monkeypatch):
    """A language 'xx' whose value of each FORMS key is 'XX<key>' plus its placeholders; returns its formatter."""
    table = {'language.name': 'Xx'}
    for key, names in FORM_KEYS.items():
        table[key] = 'XX<%s>' % key + ''.join('[{%s}]' % n for n in names)
    (tmp_path / 'xx.json').write_text(json.dumps(table), encoding='utf-8')
    monkeypatch.setattr(i18n, 'LANG_DIR', tmp_path)
    monkeypatch.setattr(i18n, 'current', lambda: 'xx')
    return lambda key, **v: table[key].format(**v)


def test_the_five_drops_stop_and_the_setup_lost_stop_are_whole(xx):
    assert texts.localize(sl.LINK_DROP_TEXT % 5) == xx('py.texts.link_drop_stop', n='5')
    text = '%s\n%s' % (sl.SETUP_LINK_LOST_TEXT, sl.SETUP_LOST_LINE % 2)
    assert texts.localize(text) == xx('py.texts.setup_link_lost') + '\n  ' + xx('py.texts.setup_lost_line', n='2')
    text = '%s\n%s' % (sl.WTFOS_LINK_LOST_TEXT, sl.SETUP_LOST_LINE % 2)
    assert texts.localize(text) == xx('py.texts.wtfos_link_lost') + '\n  ' + xx('py.texts.setup_lost_line', n='2')


def test_a_failed_setup_keeps_the_facts_and_words_of_adb_in_english(xx):
    facts = ' (inject.log: 12:00:01 start; service dji_glasses: running; pid: none)'
    again = '  Switch the goggles off and on, connect them again and run this program again.\n'
    text = 'Setting up the receiver in the goggles failed: %s\n%s%s%s' % (
        dg().LOADER_FAILED + facts, sl.SETUP_LOST_LINE % 1 + '\n', again, sl.REPORT_FW_LINE)
    assert texts.localize(text) == (
        xx('py.texts.setup_failed') + ' ' + xx('py.texts.loader_failed') + facts + '\n  '
        + xx('py.texts.setup_lost_line', n='1') + '\n  ' + xx('py.texts.setup_again') + '\n  '
        + xx('py.texts.report_fw_line'))
    lost = dg().ADB_LOST_SETUP % ('starting the loader', 'error: device offline')
    text = 'Setting up the receiver in the goggles failed: %s\n%s%s' % (lost, again, sl.REPORT_LINE)
    assert texts.localize(text) == (
        xx('py.texts.setup_failed') + ' ' + xx('py.texts.adb_lost_setup', where='starting the loader',
                                                words='error: device offline')
        + '\n  ' + xx('py.texts.setup_again') + '\n  ' + xx('py.texts.report_line'))


def test_the_bridge_stops_and_the_adb_rows(xx):
    b = bg()
    tail = ' ' + b.ONLY_IDENTITY_SENT
    text = b.NO_NVIDIA_AMD_MODEL_TEXT % ('DJI Integra', 'ZV901', 'Intel UHD 630', tail)
    assert texts.localize(text) == (xx('py.texts.no_nvidia_amd_model', model='DJI Integra', code='ZV901',
                                       cards='Intel UHD 630') + ' ' + xx('py.texts.only_identity'))
    why = '\n  The video encoder (processor, libx264) could not encode on this PC'      # lane 186: why the processor failed
    assert texts.localize(text[:-len(tail)] + why) == xx('py.texts.no_nvidia_amd_model', model='DJI Integra',
                                                         code='ZV901', cards='Intel UHD 630') + why
    text = b.NVENC_OLD_CARD_TEXT % ('610', 'GeForce GTX 1060', ' (installed: 456.71)')
    assert texts.localize(text) == xx('py.texts.nvenc_old_card', need='610', card='GeForce GTX 1060',
                                      installed=' (installed: 456.71)')
    rows = '\n  Over adb: (nothing)\n  Looked for: DJI Goggles 3'
    assert texts.localize(sl.ADB_NOT_LISTED_TEXT + rows) == xx('py.texts.adb_not_listed') + rows
    assert texts.localize(dg().SILENT_BLOCK_TEXT) == xx('py.texts.silent_block')
    assert texts.localize(b.SESSION_HELD_END_TEXT) == xx('py.texts.session_held_end')


@pytest.mark.parametrize('lang', sorted(p.stem for p in LANGS.glob('*.json')))
def test_the_installed_driver_reads_in_the_windows_language(monkeypatch, lang):
    """review-l3 round 2 n2: {installed} stays a placeholder; its ' (installed: x)' is said in the window's language
    and the sentence reads the same with and without it (no doubled space, no space before a comma)."""
    monkeypatch.setattr(i18n, 'current', lambda: lang)
    head = json.loads((LANGS / (lang + '.json')).read_text(encoding='utf-8'))['py.texts.nvenc_old_card'].split('{')[0]
    for inst in ('', ' (installed: 456.71)'):
        out = texts.localize(bg().NVENC_OLD_CARD_TEXT % ('610', 'GeForce GTX 1060', inst))
        assert out.startswith(head) and '{' not in out and '  ' not in out and ' ,' not in out, out
        assert ('456.71' in out) == bool(inst), out
        assert lang == 'en' or 'installed' not in out, out


@pytest.mark.parametrize('text', ['a launcher line\n  and another', dg().LOADER_FAILED + 's (x)',
                                  'Not: If it repeats, send us the report file named below.', ''])
def test_other_text_stays_as_it_is(xx, text):
    assert texts.localize(text) == text


def test_english_comes_back_unchanged(monkeypatch):
    monkeypatch.setattr(i18n, 'current', lambda: 'en')
    for text in (sl.LINK_DROP_TEXT % 5, '%s\n%s' % (sl.SETUP_LINK_LOST_TEXT, sl.SETUP_LOST_LINE % 2),
                 sl.LINK_DROP_HINT, sl.LINK_DROP_LAST):
        assert texts.localize(text) == text


def test_every_language_has_each_key_with_its_placeholders_and_lines():
    keys = list(FORM_KEYS) + ['home.nvenc_old_card', 'home.game_load', 'home.processor',
                                         'home.encoder_stall']
    for p in sorted(LANGS.glob('*.json')):
        data = json.loads(p.read_text(encoding='utf-8'))
        for key in keys:
            assert data.get(key), (p.name, key)
            assert i18n.fits(data[key], EN[key]) and data[key].count('\n') == EN[key].count('\n'), (p.name, key)


def test_the_stats_note_names_the_first_version_this_program_recorded():
    assert 'the first version this program recorded on this PC' in EN['about.stats_note']
    assert 'used on this PC' not in EN['about.stats_note']


# ---- review-l1 m1: the 5th short connection ---------------------------------------------------------------------------
def test_after_the_fifth_short_connection_the_picture_is_not_promised(counted):  # noqa: F811
    r = counted(*[lasting(15)] * 7)
    leave = [t for t in r.said if t.startswith('Leave this window open')]
    assert len(leave) == 5 and leave[-1] == sl.LINK_DROP_LAST
    assert all('comes back by itself' in t for t in leave[:4])
    assert 'comes back' not in sl.LINK_DROP_LAST and 'stops the receiver' in sl.LINK_DROP_LAST


# ---- the window: the hint lines are the 'looking' step's hint --------------------------------------------------------
def test_the_hint_lines_become_the_looking_hint_and_stay(monkeypatch):
    monkeypatch.setattr(i18n, 'current', lambda: 'en')
    monkeypatch.setattr(stream, '_LANG', [0.0, 'en'])

    class S:
        got = []

        def _emit(self, name, payload):
            self.got.append((name, payload))
    ev = stream.Events(S(), 'receiver')
    ev.line('Receiver is running. Starting the picture...')
    ev.line('The connection to the goggles ended (x).')
    ev.line(sl.LINK_DROP_HINT)
    ev.line('Waiting for the goggles (switch them on).')
    ev.line(sl.LINK_DROP_LAST)
    ev.line(sl.LINK_DROP_LAST)
    st = [p for n, p in S.got if n == 'status']
    assert [p['step_id'] for p in st] == ['picture', 'looking', 'looking']
    assert [p.get('hint') for p in st[1:]] == [sl.LINK_DROP_HINT, sl.LINK_DROP_LAST]
    assert st[1]['since'] == st[2]['since']                 # the same step: its time goes on
