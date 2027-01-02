"""Community tab (train GUI, lane D): the author, the honor board, everyone who helped, how to join.

Read-only. The one network read is `community.json` from the `update-feed` branch (jsapi.COMMUNITY_FEED_URLS: the
published file, then the jsDelivr mirror): GET only, 3 s timeout each, at most 256 KB, redirects only to https. The
data is schema-validated (`validate`: unknown fields dropped, strings capped, URLs only https to github.com or a
review host the program knows), cached in the app's data folder; on any failure the cache, else the snapshot bundled
in the build (`gui/ui/community/snapshot.json`, written by tools/community/build_feed.py). The fetch runs in a worker
thread with a capped wait, so the call (and the window) never hangs on the network. Nothing here touches the goggles.
Schema and decisions: docs/wip/train-gui/lane-d.md.

Train 1.7.0 (contract review-38/t170/contrib-contract.md, sections 4-5): the second network read is the number of
pilots who downloaded the program, `GET PILOTS_URL` (one host, https only, 3 s, at most 4 KB, no redirect off that
host, no cookies, no query, no identifiers), started by the first feed() of a run (the Community screen shown), never
more than once per run. Validated (`validate_pilots`), the last valid value cached with its day; nothing valid ever:
no number at all (the screen hides the block). Tiers: the code ladder First PR (1) -> Builder (3+) -> Area lead (the
lead's mark) -> Core (10+ or the lead's mark); only help without code: Supporter (`tier_of`).

1.8.0 (T17-13, owner 17.12): Support the project. `support(where)` opens the fixed FUND_URL (Open Collective) in the
browser; `fund()` is the third read, `GET FUND_STATUS_URL` on the same host and with the same getter as the pilots read,
started only when the person opens Community or Support (once per run, never with --no-update-check or with the
statistics switch off); only the balance in cents and the currency code survive `validate_fund`.
"""
import datetime
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from gui import jsapi as js
from gui.i18n import tr
from gui import links as utm

TIMEOUT_S = 3.0                       # per source
MAX_BYTES = 256 * 1024
WAIT_CAP_S = 2 * TIMEOUT_S + 1.5      # both sources dead: the call returns within this (DNS is not under `timeout`)
TTL_S = 1800                          # a downloaded board is reused for this long in one process
CACHE_NAME = 'community.json'
SNAPSHOT = Path(__file__).resolve().parent / 'ui' / 'community' / 'snapshot.json'
REPO = 'https://github.com/AndriiShramko/shramko-goggles-link'
ANALOG_REPO = 'https://github.com/AndriiShramko/shramko-analog-fpv-link'
AUTHOR = {'name': 'Andrii Shramko', 'login': 'AndriiShramko', 'url': 'https://github.com/AndriiShramko',
          'about': 'Author of Shramko Goggles Link and ShramkoGSFPV'}
# the project's Discord server: the same address as ProjectLink.discord of the Mac app, README.md, CONTRIBUTING.md
# (tests/test_discord.py keeps the four equal)
DISCORD = 'https://discord.gg/rRDyyAXRv5'
LINKS = {                             # fixed links of the Join block and the author card
    'discord': DISCORD,
    'author': AUTHOR['url'],
    'contributing': REPO + '/blob/main/CONTRIBUTING.md',
    'good_first': REPO + '/issues?q=is%3Aopen+label%3A%22good+first+issue%22',   # review 28 m6: what the door says
    'discussions': REPO + '/discussions',
    'contributors': REPO + '/graphs/contributors',   # u166 (owner 08.12): GitHub's own ranking, by commits
    'author_linkedin': 'https://www.linkedin.com/in/andrii-shramko/',
    # u161-ux S2 item 9 (owner 05.12): the doors of the Build it with us panel (checked 05.12: D#18 "Roadmap: what
    # you can take next", D#55 "Start here: help with your AI agent, even if you are not a programmer", category Ideas)
    'roadmap': REPO + '/discussions/18',
    'start_here': REPO + '/discussions/55',
    'ideas': REPO + '/discussions/categories/ideas',
    # u166-analog (owner 08.12): the sibling project's pages. 1.7.1 (lane 171-analog): the Windows Analog FPV panel has
    # no doors any more (its one link out is gui/analog.py more()); these three stay for the Mac app's ProjectLink.swift
    'analog_repo': ANALOG_REPO,
    'analog_issues': ANALOG_REPO + '/issues',
    'analog_join': ANALOG_REPO + '/issues/28',
    # u167-recv-tab (owner 08.12): the doors of the Goggles to PC / phone tab (research): the plan and the prompt on main,
    # and the research issue for this direction (#229: Goggles → PC, Android, iPhone)
    'recv_plan': REPO + '/blob/main/docs/goggles-to-device/PLAN.md',
    'recv_prompt': REPO + '/blob/main/docs/goggles-to-device/AGENT_PROMPT.md',
    'recv_issue': REPO + '/issues/229',
    # 1.6.8 (owner 11.12): the Being built now list of the Build it with us panel. vista_repo: the community project
    # of EklavyaSehraway (checked 11.12: public, AGPL-3.0, default branch main, commits by EklavyaSehraway; the repo
    # sits under the account EklavyaSehraway). n3_firmware: the N3 firmware page (lane 168-n3 writes it).
    'vista_repo': 'https://github.com/EklavyaSehraway/vista-goggles-relay',
    'n3_firmware': REPO + '/blob/main/docs/n3-firmware.md',
    # 1.6.9 (owner 11.12, phone-to-goggles launch): the page of the phone apps (Android, iPhone; in development, a
    # prototype that does not stream). Our own site, so open() tags it through gui/links.py (campaign community,
    # content phone_page). English page: the site has no hu/tr/zh-Hans, and one exact URL keeps the check strict.
    'phone_page': 'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/phone/',
}
BUILD_DOORS = ('contributing', 'good_first', 'roadmap', 'start_here', 'ideas')   # the panel's buttons, in order
RECV_DOORS = ('recv_plan', 'recv_prompt', 'recv_issue')
BUILDING_DOORS = ('vista_repo', 'recv_issue', 'phone_page', 'n3_firmware')   # the Being built now list (data-built)
# Two ways since 1.10.4: a repair on the person's own PC needs no pull request (docs/your-own-copy.md, on main: the
# tag of an older version does not have the page yet). English in every language of the window: an agent reads it.
PROMPT = ("Help me with the open-source program Shramko Goggles Link:\n{repo} . I am not a programmer. My program "
          "version: {version}. What I want to fix or add: {problem}. First read AGENTS.md on the main branch. Then ask me "
          "which one I want, if I have not said it:\n"
          "1. Repair it for me, on my own PC. Follow docs/your-own-copy.md. Only the files and commands of the official "
          "version go to my goggles, and I press Start myself.\n"
          "2. Send the change to the project. Follow the section 'Helping a first-time contributor' of AGENTS.md, never "
          "touch my goggles, and help me open a pull request.\n"
          "The first does not need the second. Explain every step in plain words, and tell me honestly when it does not "
          "work.")
