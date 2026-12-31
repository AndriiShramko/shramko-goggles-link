# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lane 190 stage 1: other programs' mods on the Goggles 3 are seen, named and never change a start.

The device is a fake: `Device` holds what lies and runs on the goggles and answers the probe's sections; one test runs
the real probe text in a real shell over a folder tree. Every entry of foreign_mods.json is covered by itself, so a new
vendor needs no new test. No goggles, no adb."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import deploy_goggles3 as dg
import foreign_mods as fm
import receiver_files as rf
import shramko_goggles_link as sl
import tg_coexist as tc
import tinkerglass_guard as tgg
from gui import analog, jsapi, stream
from test_analog_coexist_1412c import GONE
from test_fix_tmp_order import Unit
from test_launcher_passes_tuning import rig  # noqa: F401 - the fixture
from test_tg_coexist_detect import base
from watchdog_harness import find_sh

ROOT = Path(__file__).resolve().parent.parent
DATA = fm.load()
G3 = fm.mods_of(DATA)
STOCK_GPS = next(iter(DATA['stock'][fm.GPS]['sha256'].values()))[0]
IDS = [m['id'] for m in G3]
ENTRY = {m['id']: m for m in DATA['mods']}
VENDOR = ('app', 'bin', 'etc', 'firmware', 'lib', 'lib64')


class Device:
    """The goggles for the probe: `files` that exist, `denied` paths, processes {name: exe}, the boot library's hash. The
    names in the folders are counted with the patterns the probe itself carries."""

    def __init__(self, files=(), procs=None, denied=(), gps=STOCK_GPS, gps_words=(), start=(), ui_libs=(), slow=0):
        self.files, self.procs, self.denied = set(files) | {fm.GPS}, dict(procs or {}), set(denied)
        self.gps, self.gps_words, self.start, self.ui_libs, self.slow = gps, gps_words, start, ui_libs, slow
        self.calls = []

    def _count(self, folder, more=()):
        known = re.search(r'ls -1 %s 2>/dev/null \| grep -c -v -x -E "([^"]*)"' % re.escape(folder), fm.probe_command(DATA))
        cut = len(folder) + 1
        names = {f[cut:].split('/')[0] for f in self.files if f.startswith(folder + '/')} | set(more)
        if known is None:                   # a probe that lists the folder gets the names (the negative control)
            return '\n'.join(sorted(names))
        if folder in self.denied:
            return 'unread'
        return str(sum(not re.fullmatch(known[1], line) for n in names for line in n.split('\n')))

    def answer(self):
        out = ['@paths']
        for p in fm._paths(DATA, fm.MODEL):
            out.append('ls: %s: Permission denied' % p if p in self.denied else
                       p if any(f == p or f.startswith(p + '/') for f in self.files) else
                       'ls: %s: No such file or directory' % p)
        libs = [p for m in G3 for p in m.get('maps', ()) if p in self.ui_libs]
        out += ['@vendor', self._count('/vendor', VENDOR), '@tmp', self._count('/data/local/tmp'),
                '@own', self._count('/vendor/natartos/mods'),
                '@gps', '%s  %s' % (self.gps, fm.GPS) if self.gps else 'sha256sum: %s: Permission denied' % fm.GPS,
                *self.gps_words, '@start', *self.start, '@proc', *('%s %s' % kv for kv in self.procs.items()),
                '@ui', 'ui 600 1', *libs, 'libs %d' % sum(not p.startswith(rf.DIR + '/') for p in self.ui_libs), 'mods_check=done']
        return '\n'.join(out) + '\n'

    def shell(self, cmd, check=False, timeout=60):
        self.calls.append((cmd, timeout))
        assert cmd == fm.probe_command(DATA)
        time.sleep(self.slow)
        return self.answer()


def run_scan(dev, **k):
    lines = []
    return fm.scan(dev, log=lines.append, **k), lines


def states(res):
    return [(m['id'], state) for m, state in res['mods']]


OURS = [*rf.FILES, *rf.MARKS, '/data/local/tmp/natartos_inject.pid', '/data/local/tmp/fb_shared', '/data/.natartos_disabled',
        '/data/local/tmp/eyepiece_bridge.log', '/data/local/tmp/odji/try.log']


# ---- the data file -----------------------------------------------------------------------------------------------------
def test_the_data_file_loads_and_every_entry_has_a_source_and_a_way_out():
    assert DATA is not None and DATA['schema'] == 1
    assert len({m['id'] for m in DATA['mods']}) == len(DATA['mods'])
    for m in DATA['mods']:
        assert m['policy'] in ('go', 'note') and set(m['models']) <= {'zv902', 'zv300'} and m['models'], m['id']
        assert m['source'].get('licence') and (m['source'].get('commit') or m['source'].get('via')), m['id']
        assert m['installed'] or m['processes'] or m.get('maps'), m['id']
        assert all(r['kind'] in (*fm.HOW, 'power') and r['program'] for r in m['remove']), m['id']
        assert all(r.get('button') for r in m['remove'] if r['kind'] in ('button', 'file')), m['id']
        assert set(m.get('unless', ())) <= set(ENTRY) and not set(m['processes']) & set(DATA['shared_processes']), m['id']


