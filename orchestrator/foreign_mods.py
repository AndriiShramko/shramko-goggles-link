# SPDX-License-Identifier: AGPL-3.0-or-later
"""Other programs' mods on the Goggles 3: see them, name them, say how to remove them (lane 190, stage 1).

One read-only shell command (probe_command), its answer (parse), what it means (classify), one line for the run log and
so for a problem report (report_line), and one plain note per mod (notes). Which programs and which words: the data
file foreign_mods.json; a new vendor is one entry there. Design and sources: docs/wip/190-foreign-mods.md.

It informs, and one program stops a start (wtfos_in_memory: B-001, wtfosG3 left in the goggles' memory). The scan itself
changes nothing a start does:
- the launcher runs it beside the running picture (`beside`), after the first picture is on the display, in its own
  thread, so no start waits for it; after a failed setup, and where the start is refused anyway (Raven), it is waited for;
- it writes nothing on the goggles, and every failure (no answer, too slow, refused, unreadable data file) is one log
  line and today's behaviour;
- SCAN_LIMIT_S bounds it: 5 s. The health read of the same kind (one read-only command, deploy_goggles3.read_health) is
  held to 2 s, this one adds one hash and about ten process look-ups; 5 s is also well under the 90 s after which the
  watchdog on the goggles acts without a sign of the PC. An estimate until it is timed on goggles, not a measurement.

`/data/.natartos_*` and, in the goggles' temporary folder, `natartos*` and `fb_*` are never a sign of natartos: our own
receiver is built from natartos and writes them too. The folder `odji` there names nobody (shared_paths in the data file).

Names: the goggles compare the names in the folders with the known ones themselves and send back only a count of the
others. So no name of a person's file reaches the log or a report, and a name with a line break cannot pose as an answer.
"""
import json
import os
import re
import threading
import time
from pathlib import Path

import receiver_files
from _paths import resource_path

DATA_FILE = 'orchestrator/foreign_mods.json'
SCAN_LIMIT_S = 5
TRIES = 3               # per run of the program: a scan without an answer is tried again at the next picture
MODEL = 'zv902'         # the only goggles whose adb the PC screen uses
GPS = '/vendor/lib64/gps.default.so'
NAME = re.compile(r'[\w.+-]{1,40}\Z')
PATH = re.compile(r'/[\w./+-]{1,80}\Z')
WORD = re.compile(r'[\w./-]{2,40}\Z')
# /vendor of an Android 9 device; what else is there is counted in the log line: a sign of a mod nobody described yet
VENDOR_USUAL = frozenset('''app bin build.prop compatibility_matrix.xml default.prop etc firmware framework lib lib64
lost+found manifest.xml media modem_firmware odm overlay priv-app radio recovery-from-boot.p res sbin ueventd.rc usr
natartos'''.split())
# our own files in /data/local/tmp (deploy_goggles3.OUR_TMP_FILES by their beginnings, the relay of Goggles -> PC)
TMP_OURS = ('eyepiece', 'fb_', 'natartos', 'screencap', 'ggl_', '.ggl_', 'shramko')

# Owner's law (23.12.2026): a person is never asked to type a command. 'file' is a file to open with a double click;
# where a project has only a command line, 'page': its own web page has the way out.
HOW = {'button': 'in {program} press "{button}"', 'file': 'in the {program} folder open "{button}"',
       'page': 'the web page of {program} says how', 'own': 'use the program that installed it'}
INSTALLED = ('{name} is installed on these goggles. It and the PC screen can disturb each other, so it is better to remove '
             'it: {how}. Then switch the goggles off and on.')
RUNNING = ('{name} is running on these goggles. It and the PC screen can disturb each other. Switch the goggles off and on '
           'to end it.')
NOTE_PART = ' on these goggles. It and the PC screen can disturb each other'       # in both notes, in no other line
# H1: today's refusal for a running tinkerglass without its folder is Raven's too (its daemon is also named tgd), and its
# advice, a power cycle, brings Raven back. Same words as gui/stream.py RAVEN_RUNNING_TEXT (a test keeps them equal).
RAVEN_TEXT = ('Raven is running on these goggles, and only one program can use their screen, so the PC screen did not '
              'start. Remove Raven first: on the goggles press "More > Uninstall Raven", or in its web flasher press '
              '"Remove RAVEN". Then switch the goggles off and on and start again.')