NO_PROBLEM = 'describe it here'
PROBLEM_MAX = 300
# the problem line is the person's own words or a window error: nothing personal leaves in a copied prompt
_SCRUB = ((re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+'), '[e-mail]'),
          (re.compile(r'''(?i)\b[a-z]:[\\/][^\s"'<>|]*'''), '[path]'),
          (re.compile(r'''\\\\[^\s"'<>|]+'''), '[path]'),
          (re.compile(r'''(?<![\w.])/(?:home|Users|root|tmp|var|mnt|media|private|run)/[^\s"'<>|]*'''), '[path]'),
          (re.compile(r'(?i)\bhttps?://\S+'), '[link]'),
          (re.compile(r'\b(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9-]{10,}\b'), '[serial]'))
# u161-ux S2 item 9.4: the Join list always has this item (it opens the Build it with us panel)
AI_JOIN = {'action': 'Fix it with your AI', 'how': 'Saw a bug or have an idea? Fix it with your own AI assistant, '
           'no coding needed: Build it with us shows how.', 'link': '', 'screen': 'build'}
KNOWN_REVIEW_HOSTS = ('dev.to', 'facebook.com', 'flyreelstudio.eu', 'habr.com', 'instagram.com', 'linkedin.com',
                      'medium.com', 'news.ycombinator.com', 'reddit.com', 'tiktok.com', 'vimeo.com', 'x.com',
                      'youtu.be', 'youtube.com')
# The code ladder (contract section 5; CONTRIBUTORS.md, this screen and the site use the same one). By the person's
# own count of merged code contributions (kinds['code']), never a place. Area lead and Core may also be given by the
# lead: a mark `<!-- tier: area-lead mac -->` / `<!-- tier: core -->` on one of the person's CONTRIBUTORS.md lines,
# carried in the feed as `tier` + `area`. Only help without code (tests, translations, reports, reviews, help):
# Supporter.
STEPS = ((10, 'core'), (3, 'builder'), (1, 'first-pr'))            # merged code contributions -> tier
TIERS = (('core', 'Core'), ('area-lead', 'Area lead'), ('builder', 'Builder'), ('first-pr', 'First PR'),
         ('supporter', 'Supporter'))                               # top first
TIER_LABEL = dict(TIERS)
MARK_TIERS = ('area-lead', 'core')                                 # the tiers a mark of the lead may give
AREA_RE = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,22}[a-z0-9])?')     # a mark's area: mac, n3, linux, goggles-2
CAPS = {'name': 80, 'what': 160, 'how': 200, 'action': 60, 'about': 160, 'url': 300}
MAX_PEOPLE, MAX_LATEST, MAX_JOIN, MAX_HOSTS, MAX_COUNT = 1000, 20, 12, 50, 100000
BOARD_SIZE = 8                        # people on the honor board of the week
BOARD_ITEMS = 3                       # that week's contributions shown per person, newest first
WEEK_DAYS = 7                         # the board's week: these days ending at the feed's `generated` date
JOIN_SCREENS = ('report', 'build')   # a Join item may point to this tab of the window or the Build it with us panel
CAMPAIGN = 'community'                # utm_campaign of a link to our own sites opened from this tab (gui/links.py)
UNKNOWN_TEXT = 'This link is not offered here.'
NO_BROWSER_TEXT = 'Could not open the browser. Open {url} yourself.'

