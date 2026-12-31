"""1.7.1 analog runner (lane 171-analog stage 4, spec A0 "Runner", A7 runner, restored and stop tests).

No goggles, no adb, no network: a child is only ever tests/fixtures/analog/fake_host.py (the hidden mode without the
launcher) running the fake package's analog_cli.py, whose goggles are a JSON file; most logic runs on a fake Popen
that starts nothing.
"""
import ast
import importlib.util
import json
import os
import subprocess
import stat
import sys
import threading
import time
from pathlib import Path

import pytest

from gui import analog_channel as ch
from gui import analog_runner as ar

REPO = Path(__file__).resolve().parents[1]
FIX = REPO / 'tests' / 'fixtures' / 'analog'
_spec = importlib.util.spec_from_file_location('analog_channel_kit', FIX / 'channel_kit.py')
kit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kit)

HOST = [sys.executable, '-X', 'utf8', str(FIX / 'fake_host.py'), '--analog-run']
FAKE_PROGRAM = ['fake-exe', '--analog-run']
SERIAL = 'FAKE0001'
BANNED = ('terminate(', '.kill(', 'os.kill', 'taskkill', '-stoponly')
NEXT = {'try': 'temporary_until_power_off', 'end': 'not_installed', 'install': 'on_at_power_on',
        'remove': 'not_installed', 'boot-off': 'installed_not_at_power_on', 'boot-on': 'on_at_power_on'}


# -- helpers -----------------------------------------------------------------------------------------------------------
def _pkg(tmp_path):
    data = kit.make_zip()
    o = kit.offer(data)
    store = ch.PackageStore(tmp_path / 'pkgs', urlopen=kit.FakeNet({o['zip_url']: data}))
    return store, o, store.prepare(o)


def _args(tmp_path, **kw):
    adb = tmp_path / 'tools' / 'adb.exe'
    adb.parent.mkdir(parents=True, exist_ok=True)
    adb.write_bytes(b'fake adb, never run\n')
    d = {'adb': adb, 'expect_device': SERIAL, 'expect_incremental': '38460'}
    d.update(kw)
    return d


def final(verb, state, **kw):
    d = {'contract': 1, 'protocol': 'menu-cli/1', 'version': 'v0.5.1-alpha', 'verb': verb, 'ok': True,
         'code': 'done', 'text': 'State of the goggles: %s.' % state, 'state': state, 'run_dir': None,
         'result': {'state': state, 'wrote': []}, 'tinkerglass_usb': {'now': False, 'at_power_on': False},
         'stock_now': state == 'not_installed', 'needs_power_cycle': True, 'firmware': '38460',
         'pinned_bundle': '0.3.0-dev-f5042f0', 'label': None}
    d.update(kw)
    return d


class FakePower:
    def __init__(self):
        self.calls = []

    def begin(self, reason):
        self.calls.append(('begin', reason, threading.get_ident()))

    def end(self):
        self.calls.append(('end', threading.get_ident()))


class FakeProc:
    """A run with no process: exits after `polls` polls (or once stop.request exists with `until_stop`), leaving the
    hidden mode's done marker with the verb's answer."""

    def __init__(self, owner, argv, kw):
        self.owner, self.argv, self.kw = owner, argv, kw
        self.verb = argv[len(FAKE_PROGRAM) + 1]
        self.out = Path(argv[argv.index('--out') + 1])
        self.pid = 60000 + len(owner.calls)
        self.returncode = None
        self.n = 0
        self.spec = dict(owner.script.get(self.verb, {}))
        kw['stdout'].write(b'fake run of %s\n' % self.verb.encode())

    def poll(self):
        if self.returncode is not None:
            return self.returncode
        self.n += 1
        self.owner.journals.append(json.loads((self.owner.base / 'journal.json').read_text(encoding='utf-8')))
        if self.spec.get('until_stop'):
            if not (self.out / ar.STOP_FILE).exists():
                return None
        elif self.n <= self.spec.get('polls', 0):
            return None
        state = self.spec.get('state') or (self.owner.state if self.verb == 'status'
                                           else NEXT.get(self.verb, self.owner.state))
        if self.verb != 'status':
            self.owner.state = state
        fin = self.spec['final'] if 'final' in self.spec else final(self.verb, state)
        line = fin if isinstance(fin, str) else json.dumps(fin)
        rc = self.spec.get('rc', 0)
        (self.out / ar.DONE_MARKER).write_text(json.dumps({'rc': rc, 'last_stdout': line}), encoding='utf-8')
        self.returncode = rc
        return rc

    def _force(self, *a):
        raise AssertionError('a run was ended by force')

    terminate = kill = send_signal = _force