# B-001 (report A-20261227-0006): wtfosG3 left in the goggles' memory by another program. The picture came at 90-97
# pictures a second and the goggles dropped the connection after 17, 28 and 29 s, every time; the five other reports with a
# mods line have no wtfosG3 and no drop before 64 s. That is a strong sign, not a proof: nobody has measured what drops it.
# It is not installed there, so a power cycle ends it. Same words as gui/stream.py WTFOS_RUNNING_TEXT (a test keeps them equal).
WTFOS = 'wtfosg3'
ASKED = 'wtfos-power-cycle.txt'     # in the program's data folder: the power-on in which a start was stopped (wtfos_in_memory)
ASKED_S = 24 * 3600     # so a program that starts by itself in a way nobody knows costs one power cycle a day, never the picture
VENDOR_PLAIN = 8        # names in /vendor the usual list lacks, on all nine goggles whose scan we have (reports and ours)
DEFAULT_PROP = '/vendor/default.prop'     # wtfosG3 / ThirdParty can name its start file there (tinkerglass other-mods.ts)
WTFOS_TEXT = ('wtfosG3 / ThirdParty is still running on these goggles, and it can cut the connection after some seconds, '
              'so the PC screen did not start. Switch the goggles off and on, do not start the other program again, '
              'then press Start.')

_data = None


def load(path=None):
    """The data file as a dict, None when it cannot be read or an entry has not the fields the scan needs."""
    global _data
    if path is None and _data is not None:
        return _data
    try:
        with open(path or resource_path(DATA_FILE), encoding='utf-8') as f:
            data = json.load(f)
        for m in data['mods']:
            paths = [*m['installed'], *m['leftovers'], *m.get('ours', ()), *m.get('maps', ()),
                     *filter(None, [m.get('own_mods')])]
            if not (all(map(PATH.match, paths)) and all(map(NAME.match, m['processes']))
                    and all(map(WORD.match, [*m['start'], *m['gps']])) and m['id'] and m['name'] and m['remove']):
                return None
        if not (PATH.match(data['start_command']) and all(map(NAME.match, data['shared_processes']))):
            return None
    except Exception:  # noqa: BLE001 - a missing or broken file: no scan, today's path
        return None
    if path is None:
        _data = data
    return data


def mods_of(data, model=MODEL):
    return [m for m in data['mods'] if model in m['models']]


def _paths(data, model):
    return sorted({p for m in mods_of(data, model) for p in [*m['installed'], *m['leftovers'], *m.get('ours', ())]}
                  | {*data['shared_paths'], data['start_command'], GPS})


def _any(names, more=()):
    """Names as one `grep -E` alternative, nothing in them special; `more` = ready patterns."""
    return '|'.join([*sorted({re.sub(r'[.+]', r'[\g<0>]', n) for n in names}), *more])


def _words(data, model, key):
    return _any(w for m in mods_of(data, model) for w in m.get(key, ()))


def _known_in(folder, data, model):
    """The first name below `folder` of every known path."""
    return {p[len(folder) + 1:].split('/')[0] for p in _paths(data, model) if p.startswith(folder + '/')}


def _count(folder, known):
    """How many names in `folder` are not in the pattern `known`; 'unread' when the folder cannot be listed."""
    return (f'if ls -1 {folder} >/dev/null 2>&1; then ls -1 {folder} 2>/dev/null | grep -c -v -x -E "{known}"; '
            'else echo unread; fi;')


