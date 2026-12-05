"""u161-quality B1, the page side: the real gui/ui/shell.html (with the real Quality and Home screens) in headless Edge
over a fake window.pywebview.api (u161_quality_fake_api.js next to this file). No goggles, no adb, no USB, no launcher.
home.quality_plan's answer is made by the real gui/home.py from the desktop fixture (one RTX 4080, 5120x1440).

Item 4: a click saves the chip (home.set_settings), the saved chip comes back at the start and reaches Start; a click
made before the saved answer arrives wins. Item 1: one line per chip, the Auto line with its reason, the difference
and what it leads to on a click; the bridge's encoder-test order. Item 2: the running session's settings and last
change. Item 5: the screen line.
"""
import http.server
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from unittest import mock

import pytest

from gui import home

LANE = Path(__file__).resolve().parents[1]
UI = LANE / 'gui' / 'ui'
FAKE = Path(__file__).resolve().parent / 'u161_quality_fake_api.js'
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'


@pytest.fixture(scope='module')
def shell():
    if not os.path.exists(EDGE):
        pytest.skip('Edge not on this PC')
    from test_autotune_choice import _analysis
    tmp = Path(tempfile.mkdtemp(prefix='ggl-quality-'))
    with mock.patch.dict(os.environ, {'APPDATA': str(tmp / 'appdata')}):   # the autotune's settings.json: none
        plan = dict(home.receiver_plan((), analysis=_analysis('desktop')), path='receiver', problem='',
                    bridge=home.bridge_plan())
    ui = tmp / 'ui'
    shutil.copytree(UI, ui)
    shutil.copy(FAKE, ui / 'fake.js')
    (ui / 'plan.js').write_text('window.__PLAN = %s;' % json.dumps(plan), encoding='utf-8')
    src = (ui / 'shell.html').read_text(encoding='utf-8')
    assert '<script>\n(function(){' in src
    (ui / 'shell.html').write_text(src.replace('<script>\n(function(){', '<script src="plan.js"></script>\n<script '
                                               'src="fake.js"></script>\n<script>\n(function(){', 1), encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield tmp, srv.server_address[1], plan
    srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)


