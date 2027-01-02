"""The AR program's buttons on the real shell.html in headless Chrome: the card on Home and the AR gates screen press the same
api and show what its events say. The fake api is that of tests/test_gui_1101_n3_card.py. No goggles, no network."""
import html
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
from page_browser import BROWSER, SKIP

UI = Path(__file__).resolve().parents[1] / 'gui' / 'ui'
FAKE = Path(__file__).resolve().parent / 'u1101_n3_fake_api.js'
ITS_RUN = "window.addEventListener('load', () => setTimeout(run, 1500));"
APP = """
  const calls = [], none = {ok: true, offered: true, state: 'none', version: '0.2.0-alpha', installed: null, newer: false, open: false,
                            size_mb: 228, done_mb: 0, percent: 0, test: false};
  const say = more => Object.assign({}, none, more), ours = {installed: '0.2.0-alpha'};
  const now = [Object.assign({}, none, window.FIRST || {})];
  const does = (name, next) => function(){ calls.push([name].concat(Array.from(arguments))); now[0] = say(next); return Promise.resolve(now[0]); };
  api.home.get_settings = () => ok({settings: {language: window.TONGUE}, language: window.TONGUE, languages: [{code: window.TONGUE, name: 'x'}]});
  api.argates = Object.assign(api.argates, {state: () => ok({card: true, link: 'https://example.invalid/', guide: 'https://example.invalid/g', paste: 'x', mcp: 'm'}),
    app: () => Promise.resolve(now[0]), app_install: does('install', {state: 'fetching'}), app_stop: does('stop', {done_mb: 90}),
    app_open: does('open', Object.assign({state: 'running', open: true}, ours)), app_remove: does('remove', {})});
"""
LOOK = APP + """
  async function look(){
    const out = [];
    for (const name of ['home', 'argates']) {
      const box = document.querySelector('[data-screen="' + name + '"].screen'), part = n => box.querySelector('[data-agapp="' + n + '"]');
      const seen = what => { const o = {what: what};
        for (const n of ['go', 'stop', 'newer', 'remove', 'line']) { const e = part(n); if (e && shown(e)) o[n] = e.innerText.trim(); }
        const b = part('bar'); if (b && shown(b)) o.bar = b.firstElementChild.style.width; out.push([name, o]); };
      now[0] = say({}); ggl.emit('argates', now[0]); ggl.go(name); await wait(400);
      seen('none'); part('go').click(); await wait(200); seen('pressed');
      ggl.emit('argates', say({state: 'fetching', done_mb: 57, percent: 25})); seen('fetching');
      part('stop').click(); await wait(200); seen('stopped');
      ggl.emit('argates', say({state: 'checking', done_mb: 228, percent: 100})); seen('checking');
      ggl.emit('argates', say({state: 'unpacking', done_mb: 228, percent: 40})); seen('unpacking');
      ggl.emit('argates', say({state: 'failed', code: 'network', text: 'A sentence.', done_mb: 90})); seen('failed');
      ggl.emit('argates', say(Object.assign({state: 'ready'}, ours))); seen('ready');
      part('go').click(); await wait(200); seen('open');
      ggl.emit('argates', say({state: 'ready', installed: '0.1.0', newer: true})); seen('newer');
      ggl.emit('argates', say({state: 'failed', code: 'held', text: 'A sentence.', left: true})); seen('held');
      ggl.emit('argates', say({offered: false})); seen('not for this PC');
    }
    const pre = document.createElement('pre'); pre.id = 'page-out'; pre.textContent = JSON.stringify({out: out, calls: calls});
    document.body.appendChild(pre);
  }
  window.addEventListener('load', () => setTimeout(look, 1500));"""


def chrome(tmp_path, run, tongue, args, first=None):
    """The real window page with `run` as the fake api's end, in Chrome with `args`; its stdout."""
    ui = tmp_path / 'ui'
    shutil.copytree(UI, ui)
    fake = FAKE.read_text(encoding='utf-8')
    assert fake.count(ITS_RUN) == 1
    (ui / 'fake.js').write_text(fake.replace(ITS_RUN, run), encoding='utf-8')
    shell = (ui / 'shell.html').read_text(encoding='utf-8')
    (ui / 'shell.html').write_text(shell.replace(
        '<script>\n(function(){', '<script>window.MONS = []; window.PICK = ""; window.TONGUE = %s; window.FIRST = %s;</script>'
        '<script src="fake.js"></script>\n<script>\n(function(){' % (json.dumps(tongue), json.dumps(first)), 1), encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        return subprocess.run([BROWSER, '--headless=new', '--disable-gpu', '--user-data-dir=' + str(tmp_path / 'profile'),
                               *args, 'http://127.0.0.1:%d/shell.html' % srv.server_address[1]],
                              capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace').stdout
    finally:
        srv.shutdown()


@pytest.mark.skipif(not os.path.exists(BROWSER), reason=SKIP)
def test_both_places_install_open_and_show_what_happens(tmp_path):
    page = chrome(tmp_path, LOOK, 'en', ['--virtual-time-budget=20000', '--dump-dom'])
    m = re.search(r'<pre id="page-out">(.*?)</pre>', page, re.S)
    assert m, 'no harness output: ' + page[-400:]
    got = json.loads(html.unescape(m.group(1)))
    install, first = 'Install and open (228 MB)', [['install', 'en'], ['stop'], ['open', 'en']]
    want = {
        'none': {'go': install},
        'pressed': {'stop': 'Stop', 'line': 'Fetching the program: 0 of 228 MB', 'bar': '0%'},
        'fetching': {'stop': 'Stop', 'line': 'Fetching the program: 57 of 228 MB', 'bar': '25%'},
        'stopped': {'go': 'Go on with the download (90 of 228 MB)'},
        'checking': {'stop': 'Stop', 'line': 'Checking the file', 'bar': '100%'},
        'unpacking': {'stop': 'Stop', 'line': 'Putting it on your PC: 40 %', 'bar': '40%'},
        'failed': {'go': 'Go on with the download (90 of 228 MB)', 'line': 'A sentence.'},
        'ready': {'go': 'Open', 'line': 'It is on your PC: version 0.2.0-alpha'},
        'open': {'go': 'Show its window', 'line': 'Shramko FPV AR is open. It stays open when you close this window.'},
        'newer': {'go': 'Open', 'line': 'It is on your PC: version 0.1.0'},
        'held': {'go': install, 'line': 'A sentence.'},
        'not for this PC': {},
    }
    for name in ('home', 'argates'):
        seen = {o.pop('what'): o for n, o in got['out'] if n == name}
        here = {k: dict(v) for k, v in want.items()}
        if name == 'argates':                       # the screen also has the newer version and the way to remove it
            here['ready']['remove'] = here['newer']['remove'] = here['held']['remove'] = 'Remove the program'
            here['newer']['newer'] = 'Get version 0.2.0-alpha (228 MB)'
        assert seen == here, name
    assert got['calls'] == first * 2