class FakePopen:
    def __init__(self, base, script=None, refuse_breakaway=False):
        self.base = Path(base)
        self.script = script or {}
        self.refuse_breakaway = refuse_breakaway
        self.calls = []
        self.attempts = []
        self.journals = []
        self.state = 'not_installed'

    def __call__(self, argv, **kw):
        self.attempts.append(kw.get('creationflags'))
        if self.refuse_breakaway and kw.get('creationflags', 0) & ar.CREATE_BREAKAWAY_FROM_JOB:
            raise OSError(13, 'Access is denied', None, 5)
        self.calls.append((list(argv), kw))
        return FakeProc(self, list(argv), kw)

    @property
    def verbs(self):
        return [a[len(FAKE_PROGRAM) + 1] for a, _kw in self.calls]


def _fake_runner(tmp_path, script=None, devices=(SERIAL,), **kw):
    base = tmp_path / 'analog'
    fp = kw.pop('popen', None) or FakePopen(base, script)
    events = []
    r = ar.Runner(base, adb_devices=lambda: list(devices), program=FAKE_PROGRAM, lock_path=tmp_path / 'analog.lock',
                  popen=fp, power=kw.pop('power', FakePower()), poll_s=0.005,
                  on_event=lambda kind, run, data: events.append((kind, run.verb, data)), **kw)
    return r, fp, events


class Rec:
    """Real subprocess.Popen of the fake host, recording each spawn and what still lived at that moment."""

    def __init__(self):
        self.procs, self.verbs, self.overlap = [], [], []

    def __call__(self, argv, **kw):
        joined = ' '.join(map(str, argv)).lower()
        assert 'taskkill' not in joined and '-stoponly' not in joined
        self.overlap.append([p for p in self.procs if p.poll() is None])
        p = subprocess.Popen(argv, **kw)
        self.procs.append(p)
        self.verbs.append(argv[len(HOST) + 1])
        return p


@pytest.fixture
def no_force(monkeypatch):
    def boom(*a, **k):
        raise AssertionError('a run was ended by force')
    for name in ('terminate', 'kill', 'send_signal'):
        monkeypatch.setattr(subprocess.Popen, name, boom)
    monkeypatch.setattr(os, 'kill', boom)


@pytest.fixture
def real(tmp_path, monkeypatch, no_force):
    """(runner, rec, events, package, store, script setter) over the fake host and the fake package."""
    store, _o, pkg = _pkg(tmp_path)
    monkeypatch.setenv('FAKE_ANALOG_GOGGLES', str(tmp_path / 'goggles.json'))
    monkeypatch.setenv('FAKE_ANALOG_SCRIPT', str(tmp_path / 'script.json'))
    monkeypatch.setenv('PYTHONPATH', str(REPO))          # the child must not get it
    rec, events = Rec(), []

    def on_event(kind, run, data):
        events.append((kind, run, data))
    r = ar.Runner(tmp_path / 'analog', adb_devices=lambda: [SERIAL], program=HOST, lock_path=tmp_path / 'analog.lock',
                  popen=rec, power=FakePower(), poll_s=0.05, on_event=on_event)

    def script(doc):
        (tmp_path / 'script.json').write_text(json.dumps(doc), encoding='utf-8')
    script({})
    return r, rec, events, pkg, store, script


# -- the no-kill rule --------------------------------------------------------------------------------------------------
def test_no_way_to_end_a_run_by_force_in_the_analog_modules():
    mods = [REPO / 'gui' / n for n in ('analog_channel.py', 'analog_runner.py', 'analog.py')]
    present = [m for m in mods if m.exists()]
    assert len(present) >= 2
    for m in present:
        text = m.read_text(encoding='utf-8').lower()
        assert [w for w in BANNED if w in text] == [], m.name


