# SPDX-License-Identifier: AGPL-3.0-or-later
"""Goggles 3 with tinkerglass' Analog FPV installed (Permanent mode): read-only detection and refusals.

Design: docs/wip/train-plan/171-analog-coexist.md (sections 2 and 3, Code plan stage C1). Stage C1 ships refusals
only: every state with tinkerglass present is a refusal with zero writes (`TgRefused`), except `today_e` (no live
session, SELinux enforcing: today's path under rule E), `today_p` (the same beside a permissive SELinux, B-051) and
`owner_tg` (our own marker for this power-on). The handover through `tgd stop` (state `C`) is stage C2 (`tg_stop_cmd`, `handover`, `after_stop`, `end_lines` at the
end of this file); until `deploy` calls them, `C` is refused with text B0.

Everything here that touches the goggles is a read: `cat`, `ls`, `stat`, `getprop`, `pidof`, /proc, `sha256sum`
(TG_STATE), and `tgd status` once per run and only beside a live session (rule R). `VENDOR_RW` is the one command
with a write: the remount of /vendor behind the /vendor lock check (rule V).

The analog lock (rule L) is shared with the analog package's command line (`analog_cli.py`): a directory with a file
`owner`; their takeover parses `analog <token> <token>, pid <P>, ` from its first 90 characters.
"""
import contextlib
import datetime
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

TG_ROOT = '/vendor/tinkerglass'
TGD = TG_ROOT + '/current/bin/tgd'
TG_DATA = '/data/tinkerglass'
MARKER = '/data/local/tmp/natartos_tg_paused'     # written by stage C2 only (rule S); read here
WD_SCRIPT = '/data/local/tmp/natartos_watchdog.sh'
# adversary final 1 (major): the boot mode, as tinkerglass reads it (tg_contract.h:17, normal = "0", boot.c:95-105); a
# charger boot (1) never gets a write from this program (dg3 coexist_gate, deploy and --uninstall)
BOOTMODE_PATH = '/sys/devices/platform/soc/soc:bootmode/bootmode'
EARLY_S = 180.0         # B2b: uptime below this is early in a boot
FRESH_S = 6.0           # T5b: state=viewing at most this old (tinkerglass' STALE_MS, written every 3 s)
DUE_UI_S = 10.0         # analog due: T3's UI younger than this (the resume runs ~5 s after a UI start)
CLK_TCK = 100           # /proc/<pid>/stat field 22 is in clock ticks; 100 on these kernels (not read live)

# One read-only shell command, T1-T10, ending with tg_check=done. Every line is key=value.
TG_STATE = ' '.join((
    f'D={TG_DATA}; T={TG_ROOT};',
    'if [ -x $T/current/bin/tgd ]; then echo t1=1; else echo t1=0; fi;',
    'if [ -e $T ]; then echo t1dir=1; else echo t1dir=0; fi;',
    'ls $D/state >/dev/null 2>&1; echo state_rc=$?;',
    'for f in armed disabled; do if [ -e $D/state/$f ]; then echo $f=1; else echo $f=0; fi; done;',
    'for f in attempts last_boot last_crash; do echo "t4.$f=$(head -n 1 $D/state/$f 2>/dev/null)"; done;',
    'echo "session=$(head -n 1 $D/run/session 2>/dev/null)";',
    'for p in $(pidof tgd); do case "$(cat /proc/$p/cmdline 2>/dev/null)" in *tgdboot*|*tgd?boot*) echo "tgd=$p boot";;',
    '*tgdstart*|*tgd?start*) echo "tgd=$p start";; *) echo "tgd=$p other";; esac; done;',
    'for p in $(pidof dji_glasses); do m=0; o=0; grep -q /vendor/tinkerglass /proc/$p/maps 2>/dev/null && m=1;',
    'grep -q natartos /proc/$p/maps 2>/dev/null && o=1;',
    'echo "ui=$p tg=$m ours=$o start=$(cut -d " " -f 22 /proc/$p/stat 2>/dev/null)"; done;',
    'echo "uptime=$(cut -d " " -f 1 /proc/uptime 2>/dev/null)";',
    # B-051: /proc/uptime is closed to this shell while the goggles' protection is on; `cut`'s own start time is not
    'echo "self_start=$(cut -d " " -f 22 /proc/self/stat 2>/dev/null)";',
    'echo "boot_id=$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)";',
    'if [ -r /proc/locks ]; then echo locks_rc=0; while read l; do echo "lock=$l"; done < /proc/locks;',
    'else echo locks_rc=1; fi;',
    'echo "slock_ino=$(stat -c %i $D/run/session.lock 2>/dev/null)";',
    'echo "vendor_ino=$(stat -c %i /vendor 2>/dev/null)";',
    'echo "svlock_ino=$(stat -c %i $D/data/analog/service.lock 2>/dev/null)";',
    'echo "analog_view=$(pidof analog_view)";',
    'sed "s/^/t5a./" $D/run/analog/status 2>/dev/null; echo;',
    'F=$D/data/analog/analog.status; if [ -r $F ]; then echo "t5b=$(head -n 1 $F)";',
    'echo "t5b_age=$(( $(date +%s) - $(stat -c %Y $F) ))"; fi;',
    # T5d: absent reads as mode 0, as tinkerglass reads it (entry.c:396,468,480 `conf[0] = 0`); unreadable = doubt
    'C=$D/data/analog/analog.conf; if [ ! -e $C ]; then echo t5d_rc=absent;',
    'elif sed "s/^/t5d./" $C 2>/dev/null; then echo; echo t5d_rc=0; else echo; echo t5d_rc=unread; fi;',
    # T5e: analog 0.9.0 keeps this boot's id here while the O4 radio is in the analog state (entry.c g_radio)
    'echo "t5e=$(head -n 1 $D/data/analog/radio 2>/dev/null)";',
    'echo "sel=$(getenforce 2>&1)"; echo "enf=$(cat /sys/fs/selinux/enforce 2>&1)";',
    'echo "p_boot=$(getprop init.svc.tinkerglass_boot)"; echo "p_tg=$(getprop init.svc.tinkerglass)";',
    'echo "p_ui=$(getprop init.svc.dji_glasses)"; echo "p_sdrs=$(getprop init.svc.dji_sdrs_agent)";',
    f'echo "marker=$(head -n 1 {MARKER} 2>/dev/null)";',
    'for p in $(pidof sh); do [ "$p" != "$$" ] && case "$(cat /proc/$p/cmdline 2>/dev/null)" in',
    '*sh/data/local/tmp/natartos_watchdo[g].s[h]|*sh?/data/local/tmp/natartos_watchdo[g].s[h]) echo wd=$p;;',
    'esac; done; echo wd_check=done;',
    f'echo "wd_sha=$(sha256sum {WD_SCRIPT} 2>/dev/null | cut -d " " -f 1)";',
    f'echo "bootmode=$(cat {BOOTMODE_PATH} 2>/dev/null)";',
    'echo tg_check=done',
))

