"""181-recv (owner 18.12): the second Home tab is the working "Goggles -> PC" (beta): live picture, record, status, help.

Checked on the window's files (markup, the 14 language files) and on the real shell.html in headless Edge with a fake
`receive` API (tests/r181_recv_fake_api.js) that answers a scripted state and records every call. No goggles, no adb,
no USB, no network: the backend (gui/recv/*) is another worker's and is not imported here."""
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from test_gui_ui_rules import SHELL, UI, has_icon, parse

I18N = UI / 'i18n'
EN = json.loads((I18N / 'en.json').read_text(encoding='utf-8'))
LANGS = sorted(p.stem for p in I18N.glob('*.json'))
from page_browser import BROWSER as EDGE, SKIP as NO_BROWSER  # noqa: E402 - Chrome; Edge only when GGL_TEST_BROWSER=edge
FAKE = Path(__file__).resolve().parent / 'r181_recv_fake_api.js'
RX_KEYS = [k for k in EN if k.startswith('shell.rx_')]
# the message keys the backend sends (the contract of 18.12)
MSG_KEYS = ['shell.rx_msg_' + m for m in ('idle', 'busy_pc', 'no_adapter', 'several', 'needs_setup', 'setup_cancelled',
                                          'setup_failed', 'waiting_picture', 'live', 'picture_stopped', 'no_ffmpeg', 'saved',
                                          'record_failed', 'error')]
# wording that would say more than the tab can: works/supported, a time promise, a year
CLAIMS = re.compile(r'(?i)\b(?:works?|working|supports?|supported|guarantee[sd]?|always|soon|coming|shortly|upcoming|ready'
                    r'|released?|launch(?:es|ed)?|available|best|perfect)\b|\b(?:19|20)\d\d\b|\bnext (?:week|month|year|version)\b')
PLACEHOLDER = re.compile(r'\{\w+\}')


def _by_id(root, ident):
    return next(n for n in root.iter() if n.attrs.get('id') == ident)


# ---- the files -----------------------------------------------------------------------------------------------------

def test_every_backend_message_and_every_rx_key_is_in_all_14_languages_in_its_own_words():
    assert len(LANGS) == 15 and 'en' in LANGS, LANGS
    assert set(MSG_KEYS) <= set(RX_KEYS) and 'shell.rx_admin_note' in RX_KEYS and 'shell.rx_help_steps' in RX_KEYS
    for lang in LANGS:
        t = json.loads((I18N / (lang + '.json')).read_text(encoding='utf-8'))
        missing = [k for k in RX_KEYS if not (isinstance(t.get(k), str) and t[k].strip())]
        assert not missing, (lang, missing)
        holes = [k for k in RX_KEYS if sorted(PLACEHOLDER.findall(t[k])) != sorted(PLACEHOLDER.findall(EN[k]))]
        assert not holes, (lang, holes)
        steps = t['shell.rx_help_steps'].split('\n')
        assert len(steps) == 5 and all(s.strip() for s in steps), lang
        # DJI's English setting names stay in quotes, untranslated, in the right steps
        assert ('"OTG Wired Connection to Computer"' in steps[1]
                and '"Share Liveview to Mobile Device via Wi-Fi"' in steps[2]), (lang, steps)
        if lang != 'en':
            same = [k for k in RX_KEYS if t[k] == EN[k]]
            assert len(same) <= 7, (lang, same)          # REC, fps, Mbit/s, Start, Stop, Folder may match; text may not
            assert t['shell.rx_lead'] != EN['shell.rx_lead'] and t['shell.rx_help_steps'] != EN['shell.rx_help_steps'], lang
            assert all(t[k] != EN[k] for k in MSG_KEYS), (lang, [k for k in MSG_KEYS if t[k] == EN[k]])


def test_the_english_claims_nothing_beyond_the_brief():
    text = ' '.join(EN[k] for k in RX_KEYS + [k for k in EN if k.startswith('shell.recv_')])
    assert not CLAIMS.search(text), CLAIMS.search(text).group(0)
    assert EN['shell.recv_tab_recv'] == 'Goggles \u2192 PC' and EN['shell.recv_badge'] == 'beta'
    assert 'no re-encode' in EN['shell.rx_lead'] and 'Windows may ask for administrator permission once' in EN['shell.rx_admin_note']
    for gone in ('shell.recv_lead', 'shell.recv_status', 'shell.recv_k1', 'shell.recv_clean', 'shell.recv_plan'):
        assert gone not in EN, gone                       # the research lines that said nothing receives video