def probe_command(data, model=MODEL):
    """The one read-only command. `ls -d` answers every path in one process and says "Permission denied" for a refusal,
    which `[ -e ]` would call absent. Never `tr` on /proc (deploy_goggles3.WD_STOP says why). This text must not hold the
    words by which deploy_goggles3 finds our own inject loop and watchdog among the shells (a test checks it)."""
    mods = mods_of(data, model)
    names = sorted({p for m in mods for p in m['processes']} | set(data['shared_processes']))
    ours = [p.rsplit('/', 1)[1] for p in receiver_files.FILES if '/mods/' in p]
    maps = _words(data, model, 'maps')
    own = next((m['own_mods'] for m in mods if m.get('own_mods')), None)
    return ' '.join((
        f'echo @paths; ls -1d {" ".join(_paths(data, model))} 2>&1;',
        'echo @vendor;', _count('/vendor', _any(VENDOR_USUAL | _known_in('/vendor', data, model))),
        'echo @tmp;', _count('/data/local/tmp', _any(_known_in('/data/local/tmp', data, model),
                                                     [_any([p]) + '.*' for p in TMP_OURS])),
        f'echo @own; ls -1 {own} 2>/dev/null | grep -c -v -x -E "{_any(ours, [".*[.]tmp"])}";' if own else 'echo @own; echo 0;',
        f'echo @gps; sha256sum {GPS} 2>&1; grep -a -o -E "{_words(data, model, "gps")}" {GPS} 2>/dev/null | sort -u;',
        f'echo @start; grep -a -o -E "{_words(data, model, "start")}" {data["start_command"]} 2>/dev/null | sort -u;',
        f'echo @proc; for n in {" ".join(names)}; do for p in $(pidof $n); do',
        'echo "$n $(readlink /proc/$p/exe 2>/dev/null | head -n 1)"; done; done;',
        'echo @ui; for p in $(pidof dji_glasses); do',
        'echo "ui $p $(grep ^PPid: /proc/$p/status 2>/dev/null | cut -f 2)";',
        f'grep -o -E " ({maps})$" /proc/$p/maps 2>/dev/null | sort -u;' if maps else '',
        'echo "libs $(grep -o -E "/(vendor|data)/.*" /proc/$p/maps 2>/dev/null | sort -u | '
        'grep -c -v -E "^/vendor/(lib|lib64|firmware|etc|natartos)/")"; done;',
        'echo mods_check=done')).replace('  ', ' ')


SECTIONS = ('paths', 'vendor', 'tmp', 'own', 'gps', 'start', 'proc', 'ui')


def parse(text):
    """{section: [lines]} of a complete answer, else None. Each section once and in the probe's order: anything else is not
    an answer of the probe."""
    if not isinstance(text, str) or 'mods_check=done' not in [ln.strip() for ln in text.splitlines()[-3:]]:
        return None
    out, cur, heads = {}, None, []
    for raw in text.splitlines()[:2000]:
        line = raw.strip()
        if re.match(r'@[a-z]+\Z', line):
            heads.append(line[1:])
            cur = out.setdefault(line[1:], [])
        elif cur is not None and line and line != 'mods_check=done':
            cur.append(line)
    return out if tuple(heads) == SECTIONS else None


def _path_answers(lines, paths):
    """{path: 'yes' | 'no' | 'unread'}. A path nobody answered is unread, never 'no'."""
    got = dict.fromkeys(paths, 'unread')
    for ln in lines:
        if ln in got:
            got[ln] = 'yes'
        elif 'No such file' in ln:
            for p in re.findall(r'/[\w./+-]+', ln):
                p = p.rstrip(':')
                if p in got and got[p] != 'yes':
                    got[p] = 'no'
    return got


def _number(lines):
    """The count a section answered, None when it is not one (the folder could not be listed)."""
    return int(lines[0]) if lines and re.match(r'\d{1,6}\Z', lines[0]) else None