# Rule V: the T10 check (a FLOCK line on /vendor's inode, or a check that cannot read, prints REFUSED_B10), again
# right before the remount, in one shell; the remount runs only when both checks are clear.
VENDOR_RW = ('I=$(stat -c %i /vendor 2>/dev/null); '
             'held() { [ -z "$I" ] || [ ! -r /proc/locks ] || grep -Eq "FLOCK.*:$I( |$)" /proc/locks; }; '
             'if held; then echo REFUSED_B10; elif held; then echo REFUSED_B10; '
             'else mount -o remount,rw /vendor; echo VENDOR_RW_RC=$?; fi')
TGD_STATUS = f'ulimit -c 0; {TGD} status'

O4 = "Choose O4 in the goggles' menu, then start the PC screen again. Nothing was changed on the goggles."
SAME = 'Nothing was changed on the goggles.'
TEXTS = {
    'B0': 'Analog FPV (Permanent) runs on these goggles, and this version cannot pause it. ' + SAME,
    'B1': 'Analog FPV is showing its picture now. ' + O4,
    'B1_on': 'Analog FPV is on (searching or waiting for a channel). ' + O4,
    'B1_o4': "Analog FPV is chosen in the goggles' menu. " + O4,
    'B2': 'The goggles are still starting Analog FPV. Wait one minute, then start again. ' + SAME,
    'B2b': 'The goggles are still starting. Wait up to three minutes, then start again. ' + SAME,
    'B3': ('Analog FPV is installed, but this program cannot tell its state. Open the Analog FPV panel (Status, Boot '
           'off or Remove), or switch the goggles off and on, then start again. ' + SAME),
    'B4': 'Analog FPV did not pause when asked, so the PC screen did not start. Switch the goggles off and on.',
    'B6a': ('The Analog FPV panel or its command line is working on the goggles. Start again when it has finished. '
            + SAME),
    'B6g': ('Another Shramko Goggles Link window or command is working on the goggles. Start again when it has '
            'finished. ' + SAME),
    # B-124: only while a marker's line is there and cannot be read; a restart of the PC always ends it
    'B6': ('Another program may be working on the goggles (the Analog FPV panel or Shramko Goggles Link). Start again '
           'when it has finished. If nothing else is running, restart the PC and start again. ' + SAME),
    # this run holds no lock L (a caller without main()'s lock: the mac backend, or before C1f): no other program
    'B6n': ('Analog FPV is installed, and this program cannot check it from here, so the PC screen did not start. '
            + SAME),
    'B6n_u': ('Analog FPV is installed, and this program cannot check it from here, so the receiver files were not '
              'removed. ' + SAME),
    'B7': 'Analog FPV was started from a computer (Temporary). End it in the Analog FPV panel first. Nothing was changed.',
    'B7b': ('Analog FPV was started from a computer. Switch the goggles off and on, then start again. ' + SAME),
    'B8': 'A run of another version of this program is still ending on the goggles. Wait two minutes, then start again.',
    'B10': ('Analog FPV is being installed, updated or started on the goggles. Wait one minute, then start again. '
            + SAME),
    'E2': ('SELinux stays permissive until you switch the goggles off and on: Analog FPV is, or was, on these goggles, '
           'and this program does not switch SELinux back then.'),
    'LOG_BOOT': ("SELinux was already permissive: tinkerglass' boot start switched it at power-on. This run writes "
                 'nothing to it.'),
    'LOG_MARKER': ('SELinux was already permissive: permissive since this program paused Analog FPV earlier in this '
                   'power-on. This run writes nothing to it.'),
    # stage C2: the handover through `tgd stop` (P1, E1 and R1 are "by code" until G8 steps 8-9 pass)
    'P1': ("These goggles have Analog FPV (Permanent). The PC screen pauses it: ANALOG leaves the goggles' menu until "
           'you switch the goggles off and on. A running hotspot or Screen Cast ends too. Continue?'),
    'P1_no': 'Analog FPV was left running, so the PC screen did not start. ' + SAME,
    # review minor 2: the window has no P1 dialog yet (wiring debt, UI stage); its "no" was nobody's answer
    'P1_win': ('These goggles have Analog FPV (Permanent). The window cannot pause it yet, so the PC screen did not '
               'start. To pause it until the next power-on, run Shramko Goggles Link with --cli --pause-analog. ' + SAME),
    # adversary final 1: boot mode not 0 (a charger boot), read before any write; terminal like every refusal here
    'B11': ('These goggles were switched on by charging, not with the power button, so the PC screen did not start. '
            'Switch them off, then on with the power button, and start again. ' + SAME),
    'B11_u': ('These goggles were switched on by charging, not with the power button, so the receiver files were not '
              'removed. Switch them off, then on with the power button, and start again. ' + SAME),
    # review minor 3: lock L's folder cannot be made (TMP or TEMP missing or read-only); no adb command was sent
    'B6t': ("This program could not create its lock in the PC's temporary folder (TMP or TEMP), so it did not start. "
            'Check that the folder exists and can be written, then start again. ' + SAME),
    'B5': 'These goggles have Analog FPV (Permanent). Add --pause-analog to pause it until the next power-on.',
    'B9': ("The goggles' own screen did not come back after Analog FPV paused, so the PC screen did not start. Switch "
           'the goggles off and on.'),
    'E1': ('The PC screen has ended. Switch the goggles off and on to get ANALOG back. SELinux stays permissive until '
           'then, as Analog FPV set it.'),
    'R1': ("The goggles' own O4 radio did not come back after Analog FPV paused. Switch the goggles off and on before "
           'you fly.'),
}
REFUSALS = ('B0', 'B1', 'B1_on', 'B1_o4', 'B2', 'B2b', 'B3', 'B4', 'B5', 'B6', 'B6a', 'B6g', 'B6n', 'B7', 'B7b', 'B8',
            'B9', 'B10', 'B11', 'B6t', 'P1_no', 'P1_win')
_SAME_RE = re.compile(r'\s*Nothing was changed(?: on the goggles)?\.')


class TgRefused(RuntimeError):
    """A refusal on goggles with tinkerglass: nothing was written. Terminal: never retried in a later round."""

    def __init__(self, code, text=None):
        self.code = code
        self.text = text if text is not None else TEXTS.get(code, TEXTS['B3'])
        super().__init__(self.text)


def refusal(code, paused=False, changed=False):
    """TgRefused for `code`. `paused`: this run already sent `tgd stop` (DONE_TG_PAUSED), so the text never says
    "Nothing was changed" and ends with E1 instead. `changed` (C1e, B10 at the remount): something of this run may be
    done already, so the text never says "Nothing was changed"."""
    e = TgRefused(code)
    if paused:
        e = TgRefused(code, (_SAME_RE.sub('', e.text).strip() + ' ' + TEXTS['E1']).strip())
    elif changed:
        e = TgRefused(code, _SAME_RE.sub('', e.text).strip())
    return e


# -- T1-T10 -----------------------------------------------------------------------------------------------------------
_FLOCK = re.compile(r'\bFLOCK\b.*?\s[0-9a-fA-F]+:[0-9a-fA-F]+:(\d+)\s')
_KV = re.compile(r'(\w+)=(\S*)')


def _num(v, kind=float):
    try:
        return kind(v)
    except (TypeError, ValueError):
        return None


