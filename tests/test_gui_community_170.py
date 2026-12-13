"""Train 1.7.0 lane l4 (contract review-38/t170/contrib-contract.md sections 4-5): the pilots block of the Community
screen and the code ladder (tiers) of CONTRIBUTORS.md, the feed and the screen.
No network (every GET is a fake or refused before any socket), no browser, no window, no goggles."""
import json
import re
import sys
import threading
import time
from pathlib import Path

import pytest

from test_gui_ui_rules import SCREENS, parse, scripts

import gui.community as cm

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools' / 'community'))
import build_feed as bf  # noqa: E402

PAGE = SCREENS / 'community.html'
EN = json.loads((ROOT / 'gui' / 'ui' / 'i18n' / 'en.json').read_text(encoding='utf-8'))
GOOD = {'schema': 1, 'pilots': 4500, 'day': '2026-12-12', 'tiers': [5000, 10000, 25000, 50000, 100000], 'next': 5000}


def body(**change):
    d = dict(GOOD)
    for k, v in change.items():
        if v is KeyError:
            d.pop(k)
        else:
            d[k] = v
    return json.dumps(d).encode('utf-8')


# ---- validation: anything else = no data -------------------------------------------------------------------------

def test_the_contract_answer_is_valid_and_only_its_fields_survive():
    v = cm.parse_pilots(body(extra='<img src=x onerror=alert(1)>', html='<b>9,999,999</b>'))
    assert v == {'pilots': 4500, 'day': '2026-12-12', 'tiers': [5000, 10000, 25000, 50000, 100000], 'next': 5000}
    assert cm.parse_pilots(body(next=KeyError))['next'] == 5000          # `next` is computed from the tiers anyway
    assert cm.parse_pilots(body(pilots=100000, next=None))['next'] is None    # after the last tier: null
    assert cm.parse_pilots(body(pilots=100, next=5000))['pilots'] == 100
    assert cm.parse_pilots(body(pilots=cm.PILOTS_MAX, next=None))['pilots'] == 10_000_000


def test_the_upper_limit_alone_refuses_a_huge_number():
    """Review l4 m2: `next` agrees with the tiers here, so only `<= PILOTS_MAX` can refuse these."""
    assert cm.PILOTS_MAX == 10_000_000
    assert cm.parse_pilots(body(pilots=10_000_100, next=None)) is None
    assert cm.parse_pilots(body(pilots=10 ** 12, next=KeyError)) is None


def test_a_valid_zero_is_shown_as_no_data():
    """Review l4 m4: 0 is in the contract's range, but "downloaded by 0+ pilots" is a placeholder number."""
    assert cm.parse_pilots(body(pilots=0, next=5000)) is None
    assert cm.parse_pilots(body(pilots=0, next=KeyError)) is None
    fn = scripts(PAGE)
    fn = fn[fn.index('function pilots(p){'):fn.index('function render(r){')]
    assert 'p.pilots > 0 &&' in fn


@pytest.mark.parametrize('change', [
    {'pilots': 4516}, {'pilots': 4550}, {'pilots': 99},                          # not a multiple of 100
    {'pilots': -100}, {'pilots': -4500},                                          # negative
    {'pilots': 10_000_100}, {'pilots': 10 ** 12},                                 # huge
    {'pilots': '4500'}, {'pilots': 4500.0}, {'pilots': True}, {'pilots': None}, {'pilots': KeyError},
    {'day': KeyError}, {'day': ''}, {'day': '2026-13-01'}, {'day': '12.12.2026'}, {'day': 20261212},
    {'day': '2026-12-12T00:00:00'},
    {'schema': 2}, {'schema': True}, {'schema': '1'}, {'schema': KeyError},
    {'tiers': KeyError}, {'tiers': []}, {'tiers': [10000, 5000]}, {'tiers': [5000, 5000]}, {'tiers': [5000, '10000']},
    {'tiers': [0, 5000]}, {'tiers': [5000, True]}, {'tiers': list(range(1, 30))}, {'tiers': 5000},
    {'next': 10000}, {'next': '5000'}, {'next': None},                            # next disagrees with the tiers
])
def test_every_other_answer_is_no_data(change):
    assert cm.parse_pilots(body(**change)) is None