# -- flags, environment, spawn ----------------------------------------------------------------------------------------
def test_every_verb_gets_the_contract_flags_and_a_log_file_not_a_pipe(tmp_path, monkeypatch):
    monkeypatch.setenv('PYTHONPATH', str(REPO))
    monkeypatch.setenv('_PYI_APPLICATION_HOME_DIR', 'x')
    _store, _o, pkg = _pkg(tmp_path)
    r, fp, _ev = _fake_runner(tmp_path)
    a = _args(tmp_path)
    st = r.start('status', pkg, accept_risk=True, label='gl-check-1', **a)
    assert st.wait(10) and st.outcome == 'done'
    tr = r.start('try', pkg, accept_risk=True, **a)
    assert tr.wait(10) and tr.outcome == 'done'
    (argv1, kw1), (argv2, kw2) = fp.calls
    assert argv1 == FAKE_PROGRAM + [str(pkg.entry.parent), 'status', '--json', '--adb', str(a['adb']), '--out',
                                    str(st.run_dir), '--expect-device', SERIAL, '--expect-incremental', '38460',
                                    '--label', 'gl-check-1', '--no-service-mode']        # never --accept-risk
    assert argv2[-1] == '--accept-risk' and '--transport-id' not in argv2 and argv2[argv2.index('--label') + 1]
    for kw, run in ((kw1, st), (kw2, tr)):
        assert kw['stdout'] is kw['stderr'] and kw['stdout'] not in (subprocess.PIPE, None)
        assert Path(kw['stdout'].name) == run.run_dir / ar.RUN_LOG and kw['stdout'].closed   # the parent's copy
        assert kw['stdin'] == subprocess.DEVNULL and kw['cwd'] == str(run.run_dir)
        if os.name == 'nt':
            assert kw['creationflags'] == (ar.CREATE_NO_WINDOW | ar.CREATE_NEW_PROCESS_GROUP
                                           | ar.CREATE_BREAKAWAY_FROM_JOB)
        env = kw['env']
        assert env['ANALOG_LOCK'] == str(tmp_path / 'analog.lock') and env['PYTHONDONTWRITEBYTECODE'] == '1'
        assert 'PYTHONPATH' not in env and not any(k.startswith('_PYI_') for k in env)
        assert not str(run.run_dir).startswith(str(pkg.folder))
    assert r.session['label'] == tr.label


@pytest.mark.skipif(os.name != 'nt', reason='Windows job objects')
def test_a_job_that_refuses_breakaway_still_gives_one_hidden_run(tmp_path):
    _store, _o, pkg = _pkg(tmp_path)
    base = tmp_path / 'analog'
    r, fp, _ev = _fake_runner(tmp_path, popen=FakePopen(base, refuse_breakaway=True))
    run = r.start('status', pkg, **_args(tmp_path))
    assert run.wait(10) and run.outcome == 'done'
    assert fp.attempts == [ar.SPAWN_FLAGS, ar.CREATE_NO_WINDOW | ar.CREATE_NEW_PROCESS_GROUP] and len(fp.calls) == 1


def test_no_adb_device_starts_nothing(tmp_path):
    _store, _o, pkg = _pkg(tmp_path)
    for devices in ((), ('OTHER1',)):
        r, fp, _ev = _fake_runner(tmp_path, devices=devices)
        tr = r.start('try', pkg, accept_risk=True, **_args(tmp_path))
        assert tr.wait(5)
        en = r.start('end', pkg, accept_risk=True, **_args(tmp_path))
        assert en.wait(5)
        assert (tr.outcome, tr.code, en.outcome, en.code) == ('refused', 'no_device', 'not_restored', 'no_device')
        assert fp.calls == [] and not r.busy()

    def broken():
        raise OSError('adb did not answer')
    r = ar.Runner(tmp_path / 'b', adb_devices=broken, program=FAKE_PROGRAM, popen=FakePopen(tmp_path / 'b'),
                  power=FakePower(), lock_path=tmp_path / 'l')
    run = r.start('status', pkg, **_args(tmp_path))
    assert run.wait(5) and run.code == 'no_device' and r._popen.calls == []


@pytest.mark.parametrize('bad', [
    {'verb': 'flash'}, {'adb': Path('adb.exe')}, {'expect_device': 'FAKE 0001'}, {'expect_device': None},
    {'expect_incremental': '38460\r\n'}, {'expect_incremental': ''}, {'label': 'a/b'}, {'writes': '/vendor'}])