def run(server, scen):
    tmp, port, _ = server
    url = 'http://127.0.0.1:%d/shell.html?scen=%s' % (port, scen)
    r = subprocess.run([EDGE, '--headless=new', '--disable-gpu', '--user-data-dir=' + str(tmp / ('edge-' + scen)),
                        '--virtual-time-budget=10000', '--dump-dom', url],
                       capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    m = re.search(r'<pre id="adv-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-500:] + r.stderr[-500:]
    return json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>'))


# -- item 4 ---------------------------------------------------------------------------------------------------------

def test_item4_the_saved_chip_comes_back_at_the_start_and_reaches_start(shell):
    out = run(shell, 'restore')
    assert (out['chip'], out['prefs']) == ('quality', 'quality'), out
    starts = [c[1] for c in out['calls'] if c[0] == 'start']
    assert starts and starts[0]['preset'] == 'quality', out['calls']
    assert not [c for c in out['calls'] if c[0] == 'set_settings'], out['calls']   # restoring saves nothing


def test_item4_a_click_saves_the_chip(shell):
    out = run(shell, 'click')
    assert (out['chip'], out['prefs']) == ('quality', 'quality'), out
    assert ['set_settings', {'preset': 'quality'}] in out['calls'], out['calls']


def test_item4_a_click_before_the_saved_answer_wins(shell):
    out = run(shell, 'early')                       # saved 'fps' answers 1.5 s late; the person clicked Lowest latency
    assert (out['chip'], out['prefs']) == ('latency', 'latency'), out
    assert ['set_settings', {'preset': 'latency'}] in out['calls'], out['calls']


# -- items 1 and 5 ----------------------------------------------------------------------------------------------------

def test_item1_every_chip_line_and_the_difference_on_a_click(shell):
    out = run(shell, 'click')
    assert out['rows'] == [
        'Auto = Lowest latency on this PC (one graphics card draws the screen and runs games): 100 fps, 30 Mbit/s, '
        'picture buffer: 1, encoder NVENC p1 ull.',
        'Sharpest: 100 fps, 50 Mbit/s, picture buffer: 2, encoder NVENC p4 ull',     # review 29 M1: the sender's words
        'Smooth: 100 fps, 30 Mbit/s, picture buffer: 2, encoder NVENC p1 ull',
        'Lowest latency: 100 fps, 30 Mbit/s, picture buffer: 1, encoder NVENC p1 ull'], out['rows']
    assert out['on_row'].startswith('Sharpest:'), out
    assert out['heading'] == 'What each choice sets on this PC (DJI Goggles 3)', out     # m3: the device is named
    assert out['diff'] == ('Auto → Sharpest: 30 → 50 Mbit/s, picture buffer 1 → 2, encoder NVENC p1 ull → NVENC p4 ull.'), out
    assert out['led'] == ['Sharper on motion; more data over USB and more work for the encoder.',
                          'Bigger pictures are allowed: steadier quality on motion. What this does to the delay was '
                          'not measured.'], out['led']
    assert out['rule'] == ('While streaming, if this PC cannot keep the frame rate or the graphics card reaches 87 °C, '
                           'the program steps down to 50 fps by itself.'), out
    assert out['screen'] == ('Your screen is 5120x1440; the goggles show 1920x1080; the PC shrinks every picture and '
                             'adds black bars (the screen is not 16:9).'), out
    assert ['quality_plan', ''] in out['calls'], out['calls']
    assert not any(re.search(r'\d\s*ms\b', s) and 'delay' in s.lower() for s in out['rows'] + out['led'])  # no delay number


def test_item1_on_the_bridge_the_bridges_own_numbers(shell):
    out = run(shell, 'bridge')
    assert out['rows'] == ["Auto = the bridge's own numbers: 100 fps, 32 Mbit/s.", 'Sharpest: 60 fps, 24 Mbit/s',
                           'Smooth: 100 fps, 24 Mbit/s', 'Lowest latency: 100 fps, 32 Mbit/s'], out['rows']
    assert out['on_row'] == 'Sharpest: 60 fps, 24 Mbit/s', out
    assert out['rule'] == ('If this PC\'s encoder cannot start with these numbers, the bridge tries 60 fps, 16 Mbit/s '
                           'before it sends anything to the goggles.'), out
    assert out['heading'] == 'What each choice sets on this PC (DJI Goggles 2 / Integra)', out


# review 29 M2: on the bridge Sharpest has fewer pictures with more data each (400,000 vs 320,000 bits): never "less sharp"
def test_r1_M2_bridge_sharpest_is_not_described_as_less_sharp(shell):
    out = run(shell, 'bridgeclick')                 # saved Lowest latency on an Integra, click Sharpest
    assert out['on_row'] == 'Sharpest: 60 fps, 24 Mbit/s', out
    assert out['diff'] and '100 → 60 fps' in out['diff'] and '32 → 24 Mbit/s' in out['diff'], out
    assert not any('less sharp' in s for s in out['led']), out['led']
    assert out['led'] == ['A new picture every 16.7 ms instead of 10 ms.',
                          'More data for each picture: sharper pictures.', 'Less data over USB each second.'], out['led']


# review 29 m2: a refused save puts back the chip the file holds and says why
def test_r1_m2_a_refused_save_shows_why_and_keeps_the_saved_chip(shell):
    out = run(shell, 'savefail')                    # saved Smooth; click Sharpest; the file cannot be written
    assert ['set_settings', {'preset': 'quality'}] in out['calls'], out['calls']
    assert out['save_err'] == 'The quality choice could not be saved: the file is locked', out
    assert (out['chip'], out['prefs']) == ('fps', 'fps'), out
    assert out['on_row'].startswith('Smooth:'), out


# review 29 m3: goggles plugged in while the screen is open: the rows switch to that device's numbers
def test_r1_m3_rows_follow_the_device_plugged_in_while_the_screen_is_open(shell):
    out = run(shell, 'replug')
    assert out['rows'] == ["Auto = the bridge's own numbers: 100 fps, 32 Mbit/s.", 'Sharpest: 60 fps, 24 Mbit/s',
                           'Smooth: 100 fps, 24 Mbit/s', 'Lowest latency: 100 fps, 32 Mbit/s'], out['rows']
    assert out['heading'] == 'What each choice sets on this PC (DJI Goggles 2 / Integra)', out
    assert len([c for c in out['calls'] if c[0] == 'quality_plan']) >= 2, out['calls']


# -- item 2 -----------------------------------------------------------------------------------------------------------

def test_item2_the_running_settings_and_the_last_change(shell):
    out = run(shell, 'stream')
    change = ('Last change: 100 fps, 30 Mbit/s → 50 fps, 30 Mbit/s: the program stepped down (the PC could not keep '
              'the frame rate, or the graphics card got too hot).')
    chain = "ddagrab on the screen's graphics card, no copy"          # review 29 m4: the chain is shown too
    assert out['now'] == 'Now: 50 fps, 30 Mbit/s, picture buffer: 1, encoder NVENC p1 ull, capture %s. %s' % (
        chain, change), out
    assert out['sets'] == ['Quality choice', 'Lowest latency', 'Frames per second', '50', 'Bitrate', '30 Mbit/s',
                           'Picture buffer', '1', 'Encoder', 'NVENC p1 ull', 'Capture', chain], out
    assert out['sets_change'] == change, out