def classify(parsed, data, model=MODEL):
    """What the answer means: `mods` [(entry, 'installed' | 'running' | 'leftovers')], and the facts of the log line."""
    got = _path_answers(parsed['paths'], _paths(data, model))
    known = {p for m in mods_of(data, model) for p in m['processes']} | set(data['shared_processes'])
    procs = {ln.split()[0] for ln in parsed['proc']} & known
    maps = {ln for ln in parsed['ui'] if ln.startswith('/')}
    mods = []
    for m in mods_of(data, model):
        if any(got[p] == 'yes' for p in m['installed']) or (m.get('own_mods') and _number(parsed['own'])):
            state = 'installed'
        elif procs & set(m['processes']) or maps & set(m.get('maps', ())):
            state = 'running'
        elif any(got[p] == 'yes' for p in m['leftovers']):
            state = 'leftovers'
        else:
            continue
        mods.append((m, state))
    named = {m['id'] for m, state in mods if state != 'leftovers'}
    mods = [(m, state) for m, state in mods if not named & set(m.get('unless', ()))]
    stock = {h for hashes in data['stock'][GPS]['sha256'].values() for h in hashes}
    digest = next((w for ln in parsed['gps'] for w in ln.split()[:1] if re.match(r'[0-9a-f]{64}\Z', w)), None)
    def words(section, key):             # only words the data file has
        return sorted({w for m in mods_of(data, model) for w in m[key]} & set(parsed[section]))
    uis = [ln.split() for ln in parsed['ui'] if ln.startswith('ui ')]
    libs = [_number(ln.split()[1:]) or 0 for ln in parsed['ui'] if ln.startswith('libs ')]
    tg = [ln.split()[1:] for ln in parsed['proc'] if ln.split()[0] == 'tgd']
    return {'mods': mods, 'paths': got, 'procs': sorted(procs), 'daemons': [''.join(x) for x in tg],
            'gps': 'unread' if digest is None else 'stock' if digest in stock else 'other:' + digest[:12],
            'gps_words': words('gps', 'gps'),
            'start': words('start', 'start') or (
                [] if got[data['start_command']] == 'no' else
                ['unread'] if got[data['start_command']] == 'unread' else ['unknown']),
            'uis': len(uis), 'foreign_libs': sum(libs),
            'vendor': _number(parsed['vendor']), 'tmp': _number(parsed['tmp']),
            'shared': sorted(p.rsplit('/', 1)[1] for p in data['shared_paths'] if got[p] == 'yes'),
            'unread': sum(v == 'unread' for v in got.values()),
            'ours': any(got[p] == 'yes' for m, _s in mods for p in m.get('ours', ()))}


def report_line(res, seconds=None):
    """The one line of the run log (a problem report carries the run log): ids and words from the data file as they are, of
    everything else only how many. No name of a file, no serial, no path of a person, no content of a file."""
    def names(items):
        return ','.join(items) or 'none'

    def count(n):
        return 'unread' if n is None else str(n)
    line = 'mods: %s | start=%s gps=%s%s | screen programs=%s%s | proc=%s | vendor+ %s | tmp+ %s | unread %d' % (
        ', '.join('%s %s' % (m['id'], state) for m, state in res['mods']) or 'none found',
        names(res['start']), res['gps'], '(%s)' % names(res['gps_words']) if res['gps_words'] else '',
        res['uis'] or 'unread', '(%d other libraries)' % res['foreign_libs'] if res['foreign_libs'] else '',
        names(res['procs']), count(res['vendor']), ','.join([*res['shared'], count(res['tmp'])]), res['unread'])
    return line + (' | our analog' if res['ours'] else '') + (' | %.1f s' % seconds if seconds is not None else '')


def how_text(m):
    return '; '.join(HOW[r['kind']].format(**r) for r in m['remove'] if r['kind'] in HOW)


def note_text(m, state):
    return (RUNNING if state == 'running' else INSTALLED).format(name=m['name'], how=how_text(m))


def notes(res):
    """One plain sentence pair per mod that can run. Leftovers and tinkerglass (policy go: it has its own texts) get
    none, and neither does a changed boot library nobody is known for: only the log line says that."""
    return [note_text(m, state) for m, state in (res or {}).get('mods', ())
            if m['policy'] == 'note' and state in ('installed', 'running') and (state == 'running' or how_text(m))]


