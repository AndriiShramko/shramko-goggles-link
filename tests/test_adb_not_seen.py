"""F5 (lead 37): Windows sees the goggles in service mode, adb does not list them. The message says so (it used to say
that Windows did not attach them), the run log gets what adb, the processes and the registry show, and the adb server
is restarted every 30 s however long a round takes. Fakes only: no goggles, no adb, no driver."""
import subprocess
import sys
import time as real_time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import shramko_goggles_link as sl  # noqa: E402
import tinkerglass_guard  # noqa: E402
import winpnp  # noqa: E402

PARENT = {'id': 'USB\\VID_2CA3&PID_0020\\1', 'mi': None, 'service': 'usbccgp', 'problem': 0, 'name': 'Composite', 'bus_name': ''}
MI_02 = {'id': 'USB\\VID_2CA3&PID_0020&MI_02\\1', 'mi': 2, 'service': 'WINUSB', 'problem': 0, 'name': 'ADB Device',
         'bus_name': ''}
NODES = [PARENT, MI_02]


class Clock:
    """time.* for the launcher: a fake monotonic clock that sleep() moves; every other name is the real module's."""

    def __init__(self, round_s):
        self.now, self.round_s = 1000.0, round_s

    def __getattr__(self, name):
        return getattr(real_time, name)

    def monotonic(self):
        return self.now

    def sleep(self, s):
        self.now += self.round_s


class Adb:
    adb = 'C:\\prog\\adb.exe'

    def __init__(self, clock=None, rows=()):
        self.clock, self.rows, self.restarts, self.runs = clock, list(rows), [], []
        self.seen = {}

    def find_goggles(self):
        self.seen = {'adb': self.rows}
        return None

    def kill_server(self):
        self.restarts.append(self.clock.now - 1000.0)

    def _run(self, args, timeout=60, targeted=True):
        self.runs.append((list(args), timeout, targeted))
        out = 'List of devices attached\n' + ''.join('%s          %s transport_id:1\n' % r[:2] for r in self.rows)
        return subprocess.CompletedProcess(args, 0, out, '')


@pytest.fixture
def rig(monkeypatch):
    log = []
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: log.append(text))
    monkeypatch.setattr(tinkerglass_guard, 'present', lambda **k: False)
    monkeypatch.setattr(winpnp, 'list_goggles', lambda *a, **k: list(NODES))
    monkeypatch.setattr(winpnp, '_processes', lambda: [(7, 'adb.exe'), (8, 'explorer.exe'), (9, 'ADB.exe')])
    monkeypatch.setattr(winpnp, '_process_path', lambda pid: {7: Adb.adb, 9: 'C:\\Program Files\\Mirror\\adb.exe'}[pid])
    monkeypatch.setattr(winpnp, 'interface_guids', lambda i: ['{DEE824EF-729B-4A0E-9C14-B7117D33A817}'])

    def give_up(rows=(), round_s=1.0):
        clock = Clock(round_s)
        monkeypatch.setattr(sl, 'time', clock)
        adb = Adb(clock, rows)
        with pytest.raises(sl.Fatal) as e:
            sl.reach_service_mode(adb)
        return adb, str(e.value), '\n'.join(log)
    return give_up


def test_the_message_says_adb_does_not_reach_them_and_what_adb_lists(rig):
    _, text, _ = rig()
    assert 'Windows did not attach' not in text
    assert text.startswith('Windows sees the goggles, but adb on this PC does not reach them.')
    assert text.endswith('Over adb: nothing')


def test_an_offline_row_stands_in_the_message_without_its_serial(rig):
    _, text, log = rig(rows=[('987654321ABCDEF', 'offline', '')])
    assert 'Over adb: offline (product unknown)' in text and '987654321ABCDEF' not in text
    assert '987654321ABCDEF\toffline' in log            # the form the report's sanitiser hides
    import feedback
    ln = next(x for x in log.splitlines() if 'offline' in x and '\t' in x)
    assert feedback._ADB_LINE.search(ln) and feedback._ADB_LINE.search('  R58M123\toffline transport_id:1')


@pytest.mark.parametrize('state', ['device', 'offline', 'unauthorized', 'authorizing', 'connecting', 'no permissions',
                                   'recovery', 'rescue', 'sideload', 'bootloader'])
def test_a_report_hides_the_serial_of_every_device_adb_lists(rig, state):
    """Review of lane fix-b: the rows are in every F5 report now; a phone that waits for its own consent is
    'authorizing', a state the sanitiser did not know, so the phone's serial number went out."""
    import feedback
    _, _, log = rig(rows=[('R58M123ABCD', state, '')])
    assert 'R58M123ABCD' in log and 'R58M123ABCD' not in feedback.sanitise(log, feedback.Ctx())