def test_no_entry_calls_our_own_or_a_shared_path_foreign():
    """`/data/local/tmp/odji` is written by five projects and by our own packages; natartos' marks by our receiver."""
    for m in DATA['mods']:
        for p in [*m['installed'], *m['leftovers']]:
            assert p not in DATA['shared_paths'] and p not in rf.FILES and p not in rf.MARKS and p not in rf.DIRS, (m['id'], p)
            assert not re.match(r'/data/(\.natartos_|local/tmp/(natartos|fb_))', p), (m['id'], p)


@pytest.mark.parametrize('text', ['', '{', '[]', '{"mods": [{"id": "x"}]}', json.dumps({**DATA, 'start_command': '/a b'}),
                                  json.dumps({**DATA, 'mods': [{**G3[1], 'installed': ['/vendor/x; reboot']}]})])
def test_a_damaged_or_unsafe_data_file_means_no_scan(tmp_path, text, monkeypatch):
    p = tmp_path / 'm.json'
    p.write_text(text, encoding='utf-8')
    assert fm.load(p) is None and fm.load(tmp_path / 'none.json') is None
    monkeypatch.setattr(fm, 'load', lambda *_: None)
    dev = Device()
    res, lines = run_scan(dev)
    assert res is None and dev.calls == [] and len(lines) == 1 and lines[0].startswith('mods: not read (the list')


# ---- the command -------------------------------------------------------------------------------------------------------
def test_the_probe_only_reads():
    cmd = fm.probe_command(DATA)
    assert '\n' not in cmd and len(cmd) < 4096
    bare = cmd.replace('>/dev/null 2>&1', '').replace('2>/dev/null', '').replace('2>&1', '')
    assert '>' not in bare
    words = set(re.findall(r'[\w.-]+', re.sub(r'/[\w./+-]+|"[^"]*"|@\w+', ' ', bare)))
    assert not words & {'rm', 'mv', 'cp', 'dd', 'tr', 'tee', 'kill', 'killall', 'mount', 'setprop', 'setenforce', 'chmod',
                        'chown', 'touch', 'mkdir', 'rmdir', 'ln', 'sh', 'start', 'stop', 'reboot', 'sed', 'truncate'}
    assert re.findall(r'(?:^|[;(|] ?|do )(\w+)', bare) and set(re.findall(r'(?:; |\$\(|\| )([a-z0-9]+)', bare)) <= {
        'ls', 'echo', 'sha256sum', 'grep', 'sort', 'for', 'do', 'done', 'pidof', 'readlink', 'cut', 'if', 'then', 'else', 'fi',
        'head'}


def test_the_probe_is_never_taken_for_our_inject_loop_or_watchdog_and_asks_no_n3_path():
    """deploy_goggles3 finds both among the shells by these words in the command line."""
    cmd = fm.probe_command(DATA)
    assert 'inject.sh' not in cmd and 'natartos_watchdog' not in cmd and 'eyepiece_bridge' not in cmd
    for p in ('/vendor/b.so', '/vendor/odji_boot.sh', '/vendor/mod_n3_menu.so', '/data/dji/on_boot.sh'):
        assert p not in cmd and p in fm.probe_command(DATA, 'zv300')


def test_the_real_probe_text_in_a_real_shell(tmp_path):
    """The shell text itself: every section answers, a found path, a missing one, words, a process, the UI's library."""
    if not find_sh():
        pytest.skip('no sh on this PC')
    lib = b'\x7fELF\0\0/vendor/odji/libodji.so\0openg3\0'
    tree = {'vendor/odji/x': b'', 'vendor/zzz_new/x': b'', 'vendor/lib64/gps.default.so': lib, 'data/local/tmp/odji/x': b'',
            'data/local/tmp/newthing': b'', 'vendor/natartos/mods/display.so': b'',
            'cache/upgrade_test/UP_INFO_BLK_UP_TEST_SAVED_CMD': b'sh /cache/upgrade_test/persist.sh secret-words\n',
            'cache/upgrade_test/persist.sh': b'', 'proc/500/exe': b'/vendor/raven/tgd', 'proc/600/status': b'Name:\tx\nPPid:\t1\n',
            'proc/600/maps': b'7f r-xp 0 0 1 /vendor/lib64/libc.so\n7f r-xp 0 0 1 /vendor/odji/libodji.so\n'
                                b'7f r-xp 0 0 1 /vendor/libodji_loader.so\n7f r-xp 0 0 1 /vendor/natartos/natartos_loader.so\n'}
    for name, body in tree.items():
        f = tmp_path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(body)
    cmd = re.sub(r'(?<= )/(?=(vendor|data|cache|proc)\b)', './', fm.probe_command(DATA))
    pre = 'pidof(){ case $1 in tgd) echo 500;; dji_glasses) echo 600;; esac; }; readlink(){ cat $1; }; '
    r = subprocess.run([find_sh(), '-c', pre + cmd], capture_output=True, timeout=60, cwd=tmp_path)
    text = r.stdout.decode('utf-8', 'replace').replace('./', '/')
    parsed = fm.parse(text)
    assert parsed is not None, text[-600:]
    res = fm.classify(parsed, DATA)
    assert states(res) == [('analg3n', 'installed'), ('natartos', 'installed'), ('persist_sh', 'installed')]
    assert res['gps'].startswith('other:') and {'/vendor/odji', 'openg3'} <= set(res['gps_words'])
    assert res['start'] == ['persist.sh'] and res['daemons'] == ['/vendor/raven/tgd'] and res['uis'] == 1
    assert res['vendor'] == 1 and res['tmp'] == 1 and res['shared'] == ['odji'] and res['unread'] == 0
    assert res['foreign_libs'] == 2 and parsed['ui'][1] == '/vendor/libodji_loader.so'
    line = fm.report_line(res)
    assert 'secret' not in line and 'zzz' not in line and 'newthing' not in line


