"""Train 1.7.0 lane 3 (a3; triage-170 I6, I14, I3): the sender lines that explain a slow or stalled picture become one
'notice' each per session, and Home shows them in the window's language. review-l3 M1: a GTX 900/10-class card with
an old driver logs eyepiece_pc.NVENC_OLD_CARD_LINE, which the 1.6.9 nvenc_driver notice does not match."""
import json
from pathlib import Path

import pytest

import autotune
import eyepiece_pc as ep
from gui import jsapi, stream

ROOT = Path(__file__).resolve().parent.parent
REAL = ('autotune step-down: 100 fps 30.0 Mbit/s -> 50 fps 30.0 Mbit/s, restarting the encoder in the same connection '
        '(reason: low send fps 32.1/55 over 2 windows of 3 s, GPU 59 C; fps 100 to 50)')      # A-20261211-0007


class S:
    def __init__(self):
        self.got = []

    def _emit(self, name, payload):
        self.got.append((name, payload))


def run(*lines):
    s = S()
    ev = stream.Events(s, 'receiver')
    for line in lines:
        ev.line(line)
    return [p for n, p in s.got if n == 'notice'], s.got, ev


def test_the_floor_is_autotunes():
    assert '/%.0f over ' % autotune.STEP_FLOOR_FPS in stream.GAME_LOAD_LINE.pattern


def test_a_low_send_rate_step_is_one_game_load_notice_and_still_a_settings_change():
    notes, got, _ = run(REAL, REAL.replace('100 fps 30.0 Mbit/s -> 50', '50 fps 30.0 Mbit/s -> 30'))
    assert notes == [{'kind': 'receiver', 'id': 'game_load', 'n': 32, 'fps': 50, 'gpu': None, 'text': REAL}]
    assert [p['change']['why'] for n, p in got if n == 'settings'] == ['step_down', 'step_down']


@pytest.mark.parametrize('why', [
    'low send fps 32.1/55 with late pictures over 2 windows of 3 s',
    'temperature 87 C (GPU, >= 87 C)',
    'low send fps 32.1/55 over 2 windows of 3 s, the capture helper busy (>= 85 % of the time)',
    'low send fps 54.2/95 over 2 windows of 3 s'])
def test_other_step_reasons_give_no_notice(why):
    line = REAL.split('(reason: ')[0] + '(reason: %s)' % why
    assert run(line)[0] == []


def test_the_processor_chain_line_is_one_notice_and_still_its_step():
    line = 'Streaming with %s (%s%s), %d frames per second.' % (ep.ENCODER_NAMES['libx264'], 'ddagrab', '', 50)
    notes, got, _ = run(line, line)
    assert notes == [{'kind': 'receiver', 'id': 'processor', 'n': 50, 'gpu': None, 'text': line}]
    assert [p['capture'] for n, p in got if n == 'settings'][-1] == 'ddagrab'
    gpu = 'Streaming with %s (%s%s), %d frames per second.' % ('NVIDIA', 'ddagrab', '', 100)
    assert run(gpu)[0] == []


def test_the_stall_hint_is_one_notice():
    notes = run(ep.STALL_HINT, ep.STALL_HINT)[0]
    assert [(p['id'], p['n']) for p in notes] == [('encoder_stall', 0)]


def test_the_phone_experimental_label_is_one_notice_and_matches_the_sender():
    # #287: the phone source's honest label becomes ONE 'notice' per session, and the GUI constant must stay the
    # sender's exact line (eyepiece_pc.PHONE_EXPERIMENTAL_LINE) so the window and the run log say the same thing
    assert stream.PHONE_EXPERIMENTAL_LINE == 'phone source: experimental, not tested on goggles.'
    notes = run(stream.PHONE_EXPERIMENTAL_LINE, stream.PHONE_EXPERIMENTAL_LINE)[0]
    assert notes == [{'kind': 'receiver', 'id': 'phone_experimental', 'n': 0, 'gpu': None,
                      'text': stream.PHONE_EXPERIMENTAL_LINE}]