def _sel(word, enf):
    """'enforcing', 'permissive' or None (doubt). B-051: with their protection on the goggles refuse this very question
    (policy of 01.00.1600: domain su may not read selinuxfs), so `Permission denied` is the usual answer of goggles that
    were just switched on, and it means enforcing: a permissive kernel denies nothing to uid 0. Until 1.9.1 it was
    doubt, and every start beside an installed Analog FPV that was not running ended with B3."""
    if any('permission denied' in (v or '').lower() for v in (word, enf)):
        said = {(v or '').strip().lower() for v in (word, enf)}
        return None if said & {'permissive', '0'} else 'enforcing'
    w = {'enforcing': 'enforcing', 'permissive': 'permissive'}.get((word or '').strip().lower())
    e = {'1': 'enforcing', '0': 'permissive'}.get((enf or '').strip())
    if not (w and e) or w != e:
        return None             # one reading missing, or two that disagree: doubt
    return w


def parse_tg_state(text):
    """The answer to TG_STATE as a dict. `doubt` lists what could not be read; it counts only with T1."""
    kv, lists = {}, {'tgd': [], 'ui': [], 'lock': [], 'wd': [], 't5a': [], 't5d': []}
    for raw in (text or '').splitlines():
        line = raw.strip()
        k, sep, v = line.partition('=')
        if not sep:
            continue
        if k.startswith('t5a.') or k.startswith('t5d.'):
            lists[k[:3]].append(line[4:])
        elif k in lists:
            lists[k].append(v.strip())
        else:
            kv.setdefault(k, v.strip())
    st = {'complete': kv.get('tg_check') == 'done', 'doubt': []}
    t1, t1dir = kv.get('t1'), kv.get('t1dir')
    if t1 == '1':
        st['installed'] = True
    elif t1 == '0' and t1dir == '0':
        st['installed'] = False
    else:
        st['installed'] = None              # T1 unread, or a tinkerglass folder without its tgd: doubt
    # B-051: the folder without its program is what a Try of Analog FPV leaves after the power-off (seen on our goggles
    # 14.12.2026). `tgd uninstall` leaves the same when a version was busy. It still counts as installed for rule E, as the watchdog reads it.
    st['leftover'] = t1 == '0' and t1dir == '1'
    st['armed'], st['disabled'] = kv.get('armed') == '1', kv.get('disabled') == '1'
    st['t4'] = {f: kv.get('t4.' + f, '') for f in ('attempts', 'last_boot', 'last_crash')}
    st['uptime'] = _num(kv.get('uptime'))
    if st['uptime'] is None and _num(kv.get('self_start'), int):       # B-051: closed while enforcing
        st['uptime'] = _num(kv.get('self_start'), int) / CLK_TCK
    st['boot_id'] = kv.get('boot_id') or None
    st['sel'] = _sel(kv.get('sel'), kv.get('enf'))
    st['props'] = {k: kv.get(k, '') for k in ('p_boot', 'p_tg', 'p_ui', 'p_sdrs')}
    st['marker'] = kv.get('marker', '')
    st['bootmode'] = kv.get('bootmode') or None     # None: not read (older firmware, or an answer without the line)
    st['locks'] = {int(m.group(1)) for m in map(_FLOCK.search, (ln + ' ' for ln in lists['lock'])) if m}
    st['locks_readable'] = kv.get('locks_rc') == '0'
    for k in ('slock_ino', 'vendor_ino', 'svlock_ino'):
        st[k] = _num(kv.get(k), int)
    st['analog_view'] = (kv.get('analog_view') or '').split()
    st['wd'] = [p for p in lists['wd'] if p.isdigit()]
    st['wd_check'] = kv.get('wd_check') == 'done'
    st['wd_sha'] = kv.get('wd_sha') or None
    uis = []
    for v in lists['ui']:
        pid, _, rest = v.partition(' ')
        f = dict(_KV.findall(rest))
        uis.append({'pid': pid, 'tg': f.get('tg') == '1', 'ours': f.get('ours') == '1',
                    'start': _num(f.get('start'), int)})
    st['uis'] = uis
    live_tgd = [v.partition(' ')[0] for v in lists['tgd'] if v.partition(' ')[2] in ('boot', 'start')]
    st['live_tgd'] = live_tgd
    st['tgd'] = [v.partition(' ')[0] for v in lists['tgd']]         # any tgd at all, also a one-off command of theirs
    st['live'] = bool(live_tgd) or (st['slock_ino'] is not None and st['slock_ino'] in st['locks'])
    st['session_line'] = kv.get('session', '')
    ses = dict(_KV.findall(st['session_line']))
    st['session'] = ses
    ui = next((u for u in uis if u['pid'] == ses.get('ui')), None)
    # The file's fields count only when live, P is a live tgd and Q maps /vendor/tinkerglass.
    st['session_ok'] = bool(st['live'] and ses.get('tgd') in live_tgd and ui is not None and ui['tg']
                            and ses.get('mode') in ('boot', 'start'))
    st['stale'] = bool(st['session_line']) and not st['live']
    st['ui_age'] = None
    if ui is not None and ui['start'] is not None and st['uptime'] is not None:
        st['ui_age'] = st['uptime'] - ui['start'] / CLK_TCK
    # T5a counts only for T3's UI with its own start time
    t5a = dict(kv_ for line in lists['t5a'] for kv_ in _KV.findall(line))
    st['t5a'] = t5a if (ui is not None and t5a.get('pid') == ui['pid']
                        and _num(t5a.get('start'), int) == ui['start']) else None
    t5b = kv.get('t5b')
    st['t5b_state'] = dict(_KV.findall(t5b)).get('state') if t5b else None
    st['t5b_age'] = _num(kv.get('t5b_age'))
    st['t5d'] = dict(kv_ for line in lists['t5d'] for kv_ in _KV.findall(line))
    st['t5e'] = (kv.get('t5e') or '').strip()
    st['t5d_rc'] = kv.get('t5d_rc')        # '0' read, 'absent' (mode 0, as tinkerglass reads it), else doubt
    st['t5c'] = bool(st['analog_view']) or (st['svlock_ino'] is not None and st['svlock_ino'] in st['locks'])
    for name, bad in (('complete', not st['complete']), ('uptime', st['uptime'] is None),
                      ('boot_id', st['boot_id'] is None), ('selinux', st['sel'] is None),
                      ('locks', not st['locks_readable']), ('state', kv.get('state_rc') != '0'),
                      ('watchdog', not st['wd_check']), ('analog_conf', st['t5d_rc'] not in ('0', 'absent'))):
        if bad and not (st['leftover'] and name in ('state', 'analog_conf')):     # files only that program reads
            st['doubt'].append(name)
    return st


def analog_state(st):
    """'live' (picture), 'on' (service lock held), 'due' (resume pending), 'chosen' (mode=1, nothing resumes it), 'off'."""
    if st['t5c']:
        fresh = st['t5b_state'] == 'viewing' and st['t5b_age'] is not None and -1 <= st['t5b_age'] <= FRESH_S
        return 'live' if fresh else 'on'
    if st['boot_id'] and st.get('t5e') == st['boot_id']:
        return 'on'         # no service, but the O4 radio is still in the analog state: after a stop nobody puts it back
    d = st['t5d']

    def on(k):
        return (d.get(k) or '0') != '0'
    if on('mode') and on('locked') and (on('freq_mhz') or on('freq')) and st['ui_age'] is not None and st['ui_age'] < DUE_UI_S:
        return 'due'
    if d.get('mode') == '1':
        return 'chosen'
    return 'off'


