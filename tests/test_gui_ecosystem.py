"""Issue #288: the "Our projects for DJI goggles" list — gui/ecosystem.py (the validating reader), the ecosystem.json
feed on update-feed, and the Community tab's section. No network (every GET is a fake), no browser, no window, no
goggles — like test_gui_community.py."""
import sys
from pathlib import Path

from test_gui_ui_rules import SCREENS, parse, scripts

import gui.community as cm
import gui.ecosystem as eco
import gui.jsapi as js

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools' / 'community'))
import build_feed as bf  # noqa: E402

PAGE = SCREENS / 'community.html'


def good(pid='good-one'):
    return {'id': pid, 'name': 'Good', 'status': 'released', 'line': {'en': 'A good project.'},
            'url': 'https://github.com/AndriiShramko/shramko-goggles-link'}


def eco_data(projects, **extra):
    d = {'schema': 1, 'updated': '2026-12-13', 'about': 'Our projects for DJI goggles.', 'projects': projects}
    d.update(extra)
    return d


class Get:
    """A fake GET: url -> bytes or an exception (like test_gui_community.Get)."""

    def __init__(self, answers):
        self.answers = answers

    def __call__(self, url, timeout, cap):
        a = self.answers.get(url, TimeoutError('timed out'))
        if isinstance(a, BaseException):
            raise a
        return a


# ---- the reader drops a planted bad entry; the good one is the negative control ------------------------------------

def test_the_reader_drops_the_planted_bad_entries_and_keeps_the_good_one():
    bad = eco_data([
        good(),
        {'id': 'http-link', 'name': 'Http', 'status': 'beta', 'line': {'en': 'http url'},
         'url': 'http://github.com/x/y'},                                    # not https: dropped whole
        {'id': 'unknown-host', 'name': 'Host', 'status': 'beta', 'line': {'en': 'unknown host'},
         'url': 'https://evil.example.com/p'},                               # not an allowed host: dropped whole
        {'id': 'huge-text', 'name': 'H' * 500, 'status': 'beta', 'line': {'en': 'T' * 5000}},  # capped, kept
        {'id': 'no-en-line', 'name': 'NoEn', 'status': 'beta', 'line': {'pl': 'tylko pl'}},    # no English line
        {'id': 'bad-status', 'name': 'Bad', 'status': 'stable', 'line': {'en': 'x'}},          # unknown status
        {'id': 'no-name', 'status': 'beta', 'line': {'en': 'x'}},            # no name
    ])
    clean = eco.validate(bad)
    assert clean is not None
    ids = [p['id'] for p in clean['projects']]
    assert ids == ['good-one', 'huge-text'], ids       # the bad urls dropped whole; the huge text capped, kept
    by_id = {p['id']: p for p in clean['projects']}
    assert by_id['good-one']['url'] == 'https://github.com/AndriiShramko/shramko-goggles-link'
    assert len(by_id['huge-text']['name']) <= eco.CAPS['name']
    assert len(by_id['huge-text']['line']['en']) <= eco.CAPS['line']
    assert len(clean['about']) <= eco.CAPS['about']


def test_the_negative_control_the_reader_is_not_blind():
    """The check above is not blind: a valid entry survives, and data that is not ecosystem at all is rejected."""
    assert [p['id'] for p in eco.validate(eco_data([good()]))['projects']] == ['good-one']
    assert eco.validate({'schema': 1, 'people': []}) is None           # community data, not ecosystem
    assert eco.validate({'schema': 2, 'projects': [good()]}) is None   # wrong schema
    assert eco.validate(eco_data([])) is None                          # no projects left
    assert eco.parse(b'not json') is None                              # not JSON at all


# ---- CommunityApi.ecosystem(): the published feed, else the bundled copy -------------------------------------------

def test_ecosystem_prefers_the_published_feed(tmp_path):
    body = eco.dump(eco.validate(eco_data([good('published-one')])))
    a = cm.CommunityApi(None, None, get=Get({js.ECOSYSTEM_FEED_URLS[0]: body}), cache_dir=tmp_path)
    r = a.ecosystem()
    assert r['ok'] and r['source'] == 'published'
    assert [p['id'] for p in r['projects']] == ['published-one']


def test_ecosystem_offline_returns_the_bundled_list_and_registers_its_links(tmp_path):
    def dead(url, timeout, cap):
        raise TimeoutError('no network')
    a = cm.CommunityApi(None, None, get=dead, cache_dir=tmp_path)
    r = a.ecosystem()
    assert r['ok'] and r['source'] == 'snapshot'
    ids = [p['id'] for p in r['projects']]
    assert len(ids) == 7 and 'goggles-link-pc' in ids and 'goggles-link-mobile' in ids
    for p in r['projects']:                       # every project and join url is registered for open()
        if p.get('url'):
            assert p['url'] in a._allowed
        j = p.get('join')
        if j and j.get('url'):
            assert j['url'] in a._allowed


def test_the_ecosystem_links_survive_a_feed_rebuild(tmp_path):
    """feed() rebuilds the allowed links (_show); the project links registered by ecosystem() must survive it."""
    def dead(url, timeout, cap):
        raise TimeoutError('no network')
    a = cm.CommunityApi(None, None, get=dead, cache_dir=tmp_path)
    eco_urls = [p['url'] for p in a.ecosystem()['projects'] if p.get('url')]
    assert eco_urls
    a.feed()
    for u in eco_urls:
        assert u in a._allowed, u


# ---- the Community tab has the section, and build_feed.py writes the feed -------------------------------------------

def test_the_community_tab_has_the_our_projects_section():
    root = parse(PAGE)
    card = next(n for n in root.iter() if n.attrs.get('id') == 'c-eco')
    assert 'hidden' in card.attrs                              # shown once the list is drawn
    head = [n for n in card.iter() if n.tag == 'span'
            and n.attrs.get('data-i18n') == 'community.our_projects_for_dji_goggles']
    assert head and ' '.join(head[0].text().split()) == 'Our projects for DJI goggles'
    assert any(n.attrs.get('id') == 'c-eco-list' for n in root.iter())
    code = scripts(PAGE)
    assert 'function renderEco(r){' in code and 'api.community.ecosystem()' in code


def test_build_feed_writes_the_validated_ecosystem_json():
    body = bf.ecosystem_body()
    data = eco.parse(body)
    assert data is not None and len(data['projects']) == 7
    assert eco.dump(data) == body                              # canonical: the built bytes survive validate unchanged


def test_publish_feed_sh_publishes_the_ecosystem_json_too():
    sh = (ROOT / 'tools' / 'community' / 'publish_feed.sh').read_text(encoding='utf-8')
    assert '--ecosystem-out' in sh and 'ecosystem.json' in sh