"""1.8.0 (T17-13, owner 17.12): Support the project in the program window.

The button sits in the top bar and on the Community screen and opens the fixed Open Collective address in the browser
(community.support); the line next to it shows what the money goes to and the fund's balance from one GET of the
project site's /api/fund/status per run (community.fund), validated to cents and a currency code; no answer or a bad
answer hides the line. No goggles; the window part runs the real shell.html in headless Edge with a fake API."""
import http.server
import json
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from gui import community
from gui import jsapi as js
from test_gui_ui_rules import SHELL, UI, parse, scripts
from test_start_notice import BANNED

ROOT = Path(__file__).resolve().parent.parent
COMMUNITY_HTML = UI / 'screens' / 'community.html'
OC = 'https://opencollective.com/shramko-goggles-link'
STATUS = 'https://drony-bydgoszcz.flyreelstudio.eu/api/fund/status'
KEYS = ('shell.support', 'shell.support_title', 'shell.fund_line', 'community.support_title',
        'community.support_what', 'community.support_how', 'community.fund_balance')
LANGS = sorted((UI / 'i18n').glob('*.json'))
from page_browser import BROWSER as EDGE, SKIP as NO_BROWSER  # noqa: E402 - Chrome; Edge only when GGL_TEST_BROWSER=edge
FAKE = Path(__file__).resolve().parent / 'u180_fund_fake_api.js'
# the answer of the site (api/server.py fund_status, shape of 17.12.2026): rows without names, never read here
LIVE = {'ok': True, 'state': 'live', 'slug': 'shramko-goggles-link', 'url': OC, 'name': 'Shramko Goggles Link',
        'currency': 'EUR', 'host': {'slug': 'europe', 'name': 'Open Source Europe'}, 'hostFeePercent': 10,
        'balance': 123456, 'received': 150000, 'spent': 26544, 'contributions': 7,
        'incoming': [{'date': '2026-12-16', 'amount': 2000, 'currency': 'EUR', 'kind': 'once'}],
        'expenses': [{'date': '2026-12-17', 'title': 'x', 'amount': 100, 'currency': 'EUR', 'status': 'paid',
                      'tags': ['n3'], 'url': OC + '/expenses/1'}]}


def _by_id(root, ident):
    return next(n for n in root.iter() if n.attrs.get('id') == ident)


def _table(path):
    return json.loads(path.read_text(encoding='utf-8'))


def _api(tmp_path, fund_get=None, opener=None, **kw):
    kw.setdefault('fund_on', lambda: True)       # the About statistics switch on, no --no-update-check (F4 below)
    return community.CommunityApi(None, None, get=lambda *a: b'', cache_dir=tmp_path, opener=opener,
                                  pilots_get=lambda *a: b'', fund_get=fund_get, **kw)


# ---- lead 39 (F4): no read while the statistics switch is off or with --no-update-check ------------------------------

def _settings(base, window):
    base.mkdir(parents=True, exist_ok=True)
    (base / 'settings.json').write_text(json.dumps({'schema': 1, 'window': window}), encoding='utf-8')
    return base


def test_the_fund_is_read_only_with_the_statistics_switch_on_and_without_no_update_check(tmp_path, monkeypatch):
    monkeypatch.delenv('SHRAMKO_NO_UPDATE_CHECK', raising=False)
    on, off, none = (_settings(tmp_path / n, w) for n, w in (('on', {'stats': True}), ('off', {'stats': False}),
                                                               ('none', {'language': 'en'})))
    assert community.fund_allowed([], on) is True
    assert community.fund_allowed([], off) is False and community.fund_allowed([], none) is False   # off by default
    assert community.fund_allowed(['--gui', '--no-update-check'], on) is False
    monkeypatch.setenv('SHRAMKO_NO_UPDATE_CHECK', '1')
    assert community.fund_allowed([], on) is False


