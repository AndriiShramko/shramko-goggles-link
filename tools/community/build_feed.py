"""Build community.json for the Community tab (train GUI, lane D) and write the snapshot bundled in the build.

Input: CONTRIBUTORS.md (sections -> kinds; PR / issue numbers and commits -> links; the date of each line from the
`<!-- 2026-12-04 -->` at its end, else from `git blame`; kinds may follow the date: `<!-- 2026-12-04 code goggles_test -->`) + optional docs/community/extras.json (public reviews; sending a link is not a contribution:
{"schema": 1, "items": [{"name", "login", "link", "date", "kind", "what"}]}). Output: schema 1 of
docs/wip/train-gui/lane-d.md, validated by gui/community.validate, deterministic (same input -> same bytes, sorted).

1.7.0: every person gets the tier of the code ladder (gui/community.tier_of: First PR 1, Builder 3+, Core 10+ merged
code lines; Supporter = help without code); the lead names an Area lead or a Core person with a mark anywhere on one of
that person's lines, `<!-- tier: area-lead mac -->` / `<!-- tier: core -->`. The feed carries `tier` and `area`;
CONTRIBUTORS.md gets the section "Code ladder" (between `<!-- ladder` and `<!-- /ladder -->`) written from the same data.

    python tools/community/build_feed.py              # writes gui/ui/community/snapshot.json + the ladder section
    python tools/community/build_feed.py --out F      # writes F only
    python tools/community/build_feed.py --check      # exit 1 when the snapshot or the ladder differs from a fresh build

Reads only local files and the local git history; no network.
"""
import argparse
import datetime
import json
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gui import community as cm  # noqa: E402
from gui import jsapi as js  # noqa: E402

CONTRIB = ROOT / 'CONTRIBUTORS.md'
EXTRAS = ROOT / 'docs' / 'community' / 'extras.json'
ECOSYSTEM_SRC = ROOT / 'tools' / 'community' / 'ecosystem.json'   # issue #288: the kept copy of the mobile repo's ui/ecosystem.json
SNAPSHOT = cm.SNAPSHOT
REPO = cm.REPO

# CONTRIBUTORS.md section title (lower case, from the start) -> kind; None = not counted (the maintainer is the
# author card; "In progress" has not landed yet).
SECTIONS = ((r'maintainer', None), (r'code on main', 'code'), (r'in the .*release', 'code'),
            (r'translations', 'translation'), (r'in progress', None), (r'on the way', None),
            (r'testing and reports', 'bug_report'))
PERSON = re.compile(r'\[@([A-Za-z0-9-]+)\]\(https://github\.com/[A-Za-z0-9-]+/?\)')
NAMED = re.compile(r'^-\s+(?:\*\*)?([^\[\]()*@]+?)(?:\*\*)?\s+\(\[@([A-Za-z0-9-]+)\]')
# The end of a line: the true date of the contribution and, optionally, what it counts for. A rewritten text keeps
# its date this way; `git blame` would date the whole list to the day of the rewrite (the honor board of the week).
MARK = re.compile(r'\s*<!--\s*(\d{4}-\d{2}-\d{2})((?:\s+[a-z_]+)*)\s*-->\s*$')
SEP = re.compile(r' [-–—] ')
LIVE = re.compile(r'\b(?:tested live|ran it\b[^.;]*\blive|live runs?)\b', re.I)
EXTRA_WHAT = {'review': 'A review'}
TIER_MARK = re.compile(r'\s*<!--\s*tier:([^>]*?)-->')
LADDER_BEGIN = '<!-- ladder: written by tools/community/build_feed.py from the lines below; edit those lines, not this ' \
               'section. A tier the maintainer names: an HTML comment "tier: area-lead mac" or "tier: core" at the end ' \
               'of one of the person\'s lines -->'
LADDER_END = '<!-- /ladder -->'
LADDER_INTRO = ("By each person's own merged code contributions (the lines under \"Code on main\"): **First PR** (1), "
                "**Builder** (3 or more), **Area lead** (leads a part of the project, named by the maintainer), **Core** "
                "(10 or more, or named by the maintainer for a large part). Help without code (tests on your own "
                "goggles, translations, bug reports with logs, reviews, help) is **Supporter**. Nobody is ranked: "
                "names are in alphabetical order. The program's Community screen shows the same ladder.")

