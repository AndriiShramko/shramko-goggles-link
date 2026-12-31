# SPDX-License-Identifier: AGPL-3.0-or-later
"""1.10.4, after the lost `;` in TG_STATE: every shell text this program sends to the goggles.

1. Every text of the modules below, the constants and the ones written where they are sent, is read by `sh -n` and looked at for
   a command that a closed quote would swallow. None of them is run here.
2. Every joined query that only reads runs in a real shell on made goggles (tests/goggles_shell.py), and its own parser must get
   every field. TG_STATE: test_1104_tg_state_shell.py. VENDOR_RW, tg_stop_cmd: test_tg_coexist_detect.py, test_tg_coexist_handover.py.
Not looked at: orchestrator/n3_screen.py and orchestrator/n3_transport.py. No adb, no goggles."""
import hashlib
import types

import pytest

import deploy_goggles3 as dg
import foreign_mods as fm
import receiver_files as rf
import tg_coexist as tc
from goggles_shell import NO_SH, SH, Tree, parses, swallowed, texts_of
from gui.recv import share_switch

pytestmark = pytest.mark.skipif(SH is None, reason=NO_SH)

OURS = rf.Look(True, list(rf.FILES), [], [], list(rf.MARKS))
TMP = dg.TMP
# the modules that send a text, a sample for the local values in it, and how many texts are there at least
MODULES = {
    'deploy_goggles3': (100, dict(addr=0x17b6648, width=32, start=0x1000, end=0x2000, tmp='/vendor/x.tmp', remote='/vendor/x', path='/vendor/x',
                                  cmd='cat /proc/uptime', st={'loop': ['900'], 'ours': ['901']}, env='WD_CLOSED=deploy WD_TMPMODE=771 ',
                                  wd_files=['natartos_watchdog.log'], mode='755', tmp_names=['eyepiece.log'], look=OURS, buttons=True, metrics=True)),
    'tg_coexist': (6, dict(st={'session': {'tgd': '500', 'ui': '600'}, 'boot_id': 'b00t-1'})),
    'receiver_files': (3, {}),
    'foreign_mods': (1, dict(data=fm.load(), m=fm.load()['mods'][-1])),
    'gui.analog': (2, dict(paths=['/data/a', '/vendor/b'], name='ro.build.product')),
    'gui.recv.share_switch': (4, {}),
    'gui.recv.source': (4, dict(path=TMP + '/ggl_lvrelay')),
    'gui.recv.playback': (1, dict(path='/mnt/media_rw/sdcard0/DCIM/a.mp4')),
    'goggles_link_mac': (1, {}),
    'goggles_link_linux': (1, {}),
    'duml': (2, {}),
    'feedback': (5, {}),
    'n3_adb': (5, dict(dst=TMP + '/a.sh', raw=TMP + '/a.sh.b64', b64='QUJD', i=0, path=TMP + '/a.sh', cmd='id')),
    'n3_onebutton': (3, dict(name='ro.build.product')),
    'n3_report': (10, dict(chk=types.SimpleNamespace(cmd='getprop'))),
    'n3_video0': (10, dict(b64='QUJD', i=0, chunk=700, width=1920, height=1080, hud=True, port_hex='15C4')),
}


@pytest.fixture(autouse=True)
def folders(monkeypatch):
    from goggles_shell import REPO
    for d in ('mac', 'linux', 'eyepiece-pc'):
        monkeypatch.syspath_prepend(str(REPO / d))


@pytest.mark.parametrize('name', MODULES)
def test_the_shell_reads_every_text_and_no_join_lost_its_separator(name):
    at_least, samples = MODULES[name]
    texts, _ = texts_of(name, samples)
    assert len(texts) >= at_least, 'the texts of this module are not found any more: %s' % sorted(texts)
    assert {k: swallowed(v) for k, v in texts.items() if swallowed(v)} == {}
    seen = {}
    for v in set(texts.values()):
        seen[v] = parses(v)
    assert {k: seen[v] for k, v in texts.items() if seen[v]} == {}