RULE_R = {'asked': False, 'ram': None, 'key': None}      # rule R: `tgd status` at most once per session


def new_run():
    """The start of a run (sgl main, GUI runs included): rule R asks again."""
    RULE_R.update(asked=False, ram=None, key=None)


def tg_status_ram(adb, st):
    """Rule R: `tgd status` field `ram`, only beside a live session, at most once per session (boot_id and tgd pids;
    a later run of the same GUI process after a power cycle asks again). True/False, None = doubt."""
    if not st.get('live'):
        return None
    key = (st.get('boot_id'), (st.get('session') or {}).get('tgd'), tuple(st.get('live_tgd') or ()))
    if RULE_R['asked'] and RULE_R.get('key') == key:
        return RULE_R['ram']
    RULE_R.update(asked=True, key=key, ram=None)
    try:
        out = adb.shell(TGD_STATUS, timeout=15)
    except Exception:  # noqa: BLE001 - doubt
        out = ''
    RULE_R['ram'] = status_ram(out)
    return RULE_R['ram']


def _status_json(text):
    """The JSON object of a `tgd status` answer: the outermost {...}, else the last line that parses as one."""
    i, j = text.find('{'), text.rfind('}')
    cands = [text[i:j + 1]] if 0 <= i < j else []
    cands += [ln.strip() for ln in reversed(text.splitlines()) if ln.strip().startswith('{')]
    for c in cands:
        try:
            obj = json.loads(c)
        except ValueError:
            continue
        if isinstance(obj, dict):
            return obj
    return None


def _ram_line(text):
    """The line `ram: yes|no` of the plain answer. tinkerglass 0.5.0-dev-0274146 (live 29.12.2026) prints its whole state as
    `name: value` lines and then a JSON object with nothing but "ok": false and an error for an older web app. Exactly one such
    line, beside `installed: yes`, else None = doubt."""
    rows = re.findall(r'^ram: (yes|no)[ \t\r]*$', text, re.M)
    return rows[0] == 'yes' if len(rows) == 1 and re.search(r'^installed: yes[ \t\r]*$', text, re.M) else None


def status_ram(out):
    """Field `ram` of a `tgd status` answer: True/False, None = doubt. tgd prints one JSON object (01.00.1600,
    13.12.2026: `"ram": false`, live 14.12.2026: the old key=value regex read None there, so every start was B3);
    only a real bool counts, and `"ok": false` is doubt, unless the answer's own lines say it (_ram_line). Text without any `{` keeps the old key=value form."""
    text = out or ''
    if '{' in text:
        obj = _status_json(text)
        if obj is None:
            return None
        if obj.get('ok') is False:
            return _ram_line(text) if 'ram' not in obj else None
        ram = obj.get('ram')
        return ram if isinstance(ram, bool) else None
    if re.search(r'^installed: ', text, re.M):     # 0.5.0's lines without the JSON (it goes in 0.6.0), or a cut answer
        return _ram_line(text)
    m = re.search(r'\bram\s*[=:]\s*(true|false|yes|no|1|0)\b', text, re.I)
    return None if m is None else m.group(1).lower() in ('true', 'yes', '1')


def decide(st, wd_sha, ram=None):
    """The T1 decision order (design section 3). `ram`: callable for rule R, called at most once and only with a
    live T3, never before B8 and B2b. Returns 'today', 'today_e', 'today_p', 'owner_tg', 'C' or a refusal code."""
    if st.get('installed') is None and not st.get('leftover') or st.get('leftover') and st['live']:
        return 'B3'
    if st['installed'] is False:
        return 'today'
    if st['wd'] and (not st['wd_sha'] or not wd_sha or st['wd_sha'] != wd_sha):
        return 'B8'                         # 1. another version's watchdog would start init's UI, write enforcing
    # 2. early in a boot. `tgd boot` never detaches (tinkerglass tgd.c:513 cmd_session(1, 0); session.c:713 is its
    # supervisor loop), so init.svc.tinkerglass_boot reads `running` for the whole Permanent session (live 14.12.2026:
    # uptime 8609 s). It means "still starting" only while no live session is established.
    # B-051: beside a folder without its program nothing can start at power-on, so there is nothing to wait for.
    if (st['uptime'] is not None and st['uptime'] < EARLY_S and not st['leftover']) or (st['props']['p_boot'] == 'running'
                                                                 and not st['session_ok']):
        return 'B2b'
    if st['doubt']:
        return 'B3'
    enforcing = st['sel'] == 'enforcing'
    ses = st['session'] if st['session_ok'] else None
    asked = []

    def ram_now():
        if not asked:
            asked.append(ram() if ram is not None else None)
        return asked[0]
    if st['marker'] and st['marker'].split()[0] == st['boot_id']:      # 3. we paused it earlier this power-on
        if st['live']:
            if ses is None:
                return 'B3'
            if ses['mode'] == 'boot':
                return 'B4'
            r = ram_now()
            return 'B7' if r else ('B7b' if r is False else 'B3')
        return 'B3' if enforcing else 'owner_tg'
    if st['live']:                                                    # 4. a live session
        if ses is None:
            return 'B3'
        r = ram_now()
        if r is None:
            return 'B3'
        if r:
            return 'B7'
        if ses['mode'] == 'start':
            return 'B7b'
        if enforcing or not st['armed'] or st['disabled']:
            return 'B3'
        a = analog_state(st)
        if a in ('live', 'on', 'chosen'):
            return {'live': 'B1', 'on': 'B1_on', 'chosen': 'B1_o4'}[a]
        if ses.get('healthy') != '1' or a == 'due':
            return 'B2'
        if st['vendor_ino'] is not None and st['vendor_ino'] in st['locks']:
            return 'B10'    # an install, update or removal holds /vendor beside the session: never `tgd stop` into it
        return 'C'
    if st['props']['p_tg'] == 'running' or (st['props']['p_ui'] == 'stopped'
                                            and not any(u['ours'] for u in st['uis'])):
        return 'B3'                                                   # 5. no live session
    busy = ('running', 'stopping', 'restarting')
    if st['tgd'] or st['t5c'] or any(u['tg'] for u in st['uis']) or st['props']['p_tg'] in busy or st['props']['p_boot'] in busy:
        return 'B3'         # something of tinkerglass runs without a session (an install, a stop, its picture alone)
    if st['vendor_ino'] is not None and st['vendor_ino'] in st['locks']:
        return 'B10'        # its installer holds /vendor (rule V asks again right before the remount)
    if enforcing:
        return 'today_e'
    # B-051: permissive with no session is what our own run leaves beside an installed Analog FPV (rule E: never set
    # back before the power-off), so the second Start of a power-on, and a round after a lost cable, ended with B3 too.
    # Permissive hides nothing from this shell, so "nothing of tinkerglass runs" is read here, not assumed.
    if not (st['props']['p_ui'] == 'running' or any(u['ours'] for u in st['uis'])):
        return 'B3'
    return 'today_p'