JOIN = [
    {'action': 'Test on your goggles', 'screen': 'report', 'link': '',
     'how': 'Run it on your goggles, then send what happened from this window: Report a problem.'},
    {'action': 'Try analog FPV in your goggles',
     'link': 'https://github.com/AndriiShramko/shramko-analog-fpv-link#try-it-and-test-it',
     'how': 'Goggles 3 on 01.00.1400 and an NTSC analog camera: run the bench alpha and tell us what you saw.'},
    {'action': 'Build the phone apps',
     'link': 'https://github.com/AndriiShramko/shramko-goggles-link-mobile/issues/1',
     'how': 'Your Android or iPhone screen in DJI goggles: a prototype that does not stream yet. Pick a task; '
            'no code needed if your AI agent does it.'},
    {'action': 'Translate', 'link': REPO + '/tree/main/docs/i18n',
     'how': 'Translate the README into your language.'},
    {'action': 'Report a bug', 'link': REPO + '/issues/new/choose',
     'how': 'Open an issue and attach the log the program saved.'},
    {'action': 'Write or film a review', 'link': REPO + '/discussions',
     'how': 'Post it anywhere public and share the link in Discussions.'},
    {'action': 'Help someone', 'link': REPO + '/discussions',
     'how': 'Answer questions in GitHub Discussions or in Discord chats about the project.'},
]


def section_kind(title):
    t = title.strip().lower()
    for pat, kind in SECTIONS:
        if re.match(pat, t):
            return kind
    return None


def line_kinds(section, text):
    """Kinds one CONTRIBUTORS.md line counts for (the first is the board entry's kind)."""
    w = text.lower()
    if section == 'translation':
        return ['translation']
    if section == 'bug_report':
        if re.search(r'\blogs?\b', w):
            return ['bug_report']
        if re.search(r'\bworks\b|\bon firmware\b|\btested\b', w):
            return ['goggles_test']
        return ['bug_report']
    if w.startswith('tested'):
        return ['goggles_test']
    if re.match(r'(?:the )?(?:\S+ )?(?:report|logs)\b', w):
        return ['bug_report']
    return ['code', 'goggles_test'] if LIVE.search(text) else ['code']


def summary(text):
    """The first clause of a line's description, without markdown."""
    s = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text).replace('`', '').replace('**', '')
    s = re.sub(r'\s*\([^()]*\)', '', s)                     # parentheticals: PR numbers, commits, asides
    head, sep, rest = s.partition(': ')
    if sep and (len(head.split()) == 1 or head.lower() == 'code'):
        s = rest                                            # "code: the ...", "`mac/README.md`: the note ..."
    cut = len(s)
    for mark in (': ', '; ', ', and ', '. '):
        j = s.find(mark)
        if 0 < j < cut:
            cut = j
    s = s[:cut].strip().rstrip('.,;:')
    return s[:1].upper() + s[1:]


def link_for(text, login):
    m = re.search(r'(?:PR|pull request)\s+#(\d+)', text)
    if m:
        return '%s/pull/%s' % (REPO, m.group(1))
    m = re.search(r'(?<![\w/])#(\d+)\b', text)
    if m:
        return '%s/issues/%s' % (REPO, m.group(1))
    m = re.search(r'`([0-9a-f]{7,40})`', text)
    if m:
        return '%s/commit/%s' % (REPO, m.group(1))
    return 'https://github.com/' + login


def split_tier(no, line):
    """(the line without its tier mark, (tier, area) or None). A mark is `<!-- tier: area-lead <area> -->` or
    `<!-- tier: core [<area>] -->` (area: a-z, 0-9, '-'); anything else, or two marks on a line, is an error."""
    found = TIER_MARK.findall(line)
    if not found:
        return line, None
    words = found[0].split()
    ok = len(found) == 1 and words and words[0] in cm.MARK_TIERS and len(words) <= 2 \
        and (len(words) == 2 or words[0] == 'core') and all(cm.clean_area(w) == w for w in words[1:])
    if not ok:
        raise ValueError('CONTRIBUTORS.md line %d: a tier mark is <!-- tier: area-lead <area> --> or '
                         '<!-- tier: core [<area>] --> (area: lower case letters, digits, -)' % no)
    return TIER_MARK.sub('', line, count=1), (words[0], words[1] if len(words) == 2 else '')