LOGIN_RE = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})')
DATE_RE = re.compile(r'\d{4}-\d{2}-\d{2}')
_CTRL = re.compile('[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]')


def data_dir(env=None):
    """The app's data folder (= orchestrator/feedback.base_dir): %LOCALAPPDATA%\\ShramkoGogglesLink."""
    env = os.environ if env is None else env
    return Path(env.get('LOCALAPPDATA') or Path.home()) / 'ShramkoGogglesLink'


# ---- validation -------------------------------------------------------------------------------------------------

def clean_text(v, cap):
    if not isinstance(v, str):
        return ''
    s = ' '.join(_CTRL.sub(' ', v).split())
    return s if len(s) <= cap else s[:cap - 1].rstrip() + '…'


def clean_date(v):
    if not isinstance(v, str) or not DATE_RE.fullmatch(v):
        return ''
    try:
        datetime.date.fromisoformat(v)
    except ValueError:
        return ''
    return v


def clean_login(v):
    return v if isinstance(v, str) and LOGIN_RE.fullmatch(v) else ''


def clean_count(v):
    if isinstance(v, bool) or not isinstance(v, int):
        return 0
    return max(0, min(MAX_COUNT, v))


def clean_area(v):
    return v if isinstance(v, str) and AREA_RE.fullmatch(v) else ''


def clean_url(v, hosts=()):
    """`v` if it is an https URL to github.com or to one of `hosts` (or a subdomain), with no user, port or odd
    characters; else ''."""
    if not isinstance(v, str) or not v or len(v) > CAPS['url'] or _CTRL.search(v) or '\\' in v \
            or any(c.isspace() for c in v):
        return ''
    try:
        p = urllib.parse.urlsplit(v)
        port = p.port
    except ValueError:
        return ''
    host = p.hostname or ''
    if p.scheme != 'https' or port is not None or p.netloc.lower() != host:
        return ''
    if host == 'github.com' or any(host == h or host.endswith('.' + h) for h in hosts):
        return v
    return ''


def validate(data):
    """The cleaned schema-1 data, or None when it is not schema-1 community data at all (then the next source)."""
    if not isinstance(data, dict) or data.get('schema') != 1 or not isinstance(data.get('people'), list):
        return None
    hosts = set()
    if isinstance(data.get('review_hosts'), list):
        for h in data['review_hosts'][:MAX_HOSTS]:
            if isinstance(h, str) and h.lower() in KNOWN_REVIEW_HOSTS:
                hosts.add(h.lower())
    hosts = sorted(hosts)
    a = data.get('author') if isinstance(data.get('author'), dict) else {}
    author = {'name': clean_text(a.get('name'), CAPS['name']) or AUTHOR['name'],
              'login': clean_login(a.get('login')) or AUTHOR['login'],
              'url': clean_url(a.get('url')) or AUTHOR['url'],
              'about': clean_text(a.get('about'), CAPS['about']) or AUTHOR['about']}
    people = []
    for p in data['people'][:MAX_PEOPLE]:
        if not isinstance(p, dict):
            continue
        login, name = clean_login(p.get('login')), clean_text(p.get('name'), CAPS['name'])
        if not (login or name):
            continue
        kinds_in = p.get('kinds') if isinstance(p.get('kinds'), dict) else {}
        latest = []
        for e in (p.get('latest') if isinstance(p.get('latest'), list) else [])[:MAX_LATEST]:
            if not isinstance(e, dict) or not isinstance(e.get('kind'), str) or e['kind'] not in js.COMMUNITY_KINDS:
                continue
            date, what = clean_date(e.get('date')), clean_text(e.get('what'), CAPS['what'])
            if date and what:
                latest.append({'date': date, 'kind': e['kind'], 'what': what, 'link': clean_url(e.get('link'), hosts)})
        people.append({'login': login, 'name': name or login,
                       'url': clean_url(p.get('url'), hosts) or ('https://github.com/' + login if login else ''),
                       'what': clean_text(p.get('what'), CAPS['what']),
                       'kinds': {k: clean_count(kinds_in.get(k)) for k in js.COMMUNITY_KINDS},
                       'latest': latest,
                       # 1.7.0: the tier build_feed computed (with the lead's marks); '' in an older feed
                       'tier': p['tier'] if isinstance(p.get('tier'), str) and p['tier'] in TIER_LABEL else '',
                       'area': clean_area(p.get('area'))})
    join = []
    for j in (data.get('join') if isinstance(data.get('join'), list) else [])[:MAX_JOIN]:
        if not isinstance(j, dict):
            continue
        action = clean_text(j.get('action'), CAPS['action'])
        if not action:
            continue
        item = {'action': action, 'how': clean_text(j.get('how'), CAPS['how']), 'link': clean_url(j.get('link'), hosts)}
        if isinstance(j.get('screen'), str) and j['screen'] in JOIN_SCREENS:
            item['screen'] = j['screen']
        join.append(item)
    return {'schema': 1, 'generated': clean_date(data.get('generated')), 'author': author, 'review_hosts': hosts,
            'people': people, 'join': join}