@pytest.mark.parametrize('inst', ['', ' (installed: 456.71)'])
def test_the_old_card_line_is_one_notice(inst):
    line = ep.NVENC_OLD_CARD_LINE % ('610', 'GeForce GTX 1060', inst)
    assert not stream.NVENC_DRIVER_LINE.search(line)
    notes = run(line, line)[0]
    assert notes == [{'kind': 'receiver', 'id': 'nvenc_old_card', 'n': 610, 'card': 'GeForce GTX 1060', 'gpu': None,
                      'text': line}]


def test_the_bridges_old_card_stop_is_no_home_notice():
    import bridge_goggles2
    assert run(bridge_goggles2.NVENC_OLD_CARD_TEXT % ('610', 'GeForce GTX 1060', ''))[0] == []


def test_no_notice_after_the_session_ended():
    s = S()
    ev = stream.Events(s, 'receiver')
    ev.close()
    ev.line(REAL)
    assert [n for n, _ in s.got if n == 'notice'] == []


def test_home_and_the_contract_know_each_notice():
    home = (ROOT / 'gui' / 'ui' / 'screens' / 'home.html').read_text(encoding='utf-8')
    langs = {p.name: json.loads(p.read_text(encoding='utf-8')) for p in (ROOT / 'gui' / 'ui' / 'i18n').glob('*.json')}
    for nid, key, el, names in (('nvenc_old_card', 'home.nvenc_old_card', 'home-pic-oldcard', ('{need}', '{card}')),
                                ('game_load', 'home.game_load', 'home-pic-gameload', ('{n}', '{fps}')),
                                ('processor', 'home.processor', 'home-pic-cpu', ('{n}',)),
                                ('encoder_stall', 'home.encoder_stall', 'home-pic-stall', ()),
                                ('phone_experimental', 'home.phone_experimental', 'home-pic-phone', ())):
        assert "%s: ['%s', '%s']" % (nid, el, key) in home and 'id="%s"' % el in home
        assert "'%s'" % nid in jsapi.EVENTS['notice'] and key in jsapi.EVENTS['notice']
        assert all(n in langs['en.json'][key] for n in names), key
        for name, data in langs.items():                           # a table may lack a key: the window shows English
            assert key not in data or all(n in data[key] for n in names), (name, key)
    assert '.textContent = on ? ggl.t(' in home and 'innerHTML' not in home.split('const NOTES')[1].split('</script>')[0]


def test_a_new_session_starts_without_the_notices_of_the_last_one():
    """review-l3 round 2 N1: Start after Stop must not show the previous session's game_load / processor / stall /
    old-card sentence, so the 'starting' branch of Home empties the notices and shows that."""
    home = (ROOT / 'gui' / 'ui' / 'screens' / 'home.html').read_text(encoding='utf-8')
    line = next(x for x in home.splitlines() if "if (s === 'starting')" in x)
    assert 'for (const k in notes) delete notes[k];' in line and line.index('delete notes[') < line.index('showNotes()')


# review-l3 round 2 n1: a low send rate can also be a weak card at a high resolution, so the sentence only says maybe
MAYBE = {'en': 'may be using', 'fr': 'peut-être', 'hu': 'Lehet, hogy', 'pl': 'Możliwe, że', 'ru': 'Возможно,',
         'tr': 'kullanıyor olabilir', 'uk': 'Можливо,', 'zh-Hans': '可能有',
         # 1.7.1: registered before their files land (PRs #331, #340, #341, #345, #347, #348)
         'id': 'mungkin', 'de': 'möglicherweise', 'it': 'potrebbe', 'pt-BR': 'pode estar', 'nl': 'mogelijk', 'cs': 'možná'}


def test_the_game_load_sentence_does_not_say_for_certain_what_uses_the_card():
    langs = {p.stem: json.loads(p.read_text(encoding='utf-8')) for p in (ROOT / 'gui' / 'ui' / 'i18n').glob('*.json')}
    # a table may lack the key (the window then shows the English sentence); every table that has it is registered here
    said = {name: data['home.game_load'] for name, data in langs.items() if 'home.game_load' in data}
    assert 'en' in said and set(said) <= set(MAYBE), set(said) - set(MAYBE)
    for name, text in said.items():
        assert MAYBE[name] in text, (name, text)