def test_the_log_gets_the_three_facts_read_only_and_bounded(rig):
    adb, _, log = rig()
    assert adb.runs == [(['devices', '-l'], sl.ADB_LOOK_S, False)] and sl.ADB_LOOK_S <= 5
    assert 'adb devices -l:\n  (nothing)' in log
    assert '  C:\\prog\\adb.exe (ours)' in log and '  C:\\Program Files\\Mirror\\adb.exe' in log and 'explorer' not in log
    assert "{DEE824EF-729B-4A0E-9C14-B7117D33A817} (adb's own id: NO)" in log


def test_a_fact_that_cannot_be_read_does_not_hide_the_message(rig, monkeypatch):
    def broken(*a, **k):
        raise OSError('no')
    monkeypatch.setattr(winpnp, '_processes', broken)
    monkeypatch.setattr(winpnp, 'interface_guids', broken)
    _, text, log = rig()
    assert text.startswith('Windows sees the goggles') and 'could not be read' in log


def test_goggles_without_a_driver_keep_the_old_message():
    bare = dict(MI_02, service='', problem=28)
    for nodes in (None, [], [PARENT, bare], [PARENT, dict(MI_02, problem=10)]):
        assert sl.adb_wait_text(Adb(), winpnp, nodes).startswith('The goggles are in service mode but Windows did not')


@pytest.mark.parametrize('round_s', [1.0, 1.4, 2.3, 4.7])
def test_the_adb_server_restarts_every_30_s_whatever_a_round_takes(rig, round_s):
    adb, _, _ = rig(round_s=round_s)
    assert len(adb.restarts) >= 3, adb.restarts
    gaps = [b - a for a, b in zip(adb.restarts, adb.restarts[1:])]
    assert adb.restarts[0] > 45 and all(30 <= g <= 30 + round_s for g in gaps), adb.restarts


def test_the_window_says_it_in_the_persons_language_with_adbs_rows_under_it(monkeypatch):
    from gui import i18n, texts
    assert texts.ADB_NOT_SEEN_TEXT == sl.ADB_NOT_SEEN_TEXT
    monkeypatch.setattr(i18n, 'current', lambda: 'ru')
    got = texts.localize(sl.ADB_NOT_SEEN_TEXT + '\n  Over adb: offline (product unknown)')
    assert got.startswith('Windows видит очки') and got.endswith('\n  Over adb: offline (product unknown)')
    assert texts.localize('Windows sees the goggles') == 'Windows sees the goggles'


# -- C3 (1.6.9): rows adb really prints; every row offline with only our adb running -------------------------------
# A-20261211-0009 (1.6.8): the run log had "(no<TAB>serial number) offline transport_id:1" (the old split) and the
# window "Over adb: serial (product unknown)". adb prints the serial padded to 22 characters (`%-22s %s`).
NO_SERIAL_ROW = '(no serial number)     offline transport_id:1'
REAL_ROWS = [
    (NO_SERIAL_ROW, ('(no serial number)', 'offline', 'transport_id:1')),
    ('987654321ABCDEF        offline transport_id:3', ('987654321ABCDEF', 'offline', 'transport_id:3')),
    ('987654321ABCDEF        device usb:1-1 product:e3t_zv902 model:DJI device:e3t transport_id:2',
     ('987654321ABCDEF', 'device', 'usb:1-1 product:e3t_zv902 model:DJI device:e3t transport_id:2')),
    ('R58M123ABCD            no permissions (user in plugdev group; are your udev rules wrong?); see '
     '[http://developer.android.com/tools/device.html] usb:1-1 transport_id:4',
     ('R58M123ABCD', 'no permissions', '(user in plugdev group; are your udev rules wrong?); see '
      '[http://developer.android.com/tools/device.html] usb:1-1 transport_id:4')),
    ('emulator-5554\tdevice', ('emulator-5554', 'device', '')),
    ('R58M123ABCD            unauthorized usb:1-1 transport_id:5', ('R58M123ABCD', 'unauthorized', 'usb:1-1 transport_id:5')),
    ('ABC123 newstate x', ('ABC123', 'newstate', 'x')),         # a word adb may add later: the old split
]