# ---- what is said ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('mid,path', [(m['id'], p) for m in G3 for p in m['installed']])
def test_each_installed_mod_is_named_with_its_own_way_out(mid, path):
    res, lines = run_scan(Device([path]))
    assert states(res) == [(mid, 'installed')] and lines[0].startswith('mods: %s installed |' % mid)
    m, said = ENTRY[mid], fm.notes(res)
    if m['policy'] == 'go':
        assert said == []                      # tinkerglass has its own texts and its own switch
        return
    assert len(said) == 1 and said[0].startswith(m['name'] + ' is installed on these goggles.')
    assert 'better to remove it' in said[0] and said[0].endswith('Then switch the goggles off and on.')
    for r in m['remove']:
        assert r['kind'] == 'own' or r['program'] in said[0]
        assert not r.get('button') or '"%s"' % r['button'] in said[0]


@pytest.mark.parametrize('mid,name', [(m['id'], p) for m in G3 for p in m['processes']])
def test_each_running_mod_without_files_is_named_with_the_power_cycle(mid, name):
    res, _ = run_scan(Device(procs={name: '/data/local/tmp/' + name}))
    assert states(res) == [(mid, 'running')]
    assert fm.notes(res) == [ENTRY[mid]['name'] + fm.RUNNING.format(name='', how='')]


@pytest.mark.parametrize('mid,path', [(m['id'], p) for m in G3 for p in m['leftovers']])
def test_leftovers_go_to_the_log_only(mid, path):
    res, lines = run_scan(Device([path + '/x']))
    assert states(res) == [(mid, 'leftovers')] and fm.notes(res) == [] and '%s leftovers' % mid in lines[0]


def test_no_vendor_and_our_own_files_say_nothing():
    for files in ((), OURS, [*OURS, rf.DIR + '/mods/x.so.tmp']):
        res, lines = run_scan(Device(files, ui_libs=(rf.LOADER,)))
        assert res['mods'] == [] and fm.notes(res) == [], files
        assert lines[0].startswith('mods: none found | start=none gps=stock | screen programs=1 | proc=none | vendor+ 0 | tmp+ ')
        assert re.search(r'tmp\+ (odji,)?0 \| unread 0', lines[0]), lines[0]


def test_a_natartos_mod_beside_ours_is_natartos():
    res, _ = run_scan(Device([*OURS, rf.DIR + '/mods/display.so']))
    assert states(res) == [('natartos', 'installed')]


def test_two_at_once_are_two_notes_and_analg3n_is_not_also_opendji():
    res, _ = run_scan(Device(['/vendor/raven/tgd', '/vendor/openg3/x']))
    assert [n.split(' is ')[0] for n in fm.notes(res)] == ['Raven', 'OpenG3']
    both, _ = run_scan(Device(['/vendor/odji/x', '/vendor/libodji_loader.so']))
    assert states(both) == [('analg3n', 'installed')]


def test_a_shared_process_names_nobody():
    res, lines = run_scan(Device(procs={'tgd': '/data/x', 's2_sdr_daemon': '/data/y'}))
    assert res['mods'] == [] and 'proc=s2_sdr_daemon,tgd' in lines[0]


def test_an_unknown_boot_library_is_a_log_line_not_a_note():
    """The stock hash is two vendors' word, not read from our goggles: until then nobody is told anything about it."""
    assert DATA['stock'][fm.GPS]['checked_on_goggles'] is False
    res, lines = run_scan(Device(gps='ab' * 32))
    assert fm.notes(res) == [] and 'gps=other:abababababab' in lines[0]


def test_unknown_names_are_only_counted():
    """Names of files belong to a person (privacy, adversary 6a): known names as they are, everything else as a number."""
    people = ['ivan_petrov_backup.tar', 'john.smith-notes.txt', 'mail+anna@x', '1581F5FHD23AB00D12F3', 'bad name', '\x1b[2Jx']
    dev = Device(['/data/local/tmp/odji/x', *('/data/local/tmp/' + n for n in people), *('/vendor/q%02d' % i for i in range(20))])
    res, lines = run_scan(dev)
    assert 'vendor+ 20 | tmp+ odji,6 |' in lines[0] and res['mods'] == []
    assert not any(n in lines[0] or n in dev.answer() for n in people) and 'q0' not in lines[0]


# ---- failures ----------------------------------------------------------------------------------------------------------
def test_permission_denied_is_unread_never_absent_and_never_a_note():
    dev = Device(['/vendor/raven'], denied=[*fm._paths(DATA, fm.MODEL), '/vendor', '/data/local/tmp'], gps=None)
    res, lines = run_scan(dev)
    n = len(fm._paths(DATA, fm.MODEL))
    assert res['unread'] == n and fm.notes(res) == [] and 'unread %d' % n in lines[0] and 'gps=unread' in lines[0]
    assert 'start=unread' in lines[0] and 'vendor+ unread | tmp+ unread' in lines[0]


FULL = Device(['/vendor/raven']).answer()


@pytest.mark.parametrize('out', ['', None, 'adb timed out after 5 s', FULL[:-20], FULL.replace('@tmp', '@proc\nfb_receiver\n@tmp'), FULL.replace('@proc', ''), b'\xff\x00',
                                 '\x00\x7f garbage\n' * 50, 'mods_check=done', 'error: device offline', 7])
