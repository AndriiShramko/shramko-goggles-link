"""1.8.0 B-001 (10 reports up to 1.7.3): the picture is confirmed, 10-26 s later the receiver logs `push_frame vop#0:
-1001`, the goggles leave ADB and show their home screen, on every start. The reconnects after short connections in a
row now wait longer each time (3, 10, 20, 30 s; an estimate, see RECONNECT_PAUSES_S), the 5th still stops (1.7.0),
the window's end carries a code for a Try again dialog, the console offers R + Enter, and the report file gets the
number of reconnects and the last code. Fakes only (the rigs of test_screen_held / test_link_drops): no goggles, no
adb, no launcher run."""
import json
import re
import sys
import types
from pathlib import Path

import pytest

import shramko_goggles_link as sl
from test_link_drops import counted, lasting  # noqa: F401 - counted is the fixture
from test_screen_held import Enough, rig  # noqa: F401 - rig is the fixture

ROOT = Path(__file__).resolve().parents[1]
I18N = ROOT / 'gui' / 'ui' / 'i18n'
SHELL = ROOT / 'gui' / 'ui' / 'shell.html'
PUSH = 'dispout: push_frame vop#0: -1001'


@pytest.fixture
def slept(monkeypatch, counted):  # noqa: F811
    """counted(...) with the pauses of stream_rounds recorded (the rig's clock and fakes stay)."""
    pauses = []

    def go(*ends):
        monkeypatch.setattr(sl.time, 'sleep', pauses.append)
        r = counted(*ends)
        r.pauses = pauses
        return r
    return go


def with_push(seconds):
    """A connection that showed the picture, logged the receiver's -1001 and ended after `seconds`."""
    def end(args, clock):
        args.on_picture()
        args.on_goggles_log(PUSH)
        clock[0] += seconds
    return end


def test_pauses_grow_between_short_connections_and_the_fifth_still_stops(slept):
    r = slept(*[lasting(15)] * 7)
    assert isinstance(r.end, sl.Fatal) and str(r.end) == sl.LINK_DROP_TEXT % 5
    assert r.pauses == [3, 10, 20, 30, 3]       # the last one is before the stop round, no install after it
    assert r.deploys == 5 and r.events[-1] == 'reach'


def test_pauses_never_shrink_and_stay_bounded():
    got = [sl.reconnect_pause(n) for n in range(0, 9)]
    assert got[0] == got[1] == 3 and got == sorted(got) and max(got) == 30


def test_a_single_short_connection_reconnects_as_in_170(slept):
    r = slept(lasting(15), lasting(600))
    assert isinstance(r.end, Enough) and r.pauses == [3, 3] and r.deploys == 3
    assert [t for t in r.said if t.startswith(('Connecting again', 'The connection to the goggles keeps'))] == []
    assert r.said.count('Leave this window open: the picture comes back by itself when the goggles are there '
                        'again.') == 2


def test_a_long_connection_starts_the_pauses_again(slept):
    r = slept(lasting(15), lasting(15), lasting(600), lasting(15), lasting(15))
    assert isinstance(r.end, Enough) and r.pauses == [3, 10, 3, 3, 10]


def test_the_wait_line_names_the_pause_and_the_count(slept):
    r = slept(*[lasting(15)] * 3)
    assert sl.RECONNECT_WAIT_LINE % (10, 2, 5) in r.said and sl.RECONNECT_WAIT_LINE % (20, 3, 5) in r.said
    assert r.said.count(sl.LINK_DROP_HINT) == 1


def test_the_report_gets_the_count_and_the_receivers_last_code(slept):
    r = slept(*[with_push(15)] * 7)
    assert isinstance(r.end, sl.Fatal)
    assert sl.reconnect_facts() == {'reconnects': 4, 'reconnectsInRow': 5, 'reconnectLastCode': '-1001'}
    assert any(t.startswith('reconnect 4 (short connections in a row: 4, last code: -1001), pause 30 s')
               for t in r.logged)