def test_the_texts_that_are_made_from_a_look():
    look = rf.Look(True, list(rf.FILES), [], [rf.DIR + '/mods/display.so'], list(rf.MARKS))
    for text in (rf.remove_command(OURS), rf.remove_command(look), rf.remove_command(rf.Look(True, [], [], [], [])),
                 *(fm.probe_command(fm.load(), m) for m in ('zv902', 'zv300')), *map(fm.memory_command, fm.load()['mods'])):
        assert parses(text) == '' and swallowed(text) == []


def test_a_lost_separator_is_seen():
    lost = tc.TG_STATE.replace('/data/analog/radio 2>/dev/null)";', '/data/analog/radio 2>/dev/null)"')
    assert lost != tc.TG_STATE and parses(lost) == ''            # the shell calls it correct: `sh -n` alone sees nothing
    assert 'Q echo' in swallowed(lost)
    assert swallowed('echo a=1 echo b') and swallowed('for p in 1; do echo "x" done') == [] and swallowed('echo "$(cat "/a b")"; cat /c') == []


# -- the queries that only read, each with its own parser ---------------------------------------------------------------
@pytest.fixture
def t(tmp_path):
    t = Tree(tmp_path)
    t.selinux('Permissive')
    t.put('/proc/uptime', '900.00 1700.00\n')
    t.props = {'init.svc.dji_glasses': 'running', 'init.svc.dji_sdrs_agent': 'running', 'init.svc.analog_glasses': 'stopped',
               'ro.product.device': 'e3t_zv902'}
    return t


def lines(t, cmd):
    return [ln for ln in t.shell(cmd).splitlines() if ln.strip()]


def test_the_screen_programs_after_the_pause(t):
    t.program('dji_glasses', 600, start=80000, maps=['/system/lib64/libc.so'])
    t.program('dji_glasses', 601, start=80001, maps=[tc.TG_ROOT + '/v1/lib/ui.so', '/vendor/natartos/natartos_loader.so'])
    assert lines(t, tc.UI_AFTER) == ['ui=600 tg=0 ours=0 start=80000', 'ui=601 tg=1 ours=1 start=80001', 'uptime=900.00',
                                     'p_sdrs=running', 'ui_check=done']
    st = tc.parse_tg_state(t.shell(tc.UI_AFTER))
    assert st['uptime'] == 900.0 and st['props']['p_sdrs'] == 'running' and [u['start'] for u in st['uis']] == [80000, 80001]


def test_who_runs_the_screen(t):
    t.program('sh', 700, cmd=('sh', '/vendor/natartos/inject.sh'))
    t.program('sh', 701, cmd=('sh', dg.WD_REMOTE))
    for pid, lib in ((600, '/vendor/natartos/natartos_loader.so'), (601, tc.TG_ROOT + '/v1/lib/ui.so'), (602, '/system/lib64/libc.so')):
        t.program('dji_glasses', pid, maps=[lib])
    assert dg.ui_state(t) == {'svc': 'running', 'loop': ['700'], 'ours': ['600'], 'foreign': ['601'], 'stock': ['602']}


def test_does_a_watchdog_run(t):
    assert lines(t, dg.WD_PROC) == ['wd_check=done'] and dg._watchdog_runs(t) is False
    t.program('sh', 700, cmd=('sh', dg.WD_REMOTE))
    t.program('sh', 701, cmd=('sh', '/vendor/natartos/inject.sh'))
    assert lines(t, dg.WD_PROC) == ['wd=700', 'wd_check=done'] and dg._watchdog_runs(t) is True