def tier_marks(text):
    """{login: (tier, area)} of the lead's marks. A mark sits on a counted line of exactly one person; two different
    marks for one person are an error."""
    marks, kind = {}, None
    for no, line in enumerate(text.splitlines(), 1):
        m = re.match(r'^##\s+(.*)', line)
        if m:
            kind = section_kind(m.group(1))
            continue
        if not TIER_MARK.search(line):
            continue
        rest, mark = split_tier(no, line)
        sep = SEP.search(rest)
        logins = list(dict.fromkeys(PERSON.findall(rest[:sep.start()] if sep else '')))
        if kind is None or not line.startswith('- ') or len(logins) != 1:
            raise ValueError('CONTRIBUTORS.md line %d: a tier mark goes on a counted line of exactly one person' % no)
        key = logins[0].casefold()
        if marks.get(key, mark) != mark:
            raise ValueError('CONTRIBUTORS.md line %d: a second, different tier mark for @%s' % (no, logins[0]))
        marks[key] = mark
    return marks


def parse_contributors(text):
    """[(line number, date or None, kinds, [login], {login: name}, description)] of the counted lines. A mark with
    an impossible date or an unknown kind is an error, never silently part of the text."""
    out, kind = [], None
    for no, line in enumerate(text.splitlines(), 1):
        m = re.match(r'^##\s+(.*)', line)
        if m:
            kind = section_kind(m.group(1))
            continue
        if kind is None or not line.startswith('- '):
            continue
        line, _tier = split_tier(no, line)
        mark = MARK.search(line)
        date, forced = (mark.group(1), mark.group(2).split()) if mark else (None, [])
        line = line[:mark.start()] if mark else line
        if (date and cm.clean_date(date) != date) or [k for k in forced if k not in js.COMMUNITY_KINDS] \
                or '<!--' in line:
            raise ValueError('CONTRIBUTORS.md line %d: the mark at its end must be <!-- YYYY-MM-DD kind ... -->, '
                             'kinds: %s' % (no, ', '.join(js.COMMUNITY_KINDS)))
        m = SEP.search(line)                      # the first ' - ', ' – ' or ' — ' ends the people part
        if not m:
            continue
        head, tail = line[:m.start()], line[m.end():]
        if 'listed under' in tail:
            continue
        logins = list(dict.fromkeys(PERSON.findall(head)))
        if not logins:
            continue
        named = NAMED.match(line)
        names = {named.group(2): named.group(1).strip()} if named else {}
        out.append((no, date, forced or line_kinds(kind, tail), logins, names, tail))
    return out


def blame_dates(path=CONTRIB, root=ROOT):
    """{line number: 'YYYY-MM-DD'} from `git blame` (committer date, UTC); uncommitted lines are left out."""
    try:
        out = subprocess.run(['git', '-C', str(root), 'blame', '--line-porcelain', '--', str(Path(path).name)],
                             capture_output=True, text=True, encoding='utf-8', check=True).stdout
    except Exception:  # noqa: BLE001
        return {}
    dates, sha, no, ctime = {}, None, None, None
    for line in out.splitlines():
        m = re.match(r'^([0-9a-f]{40}) \d+ (\d+)', line)
        if m:
            sha, no, ctime = m.group(1), int(m.group(2)), None
        elif line.startswith('committer-time '):
            ctime = int(line.split()[1])
        elif line.startswith('\t') and no is not None:
            if sha and set(sha) != {'0'} and ctime is not None:
                dates[no] = datetime.datetime.fromtimestamp(ctime, datetime.timezone.utc).date().isoformat()
            no = None
    return dates


def head_date(root=ROOT):
    try:
        t = subprocess.run(['git', '-C', str(root), 'log', '-1', '--format=%ct'], capture_output=True, text=True,
                           check=True).stdout.strip()
        return datetime.datetime.fromtimestamp(int(t), datetime.timezone.utc).date().isoformat()
    except Exception:  # noqa: BLE001
        return '2026-01-01'