def test_without_a_receiver_code_the_report_keeps_only_a_plain_cause(slept):
    slept(lasting(15), lasting(15))          # the rig's GogglesLost has no cause: nothing plain to keep
    assert sl.reconnect_facts() == {'reconnects': 2, 'reconnectsInRow': 2, 'reconnectLastCode': ''}
    assert sl.drop_code({}, types.SimpleNamespace(cause='connection closed')) == 'connection closed'
    odd = types.SimpleNamespace(cause=r'C:\Users\someone\adb.exe: no device 26')
    assert sl.drop_code({}, odd) is None and sl.drop_code({'code': '-1001'}, odd) == '-1001'


def test_report_build_passes_the_reconnect_facts(monkeypatch):
    import feedback
    got = {}
    monkeypatch.setattr(sl, 'RECONNECT', {'count': 3, 'in_row': 3, 'last_code': '-1001'})
    monkeypatch.setattr(feedback, 'collect', lambda *a, **k: got.update(k) or {})
    monkeypatch.setattr(feedback, 'Report', lambda bundle: bundle)
    sl.report_build('error', None, exit_class='error', argv=[])
    assert got['facts']['reconnects'] == 3 and got['facts']['reconnectLastCode'] == '-1001'
    monkeypatch.setattr(sl, 'RECONNECT', {'count': 0, 'in_row': 0, 'last_code': None})
    sl.report_build('error', None, exit_class='error', argv=[])
    assert 'reconnects' not in got['facts']           # a run without reconnects: the report as before


def test_the_window_end_carries_the_try_again_code():
    from gui import stream as gs
    assert gs.RECONNECT_LIMIT_PART == sl.LINK_DROP_STOP_PART and sl.LINK_DROP_STOP_PART in sl.LINK_DROP_TEXT % 5
    assert gs.end_extra(types.SimpleNamespace(end_code=None), sl.LINK_DROP_TEXT % 5) == {'code': 'reconnect_limit'}
    assert gs.end_extra(types.SimpleNamespace(end_code=None), sl.SETUP_LINK_LOST_TEXT) == {}