def test_the_api_asks_the_switch_and_the_window_options_before_the_one_read(tmp_path, monkeypatch):
    monkeypatch.delenv('SHRAMKO_NO_UPDATE_CHECK', raising=False)
    switch, seen = {'on': False}, []
    monkeypatch.setattr(community, 'fund_allowed', lambda argv=(), base=None: switch['on'] and
                        '--no-update-check' not in argv, raising=False)
    api = community.CommunityApi(None, None, get=lambda *a: b'', cache_dir=tmp_path, pilots_get=lambda *a: b'',
                                 fund_get=lambda *a: seen.append(a) or json.dumps(LIVE).encode())
    nothing = {'ok': True, 'balance': None, 'pending': False}
    assert api.fund() == nothing and seen == []                     # switch off: no GET
    switch['on'] = True
    api._use_argv(['--no-update-check'])
    assert api.fund() == nothing and seen == []                     # the window started with --no-update-check
    api._use_argv([])
    assert api.fund()['balance'] == {'amount': 123456, 'currency': 'EUR'} and len(seen) == 1
    switch['on'] = False
    assert api.fund()['balance'] == {'amount': 123456, 'currency': 'EUR'} and len(seen) == 1   # once per run


def test_the_window_passes_its_options_to_the_community_api(monkeypatch):
    from gui import host
    program = host.build(['--no-update-check'], core=object())
    api = program.desktop.community
    if isinstance(api, community.CommunityApi):
        assert api._argv == ('--no-update-check',)
    else:
        pytest.skip('the Community API did not build here: %r' % type(api))


# ---- the address: fixed in the code, the page passes none ----------------------------------------------------------

def test_the_address_is_fixed_in_the_code_and_in_funding_and_readme():
    assert community.FUND_URL == OC
    assert community.FUND_STATUS_URL == STATUS                     # no query, no identifier
    funding = (ROOT / '.github' / 'FUNDING.yml').read_text(encoding='utf-8')
    assert re.search(r'(?m)^open_collective: shramko-goggles-link\s*$', funding)
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    section = readme.split('## Support financially', 1)[1].split('\n## ', 1)[0]
    assert OC in section and 'Windows' in section and 'N3' in section and 'Goggles 2' in section
    assert '**Support the project:**' in readme                    # the older paragraph stays
    # the window's files carry no address of the fund: the page asks Python by the button's name only
    for p in UI.rglob('*'):
        if p.is_file() and p.suffix in ('.html', '.js', '.json'):
            assert 'opencollective.com' not in p.read_text(encoding='utf-8'), p.name


def test_support_opens_the_fixed_address_from_both_buttons_and_nothing_else(tmp_path):
    opened = []
    evil = dict(LIVE, url='https://evil.example/pay')
    api = _api(tmp_path, fund_get=lambda *a: json.dumps(evil).encode(), opener=lambda u: opened.append(u) or True)
    api.fund()                                                     # an answer never changes the address
    assert js.FUND_WHERE == ('header', 'community')
    assert api.support('header') == {'ok': True, 'url': OC}
    assert api.support('community') == {'ok': True, 'url': OC}
    for bad in ('footer', OC, 'https://evil.example/pay', None, 1, ''):
        r = api.support(bad)
        assert r['ok'] is False and r['error']['code'] == 'unknown', bad
    assert opened == [OC, OC]


def test_support_without_a_browser_says_so(tmp_path):
    r = _api(tmp_path, opener=lambda u: False).support('header')
    assert r['ok'] is False and r['error']['code'] == 'no_browser' and OC in r['error']['text']


# ---- the fund line: one GET, validated, else hidden ----------------------------------------------------------------

def test_a_live_answer_gives_only_cents_and_the_currency(tmp_path):
    r = _api(tmp_path, fund_get=lambda *a: json.dumps(LIVE).encode()).fund()
    assert r == {'ok': True, 'balance': {'amount': 123456, 'currency': 'EUR'}, 'pending': False}


@pytest.mark.parametrize('exc', [OSError('down'), TimeoutError('slow'), ValueError('another host')])
def test_no_answer_hides_the_line(tmp_path, exc):
    def get(*a):
        raise exc
    assert _api(tmp_path, fund_get=get).fund() == {'ok': True, 'balance': None, 'pending': False}