def test_no_answer_garbage_or_a_cut_answer_is_one_line_and_no_result(out):
    lines = []
    assert fm.scan(SimpleNamespace(shell=lambda c, timeout: out), log=lines.append) is None
    assert len(lines) == 1 and lines[0].startswith('mods: not read (')


@pytest.mark.parametrize('adb', [None, 'adb-simulated', SimpleNamespace(
    shell=lambda c, timeout: (_ for _ in ()).throw(OSError('gone')))])
def test_a_broken_adb_never_raises(adb):
    lines = []
    assert fm.scan(adb, log=lines.append) is None and len(lines) == 1
    assert fm.scan(adb) is None
    fm.now(adb, lambda t: (_ for _ in ()).throw(AssertionError(t)), lines.append, fm.new_memo())


def test_an_adb_that_does_not_come_back_is_left_after_the_limit():
    t = time.monotonic()
    res, lines = run_scan(Device(slow=4), limit=0.2)
    assert res is None and time.monotonic() - t < 2.5 and 'no answer' in lines[0]


def test_the_limit_reaches_adb_and_is_far_below_the_watchdogs():
    dev = Device()
    run_scan(dev)
    assert dev.calls[0][1] == fm.SCAN_LIMIT_S == 5
    import deadman
    assert fm.SCAN_LIMIT_S + 1 < deadman.PROGRESS_S / 5


# ---- when it runs ------------------------------------------------------------------------------------------------------
def test_beside_returns_at_once_and_says_each_note_once_per_run():
    dev, said, lines, memo = Device(['/vendor/openg3/x'], slow=0.5), [], [], fm.new_memo()
    t = time.monotonic()
    th = fm.beside(dev, said.append, lines.append, memo)
    assert time.monotonic() - t < 0.25 and said == []
    th.join(5)
    assert len(said) == 1 and said[0].startswith('OpenG3 is installed') and memo['state'] == 'done'
    assert fm.beside(dev, said.append, lines.append, memo) is None
    fm.now(dev, said.append, lines.append, memo)
    assert len(dev.calls) == len(said) == 1


def test_a_scan_without_an_answer_is_tried_again_at_most_three_times():
    lines, memo = [], fm.new_memo()
    for _ in range(6):
        fm.now('no adb', None, lines.append, memo)
    assert len(lines) == fm.TRIES == 3


def _pictures(rig, dev, n=1):  # noqa: F811
    """main() with a stream that confirms the picture n times; the seconds each on_picture took."""
    took = []
    rig.monkeypatch.setattr(rig.deploy, 'Adb', lambda *a, **k: dev)
    dev.find_goggles = getattr(dev, 'find_goggles', lambda: 'x')

    def during(args):
        for _ in range(n):
            t = time.monotonic()
            args.on_picture('ddagrab', 'h264_nvenc', 100, {'shown': 30})
            took.append(time.monotonic() - t)
        end = time.monotonic() + 5
        while time.monotonic() < end and sl.MODS_SEEN['state'] == 'busy' or not dev.calls and time.monotonic() < end:
            time.sleep(0.02)
        time.sleep(0.05)
    rig.during_run = during
    return rig.main(), took


@pytest.mark.parametrize('files,note', [((), None), (['/vendor/openg3/x'], 'OpenG3 is installed')])
def test_the_launcher_looks_beside_the_picture_and_the_run_is_the_same(rig, files, note):  # noqa: F811
    code, took = _pictures(rig, Device(files, slow=0.4), n=2)
    assert code is None and max(took) < 0.3                         # the picture does not wait for the 0.4 s answer
    assert [t for t in rig.out if 'on these goggles' in t] == ([] if note is None else [
        t for t in rig.out if t.startswith(note)]) and sum(line.startswith('mods: ') for line in rig.logged) == 1
    assert bool(note) == any('on these goggles' in t for t in rig.out)
    assert [c for c in rig.calls if c in ('reach_service_mode', 'deploy', 'eyepiece_pc.run')] == [
        'reach_service_mode', 'deploy', 'eyepiece_pc.run']
    picture = next(i for i, line in enumerate(rig.logged) if line.startswith('picture confirmed'))
    assert picture < next(i for i, line in enumerate(rig.logged) if line.startswith('mods: '))


def test_a_failed_setup_names_the_other_program_before_the_run_ends(monkeypatch):
    said, dev = [], Device(['/vendor/openg3/x'])
    dev.find_goggles = lambda: 'x'
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False: None)
    monkeypatch.setattr(sl, 'MODS_SEEN', fm.new_memo())

    def deploy_call(adb, log=None, warn=None, **k):
        raise RuntimeError('no bridge')
    deploy = SimpleNamespace(deploy=deploy_call, SelinuxWriteMismatch=dg.SelinuxWriteMismatch, TmpRefused=dg.TmpRefused)
    with pytest.raises(sl.Fatal, match='Setting up the receiver in the goggles failed: no bridge'):
        sl.stream_rounds([], dev, object(), deploy, SimpleNamespace(run=None))
    assert sum(t.startswith('OpenG3 is installed') for t in said) == 1


