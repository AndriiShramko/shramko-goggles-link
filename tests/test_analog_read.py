"""1.7.1 analog read path and state machine (lane 171-analog stage 5; spec A2 "Reading the goggles", A2 rows, A3, A7
device, read and double-click tests).

No goggles, no adb, no network: the USB list is fake PnP nodes, adb is a fake that records every call, `reach()` is
a recorder (the only way to DUML from the panel), runs go through the stage-4 Runner on a fake Popen that starts
nothing.
"""
import os
import json
import subprocess
import threading
import time
from pathlib import Path

import pytest

import test_analog_runner as tr
from gui import analog as an
from gui import analog_channel as ch
from gui import analog_runner as ar

kit = tr.kit
SERIAL = tr.SERIAL
REPO = Path(__file__).resolve().parents[1]
ROWS = json.loads((REPO / 'tests' / 'fixtures' / 'analog' / 'a2_rows.json').read_text(encoding='utf-8'))


# -- fakes ---------------------------------------------------------------------------------------------------------------
def node(inst, bus='', mi=None, parent=None, rev='0504', vid=0x2CA3):
    return {'id': inst, 'vid': vid, 'pid': 0x20, 'mi': mi, 'bus_name': bus, 'parent': parent, 'service': 'WinUSB',
            'cls': '', 'name': bus, 'problem': 0, 'location': '', 'hwids': ['USB\\VID_2CA3&PID_0020&REV_%s' % rev]}


G3 = [node('USB\\VID_2CA3&PID_0020\\G3A', 'Goggles3-753XN9N702FSPF'),
      node('USB\\VID_2CA3&PID_0020&MI_00\\7&1', mi=0, parent='USB\\VID_2CA3&PID_0020\\G3A')]
G3_TG = [node('USB\\VID_2CA3&PID_0020\\TG', '', rev='0540')]
INTEGRA = [node('USB\\VID_2CA3&PID_0020\\IN', 'Integra-1234')]
G2 = [node('USB\\VID_2CA3&PID_0020\\G2', 'Goggles2-1234')]
N3 = [node('USB\\VID_2CA3&PID_0020\\N3', 'N3-1234')]
OTHER = [node('USB\\VID_2CA3&PID_0022\\XX', 'DJI Mini')]


class FakeAdb:
    """adb pinned by transport id; records every call. `answers[prop]`: a string, a list consumed one per read, or
    an exception to raise."""

    def __init__(self, device='e3t_zv902\r\n', incremental='38460\r\n', online=True, transport='7'):
        self.answers = {'ro.product.device': device, 'ro.build.version.incremental': incremental}
        self.is_online, self._t = online, transport
        self.serial = self.transport = None
        self.calls = []

    def find_goggles(self):
        self.calls.append(('find',))
        self.serial, self.transport = (SERIAL, self._t) if self.is_online else (None, None)
        return self.serial

    def online(self):
        return bool(self.find_goggles())

    def shell(self, cmd, check=False, timeout=60):
        self.calls.append(('shell', self.transport, cmd, timeout))
        a = self.answers[cmd.split()[-1]]
        if isinstance(a, list):
            a = a.pop(0) if len(a) > 1 else a[0]
        if isinstance(a, Exception):
            raise a
        return a

    def devices(self):
        self.calls.append(('devices',))
        return [(SERIAL, 'device', 'transport_id:%s' % self._t)] if self.is_online else []

    def kill_server(self):
        self.calls.append(('kill_server',))

    @property
    def shells(self):
        return [c for c in self.calls if c[0] == 'shell']


class FakePackages:
    def __init__(self, tmp_path):
        _store, _o, self.pkg = tr._pkg(tmp_path)
        self.calls = []
        self._installed = {}

    def prepare(self, offer, view=None, progress=None, cancel=None):
        self.calls.append(('prepare', offer['version']))
        return self.pkg

    def installed(self):
        return dict(self._installed)

    def mark_installed(self, offer, when=None):
        self.calls.append(('mark_installed', offer['version']))
        self._installed[self.pkg.sha256] = {'version': offer['version'], 'key': offer['key'], 'at': 1,
                                            'writes': list(offer['writes'])}

    def prepare_installed(self, sha):
        self.calls.append(('prepare_installed', sha))
        return self.pkg