@pytest.mark.parametrize('raw', [b'', b'not json', b'[4500]', b'null', b'{"schema":1', '{"pilots":4500}'.encode(),
                                 b'\xff\xfe', b'{"schema": 1, "pilots": 4500, "day": "2026-12-12", "tiers": [5000]}' +
                                 b' ' * cm.PILOTS_MAX_BYTES, 'x', None])
def test_bad_json_or_too_big_is_no_data(raw):
    assert cm.parse_pilots(raw) is None


# ---- the GET: one host, https, 3 s, 4 KB, no redirect off the host, no cookies, no query -----------------------------

class FakeResp:
    def __init__(self, data, url=cm.PILOTS_URL):
        self.data, self.url = data, url

    def read(self, n):                                 # a stream: what was read is gone
        piece, self.data = self.data[:n], self.data[n:]
        return piece

    def geturl(self):
        return self.url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def opener(monkeypatch):
    seen = {'body': body(), 'url_back': cm.PILOTS_URL, 'opens': 0}

    class Opener:
        def open(self, req, timeout):
            seen['opens'] += 1
            seen.update(method=req.get_method(), timeout=timeout, url=req.full_url, data=req.data,
                        headers={k.lower(): v for k, v in req.header_items()})
            return FakeResp(seen['body'], seen['url_back'])

    def build(*handlers):
        seen['handlers'] = list(handlers)
        return Opener()
    monkeypatch.setattr(cm.urllib.request, 'build_opener', build)
    return seen


def test_one_get_of_the_one_address_with_3s_and_no_cookie_query_or_identifier(opener):
    assert cm.http_get_pilots() == body()
    assert (opener['method'], opener['timeout'], opener['url'], opener['data']) == ('GET', 3.0, cm.PILOTS_URL, None)
    assert cm.PILOTS_URL == 'https://drony-bydgoszcz.flyreelstudio.eu/api/pilots' and '?' not in opener['url']
    assert opener['handlers'] == [cm._PilotsRedirect]                     # no cookie processor, no other handler
    assert set(opener['headers']) == {'user-agent', 'accept'} and opener['headers']['user-agent'] == 'ShramkoGogglesLink'


@pytest.mark.parametrize('url', ['https://evil.example/api/pilots', 'http://drony-bydgoszcz.flyreelstudio.eu/api/pilots',
                                 'https://drony-bydgoszcz.flyreelstudio.eu:8443/api/pilots',
                                 'https://user@drony-bydgoszcz.flyreelstudio.eu/api/pilots',
                                 'https://drony-bydgoszcz.flyreelstudio.eu/api/pilots?id=1',
                                 'https://drony-bydgoszcz.flyreelstudio.eu.evil.example/api/pilots',
                                 'https://evil.example/?u=drony-bydgoszcz.flyreelstudio.eu', '', None])
def test_a_wrong_host_is_refused_before_any_request(opener, url):
    with pytest.raises(ValueError):
        cm.http_get_pilots(url)
    assert opener['opens'] == 0


def test_a_redirect_off_the_host_ends_the_read():
    h = cm._PilotsRedirect()
    req = cm.urllib.request.Request(cm.PILOTS_URL)
    for off in ('https://evil.example/api/pilots', 'http://drony-bydgoszcz.flyreelstudio.eu/api/pilots',
                'https://drony-bydgoszcz.flyreelstudio.eu/api/pilots?x=1', 'https://cdn.example/x'):
        assert h.redirect_request(req, None, 302, 'Found', {}, off) is None, off
    assert h.redirect_request(req, None, 301, 'Moved', {}, cm.PILOTS_URL + '/') is not None    # same host: allowed