BAD = [b'', b'not json', b'\xff\xfe', b'[]', b'null', json.dumps(dict(LIVE, ok=False)).encode(),
       json.dumps({k: v for k, v in LIVE.items() if k != 'ok'}).encode(),
       json.dumps(dict(LIVE, state='pending')).encode(), json.dumps(dict(LIVE, state='unavailable')).encode(),
       json.dumps(dict(LIVE, balance=-1)).encode(), json.dumps(dict(LIVE, balance=12.5)).encode(),
       json.dumps(dict(LIVE, balance=True)).encode(), json.dumps(dict(LIVE, balance='123')).encode(),
       json.dumps(dict(LIVE, balance=None)).encode(), json.dumps(dict(LIVE, balance=10 ** 9 + 1)).encode(),
       json.dumps(dict(LIVE, currency='eur')).encode(), json.dumps(dict(LIVE, currency='EURO')).encode(),
       json.dumps(dict(LIVE, currency='<b>')).encode(), json.dumps(dict(LIVE, currency=None)).encode(),
       json.dumps(dict(LIVE, currency='EUR\n')).encode(),
       json.dumps(dict(LIVE, expenses=[{'title': 'x' * 70000}])).encode()]       # larger than the cap


@pytest.mark.parametrize('body', BAD, ids=range(len(BAD)))
def test_a_bad_answer_hides_the_line(tmp_path, body):
    assert _api(tmp_path, fund_get=lambda *a: body).fund()['balance'] is None


def test_one_get_per_run_to_the_fixed_address_and_nothing_at_construction(tmp_path):
    seen = []
    api = _api(tmp_path, fund_get=lambda *a: seen.append(a) or b'down')
    assert seen == []                                              # building the API reads nothing
    for _ in range(3):
        api.fund()                                                 # the window's start, the late ask, the screen
    assert seen == [(STATUS, community.TIMEOUT_S, community.FUND_MAX_BYTES)]   # a failed read is not repeated


def test_a_faked_feed_never_reaches_the_real_network(tmp_path):
    api = community.CommunityApi(None, None, get=lambda *a: b'', cache_dir=tmp_path)
    assert api._fund_get is None
    assert api.fund() == {'ok': True, 'balance': None, 'pending': False}
    assert community.CommunityApi(None, None, cache_dir=tmp_path)._fund_get is community.http_get_pilots


def test_a_hanging_read_never_holds_the_call(tmp_path):
    gate = threading.Event()

    def get(*a):
        gate.wait(10)
        return json.dumps(LIVE).encode()
    api = _api(tmp_path, fund_get=get, fund_wait_s=0.2)
    t0 = time.monotonic()
    first = api.fund()
    assert time.monotonic() - t0 < 2 and first == {'ok': True, 'balance': None, 'pending': True}
    gate.set()
    api._fund_worker.join(5)
    assert api.fund() == {'ok': True, 'balance': {'amount': 123456, 'currency': 'EUR'}, 'pending': False}


def test_the_real_getter_sends_no_identifier(monkeypatch):
    sent = []

    class Answer:
        def __init__(self, body):
            self.body = body

        def geturl(self):
            return STATUS

        def read(self, n=-1):
            b, self.body = self.body, b''
            return b

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Opener:
        def open(self, req, timeout=None):
            sent.append((req.full_url, req.get_method(), dict(req.header_items()), req.data, timeout))
            return Answer(json.dumps(LIVE).encode())

    monkeypatch.setattr(community.urllib.request, 'build_opener', lambda *h: Opener())
    assert community.parse_fund(community.http_get_pilots(STATUS, 3.0, community.FUND_MAX_BYTES)) == \
        {'amount': 123456, 'currency': 'EUR'}
    (url, method, headers, data, timeout), = sent
    assert url == STATUS and method == 'GET' and data is None and timeout == 3.0
    assert headers == {'User-agent': 'ShramkoGogglesLink', 'Accept': 'application/json'}   # no version, no id, no cookie
    with pytest.raises(ValueError):
        community.http_get_pilots('https://evil.example/api/fund/status', 3.0, 1024)


# ---- the window: static ----------------------------------------------------------------------------------------------