def view(doc=None, problem=None, source='online'):
    now = time.time()
    return ch.ChannelView(source, ch.validate(doc or kit.channel(serial=5), 'mainpc-2026-12'), problem,
                          validated_at=now, now=now, ggl_version='1.7.1', adb_version=kit.ADB)


class World:
    def __init__(self, tmp_path, nodes=G3, adb=None, script=None, guard=False, chan=None, emit=None, runner_kw=None):
        self.tmp = tmp_path
        self.nodes = list(nodes)
        self.adb = adb or FakeAdb()
        self.assistant = []
        self.busy = False
        self.guard = guard
        self.alive = set()
        self.reached = []
        self.runner, self.fp, _ev = tr._fake_runner(tmp_path, script, **(runner_kw or {}))
        self.pk = FakePackages(tmp_path)
        self.cli_adb = tr._args(tmp_path)['adb']
        self.chan = chan or view()
        self.api = an.AnalogApi(
            runner=self.runner, packages=self.pk, channel=lambda: self.chan, usb_nodes=lambda: list(self.nodes),
            guard=lambda: self.guard, assistant=lambda: list(self.assistant), adb_path=tmp_path / 'adb.exe',
            adb_factory=lambda p: self.adb, adb_version=lambda p: kit.ADB, reach=lambda adb, *_limit: self.reached.append(adb),
            session_busy=lambda: self.busy, pid_alive=lambda pid: pid in self.alive,
            cli_adb=lambda p, v: self.cli_adb, slot=an.UsbSlot(), emit=emit)

    def wait_state(self, *states, timeout=10):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            if self.api.status()['state'] in states and not self.runner.busy():
                return self.api.status()['state']
            time.sleep(0.01)
        raise AssertionError('state %s, wanted %s' % (self.api.status()['state'], states))


# -- device (USB list only, before any adb) ---------------------------------------------------------------------------
@pytest.mark.parametrize('nodes, code, row', [
    ([], 'usb_none', 'none'),
    # 171-multi-panel GAP 1: a Goggles 3 beside other DJI devices is acted on (tests/test_analog_multi_goggles.py)
    (INTEGRA + OTHER, 'usb_no_goggles3', 'no_goggles3'),
    (G3 + G3_TG, 'usb_two', 'two'),
    # T17-7 (#169 rule): a USB name never says the model; the row says it is not read and nothing is offered
    (INTEGRA, 'usb_model_unread', 'model_unread'),
    (G2, 'usb_model_unread', 'model_unread'),
    (N3, 'usb_model_unread', 'model_unread'),
    (OTHER, 'usb_other_dji', 'other_dji'),
])
def test_usb_rows_touch_no_adb_and_no_duml(tmp_path, nodes, code, row):
    w = World(tmp_path, nodes)
    r = w.api.check()
    assert not r['ok'] and r['code'] == code
    assert r['row']['row'] == row
    assert w.adb.calls == [] and w.reached == [] and w.fp.calls == []
    assert r['row']['primary'] in (None, 'ask_analog')
    if row == 'other_goggles':
        assert r['row']['params']['model'].startswith('DJI Goggles ')     # the report form gets the model


def test_open_reads_usb_and_channel_only(tmp_path):
    w = World(tmp_path)
    r = w.api.open()
    assert r['row']['row'] == 'goggles3' and r['row']['primary'] == 'check'
    assert r['row']['params']['size_mb'] == 0.1
    assert w.adb.calls == [] and w.reached == [] and w.fp.calls == []


def test_guard_path_never_reaches_and_offers_usb_off(tmp_path):
    fin = tr.final('status', 'on_at_power_on', tinkerglass_usb={'now': True, 'at_power_on': True})
    w = World(tmp_path, G3_TG, script={'status': {'final': fin}})
    r = w.api.check()
    assert r['ok'] and w.reached == []
    assert r['row']['row'] == 'guard' and r['row']['primary'] == 'usb_off' and r['row']['actions'] == ['remove']
    assert all(c[1] == '7' for c in w.adb.shells)