def test_bad_arguments_start_nothing(tmp_path, bad):
    _store, _o, pkg = _pkg(tmp_path)
    r, fp, _ev = _fake_runner(tmp_path)
    a = _args(tmp_path)
    verb = bad.pop('verb', 'status')
    a.update(bad)
    with pytest.raises(ar.RunError):
        r.start(verb, pkg, **a)
    with pytest.raises(ar.RunError):
        r.start('status', pkg.folder / 'README.md', **_args(tmp_path))
    assert fp.calls == [] and not r.busy()


def test_program_command_is_this_exe_in_the_hidden_mode(monkeypatch):
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    assert ar.program_command() == [sys.executable, '--analog-run']
    monkeypatch.setattr(sys, 'frozen', False)
    cmd = ar.program_command()
    assert cmd[0] == sys.executable and Path(cmd[-2]).name == 'shramko_goggles_link.py' and cmd[-1] == '--analog-run'


def test_adb_copy_outlives_the_exe_temp_folder(tmp_path, monkeypatch):
    mei = tmp_path / '_MEI1'
    mei.mkdir()
    for n, b in (('adb.exe', b'adb'), ('AdbWinApi.dll', b'api'), ('AdbWinUsbApi.dll', b'usb'), ('ffmpeg.exe', b'f')):
        (mei / n).write_bytes(b)
    got = ar.adb_copy(mei / 'adb.exe', '37.0.3-16887417', tmp_path / 'data')
    assert got == tmp_path / 'data' / 'tools' / 'adb-37.0.3-16887417' / 'adb.exe'
    assert sorted(p.name for p in got.parent.iterdir()) == ['AdbWinApi.dll', 'AdbWinUsbApi.dll', 'adb.exe']
    copies = []
    monkeypatch.setattr(ar.shutil, 'copyfile', lambda s, d: copies.append(Path(s).name))
    ar.adb_copy(mei / 'adb.exe', '37.0.3-16887417', tmp_path / 'data')
    assert copies == []
    (mei / 'AdbWinApi.dll').write_bytes(b'new')
    with pytest.raises(FileNotFoundError):      # the patched copy wrote nothing: only the changed file is copied
        ar.adb_copy(mei / 'adb.exe', '37.0.3-16887417', tmp_path / 'data')
    assert copies == ['AdbWinApi.dll']
    with pytest.raises(ar.RunError):
        ar.adb_copy(mei / 'adb.exe', '../37', tmp_path / 'data')


@pytest.mark.skipif(os.name == 'nt', reason='Windows: a file has no execute permission')
def test_adb_copy_keeps_the_execute_permission(tmp_path):
    mei = tmp_path / '_MEI1'
    mei.mkdir()
    adb = mei / 'adb'
    adb.write_bytes(b'adb')
    adb.chmod(0o755)
    data = tmp_path / 'data'
    got = ar.adb_copy(adb, '37.0.3-16887417', data)
    assert got == data / 'tools' / 'adb-37.0.3-16887417' / 'adb'
    # copyfile gave 0o644: on macOS "adb does not run"
    assert stat.S_IMODE(got.stat().st_mode) == 0o755 and os.access(got, os.X_OK)
    got.chmod(0o644)                 # a copy the old code left: the right bytes, no execute bit
    assert ar.adb_copy(adb, '37.0.3-16887417', data) == got and got.read_bytes() == b'adb'
    assert stat.S_IMODE(got.stat().st_mode) == 0o755 and os.access(got, os.X_OK)
    got.chmod(0o700)
    ar.adb_copy(adb, '37.0.3-16887417', data)     # a copy that runs is left as it is
    assert stat.S_IMODE(got.stat().st_mode) == 0o700