def test_the_panel_markup_has_the_picture_the_controls_and_icons_on_every_button():
    root = parse(SHELL)
    panel = _by_id(root, 'tp-recv')
    ids = {n.attrs.get('id') for n in panel.iter()}
    assert {'rx-view', 'rx-img', 'rx-ph', 'rx-full', 'rx-status', 'rx-stats', 'rx-from', 'rx-run', 'rx-record', 'rx-setup',
            'rx-setup-row', 'rx-folder', 'rx-folder-change', 'rx-folder-open', 'rx-help', 'rx-steps', 'rx-rec',
            'rx-quality-now'} <= ids
    view = _by_id(root, 'rx-view')
    assert _by_id(root, 'rx-img') in list(view.iter()) and _by_id(root, 'rx-full') in list(view.iter())
    assert 'hidden' in _by_id(root, 'rx-setup-row').attrs and 'hidden' in _by_id(root, 'rx-img').attrs
    assert _by_id(root, 'rx-status').attrs.get('role') == 'status'
    for b in (n for n in panel.iter() if n.tag in ('button', 'summary')):
        assert has_icon(b), b.attrs
        assert b.text().strip() or (b.attrs.get('aria-label') and b.attrs.get('data-i18n-aria-label')), b.attrs
    assert _by_id(root, 'rx-full').attrs['data-i18n-aria-label'] == 'shell.rx_fullscreen'
    assert _by_id(root, 'rx-steps').tag == 'ol'
    css = SHELL.read_text(encoding='utf-8')
    assert 'aspect-ratio:16/9' in css[css.index('/* 181-recv'):css.index('.missing{')]


# ---- in the real window: headless Edge, one run, many checks -------------------------------------------------------