def test_guard_path_without_adb_is_not_read(tmp_path):
    w = World(tmp_path, G3, adb=FakeAdb(online=False), guard=True)        # the guard's own check says tinkerglass
    r = w.api.check()
    assert r['row']['row'] == 'not_read' and r['row']['params']['why'] == 'guard_no_adb'
    assert w.reached == [] and w.adb.shells == [] and w.fp.calls == []


# -- read ------------------------------------------------------------------------------------------------------------------
def test_wrong_model_no_package_calls(tmp_path):
    # T17-7: a device no model table knows (a known other model gets its status: tests/test_gui_180_models.py)
    w = World(tmp_path, adb=FakeAdb(device='e3t_zv999\r\n'))
    r = w.api.check()
    # 171-multi-panel: the one adb device is not a Goggles 3: the row says another device answers over adb
    assert r['row']['row'] == 'adb_other' and w.api._read['why'] == 'wrong_model'
    assert w.pk.calls == [] and w.fp.calls == []
    assert [c[2] for c in w.adb.shells] == ['getprop ro.product.device']     # the firmware is not even asked


@pytest.mark.parametrize('answer, counts', [
    ('', False), ('38460\r\n', True), ('error: device offline', False),
    (subprocess.TimeoutExpired('adb', 10), False), ('adb timed out after 10 s', False), (' 38460', False),
])
def test_incremental_strict(tmp_path, answer, counts):
    w = World(tmp_path, adb=FakeAdb(incremental=answer))
    w.api.check()
    rd = w.api._read
    assert rd['ok'] is counts
    if counts:
        assert rd['incremental'] == '38460' and rd['known'] and w.pk.calls == [('prepare', 'v0.5.1-alpha')]
    else:
        assert rd['why'] == 'firmware_unread' and w.pk.calls == [] and w.fp.calls == []
    assert all(c[3] == an.GETPROP_TIMEOUT_S and c[1] == '7' for c in w.adb.shells)


def test_check_reads_main_fw_both_cards_keep_first(tmp_path):
    # T17-4 (owner 17.12): Keep is the default offer; Install is the primary, Try (start) the second choice
    w = World(tmp_path)
    r = w.api.check()
    assert r['ok'] and w.reached == [w.adb]
    assert r['row']['row'] == 'ready' and r['row']['primary'] == 'install' and r['row']['actions'] == ['install', 'start']
    assert w.fp.verbs == ['status']


def test_firmware_changed_between_check_and_install_zero_writes(tmp_path):
    w = World(tmp_path)
    assert w.api.check()['ok']
    w.adb.answers['ro.build.version.incremental'] = '32055\r\n'
    r = w.api.install(consent=True)
    assert not r['ok'] and r['code'] == 'changed'
    assert w.fp.verbs == ['status'] and ('mark_installed', 'v0.5.1-alpha') not in w.pk.calls
    assert w.api._read is None                      # "Press Check my goggles again"


def test_assistant_after_check_refuses_install(tmp_path):
    w = World(tmp_path)
    assert w.api.check()['ok']
    n = len(w.adb.calls)
    w.assistant = [(4242, 'DJI Assistant 2.exe', 'C:/x')]
    r = w.api.install(consent=True)
    assert not r['ok'] and r['code'] == 'dji_assistant'
    assert len(w.adb.calls) == n and w.fp.verbs == ['status']


def test_pc_screen_session_zero_adb(tmp_path):
    w = World(tmp_path)
    w.busy = True
    r = w.api.check()
    assert not r['ok'] and r['code'] == 'pc_screen' and r['row']['primary'] == 'stop_pc_screen'
    assert w.adb.calls == [] and w.reached == []


@pytest.mark.parametrize('content, alive, held', [('4321\n', True, True), ('4321\n', False, False),
                                                  ('garbage', False, True)])
def test_package_lock_by_live_pid_zero_adb(tmp_path, content, alive, held):
    w = World(tmp_path)
    w.runner.lock_path.write_text(content, encoding='ascii')
    if alive:
        w.alive.add(4321)
    r = w.api.check()
    assert r['ok'] is not held
    if held:
        assert r['code'] == 'lock_held' and w.adb.calls == [] and w.reached == []
        assert w.runner.lock_path.read_text(encoding='ascii') == content     # read only, never taken over
    else:
        assert not w.runner.lock_path.exists()                              # B-124: a run that is over leaves nothing


