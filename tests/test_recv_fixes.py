"""Lane 181-recv, fixes before the live check: the LiveView session id range and the receiving refusal's i18n key."""
import json
from pathlib import Path

import pytest

from gui import jsapi as js
from gui import stream
from gui.recv import live_protocol

I18N = Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'i18n'
LANGS = ('en', 'cs', 'de', 'fr', 'hu', 'id', 'it', 'nl', 'pl', 'pt-BR', 'ru', 'tr', 'uk', 'zh-Hans')


class EdgeRandom:
    """A stand-in for the module's `random` that always picks one end of the range it is asked for."""

    def __init__(self, high):
        self.high = high
        self.asked = []

    def randrange(self, start, stop=None):
        lo, hi = (0, start) if stop is None else (start, stop)
        self.asked.append(('randrange', lo, hi - 1))
        return hi - 1 if self.high else lo

    def randint(self, a, b):
        self.asked.append(('randint', a, b))
        return b if self.high else a


@pytest.mark.parametrize('high', (False, True), ids=('low_end', 'high_end'))
def test_the_session_id_is_never_0_or_0xffff(monkeypatch, high):
    edge = EdgeRandom(high)
    monkeypatch.setattr(live_protocol, 'random', edge)
    session = live_protocol.LiveProtocol().session
    assert 1 <= session <= 0xFFFE, (hex(session), edge.asked)
    assert edge.asked == [('randint', 1, 0xFFFE)]
    assert live_protocol.LiveProtocol(session=0x1234).session == 0x1234     # an explicit id is kept as given


def test_the_build_with_us_contract_says_what_the_goggles_to_pc_tab_does():
    doc = ' '.join(js.CommunityApi.build_with_us.__doc__.split())
    assert 'Goggles to PC / phone tab' not in doc
    assert "the Goggles -> PC tab, which receives the goggles' LiveView picture on this PC" in doc


def _table(lang):
    return json.loads((I18N / f'{lang}.json').read_text(encoding='utf-8'))


def test_the_receiving_refusal_has_its_key_in_all_14_languages_in_their_own_words():
    assert stream._KNOWN[stream.RECEIVING_TEXT] == 'py.stream.receiving'
    assert _table('en')['py.stream.receiving'] == stream.RECEIVING_TEXT
    for lang in LANGS:
        table = _table(lang)
        text = table['py.stream.receiving']
        assert table['shell.recv_tab_recv'] in text, lang          # names the tab as the tab reads in that language
        if lang != 'en':
            assert text != stream.RECEIVING_TEXT, lang


def test_the_receiving_refusal_reaches_the_page_in_the_window_language(monkeypatch):
    monkeypatch.setattr(stream, '_language', lambda: 'uk')
    assert stream.shown(stream.RECEIVING_TEXT) == _table('uk')['py.stream.receiving']
    monkeypatch.setattr(stream, '_language', lambda: 'en')
    assert stream.shown(stream.RECEIVING_TEXT) == stream.RECEIVING_TEXT