def test_the_receiver_and_the_end_of_its_log(t, monkeypatch):
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)
    t.put(dg.BRIDGE_LOG, 'listening\n' + dg.BACK_LINES[0] + '\n')
    assert dg._bridge_pids(t.shell(dg.BRIDGE_PID_CMD)) == '' and dg.ended_on_goggles(t) is True
    t.program('eyepiece_bridge', 300)
    t.program('eyepiece_bridge', 301)
    assert dg._bridge_pids(t.shell(dg.BRIDGE_PID_CMD)) == '300 301' and dg.ended_on_goggles(t) is False


def test_the_group_of_the_watchdog(t):
    pid = TMP + '/natartos_watchdog.pid'
    assert lines(t, dg.WD_CGROUP_CMD) == ['cg_nopid']
    t.put(pid, '700\n')
    assert lines(t, dg.WD_CGROUP_CMD) == ['cg_noread']
    t.put('/proc/700/cgroup', '4:memory:/x\n3:cpuacct:/uid_0/pid_300\n')
    assert dg._cpuacct_path(t.shell(dg.WD_CGROUP_CMD)) == '/uid_0/pid_300'


def test_the_log_of_the_watchdog(t):
    assert dg.watchdog_stock_verdict(t) == 'nolog'
    t.put(dg.WD_LOG, '\n'.join([dg.WD_MARK_START + '700)', dg.WD_MARK_ACT + 'stop request', dg.WD_MARK_STOCK_OK]) + '\n')
    assert dg.watchdog_stock_verdict(t) == 'ok'
    t.deny(dg.WD_LOG)
    assert dg.watchdog_stock_verdict(t) == 'denied'


def test_what_the_loader_left(t):
    t.put(TMP + '/natartos_inject.log', '12:00:01 stopped init service\n12:00:02 start dji_glasses\n')
    t.put('/system/bin/dji_glasses')
    t.program('dji_glasses', 600, environ='A=1\0LD_PRELOAD=/vendor/natartos/natartos_loader.so\0')
    t.program('dji_glasses', 601, environ='A=1\0')
    said = dg.loader_summary(t.shell(dg.LOADER_LOOK))
    assert said == ("inject.log: 12:00:02 start dji_glasses; service dji_glasses: running; pid: 600 601; "
                    "services with 'glass': analog_glasses, dji_glasses; /system/bin/dji_glasses: present")
    texts, _ = texts_of('deploy_goggles3', MODULES['deploy_goggles3'][1])
    wait = [v for k, v in texts.items() if k.startswith('deploy:') and 'LD_PRELOAD' in v]
    assert len(wait) == 1 and lines(t, wait[0]) == ['loader=600']


@pytest.mark.parametrize('word, want', [('Permissive', True), ('Enforcing', False)])
def test_the_protection(t, word, want):
    t.selinux(word)
    assert dg._selinux_is_permissive(t) is want
    assert dg._LAST['sel'].split() == [word, '0' if want else '1']


def test_temperature_battery_and_space(t):
    for i, (kind, temp, trip) in enumerate((('cpu', 41000, 90000), ('gpu', 43500, 95000))):
        z = '/sys/class/thermal/thermal_zone%d/' % i
        t.put(z + 'type', kind + '\n')
        t.put(z + 'temp', '%d\n' % temp)
        t.put(z + 'trip_point_0_temp', '%d\n' % trip)
    t.put('/sys/class/power_supply/battery/type', 'Battery\n')
    t.put('/sys/class/power_supply/battery/capacity', '64\n')
    out = lines(t, dg.HEALTH_CMD)
    assert [ln.split()[0] for ln in out] == ['TZ', 'TRIP', 'TZ', 'TRIP', 'PS', 'Filesystem', '/dev/block/mmcblk0p15']
    got = dg.parse_health(t.shell(dg.HEALTH_CMD))
    assert (got['temp_c'], got['battery_pct'], got['free_vendor_kb'], got['state']) == (43.5, 64, 120000, 'ok')