def test_the_button_is_in_the_top_bar_and_on_the_community_screen():
    root = parse(SHELL)
    bar = _by_id(root, 'topbar')
    b = _by_id(root, 'bar-support')
    assert b.tag == 'button' and any(a is bar for a in b.chain())
    assert b.attrs.get('data-support') == 'header' and 'data-when' not in b.attrs
    assert 'run' not in b.attrs.get('class', '').split()          # calm: never the primary button
    assert b.text().strip() == 'Support the project'
    fl = _by_id(root, 'bar-fund')
    assert 'hidden' in fl.attrs and fl.attrs.get('data-fund-line') == 'header' and not fl.text().strip()
    page = parse(COMMUNITY_HTML)
    c = _by_id(page, 'c-support-btn')
    assert c.tag == 'button' and c.attrs.get('data-support') == 'community' and c.text().strip() == 'Support the project'
    cl = _by_id(page, 'c-fund')
    assert 'hidden' in cl.attrs and cl.attrs.get('data-fund-line') == 'community' and not cl.text().strip()
    assert 'heart' in re.findall(r'<symbol id="([a-z0-9-]+)"', (UI / 'icons.svg').read_text(encoding='utf-8'))


def test_the_fund_code_draws_text_only_and_asks_nothing_of_the_person():
    src = scripts(SHELL)
    part = src.split('// ---- 1.8.0 (T17-13', 1)[1].split('// ---- discord', 1)[0]
    assert 'api.community.fund()' in part and 'api.community.support(btn.dataset.support)' in part
    assert 'textContent' in part
    # lead 39 (F4): never at the window's start, only on Community or a Support button, once
    assert 'function askFund(){ if (fundAsked) return; fundAsked = true; readFund(true); }' in part
    assert "ggl.on('screen', id => { if (id === 'community') askFund(); });" in part
    assert part.split('function openSupport(btn){', 1)[1].lstrip().startswith('askFund();')
    assert re.findall(r'readFund\((?:true|false)\)', part) == ['readFund(false)', 'readFund(true)'], part
    for banned in ('innerHTML', 'insertAdjacentHTML', 'setInterval', 'alert(', 'confirm(', 'prompt(', 'Notification',
                   'window.open', 'location', 'fetch(', 'XMLHttpRequest', 'localStorage'):
        assert banned not in part, banned
    assert part.count('setTimeout(') == 1                          # the one late ask while the read still runs


# ---- texts ----------------------------------------------------------------------------------------------------------

PROMISE = re.compile(r'(?i)\b(?:early access|unlock|exclusive|priority|premium|perks?|rewards?|in exchange|faster|'
                     r'sooner|soon|you get|bonus|tiers?|donate \d)\b')


@pytest.mark.parametrize('path', LANGS, ids=lambda p: p.stem)
def test_every_language_has_the_texts_without_a_sum_a_name_or_a_promise(path):
    t, en = _table(path), _table(UI / 'i18n' / 'en.json')
    for k in KEYS:
        assert isinstance(t.get(k), str) and t[k].strip(), (path.stem, k)
        assert set(re.findall(r'\{(\w+)\}', t[k])) == set(re.findall(r'\{(\w+)\}', en[k])), (path.stem, k)
        plain = t[k].replace('{amount}', '').replace('Goggles N3', '').replace('Goggles 2', '')
        assert not re.search(r'\d|[€$£¥₴₽]|\b(?:EUR|USD|PLN)\b', plain), (path.stem, k, t[k])   # no sum
        assert '@' not in t[k] and 'http' not in t[k], (path.stem, k)                          # no name, no link
    assert '{amount}' in t['shell.fund_line'] and '{amount}' in t['community.fund_balance']
    for k in ('shell.fund_line', 'community.support_what'):
        assert 'Windows' in t[k] and 'N3' in t[k] and 'Goggles 2' in t[k], (path.stem, k)


def test_the_english_promises_nothing_for_a_contribution():
    en = _table(UI / 'i18n' / 'en.json')
    text = ' '.join(en[k] for k in KEYS)
    assert not PROMISE.search(text), PROMISE.search(text)
    assert not [b for b in BANNED if b in text.lower()]
    assert 'Everyone gets the same program, with or without a contribution.' in en['community.support_how']


# ---- the window: headless Edge -------------------------------------------------------------------------------------