def dump(data):
    """The bytes of a community.json: same data -> same bytes (sorted keys, UTF-8, one trailing newline)."""
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + '\n').encode('utf-8')


def parse(body):
    """Validated data from the bytes of a community.json, or None."""
    if not isinstance(body, (bytes, bytearray)) or len(body) > MAX_BYTES:
        return None
    try:
        return validate(json.loads(bytes(body).decode('utf-8')))
    except Exception:  # noqa: BLE001  (bad JSON, bad UTF-8, nesting too deep)
        return None


# ---- what the screen shows ----------------------------------------------------------------------------------------

def tier_of(code, total, mark=''):
    """The tier id of a person: `code` merged code contributions, `total` contributions of any kind, `mark` the
    lead's mark ('area-lead', 'core' or ''). '' for nobody (no contribution at all). Never a place."""
    if code >= STEPS[0][0] or mark == 'core':
        return 'core'
    if mark == 'area-lead':
        return 'area-lead'
    for n, t in STEPS:
        if code >= n:
            return t
    return 'supporter' if total else ''


def area_name(area):
    """The shown name of a mark's area: 'mac' -> 'Mac', 'goggles-2' -> 'Goggles 2', 'n3' -> 'N3'."""
    return ' '.join(w[:1].upper() + w[1:] for w in clean_area(area).split('-'))


def initials(name):
    parts = re.findall(r'[^\W_]+', name or '')
    if not parts:
        return '?'
    return (parts[0][:1] + parts[1][:1] if len(parts) > 1 else parts[0][:2]).upper()


def week_of(data):
    """(first, last) ISO dates of the honor board's week: the WEEK_DAYS days ending at the feed's `generated` date,
    inclusive (the feed is rebuilt weekly). No valid `generated`: the week ends at the newest contribution date.
    (None, None) when there is no date at all."""
    last = clean_date((data or {}).get('generated'))
    if not last:
        last = max((e['date'] for p in (data or {}).get('people', []) for e in p['latest']), default='')
    if not last:
        return None, None
    first = datetime.date.fromisoformat(last) - datetime.timedelta(days=WEEK_DAYS - 1)
    return first.isoformat(), last


def view(data):
    """(author, board, everyone, join) of validated data.

    board = the honor board of the week (owner 04.12: not daily, the people who stood out this week): every person
    with a contribution dated in `week_of(data)`, one row each {name, login, url, date (their newest that week),
    items: up to BOARD_ITEMS of that week's contributions, newest first}; people by their newest date, newest
    first, the same day alphabetical; at most BOARD_SIZE people. No ranks, no places.
    everyone = alphabetical by shown name, case-insensitive, with what the person did (one clause, '' in a feed built
    before 1.6.7), badges per kind, the tier (id; the feed's own, else by the merged code count), its English label
    `step` and `area` (the shown name of a marked area, else '')."""
    data = data or {'author': dict(AUTHOR), 'people': [], 'join': []}
    first, last = week_of(data)
    board, everyone = [], []
    for p in data['people']:
        badges = [{'kind': k, 'n': n} for k, n in p['kinds'].items() if n]
        total = sum(b['n'] for b in badges)
        if not total:
            continue        # e.g. only a 'recommendation' in an old feed (owner 04.12: a sent link is not a contribution)
        tier = p.get('tier') or tier_of(p['kinds'].get('code', 0), total)
        area = area_name(p.get('area')) if tier in MARK_TIERS else ''
        everyone.append({'login': p['login'], 'name': p['name'], 'url': p['url'], 'initials': initials(p['name']),
                         'what': p['what'], 'badges': badges, 'total': total, 'tier': tier,
                         'step': TIER_LABEL[tier], 'area': area})
        week = [dict(e) for e in p['latest'] if first and first <= e['date'] <= last]
        if week:
            week.sort(key=lambda e: (e['kind'], e['what']))
            week.sort(key=lambda e: e['date'], reverse=True)   # stable: newest first, the same day by kind
            board.append({'name': p['name'], 'login': p['login'], 'url': p['url'], 'date': week[0]['date'],
                          'items': week[:BOARD_ITEMS]})
    everyone.sort(key=lambda p: (p['name'].casefold(), p['login'].casefold()))
    board.sort(key=lambda b: (b['name'].casefold(), b['login'].casefold()))
    board.sort(key=lambda b: b['date'], reverse=True)          # stable: newest first, same day alphabetical
    join = list(data['join'])
    if not any(j.get('screen') == 'build' for j in join):
        join.insert(min(1, len(join)), dict(AI_JOIN))
    return data['author'], board[:BOARD_SIZE], everyone, join


def scrub_problem(text):
    """The problem line for the prompt: no e-mail, paths, links or serial-like ids, one line, PROBLEM_MAX chars."""
    from gui.report import _fb
    t = _fb().hide_homes(_CTRL.sub(' ', str(text or '')), 'C:/~')     # the report's rule first: a name with a space
    for rx, rep in _SCRUB:
        t = rx.sub(rep, t)
    t = ' '.join(t.split())[:PROBLEM_MAX].strip()
    return t or NO_PROBLEM