@pytest.fixture(scope='module')
def out(tmp_path_factory):
    if not os.path.exists(EDGE):
        pytest.skip(NO_BROWSER)
    tmp = tmp_path_factory.mktemp('r181')
    ui = tmp / 'ui'
    shutil.copytree(UI, ui)
    shutil.copy(FAKE, ui / 'fake.js')
    shell = (ui / 'shell.html').read_text(encoding='utf-8')
    assert '<script>\n(function(){' in shell
    (ui / 'shell.html').write_text(shell.replace('<script>\n(function(){', '<script src="fake.js"></script>\n<script>\n(function(){', 1),
                                   encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:%d/shell.html' % srv.server_address[1]
    args = [EDGE, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--user-data-dir=' + str(tmp / 'edge'),
            '--window-size=1100,900', '--virtual-time-budget=60000', '--dump-dom', url]
    try:
        r = subprocess.run(args, capture_output=True, timeout=180, text=True, encoding='utf-8', errors='replace')
    finally:
        srv.shutdown()
    m = re.search(r'<pre id="rx-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-400:] + r.stderr[-400:]
    data = json.loads(m.group(1).replace('&quot;', '"').replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&'))
    assert 'crash' not in data, data.get('crash')
    return data


def test_idle_shows_the_idle_message_start_and_the_help_steps_as_a_list(out):
    i = out['idle']
    assert out['beforeOpen'] == 0, out['beforeOpen']                     # no poll while the PC tab shows
    assert i['status'] == EN['shell.rx_msg_idle'] and i['ph'] == EN['shell.rx_msg_idle'] and i['phShown'], i
    assert i['run'] == 'Start' and not i['runDisabled'] and not i['runStop'] and i['runIcon'] == 'icons.svg#play', i
    assert i['recordDisabled'] and i['record'] == 'Record' and not i['setup'] and not i['imgShown'] and i['img'] is None, i
    assert i['folder'] == 'C:\\Users\\x\\Videos\\Goggles' and i['stats'] == '' and not i['rec'], i
    assert out['stepsTag'] == 'OL' and out['steps'] == EN['shell.rx_help_steps'].split('\n'), out['steps']
    assert out['cannot']['runDisabled'] is True, out['cannot']                     # !can_start and not running


def test_the_setup_button_shows_only_on_needs_setup_and_calls_setup_network(out):
    assert out['needsSetup']['setup'] is True and out['needsSetup']['status'] == EN['shell.rx_msg_needs_setup'], out['needsSetup']
    assert out['setupCalls'] == ['setup_network'], out['setupCalls']
    for step in ('idle', 'noAdapter', 'ready', 'live', 'error'):
        assert out[step]['setup'] is False, step
    # no adapter: the help opens once; closed by the user it stays closed
    assert out['idle']['help'] is False and out['noAdapter']['help'] is True and out['helpAfterClose'] is False, out


def test_start_sends_record_from_start_and_the_picture_is_set_once_per_url(out):
    assert out['startCalls'] == ['start:{"record":true,"consent":true}'], out['startCalls']   # after the consent card
    w, lv = out['waiting'], out['live']
    assert w['img'] == '/recv/live.mjpg?k=abc' and w['phShown'] and w['ph'] == EN['shell.rx_msg_waiting_picture'], w
    assert w['run'] == 'Stop' and w['runStop'] and w['runIcon'] == 'icons.svg#stop' and w['fromDisabled'], w
    assert lv['img'] == '/recv/live.mjpg?k=abc' and lv['imgShown'] and not lv['phShown'], lv
    assert out['polls2s'] >= 3, out['polls2s']                             # it kept polling every 500 ms ...
    assert out['srcSets'] == ['/recv/live.mjpg?k=abc'], out['srcSets']    # ... and the picture was set only once
    assert out['error']['img'] is None and not out['error']['imgShown'], out['error']


def test_the_service_mode_step_shows_an_enabled_stop_and_no_record(out):
    """G8 59c28050 F1: for the whole service-mode step the button is Stop, enabled, and it calls stop()."""
    st = out['step']
    assert st['run'] == 'Stop' and st['runStop'] and not st['runDisabled'] and st['runIcon'] == 'icons.svg#stop', st
    assert st['recordDisabled'] is True and st['status'] == EN['shell.rx_msg_service_mode'], st
    assert out['stepStopCalls'] == ['stop'], out['stepStopCalls']             # no consent card, no second start
    sp = out['stepStopping']
    assert sp['runDisabled'] is True and sp['status'] == EN['shell.rx_msg_service_stopping'], sp
    # NEG: the same Stop button outside a running phase is Start (idle), so the check above is not always true
    assert out['idle']['run'] == 'Start' and not out['idle']['runStop'], out['idle']


def test_the_fallback_reason_is_in_the_status_line(out):
    """G8 59c28050 F2a: the OTG path that runs because service mode was not used says why."""
    why = EN['shell.rx_msg_fallback'].replace('{why}', 'adb does not see the goggles')
    assert out['fbStep']['status'] == why and out['fbStep']['runStop'], out['fbStep']
    assert out['fbWaiting']['status'] == why + ' ' + EN['shell.rx_msg_waiting_picture'], out['fbWaiting']
    assert out['fbWaiting']['ph'] == EN['shell.rx_msg_waiting_picture'], out['fbWaiting']   # the picture's own text
    # NEG: without a reason the same phase shows only its own text
    assert out['waiting']['status'] == EN['shell.rx_msg_waiting_picture'], out['waiting']


def test_stats_line_and_quality_hide_unknown_parts(out):
    assert out['live']['stats'] == '1920\u00d71080 \u00b7 30 fps \u00b7 6.5 Mbit/s \u00b7 12 dropped \u00b7 00:42', out['live']
    assert out['live']['quality'] == 'Now: 1920\u00d71080 \u00b7 30 fps', out['live']
    assert out['partial']['stats'] == '30 fps \u00b7 1:02:05', out['partial']
    assert out['partial']['quality'] == 'Now: 30 fps', out['partial']
    assert out['idle']['quality'] == '', out['idle']


def test_record_toggles_and_shows_rec_with_the_file(out):
    assert out['live']['recordDisabled'] is False and out['live']['recordPressed'] == 'false'
    r = out['recording']
    assert r['rec'] and r['recFile'] == 'C:\\Users\\x\\Videos\\Goggles\\goggles-001.ts', r
    assert r['record'] == 'Stop recording' and r['recordPressed'] == 'true', r
    assert out['recordCalls'] == ['record:true', 'record:false'], out['recordCalls']


def test_stop_full_screen_folder_and_backend_messages(out):
    assert out['fs'] == ['rx-view'], out['fs']
    assert out['stopCalls'] == ['stop'], out['stopCalls']
    assert out['error']['status'] == EN['shell.rx_msg_no_ffmpeg'] + ' ffmpeg.exe', out['error']
    assert out['unknown']['status'] == EN['shell.rx_msg_error'] and 'shell.' not in out['unknown']['ph'], out['unknown']
    # a refused start (the PC -> goggles stream runs): the backend's words, not blocked by the window
    assert out['refusedCalls'] == ['start:{"record":true,"consent":true}'] and out['refused'] == EN['shell.rx_msg_busy_pc'], out
    assert out['saySaved'] == EN['shell.rx_msg_saved'] + ' C:\\v\\a.ts', out['saySaved']
    assert out['folderCalls'] == ['choose_folder', 'open_folder'], out['folderCalls']
    assert not CLAIMS.search(out['panelText']), CLAIMS.search(out['panelText']).group(0)


def test_polling_stops_when_the_tab_or_the_window_is_hidden(out):
    assert out['pollsHidden'] == 0 and out['imgAfterHide'] is None, out     # PC tab: no poll, the preview dropped
    assert out['pollsBack'] >= 2, out['pollsBack']                         # back on the tab: polling again
    assert out['pollsWinHidden'] == 0, out['pollsWinHidden']               # the window minimised / hidden
    assert out['pollsWinBack'] >= 1, out['pollsWinBack']
    assert out['pollsOffHome'] == 0, out['pollsOffHome']                   # another screen: the tab is closed


# ---- 181-fixB (review 18.12): consent before the first Start, no drone promise -------------------------------------
# Start changes the goggles (service mode until power-off, DJI's "Share Liveview" tile, our relay in /data/local/tmp):
# the first Start of a window opens the consent card #rx-consent; only its Agree, once ticked, calls receive.start, and
# always with consent: true. Cancel and Escape call nothing; Stop never asks; the yes lasts for this window only.

CONSENT_KEYS = ['shell.rx_consent_' + k for k in ('t', 'service', 'share', 'relay', 'left', 'ack', 'yes', 'no')]
CONSENT_MSG = 'shell.rx_msg_consent_needed'


def _script():
    html = SHELL.read_text(encoding='utf-8')
    return html[html.index('<script>\n(function(){'):]


def test_the_consent_texts_are_in_all_14_languages_in_their_own_words():
    for lang in LANGS:
        t = json.loads((I18N / (lang + '.json')).read_text(encoding='utf-8'))
        missing = [k for k in CONSENT_KEYS + [CONSENT_MSG] if not (isinstance(t.get(k), str) and t[k].strip())]
        assert not missing, (lang, missing)
        # what changes and how it is undone: DJI's tile name stays English in quotes, our program and its folder named
        assert '"Share Liveview to Mobile Device via Wi-Fi"' in t['shell.rx_consent_share'], lang
        assert 'ggl_lvrelay' in t['shell.rx_consent_relay'] and '/data/local/tmp' in t['shell.rx_consent_relay'], lang
        # 181 re-review (b): what a crash or a pulled cable leaves (the file, until the next Start and Stop), and
        # that a power-off still ends service mode; the file and its folder named in every language
        assert 'ggl_lvrelay' in t['shell.rx_consent_left'] and '/data/local/tmp' in t['shell.rx_consent_left'], lang
        if lang != 'en':
            same = [k for k in CONSENT_KEYS + [CONSENT_MSG] if t[k] == EN[k]]
            assert not same, (lang, same)
    assert EN['shell.rx_consent_relay'].endswith('Stop deletes it.') and 'power them off' in EN['shell.rx_consent_service']
    assert 'Stop switches it back off if this program switched it on' in EN['shell.rx_consent_share']
    left = EN['shell.rx_consent_left']
    assert all(w in left for w in ('crashes', 'cable is pulled', 'until the next Start and Stop',
                                   'until you delete it', 'powering the goggles off still ends service mode')), left
    assert left.count('.') == 1 and left.endswith('.'), left                  # one sentence


def test_the_lead_promises_no_drone_picture_only_what_was_seen_live():
    lead = EN['shell.rx_lead']
    assert 'drone' not in lead.lower(), lead
    assert all(w in lead for w in ('menus', 'Album', "goggles' card", 'analog view', 'no re-encode')), lead


def test_the_consent_card_is_the_analog_cards_markup_in_the_tab():
    root = parse(SHELL)
    card = _by_id(root, 'rx-consent')
    assert card in list(_by_id(root, 'tp-recv').iter()) and 'hidden' in card.attrs, card.attrs
    assert card.attrs.get('class') == 'anacard' and card.attrs.get('aria-labelledby') == 'rx-consent-t', card.attrs
    keys = {n.attrs.get('data-i18n') for n in card.iter()}
    assert set(CONSENT_KEYS) <= keys, keys
    box = _by_id(root, 'rx-consent-ok')
    assert box.attrs.get('type') == 'checkbox' and 'checked' not in box.attrs
    assert any(n.tag == 'label' and n.attrs.get('class') == 'anaconsent' and box in list(n.iter()) for n in card.iter())
    assert 'disabled' in _by_id(root, 'rx-consent-yes').attrs                # Agree waits for the tick
    css = SHELL.read_text(encoding='utf-8')
    assert '.rxconsent' not in css and 'rx-consent{' not in css               # no new dialog style


def test_only_the_agreed_start_calls_receive_start_and_always_with_consent_true():
    js = _script()
    assert js.count('rx.start(') == 1, js.count('rx.start(')                  # one place starts ...
    body = js[js.index('function rxStart(){'):]
    body = body[:body.index('\n  }\n')]
    assert 'o.consent = true;' in body and body.index('o.consent = true;') < body.index('rx.start(o)'), body
    run = js[js.index("$('rx-run').addEventListener('click'"):]
    run = run[:run.index('\n  });\n')]
    assert 'rx.start' not in run and 'rx.stop()' in run, run                   # ... and the Start button is not it
    assert run.index('rx.stop()') < run.index('rxConsent(true)') < run.index('rxStart()'), run   # Stop never asks
    assert "if (!rxAgreed) { rxConsent(true); return; }" in run, run
    assert js.count('rxAgreed = true') == 1, js.count('rxAgreed = true')
    yes = js[js.index("$('rx-consent-yes').addEventListener('click'"):]
    yes = yes[:yes.index('\n  });\n')]
    assert "if (!$('rx-consent-ok').checked) return;" in yes and 'rxAgreed = true' in yes, yes
    rx = js[js.index('// ---- 181-recv (owner 18.12): the Goggles -> PC panel'):js.index('const TABS = ')]
    assert 'localStorage' not in rx and 'sessionStorage' not in rx and 'document.cookie' not in rx   # this window only


def test_the_first_start_asks_first_cancel_and_escape_call_nothing(out):
    o = out['consentOpen']
    assert o['shown'] and o['calls'] == [] and o['yesDisabled'] and not o['ticked'], o
    assert o['focus'] == 'rx-consent-ok', o                                    # the keyboard lands on the tick
    assert out['consentUnticked']['calls'] == [] and out['consentUnticked']['shown'], out['consentUnticked']
    assert not out['consentCancel']['shown'] and out['consentCancel']['calls'] == [], out['consentCancel']
    assert out['consentAgain']['shown'] and not out['consentAgain']['ticked'], out['consentAgain']   # asks again
    assert not out['consentEsc']['shown'] and out['consentEsc']['calls'] == [], out['consentEsc']
    assert not out['consentTicked']['yesDisabled'], out['consentTicked']
    assert out['startCalls'] == ['start:{"record":true,"consent":true}'], out['startCalls']
    assert not out['consentAfterYes']['shown'], out['consentAfterYes']
    for k in CONSENT_KEYS[:5]:
        assert EN[k] in out['consentText'], k
    assert not CLAIMS.search(out['consentText']), CLAIMS.search(out['consentText']).group(0)


def test_stop_never_asks_and_a_second_start_in_this_window_does_not_ask_again(out):
    assert out['stopCalls'] == ['stop'] and not out['consentOnStop']['shown'], out['consentOnStop']
    assert not out['consentSecond']['shown'], out['consentSecond']
    assert out['refusedCalls'] == ['start:{"record":true,"consent":true}'], out['refusedCalls']
    # the backend refused for want of consent: its words show, and the next Start asks again
    assert out['needCalls'] == ['start:{"record":true,"consent":true}'] and out['needSay'] == EN[CONSENT_MSG], out
    assert out['needAgain']['shown'] and out['needAgain']['calls'] == [], out['needAgain']