def test_our_files_in_the_folder_and_in_data(t, monkeypatch):
    assert not rf.parse(t.shell(rf.LOOK)).there and rf.state_there(t.shell(rf.STATE_LOOK)) == []
    for p in rf.FILES:
        t.put(p, p)
        monkeypatch.setitem(rf.FILES, p, (hashlib.sha256(p.encode()).hexdigest(),))
    for p in rf.MARKS:
        t.put(p)
    t.put(rf.UPLOADS[0], 'cut')
    look = rf.parse(t.shell(rf.LOOK))
    assert look.there and set(look.ours) == {*rf.FILES, rf.UPLOADS[0]} and set(look.marks) == set(rf.MARKS)
    assert look.unknown == look.others == look.folders == []
    t.put(rf.LOADER, 'another build')
    t.put(rf.DIR + '/mods/display.so')
    t.dir(rf.DIR + '/themes')
    look = rf.parse(t.shell(rf.LOOK))
    assert (look.unknown, look.others, look.folders) == ([rf.LOADER], [rf.DIR + '/mods/display.so'], [rf.DIR + '/themes'])
    for n, p in enumerate(rf.STATE, 1):
        t.put(p, '1')
        assert rf.state_there(t.shell(rf.STATE_LOOK)) == list(rf.STATE[:n])
    t.deny('/data')
    assert rf.state_there(t.shell(rf.STATE_LOOK)) is None


def test_what_the_removal_reads_back(t, monkeypatch):
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)
    t.dir(rf.DIR)
    names = ['eyepiece.log', 'fb_shared']
    assert dg._ours_left(t, names) == []
    t.put(TMP + '/fb_shared')
    t.put(dg.INJECT_PID)
    assert dg._ours_left(t, names) == [TMP + '/fb_shared', dg.INJECT_PID]


def test_other_programs_on_the_goggles(t):
    data = fm.load()
    t.dir('/vendor/raven')
    t.dir('/vendor/zzz_new')
    t.dir('/vendor/natartos/mods')
    t.put('/vendor/natartos/mods/display.so')
    t.put(TMP + '/newthing')
    t.put(fm.GPS, b'\x7fELF\0/vendor/odji\0openg3\0')
    t.put(data['start_command'], 'sh /cache/upgrade_test/persist.sh\n')
    t.program('tgd', 500, exe='/vendor/tinkerglass/v1/bin/tgd')
    t.program('dji_glasses', 600, maps=['/vendor/lib64/libc.so', '/vendor/odji/libodji.so'], status='Name:\tx\nPPid:\t1\n')
    parsed = fm.parse(t.shell(fm.probe_command(data)))
    assert parsed is not None and tuple(parsed) == fm.SECTIONS and all(parsed.values())      # each section, each with an answer
    assert parsed['vendor'] == parsed['tmp'] == parsed['own'] == ['1'] and parsed['ui'] == ['ui 600 1', 'libs 1']
    res = fm.classify(parsed, data)
    assert res['unread'] == 0 and res['start'] == ['persist.sh'] and res['gps_words'] == ['/vendor/odji', 'openg3']
    assert 'raven' in {m['id'] for m, state in res['mods'] if state == 'installed'}


def test_the_short_look_before_a_start(t):
    m = next(m for m in fm.load()['mods'] if m['id'] == fm.WTFOS)
    t.put(fm.DEFAULT_PROP, 'ro.a=1\n')
    t.program(m['processes'][0], 510)
    assert lines(t, fm.memory_command(m)) == [
        'run=510', *('ls: %s: No such file or directory' % p for p in m['installed']), 'prop=0', 'memory_check=done']


@pytest.mark.parametrize('command, typed', [
    (share_switch.READ_COMMAND, ['9', 'liveview_wifi_share_enable_state 1', 'x']), (share_switch.MENU_COMMAND, ['x'])])
def test_the_menu_program_gets_every_line(t, command, typed):
    t.put('/system/bin/test_binder', '#!/bin/sh\ncat\n', 0o755)
    assert lines(t, command) == typed