def test_an_answer_from_another_address_is_refused(opener):
    opener['url_back'] = 'https://evil.example/api/pilots'        # whatever path the opener took, the end is checked
    with pytest.raises(ValueError):
        cm.http_get_pilots()


def test_more_than_4kb_is_refused(opener):
    opener['body'] = b'x' * (cm.PILOTS_MAX_BYTES + 1)
    with pytest.raises(ValueError):
        cm.http_get_pilots()
    opener['body'] = b'x' * cm.PILOTS_MAX_BYTES
    assert len(cm.http_get_pilots()) == 4096


# ---- in the window: once per run, from the first feed(), cached, hidden without data --------------------------------

class PGet:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, url, timeout, cap):
        self.calls.append((url, timeout, cap))
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


def feed_get(url, timeout, cap):
    raise TimeoutError('offline')


def capi(tmp_path, pget, **kw):
    return cm.CommunityApi(None, None, get=feed_get, cache_dir=tmp_path, snapshot=tmp_path / 'none.json',
                           opener=lambda u: True, pilots_get=pget, **kw)


def test_once_per_run_only_from_the_first_feed_and_cached_with_its_day(tmp_path):
    now = [1000.0]
    pget = PGet(body())
    a = capi(tmp_path, pget, clock=lambda: now[0])
    assert pget.calls == []                                           # never at startup: only the shown screen asks
    r = a.feed()
    assert r['pilots'] == dict(cm.parse_pilots(body()), source='published')
    assert set(r['pilots']) == {'pilots', 'day', 'tiers', 'next', 'source'}
    assert pget.calls == [(cm.PILOTS_URL, 3.0, 4096)]
    a.feed()
    now[0] += cm.TTL_S + 1                                            # the board is fetched again, the pilots not
    a.feed()
    assert len(pget.calls) == 1
    assert cm.read_pilots(tmp_path / 'pilots.json') == cm.parse_pilots(body())


def test_offline_shows_the_cached_value_as_cache(tmp_path):
    capi(tmp_path, PGet(body(pilots=4400))).feed()
    r = capi(tmp_path, PGet(OSError('offline'))).feed()               # the next run, offline
    assert r['pilots']['pilots'] == 4400 and r['pilots']['source'] == 'cache' and r['pilots']['day'] == '2026-12-12'


@pytest.mark.parametrize('answer', [OSError('offline'), body(pilots=4516), b'{bad', b'x' * 5000])
def test_never_valid_means_no_number_at_all(tmp_path, answer):
    r = capi(tmp_path, PGet(answer)).feed()
    assert r['ok'] and r['pilots'] is None
    assert not (tmp_path / 'pilots.json').exists()


def test_a_bad_answer_never_replaces_a_good_cache(tmp_path):
    capi(tmp_path, PGet(body(pilots=4400))).feed()
    r = capi(tmp_path, PGet(body(pilots=99999))).feed()
    assert r['pilots']['pilots'] == 4400 and r['pilots']['source'] == 'cache'
    (tmp_path / 'pilots.json').write_bytes(b'{"schema": 1, "pilots": 4516}')
    assert capi(tmp_path, PGet(OSError('x'))).feed()['pilots'] is None


def test_a_hanging_pilots_server_never_holds_the_call(tmp_path):
    gate = threading.Event()

    def slow(url, timeout, cap):
        gate.wait(5)
        return body()
    a = capi(tmp_path, slow, wait_cap_s=0.3)
    t0 = time.monotonic()
    r = a.feed()
    assert time.monotonic() - t0 < 1.5 and r['pilots'] is None
    gate.set()
    for _ in range(50):
        r = a.feed()
        if r['pilots']:
            break
        time.sleep(0.05)
    assert r['pilots']['pilots'] == 4500 and r['pilots']['source'] == 'published'


