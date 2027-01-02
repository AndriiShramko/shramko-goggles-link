"""1.10.5: where a person reports or asks, the window offers their own AI agent (the Build it with us panel), and the
AR gates texts say what anyone can try today and what comes next. No goggles, no adb, no USB, no network."""
import json

import pytest

import shramko_goggles_link as sl
from test_gui_report import env  # noqa: F401 - the fixture
from test_gui_ui_rules import SCREENS, UI, parse, scripts

import gui.argates as argates
import gui.community as community
import gui.report as rp

REPORT = SCREENS / 'report.html'
LANGS = sorted(p.stem for p in (UI / 'i18n').glob('*.json'))
OFFER = 'Or let your own AI agent try the repair.'


def table(lang):
    return json.loads((UI / 'i18n' / (lang + '.json')).read_text(encoding='utf-8'))


def by_id(root, ident):
    return next(n for n in root.iter() if n.attrs.get('id') == ident)


def test_the_ready_report_and_the_sent_one_offer_the_persons_own_agent():
    root = parse(REPORT)
    for stage, ident in (('built', 'rp-build-ready'), ('done', 'rp-build-us')):
        button = by_id(root, ident)
        card = next(a for a in button.chain() if a.attrs.get('data-stage'))
        assert card.attrs['data-stage'] == stage and 'data-build' in button.attrs and 'data-mine' in button.attrs
        text = ' '.join(card.text().split())
        for words in ('Do not want to wait for us?', 'try the repair on this PC today', 'try to build your idea on this PC',
                      'It is a try and may not work; your installed program stays as it is.',
                      'you are on the list of contributors by name', 'Build it with us'):
            assert words in text, (stage, words)
        spans = {n.attrs['data-for']: n for n in card.iter() if 'data-for' in n.attrs}
        assert set(spans) == {'Problem', 'Idea'} and 'hidden' in spans['Idea'].attrs and 'hidden' not in spans['Problem'].attrs
    ids = [n.attrs.get('id') for n in root.iter()]
    assert ids.index('rp-build-ready') < ids.index('rp-send')              # above Send, and Send stays
    src = scripts(REPORT)
    assert "el.hidden = el.dataset.for !== kind" in src
    assert "b.dataset.problem = $('rp-text').value.trim();" in src


def test_the_offer_banner_has_a_second_button_after_the_report_button():
    root = parse(REPORT)
    buttons = [n for n in by_id(root, 'rp-offer').iter() if n.tag == 'button']
    assert [n.attrs['id'] for n in buttons] == ['rp-offer-go', 'rp-offer-build']
    assert 'data-build' in buttons[1].attrs and 'hidden' in buttons[1].attrs
    src = scripts(REPORT)
    assert "$('rp-offer-build').hidden = p.trigger !== 'error' && p.trigger !== 'trouble';" in src
    assert "$('rp-offer-build').dataset.problem = p.problem || '';" in src


def test_an_offer_carries_the_reasons_of_the_run_and_the_prompt_drops_what_is_personal(env, monkeypatch):  # noqa: F811
    a = env()
    monkeypatch.setattr(sl, 'trouble_reasons', lambda p: [])
    a.session.emit('session_end', {'kind': 'picture', 'reason': 'ended', 'clean': False,
                                   'text': r'no file C:\Users\somebody\a.log, write to a@b.example'})
    b = env()
    monkeypatch.setattr(sl, 'trouble_reasons', lambda p: ['the picture stopped', 'a lost connection'])
    sl.FB['state'] = object()
    b.session.emit('session_end', {'kind': 'picture', 'reason': 'ended', 'clean': False, 'text': 'x'})
    b.session.emit('session_end', {'kind': 'picture', 'reason': 'ended', 'clean': True, 'text': 'x'})
    first = next(p for n, p in a.emitted if n == 'report_offer')
    prompt = community.build_prompt('1.10.5', first['problem'])
    assert 'no file [path]' in prompt and 'somebody' not in prompt and 'a@b.example' not in prompt
    got = [p['problem'] for n, p in b.emitted if n == 'report_offer']
    assert got == ['the picture stopped, a lost connection'] * 2
    assert rp.OFFER_TEXT['error'].endswith(OFFER) and rp.OFFER_TEXT['trouble'].endswith(OFFER)


@pytest.mark.parametrize('lang', LANGS)
def test_every_language_has_the_offer_and_what_is_there_today(lang):
    t = table(lang)
    for key in ('report.agent_title', 'report.agent_problem', 'report.agent_idea', 'argates.try', 'argates.know',
                'argates.mcp_label', 'argates.copy_mcp', 'argates.today_flat', 'argates.today_try',
                'argates.today_yours', 'argates.today_now'):
        assert t.get(key), key
    assert '2027' not in t['argates.today_title'] + t['argates.card_text']      # owner 2.1.2027: what is there, not since when
    assert 'v0.11.0-alpha' in t['argates.today_yours'] and 'Shramko Analog FPV Link' in t['argates.today_yours']
    for gone in ('argates.today_install', 'argates.today_table', 'argates.today_room', 'argates.today_pc',
                 'report.want_to_fix_it_yourself_with'):
        assert gone not in t, gone
    if lang != 'en':
        en = table('en')
        for key in ('report.agent_problem', 'report.agent_idea', 'py.report.offer_error', 'argates.today_flat'):
            assert t[key] != en[key], key


def test_the_two_new_buttons_and_the_address_for_agents(tmp_path):
    assert argates.address('try') == ('https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/ar-gates/'
                                      'README.md#a-room-to-begin-with-no-goggles-no-drone')
    assert argates.address('connect', 'ru') == 'https://fpv-ar.skills.flyreelstudio.eu/en/#connect'
    assert argates.ArGatesApi(None, None, base=tmp_path).state('de')['mcp'] == 'https://fpv-ar.skills.flyreelstudio.eu/mcp'
    src = (SCREENS / 'argates.html').read_text(encoding='utf-8')
    assert 'data-ag="try"' in src and 'data-ag="connect"' in src and "copy('ag-copy-mcp', 'ag-mcp'" in src