def _listing(*rows):
    import deploy_goggles3 as dg
    adb = object.__new__(dg.Adb)
    adb.calls = []

    def run(args, timeout=60, targeted=True):
        adb.calls.append(list(args))
        if args[:1] == ['devices']:
            return subprocess.CompletedProcess(args, 0, 'List of devices attached\n' + ''.join(r + '\n' for r in rows), '')
        return subprocess.CompletedProcess(args, 0, 'e3t_zv902\n', '')
    adb._run = run
    return adb


def test_adb_rows_give_serial_state_and_description_as_adb_printed_them():
    adb = _listing(*[r for r, _ in REAL_ROWS], '', '   ', 'LONELY')
    assert adb.devices() == [want for _, want in REAL_ROWS]


def test_a_device_without_a_serial_number_is_still_never_asked_anything(monkeypatch):
    """Goggles-safety: on train-169 a "(no serial number)" row parsed as state "serial", so no getprop went to it.
    Read right now, its state may say "device"; it is still left alone (no new command to any device)."""
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    adb = _listing('(no serial number)     device transport_id:1')
    adb.seen = {}
    assert adb.find_goggles() is None
    assert adb.calls == [['devices', '-l']] and adb.seen['adb'] == [('(no serial number)', 'device', '')]


def _only_ours(monkeypatch):
    monkeypatch.setattr(winpnp, '_processes', lambda: [(7, 'adb.exe'), (8, 'explorer.exe')])


def test_all_offline_with_only_our_adb_says_power_cycle_and_a_port_on_the_pc(rig, monkeypatch):
    _only_ours(monkeypatch)
    _, text, log = rig(rows=[('(no serial number)', 'offline', '')])
    assert text == sl.ADB_OFFLINE_TEXT + '\n  Over adb: offline (product unknown)'
    assert 'phone-mirroring' not in text and 'off and on' in text and 'not a hub or the front panel' in text
    assert '  (no serial number)\toffline transport_id:1' in log.splitlines()     # the run log names it whole


@pytest.mark.parametrize('procs', [
    [(7, 'adb.exe'), (9, 'ADB.exe')],                   # a phone-mirroring program's own adb
    [(7, 'adb.exe'), (10, 'tadb.exe')],                 # an adb under another name
    [(7, 'adb.exe'), (11, 'adb.exe')],                  # an adb whose path cannot be read
])
def test_another_adb_keeps_the_phone_mirroring_sentence(rig, monkeypatch, procs):
    monkeypatch.setattr(winpnp, '_processes', lambda: procs)
    monkeypatch.setattr(winpnp, '_process_path',
                        lambda pid: {7: Adb.adb, 9: 'C:\\Program Files\\Mirror\\adb.exe', 10: 'C:\\T\\tadb.exe'}.get(pid, ''))
    _, text, _ = rig(rows=[('987654321ABCDEF', 'offline', '')])
    assert text.startswith(sl.ADB_NOT_SEEN_TEXT + '\n') and 'phone-mirroring' in text


def test_a_process_list_that_cannot_be_read_keeps_the_phone_mirroring_sentence(rig, monkeypatch):
    def broken():
        raise OSError('no')
    monkeypatch.setattr(winpnp, '_processes', broken)
    _, text, _ = rig(rows=[('987654321ABCDEF', 'offline', '')])
    assert text.startswith(sl.ADB_NOT_SEEN_TEXT + '\n')


@pytest.mark.parametrize('rows', [[('987654321ABCDEF', 'offline', ''), ('R58M123ABCD', 'unauthorized', '')],
                                  [('987654321ABCDEF', 'device', '')]])
def test_not_every_row_offline_keeps_the_old_sentence(rig, monkeypatch, rows):
    _only_ours(monkeypatch)
    _, text, _ = rig(rows=rows)
    assert text.startswith(sl.ADB_NOT_SEEN_TEXT + '\n')


def _named(monkeypatch, rows, nodes=NODES, path=Adb.adb):
    """adb_wait_text for a run with the goggles named (the window names them), only our adb (or `path`'s)."""
    _only_ours(monkeypatch)
    monkeypatch.setattr(winpnp, '_process_path', lambda pid: path)
    monkeypatch.setenv('SHRAMKO_GOGGLES', 'Goggles3-1')
    adb = Adb(rows=rows)
    adb.seen = {'adb': adb.rows, 'bus': [('Goggles3-1', 'adb')]}
    return sl.adb_wait_text(adb, winpnp, nodes)


