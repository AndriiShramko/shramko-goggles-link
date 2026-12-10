"""F5 (lead 37): Windows sees the goggles in service mode, adb does not list them. The message says so (it used to say
that Windows did not attach them), the run log gets what adb, the processes and the registry show, and the adb server
is restarted every 30 s however long a round takes. Fakes only: no goggles, no adb, no driver."""
import subprocess
import sys
import time as real_time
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