@pytest.mark.parametrize('text', [None, '', 'garbage\n', 'analog v0.7.0-alpha try, pid 4321, 2026-12-25 10:00:00\n'])
def test_a_marker_a_run_left_behind_never_blocks_the_buttons(tmp_path, text):
    """B-124: up to 1.9.0 a marker without a readable line kept every button at `lock_held` for good."""
    w = World(tmp_path)
    lock = w.runner.lock_path
    lock.mkdir()
    old = time.time() - 60
    if text is not None:
        (lock / 'owner').write_text(text, encoding='utf-8')
        os.utime(lock / 'owner', (old, old))
    os.utime(lock, (old, old))
    r = w.api.check()
    assert r['ok'] and not lock.exists(), r.get('code')


def test_every_cli_call_has_adb_and_expect_flags(tmp_path):
    w = World(tmp_path)
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    assert w.fp.verbs == ['status', 'status', 'try']
    for argv, _kw in w.fp.calls:
        for flag, val in (('--adb', str(w.cli_adb)), ('--expect-device', SERIAL), ('--expect-incremental', '38460')):
            assert argv[argv.index(flag) + 1] == val
        assert '--label' in argv and '--no-service-mode' in argv
        assert ('--accept-risk' in argv) is (argv[3] == 'try')
    assert all(c[1] == '7' for c in w.adb.shells)


def test_no_consent_no_spawn(tmp_path):
    w = World(tmp_path)
    w.api.check()
    for r in (w.api.start(consent=False), w.api.install(consent=False)):
        assert not r['ok'] and r['code'] == 'consent'
    assert w.fp.verbs == ['status']


def test_foreign_tinkerglass_no_start_no_cleanup(tmp_path):
    fin = tr.final('status', 'leftovers', tinkerglass='foreign', label='tg-webapp')
    w = World(tmp_path, script={'status': {'final': fin}})
    r = w.api.check()
    assert r['row']['row'] == 'foreign' and r['row']['primary'] is None
    for res in (w.api.start(consent=True), w.api.install(consent=True), w.api.clean_up()):
        assert not res['ok'] and res['code'] == 'foreign'
    assert w.fp.verbs == ['status']


def test_report_during_install_asks_no_adb(tmp_path):
    w = World(tmp_path, script={'install': {'polls': 60}})
    w.api.check()
    assert w.api.install(consent=True)['ok']
    while not (w.runner.current and w.runner.current.verb == 'install' and w.runner.current.lines):
        time.sleep(0.005)
    n = len(w.adb.calls)
    ctx = w.api.report_context()
    assert len(w.adb.calls) == n
    assert ctx['firmware'] == '01.00.1600' and ctx['mode'] == 'install' and ctx['run_log']
    w.wait_state('installed')
    assert w.fp.verbs == ['status', 'status', 'install', 'status', 'usb-off']
    assert w.pk.calls.index(('mark_installed', 'v0.5.1-alpha')) >= 0 and w.api._saved.get('unfinished') is None
    assert ('kill_server',) not in w.adb.calls


def test_try_then_replug_pc_screen_start_refused(tmp_path):
    w = World(tmp_path)
    w.api.check()
    assert w.api.pc_screen_gate() is None
    w.api.start(consent=True)
    w.wait_state('running')
    assert w.api.pc_screen_gate() == 'after_try'
    w.nodes = []                                    # the cable out and in again
    w.api.open()
    w.nodes = list(G3)
    w.api.open()
    assert w.api.pc_screen_gate() == 'after_try'
    w.fp.state = 'not_installed'                    # switched off and on: the package says nothing runs
    w.fp.script['status'] = {'final': tr.final('status', 'not_installed', needs_power_cycle=False)}
    w.api.check()
    # lead decision D7 (14.12 (2)): a Check of the goggles that ran the Try (same bus key) reading stock and nothing
    # in memory opens the gate
    assert w.api._read['stock_now'] is True and w.api._read['nothing_in_memory'] is True
    assert w.api._saved.get('try_up') is False and not w.api.facts()['held']
    assert w.api.pc_screen_gate() is None