def test_the_mac_window_looks_beside_the_picture_too(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'mac-app' / 'backend'))
    import gl_session
    got = []
    events = SimpleNamespace(log=lambda t, **k: got.append(('log', t)), warn=lambda t: got.append(('warn', t)),
                             emit=lambda n, **k: got.append((n, k)), state=lambda s: got.append(('state', s)))
    deps = SimpleNamespace(deadman=SimpleNamespace(progress=None), deploy=None, clock=time.monotonic)
    args, dev = SimpleNamespace(), Device(['/vendor/openg3/x'], slow=0.3)
    gl_session._wire_callbacks(deps, dev, args, events, None)
    t = time.monotonic()
    args.on_picture('sck', 'h264_videotoolbox', 60, {'shown': 1})
    assert time.monotonic() - t < 0.2 and ('state', 'streaming') in got
    end = time.monotonic() + 5
    while time.monotonic() < end and not any(k == 'warn' for k, _ in got):
        time.sleep(0.02)
    assert [v.split(' is ')[0] for k, v in got if k == 'warn'] == ['OpenG3']


# ---- H1: Raven by its name ---------------------------------------------------------------------------------------------
class Gate:
    """The coexist gate's read, then the scan's."""
    def __init__(self, text, dev):
        self.text, self.dev, self.calls = text, dev, []

    def shell(self, cmd, check=False, timeout=60):
        self.calls.append(cmd)
        if cmd == tc.TG_STATE:
            return self.text
        if isinstance(self.dev, Exception):
            raise self.dev
        return self.dev if isinstance(self.dev, str) else self.dev.shell(cmd, timeout=timeout)


RAVEN = ['/vendor/raven/tgd', '/data/raven/raven.conf']


@pytest.mark.parametrize('dev,code', [
    (Device(RAVEN, procs={'tgd': '/vendor/raven/tgd', 'rk_analogd': '/vendor/raven/rk_analogd'}), 'raven'),
    (Device(RAVEN, procs={'tgd': ''}), 'raven'),                             # SELinux hides the program's path
    (Device(RAVEN, procs={'tgd': '/data/tinkerglass/tgd'}), 'analog_in_memory'),
    (Device(procs={'tgd': '/data/tinkerglass/tgd'}), 'analog_in_memory'),    # tinkerglass' folder gone: today's text
    ('adb timed out after 5 s', 'analog_in_memory'), (OSError('gone'), 'analog_in_memory')])
def test_a_running_raven_is_named_and_every_doubt_keeps_todays_refusal(monkeypatch, dev, code):
    for k in ('tg_installed', 'selinux_owner', 'tg_paused', 'tg_refused'):
        monkeypatch.setitem(dg.SESSION, k, False)
    monkeypatch.setattr(dg, 'ANALOG_SEEN', lambda: False)
    adb = Gate(base(**{**GONE, 'tgd': ['500 other']}), dev)
    with pytest.raises(tc.TgRefused) as e:
        dg.coexist_gate(adb, log=lambda *_: None, wd_sha='a' * 64, kind='deploy')
    assert e.value.code == code and dg.SESSION['tg_refused'] is True          # refused as before, only the words differ
    assert str(e.value) == (stream.RAVEN_RUNNING_TEXT if code == 'raven' else dg.ANALOG_IN_MEMORY_TEXT)
    assert adb.calls == [tc.TG_STATE, fm.probe_command(DATA)]                 # two reads, nothing written


def test_an_installed_raven_that_does_not_run_starts_as_today(monkeypatch):
    monkeypatch.setattr(dg, 'ANALOG_SEEN', lambda: False)
    for k in ('tg_installed', 'selinux_owner', 'tg_paused', 'tg_refused'):
        monkeypatch.setitem(dg.SESSION, k, False)
    adb = Gate(base(**GONE), Device(RAVEN))
    dg.coexist_gate(adb, log=lambda *_: None, wd_sha='a' * 64, kind='deploy')
    assert adb.calls == [tc.TG_STATE, MEMORY]                                 # one short read more before the picture (B-001)


# ---- B-001 (report A-20261227-0006): wtfosG3 left in the goggles' memory cut the connection after 17, 28 and 29 s -------
MEMORY = fm.memory_command(ENTRY['wtfosg3'])
WTFOS_DIRS = ENTRY['wtfosg3']['installed']
SCAN = fm.probe_command(DATA)
LOADER = {'pluginloaderd': '/data/x/pluginloaderd'}


def memory(run='4711', there=(), denied=(), prop='0', tail='memory_check=done'):
    """The goggles' answer to memory_command, as toybox gives it."""
    return '\n'.join(['run=%s' % run, *('ls: %s: Permission denied' % p if p in denied else p if p in there else
                                        'ls: %s: No such file or directory' % p for p in WTFOS_DIRS), 'prop=%s' % prop, tail]) + '\n'


class Loaded(Gate):
    """Goggles with wtfosG3 running: the gate's read, the short look, then the whole scan of `dev`."""
    def __init__(self, short, dev=None):
        super().__init__(base(**GONE), dev or Device(procs=LOADER))
        self.short = short

    def shell(self, cmd, check=False, timeout=60):
        if cmd != MEMORY:
            return super().shell(cmd, check, timeout)
        self.calls.append(cmd)
        if isinstance(self.short, Exception):
            raise self.short
        return self.short


@pytest.fixture
def start_gate(monkeypatch, tmp_path):
    monkeypatch.setattr(dg, 'ANALOG_SEEN', lambda: False)
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    for k in ('tg_installed', 'selinux_owner', 'tg_paused', 'tg_refused', 'wtfos_seen'):
        monkeypatch.setitem(dg.SESSION, k, False)

    def go(adb, kind='deploy', boot='b1'):
        log = []
        monkeypatch.setattr(tc, 'parse_tg_state', lambda out, _p=PARSE: {**_p(out), 'boot_id': boot})
        try:
            return dg.coexist_gate(adb, log=log.append, wd_sha='a' * 64, kind=kind), log
        except tc.TgRefused as e:
            return e, log
    return go