def tg_ui_doubt(st, ours_seen=False):
    """Round 2 major (a): the su shell is blind (enforcing) and init's dji_glasses is not running. '' when the markers
    it can read prove that no tinkerglass UI runs: no tinkerglass; or T1 read in full (its state folder, /proc/locks,
    boot_id) with no live session (session.lock not held in /proc/locks, a session file only with a lock we could
    check), neither tinkerglass service running, and init's UI stopped by us (our receiver seen in this stop, or our
    pause marker for this boot_id). Else the reason, a log text: then nothing is started."""
    if st.get('installed') is False:
        return ''
    if st.get('installed') is None or any(d in st.get('doubt', ()) for d in ('complete', 'locks', 'state', 'boot_id')):
        return 'Analog FPV (tinkerglass) could not be read in full'
    if st['props']['p_tg'] == 'running' or st['props']['p_boot'] == 'running':
        return 'a tinkerglass service runs'
    if st['live']:
        return 'a tinkerglass session holds its lock'
    if st['session_line'] and st['slock_ino'] is None:
        return "tinkerglass' session lock could not be checked"
    ours_marker = bool(st['boot_id']) and (st['marker'] or '').split()[:1] == [st['boot_id']]
    if not (ours_seen or ours_marker):
        return "the goggles' own screen program was stopped by something this PC cannot see"
    return ''


def vendor_rw_refused(out):
    """Rule V: True when VENDOR_RW refused (a /vendor lock or a check that could not read)."""
    return 'REFUSED_B10' in (out or '')


# -- lock L -----------------------------------------------------------------------------------------------------------
LOCK_NAME = 'shramko-analog-goggles.lock'
OWNER_RE = re.compile(r'analog \S+ \S+, pid (\d+), ')       # the package's own takeover rule
FILE_PID_RE = re.compile(r'\s*(?:pid[=: ]\s*)?([0-9]{1,10})\s*(?:\n|\Z)')     # an older package: a file, not a folder
QUIET_S = 3.0           # B-124: a program writes its line right after its folder; no line for this long = nobody's
SLACK_S = 60.0          # a clock corrected between a program's start and its line
STUCK_S = 2.0           # a folder that cannot be moved for this long is stuck; shorter = another starter reads it
SETTLE_S = 0.3          # after a takeover: the analog command line that read the old line may still delete ours
ENDED_PID = 0x7FFFFFFC  # no program ever has this number: "over" for every reader of the line, the package's too


def lock_path():
    """As the analog CLI resolves it: env ANALOG_LOCK, else TMP, else TEMP + the lock name."""
    env = os.environ.get('ANALOG_LOCK')
    if env:
        return Path(env)
    return Path(os.environ.get('TMP') or os.environ.get('TEMP') or tempfile.gettempdir()) / LOCK_NAME


def pid_alive(pid, kernel32=None):
    """The package's rule: True also for pid <= 0 and for access denied."""
    pid = int(pid)
    if pid <= 0:
        return True
    if sys.platform != 'win32' and kernel32 is None:
        try:
            os.kill(pid, 0)
        except PermissionError:
            return True
        except OSError:
            return False
        return True
    import ctypes
    k = kernel32 or ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return k.GetLastError() == 5            # ERROR_ACCESS_DENIED: alive
    try:
        code = ctypes.c_ulong(0)
        return not k.GetExitCodeProcess(h, ctypes.byref(code)) or code.value == 259     # STILL_ACTIVE
    finally:
        k.CloseHandle(h)


def pid_started(pid):
    """When the process that has this number now was started (epoch seconds); None: no such process, or not Windows.
    From the system's process list, which names every process, also those OpenProcess is denied for."""
    if sys.platform != 'win32' or int(pid) <= 0:
        return None
    import ctypes
    import struct
    size, need = 1 << 20, ctypes.c_ulong(0)
    for _ in range(4):
        buf = ctypes.create_string_buffer(size)
        rc = ctypes.windll.ntdll.NtQuerySystemInformation(5, buf, size, ctypes.byref(need)) & 0xFFFFFFFF
        if rc != 0xC0000004:                    # STATUS_INFO_LENGTH_MISMATCH: the list grew
            break
        size = need.value + (1 << 18)
    if rc:
        return None
    at, pid_at = 0, 80 if ctypes.sizeof(ctypes.c_void_p) == 8 else 68     # SYSTEM_PROCESS_INFORMATION
    while True:
        step, = struct.unpack_from('<I', buf, at)
        if struct.unpack_from('<I', buf, at + pid_at)[0] == int(pid):
            made, = struct.unpack_from('<q', buf, at + 32)
            return made / 1e7 - 11644473600 if made > 0 else None
        if not step:
            return None
        at += step


def pc_booted():
    """When this PC was started (epoch seconds), None when not known (not Windows)."""
    if sys.platform != 'win32':
        return None
    import ctypes
    ticks = ctypes.windll.kernel32.GetTickCount64
    ticks.restype = ctypes.c_ulonglong
    return time.time() - ticks() / 1000.0


@contextlib.contextmanager
def one_at_a_time(path, wait_s):
    """Only one Goggles Link process at a time looks at the marker and changes it (review of B-124: clearing a leftover
    takes several steps, and two starters in them both ended up holding it). A named mutex: Windows frees it when its
    process ends in any way, so it can never become a leftover itself. Yields False when it was not had in time; True
    also where there is none (not Windows, or refused): the marker's own checks still stand."""
    if sys.platform != 'win32':
        yield True
        return
    import ctypes
    k = ctypes.WinDLL('kernel32', use_last_error=True)      # an own instance: its types bother nobody else
    k.CreateMutexW.restype, k.CreateMutexW.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
    k.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
    k.WaitForSingleObject.restype = ctypes.c_ulong
    k.ReleaseMutex.argtypes = k.CloseHandle.argtypes = (ctypes.c_void_p,)
    try:
        where = os.path.realpath(path.parent)
    except OSError:                                         # a locked or missing drive: _mkdir says what is wrong
        where = os.path.abspath(path.parent)
    name = 'Local\\ShramkoGogglesLink-marker-' + hashlib.sha256(
        os.path.normcase(os.path.join(where, path.name)).encode('utf-8', 'surrogatepass')).hexdigest()[:24]
    h = k.CreateMutexW(None, False, name)
    if not h:
        yield True
        return
    rc = k.WaitForSingleObject(h, int(wait_s * 1000))
    had = rc in (0, 0x80)                                   # WAIT_OBJECT_0; WAIT_ABANDONED: its process ended in it
    try:
        yield had or rc != 0x102                            # WAIT_TIMEOUT
    finally:
        if had:
            k.ReleaseMutex(h)
        k.CloseHandle(h)