def test_slot_blocks_pc_screen_during_a_run(tmp_path):
    w = World(tmp_path, script={'install': {'polls': 40}})
    w.api.check()
    w.api.install(consent=True)
    assert w.api.pc_screen_gate() == 'analog_busy'
    w.wait_state('installed')
    assert w.api.pc_screen_gate() == 'keep'          # 7b blocker: Keep is on the goggles, the PC screen waits


# -- double click, Stop while starting ----------------------------------------------------------------------------------
def test_two_threads_install_one_spawn(tmp_path):
    w = World(tmp_path, script={'status': {'polls': 5}})
    w.api.check()
    bar = threading.Barrier(2)
    out = []

    def click():
        bar.wait()
        out.append(w.api.install(consent=True))

    ts = [threading.Thread(target=click) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    w.wait_state('installed')
    assert sorted(r['ok'] for r in out) == [False, True]
    assert [r['code'] for r in out if not r['ok']] == ['busy']
    assert w.fp.verbs.count('install') == 1


def test_stop_while_starting_is_sent_once_the_try_runs(tmp_path):
    w = World(tmp_path, script={'status': {'polls': 20}})
    w.api.check()
    t = threading.Thread(target=w.api.start, kwargs={'consent': True})
    t.start()
    while w.api.status()['state'] != 'starting':
        time.sleep(0.002)
    r = w.api.stop()
    assert r['ok'] and r['pending'] is True
    assert w.api.stop()['pending'] is True          # a second Stop: still one
    t.join()
    w.wait_state('restored')
    assert w.fp.verbs == ['status', 'status', 'try', 'end', 'status']
    try_dir = Path(w.fp.calls[2][0][w.fp.calls[2][0].index('--out') + 1])
    assert (try_dir / ar.STOP_FILE).exists()


def test_stop_during_a_write_verb_is_refused(tmp_path):
    w = World(tmp_path, script={'install': {'polls': 40}})
    w.api.check()
    w.api.install(consent=True)
    r = w.api.stop()
    assert not r['ok'] and r['code'] == 'write_verb'
    w.wait_state('installed')
    assert 'end' not in w.fp.verbs


def test_not_restored_is_remembered(tmp_path):
    w = World(tmp_path, script={'end': {'final': tr.final('end', 'temporary_until_power_off')}})
    w.api.check()
    w.api.start(consent=True)
    w.wait_state('running')
    w.api.stop()
    w.wait_state('not_restored')
    assert w.api.status()['row']['row'] == 'not_restored'
    again = World(tmp_path)                         # the program restarted: the same data folder
    assert again.api._saved['not_restored'] is True and again.api._saved['restore_verb'] == 'end'
    again.api.open()
    assert again.api.status()['row']['row'] == 'not_restored'


# -- the A2 table, and what the module never does --------------------------------------------------------------------------
@pytest.mark.parametrize('case', ROWS['cases'], ids=[c['name'] for c in ROWS['cases']])
def test_a2_rows(case):
    got = an.choose_row(case['facts'])
    assert got['row'] == case['row'] and got['primary'] == case['primary']
    if 'actions' in case:
        assert got['actions'] == case['actions']
    if 'banner' in case:
        assert got['banner'] == case['banner']


@pytest.mark.skipif(__import__('os').name != 'nt', reason='Windows: an open reader blocks a rename over the file')
def test_journal_write_survives_a_reader(tmp_path):
    """Found by this stage: the panel's status poll read journal.json while the runner renamed over it, and the run
    failed with WinError 5. The runner now retries the rename for up to a second."""
    path = tmp_path / 'journal.json'
    path.write_text('{}', encoding='utf-8')
    f = open(path, encoding='utf-8')
    threading.Timer(0.2, f.close).start()
    ar._write_atomic(path, '{"pid": 1}')
    assert json.loads(path.read_text(encoding='utf-8')) == {'pid': 1}


def test_module_has_no_kill_and_no_kill_server():
    src = (REPO / 'gui' / 'analog.py').read_text(encoding='utf-8').lower()
    for word in tr.BANNED + ('kill_server', 'kill-server', 'close_dji_assistant'):
        assert word not in src, word