def test_a_late_value_is_asked_once_more_and_shown_in_this_run(tmp_path):
    """Review l4 m3: the read ends after the capped wait (first run, no cache): feed() says so, the screen asks once
    more and shows only the pilots block."""
    gate = threading.Event()

    def slow(url, timeout, cap):
        gate.wait(5)
        return body()
    pget = PGet(body())
    a = capi(tmp_path, slow, wait_cap_s=0.3)
    r = a.feed()
    assert r['pilots'] is None and r['pilots_pending'] is True
    gate.set()
    r = a.feed()
    assert r['pilots']['pilots'] == 4500 and r['pilots_pending'] is False
    r = capi(tmp_path / 'b', pget).feed()                              # in time: nothing to ask again
    assert r['pilots']['pilots'] == 4500 and r['pilots_pending'] is False
    code = scripts(PAGE)
    assert 'if (r.pilots_pending) later();' in code
    later = code[code.index('function later(){'):]
    later = later[len('function later(){'):later.index('\n  }\n')]
    assert 'api.community.feed()' in later and 'pilots(r.pilots)' in later and 'later()' not in later   # once
    assert 'render(' not in later                                      # the board is not drawn again


def test_a_dripping_server_is_cut_at_the_total_timeout(monkeypatch):
    """Review l4 m3: `timeout` holds per socket read; a server that sends a byte at a time is cut at the total."""
    class Drip(FakeResp):
        def read1(self, n):
            time.sleep(0.05)
            return self.read(1)

    class Opener:
        def open(self, req, timeout):
            return Drip(b' ' * 4000 + body())
    monkeypatch.setattr(cm.urllib.request, 'build_opener', lambda *h: Opener())
    t0 = time.monotonic()
    with pytest.raises(TimeoutError):
        cm.http_get_pilots(timeout=0.3)
    assert time.monotonic() - t0 < 1.5


def test_a_busy_cache_file_on_windows_is_retried_then_skipped(tmp_path, monkeypatch):
    """Review l4 m5: os.replace fails with PermissionError while the file is open elsewhere (Windows)."""
    real, busy = cm.os.replace, [1]

    def flaky(a, b):
        if busy[0] > 0:
            busy[0] -= 1
            raise PermissionError(13, 'used by another process')
        return real(a, b)
    monkeypatch.setattr(cm.os, 'replace', flaky)
    monkeypatch.setattr(cm, 'REPLACE_PAUSE_S', 0.01)
    cache = tmp_path / 'pilots.json'
    assert cm.write_pilots(cache, cm.parse_pilots(body(pilots=4400))) is True     # busy once: retried
    assert cm.read_pilots(cache)['pilots'] == 4400
    busy[0] = 10 ** 6
    assert cm.write_pilots(cache, cm.parse_pilots(body())) is False               # busy for good: skipped
    assert cm.read_pilots(cache)['pilots'] == 4400 and not (tmp_path / 'pilots.json.tmp').exists()
    assert cm.write_cache(tmp_path / 'community.json', {'schema': 1}) is False
    r = capi(tmp_path, PGet(body())).feed()                                       # the screen still gets the value
    assert r['ok'] and r['pilots']['pilots'] == 4500 and r['pilots']['source'] == 'published'


def test_a_faked_feed_never_reaches_the_real_network_and_the_real_api_uses_the_one_getter(tmp_path):
    assert cm.CommunityApi(None, None, get=feed_get, cache_dir=tmp_path)._pilots_get is None
    assert cm.CommunityApi(None, None, cache_dir=tmp_path)._pilots_get is cm.http_get_pilots


# ---- the screen block -------------------------------------------------------------------------------------------

def test_the_block_is_hidden_until_valid_data_and_sets_text_only():
    root = parse(PAGE)
    box = next(n for n in root.iter() if n.attrs.get('id') == 'c-pilots')
    assert 'hidden' in box.attrs and not box.text().strip()          # never a placeholder number
    cards = [n for n in root.children if 'card' in n.cls()]
    assert 'author' in cards[0].cls() and cards[1].attrs.get('id') == 'c-pilots'    # above the board
    code = scripts(PAGE)
    fn = code[code.index('function pilots(p){'):code.index('function render(r){')]
    assert 'box.hidden = !ok;' in fn and 'if (!ok) return;' in fn and 'p.pilots % 100 === 0' in fn
    assert 'innerHTML' not in fn and '.textContent = ' in fn
    assert 'pilots(r.pilots);' in code
    for key in ('community.pilots_line', 'community.pilots_next', 'community.pilots_how', 'community.pilots_as_of'):
        assert "'%s'" % key in fn and key in EN
    assert EN['community.pilots_line'] == 'The work of these people has been downloaded by {n}+ pilots'
    assert EN['community.pilots_next'] == 'Next goal: {n} pilots'