def note_of(line, data=None):
    """For the window: {'mod', 'name', 'state', 'how': [{kind, program, button}]} when `line` holds one of our notes."""
    if NOTE_PART not in line:
        return None
    for m in (data or load() or {'mods': ()})['mods']:
        for state in ('installed', 'running'):
            if note_text(m, state) in line:
                return {'mod': m['id'], 'name': m['name'], 'state': state,
                        'how': [{k: r.get(k, '') for k in ('kind', 'program', 'button')} for r in m['remove']
                                if r['kind'] in HOW]}
    return None


def scan(adb, log=None, limit=SCAN_LIMIT_S, data=None):
    """Run the probe once and return classify()'s dict, None on any failure. Never raises, never takes longer than
    `limit` + 1 s: the command runs in a worker thread that is left behind when adb itself does not come back."""
    def say(text):
        if log is not None:
            try:
                log(text)
            except Exception:  # noqa: BLE001 - a log must never decide anything
                pass
    began, box = time.monotonic(), {}
    try:
        data = data or load()
        if data is None:
            say('mods: not read (the list foreign_mods.json is missing or damaged)')
            return None
        command = probe_command(data)

        def work():
            try:
                box['out'] = adb.shell(command, timeout=limit)
            except BaseException as e:  # noqa: BLE001 - said below
                box['err'] = '%s: %s' % (type(e).__name__, e)
        th = threading.Thread(target=work, name='ggl-mods-read', daemon=True)
        th.start()
        while th.is_alive() and time.monotonic() - began < limit + 1:
            th.join(0.1)            # short waits: a Stop of the window reaches this thread between them
        parsed = parse(box.get('out'))
        if parsed is None:
            say('mods: not read (%s)' % ('no answer in %d s' % limit if not box else box.get('err', 'the answer is not complete')[:120]))
            return None
        res = classify(parsed, data)
        say(report_line(res, time.monotonic() - began))
        return res
    except Exception as e:  # noqa: BLE001 - today's path
        say('mods: not read (%s)' % type(e).__name__)
        return None


def new_memo():
    """One run of the program: what `beside` and `now` already did."""
    return {'state': None, 'tries': 0, 'notes': (), 'wtfos': False}


def now(adb, say, log, memo):
    """Scan here and say the notes. At most one complete scan and TRIES tries per run. Never raises."""
    if memo['state'] or memo['tries'] >= TRIES:
        return
    memo['state'], memo['tries'] = 'busy', memo['tries'] + 1
    res = scan(adb, log=log)
    memo['state'] = 'done' if res else None
    try:
        memo['notes'] = notes(res)
        memo['wtfos'] = any(m['id'] == WTFOS and state == 'running' for m, state in (res or {}).get('mods', ()))
        for text in memo['notes']:
            say(text)
    except Exception:  # noqa: BLE001 - a note is never a reason to stop
        pass


def beside(adb, say, log, memo):
    """`now` in its own thread: the caller (the first picture) goes on at once."""
    if memo['state'] or memo['tries'] >= TRIES:
        return None
    th = threading.Thread(target=now, args=(adb, say, log, memo), name='ggl-mods', daemon=True)
    th.start()
    return th


def memory_command(m):
    """The short read-only look before a start: does a program of `m` run, is any of its folders there, does the goggles'
    own list of start properties name another start file."""
    return 'echo run=$(pidof %s 2>/dev/null); ls -1d %s 2>&1; echo prop=$(grep -c "ro[.]boot[.]init_rc" %s 2>&1); echo memory_check=done' % (
        ' '.join(m['processes']), ' '.join(m['installed']), DEFAULT_PROP)


def _asked_file():
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'ShramkoGogglesLink' / ASKED


def _asked():
    """The power-on (boot id, or 'unread') a start was stopped in during the last day, else None. A file, because on a Mac and
    in a console every start is a new process. There but not readable: said already, so the start goes on."""
    f = _asked_file()
    try:
        if time.time() - f.stat().st_mtime >= ASKED_S:
            return None
        return f.read_text(encoding='ascii').strip() or 'unread'
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return 'unread'


