"""181-recv-g2i: the Goggles 2 / Integra bridge part of the "Goggles -> PC" tab.

The markup and the 14 language files, then the real shell.html in headless Edge with a fake `receive` API
(tests/r181_g2i_fake_api.js): pick the bridge, see its fields and steps, type an address, press Start, and the cable
path stays exactly as it was ({record} only). No goggles, no bridge, no network."""
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from test_gui_ui_rules import SHELL, UI, parse

I18N = UI / 'i18n'
EN = json.loads((I18N / 'en.json').read_text(encoding='utf-8'))
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
FAKE = Path(__file__).resolve().parent / 'r181_g2i_fake_api.js'
G2I_KEYS = [k for k in EN if k.startswith(('shell.rx_source', 'shell.rx_bridge_', 'shell.rx_msg_bridge_'))]
CLAIMS = re.compile(r'(?i)\b(?:works?|working|supports?|supported|guarantee[sd]?|always|soon|coming|ready|available'
                    r'|best|perfect)\b|\b(?:19|20)\d\d\b')


def _by_id(root, ident):
    return next(n for n in root.iter() if n.attrs.get('id') == ident)


def test_the_bridge_keys_are_in_all_14_languages_in_their_own_words():
    assert len(G2I_KEYS) == 13, G2I_KEYS
    for path in sorted(I18N.glob('*.json')):
        t = json.loads(path.read_text(encoding='utf-8'))
        missing = [k for k in G2I_KEYS if not (isinstance(t.get(k), str) and t[k].strip())]
        assert not missing, (path.name, missing)
        steps = t['shell.rx_bridge_steps'].split('\n')
        assert len(steps) == 5 and all(s.strip() for s in steps), path.name
        # what the user types stays literal in every language
        assert all(x in steps[3] for x in ('RTSP', 'ystreamer.local', '554', '/stream')), (path.name, steps[3])
        assert 'YStreamer' in steps[0] and 'Raspberry Pi 4' in steps[0], path.name
        if path.stem != 'en':
            same = [k for k in G2I_KEYS if t[k] == EN[k]]
            assert set(same) <= {'shell.rx_source'}, (path.name, same)     # German says "Goggles" too


def test_the_english_claims_nothing_it_has_not_checked():
    text = ' '.join(EN[k] for k in G2I_KEYS)
    assert not CLAIMS.search(text), CLAIMS.search(text).group(0)
    assert "menus do not" in EN['shell.rx_bridge_steps']           # the whole screen is the plan, not this tab


def test_the_markup_has_the_picker_and_the_hidden_bridge_fields():
    root = parse(SHELL)
    panel = _by_id(root, 'tp-recv')
    ids = {n.attrs.get('id') for n in panel.iter()}
    assert {'rx-source', 'rx-bridge', 'rx-bkind', 'rx-bhost', 'rx-bport', 'rx-bpath', 'rx-bpath-l'} <= ids
    assert 'hidden' in _by_id(root, 'rx-bridge').attrs
    opts = [n.attrs.get('value') for n in _by_id(root, 'rx-source').iter() if n.tag == 'option']
    assert opts == ['cable', 'bridge']                              # the cable first: the default stays Goggles 3
    assert [n.attrs.get('value') for n in _by_id(root, 'rx-bkind').iter() if n.tag == 'option'] == ['rtsp', 'srt']
    assert _by_id(root, 'rx-bhost').attrs.get('value') == 'ystreamer.local'
    assert _by_id(root, 'rx-bpath').attrs.get('value') == '/stream'


@pytest.fixture(scope='module')
def out(tmp_path_factory):
    if not os.path.exists(EDGE):
        pytest.skip('Edge not on this PC')
    tmp = tmp_path_factory.mktemp('r181g2i')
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
            '--window-size=1100,900', '--virtual-time-budget=30000', '--dump-dom', url]
    try:
        r = subprocess.run(args, capture_output=True, timeout=180, text=True, encoding='utf-8', errors='replace')
    finally:
        srv.shutdown()
    m = re.search(r'<pre id="rx-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-400:] + r.stderr[-400:]
    data = json.loads(m.group(1).replace('&quot;', '"').replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&'))
    assert 'crash' not in data, data.get('crash')
    return data


def test_the_cable_is_the_default_and_unchanged(out):
    c = out['cable']
    assert not c['bridgeShown'] and not c['helpBridge'] and c['noteShown'], c
    assert c['steps'] == EN['shell.rx_help_steps'].split('\n') and c['status'] == EN['shell.rx_msg_idle'], c
    assert c['options'] == [EN['shell.rx_source_cable'], EN['shell.rx_source_bridge']], c['options']
    assert out['cableSetup']['setup'] is True, out['cableSetup']     # negative control: the cable shows the USB setup
    assert out['cableStartCalls'] == ['start:{"record":false}'], out['cableStartCalls']
    assert not out['cableBack']['bridgeShown'] and out['cableBack']['steps'] == EN['shell.rx_help_steps'].split('\n')


def test_the_bridge_shows_its_fields_and_steps_and_no_usb_setup(out):
    b = out['bridgeSetup']
    assert b['bridgeShown'] and b['pathShown'] and b['port'] == '554' and b['host'] == 'ystreamer.local', b
    assert b['helpBridge'] and not b['noteShown'] and b['setup'] is False, b
    assert b['steps'] == EN['shell.rx_bridge_steps'].split('\n'), b['steps']
    i = out['bridgeIdle']
    assert i['status'] == EN['shell.rx_msg_bridge_idle'] and i['ph'] == EN['shell.rx_msg_bridge_idle'], i
    assert i['help'] is False, i                                     # no_adapter does not open the cable help here
    assert not out['srt']['pathShown'] and out['srt']['port'] == '9000', out['srt']


def test_start_sends_the_bridge_as_typed_and_running_locks_the_fields(out):
    assert out['startCalls'] == ['start:{"record":true,"source":"bridge","bridge":{"kind":"rtsp","host":"192.168.1.50",'
                                 '"port":"8554","path":"/live"}}'], out['startCalls']
    w = out['waiting']
    assert w['status'] == EN['shell.rx_msg_bridge_waiting'] + ' tcp: Connection refused', w
    assert w['sourceDisabled'] and w['hostDisabled'] and w['run'] == 'Stop', w