PARSE = tc.parse_tg_state


@pytest.mark.parametrize('run, dev', [
    ('4711', None), ('4711 4712', None), ('4711', Device(['/vendor/%d/x' % i for i in range(fm.VENDOR_PLAIN)], procs=LOADER)),
    ('4711', Device(procs=LOADER, ui_libs=['/data/x/plugin.so']))])         # its library in the goggles' screen starts nothing
def test_wtfos_only_in_memory_stops_the_start_before_anything_is_written(start_gate, run, dev):
    adb = Loaded(memory(run), dev)
    e, log = start_gate(adb)
    assert isinstance(e, tc.TgRefused) and e.code == 'wtfos' and str(e) == stream.WTFOS_RUNNING_TEXT
    assert adb.calls == [tc.TG_STATE, MEMORY, SCAN]                           # three reads, no write
    assert dg.SESSION['tg_refused'] is False                                  # what an earlier round owes is still undone
    assert any('only in the memory of this power-on' in x for x in log)


@pytest.mark.parametrize('answer', [
    memory(''), memory('', there=WTFOS_DIRS), memory('x'), memory(tail=''), '', 'error: closed',
    'adb timed out after 5 s', OSError('gone'), None, b'run=1'])
def test_not_running_or_no_answer_starts_as_before_with_one_read(start_gate, answer):
    adb = Loaded(answer)
    assert start_gate(adb)[0] == 'today' and adb.calls == [tc.TG_STATE, MEMORY]


@pytest.mark.parametrize('answer', [
    memory(there=WTFOS_DIRS[:1]), memory(denied=WTFOS_DIRS[:1]), memory(prop='1'),
    memory(prop='grep: /vendor/default.prop: Permission denied'),
    memory() .replace('run=', '%s\nrun=' % WTFOS_DIRS[0])])                    # a path answered twice: there wins
def test_an_installed_wtfos_starts_as_before(start_gate, answer):
    adb = Loaded(answer)
    assert start_gate(adb)[0] == 'today' and adb.calls == [tc.TG_STATE, MEMORY]


@pytest.mark.parametrize('dev', [
    Device(procs=LOADER, gps='e' * 64), Device(procs=LOADER, gps='e' * 64, gps_words=['pluginloader', 'thirdparty']),
    Device(procs=LOADER, gps=None), Device([DATA['start_command']], procs=LOADER, start=['wtfos']),
    Device([DATA['start_command']], procs=LOADER), Device(['/vendor/openg3/x'], procs=LOADER), Device(['/data/raven/raven.conf'], procs=LOADER),
    Device(['/vendor/%d/x' % i for i in range(fm.VENDOR_PLAIN + 1)], procs=LOADER), Device(procs=LOADER, denied=['/vendor']),
    Device(), 'adb timed out after 5 s', OSError('gone')])
def test_a_wtfos_that_something_may_start_again_is_never_refused(start_gate, dev):
    adb = Loaded(memory(), dev)                     # adversary A: the refusal would come back after every power cycle
    assert start_gate(adb)[0] == 'today' and adb.calls == [tc.TG_STATE, MEMORY, SCAN]


def test_nobody_is_shut_out_for_good(start_gate):
    """Whatever starts it: after the power cycle this program asked for, the same finding starts as before."""
    assert start_gate(Loaded(memory()), boot='b1')[0].code == 'wtfos'
    assert start_gate(Loaded(memory()), boot='b1')[0].code == 'wtfos'          # no power cycle yet: said again
    assert start_gate(Loaded(memory()), boot='b2')[0] == 'today'
    assert start_gate(Loaded(memory()), boot='b3')[0] == 'today'
    fm._asked_file().unlink()
    assert start_gate(Loaded(memory()), boot=None)[0].code == 'wtfos'           # the power-on's id was not read
    assert start_gate(Loaded(memory()), boot=None)[0] == 'today'


def test_the_question_is_remembered_in_a_file_for_a_day(start_gate):
    """Adversary round 2: on a Mac and in a console every start is a new process, so nothing may live in its memory only."""
    assert start_gate(Loaded(memory()), boot='b1')[0].code == 'wtfos'
    f = fm._asked_file()
    assert f.read_text(encoding='ascii') == 'b1' and f.parent.name == 'ShramkoGogglesLink'
    assert [k for k, v in vars(fm).items() if isinstance(v, list)] == []          # no such memory in the module
    old = f.stat().st_mtime - fm.ASKED_S - 5
    assert start_gate(Loaded(memory()), boot='b2')[0] == 'today'
    os.utime(f, (old, old))
    assert start_gate(Loaded(memory()), boot='b3')[0].code == 'wtfos'             # another day, another finding


def test_a_pc_that_cannot_remember_never_stops_a_start(start_gate, monkeypatch, tmp_path):
    (tmp_path / 'file').write_text('x')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'file'))                    # no folder can be made in it
    adb = Loaded(memory())
    e, log = start_gate(adb)
    assert e == 'today'
    # Windows says "no such file" for a path through a file, POSIX "not a directory": there it counts as asked already
    assert os.name != 'nt' or any('cannot remember' in x for x in log)