def test_the_page_asks_try_again_with_the_bar_start():
    html = SHELL.read_text(encoding='utf-8')
    i = html.index("const afterStop = {reconnect_limit: ['shell.reconnect_title', 'shell.reconnect_body'],")
    block = html[i:i + 900]
    assert "service_mode_limit: ['shell.service_mode_title', 'shell.service_mode_body']}" in block   # review-39 F1
    assert "askUser(words[0], words[1], 'shell.reconnect_retry', 'shell.close', 'play')" in block
    assert "ggl.start($('bar-run'))" in block
    embedded = json.loads(re.search(r'id="i18n-en">(.*?)</script>', html, re.S).group(1))
    assert embedded == json.loads((I18N / 'en.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('path', sorted(I18N.glob('*.json')), ids=lambda p: p.stem)
def test_every_language_has_the_dialog_with_its_own_words(path):
    d = json.loads(path.read_text(encoding='utf-8'))
    for k in ('shell.reconnect_title', 'shell.reconnect_body', 'shell.reconnect_retry', 'shell.close'):
        assert d.get(k, '').strip(), k
    body = d['shell.reconnect_body']
    hint, end = d['py.texts.link_drop_hint'], {'zh-Hans': '。', 'hi': '। '}.get(path.stem, '. ')
    first, advice = hint[:hint.index(end) + len(end)].strip(), hint[hint.index(end) + len(end):].strip()
    assert advice in body and first not in body          # the coordinator: no second "keeps ending" sentence
    assert d['shell.reconnect_retry'] in body
    assert d['shell.report_a_problem'] in body and '{' not in body


def test_the_english_dialog_names_only_what_the_repo_already_advises():
    en = json.loads((I18N / 'en.json').read_text(encoding='utf-8'))
    body = en['shell.reconnect_body']
    assert 'keeps ending soon after the start' not in body
    for words in ('USB port on the PC itself', 'another USB-C cable', 'off and on', '"Try again"', '"Report a problem"'):
        assert words in body
    assert 'because' not in body and 'fps' not in body.lower() and 'bitrate' not in body.lower()
    assert len([k for k in I18N.glob('*.json')]) == 16


def window(tmp_path, monkeypatch, png=None, code=None):
    """The real shell.html in headless Edge (the harness of test_gui_180_fund) with u180_reconnect_fake_api.js;
    `code` = another end code (review-39 F1), carried in the harness' FUND slot."""
    import test_gui_180_fund as f180
    if not Path(f180.EDGE).exists():
        pytest.skip('Edge not on this PC')
    monkeypatch.setattr(f180, 'FAKE', Path(__file__).resolve().parent / 'u180_reconnect_fake_api.js')
    return f180.edge(tmp_path, {'code': code} if code else None, shot='reconnect' if png else None, png=png)


def test_in_the_window_the_stop_asks_try_again_and_try_again_starts(tmp_path, monkeypatch):
    out = window(tmp_path, monkeypatch)
    en = json.loads((I18N / 'en.json').read_text(encoding='utf-8'))
    assert out['asked'] is True and out['title'] == en['shell.reconnect_title'] and out['body'] == en['shell.reconnect_body']
    assert out['yes'] == 'Try again' and out['no'] == en['shell.close']
    assert out['yesIcon'] == 'icons.svg#play'             # as the card's Start again, not Stop's square
    assert 'home.start' in out['after'] and out['closed'] is True


@pytest.fixture
def console(monkeypatch):
    """run() with main() replaced: `ends` = what each main() call does; the end steps do nothing."""
    calls, asked = [], []
    for name in ('keys_stop', 'set_phase', 'feedback_end', '_run_end', 'stop_trouble'):
        monkeypatch.setattr(sl, name, lambda *a, **k: None)
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)
    monkeypatch.setattr(sl, '_console_read', lambda: True)

    def go(ends, answers):
        left, said = list(ends), list(answers)

        def main():
            calls.append('main')
            end = left.pop(0)
            if end is not None:
                raise end

        def ask(prompt=''):
            asked.append(prompt)
            return said.pop(0)
        monkeypatch.setattr(sl, 'main', main)
        monkeypatch.setattr('builtins.input', ask)
        return sl.run(), calls, asked
    return go


def test_console_r_and_enter_starts_again_after_the_stop(console, monkeypatch):
    monkeypatch.setattr(sl, 'HELD_GUARD', {'guard': None, 'again': False}, raising=False)
    code, calls, asked = console([sl.Fatal(sl.LINK_DROP_TEXT % 5), None], ['r'])
    assert calls == ['main', 'main'] and code == 0 and asked == ['\n' + sl.RETRY_PROMPT]
    assert sl.HELD_GUARD['again'] is True


def test_console_enter_alone_ends_as_before(console):
    code, calls, asked = console([sl.Fatal(sl.LINK_DROP_TEXT % 5)], [''])
    assert calls == ['main'] and code == 1 and len(asked) == 1


def test_console_other_stops_offer_nothing(console):
    code, calls, asked = console([sl.Fatal(sl.SETUP_LINK_LOST_TEXT)], [])
    assert calls == ['main'] and code == 1 and asked == []


def test_a_second_main_in_this_process_keeps_the_one_copy_guard(monkeypatch):
    took = []
    fake = types.SimpleNamespace(acquire=lambda log=None: took.append(1) or object())
    monkeypatch.setitem(sys.modules, 'instance_guard', fake)
    monkeypatch.setattr(sl, 'HELD_GUARD', {'guard': None, 'again': False}, raising=False)
    first = sl.take_instance_guard([])
    assert sl.take_instance_guard([]) is not first and took == [1, 1]     # a plain second main(): asked again
    sl.HELD_GUARD['again'] = True                                          # run()'s Try again
    kept = sl.HELD_GUARD['guard']
    assert sl.take_instance_guard([]) is kept and took == [1, 1]