def _ask(boot):
    """Remember it; False when that is not possible (then no start is stopped: it could not be told from the next one)."""
    try:
        f = _asked_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(boot or 'unread', encoding='ascii')
        return True
    except (OSError, ValueError):
        return False


def wtfos_note():
    """B-135: the note of a running wtfosG3, for a run in which only the look before the picture saw it."""
    return next((note_text(m, 'running') for m in (load() or {'mods': ()})['mods'] if m['id'] == WTFOS), None)


def _again(asked, boot, uptime):
    """B-135: what is known of a second finding within the day, for the log line. Two different ids = another power-on; an
    id that was not read (now, or at the stopped start) says nothing about it."""
    known = boot is not None and asked != 'unread'
    age = '' if uptime is None else 'on for %.0f s' % uptime
    if known:
        return 'again in another power-on' + (' (%s)' % age if age else '')
    return 'again, and it is not known if this is another power-on (its id was not read%s)' % ('; ' + age if age else '')


def wtfos_in_memory(adb, log=None, boot=None, uptime=None, seen=None):
    """B-001: True only when wtfosG3 runs on the goggles and nothing on them can start it again: then a power cycle ends it.

    The short look (every start, about 0.1 s) finds the process, no folder of it and no other start file. Only then the whole
    scan is asked (5 s at most): the goggles' own boot library, no start command, no other program, no new name in /vendor.
    Installed, not running, no answer or any doubt: False, the start goes on as before. `boot` is this power-on's id (/proc
    boot_id): a program that is there again after the power cycle this program asked for is not refused a second time within
    a day, so nobody is shut out for good (_asked; nothing deletes that file early: a program that starts late would be
    refused again in every power-on). `uptime`: seconds this power-on lasts, for the log line only. `seen`: a dict that gets
    'wtfos_seen' = True as soon as the short look finds the process, whatever is decided (B-135). Never raises."""
    def say(text):
        if log is not None:
            log(text)
    try:
        m = next(x for x in load()['mods'] if x['id'] == WTFOS)
        lines = [ln.strip() for ln in adb.shell(memory_command(m), timeout=SCAN_LIMIT_S).splitlines()]
        if not lines or lines[-1] != 'memory_check=done' or not any(re.match(r'run=\d+( \d+)*\Z', ln) for ln in lines):
            return False
        if seen is not None:
            seen['wtfos_seen'] = True
        absent = all('ls: %s: No such file or directory' % p in lines and p not in lines for p in m['installed'])
        if not absent or 'prop=0' not in lines:
            say('mods: %s runs, and it is installed or that could not be read: the start goes on' % m['id'])
            return False
        res = scan(adb, log=log)
        if not res:         # B-135: the goggles went away in the middle of it; nothing was found that starts it
            say('mods: %s runs, and the answer to the whole look is missing or cut off: the start goes on' % m['id'])
            return False
        if [(x['id'], state) for x, state in res['mods']] != [(WTFOS, 'running')] or res['gps'] != 'stock' \
                or res['start'] or res['vendor'] is None or res['vendor'] > VENDOR_PLAIN:     # a library loaded now starts nothing
            say('mods: %s runs, and something on the goggles may start it or could not be read: the start goes on' % m['id'])
            return False
        asked = _asked()
        if asked is not None and (boot is None or asked != boot):     # no id read: asked once, never twice
            say('mods: %s runs %s: the start goes on' % (m['id'], _again(asked, boot, uptime)))
            return False
        if not _ask(boot):
            say('mods: %s runs, and this PC cannot remember a stopped start: the start goes on' % m['id'])
            return False
        say('mods: %s runs only in the memory of this power-on: the start stops' % m['id'])
        return True
    except Exception:  # noqa: BLE001 - today's path
        return False


def raven_runs(adb, log=None):
    """H1, asked only where the start is refused anyway: True when Raven is installed and the running tgd is not known
    to be another program's."""
    res = scan(adb, log=log)
    if not res or not any(m['id'] == 'raven' and state == 'installed' for m, state in res['mods']):
        return False
    exes = [e for e in res['daemons'] if e]
    return not exes or any(e.startswith('/vendor/raven') for e in exes)