def test_a_wtfos_that_starts_late_is_refused_once_a_day_too(start_gate):
    """Adversary round 3: the look before the picture finds nothing, wtfosG3 comes up later and round 2 of the same Start sees it."""
    assert start_gate(Loaded(memory()), boot='b1')[0].code == 'wtfos'
    for boot in ('b2', 'b3'):
        assert start_gate(Loaded(memory('')), boot=boot)[0] == 'today'
        assert start_gate(Loaded(memory()), boot=boot)[0] == 'today'


def test_an_uninstall_is_not_stopped_by_wtfos(start_gate):
    adb = Loaded(memory())
    assert start_gate(adb, kind='uninstall')[0] == 'today' and adb.calls == [tc.TG_STATE]


class WtfosUnit(Unit):
    """The setup tests' Goggles 3 with wtfosG3 in memory; blind=True: its process is seen only once SELinux is permissive."""
    def __init__(self, blind, silent=0):
        super().__init__(closed=False)
        self.blind, self.silent, self.scan_dev = blind, silent, Device(procs=LOADER)

    def shell(self, cmd, check=False, timeout=60):
        if cmd == MEMORY:
            self.calls.append(cmd)
            self.silent -= 1
            return '' if self.silent >= 0 else memory('' if self.blind and self._enforcing() else '4711')
        if cmd == SCAN:
            self.calls.append(cmd)
            return self.scan_dev.answer()
        return super().shell(cmd, check, timeout)


@pytest.fixture
def session(monkeypatch, tmp_path):
    for k, v in {**dg.SESSION, **dg.RUN_FLAGS, 'selinux_wrote': False, 'selinux_addr': None, 'blocked': False,
                 'receiver_started': False}.items():
        monkeypatch.setitem(dg.SESSION, k, v)
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))


def test_wtfos_seen_only_under_permissive_stops_the_setup_and_the_protection_comes_back(session):
    adb, log = WtfosUnit(blind=True), []
    with pytest.raises(tc.TgRefused) as e:
        dg.deploy(adb, log=log.append)
    assert e.value.code == 'wtfos' and adb.calls.count(MEMORY) == 2
    assert not any('remount,rw' in c or 'inject.sh' in c and 'setsid' in c or c.startswith('push ') and 'natartos_watchdog' not in c
                   for c in adb.calls), adb.calls                              # nothing installed, nothing injected
    assert adb._enforcing() and dg.SESSION['selinux_wrote'] is False


def test_a_refusal_in_a_later_round_still_undoes_the_earlier_one(session):
    """Review and adversary: round 1's look got no answer and its receiver ran; the lost link left SELinux permissive."""
    adb, log = WtfosUnit(blind=False, silent=2), []
    dg.deploy(adb, log=log.append)
    assert not adb._enforcing() and dg.SESSION['selinux_wrote'] is True
    dg.SESSION['receiver_started'] = False                                     # the lost-path stop, no answer over adb
    with pytest.raises(tc.TgRefused) as e:
        dg.deploy(adb, log=log.append)
    assert e.value.code == 'wtfos'
    del log[:]
    dg.stop_receiver(adb, log=log.append)                                      # the launcher's finally
    assert adb._enforcing() and dg.SESSION['selinux_wrote'] is False
    assert not any('changed nothing' in x for x in log)


def test_the_memory_look_only_reads_and_works_in_a_real_shell(tmp_path):
    assert not re.search(r'[^2]>|\b(rm|mv|cp|kill|setprop|start|stop|chmod|mount|echo [^rm])\b', MEMORY)
    sh = find_sh()
    if not sh:
        pytest.skip('no sh')
    (tmp_path / 'pidof').write_bytes(b'#!/bin/sh\necho 4711\n')
    env = {**os.environ, 'PATH': str(tmp_path) + os.pathsep + os.environ['PATH']}
    r = subprocess.run([sh, '-c', 'PATH="%s:$PATH"; chmod +x "%s/pidof"; %s' % (
        (tmp_path.as_posix(),) * 2 + (MEMORY,))], capture_output=True, text=True, env=env, timeout=30)
    lines = r.stdout.splitlines()
    assert lines[0].startswith('run=') and lines[-1] == 'memory_check=done' and len(lines) == len(WTFOS_DIRS) + 3


def test_wtfos_words_are_the_same_everywhere():
    assert stream.WTFOS_RUNNING_TEXT == fm.WTFOS_TEXT and stream._KNOWN[fm.WTFOS_TEXT] == 'py.stream.wtfos_running'
    assert ENTRY['wtfosg3']['name'] in fm.WTFOS_TEXT and fm.note_of(fm.WTFOS_TEXT) is None


def test_ravens_words_are_the_same_everywhere():
    assert stream.RAVEN_RUNNING_TEXT == fm.RAVEN_TEXT and stream._KNOWN[fm.RAVEN_TEXT] == 'py.stream.raven_running'
    for r in ENTRY['raven']['remove']:
        assert '"%s"' % r['button'] in fm.RAVEN_TEXT


# ---- H2: tinkerglass' newer USB modes ----------------------------------------------------------------------------------
@pytest.mark.parametrize('bcd', [0x0540, 0x0541, 0x0542])
def test_the_guard_and_the_panel_know_the_mode(bcd):
    hwid = 'USB\\VID_2CA3&PID_0020&REV_%04X&MI_08' % bcd
    assert tgg.detect('win32', windows_paths=lambda: [], hardware_ids=lambda: [hwid]) is True
    dev = SimpleNamespace(bcdDevice=bcd)
    assert tgg.detect('linux', devices=lambda: [dev]) is True and tgg.detect('darwin', devices=lambda: [dev]) is True
    node = {'id': 'USB\\VID_2CA3&PID_0020\\X', 'vid': 0x2CA3, 'pid': 0x0020, 'mi': None, 'bus_name': '', 'hwids': [hwid]}
    assert [d['tinkerglass'] for d in analog.usb_census([node])] == [True]