class AnalogLock:
    """Rule L. take() before the first adb or DUML action of the picture run and --uninstall; free() after stop_once.

    B-124: the marker is a folder on the PC's disk, so it outlives a program that crashed, was ended or lost power.
    Only a marker that names a program which still runs refuses. Everything else is a leftover and is cleared by the
    next start: no line, an empty or torn one, a dead process, a number Windows gave to another program since. The
    one doubt left is a line that is there and cannot be read: it refuses until the PC was restarted."""

    def __init__(self, path=None, pid=None, alive=None, now=None, started=None, booted=None, clock=None, sleep=None):
        self._path, self.pid = path, pid if pid is not None else os.getpid()
        self.alive = alive or pid_alive
        self.now = now or datetime.datetime.now
        self.started, self.booted = started or pid_started, booted or pc_booted
        self.clock, self.sleep = clock or time.monotonic, sleep or time.sleep
        self.held = False

    @property
    def path(self):
        return Path(self._path) if self._path is not None else lock_path()

    def token(self, version):
        return f'goggles-link-{version}'

    def owner_line(self, version):
        return f'analog {self.token(version)} pc-screen, pid {self.pid}, {self.now():%Y-%m-%d %H:%M:%S}'

    def _mine(self, owner):
        return re.match(r'analog goggles-link-\S+ pc-screen, pid %d, ' % self.pid, owner or '') is not None

    # -- what the marker says (reads only) --
    @staticmethod
    def _read(p):
        """(text, file): the line and the file it is in; text None = the file is missing or cannot be read."""
        f = p if p.is_file() else p / 'owner'
        try:
            return f.read_text(encoding='utf-8', errors='replace'), f
        except OSError:
            return None, f

    def _wrote(self):
        """When the marker was written: its line's time, the folder's while there is no line, None when neither."""
        for f in (self._read(self.path)[1], self.path):
            try:
                return os.stat(f).st_mtime
            except OSError:
                pass
        return None

    def _before_boot(self):
        """Written before this PC was started. A time still to come is from a clock that was wrong: not from this run
        of the PC either, or the refusal would outlive the restart its text asks for."""
        wrote, booted = self._wrote(), self.booted()
        return wrote is not None and booted is not None and not booted - SLACK_S <= wrote <= time.time() + SLACK_S

    def _runs(self, pid):
        """True while the program that wrote this number runs, not merely some program with the same number."""
        if pid > 0xFFFFFFFF or not self.alive(pid):     # no Windows process has such a number
            return False
        started, wrote = self.started(pid), self._wrote()
        if started is None or wrote is None:
            return not self._before_boot()
        return started <= wrote + SLACK_S

    def _id(self, p=None):
        """Which folder this is, so that a new one at the same path is not taken for the old one: its file number and
        the time of its last change. exFAT and FAT give a renamed folder another number, the time stays; the time
        alone counts only when it is not of this moment, two folders made one after the other can have the same. Nor
        is the number alone enough: FAT and Linux give a new folder the number of one just deleted."""
        try:
            st = os.stat(p or self.path)
        except OSError:
            return None
        return st.st_ino, st.st_mtime_ns

    @staticmethod
    def _same(a, b):
        if a is None or b is None:
            return a is b
        return a[0] == b[0] != 0 or a[1] == b[1] and abs(time.time() - a[1] / 1e9) > QUIET_S

    def _fresh(self):
        """Written in the last seconds: its program may be between its folder and its line. Gone since our look: a
        program is changing it right now."""
        wrote = self._wrote()
        return wrote is None or abs(time.time() - wrote) < QUIET_S

    def _look(self):
        """(kind, text). kind: none, mine, live, dead (its program is over), blank (names no program), unread."""
        p = self.path
        if not os.path.lexists(p):
            return 'none', None
        text, f = self._read(p)
        if text is None:
            return ('unread' if os.path.lexists(f) else 'blank'), None
        if self._mine(text):
            return 'mine', text
        m = (FILE_PID_RE if f == p else OWNER_RE).match(text[:90])
        if m is None:
            return 'blank', text
        return ('live' if self._runs(int(m.group(1))) else 'dead'), text

    # -- changes to the marker --
    def _mkdir(self, version):
        made = None
        try:
            os.mkdir(self.path)
            made = self._id()
        except FileExistsError:
            return False
        except OSError:         # review minor 3: TMP missing or read-only; a refusal, never an error out of main()
            raise TgRefused('B6t') from None
        try:
            with open(self.path / 'owner', 'x', encoding='utf-8') as f:     # created, never over somebody's line
                f.write(self.owner_line(version) + '\n')
        except FileExistsError:
            return False
        except OSError:
            if not self._same(self._id(), made):
                return False        # another starter moved it away: look again, and touch nothing of theirs
            for undo in (lambda: (self.path / 'owner').unlink(), lambda: os.rmdir(self.path)):
                try:
                    undo()
                except OSError:
                    pass
            raise TgRefused('B6t') from None        # a full disk is no other program
        self.held = True
        return True

    def _clear(self, text, ident):
        """Take the marker away: one rename aside, then delete it only when it is still that folder and says `text`.
        'gone', 'changed' (another program took it at the same moment: put back) or 'stuck' (Windows does not move it
        now: somebody reads it this moment, or a scanner, a console or an Explorer window is in it)."""
        p = self.path
        tomb = p.with_name(f'{p.name}.dead-{self.pid}-{os.urandom(4).hex()}')
        try:
            os.rename(p, tomb)
        except FileNotFoundError:
            return 'gone'
        except OSError:
            return 'stuck'
        was = self._id(tomb)
        now, f = self._read(tomb)
        if now != text or ident is not None and not (self._same(was, ident) and was[1] == ident[1]):
            try:
                os.rename(tomb, p)
            except OSError:
                try:
                    os.rmdir(tomb)          # only an empty one; a line in it stays readable there
                except OSError:
                    pass
            return 'changed'
        for undo in (f.unlink, lambda: os.rmdir(tomb)):
            try:
                undo()
            except OSError:
                pass                    # a tombstone left behind holds nothing
        return 'gone'

    def _in_place(self, text, line):
        """The folder is stuck: put `line` where `text` was. Never over a line that is not `text`: the old one is
        moved aside and compared, the new one is only ever created. True when it was written."""
        owner = self.path / 'owner'
        try:
            if os.path.lexists(owner):
                aside = self.path / ('owner.dead-' + os.urandom(4).hex())
                os.rename(owner, aside)
                if self._text(aside) != text:
                    os.rename(aside, owner)
                    return False
                aside.unlink()
            with open(owner, 'x', encoding='utf-8') as f:
                f.write(line + '\n')
            return True
        except OSError:
            return False

    @staticmethod
    def _text(f):
        try:
            return f.read_text(encoding='utf-8', errors='replace')
        except OSError:
            return None

    def _end_line(self, text):
        """A marker that cannot be moved gets a line every reader takes for a program that is over. Without it an
        owner-less folder stayed, and that was a refusal for good up to 1.9.0."""
        m = re.match(r'analog (\S+) ', text or '')
        self._in_place(text, 'analog %s ended, pid %d, %s' % (
            m.group(1) if m else 'goggles-link-0', ENDED_PID, f'{self.now():%Y-%m-%d %H:%M:%S}'))

    def _settled(self):
        """After a takeover: still our line a moment later. The analog command line deletes a dead line in two steps
        and may have read that line before we replaced it; then it has the marker, and we look again."""
        self.sleep(SETTLE_S)
        self.held = self._mine(self._read(self.path)[0])
        return self.held

    def take(self, version):
        """Take the lock, or raise TgRefused: B6a/B6g a live program holds it, B6 its line cannot be read. Re-entrant
        for this process' own line. False (not held): a leftover that Windows lets nobody move or write; it is no
        reason to refuse, and it keeps the analog command line out as our own line would."""
        with one_at_a_time(self.path, QUIET_S + STUCK_S + 5):
            return self._take(version)

    def _take(self, version):
        seen = until = stuck = None
        over, changed = False, 0
        for _ in range(100):            # QUIET_S and STUCK_S in their steps, and a few takeovers
            if self._mkdir(version):
                if not over or self._settled():
                    return True
                continue
            ident = self._id()
            kind, text = self._look()
            if (ident, text) != seen:   # another folder, a changed one or another line: its time starts now
                seen, until, stuck = (ident, text), None, None
            if kind == 'none':
                continue
            if kind == 'mine':
                self.held = True
                return True
            if kind == 'live':
                raise TgRefused('B6g' if text.startswith('analog goggles-link-') else 'B6a')
            if kind in ('blank', 'unread'):
                if until is None:
                    until = self.clock() + (QUIET_S if kind == 'unread' or self._fresh() else 0)
                if self.clock() < until:
                    self.sleep(0.25)
                    continue
                if kind == 'unread' and not self._before_boot():
                    raise TgRefused('B6')
            over = True
            did = self._clear(text, ident if changed < 8 else None)     # a disk whose file numbers move with a rename
            if did == 'changed':
                changed += 1
            if did != 'stuck':
                continue
            if stuck is None:
                stuck = self.clock() + STUCK_S
            if self.clock() < stuck:
                self.sleep(0.1)
                continue
            if self._in_place(text, self.owner_line(version)):
                if self._settled():
                    return True
            elif self._look() == (kind, text) and self._same(self._id(), ident):
                return False
        raise TgRefused('B6')

    def free(self):
        """Free the lock if this process holds it (its own line still in place)."""
        if not self.held:
            return
        self.held = False
        with one_at_a_time(self.path, 1.0):
            text = self._read(self.path)[0]
            if self._mine(text) and self._clear_now(text, None) == 'stuck':     # our own number in it is proof enough
                self._end_line(text)

    def _clear_now(self, text, ident):
        """_clear, asked a few times within a third of a second: a reader is gone by then, a window in it is not."""
        for _ in range(6):
            did = self._clear(text, ident)
            if did != 'stuck':
                break
            self.sleep(0.05)
        return did

    def sweep(self):
        """Before the analog command line runs from this window: it refuses for good on a marker without a line, so
        a leftover is cleared for it. Never raises, never waits long, never touches a live or a fresh marker."""
        try:
            with one_at_a_time(self.path, 0.5) as alone:
                ident = self._id()
                kind, text = self._look()
                if alone and (kind == 'dead' or kind == 'blank' and not self._fresh()
                              or kind == 'unread' and self._before_boot()) \
                        and self._clear_now(text, ident) == 'stuck' \
                        and self._same(self._id(), ident) and self._look() == (kind, text):
                    self._end_line(text)
        except Exception:  # noqa: BLE001 - the command line then answers for itself, as before
            pass

    def other_live(self):
        """Read-only: True while another live program holds the lock, or that cannot be told yet."""
        kind, _text = self._look()
        return kind == 'live' or kind == 'blank' and self._fresh() or kind == 'unread' and not self._before_boot()