# -- the hidden mode, end to end ---------------------------------------------------------------------------------------
def test_hidden_mode_runs_the_cli_isolated_and_leaves_its_done_marker(tmp_path, real):
    r, rec, _events, pkg, store, script = real
    script({'status': {'probe': True}})
    run = r.start('status', pkg, **_args(tmp_path))
    assert run.wait(60)
    assert (run.outcome, run.rc, run.final['verb'], run.final['state']) == ('done', 0, 'status', 'not_installed')
    marker = json.loads((run.run_dir / ar.DONE_MARKER).read_text(encoding='utf-8'))
    assert marker['rc'] == 0 and json.loads(marker['last_stdout']) == run.final
    assert 'FAKE Shramko Analog FPV Link' in (run.run_dir / ar.RUN_LOG).read_text(encoding='utf-8')
    probe = json.loads((run.run_dir / 'probe.json').read_text(encoding='utf-8'))
    assert probe['sys_path'][0] == str(pkg.entry.parent)
    assert not [p for p in probe['sys_path'] if 'site-packages' in p.lower() or p in (str(REPO), str(FIX), '')]
    assert probe['dont_write_bytecode'] is True and Path(probe['cwd']) == run.run_dir
    assert probe['env']['PYTHONPATH'] is None and probe['env']['ANALOG_LOCK'] == str(tmp_path / 'analog.lock')
    store.verify(pkg.sha256)                                  # nothing written into the package
    assert not (r.base / 'journal.json').exists() and not (tmp_path / 'analog.lock').exists()
    assert rec.verbs == ['status']


def test_hidden_mode_refuses_bad_arguments_before_running_anything(tmp_path):
    _store, _o, pkg = _pkg(tmp_path)
    d = str(pkg.entry.parent)
    out = str(tmp_path / 'runs' / 'x')
    before = list(sys.path)
    for argv in ([d], [d, 'flash', '--out', out], ['relative/dir', 'status', '--out', out],
                 [str(pkg.folder), 'status', '--out', out], [d, 'status'], [d, 'status', '--out', 'runs/x'],
                 [d, 'status', '--out', str(pkg.entry.parent / 'runs')]):
        assert ar.hidden_main(argv) == 64, argv
    assert sys.path == before and not (tmp_path / 'runs').exists() and not (pkg.entry.parent / 'runs').exists()


@pytest.mark.skipif(os.name != 'nt', reason='Windows paths')
def test_isolated_path_is_the_package_and_the_standard_library_only():
    path = ['', r'C:\Py\python313.zip', r'C:\Py\DLLs', r'C:\Py\Lib', r'C:\Py', r'C:\venv', r'C:\venv\Lib\site-packages',
            r'C:\Py\Lib\site-packages', str(REPO), r'C:\Users\x\AppData\Roaming\Python\Python313\site-packages']
    assert ar.isolated_path(r'C:\pkg\v', path, frozen=False, base_prefix=r'C:\Py') == [
        r'C:\pkg\v', r'C:\Py\python313.zip', r'C:\Py\DLLs', r'C:\Py\Lib']
    frozen = [r'C:\T\_MEI1\base_library.zip', r'C:\T\_MEI1\lib-dynload', r'C:\T\_MEI1', r'C:\U\site-packages', '']
    assert ar.isolated_path(r'C:\pkg\v', frozen, frozen=True, meipass=r'C:\T\_MEI1') == [r'C:\pkg\v'] + frozen[:3]


def test_a_broken_read_end_does_not_stop_the_run(tmp_path, real):
    r, _rec, events, pkg, _store, script = real
    script({'status': {'sleep': 1}})
    closed = []

    def on_event(kind, run, data):
        events.append((kind, run, data))
        if kind == 'line' and not closed:
            closed.append(data)
            run.close_reader()
    r.on_event = on_event
    run = r.start('status', pkg, **_args(tmp_path))
    assert run.wait(60) and closed
    assert run.reader_broken and run.outcome == 'done' and run.rc == 0
    assert json.loads((run.run_dir / ar.DONE_MARKER).read_text(encoding='utf-8'))['rc'] == 0


# -- stop and close ----------------------------------------------------------------------------------------------------
def test_stop_half_a_second_into_a_3_s_try_writes_stop_request_then_end_after_try(tmp_path, real):
    r, rec, events, pkg, _store, script = real
    script({'try': {'sleep': 3}})
    tr = r.start('try', pkg, accept_risk=True, **_args(tmp_path))
    time.sleep(0.5)
    assert r.request_stop() is tr and r.request_stop() is tr          # one Stop
    assert (tr.run_dir / ar.STOP_FILE).is_file()
    assert r.close(timeout=90) and tr.done.is_set()
    assert rec.verbs == ['try', 'end', 'status'] and all(o == [] for o in rec.overlap)   # one runner at a time
    assert tr.rc == 0 and tr.stop_run is not None and tr.stop_run.outcome == 'restored'
    assert [e for e in events if e[0] == 'stop_requested'] == [('stop_requested', tr, None)]
    assert r.session is None and r.request_stop() is None