# ---- tiers: the code ladder (contract section 5) -------------------------------------------------------------------

def code_lines(login, n, mark=''):
    return ''.join('- [@%s](https://github.com/%s) — Did thing %d for pilots. <!-- 2026-12-%02d code -->%s\n'
                   % (login, login, i, i + 1, (' ' + mark) if mark and i == 0 else '') for i in range(n))


LADDER = ('## Code on main\n' + code_lines('one', 1) + code_lines('two', 2) + code_lines('three', 3)
          + code_lines('nine', 9) + code_lines('ten', 10) + code_lines('lead', 1, '<!-- tier: area-lead mac -->')
          + code_lines('big', 2, '<!-- tier: core n3 -->') + code_lines('leadten', 10, '<!-- tier: area-lead linux -->')
          + '## Translations\n- [@words](https://github.com/words) — The README in Polish. <!-- 2026-12-01 -->\n'
          + '- [@lead](https://github.com/lead) — The Mac guide in French. <!-- 2026-12-02 -->\n')


def test_each_tier_boundary_and_the_marks():
    d = bf.build(LADDER, dates={}, fallback='2026-12-01')
    assert cm.validate(d) == d
    tiers = {p['login']: (p['tier'], p['area']) for p in d['people']}
    assert tiers == {'one': ('first-pr', ''), 'two': ('first-pr', ''), 'three': ('builder', ''), 'nine': ('builder', ''),
                     'ten': ('core', ''), 'lead': ('area-lead', 'mac'), 'big': ('core', 'n3'),
                     'leadten': ('core', 'linux'), 'words': ('supporter', '')}
    shown = {p['login']: (p['step'], p['area']) for p in cm.view(d)[2]}
    assert shown['lead'] == ('Area lead', 'Mac') and shown['big'] == ('Core', 'N3') and shown['words'][0] == 'Supporter'
    assert shown['one'] == ('First PR', '') and shown['three'] == ('Builder', '') and shown['ten'] == ('Core', '')
    assert all(not re.search(r'place|rank', k) for p in cm.view(d)[2] for k in p)


def test_an_old_feed_without_tiers_gets_them_from_the_code_count():
    old = {'schema': 1, 'generated': '2026-12-04', 'author': dict(cm.AUTHOR), 'review_hosts': [], 'join': [],
           'people': [{'login': 'a', 'name': 'a', 'url': 'https://github.com/a', 'kinds': {'code': 3}, 'latest': []},
                      {'login': 'b', 'name': 'b', 'url': 'https://github.com/b', 'kinds': {'goggles_test': 12},
                       'latest': []},
                      {'login': 'c', 'name': 'c', 'url': 'https://github.com/c', 'kinds': {'code': 1}, 'latest': [],
                       'tier': 'emperor', 'area': '<b>x</b>'}]}
    shown = {p['login']: (p['tier'], p['area']) for p in cm.view(cm.validate(old))[2]}
    assert shown == {'a': ('builder', ''), 'b': ('supporter', ''), 'c': ('first-pr', '')}


@pytest.mark.parametrize('mark', ['<!-- tier: boss -->', '<!-- tier: area-lead -->', '<!-- tier: area-lead Mac -->',
                                  '<!-- tier: core n3 extra -->', '<!-- tier: builder -->', '<!-- tier: -->',
                                  '<!-- tier: core --> <!-- tier: core -->'])