def test_stock_goggles_are_not_tinkerglass_and_the_two_lists_are_equal():
    for bcd in (0x0100, 0x0409, 0x0543, 0x0539):
        hwid = 'USB\\VID_2CA3&PID_0020&REV_%04X' % bcd
        assert tgg.detect('win32', windows_paths=lambda: [], hardware_ids=lambda h=hwid: [h]) is False
        assert tgg.detect('linux', devices=lambda b=bcd: [SimpleNamespace(bcdDevice=b)]) is False
    assert analog.TINKERGLASS_REVS == tuple('REV_%04X' % b for b in tgg.MODE_BCDS)


# ---- the window --------------------------------------------------------------------------------------------------------
def _window(*lines):
    got = []
    ev = stream.Events(SimpleNamespace(_emit=lambda n, p: got.append((n, p))), 'receiver')
    for line in lines:
        ev.line(line)
    return [p for n, p in got if n == 'notice']


def test_the_window_gets_each_mod_once_with_its_way_out():
    raven, g3 = (fm.note_text(ENTRY[i], 'installed') for i in ('raven', 'openg3'))
    notes = _window(raven, raven, g3, '  ' + raven)
    assert [(p['id'], p['n'], [m['mod'] for m in p['mods']]) for p in notes] == [
        ('foreign_mod', 1, ['raven']), ('foreign_mod', 2, ['raven', 'openg3'])]
    assert notes[1]['mods'][1] == {'mod': 'openg3', 'name': 'OpenG3', 'state': 'installed', 'how': [
        {'kind': 'button', 'program': 'OpenG3', 'button': 'Uninstall, clean & reboot'}]}
    assert _window(fm.note_text(ENTRY['g3ar'], 'running'))[0]['mods'][0]['state'] == 'running'


def test_other_lines_are_no_notice():
    assert _window('Someone is installed on these goggles. It and the PC screen can disturb each other, x',
                   fm.RAVEN_TEXT, 'mods: raven installed | start=none', 'picture confirmed') == []


def test_every_note_can_be_built_in_the_window():
    for m in DATA['mods']:
        for state in ('installed', 'running'):
            assert fm.note_of(fm.note_text(m, state))['mod'] == m['id']


def test_home_shows_it_in_every_language():
    home = (ROOT / 'gui' / 'ui' / 'screens' / 'home.html').read_text(encoding='utf-8')
    need = {'home.foreign_mod': ('{name}', '{how}'), 'home.foreign_running': ('{name}',),
            'home.foreign_how_button': ('{program}', '{button}'), 'home.foreign_how_file': ('{program}', '{button}'),
            'home.foreign_how_own': (), 'home.foreign_how_page': ('{program}',), 'py.stream.raven_running': ('More > Uninstall Raven', 'Remove RAVEN'),
            'py.stream.wtfos_running': ('wtfosG3 / ThirdParty',)}
    tables = sorted((ROOT / 'gui' / 'ui' / 'i18n').glob('*.json'))
    assert len(tables) == 15
    for p in tables:
        data = json.loads(p.read_text(encoding='utf-8'))
        for key, parts in need.items():
            assert key.startswith('py.') or "'%s'" % key in home
            assert sorted(re.findall(r'\{\w+\}', data[key])) == sorted(x for x in parts if x[0] == '{'), (p.name, key)
            assert all(x in data[key] for x in parts), (p.name, key)
    en = json.loads((ROOT / 'gui' / 'ui' / 'i18n' / 'en.json').read_text(encoding='utf-8'))
    assert (en['home.foreign_mod'], en['home.foreign_running']) == (fm.INSTALLED, fm.RUNNING)
    assert {k: en['home.foreign_how_' + k] for k in fm.HOW} == fm.HOW
    assert "'foreign_mod'" in jsapi.EVENTS['notice'] and 'home.foreign_mod' in jsapi.EVENTS['notice']
    for el in ('home-wait-foreign', 'home-pic-foreign', 'home-err-foreign'):
        assert re.search('id="%s"[^>]* hidden>' % el, home) and 'id="%s-text"' % el in home
    assert "for (const el of ['home-wait-foreign', 'home-pic-foreign', 'home-err-foreign'])" in home      # and it is filled
    assert 'id="home-wait-foreign" data-when="starting waiting"' in home      # not beside the stop, which goes on by itself
    assert 'foreign = []; showForeign();' in home            # a new start begins without the last one's note


# ---- the report --------------------------------------------------------------------------------------------------------
def test_the_line_passes_the_reports_masking_unchanged():
    import feedback
    line = run_scan(Device(['/vendor/openg3/x', '/vendor/new_one'], procs={'tgd': ''}))[1][0]
    assert 'openg3 installed' in line and feedback.sanitise(line, feedback.Ctx()) == line


def test_the_program_that_people_download_carries_the_list():
    spec = (ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    assert 'foreign_mods.json' in spec and "'foreign_mods'" in spec and "'receiver_files'" in spec
    assert sys.modules['foreign_mods'] is fm
