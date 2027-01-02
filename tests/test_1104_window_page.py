"""1.10.4: the real shell.html in headless Chrome shows what the window's Python says: an N3 session's steps up to "The
picture is running" (B-130), and the versions of the goggles parts on the About screen. The fake api is that of
tests/test_gui_1101_n3_card.py with another run at its end. No goggles, no adb, no USB."""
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

from gui import goggles_versions, stream

UI = Path(__file__).resolve().parents[1] / 'gui' / 'ui'
FAKE = Path(__file__).resolve().parent / 'u1101_n3_fake_api.js'
ITS_RUN = "window.addEventListener('load', () => setTimeout(run, 1500));"
OUR_RUN = """
  api.home.about = () => ok({version: '1.10.4', text: 'x', contributors: [], links: {}, parts: window.PARTS});
  async function look(){
    const out = {home: []}, text = n => document.querySelector('[data-screen="' + n + '"].screen').innerText;
    ggl.go('home'); await wait(300);
    for (const e of window.EVENTS) { ggl.emit(e[0], e[1]); await wait(150); out.home.push(text('home')); }
    out.line = $('home-pic-line').textContent;                    // under Details
    ggl.go('about'); await wait(600);
    out.about = text('about'); out.parts = shown($('ab-parts'));
    const pre = document.createElement('pre'); pre.id = 'page-out'; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  window.addEventListener('load', () => setTimeout(look, 1500));"""


def _events():
    """What the window's Python pushes for the lines of a real N3 start."""
    seen = []
    ev = stream.Events(stream.Session(core=None, emit=lambda n, p: seen.append([n, p])), 'n3_stream')
    for line in ('turning developer access on over USB...', 'launching the receiver (zero /vendor writes): x',
                 'PC screen -> 127.0.0.1:5572  1920x1080@60fps  12M  dxgi-nvenc (OpenN3Display v0.6.3 path)',
                 'the first picture is on its way to the goggles'):
        ev.line('[n3] ' + line)
    return seen


def test_home_follows_an_n3_start_and_about_shows_the_versions(tmp_path):
    if not os.path.exists(BROWSER):
        pytest.skip(SKIP)
    ui = tmp_path / 'ui'
    shutil.copytree(UI, ui)
    fake = FAKE.read_text(encoding='utf-8')
    assert fake.count(ITS_RUN) == 1
    (ui / 'fake.js').write_text(fake.replace(ITS_RUN, OUR_RUN), encoding='utf-8')
    shell = (ui / 'shell.html').read_text(encoding='utf-8')
    parts, events = goggles_versions.lines(), _events()
    (ui / 'shell.html').write_text(shell.replace(
        '<script>\n(function(){', '<script>window.MONS = []; window.PICK = ""; window.PARTS = %s; window.EVENTS = %s;</script>'
        '<script src="fake.js"></script>\n<script>\n(function(){' % (json.dumps(parts), json.dumps(events)), 1), encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        r = subprocess.run([BROWSER, '--headless=new', '--disable-gpu', '--user-data-dir=' + str(tmp_path / 'profile'),
                            '--virtual-time-budget=9000', '--dump-dom',
                            'http://127.0.0.1:%d/shell.html' % srv.server_address[1]],
                           capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    finally:
        srv.shutdown()
    m = re.search(r'<pre id="page-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-400:] + r.stderr[-400:]
    out = json.loads(html.unescape(m.group(1)))
    assert 'Turning on developer access in the goggles' in out['home'][0] and '2' in out['home'][0]
    assert 'Starting the receiver in the goggles' in out['home'][1]
    last = out['home'][-1]
    assert 'The picture is running: this PC sends its screen to the goggles.' in last, last
    assert events[-1][0] == 'picture' and out['line'] == 'dxgi-nvenc · 60 fps'
    assert 'Looking for the goggles' not in last and 'Virtual Flight' not in last and 'null' not in last, last
    assert out['parts'] and len(parts) == 4 and all(p in out['about'] for p in parts), out['about']