def build(contrib_text, extras=None, dates=None, fallback='2026-01-01', generated=None):
    """The community.json data (a dict) of the inputs; pure. `generated` = the day the feed is built (the weekly
    rebuild passes today, a release passes its date): the window's honor board shows the 7 days ending there, so a
    quiet week shows 'Nobody yet this week'. None (tests, --check): the newest contribution date."""
    dates = dates or {}
    people = {}

    def person(login, name, url):
        key = (login or name).casefold()
        p = people.setdefault(key, {'login': login, 'name': name or login, 'url': url, 'what': '',
                                    'kinds': {k: 0 for k in js.COMMUNITY_KINDS}, 'latest': []})
        if name and p['name'] == p['login']:
            p['name'] = name
        return p

    for no, date, kinds, logins, names, tail in parse_contributors(contrib_text):
        date, what = date or dates.get(no) or fallback, cm.clean_text(summary(tail), cm.CAPS['what'])
        for login in logins:
            p = person(login, cm.clean_text(names.get(login, ''), cm.CAPS['name']), 'https://github.com/' + login)
            for k in kinds:
                p['kinds'][k] += 1
            p['what'] = p['what'] or what          # the person's first line: their row in 'Everyone who helped'
            p['latest'].append({'date': date, 'kind': kinds[0], 'what': what, 'link': link_for(tail, login)})
    hosts = set()
    for item in (extras or {}).get('items', []) if isinstance(extras, dict) else []:
        if not isinstance(item, dict) or item.get('kind') not in js.COMMUNITY_KINDS:
            continue
        link = item.get('link') if isinstance(item.get('link'), str) else ''
        host = (urllib.parse.urlsplit(link).hostname or '') if link else ''
        known = next((h for h in cm.KNOWN_REVIEW_HOSTS if host == h or host.endswith('.' + h)), None)
        link = cm.clean_url(link, (known,) if known else ())
        if known and link:
            hosts.add(known)
        login, name = cm.clean_login(item.get('login')), cm.clean_text(item.get('name'), cm.CAPS['name'])
        date = cm.clean_date(item.get('date'))
        if not (login or name) or not date:
            continue
        p = person(login, name, ('https://github.com/' + login) if login else link)
        p['kinds'][item['kind']] += 1
        what = cm.clean_text(item.get('what'), cm.CAPS['what']) or EXTRA_WHAT.get(item['kind'], 'Help')
        p['latest'].append({'date': date, 'kind': item['kind'], 'what': what, 'link': link})
    marks = tier_marks(contrib_text)
    for key, p in people.items():
        tier, area = marks.get(key, ('', ''))
        p['tier'] = cm.tier_of(p['kinds']['code'], sum(p['kinds'].values()), tier)
        p['area'] = area if p['tier'] in cm.MARK_TIERS else ''
        p['latest'].sort(key=lambda e: (e['kind'], e['what'], e['link']))
        p['latest'].sort(key=lambda e: e['date'], reverse=True)
        p['latest'] = p['latest'][:cm.MAX_LATEST]
    ordered = sorted(people.values(), key=lambda p: (p['name'].casefold(), p['login'].casefold()))
    all_dates = [e['date'] for p in ordered for e in p['latest']]
    return {'schema': 1, 'generated': generated or (max(all_dates) if all_dates else fallback), 'author': dict(cm.AUTHOR),
            'review_hosts': sorted(hosts), 'people': ordered, 'join': [dict(j) for j in JOIN]}


def ladder(data):
    """The "Code ladder" section of CONTRIBUTORS.md (markdown, ends with a newline) from built data: one line per
    tier, top first, people alphabetical by login; a marked area in brackets. No counts, no places."""
    groups = {t: [] for t, _ in cm.TIERS}
    for p in sorted(data['people'], key=lambda p: (p['login'] or p['name']).casefold()):
        if p.get('tier') not in groups:
            continue
        who = '[@%s](https://github.com/%s)' % (p['login'], p['login']) if p['login'] else p['name']
        groups[p['tier']].append(who + (' (%s)' % cm.area_name(p['area']) if p.get('area') else ''))
    rows = ['- **%s**: %s' % (label, ', '.join(groups[t]) if groups[t] else 'nobody named yet') for t, label in cm.TIERS]
    return '\n'.join(['## Code ladder', '', LADDER_BEGIN, LADDER_INTRO, ''] + rows + [LADDER_END]) + '\n'