def test_a_try_that_polls_stop_request_ends_by_itself(tmp_path, real):
    r, rec, _events, pkg, _store, script = real
    script({'try': {'hold': True, 'hold_max': 30}})
    tr = r.start('try', pkg, accept_risk=True, **_args(tmp_path))
    deadline = time.monotonic() + 30
    while 'session up' not in (tr.run_dir / ar.RUN_LOG).read_text(encoding='utf-8') and time.monotonic() < deadline:
        time.sleep(0.05)
    t0 = time.monotonic()
    r.request_stop()
    assert r.close(timeout=90)
    assert time.monotonic() - t0 < 20 and tr.rc == 0
    assert 'stop.request seen' in (tr.run_dir / ar.RUN_LOG).read_text(encoding='utf-8')
    assert rec.verbs == ['try', 'end', 'status'] and tr.stop_run.outcome == 'restored'


def test_window_close_during_try_sends_one_stop_and_waits(tmp_path):
    _store, _o, pkg = _pkg(tmp_path)
    r, fp, events = _fake_runner(tmp_path, {'try': {'until_stop': True}})
    tr = r.start('try', pkg, accept_risk=True, **_args(tmp_path))
    assert r.close(timeout=20) and tr.done.is_set()
    assert fp.verbs == ['try', 'end', 'status'] and tr.stop_run.outcome == 'restored'
    assert [e[0] for e in events].count('stop_requested') == 1


def test_window_close_during_a_write_verb_sends_no_stop_and_waits(tmp_path):
    _store, _o, pkg = _pkg(tmp_path)
    r, fp, events = _fake_runner(tmp_path, {'boot-off': {'polls': 30}})
    fp.state = 'on_at_power_on'
    run = r.start('boot-off', pkg, accept_risk=True, **_args(tmp_path))
    assert r.request_stop() is None
    assert r.close(timeout=20) and run.done.is_set()
    assert fp.verbs == ['boot-off', 'status'] and run.outcome == 'restored'
    assert not (run.run_dir / ar.STOP_FILE).exists() and 'stop_requested' not in [e[0] for e in events]
    assert {j['verb'] for j in fp.journals} == {'boot-off', 'status'} and all(j['pid'] for j in fp.journals)
    assert not (r.base / 'journal.json').exists()


def test_close_after_a_try_leaves_its_session_unless_asked(tmp_path):
    _store, _o, pkg = _pkg(tmp_path)
    r, fp, _ev = _fake_runner(tmp_path)
    tr = r.start('try', pkg, accept_risk=True, **_args(tmp_path))
    assert tr.wait(10) and r.close(timeout=5) and fp.verbs == ['try']      # "until you switch the goggles off"
    assert r.close(timeout=20, stop_session=True) and fp.verbs == ['try', 'end', 'status'] and r.session is None