def edge(tmp_path, fund, shot=None, png=None, size=(1280, 860)):
    """The real shell.html in headless Edge with the fake API; community.fund() answers `fund`. The harness JSON,
    or a PNG when `png` is given (shot 'home' | 'community')."""
    ui = tmp_path / 'ui'
    shutil.copytree(UI, ui)
    shutil.copy(FAKE, ui / 'fake.js')
    shell = (ui / 'shell.html').read_text(encoding='utf-8')
    assert '<script>\n(function(){' in shell
    preamble = 'window.FUND = %s; window.SHOT = %s;' % (json.dumps(fund), json.dumps(shot))
    (ui / 'shell.html').write_text(shell.replace('<script>\n(function(){', '<script>' + preamble + '</script>'
                                                 '<script src="fake.js"></script>\n<script>\n(function(){', 1),
                                   encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:%d/shell.html' % srv.server_address[1]
    args = [EDGE, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--user-data-dir=' + str(tmp_path / 'edge'),
            '--window-size=%d,%d' % size, '--virtual-time-budget=9000']
    try:
        args += ['--screenshot=' + str(png), url] if png else ['--dump-dom', url]
        r = subprocess.run(args, capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    finally:
        srv.shutdown()
    if png:
        return r
    m = re.search(r'<pre id="f180-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-400:] + r.stderr[-400:]
    return json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>'))


# What the window asked of Python at its start before 1.8.0 (measured on train-180 b29d1f9 with this harness);
# lead 39 (F4): 1.8.0 adds none; community.fund is asked on the Community screen (or a Support button), like the feed.
START_BEFORE = {'home.get_settings', 'home.status', 'update.state', 'goggles.devices'}
# 1.10.3, lane window-log: one more, on purpose. A run of the analog package that another window left may still need the
# goggles on, so the window asks at once. It reads this program's memory and the run's log on this PC: no adb, no USB.
START_1103 = {'analog.snapshot'}


def _need_edge():
    if not Path(EDGE).exists():
        pytest.skip(NO_BROWSER)


def test_in_the_window_a_valid_answer_shows_the_line_and_both_buttons_open_support(tmp_path):
    _need_edge()
    out = edge(tmp_path, {'ok': True, 'balance': {'amount': 123456, 'currency': 'EUR'}, 'pending': False})
    en = _table(UI / 'i18n' / 'en.json')
    assert out['headerButton'] and out['communityButton'], out
    assert out['headerLineAtStart']['hidden'] and out['headerLineAtStart']['text'] == '', out   # F4: not yet asked
    assert out['headerLine'] == {'hidden': False, 'text': en['shell.fund_line'].replace('{amount}', '€1,234.56'),
                                 'elements': 0}, out
    assert out['communityLine'] == {'hidden': False, 'text': en['community.fund_balance'].replace('{amount}', '€1,234.56'),
                                    'elements': 0}, out
    assert out['support'] == ['header', 'community'] and out['barMsg'] == '' and out['windowStayed'], out
    start = [c for c in out['start'] if not c.endswith('?')]
    assert set(start) == START_BEFORE | START_1103, start           # lead 39 (F4): the start asks nothing else
    assert start.count('analog.snapshot') == 1, start
    assert not [c for c in start if c.startswith('community.')], start
    assert out['after'].count('community.fund') == 1, out['after']   # Community asks once; Support asks no more


@pytest.mark.parametrize('fund', [
    'reject',
    {'ok': True, 'balance': None, 'pending': False},
    {'ok': False, 'error': {'code': 'x', 'text': 'x'}},
    {'ok': True, 'balance': {'amount': '<img src=x onerror=alert(1)>', 'currency': 'EUR'}, 'pending': False},
    {'ok': True, 'balance': {'amount': 5, 'currency': '<b>EUR</b>'}, 'pending': False},
    {'ok': True, 'balance': {'amount': -1, 'currency': 'EUR'}, 'pending': False},
    {'ok': True, 'balance': {'amount': 1.5, 'currency': 'EUR'}, 'pending': False},
    {'ok': True, 'balance': 'EUR 100', 'pending': False},
], ids=['reject', 'none', 'fail', 'html-amount', 'html-currency', 'negative', 'fraction', 'string'])
def test_in_the_window_no_or_a_bad_answer_hides_the_line_and_the_window_works(tmp_path, fund):
    _need_edge()
    out = edge(tmp_path, fund)
    assert out['headerLine']['hidden'] and out['headerLine']['text'] == '', out
    assert out['communityLine']['hidden'] and out['communityLine']['text'] == '', out
    assert out['headerButton'] and out['communityButton'], out
    assert out['support'] == ['header', 'community'] and out['windowStayed'], out