def with_ladder(text, section):
    """`text` of CONTRIBUTORS.md with `section` in place of the old one, else put before "## Maintainer"."""
    begin = text.find('## Code ladder\n')
    if begin >= 0:
        end = text.find(LADDER_END, begin)
        if end < 0:
            raise SystemExit('build_feed: CONTRIBUTORS.md has "## Code ladder" but not its end line %s; put that line '
                             'back after the ladder lines (or delete the whole section) and run again' % LADDER_END)
        end += len(LADDER_END) + 1
        return text[:begin] + section + text[end:]
    at = text.find('## Maintainer')
    if at < 0:
        raise SystemExit('build_feed: CONTRIBUTORS.md has no "## Maintainer" heading; the code ladder section is put '
                         'right before it, so put the heading back and run again')
    return text[:at] + section + '\n' + text[at:]


def build_repo(contrib=CONTRIB, extras_path=EXTRAS, root=ROOT, generated=None, data_out=None):
    """The bytes of community.json from the repo's files (`data_out`: a dict that gets the built data)."""
    extras = json.loads(Path(extras_path).read_text(encoding='utf-8')) if Path(extras_path).is_file() else None
    data = build(Path(contrib).read_text(encoding='utf-8'), extras, blame_dates(contrib, root), head_date(root), generated)
    clean = cm.validate(data)
    if clean != data:
        raise SystemExit('build_feed: the built data does not survive community.validate unchanged')
    if data_out is not None:
        data_out.update(data)
    return cm.dump(data)


def ecosystem_body(src=ECOSYSTEM_SRC):
    """The bytes of ecosystem.json (issue #288): the kept copy of the mobile repo's ui/ecosystem.json, validated by
    gui.ecosystem.validate and re-dumped in the canonical form. A copy that does not survive validation is an error,
    never silently published."""
    from gui import ecosystem as eco
    data = eco.parse(Path(src).read_bytes())
    if data is None:
        raise SystemExit('build_feed: %s does not survive gui.ecosystem.validate; fix the copy and run again' % src)
    return eco.dump(data)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', default=None, help='write only this file (default: the snapshot and the ladder '
                    'section of CONTRIBUTORS.md)')
    ap.add_argument('--ecosystem-out', default=None,
                    help='write only ecosystem.json (issue #288: the validated tools/community/ecosystem.json copy) '
                         'to this file and exit')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--date', default=None, help='YYYY-MM-DD the feed is built (weekly rebuild: today UTC; '
                    'release: its date); without it the newest contribution date')
    a = ap.parse_args(argv)
    if a.date is not None and cm.clean_date(a.date) != a.date:
        ap.error('--date must be YYYY-MM-DD')
    if a.ecosystem_out is not None:
        body = ecosystem_body()
        out = Path(a.ecosystem_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)
        print('wrote %s: %d projects, %d bytes' % (out, len(json.loads(body)['projects']), len(body)))
        return 0
    data = {}
    body = build_repo(generated=a.date, data_out=data)
    out = Path(a.out or SNAPSHOT)
    text = CONTRIB.read_text(encoding='utf-8') if a.out is None else None
    fresh_text = with_ladder(text, ladder(data)) if text is not None else None
    if a.check:
        def content(b):          # the build day is not content: a snapshot built with --date still checks
            d = json.loads(b)
            d.pop('generated', None)
            return d
        same = out.is_file() and content(out.read_bytes()) == content(body)
        print('snapshot up to date' if same else 'snapshot differs from a fresh build')
        if fresh_text is not None and fresh_text != text:
            print('the Code ladder section of CONTRIBUTORS.md differs from a fresh build')
            same = False
        return 0 if same else 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(body)
    print('wrote %s: %d people, %d bytes' % (out, len(json.loads(body)['people']), len(body)))
    if fresh_text is not None and fresh_text != text:
        CONTRIB.write_bytes(fresh_text.encode('utf-8'))
        print('wrote the Code ladder section of %s' % CONTRIB.name)
    return 0


if __name__ == '__main__':
    sys.exit(main())
