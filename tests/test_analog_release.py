"""Lane 171-analog stage 6b-1: the panel's wiring into the window, the real channel serial 1 and package v0.5.1-alpha
(zip 570d9d16), the writes allowlist, no --channel, and the CLI changes 1-7 of the analog release (13.12).

No network, no adb, no goggles: the channel bytes are the real published file kept in the repo as the built-in copy,
the CLI runs are the fake Popen of tests/test_analog_runner.py.
"""
import hashlib
import inspect
import json
import re
import time
import types
from pathlib import Path

import pytest

import test_analog_read as tar
import test_analog_runner as tr
from test_analog_runner import no_force, real  # noqa: F401 - fixtures: the fake host over the fake package
import gui.jsapi as js
from gui import analog as an
from gui import analog_channel as ch
from gui import analog_runner as ar
from gui import host
from gui import stream
from test_gui_spec_lane_modules import _spec_hiddenimports

# the standard modules the v0.5.1-alpha package imports (all 7 .py files of zip 570d9d16, read with ast)
ANALOG_STDLIB = ('argparse', 'collections', 'contextlib', 'ctypes', 'hashlib', 'io', 'json', 'ntpath', 'os', 'pathlib',
                 're', 'shutil', 'struct', 'subprocess', 'sys', 'tempfile', 'threading', 'time', 'uuid', 'zipfile')


# -- item 1: Desktop.analog, set_active with the PC screen's Session.busy, stream texts, hiddenimports ------------------
class _Session:
    def __init__(self):
        self.is_busy = False

    def busy(self):
        return self.is_busy

    def clean_stop(self, reason):
        return js.ok(clean=True, text='')


def test_desktop_makes_the_panel_active_with_the_sessions_busy(tmp_path, monkeypatch):
    monkeypatch.setattr(an, 'ACTIVE', None)
    w = tar.World(tmp_path)
    s = _Session()
    d = js.Desktop(js.HomeApi(), js.GogglesApi(), js.ReportApi(), s, analog=w.api)
    assert isinstance(d.analog, an.AnalogPage) and d.analog._api is w.api and an.ACTIVE is w.api
    assert w.api._session_busy == s.busy                    # the PC screen's own Session.busy, not the World's fake
    s.is_busy = True
    r = w.api.check()
    assert not r['ok'] and r['code'] == 'pc_screen' and w.fp.calls == []   # a running PC screen: the panel waits
    s.is_busy = False
    assert w.api.check()['ok'] is True


def test_desktop_without_a_panel_keeps_the_contract(monkeypatch):
    monkeypatch.setattr(an, 'ACTIVE', None)
    d = js.Desktop(js.HomeApi(), js.GogglesApi(), js.ReportApi(), _Session())
    assert not hasattr(d, 'analog') and an.ACTIVE is None
    assert js.public_methods(js.Desktop) == {'api_version': '(self)', 'version': '(self)', 'closing': '(self)'}


def test_host_build_wires_the_window_panel(tmp_path, monkeypatch):
    from test_gui_adversary import fake_analog_panel
    from test_gui_clean_stop import FakeCore
    monkeypatch.setattr(an, 'ACTIVE', None)
    spawned = []
    monkeypatch.setattr(host, 'analog_panel', fake_analog_panel(tmp_path, spawned))
    program = host.build([], guard='held', core=FakeCore())
    page = program.desktop.analog
    api = page._api
    assert isinstance(page, an.AnalogPage) and isinstance(api, an.AnalogApi) and an.ACTIVE is api
    assert api._session_busy == program.session.busy
    assert an.pc_screen_gate() is None and spawned == []