def build_prompt(version, problem=''):
    """The ready prompt of the Build it with us panel: the repository, AGENTS.md, the version, the problem."""
    return PROMPT.format(repo=REPO, version=_CTRL.sub('', str(version or 'unknown'))[:40] or 'unknown',
                         problem=scrub_problem(problem))


# ---- the network read -------------------------------------------------------------------------------------------

class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not str(newurl).lower().startswith('https://'):
            return None                                    # urllib then raises HTTPError: the next source
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_get(url, timeout=TIMEOUT_S, cap=MAX_BYTES):
    """One GET of `url`; the body bytes, or an exception (timeout, HTTP error, larger than `cap`)."""
    opener = urllib.request.build_opener(_HttpsOnlyRedirect)
    req = urllib.request.Request(url, method='GET', headers={'User-Agent': 'ShramkoGogglesLink',
                                                             'Accept': 'application/json'})
    with opener.open(req, timeout=timeout) as r:
        body = r.read(cap + 1)
    if len(body) > cap:
        raise ValueError('larger than %d bytes' % cap)
    return body


def fetch_published(get=http_get, urls=js.COMMUNITY_FEED_URLS):
    """The first valid data of `urls` in order, or None."""
    for url in urls:
        try:
            data = parse(get(url, TIMEOUT_S, MAX_BYTES))
        except Exception:  # noqa: BLE001
            data = None
        if data is not None:
            return data
    return None


# ---- pilots downloaded (1.7.0, contract section 4) ----------------------------------------------------------------

PILOTS_HOST = 'drony-bydgoszcz.flyreelstudio.eu'       # the only host of this read (the project's own site)
PILOTS_URL = 'https://' + PILOTS_HOST + '/api/pilots'
PILOTS_MAX_BYTES = 4 * 1024
PILOTS_CACHE = 'pilots.json'
PILOTS_MAX = 10_000_000                                 # a larger number is not believed
TIERS_MAX, TIER_MAX = 20, 1_000_000_000


def pilots_url_ok(url):
    """True only for https://PILOTS_HOST/<path>: no user, no port, no query, no fragment."""
    if not isinstance(url, str) or _CTRL.search(url) or any(c.isspace() for c in url) or '\\' in url:
        return False
    try:
        p = urllib.parse.urlsplit(url)
        port = p.port
    except ValueError:
        return False
    return (p.scheme == 'https' and p.netloc.lower() == PILOTS_HOST and (p.hostname or '') == PILOTS_HOST
            and port is None and not p.query and not p.fragment and '?' not in url and '#' not in url)


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def validate_pilots(data):
    """{'pilots', 'day', 'tiers', 'next'} of a schema-1 answer of /api/pilots, or None (= no data): `pilots` an int
    100..PILOTS_MAX and a multiple of 100 (0 is a valid answer but shown as no data: never "0+ pilots"), `day` an ISO date, `tiers` ascending positive ints, `next` (if sent) the
    first tier above `pilots` or None. Every other field is dropped."""
    if not isinstance(data, dict) or not _int(data.get('schema')) or data['schema'] != 1:
        return None
    n, day, tiers = data.get('pilots'), data.get('day'), data.get('tiers')
    if not _int(n) or not 0 < n <= PILOTS_MAX or n % 100:
        return None
    if not isinstance(day, str) or not day or clean_date(day) != day:
        return None
    if not isinstance(tiers, list) or not 1 <= len(tiers) <= TIERS_MAX \
            or not all(_int(t) and 0 < t <= TIER_MAX for t in tiers) or any(a >= b for a, b in zip(tiers, tiers[1:])):
        return None
    nxt = next((t for t in tiers if t > n), None)
    if 'next' in data and not (data['next'] is None if nxt is None else (_int(data['next']) and data['next'] == nxt)):
        return None
    return {'pilots': n, 'day': day, 'tiers': list(tiers), 'next': nxt}


def parse_pilots(body):
    """Validated pilots data from the bytes of an answer, or None."""
    if not isinstance(body, (bytes, bytearray)) or len(body) > PILOTS_MAX_BYTES:
        return None
    try:
        return validate_pilots(json.loads(bytes(body).decode('utf-8')))
    except Exception:  # noqa: BLE001  (bad JSON, bad UTF-8, nesting too deep)
        return None


class _PilotsRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is followed only to PILOTS_HOST over https (no query); anything else ends the read."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not pilots_url_ok(str(newurl)):
            return None                                    # urllib then raises HTTPError: no data
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_get_pilots(url=PILOTS_URL, timeout=TIMEOUT_S, cap=PILOTS_MAX_BYTES):
    """One GET of the pilots address; the body bytes, or an exception (another host, a redirect off the host, timeout,
    HTTP error, larger than `cap`). No cookies (no cookie handler), no query, the program's name only as User-Agent."""
    if not pilots_url_ok(url):
        raise ValueError('not the pilots address')
    opener = urllib.request.build_opener(_PilotsRedirect)
    req = urllib.request.Request(url, method='GET', headers={'User-Agent': 'ShramkoGogglesLink',
                                                             'Accept': 'application/json'})
    # `timeout` holds per socket operation; a server that drips its answer byte by byte would keep this worker for
    # minutes, so the body is read in pieces (read1: at most one socket read each) under one total deadline
    deadline = time.monotonic() + timeout
    with opener.open(req, timeout=timeout) as r:
        if not pilots_url_ok(r.geturl()):
            raise ValueError('the answer came from another address')
        read = getattr(r, 'read1', r.read)
        body = b''
        while len(body) <= cap:
            if time.monotonic() > deadline:
                raise TimeoutError('the answer took longer than %g s' % timeout)
            piece = read(cap + 1 - len(body))
            if not piece:
                break
            body += piece
    if len(body) > cap:
        raise ValueError('larger than %d bytes' % cap)
    return body