def test_a_wrong_tier_mark_stops_the_build(mark):
    with pytest.raises(ValueError, match='line 2'):
        bf.build('## Code on main\n- [@a](https://github.com/a) — Did it. <!-- 2026-12-01 code --> %s\n' % mark)


def test_a_mark_needs_one_person_on_a_counted_line_and_one_mark_per_person():
    two = '## Code on main\n- [@a](https://github.com/a) and [@b](https://github.com/b) — Did it. <!-- tier: core -->\n'
    with pytest.raises(ValueError, match='exactly one person'):
        bf.build(two)
    with pytest.raises(ValueError, match='exactly one person'):
        bf.build('## On the way\n- [@a](https://github.com/a) — Not yet. <!-- tier: core -->\n')
    with pytest.raises(ValueError, match='second'):
        bf.build(code_lines('a', 1, '<!-- tier: core -->').join(['## Code on main\n', ''])
                 + '- [@a](https://github.com/a) — More. <!-- 2026-12-05 code --> <!-- tier: area-lead mac -->\n')


def test_contributors_md_shows_the_tier_per_person_and_is_up_to_date():
    d = bf.build(LADDER, dates={}, fallback='2026-12-01')
    sec = bf.ladder(d)
    assert '- **Core**: [@big](https://github.com/big) (N3), [@leadten](https://github.com/leadten) (Linux), ' \
           '[@ten](https://github.com/ten)\n' in sec
    assert '- **Area lead**: [@lead](https://github.com/lead) (Mac)\n' in sec
    assert '- **Builder**: [@nine](https://github.com/nine), [@three](https://github.com/three)\n' in sec
    assert '- **First PR**: [@one](https://github.com/one), [@two](https://github.com/two)\n' in sec
    assert '- **Supporter**: [@words](https://github.com/words)\n' in sec
    text = '# Contributors\n\nIntro.\n\n## Maintainer\n\n- me\n\n' + LADDER
    once = bf.with_ladder(text, sec)
    assert once.index('## Code ladder') < once.index('## Maintainer') and bf.with_ladder(once, sec) == once
    assert bf.build(once, dates={}, fallback='2026-12-01') == d                     # the section itself is not counted
    real = (ROOT / 'CONTRIBUTORS.md').read_text(encoding='utf-8')
    data = {}
    bf.build_repo(data_out=data)
    assert bf.with_ladder(real, bf.ladder(data)) == real, 'run: python -X utf8 tools/community/build_feed.py'
    assert real.count('## Code ladder') == 1


def test_the_screen_shows_the_tier_label_translated_with_the_area():
    code = scripts(PAGE)
    table = code[code.index('const TIER = {'):code.index('};', code.index('const TIER = {'))]
    assert set(re.findall(r"'?([a-z-]+)'?: ggl\.t\('(community\.tier_[a-z_]+)'\)", table)) == {
        ('first-pr', 'community.tier_first_pr'), ('builder', 'community.tier_builder'),
        ('area-lead', 'community.tier_area_lead'), ('core', 'community.tier_core'),
        ('supporter', 'community.tier_supporter')}
    assert [EN['community.tier_' + t.replace('-', '_')] for t, _ in cm.TIERS] == [label for _, label in cm.TIERS]
    assert "p.area ? tier + ' · ' + p.area : tier" in code
    note = EN['community.tiers_note']
    assert all(w in note for w in ('1 First PR', '3 Builder', '10 Core', 'Area lead', 'Supporter', 'Nobody is ranked'))


def test_publish_still_writes_only_its_out_file(tmp_path, monkeypatch):
    before = (ROOT / 'CONTRIBUTORS.md').read_bytes()
    out = tmp_path / 'community.json'
    assert bf.main(['--out', str(out), '--date', '2026-12-12']) == 0
    assert (ROOT / 'CONTRIBUTORS.md').read_bytes() == before
    assert all('tier' in p and 'area' in p for p in json.loads(out.read_text(encoding='utf-8'))['people'])


OLD_RELEASE = 'v1.6.9'          # the last release before the tiers: its program reads the published feed too