def test_window_api_builds_the_production_parts_without_reading_anything(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    calls = []
    monkeypatch.setattr(ch.ChannelStore, 'refresh', lambda self: calls.append('refresh'))
    api = an.window_api(emit=lambda *a: None)
    assert isinstance(api._runner, ar.Runner) and isinstance(api._packages, ch.PackageStore)
    assert calls == [] and list(tmp_path.iterdir()) == []   # no channel fetch, no folder made before the page asks


def test_analog_texts_are_known_stream_sentences():
    assert stream._KNOWN[stream.ANALOG_BUSY_TEXT] == 'py.stream.analog_busy'
    assert stream._KNOWN[stream.ANALOG_AFTER_TRY_TEXT] == 'py.stream.analog_after_try'


def test_the_page_sees_only_the_page_methods_of_the_panel(tmp_path, monkeypatch):
    """7a major: pywebview exposes every public method of Desktop.analog; closing() (ends a Try and waits),
    pc_screen_gate(), facts() and status() are Python's own (gui/report.py rule, adversary M3)."""
    from test_gui_adversary import exposed_functions
    monkeypatch.setattr(an, 'ACTIVE', None)
    w = tar.World(tmp_path)
    d = js.Desktop(js.HomeApi(), js.GogglesApi(), js.ReportApi(), _Session(), analog=w.api)
    names = {n.split('.', 1)[1] for n in exposed_functions(types.SimpleNamespace(analog=d.analog))}
    assert names == set(js.public_methods(js.AnalogApi)) and 'analog' in js.NAMESPACES
    assert not names & {'closing', 'pc_screen_gate', 'facts', 'status', 'choose_row', 'set_active'}
    assert d.analog.snapshot()['state'] == 'idle' and d.analog.check()['ok'] is True   # the panel answers


def test_the_build_has_the_panel_modules_and_the_packages_stdlib(tmp_path):
    listed = _spec_hiddenimports(tmp_path)
    assert {'gui._ed25519', 'gui.analog', 'gui.analog_channel', 'gui.analog_runner'} <= listed
    assert set(ANALOG_STDLIB) <= listed, sorted(set(ANALOG_STDLIB) - listed)


def test_the_page_sweep_of_the_panel_spawns_nothing_before_a_check(tmp_path, monkeypatch):
    """Every analog method the page can call (pywebview's exposure walk), with odd arguments, on a fresh panel: no CLI
    run, no session of the PC screen."""
    from test_gui_adversary import exposed_functions
    w = tar.World(tmp_path, nodes=[])
    fns = exposed_functions(types.SimpleNamespace(analog=an.AnalogPage(w.api)))
    assert {'analog.check', 'analog.install', 'analog.start', 'analog.remove'} <= set(fns)
    for name, fn in sorted(fns.items()):
        n = len([p for p in inspect.signature(fn).parameters.values() if p.default is p.empty])
        for arg in (None, True, 'R1', '--channel', 0):
            try:
                fn(*([arg] * n))
            except Exception:  # noqa: BLE001 - a refusal by exception is fine; only runs count
                pass
    assert w.fp.calls == []


# -- item 2: the writes allowlist against the real channel's lists -----------------------------------------------------
# `writes` of the three versions in the real channel serial 1 (analog repo branch `channel`, 13.12)
REAL_WRITES = {
    'v0.5.1-alpha': ['/cache/upgrade_test/', '/data/local/tmp/', '/data/tinkerglass/', '/data/vendor/tinkerglass/',
                     '/mnt/media_rw/sdcard0/DCIM/', '/vendor/tinkerglass/'],
    'v0.4.2-alpha': ['/data/local/tmp/shramko-v04/'],
    'v0.3.1-alpha': ['/data/local/tmp/', '/tmp/odji_rows.shm'],
}


@pytest.mark.parametrize('version', sorted(REAL_WRITES))
def test_every_real_writes_list_is_inside_the_allowlist(version):
    writes = REAL_WRITES[version]
    assert ch.writes_ok(writes) is True, [w for w in writes if not ch.write_allowed(w)]
    for w in writes:                                        # each one alone, too
        assert ch.writes_ok([w]) is True, w


def test_a_trailing_slash_names_a_folder_and_only_one():
    assert ch.write_allowed('/cache/upgrade_test/') and ch.write_allowed('/mnt/media_rw/sdcard0/DCIM/')
    for bad in ('/cache/upgrade_test//', '/cache/', '/mnt/media_rw/', '/tmp/', '/tmp/odji_rows.shm/', '//',
                '/cache/upgrade_test/../', '/system/', '/data/local/tmp/radio/'):
        assert ch.write_allowed(bad) is False, bad


def test_a_run_inside_folders_declared_with_a_slash_is_as_declared():
    writes = REAL_WRITES['v0.5.1-alpha']
    assert ch.wrote_as_declared(writes, ['/cache/upgrade_test/upgrade_info', '/cache/upgrade_test/.tmp.123',
                                         '/vendor/tinkerglass/current/bin/tgd', '/data/vendor/tinkerglass',
                                         '/mnt/media_rw/sdcard0/DCIM/100MEDIA/DJI_0001.MP4', '/data/tinkerglass/'])
    assert not ch.wrote_as_declared(writes, ['/tmp/odji_rows.shm'])           # allowed, but not this version's
    assert not ch.wrote_as_declared(writes, ['/cache/upgrade_testX'])
    assert not ch.wrote_as_declared(REAL_WRITES['v0.4.2-alpha'], ['/data/local/tmp/other'])
    assert ch.wrote_as_declared(REAL_WRITES['v0.3.1-alpha'], ['/tmp/odji_rows.shm', '/data/local/tmp/x'])


# -- item 3: the real channel serial 1 (a fixture since D1; the built-in copy is serial 2) ---------------------
SERIAL1 = Path(__file__).resolve().parent / 'fixtures' / 'analog' / 'channel_serial1.json'
SERIAL2 = Path(__file__).resolve().parent / 'fixtures' / 'analog' / 'channel_serial2.json'
REAL_SHA = '570d9d16e2cef25622d6fd1a2daa2a6a9259019d3d74838fecda057f327ce741'     # v0.5.1-alpha zip, 1731189 bytes
REAL_ADB = '37.0.3-16887417'


@pytest.fixture(scope='module')
def real_channel():
    return SERIAL1.read_bytes(), SERIAL1.with_name(SERIAL1.name + '.sig').read_bytes()


def _real_view(real_channel, ggl_version='1.7.1'):
    now = time.time()
    return ch.ChannelView('online', ch.check_bytes(*real_channel), None, validated_at=now, now=now,
                          ggl_version=ggl_version, adb_version=REAL_ADB)


def test_the_serial_1_fixture_is_the_signed_channel_serial_1(real_channel):
    data, sig = real_channel
    assert hashlib.sha256(data).hexdigest().startswith('9e60b8e2')            # the published bytes (raw = jsDelivr)
    assert ch.signer_of(data, sig) == 'mainpc-2026-12'                         # our verifier, the main PC's key
    doc = ch.check_bytes(data, sig)
    assert doc['serial'] == 1 and doc['contract'] == 1 and doc['signer'] == 'mainpc-2026-12'
    assert ch.signer_of(data.replace(b'"serial": 1', b'"serial": 2'), sig) is None


def test_every_real_field_is_one_the_parser_reads(real_channel):
    raw = json.loads(real_channel[0])
    assert set(raw) == {'contract', 'firmwares', 'published', 'serial', 'type'}
    src = inspect.getsource(ch._version_entry)
    for fw in raw['firmwares']:
        assert set(fw) == {'incremental', 'name', 'versions'}
        for v in fw['versions']:
            assert [k for k in v if "'%s'" % k not in src] == [], v['version']   # no real field the parser ignores
            assert set(v['entry']) == {'kind', 'path', 'protocol'}
            assert 'needs_channel' not in v                                     # contract 1 has none
            assert v['writes'] == REAL_WRITES[v['version']]


def test_the_real_channel_runs_v051_on_38460_with_try_and_keep(real_channel):
    g = _real_view(real_channel).for_goggles('e3t_zv902', '38460')
    m = g['main']
    assert g['known'] and g['fw_name'] == '01.00.1600' and g['others'] == []
    assert m['version'] == 'v0.5.1-alpha' and m['zip_sha256'] == REAL_SHA and m['zip_size'] == 1731189
    assert m['entry'] == {'kind': 'python', 'path': 'analog-v0.5.1-alpha/v0.5.1/analog_cli.py',
                          'protocol': 'menu-cli/1'}
    assert m['runnable'] is True and m['why_not'] == [] and m['cards'] == ['temporary', 'permanent']
    assert len(m['limits']) == 6 and all(isinstance(t, str) and t for t in m['limits'])       # all six shown
    assert m['headline'] and m['status_text'] and m['needs_channel'] is False
    # this checkout still says 1.7.0: the channel asks for 1.7.1, so nothing starts until the release bump
    old = _real_view(real_channel, ggl_version='1.7.0').for_goggles('e3t_zv902', '38460')['main']
    assert old['cards'] == [] and 'program' in old['why_not']


def test_the_real_channel_lists_the_1400_versions_with_no_start(real_channel):
    v = _real_view(real_channel)
    g = v.for_goggles('e3t_zv902', '32055')
    assert g['known'] and g['fw_name'] == '01.00.1400'
    assert g['main']['version'] == 'v0.4.2-alpha' and [o['version'] for o in g['others']] == ['v0.3.1-alpha']
    for o in [g['main']] + g['others']:
        assert o['cards'] == [] and 'protocol' in o['why_not'] and o['headline'] and o['limits'] and o['status_text']
    assert v.known_firmware_names() == ['01.00.1600', '01.00.1400']


def test_the_builtin_copy_is_the_serial_floor_and_texts_only(tmp_path):
    def offline(url, timeout=None):
        raise OSError('offline')
    store = ch.ChannelStore(tmp_path, urlopen=offline, adb_version=REAL_ADB, ggl_version='1.7.1',
                            builtin_path=SERIAL1)
    assert store.stored_serial() == 1
    v = store.refresh()
    assert v.source == 'builtin' and v.channel['serial'] == 1 and not v.downloads_allowed
    m = v.for_goggles('e3t_zv902', '38460')['main']
    assert m['version'] == 'v0.5.1-alpha' and len(m['limits']) == 6 and m['cards'] == []    # texts only, no Start


def test_the_builtin_copy_is_the_signed_channel_serial_2(tmp_path):
    # lead decision D1 (14.12): the built-in copy is the published serial 2, byte for byte (cdn.json, cdn.sig)
    data = ch.BUILTIN_COPY.read_bytes()
    sig = ch.BUILTIN_COPY.with_name(ch.BUILTIN_COPY.name + '.sig').read_bytes()
    assert data == SERIAL2.read_bytes() and sig == SERIAL2.with_name(SERIAL2.name + '.sig').read_bytes()
    assert hashlib.sha256(data).hexdigest().startswith('fa521d00')
    doc = ch.check_bytes(data, sig)
    assert doc['serial'] == 2 and doc['signer'] == 'mainpc-2026-12'

    def offline(url, timeout=None):
        raise OSError('offline')
    store = ch.ChannelStore(tmp_path, urlopen=offline, adb_version=REAL_ADB, ggl_version='1.7.1')
    assert store.stored_serial() == 2
    v = store.refresh()
    assert v.source == 'builtin' and v.channel['serial'] == 2 and not v.downloads_allowed
    g = v.for_goggles('e3t_zv902', '38460')
    versions = [g['main']['version']] + [o['version'] for o in g['others']]
    assert 'v0.5.2-alpha' in versions and 'v0.5.1-alpha' in versions
    assert all(o['cards'] == [] for o in [g['main']] + g['others'])                  # texts only, no Start


def test_the_build_ships_the_builtin_copy_and_its_signature():
    spec = (ch.BUILTIN_COPY.parents[1] / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    for name in ('analog_channel_builtin.json', 'analog_channel_builtin.json.sig'):
        assert "(os.path.join(ROOT, 'gui', '%s'), 'gui')" % name in spec, name


# -- item 4: contract 1 has no needs_channel, menu-cli/1 no --channel: nothing passes --channel or --band -------------------
def test_a_needs_channel_version_is_never_startable(tmp_path):
    doc = tr.kit.channel(serial=5)
    for v in doc['firmwares'][0]['versions']:
        v['needs_channel'] = True
    w = tar.World(tmp_path, chan=tar.view(doc))
    w.api.check()
    main = w.api._read['main']
    assert main['runnable'] is False and 'needs_channel' in main['why_not'] and main['cards'] == []
    r = w.api.start(consent=True)
    assert not r['ok'] and r['code'] == 'not_startable'
    assert 'band' not in inspect.signature(w.api.start).parameters
    assert 'try' not in w.fp.verbs                           # (not runnable = no maintenance package either)


def test_no_cli_call_carries_a_channel_or_a_band(tmp_path):
    w = tar.World(tmp_path)
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    argvs = [a for a, _kw in w.fp.calls]
    assert 'try' in w.fp.verbs and argvs
    assert not [a for a in argvs if any(x.startswith(('--channel', '--band')) for x in a)]
    p = inspect.signature(ar.Runner.params).parameters
    assert 'channel' not in p and 'band' not in p
    with pytest.raises(TypeError):
        ar.Runner.params('try', None, channel='R1', **tr._args(tmp_path))


def test_the_panel_modules_have_no_channel_argument_left():
    for mod in (an, ar, ch):
        src = inspect.getsource(mod)
        assert "'--channel'" not in src and "'--band'" not in src and 'channel_arg' not in src, mod.__name__


# -- item 5: CLI changes 1-7 of the analog release (menu-cli/1 at zip 570d9d16) ----------------------------------------
CLI_SERIAL = re.compile(r'[A-Za-z0-9._:][A-Za-z0-9._:-]{0,63}')         # analog_cli.py SERIAL_RE (line 69)
CLI_INCREMENTAL = re.compile(r'[0-9]{1,12}')                             # INCREMENTAL_RE (line 70)
CLI_LABEL = re.compile(r'[A-Za-z0-9._-]{1,40}')                          # its --label check (line 344)
SAMPLES = ('FAKE0001', 'a', 'a' * 64, 'a' * 65, '-x', '--adb', ':x', '.x', 'emulator-5554', '192.168.1.5:5555', 'a b',
           'a\n', '', '\u00fc', '0', '1' * 12, '1' * 13, '12a', 'gl-20261213-101010-abcdef', 'a/b', 'x' * 40, 'x' * 41,
           'a;b', 'a=b')
DISARM_TEXT = ("installed and running, but tinkerglass' own USB mode could not be turned off (no answer), so it no "
               'longer starts at power-on: run usb-off, then boot-on')    # analog_menu.py 570d9d16 lines 677-678
DJI_TEXT = ('DJI Assistant 2 or its DJIService is running: close DJI Assistant 2 first; never start this during a '
            'firmware update; nothing was changed')                       # analog_cli.py, CLI change 2


def test_our_patterns_are_the_clis():
    for s in SAMPLES:
        assert bool(ar._SERIAL.match(s)) == bool(CLI_SERIAL.fullmatch(s)), repr(s)
        assert bool(ar._INCREMENTAL.match(s)) == bool(CLI_INCREMENTAL.fullmatch(s)), repr(s)
        assert bool(ar._LABEL.match(s)) == bool(CLI_LABEL.fullmatch(s)), repr(s)
        assert ar.serial_ok(s) == bool(CLI_SERIAL.fullmatch(s)), repr(s)


def test_every_value_we_pass_matches_the_cli_patterns(tmp_path):
    w = tar.World(tmp_path)
    w.api.check()
    assert w.api.install(consent=True)['ok']
    w.wait_state('installed')
    assert w.fp.verbs == ['status', 'status', 'install', 'status', 'usb-off']
    for a, _kw in w.fp.calls:
        assert '--expect-device' in a and '--expect-incremental' in a and '--label' in a
        for opt, pat in (('--expect-device', CLI_SERIAL), ('--serial', CLI_SERIAL),
                         ('--expect-incremental', CLI_INCREMENTAL), ('--label', CLI_LABEL)):
            if opt in a:
                assert pat.fullmatch(a[a.index(opt) + 1]), (opt, a)
    a = tr._args(tmp_path)
    _s, _o, pkg = tr._pkg(tmp_path)
    for bad in ('-x', 'a' * 65, 'a b', ''):
        with pytest.raises(ar.RunError):
            ar.Runner.params('status', pkg, **dict(a, expect_device=bad))


class _OddSerialAdb(tar.FakeAdb):
    def devices(self):          # 171-multi-panel: the panel takes the serial from adb's one row (gui/analog.one_adb)
        return [('-oddserial', st, d) for _s, st, d in super().devices()]


def test_a_serial_the_cli_would_refuse_is_never_passed(tmp_path):
    w = tar.World(tmp_path, adb=_OddSerialAdb())
    w.api.check()
    assert w.api._read['ok'] is False and w.api._read['why'] == 'serial'
    assert w.fp.calls == []


@pytest.mark.parametrize('verb, outcome', [('status', 'refused'), ('install', 'refused'), ('end', 'not_restored')])
def test_exit_64_is_a_usage_refusal(verb, outcome):
    assert ar.judge(verb, 64, None) == (outcome, 'usage')
    assert ar.judge(verb, 64, tr.final(verb, 'not_installed')) == (outcome, 'usage')


def test_exit_64_of_the_status_before_install_refuses_with_usage(tmp_path):
    w = tar.World(tmp_path)
    w.api.check()
    w.fp.script['status'] = {'rc': 64, 'final': ''}
    r = w.api.install(consent=True)
    assert not r['ok'] and r['code'] == 'usage' and r['last']['outcome'] == 'refused'
    assert 'install' not in w.fp.verbs


@pytest.mark.parametrize('code, text, panel', [
    ('tampered', 'these files differ from the pinned SHA-256: analog_cli.py; download the release again', 'tampered'),
    ('busy', 'another session holds C:/T/shramko-analog-goggles.lock (pid 1); if none runs, delete that folder',
     'cli_busy'),
])
def test_tampered_and_busy_at_check_each_have_their_code(tmp_path, code, text, panel):
    w = tar.World(tmp_path, script={'status': {'rc': 3, 'final': tr.final('status', None, ok=False, code=code,
                                                                           text=text, result=None)}})
    w.api.check()
    assert w.api._read['status_why'] == panel
    last = w.api.snapshot()['last']
    assert last['code'] == panel and last['text'] == text and last['outcome'] == 'refused'


@pytest.mark.parametrize('text, panel', [(DJI_TEXT, 'dji_assistant'),
                                         ('more than one adb device: leave only the DJI Goggles 3 connected',
                                          'refused')])
def test_a_refused_install_keeps_the_clis_sentence(tmp_path, text, panel):
    w = tar.World(tmp_path, script={'install': {'rc': 3, 'final': tr.final(
        'install', 'not_installed', ok=False, code='refused', text=text, result=None)}})
    w.api.check()
    assert w.api.install(consent=True)['ok']
    w.wait_state('error')
    s = w.api.snapshot()
    assert s['last_code'] == panel and s['last']['text'] == text and s['last']['outcome'] == 'refused'
    assert 'usb-off' not in w.fp.verbs


def test_after_a_failed_install_the_panel_has_where_the_goggles_are(tmp_path):
    fin = tr.final('install', 'installed_not_at_power_on', ok=False, code='failed', text=DISARM_TEXT, result=None,
                   tinkerglass_usb={'now': True, 'at_power_on': False}, stock_now=False, needs_power_cycle=True,
                   left=['/data/local/tmp/tg.tmp'])
    w = tar.World(tmp_path, script={'install': {'rc': 1, 'final': fin}})
    w.api.check()
    assert w.api.install(consent=True)['ok']
    w.wait_state('error')
    last = w.api.snapshot()['last']
    assert last == {'verb': 'install', 'outcome': 'failed', 'code': 'failed', 'rc': 1, 'text': DISARM_TEXT,
                    'state': 'installed_not_at_power_on', 'tinkerglass_usb': {'now': True, 'at_power_on': False},
                    'stock_now': False, 'needs_power_cycle': True, 'left': ['/data/local/tmp/tg.tmp']}
    assert 'usb-off' not in w.fp.verbs                        # the disarm message says what to run; nothing chained


def test_run_facts_take_only_plain_values():
    run = types.SimpleNamespace(verb='end', outcome='failed', code='failed', rc=1, final={
        'text': 'a\x1b[31mb\nc' + 'x' * 900, 'state': 'flashing', 'tinkerglass_usb': {'now': 'yes'},
        'stock_now': 1, 'needs_power_cycle': None, 'result': {'left': ['/x', 3, '/y\x00']}})
    f = an.run_facts(run)
    assert f['text'].startswith('a [31mb c') and len(f['text']) == an.TEXT_CAP
    assert f['state'] is None and f['tinkerglass_usb'] == {'now': None, 'at_power_on': None}
    assert f['stock_now'] is None and f['needs_power_cycle'] is None and f['left'] == ['/x', '/y ']
    assert an.run_facts(types.SimpleNamespace(verb='end', outcome='failed', code=None, rc=None, final=None))['text'] \
        is None


def test_nothing_of_ours_is_written_inside_the_unpacked_package(tmp_path, real):  # noqa: F811 - the fixture
    """CLI change 3: any unlisted executable in the package folder is `tampered`; we keep every file of ours outside
    it (run folders under the runner's base, never `runs/` there either)."""
    r, _rec, _events, pkg, store, script = real
    before = sorted(str(p.relative_to(pkg.folder)) for p in pkg.folder.rglob('*'))
    for verb in ('status', 'install', 'remove'):
        run = r.start(verb, pkg, accept_risk=True, **tr._args(tmp_path))
        assert run.wait(60) and run.spawned, verb
        assert pkg.folder not in run.run_dir.parents
    assert sorted(str(p.relative_to(pkg.folder)) for p in pkg.folder.rglob('*')) == before
    store.verify(pkg.sha256)