def read_pilots(path):
    try:
        p = Path(path)
        if p.stat().st_size > PILOTS_MAX_BYTES:
            return None
        return parse_pilots(p.read_bytes())
    except Exception:  # noqa: BLE001
        return None


REPLACE_TRIES, REPLACE_PAUSE_S = 5, 0.05


def _replace(tmp, path):
    """os.replace(tmp, path) that survives Windows: while another thread or program has `path` open the replace fails
    with PermissionError. Retried a few times, then skipped (the cache keeps its older value, `tmp` is removed).
    True when replaced; never raises PermissionError, so a busy cache file never breaks the screen."""
    for i in range(REPLACE_TRIES):
        try:
            os.replace(tmp, path)
            return True
        except PermissionError:
            if i + 1 < REPLACE_TRIES:
                time.sleep(REPLACE_PAUSE_S)
    try:
        Path(tmp).unlink()
    except OSError:
        pass
    return False


def write_pilots(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_bytes((json.dumps(dict(value, schema=1), sort_keys=True) + '\n').encode('utf-8'))
    return _replace(tmp, path)


# ---- Support the project (1.8.0, T17-13, owner 17.12) ---------------------------------------------------------------
# The fund is a collective at the fiscal host Open Source Europe on Open Collective; no money passes the program or the
# site. The button opens FUND_URL (fixed here: the page passes no address and no answer from the network changes it).
# The fund line reads the project site's mirror of the collective's public ledger once per run (FUND_STATUS_URL, the
# same host, rules and getter as the pilots read: GET, no query, no identifier, no cookie, 3 s, capped) and keeps only
# the balance in cents and the currency code after validation; anything else hides the line.

FUND_URL = 'https://opencollective.com/shramko-goggles-link'
FUND_STATUS_URL = 'https://' + PILOTS_HOST + '/api/fund/status'     # the site answers the one collective it mirrors
FUND_MAX_BYTES = 64 * 1024                    # the answer also carries up to 80 ledger rows; they are never read
FUND_MAX_CENTS = 10 ** 9                      # a larger balance is not believed
FUND_WAIT_S = TIMEOUT_S + 1.5                 # fund() returns within this; DNS is not under `timeout`
_CURRENCY = re.compile(r'[A-Z]{3}')


def validate_fund(data):
    """{'amount': cents, 'currency': 'EUR'} of a live /api/fund/status answer, or None (= no line). `ok` must be True,
    `state` 'live', `balance` an int 0..FUND_MAX_CENTS, `currency` three capital letters. Every other field (names
    never come, rows, links) is dropped."""
    if not isinstance(data, dict) or data.get('ok') is not True or data.get('state') != 'live':
        return None
    amount, currency = data.get('balance'), data.get('currency')
    if not _int(amount) or not 0 <= amount <= FUND_MAX_CENTS:
        return None
    if not isinstance(currency, str) or not _CURRENCY.fullmatch(currency):
        return None
    return {'amount': amount, 'currency': currency}


def parse_fund(body):
    """Validated fund balance from the bytes of an answer, or None."""
    if not isinstance(body, (bytes, bytearray)) or len(body) > FUND_MAX_BYTES:
        return None
    try:
        return validate_fund(json.loads(bytes(body).decode('utf-8')))
    except Exception:  # noqa: BLE001  (bad JSON, bad UTF-8, nesting too deep)
        return None


def read_file(path):
    try:
        p = Path(path)
        if p.stat().st_size > MAX_BYTES:
            return None
        return parse(p.read_bytes())
    except Exception:  # noqa: BLE001
        return None


def write_cache(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_bytes(dump(data))
    return _replace(tmp, path)


def fund_allowed(argv=(), base=None) -> bool:
    """Lead 39 (F4): the fund's balance is read only while the About switch "Send anonymous version statistics" is on
    and never with `--no-update-check` / SHRAMKO_NO_UPDATE_CHECK=1: the switch and the flag of the version ping
    (gui/stats.py). The read sends no parameter; the site still sees the IP address and the time."""
    try:
        from gui import stats
        return not stats.switched_off(argv) and stats.enabled(base)
    except Exception:  # noqa: BLE001
        return False


class CommunityApi(js.CommunityApi):
    """`CommunityApi(session, emit)`, built by gui/host.py lane_handler. Tests inject `get` (the GET), `cache_dir`,
    `snapshot`, `opener` (webbrowser.open), `clock`, `wait_cap_s` and `pilots_get` (the pilots GET; without it the
    real one only when `get` is the real one too, so a test that fakes the feed never reaches the network); 1.8.0:
    `fund_get` (the fund GET, the same rule) and `fund_wait_s`."""

    def __init__(self, session, emit, get=None, cache_dir=None, snapshot=None, opener=None, clock=None,
                 wait_cap_s=WAIT_CAP_S, pilots_get=None, fund_get=None, fund_wait_s=FUND_WAIT_S, fund_on=None):
        self._session, self._emit = session, emit
        self._get = get or http_get
        self._pilots_get = pilots_get or (http_get_pilots if get is None else None)
        self._fund_get = fund_get or (http_get_pilots if get is None else None)   # one host, one getter (PILOTS_HOST)
        self._argv = ()                   # the window's options (gui/host.py build -> _use_argv)
        self._fund_on = fund_on or (lambda: fund_allowed(self._argv))   # asked before the one read; tests inject it
        self._fund_worker = None          # the one fund read of this run (thread), started by the first fund()
        self._fund_value = None           # {'amount', 'currency'} after validation, else None
        self._fund_wait_s = fund_wait_s
        self._pilots_worker = None        # (thread, box): started by the first feed() of the run, never again
        self._pilots_fresh = None         # the value downloaded in this run
        self._pilots_cache = Path(cache_dir if cache_dir is not None else data_dir()) / PILOTS_CACHE
        self._cache = Path(cache_dir if cache_dir is not None else data_dir()) / CACHE_NAME
        self._snapshot = Path(snapshot) if snapshot is not None else SNAPSHOT
        self._open = opener or webbrowser.open
        self._clock = clock or time.monotonic
        self._wait_cap_s = wait_cap_s
        self._lock = threading.Lock()
        self._worker = None               # (thread, box) of the running download; a slow one is reused, not doubled
        self._fresh = None                # (data, clock) of the last download
        self._allowed = {url: name for name, url in LINKS.items()}   # url -> the button (utm_content)

    def _download(self, box):
        try:
            box['data'] = fetch_published(self._get)
        except Exception:  # noqa: BLE001
            box['data'] = None

    def _download_pilots(self, box):
        try:
            value = parse_pilots(self._pilots_get(PILOTS_URL, TIMEOUT_S, PILOTS_MAX_BYTES))
        except Exception:  # noqa: BLE001
            value = None
        if value is not None:
            with self._lock:
                self._pilots_fresh = value
            try:
                write_pilots(self._pilots_cache, value)
            except Exception:  # noqa: BLE001
                pass
        box['done'] = True

    def _start_pilots(self):
        """The one pilots read of this run: started by the first feed() (the Community screen is shown), never at
        startup, never twice (a failed read is not repeated)."""
        with self._lock:
            if self._pilots_worker is not None or self._pilots_get is None:
                return
            box = {}
            th = threading.Thread(target=self._download_pilots, args=(box,), name='ggl-community-pilots', daemon=True)
            self._pilots_worker = (th, box)
        th.start()

    def _pilots(self, wait_s):
        """{pilots, day, tiers, next, source: 'published'|'cache'} or None (nothing valid ever: the block is hidden)."""
        with self._lock:
            worker = self._pilots_worker
        if worker is not None and worker[0].is_alive():
            worker[0].join(max(0.0, wait_s))
        with self._lock:
            fresh = self._pilots_fresh
        if fresh is not None:
            return dict(fresh, source='published')
        cached = read_pilots(self._pilots_cache)
        return dict(cached, source='cache') if cached is not None else None

    def feed(self):
        deadline = time.monotonic() + self._wait_cap_s
        self._start_pilots()                  # in parallel with the board's download, under the same capped wait
        r = self._feed()
        r['pilots'] = self._pilots(deadline - time.monotonic())
        # the read is still running after the capped wait (first run, a slow site): the screen asks once more, so a
        # late value is shown in this run, not only saved for the next one (review l4 m3)
        with self._lock:
            worker = self._pilots_worker
        r['pilots_pending'] = worker is not None and worker[0].is_alive()
        return r

    def ecosystem(self):
        """The "Our projects for DJI goggles" list (issue #288): ecosystem.json from the update-feed branch, fetched
        like community.json, else the bundled copy. The project and join links are registered for open() (gui/links.py
        tags the ones on our hosts). ok(projects=[{id, name, status, line, url, ...}], updated=str, about=str,
        source='published'|'snapshot'|'none')."""
        from gui import ecosystem as eco
        data, source = None, 'none'
        try:
            data = eco.fetch_published(self._get, js.ECOSYSTEM_FEED_URLS)
            if data is not None:
                source = 'published'
        except Exception:  # noqa: BLE001
            data = None
        if data is None:
            data = eco.read_file(eco.ECOSYSTEM_SNAPSHOT)
            if data is not None:
                source = 'snapshot'
        projects = data['projects'] if data else []
        with self._lock:
            for p in projects:
                if p.get('url'):
                    self._allowed.setdefault(p['url'], 'eco_' + p['id'])
                j = p.get('join')
                if j and j.get('url'):
                    self._allowed.setdefault(j['url'], 'eco_join_' + p['id'])
        return js.ok(projects=projects, updated=(data or {}).get('updated', ''),
                     about=(data or {}).get('about', ''), source=source)

    def _feed(self):
        with self._lock:
            fresh = self._fresh if self._fresh is not None and self._clock() - self._fresh[1] < TTL_S else None
            if fresh is None and self._worker is None:
                box = {}
                th = threading.Thread(target=self._download, args=(box,), name='ggl-community-feed', daemon=True)
                self._worker = (th, box)
                th.start()
            th, box = self._worker if fresh is None else (None, None)
        if fresh is not None:                       # _show takes the lock itself: never call it holding the lock
            return self._show(fresh[0], 'published')
        th.join(self._wait_cap_s)
        done = not th.is_alive()
        with self._lock:
            if done and self._worker is not None and self._worker[0] is th:
                self._worker = None
        data = box.get('data') if done else None
        if data is not None:
            with self._lock:
                self._fresh = (data, self._clock())
            try:
                write_cache(self._cache, data)
            except Exception:  # noqa: BLE001
                pass
            return self._show(data, 'published')
        for source, path in (('cache', self._cache), ('snapshot', self._snapshot)):
            data = read_file(path)
            if data is not None:
                return self._show(data, source)
        return self._show(None, 'none')

    def _show(self, data, source):
        author, board, everyone, join = view(data)
        # Every link the screen may open, with the button it sits on: a link to our own sites opens with UTM
        # campaign 'community' and that button as utm_content (gui/links.py); other hosts open unchanged.
        allowed = {url: name for name, url in LINKS.items()}
        allowed.setdefault(author['url'], 'author')
        for p in everyone:
            allowed.setdefault(p['url'], 'person')
        for p in (data or {}).get('people', []):
            for e in p['latest']:
                allowed.setdefault(e['link'], 'board')
        for j in join:
            allowed.setdefault(j['link'], 'join_' + j['action'])
        allowed.pop('', None)
        with self._lock:
            # the ecosystem links (issue #288, registered by ecosystem()) survive a rebuild of the community links:
            # feed() may run again (the late pilots read) after the project list was shown
            keep = {u: n for u, n in self._allowed.items() if n.startswith('eco_')}
            keep.update(allowed)
            self._allowed = keep
        return js.ok(source=source, generated=(data or {}).get('generated', ''), author=author, board=board,
                     everyone=everyone, join=join, links=dict(LINKS))

    def _download_fund(self):
        try:
            value = parse_fund(self._fund_get(FUND_STATUS_URL, TIMEOUT_S, FUND_MAX_BYTES))
        except Exception:  # noqa: BLE001
            value = None
        with self._lock:
            self._fund_value = value

    def _use_argv(self, argv):
        """gui/host.py build: the window's options (`--no-update-check` stops the fund read). Not for the page."""
        self._argv = tuple(str(a) for a in (argv or ()))

    def _fund_allowed(self):
        try:
            return bool(self._fund_on())
        except Exception:  # noqa: BLE001 - any doubt = no read
            return False

    def fund(self):
        # lead 39 (F4): the page asks only when the person opens Community or presses Support the project; no read
        # while the About statistics switch is off or with --no-update-check (fund_allowed), checked before the one
        # read of the run starts
        with self._lock:
            started = self._fund_worker is not None
        if not started and not self._fund_allowed():
            return js.ok(balance=None, pending=False)
        start = False
        with self._lock:
            if self._fund_worker is None and self._fund_get is not None:
                self._fund_worker = threading.Thread(target=self._download_fund, name='ggl-fund', daemon=True)
                start = True
            th = self._fund_worker
        if start:
            th.start()
        if th is not None and th.is_alive():
            th.join(max(0.0, self._fund_wait_s))
        with self._lock:
            value = dict(self._fund_value) if self._fund_value else None
        return js.ok(balance=value, pending=th is not None and th.is_alive())

    def support(self, where):
        if where not in js.FUND_WHERE:
            return js.fail('unknown', tr('py.link.unknown', UNKNOWN_TEXT))
        url = FUND_URL                        # not our site: gui/links.py adds nothing, and nothing else changes it
        try:
            opened = self._open(url)
        except Exception:  # noqa: BLE001
            opened = False
        if opened is False:
            return js.fail('no_browser', tr('py.community.no_browser', NO_BROWSER_TEXT, url=url))
        return js.ok(url=url)

    def build_with_us(self, problem):
        # 1.6.8: `building` = the Being built now list (opened through open()); 1.7.1: the Analog FPV panel's doors
        # (`analog`, `analog_media`) are gone (spec A5)
        return js.ok(links={k: LINKS[k] for k in BUILD_DOORS}, building={k: LINKS[k] for k in BUILDING_DOORS},
                     recv={k: LINKS[k] for k in RECV_DOORS}, discord=LINKS['discord'],
                     prompt=build_prompt(utm.program_version(), problem), version=utm.program_version())

    def open(self, url):
        with self._lock:
            button = self._allowed.get(url) if isinstance(url, str) else None
        if button is None:
            return js.fail('unknown', tr('py.link.unknown', UNKNOWN_TEXT))
        url = utm.tag(url, CAMPAIGN, button)
        try:
            opened = self._open(url)
        except Exception:  # noqa: BLE001
            opened = False
        if opened is False:
            return js.fail('no_browser', tr('py.community.no_browser', NO_BROWSER_TEXT, url=url))
        return js.ok(url=url)