LOCK = AnalogLock()


# -- handover (stage C2): rule S, the UI wait, rule P, the end texts --------------------------------------------------
# Return policy (decided: no C+ in 1.7.1). A tgd started from our adb shell stays in adbd's cgroup and dies with adbd,
# its modded UI too, after init's UI was stopped: a black eyepiece until power-off. So nothing of ours ever starts a
# session again (no `tgd start`, `ctl.start`, ping): the end text asks for a power cycle, and Permanent starts by itself.
TG_RETURN_SESSION = False
STOP_TIMEOUT = 40       # rule S's adb timeout, >= 35 s (tgd's TGD_STOP_WAIT_MS is 26 s)
UI_SETTLE_S = 20.0      # step 5: one UI mapping neither tree, at least this old
UI_BOUND_S = 60.0       # step 5: at most this long after the stop returned, else B9
SDRS_S = 10.0           # rule P: dji_sdrs_agent running within this long after the stop returned
POLL_S = 2.0
_SAFE_ID = re.compile(r'[0-9A-Za-z-]+')


def tg_stop_cmd(st, data=TG_DATA, tgd=TGD, marker=MARKER, proc='/proc', vendor='/vendor'):
    """Rule S as one shell text for the session `st` read (decision C), or None when its fields are not plain ids.

    Prints S_BEGIN first; re-reads T3 and T5 and refuses (REFUSED_<code>, nothing written, nothing stopped) unless it is
    the same live boot session, healthy, no picture, analog not on and not chosen, the O4 radio not in the analog
    state, no install holding /vendor, and no marker of ours for this boot_id (tgd stop is never sent twice in one power-on); then writes the marker (boot_id + session line) and runs
    `ulimit -c 0; <tgd> stop`; prints S_END rc=<n> last. The paths are parameters only for the shell tests."""
    ses, boot = st.get('session') or {}, st.get('boot_id') or ''
    p, q = ses.get('tgd', ''), ses.get('ui', '')
    if not (p.isdigit() and q.isdigit() and _SAFE_ID.fullmatch(boot)):
        return None
    return ' '.join((
        f'echo S_BEGIN; D={data}; R=; r() {{ [ -n "$R" ] || R=$1; }};',
        f'case "$(head -n 1 {marker} 2>/dev/null)" in "{boot} "*) r B4;; esac;',
        'S=$(head -n 1 $D/run/session 2>/dev/null);',
        f'case " $S " in *" tgd={p} "*) ;; *) r B3;; esac;',
        f'case " $S " in *" ui={q} "*) ;; *) r B3;; esac;',
        'case " $S " in *" mode=boot "*) ;; *) r B3;; esac;',
        f'case "$(cat {proc}/{p}/cmdline 2>/dev/null)" in *tgdboot*|*tgd?boot*) ;; *) r B3;; esac;',
        f'grep -q /vendor/tinkerglass {proc}/{q}/maps 2>/dev/null || r B3;',
        f'[ "$(cat {proc}/sys/kernel/random/boot_id 2>/dev/null)" = "{boot}" ] || r B3;',
        f'[ -r {proc}/locks ] || r B3;',
        'I=$(stat -c %i $D/data/analog/service.lock 2>/dev/null); A=$(pidof analog_view 2>/dev/null);',
        f'if [ -n "$A" ] || {{ [ -n "$I" ] && grep -Eq "FLOCK.*:$I( |$)" {proc}/locks; }}; then',
        'case "$(head -n 1 $D/data/analog/analog.status 2>/dev/null)" in *state=viewing*) r B1;; *) r B1_on;; esac;',
        'fi;',
        f'[ "$(head -n 1 $D/data/analog/radio 2>/dev/null)" = "{boot}" ] && r B1_on;',
        f'V=$(stat -c %i {vendor} 2>/dev/null); [ -n "$V" ] && grep -Eq "FLOCK.*:$V( |$)" {proc}/locks && r B10;',
        'C=$D/data/analog/analog.conf; if [ -e $C ]; then M=$(sed -n "s/^mode=//p" $C 2>/dev/null) || r B3;',
        'M=$(echo "$M" | head -n 1); [ "${M:-0}" = 0 ] || r B1_o4; fi;',
        'case " $S " in *" healthy=1 "*) ;; *) r B2;; esac;',
        'if [ -n "$R" ]; then echo REFUSED_$R;',
        f'elif echo "{boot} $S" > {marker}; then ( ulimit -c 0; {tgd} stop ); echo "S_END rc=$?";',
        'else echo REFUSED_B3; fi',
    ))