def test_with_goggles_named_and_every_row_offline_the_offline_sentence_heads_the_message(monkeypatch):
    """I2 (1.7.0), A-20261210-0012 and A-20261208-0007 (the window named the goggles): the sentence of an unnamed run,
    which the window translates, with the name looked for under it; not 'not found in service mode'."""
    text = _named(monkeypatch, [('987654321ABCDEF', 'offline', '')])
    assert text == sl.ADB_OFFLINE_TEXT + '\n  Looked for: Goggles3-1\n  Over adb: offline (product unknown)'
    assert 'not found in service mode' not in text and '987654321ABCDEF' not in text
    mirror = _named(monkeypatch, [('987654321ABCDEF', 'offline', '')], path='C:\\Program Files\\Mirror\\adb.exe')
    assert mirror.startswith(sl.ADB_NOT_SEEN_TEXT + '\n  Looked for: Goggles3-1\n')


@pytest.mark.parametrize('named', [False, True])
def test_adb_listing_nothing_with_only_our_adb_says_power_cycle_without_phone_mirroring(rig, monkeypatch, named):
    """I2 (1.7.0), A-20261210-0007: Windows attached the goggles, adb lists nothing, no other adb runs on this PC."""
    _only_ours(monkeypatch)
    if named:
        monkeypatch.setenv('SHRAMKO_GOGGLES', 'Goggles3-1')
        text = _named(monkeypatch, [])
    else:
        _, text, _ = rig(rows=[])
    assert text.startswith('Windows sees the goggles, but adb on this PC does not list them.\n' + sl.ADB_OFFLINE_STEPS)
    assert text.endswith('\n  Over adb: nothing') and 'phone-mirroring' not in text and 'off and on' in text
    assert ('Looked for: Goggles3-1' in text) is named and 'not found in service mode' not in text


def test_a_named_run_where_adb_reached_a_device_keeps_the_generic_block(monkeypatch):
    """Controls: a named Integra in adb mode ('device', product e3t_zv900) keeps the block that names what answered;
    a named run whose MI_02 has no driver keeps it too."""
    text = _named(monkeypatch, [('987654321ABCDEF', 'device', 'e3t_zv900')])
    assert text.startswith('The goggles were not found in service mode.\n  Looked for: Goggles3-1')
    assert 'product=e3t_zv900' in text
    bare = [PARENT, dict(MI_02, service='', problem=28)]
    assert _named(monkeypatch, [], nodes=bare).startswith('The goggles were not found in service mode.')


def test_goggles_gone_in_setup_log_what_adb_listed_without_asking_adb_again(monkeypatch):
    """I2 (1.7.0): the run log gets adb's rows as find_goggles() read them, this PC's adb programs and the interface
    ids; adb is not run again and nothing raises out of it."""
    log = []
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: log.append(text))
    monkeypatch.setattr(winpnp, 'list_goggles', lambda *a, **k: list(NODES))
    _only_ours(monkeypatch)
    monkeypatch.setattr(winpnp, '_process_path', lambda pid: Adb.adb)
    monkeypatch.setattr(winpnp, 'interface_guids', lambda i: ['{DEE824EF-729B-4A0E-9C14-B7117D33A817}'])
    adb = Adb(rows=[('987654321ABCDEF', 'offline', 'e3t_zv902')])
    adb.find_goggles()
    sl.setup_lost_evidence(adb)
    text = '\n'.join(log)
    assert adb.runs == [] and '  987654321ABCDEF\toffline product:e3t_zv902' in text.splitlines()
    assert '  C:\\prog\\adb.exe (ours)' in text and "adb's own id" in text

    def broken(*a, **k):
        raise OSError('no')
    monkeypatch.setattr(winpnp, 'list_goggles', broken)
    sl.setup_lost_evidence(types.SimpleNamespace())      # an adb stand-in without anything: still no exception
    assert 'could not be listed' in '\n'.join(log)


def test_the_offline_sentence_in_every_language_with_adbs_rows_under_it(monkeypatch):
    import json
    from gui import i18n, texts
    assert texts.ADB_OFFLINE_TEXT == sl.ADB_OFFLINE_TEXT
    for f in (ROOT / 'gui' / 'ui' / 'i18n').glob('*.json'):
        assert json.loads(f.read_text(encoding='utf-8')).get('py.texts.adb_offline'), f.name
    monkeypatch.setattr(i18n, 'current', lambda: 'ru')
    got = texts.localize(sl.ADB_OFFLINE_TEXT + '\n  Over adb: offline (product unknown)')
    assert got.startswith('Windows видит очки, но adb') and 'offline' in got.split('\n')[0]
    assert got.endswith('\n  Over adb: offline (product unknown)')