def test_old_programs_reading_the_new_feed_ignore_the_new_fields():
    """Review l4 m9: the validate() of the released 1.6.9 program (its own gui/community.py from git) keeps every
    person of the new snapshot with every field it knows unchanged; only `tier` and `area` are dropped."""
    import subprocess
    import types
    try:
        src = subprocess.run(['git', 'show', '%s:gui/community.py' % OLD_RELEASE], cwd=ROOT, capture_output=True,
                             check=True).stdout.decode('utf-8')
    except (OSError, subprocess.CalledProcessError):
        pytest.skip('%s is not in this clone (shallow checkout)' % OLD_RELEASE)
    old = types.ModuleType('community_169')
    old.__file__ = str(ROOT / 'gui' / 'community.py')
    exec(compile(src, 'community_169.py', 'exec'), old.__dict__)          # noqa: S102  (our own released code)
    snap = json.loads(cm.SNAPSHOT.read_text(encoding='utf-8'))
    assert all(set(p) == {'login', 'name', 'url', 'what', 'kinds', 'latest', 'tier', 'area'} for p in snap['people'])
    assert {p['tier'] for p in snap['people']} <= set(cm.TIER_LABEL)
    kept = old.validate(snap)
    assert kept is not None
    drop = ('tier', 'area')
    assert kept['people'] == [{k: v for k, v in p.items() if k not in drop} for p in snap['people']]


# ---- review l4 m1: labels follow the saved language ----------------------------------------------------------------

def test_the_labels_are_looked_up_when_the_screen_draws_and_again_on_a_language_switch():
    code = scripts(PAGE)
    labels = code[code.index('function labels(){'):code.index('return {KIND, SRC, TIER, STATUS};')]
    top = code.replace(labels, '')
    for key in ('community.tier_', 'community.code', 'community.shown_from_the_last_download'):
        assert key in labels and key not in top, key          # never at the script's run (before initLang)
    render = code[code.index('function render(r){'):]
    assert render.index('L = labels();') < render.index('L.TIER[p.tier]') and 'L.SRC[r.source]' in render
    assert 'L.KIND[kind]' in code
    assert "ggl.on('lang', () => { if (last) render(last); if (ecoLast) renderEco(ecoLast); });" in code


# ---- review l4 m6-m8: clear build errors, the hackers page's safety rules, the iOS draft --------------------------

@pytest.mark.parametrize('text', ['# C\n## Code ladder\n<!-- ladder -->\n- x\n## Maintainer\n', '# C\n## Mantainer\n'])
def test_a_hand_edit_that_breaks_the_ladder_stops_with_a_clear_message(text):
    with pytest.raises(SystemExit, match='ladder'):
        bf.with_ladder(text, '## Code ladder\n')


def test_the_hackers_page_has_every_goggles_safety_rule_and_no_reboots():
    page = (ROOT / 'docs' / 'contribute' / 'for-dji-goggle-hackers.md').read_text(encoding='utf-8')
    agents = (ROOT / 'AGENTS.md').read_text(encoding='utf-8').splitlines()
    for start in ('- **Never talk to goggles', '- **Build the goggles binaries', '- **Never write to the goggles',
                  '- **Two DJI devices'):
        line = next(x for x in agents if x.startswith(start))
        assert line in page.splitlines(), start
    rule = 'No `setprop`, `setenforce`, reboot, rm outside our folders.'
    assert rule in (ROOT / 'docs' / 'wip' / 'train-plan' / '00-common.md').read_text(encoding='utf-8')
    assert rule in page


def test_the_ios_draft_is_not_labelled_macos():
    text = (ROOT / 'docs' / 'wip' / '170-l4-donewhen.md').read_text(encoding='utf-8')
    ios = text[text.index('### Mobile issue 2 (iOS)'):]
    labels = next(x for x in ios.splitlines() if x.startswith('Labels:'))
    assert '`level: agent-100`' in labels and '`macos`' not in labels