def _set_paused(session, on_pause, flag):
    if session is not None:
        session['tg_paused'] = flag
    if on_pause is not None:
        on_pause(flag)


def handover(adb, st, log=print, ask=None, session=None, on_pause=None):
    """The C order, steps 1-4, for a session decided `C`. `ask(text)`: P1 (None = `--cli` without `--pause-analog`).
    `session['tg_paused']` / `on_pause(flag)` mirror DONE_TG_PAUSED: set before rule S, cleared only when it is proven
    that no stop was sent. Returns when tgd stop ended the session; raises TgRefused (terminal) or RuntimeError (the
    goggles went away: the round is lost and the next round's reads decide by the marker)."""
    _set_paused(session, on_pause, False)       # decision C: no marker for this boot_id, nothing of ours paused it
    if ask is None:
        raise TgRefused('B5')
    if not ask(TEXTS['P1']):     # a hook without a dialog (the window until the UI stage) says so, not P1_no
        raise TgRefused('P1_win' if getattr(ask, 'no_dialog', False) else 'P1_no')
    cmd = tg_stop_cmd(st)
    if cmd is None:
        raise TgRefused('B3')
    _set_paused(session, on_pause, True)
    log('Pausing Analog FPV (tgd stop) ...')
    try:
        out, err = adb.shell(cmd, timeout=STOP_TIMEOUT) or '', None
    except Exception as e:  # noqa: BLE001 - a timeout or the goggles gone: the re-read decides
        out, err = '', e
    begun = re.search(r'^S_BEGIN\s*$', out, re.M) is not None
    refused = re.search(r'^REFUSED_(\w+)', out, re.M)
    if begun and refused:
        _set_paused(session, on_pause, False)   # the shell refused before the marker: nothing written
        code = refused.group(1)
        raise TgRefused(code if code in TEXTS else 'B3')
    end = re.search(r'^S_END rc=(\d+)', out, re.M)
    if begun and end and end.group(1) == '0':
        log('Analog FPV paused (tgd stop rc=0).')
        return {'rc': 0}
    if not begun and err is None:
        raise RuntimeError('the goggles went away before Analog FPV was paused (no S_BEGIN)')
    # S_BEGIN without S_END, a non-zero rc or a timeout: re-read T3 and the UI service, then B4 or go on
    log(f'tgd stop: {"timeout or adb error" if err is not None else "rc=" + (end.group(1) if end else "none")}; '
        're-reading the session.')
    try:
        st2 = parse_tg_state(adb.shell(TG_STATE, timeout=30))
    except Exception:  # noqa: BLE001
        st2 = None
    if st2 is None or not st2['complete']:
        raise RuntimeError('the goggles went away while Analog FPV was pausing')
    mine = bool(st2['marker']) and st2['marker'].split()[0] == st.get('boot_id') == st2['boot_id']
    if not mine:
        _set_paused(session, on_pause, False)   # the marker is written before the stop: no stop was sent
        if st2['live']:
            raise RuntimeError('the goggles went away before Analog FPV was paused (no marker)')
        raise TgRefused('B3')
    if st2['live']:
        raise TgRefused('B4')                   # still running after our stop: never a second `tgd stop`
    log(f"Analog FPV session ended (dji_glasses: {st2['props']['p_ui'] or 'unknown'}).")
    return {'rc': int(end.group(1)) if end else None}


# Read-only: the UI processes (tree of each), uptime, the O4 radio's service.
UI_AFTER = ' '.join((
    'for p in $(pidof dji_glasses); do m=0; o=0; grep -q /vendor/tinkerglass /proc/$p/maps 2>/dev/null && m=1;',
    'grep -q natartos /proc/$p/maps 2>/dev/null && o=1;',
    'echo "ui=$p tg=$m ours=$o start=$(cut -d " " -f 22 /proc/$p/stat 2>/dev/null)"; done;',
    'echo "uptime=$(cut -d " " -f 1 /proc/uptime 2>/dev/null)";',
    'echo "p_sdrs=$(getprop init.svc.dji_sdrs_agent)"; echo ui_check=done',
))


def after_stop(adb, log=print, clock=None, session=None):
    """Steps 5 and 6 after the stop returned. Waits for exactly one dji_glasses, mapping neither tree, at least 20 s
    old (tinkerglass' UI gone, never a second UI), at most 60 s (else TgRefused B9: `inject.sh` must never run); rule
    P: dji_sdrs_agent `running` within 10 s, else `session['radio_not_back']` (the run goes on; never a setprop).
    Returns the UI's pid."""
    clock = clock or time
    t0 = clock.monotonic()
    radio, ready = None, None
    while True:
        t = clock.monotonic() - t0
        try:
            out = adb.shell(UI_AFTER, timeout=15) or ''
        except Exception:  # noqa: BLE001 - no answer: wait on, the bound decides
            out = ''
        ready = None                # read again every poll: one UI now, not one seen earlier
        if 'ui_check=done' in out:
            st = parse_tg_state(out)
            if radio is None and t <= SDRS_S and st['props']['p_sdrs'] == 'running':
                radio = True
            one = st['uis'][0] if len(st['uis']) == 1 else None
            if (one is not None and not one['tg'] and not one['ours'] and one['start'] is not None
                    and st['uptime'] is not None and st['uptime'] - one['start'] / CLK_TCK >= UI_SETTLE_S):
                ready = one['pid']
        if radio is None and t > SDRS_S:
            radio = False
            if session is not None:
                session['radio_not_back'] = True
            log("dji_sdrs_agent was not running 10 s after Analog FPV paused (the O4 radio); the PC screen goes on.")
        if ready is not None and radio is not None:
            log(f"The goggles' own screen is back (dji_glasses {ready}).")
            return ready
        if ready is None and t >= UI_BOUND_S:
            raise TgRefused('B9')
        clock.sleep(POLL_S)


def end_lines(session):
    """The end texts of a run: E1 after a pause (every exit, Ctrl+C included), else E2 (T1 + our own permissive write);
    R1 whenever the O4 radio did not come back."""
    out = []
    if session.get('tg_paused'):
        out.append(TEXTS['E1'])
    elif session.get('tg_installed') and session.get('selinux_wrote'):
        out.append(TEXTS['E2'])
    if session.get('radio_not_back'):
        out.append(TEXTS['R1'])
    return out
