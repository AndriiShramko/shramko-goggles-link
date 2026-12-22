"""The "Our projects for DJI goggles" list (issue #288): the ecosystem.json feed, validated and read the same way
as community.json. One list of the family's projects (Windows, Mac, Android, iPhone) published on the `update-feed`
branch next to community.json, so a new project reaches an installed program without a new release.

The data is schema-validated (`validate`: unknown fields dropped, strings capped, URLs only https to github.com or
the project's own hosts), the bundled copy (`gui/ui/community/ecosystem.json`, written by tools/community/build_feed.py)
is used when the network is down or the feed is not valid. The format is the mobile prototype's
(AndriiShramko/shramko-goggles-link-mobile `ui/README.md`); each app translates the status and platform codes itself.
Nothing here touches the goggles.
"""
import json
import re
from pathlib import Path

from gui.community import clean_text, clean_url, clean_date

MAX_BYTES = 256 * 1024
ECOSYSTEM_SNAPSHOT = Path(__file__).resolve().parent / 'ui' / 'community' / 'ecosystem.json'
# the project's own hosts in the feed, besides github.com (clean_url always allows github.com)
ECOSYSTEM_HOSTS = ('flyreelstudio.eu', 'discord.gg')
# the status and platform codes of the format; each app translates them (status.* / platform.* in i18n)
STATUS_CODES = ('released', 'beta', 'alpha', 'experimental', 'community', 'in_development', 'research',
                'prototype', 'not_supported', 'open')
PLATFORM_IDS = ('windows', 'mac', 'linux', 'android', 'iphone', 'goggles3', 'web')
LANG_RE = re.compile(r'[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*')
LOGIN_RE = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})')
ID_RE = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,39}[a-z0-9])?')
CAPS = {'name': 80, 'line': 300, 'feature': 160, 'join': 60, 'about': 400, 'url': 300, 'author': 40}
MAX_PROJECTS, MAX_LANGS, MAX_FEATURES, MAX_PLATFORMS = 50, 12, 12, 8


def _langs(v, cap):
    """The {language: text} of a per-language field, `en` required; other language keys are kept (capped), anything
    else is dropped. A bare string is read as English."""
    if isinstance(v, str):
        v = {'en': v}
    if not isinstance(v, dict):
        return {}
    out = {}
    for k, text in list(v.items())[:MAX_LANGS]:
        if isinstance(k, str) and LANG_RE.fullmatch(k):
            t = clean_text(text, cap)
            if t:
                out[k] = t
    return out or None


def _name(v):
    """The project name: a string, or a {language: text} dict (en required)."""
    if isinstance(v, str):
        return clean_text(v, CAPS['name']) or None
    return _langs(v, CAPS['name'])


def _status(v):
    return v if isinstance(v, str) and v in STATUS_CODES else None


def validate(data):
    """The cleaned schema-1 ecosystem data, or None when it is not ecosystem data at all (then the next source).
    Unknown fields are dropped; a project without an id, a name or an English line is skipped."""
    if not isinstance(data, dict) or data.get('schema') != 1 or not isinstance(data.get('projects'), list):
        return None
    projects = []
    for p in data['projects'][:MAX_PROJECTS]:
        if not isinstance(p, dict):
            continue
        pid = p.get('id')
        if not (isinstance(pid, str) and ID_RE.fullmatch(pid)):
            continue
        name = _name(p.get('name'))
        line = _langs(p.get('line'), CAPS['line'])
        if not name or not line or 'en' not in line:
            continue
        status = _status(p.get('status'))
        if not status:
            continue
        raw_url = p.get('url')
        url = clean_url(raw_url, ECOSYSTEM_HOSTS)
        if raw_url and not url:
            continue                      # a url that is not https to an allowed host: a planted bad entry, dropped whole
        item = {'id': pid, 'name': name, 'status': status, 'line': line, 'url': url}
        platforms = []
        for pl in (p.get('platforms') if isinstance(p.get('platforms'), list) else [])[:MAX_PLATFORMS]:
            if not isinstance(pl, dict):
                continue
            plid, plstatus = pl.get('id'), _status(pl.get('status'))
            if isinstance(plid, str) and plid in PLATFORM_IDS and plstatus:
                platforms.append({'id': plid, 'status': plstatus})
        if platforms:
            item['platforms'] = platforms
        features = [f for f in (_langs(x, CAPS['feature']) for x in
                                (p.get('features') if isinstance(p.get('features'), list) else [])[:MAX_FEATURES]) if f]
        if features:
            item['features'] = features
        join = p.get('join') if isinstance(p.get('join'), dict) else {}
        join_url, join_text = clean_url(join.get('url'), ECOSYSTEM_HOSTS), _langs(join.get('text'), CAPS['join'])
        if join_url and join_text and 'en' in join_text:
            item['join'] = {'url': join_url, 'text': join_text}
        author = p.get('author')
        if isinstance(author, str) and LOGIN_RE.fullmatch(author):
            item['author'] = author
        if p.get('self') is True:
            item['self'] = True
        projects.append(item)
    if not projects:
        return None
    about = clean_text(data.get('about'), CAPS['about'])
    return {'schema': 1, 'updated': clean_date(data.get('updated')), 'about': about, 'projects': projects}


def dump(data):
    """The bytes of an ecosystem.json: same data -> same bytes (sorted keys, UTF-8, one trailing newline)."""
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + '\n').encode('utf-8')


def parse(body):
    """Validated data from the bytes of an ecosystem.json, or None."""
    if not isinstance(body, (bytes, bytearray)) or len(body) > MAX_BYTES:
        return None
    try:
        return validate(json.loads(bytes(body).decode('utf-8')))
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


TIMEOUT_S = 3.0                       # per source, like the community feed


def fetch_published(get, urls):
    """The first valid data of `urls` in order, or None. `get` is the community http_get (url, timeout, cap)."""
    for url in urls:
        try:
            data = parse(get(url, TIMEOUT_S, MAX_BYTES))
        except Exception:  # noqa: BLE001
            data = None
        if data is not None:
            return data
    return None