def test_two_threads_one_spawn(tmp_path):
    _store, _o, pkg = _pkg(tmp_path)
    r, fp, _ev = _fake_runner(tmp_path, {'install': {'polls': 50}})
    gate, got = threading.Barrier(2), []

    def go():
        gate.wait()
        try:
            got.append(r.start('install', pkg, accept_risk=True, **_args(tmp_path)))
        except ar.Busy as e:
            got.append(e)
    ts = [threading.Thread(target=go) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    assert r.close(timeout=20)
    assert sorted(type(g).__name__ for g in got) == ['Busy', 'Run'] and fp.verbs == ['install']


def test_another_windows_live_run_starts_nothing(tmp_path):
    _store, _o, pkg = _pkg(tmp_path)
    r, fp, _ev = _fake_runner(tmp_path)
    r.journal.write({'pid': os.getpid(), 'create_time': ar.process_start_time(os.getpid()), 'verb': 'install',
                     'run_dir': str(tmp_path), 'label': 'gl-other', 'started': time.time()})
    with pytest.raises(ar.Busy):
        r.start('status', pkg, **_args(tmp_path))
    assert fp.calls == []


# -- write verbs, 10 minutes -------------------------------------------------------------------------------------------
def test_write_verb_holds_sleep_and_shutdown_block_in_its_waiting_thread(tmp_path):
    _store, _o, pkg = _pkg(tmp_path)
    power = FakePower()
    r, _fp, _ev = _fake_runner(tmp_path, power=power)
    assert r.start('status', pkg, **_args(tmp_path)).wait(10) and power.calls == []
    assert r.start('install', pkg, accept_risk=True, **_args(tmp_path)).wait(10)
    (b, reason, t1), (e, t2) = power.calls
    assert (b, e) == ('begin', 'end') and t1 == t2 != threading.get_ident() and 'install' in reason

    class K32:
        calls = []

        def SetThreadExecutionState(self, flags):          # noqa: N802 - the Windows name
            self.calls.append(flags)
            return 1
    made = []
    pb = ar.PowerBlock(K32(), lambda reason: made.append(reason), lambda: made.append('destroyed'))
    pb.begin('installing')
    pb.end()
    assert K32.calls == [ar.ES_CONTINUOUS | ar.ES_SYSTEM_REQUIRED, ar.ES_CONTINUOUS] == [0x80000001, 0x80000000]
    assert made == ['installing', 'destroyed']


def test_still_working_after_10_minutes_on_a_fake_clock_and_nothing_ended(tmp_path):
    _store, _o, pkg = _pkg(tmp_path)
    ticks = iter(range(0, 10 ** 6, 400))
    r, _fp, events = _fake_runner(tmp_path, {'install': {'polls': 6}}, clock=lambda: next(ticks))
    run = r.start('install', pkg, accept_risk=True, **_args(tmp_path))
    assert run.wait(10) and run.still_working and run.outcome == 'done'
    assert [e[0] for e in events].count('still_working') == 1


# -- the restored rule -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('verb, rc, fin, log, want', [
    ('end', 0, final('end', 'not_installed'), '', 'restored'),
    ('boot-off', 0, final('boot-off', 'installed_not_at_power_on', stock_now=False, needs_power_cycle=False), '',
     'restored'),
    ('remove', 0, final('remove', 'on_at_power_on'), '', 'not_restored'),
    ('end', 0, None, '', 'not_restored'),
    ('end', 0, final('end', 'not_installed', text='NOT FULLY RESTORED: unknown'), '', 'not_restored'),
    ('end', 0, final('end', 'not_installed'), 'x\nNOT FULLY RESTORED: /data/tinkerglass\n', 'not_restored'),
    ('end', 0, final('end', 'not_installed', contract=2), '', 'not_restored'),
    ('end', 0, final('end', 'not_installed', protocol='oneclick/1'), '', 'not_restored'),
    ('end', 0, final('status', 'not_installed'), '', 'not_restored'),
    ('end', 1, final('end', 'not_installed', ok=False), '', 'not_restored'),
    ('end', 0, final('end', 'not_installed', ok='true'), '', 'not_restored'),
    ('end', 0, final('end', 'not_installed', stock_now=False, needs_power_cycle=False), '', 'not_restored'),
    ('install', 0, final('install', 'on_at_power_on'), '', 'done'),
    ('install', 0, final('install', 'paused_after_failed_starts'), '', 'failed'),
    ('try', 3, final('try', None, ok=False, code='wrong_device'), '', 'refused'),
    ('try', 2, final('try', None, ok=False, code='needs_risk'), '', 'needs_risk'),
    ('install', 0, final('install', 'on_at_power_on', result={'wrote': ['/vendor/other']}), '', 'not_as_declared'),
    ('remove', 0, final('remove', 'not_installed', result={'wrote': ['/system/bin/x']}), '', 'not_as_declared'),
])
def test_restored_rule(verb, rc, fin, log, want):
    assert ar.judge(verb, rc, fin, writes=['/vendor/tinkerglass', '/data/tinkerglass'], log_text=log)[0] == want


def test_status_must_agree_after_a_restore_verb():
    assert ar.status_agrees('end', 0, final('status', 'not_installed'))
    assert not ar.status_agrees('end', 0, final('end', 'not_installed'))          # status answering `end`
    assert not ar.status_agrees('remove', 0, final('status', 'on_at_power_on'))
    assert not ar.status_agrees('end', 0, final('status', 'not_installed', text='NOT FULLY RESTORED'))
    assert not ar.status_agrees('end', 1, final('status', 'not_installed'))
    assert ar.parse_final('{"a": 1, "a": 2}') is None and ar.parse_final('{"a": NaN}') is None
    assert ar.parse_final('[1]') is None and ar.parse_final('DONE: ok') is None


def test_remove_that_status_contradicts_is_not_restored_and_exit_0_without_json_too(tmp_path):
    _store, _o, pkg = _pkg(tmp_path)
    r, fp, _ev = _fake_runner(tmp_path, {'status': {'state': 'on_at_power_on'}})
    run = r.start('remove', pkg, accept_risk=True, **_args(tmp_path))
    assert run.wait(10) and (run.outcome, run.code) == ('not_restored', 'status_disagrees')
    assert fp.verbs == ['remove', 'status']
    r, fp, _ev = _fake_runner(tmp_path, {'end': {'final': 'DONE: the goggles are back'}})
    run = r.start('end', pkg, accept_risk=True, **_args(tmp_path))
    assert run.wait(10) and run.outcome == 'not_restored' and run.final is None and fp.verbs == ['end']


# -- the journal and the program's exit path --------------------------------------------------------------------------
def test_journal_is_live_only_for_its_own_process(tmp_path):
    j = ar.Journal(tmp_path / 'journal.json')
    me, created = os.getpid(), ar.process_start_time(os.getpid())
    assert created is not None and j.live() is None
    rec = {'pid': me, 'create_time': created, 'verb': 'install', 'run_dir': str(tmp_path), 'started': time.time()}
    j.write(rec)
    assert j.live() == rec
    j.write(dict(rec, create_time=created + 1))                       # the pid was reused
    assert j.live() is None
    j.write(dict(rec, pid=0x7FFFFFF0))
    assert j.live() is None
    j.write(dict(rec, pid=None))                                      # cut between the journal and the spawn
    assert j.live() is not None and j.live(now=time.time() + ar.SPAWN_GRACE_S + 1) is None
    (tmp_path / ar.DONE_MARKER).write_text('{}', encoding='utf-8')
    assert j.live() is None
    j.path.write_text('{not json', encoding='utf-8')
    assert j.live() is None
    j.clear()
    j.clear()


def test_kill_server_is_skipped_while_an_analog_step_runs(tmp_path, monkeypatch):
    import shramko_goggles_link as sl
    import winpnp
    mei = tmp_path / '_MEI1'
    mei.mkdir()
    (mei / 'adb.exe').write_bytes(b'fake adb, never run\n')
    monkeypatch.setattr(sys, '_MEIPASS', str(mei), raising=False)
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    monkeypatch.setattr(winpnp, '_processes', lambda: [(4242, 'adb.exe')])
    monkeypatch.setattr(winpnp, '_process_path', lambda pid: str(mei / 'adb.exe'))
    calls = []
    monkeypatch.setattr(subprocess, 'run', lambda argv, **kw: calls.append(list(argv)))
    j = ar.Journal(ar.default_base() / 'journal.json')
    assert str(j.path).startswith(str(tmp_path))
    j.write({'pid': os.getpid(), 'create_time': ar.process_start_time(os.getpid()), 'verb': 'install',
             'run_dir': str(tmp_path), 'label': 'gl-t', 'started': time.time()})
    sl._stop_bundled_adb()                       # the window's exit path after a host exception during install
    assert calls == []
    j.clear()
    sl._stop_bundled_adb()
    assert calls == [[str(mei / 'adb.exe'), 'kill-server']]
    host = (REPO / 'gui' / 'host.py').read_text(encoding='utf-8')
    assert 'sl._stop_bundled_adb()' in host


def test_launcher_dispatches_the_hidden_mode_before_anything_else():
    tree = ast.parse((REPO / 'shramko_goggles_link.py').read_text(encoding='utf-8'))
    body = [n for n in tree.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    i = next(k for k, n in enumerate(body) if not isinstance(n, (ast.Import, ast.ImportFrom)))
    src = ast.unparse(body[i])
    assert isinstance(body[i], ast.If) and "__name__ == '__main__'" in src and "sys.argv[1:2] == ['--analog-run']" in src
    assert 'from gui.analog_runner import hidden_main' in src and 'sys.exit(hidden_main(sys.argv[2:]))' in src
    assert {a.name for n in body[:i] for a in n.names} <= {'math', 'os', 'platform', 'subprocess', 'sys', 'time',
                                                            'Path'}
