"""orchestrator/analog_menu.py: tinkerglass' analog in the goggles' own menu. Fakes only: no adb, no goggles."""
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

import pytest

import analog_menu as am


@pytest.fixture(autouse=True)
def _no_usb_reads(monkeypatch):
    """tinkerglass_guard reads this PC's USB state: the fakes say no tinkerglass USB mode unless a test says so."""
    monkeypatch.setattr(am.tinkerglass_guard, 'present', lambda *a, **k: False)

ROOT = Path(__file__).resolve().parent.parent
ZIP = ROOT / 'goggles-mods' / 'dist-tinkerglass' / am.PINNED_ZIP
GOLD = ROOT / 'tests' / 'fixtures' / 'tinkerglass_plan'
IID = 'a' * 32

PROPS_1600 = {'ro.product.device': 'e3t_zv902', 'ro.dji.build.version': '10.00.67.17',
              'ro.build.version.incremental': '38460'}
PROPS_1400 = {'ro.product.device': 'e3t_zv902', 'ro.dji.build.version': '10.00.60.00',
              'ro.build.version.incremental': '32055'}


class FakeGoggles:
    """Answers the shell like the goggles with tinkerglass' tgd; records every call."""

    def __init__(self, props=None, triggers=None, healthy=True, installed=False, previous=None):
        self.props = dict(props or PROPS_1600)
        self.triggers = dict(triggers if triggers is not None else
                             {'upgrade_info': b'tag\n', 'UP_INFO_BLK_UP_TEST_SAVED_CMD': b'setprop ctl.x\n'})
        self.healthy, self.installed, self.previous = healthy, installed, previous
        self.running = self.armed = self.disabled = self.ram = False
        self.left = set()                   # folders an earlier try left (power-off ended it): VENDOR_ROOT, DATA_ROOT
        self.shells, self.pushes, self.pulls = [], [], []
        self.removed_triggers_on_uninstall = True
        self.deny_cache = False             # /cache/upgrade_test closed to adb (enforcing on a stock boot)
        self.broken_tgd = False             # its tgd answers nothing usable

    def status_json(self):
        return {'ok': True, 'installed': self.installed, 'armed': self.armed, 'disabled': self.disabled,
                'attempts': 0, 'attempts_max': 2, 'ram': self.ram,
                'session': {'running': self.running, 'info': 'ui=1 healthy=1' if self.healthy and self.running else 'ui=1'}}

    def shell(self, cmd, check=False, timeout=60):
        self.shells.append(cmd)
        c = cmd[len(am.ULIMIT):] if cmd.startswith(am.ULIMIT) else cmd
        m = re.match(r'getprop (\S+)', c)
        if m:
            return self.props.get(m.group(1), '') + '\n'
        m = re.match(r"sha256sum '?(/cache/upgrade_test/(\w+))'? ", c + ' ')
        if m:
            d = self.triggers.get(m.group(2))
            return ('%s  %s\n' % (hashlib.sha256(d).hexdigest(), m.group(1))) if d is not None else 'No such file\n'
        m = re.match(r"sha256sum '?(/data/local/tmp/shramko-analog-menu/backup/(\w+))", c)
        if m and m.group(2) in self.triggers:
            return '%s  x\n' % hashlib.sha256(self.triggers[m.group(2)]).hexdigest()
        if c.startswith('wc -c <'):
            name = re.search(r'/(\w+)\'?$', c).group(1)
            return '%d\n' % len(self.triggers.get(name, b''))
        if c.startswith('if [ -x'):
            if self.installed and self.broken_tgd:
                return 'Segmentation fault\n'
            return json.dumps(self.status_json()) + '\n' if self.installed else am.NO_TGD + '\n'
        m = re.match(r"cat '?/cache/upgrade_test/(\w+)'? 2>", c)
        if m:
            if self.deny_cache:
                return 'cat: /cache/upgrade_test/%s: Permission denied\n' % m.group(1)
            return self.triggers.get(m.group(1), b'').decode('utf-8', 'replace')
        if c.startswith('cat') and 'manifest.json' in c:
            return self.manifest or ''
        if '/files/bin/tgd commit' in c:
            self.installed, self.ram = True, c.rstrip().endswith('--ram 2>&1')
            return json.dumps({'ok': True, 'install_id': IID, 'previous': self.previous, 'ram': self.ram}) + '\n'
        if c.startswith('for p in'):
            return ''.join(x + '\n' for x in sorted(self.left))
        if c.startswith('runcon') and 'start --detach' in c:
            self.running = True
            return json.dumps({'ok': True}) + '\n'
        if ' settle ' in c:
            self.armed = c.rstrip().endswith(" arm 2>&1")
            return json.dumps({'ok': True, 'boot': 'armed' if self.armed else 'off'}) + '\n'
        if ' revert ' in c:
            return json.dumps({'ok': True, 'swapped': bool(self.previous)}) + '\n'
        if re.search(r"tinkerglass-tgd\.\w+'? uninstall", c):
            self.installed = self.running = self.armed = self.ram = False
            self.left = set()
            if self.removed_triggers_on_uninstall:     # tgd's boot_trigger_remove: its own start lines only
                self.triggers = {k: v for k, v in self.triggers.items() if not any(x.encode() in v for x in am.TG_MARKS)}
            return json.dumps({'ok': True, 'left': 0}) + '\n'
        if c.startswith("[ -e '/vendor/tinkerglass/current']"):
            return 'THERE\n' if self.installed else ''
        for verb, eff in (('stop', lambda: setattr(self, 'running', False)), ('safe on', lambda: setattr(self, 'disabled', True)),
                          ('safe off', lambda: setattr(self, 'disabled', False)), ('disarm', lambda: setattr(self, 'armed', False)),
                          ('arm', lambda: setattr(self, 'armed', True))):
            if re.search(r'/bin/tgd %s 2>&1$' % verb, c):
                eff()
                return json.dumps({'ok': True, 'boot': 'x'}) + '\n'
        return ''

    manifest = ''

    def push(self, local, remote):
        self.pushes.append((remote, Path(local).read_bytes()))
        if remote.endswith('backup/manifest.json'):
            self.manifest = Path(local).read_text(encoding='utf-8')

    def pull(self, remote, local):
        self.pulls.append(remote)
        Path(local).write_bytes(self.triggers[remote.rsplit('/', 1)[1]])


@pytest.fixture(autouse=True)
def _no_real_selinux(monkeypatch):
    monkeypatch.setattr(am, '_permissive', lambda adb, log: None)
    monkeypatch.setattr(am, '_restore', lambda adb, log: None)
    monkeypatch.setattr(am, 'SLEEP', lambda s: None)
    t = [0.0]
    monkeypatch.setattr(am, 'CLOCK', lambda: t.__setitem__(0, t[0] + 5) or t[0])


# ------------------------------------------------------------------------------------------------ route
def test_route_by_firmware():
    assert am.route(FakeGoggles())['route'] == 'menu'
    assert am.route(FakeGoggles(PROPS_1400))['route'] == 'pc'
    assert am.route(FakeGoggles(dict(PROPS_1600, **{'ro.build.version.incremental': '1'})))['route'] == 'unsupported'
    assert am.route(FakeGoggles(dict(PROPS_1600, **{'ro.dji.build.version': '9'})))['route'] == 'unsupported'


def test_other_model_refused():
    with pytest.raises(am.AnalogMenuError, match='not DJI Goggles 3'):
        am.route(FakeGoggles(dict(PROPS_1600, **{'ro.product.device': 'something_else'})))


@pytest.mark.parametrize('props', [PROPS_1400, dict(PROPS_1600, **{'ro.build.version.incremental': '1'})])
def test_install_refused_on_1400_and_unknown_and_sends_no_write(props, tmp_path):
    g = FakeGoggles(props)
    with pytest.raises(am.AnalogMenuError, match='nothing was changed'):
        am.install(g, str(ZIP), backup_dir=str(tmp_path))
    assert g.pushes == [] and not any('mkdir' in c or 'commit' in c for c in g.shells)


# ------------------------------------------------------------------------------------------------ bundle
def test_pinned_bundle_verifies():
    b = am.verify_bundle(str(ZIP))
    assert b['meta']['version'] == '0.3.0-dev-f5042f0' and 'mods/analog/bin/channels' in b['files']


def test_wrong_zip_refused(tmp_path):
    z = tmp_path / 'x.zip'
    z.write_bytes(b'not a zip')
    with pytest.raises(am.AnalogMenuError, match='not the pinned'):
        am.verify_bundle(str(z))


def test_tampered_file_refused(tmp_path, monkeypatch):
    # same bundle with one byte changed and the pin moved to it: the per-file check still refuses
    src = zipfile.ZipFile(ZIP)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for n in src.namelist():
            d = src.read(n)
            if n == 'files/mods/analog/bin/channels':
                d = d[:-1] + bytes([d[-1] ^ 1])
            z.writestr(n, d)
    z = tmp_path / 't.zip'
    z.write_bytes(out.getvalue())
    monkeypatch.setattr(am, 'PINNED_SHA256', hashlib.sha256(out.getvalue()).hexdigest())
    with pytest.raises(am.AnalogMenuError, match='hash mismatch'):
        am.verify_bundle(str(z))


# ------------------------------------------------------------------------------------------------ plan
def test_plan_equals_upstream_golden():
    index, menu, settings = am.plan(am.verify_bundle(str(ZIP)))
    assert index.encode() == (GOLD / 'index').read_bytes()
    assert menu.encode() == (GOLD / 'menu').read_bytes()
    assert settings.encode() == (GOLD / 'settings').read_bytes()
    assert am.plan_full(am.verify_bundle(str(ZIP)))['dir'] == (GOLD / 'dir.txt').read_text().strip()


# ------------------------------------------------------------------------------------------------ install
def test_install_sequence(tmp_path):
    g = FakeGoggles()
    r = am.install(g, str(ZIP), backup_dir=str(tmp_path / 'bk'))
    assert r['ok'] and g.armed
    c = [x[len(am.ULIMIT):] for x in g.shells]
    pos = {k: next(i for i, x in enumerate(c) if k in x) for k in ('mkdir -m 0771', 'files/bin/tgd commit', 'start --detach', ' settle ')}
    assert pos['mkdir -m 0771'] < pos['files/bin/tgd commit'] < pos['start --detach'] < pos[' settle ']
    start = next(x for x in c if 'start --detach' in x)
    assert start.startswith('runcon u:r:dji_services:s0 /vendor/tinkerglass/current/bin/tgd start --detach')
    assert any(x.endswith('/index') for x, _ in g.pushes)
    # the backup came before the first write to /vendor or /data/tinkerglass
    first_write = pos['mkdir -m 0771']
    assert next(i for i, x in enumerate(c) if 'cp ' in x and 'backup' in x) < first_write
    assert (tmp_path / 'bk' / 'manifest.json').exists()
    man = json.loads((tmp_path / 'bk' / 'manifest.json').read_text())
    assert [e['sha256_goggles'] == e['sha256_pc'] for e in man['files']] == [True, True]


def test_install_disarm_when_not_armed(tmp_path):
    g = FakeGoggles()
    am.install(g, str(ZIP), arm=False, backup_dir=str(tmp_path))
    assert any(' settle ' in x and x.rstrip().endswith('disarm 2>&1') for x in g.shells) and not g.armed


def test_install_takes_it_back_on_health_timeout(tmp_path):
    """Only clean goggles are installed on, so the way back is the same removal as Remove, with its checks."""
    g = FakeGoggles(healthy=False)
    with pytest.raises(am.AnalogMenuError, match='was taken back; they run stock'):
        am.install(g, str(ZIP), backup_dir=str(tmp_path))
    assert not any(' settle ' in x or ' revert ' in x for x in g.shells)
    assert sum('uninstall --purge' in x for x in g.shells) == 1 and not g.installed


def test_install_refused_over_ram_try_install_leftovers_or_a_start_line(tmp_path):
    g = FakeGoggles()
    am.try_ram(g, str(ZIP))
    n = len(g.shells)
    with pytest.raises(am.AnalogMenuError, match='End or Remove it first; nothing was changed'):
        am.install(g, str(ZIP), backup_dir=str(tmp_path / 'a'))
    assert not any('commit' in c or ' settle ' in c or 'cp ' in c for c in g.shells[n:])
    g = FakeGoggles(installed=True)                     # ours, or the user's own tinkerglass
    with pytest.raises(am.AnalogMenuError, match='already on these goggles'):
        am.install(g, str(ZIP), backup_dir=str(tmp_path / 'b'))
    g = FakeGoggles()
    g.left = {am.DATA_ROOT}
    with pytest.raises(am.AnalogMenuError, match='Remove clears it'):
        am.install(g, str(ZIP), backup_dir=str(tmp_path / 'c'))
    g = FakeGoggles(triggers={'upgrade_info': b'x', 'UP_INFO_BLK_UP_TEST_SAVED_CMD': ARMED})
    with pytest.raises(am.AnalogMenuError, match='Remove clears it'):
        am.install(g, str(ZIP), backup_dir=str(tmp_path / 'd'))
    assert g.pushes == []


def test_backup_refused_over_a_start_line_or_unreadable_files(tmp_path):
    """A backup of a start of ours would later hide a start that was left (review M2)."""
    g = FakeGoggles(triggers={'upgrade_info': b'x', 'UP_INFO_BLK_UP_TEST_SAVED_CMD': ARMED})
    with pytest.raises(am.AnalogMenuError, match='already holds a tinkerglass start'):
        am.backup(g, str(tmp_path / 'a'))
    g = FakeGoggles()
    g.deny_cache = True
    with pytest.raises(am.AnalogMenuError, match='could not be read'):
        am.backup(g, str(tmp_path / 'b'))


# ------------------------------------------------------------------------------------------------ uninstall / boot
def test_uninstall_uses_copy_outside_vendor_and_matches_backup(tmp_path):
    g = FakeGoggles(installed=True)
    am.backup(g, str(tmp_path))
    g.triggers = {}                       # what the removal leaves... differs from the backup (files back at install)
    with pytest.raises(am.AnalogMenuError, match='missing'):
        am.uninstall(g)
    g = FakeGoggles(installed=True)
    am.backup(g, str(tmp_path))
    g.removed_triggers_on_uninstall = False
    r = am.uninstall(g)
    assert r['ok'] and r['compared_with_backup']
    run = [x for x in g.shells if 'uninstall' in x and 'tinkerglass-tgd.' in x and 'cp ' not in x]
    assert len(run) == 1 and '/vendor' not in run[0].split('uninstall')[0].replace('/vendor/tinkerglass/current', '')
    assert run[0].rstrip().endswith('uninstall --purge 2>&1')
    assert any(x.endswith('rm -f /data/local/tmp/tinkerglass-tgd.*') for x in g.shells)
    assert not any('tinkerglass*' in x for x in g.shells)      # never the user's own files in /data/local/tmp


def test_uninstall_tells_a_dji_change_from_a_left_start(tmp_path):
    """DJI's reader rewrites upgrade_info at every boot: a change without our lines is a note, our start left is not."""
    g = FakeGoggles(installed=True)
    am.backup(g, str(tmp_path))
    g.removed_triggers_on_uninstall = False
    g.triggers['upgrade_info'] = b''                     # the stock reader emptied it; nothing of ours in it
    said = []
    assert am.uninstall(g, said.append)['ok']
    assert any('without any tinkerglass line' in x for x in said)
    g = FakeGoggles(installed=True)
    am.backup(g, str(tmp_path))
    g.removed_triggers_on_uninstall = False
    g.triggers['UP_INFO_BLK_UP_TEST_SAVED_CMD'] = (b'/system/bin/setprop ctl.loadrc /vendor/tinkerglass/boot.rc; '
                                                    b'/system/bin/setprop dji.tinkerglass.boot 1; : upgrade_test')
    with pytest.raises(am.AnalogMenuError, match='still holds the tinkerglass start'):
        am.uninstall(g)


class _ConnAdb:
    seen_after_enable = True

    def __init__(self, path, serial):
        self.serial, self.enabled = serial, False

    def find_goggles(self):
        if self.enabled and self.seen_after_enable:
            self.serial = 'G3'
        return self.serial


@pytest.mark.parametrize('tg_present', [False, True])
def test_connect_brings_service_mode_only_without_tinkerglass(monkeypatch, tg_present):
    monkeypatch.setattr(am.deploy_goggles3, 'Adb', _ConnAdb)
    monkeypatch.setattr(am.deploy_goggles3, 'find_adb', lambda *a, **k: 'adb')
    monkeypatch.setattr(am.tinkerglass_guard, 'present', lambda **k: tg_present)
    calls = []

    def enable(adb):
        calls.append(adb)
        adb.enabled = True
    if tg_present:      # tinkerglass' own USB mode: adb answers by itself, no DUML enable ever; nothing seen here
        with pytest.raises(am.AnalogMenuError, match='does not see'):
            am.connect(log=lambda *_: None, enable_service_mode=enable)
        assert calls == []
    else:
        a = am.connect(log=lambda *_: None, enable_service_mode=enable)
        assert len(calls) == 1 and a.serial == 'G3'


def test_default_service_mode_maps_fatal(monkeypatch):
    import types
    fake = types.ModuleType('shramko_goggles_link')

    class Fatal(Exception):
        pass

    def reach(adb):
        raise Fatal('Quit DJI Assistant 2 and try again.')
    fake.Fatal, fake.reach_service_mode = Fatal, reach
    monkeypatch.setitem(__import__('sys').modules, 'shramko_goggles_link', fake)
    go = am.default_service_mode()
    with pytest.raises(am.AnalogMenuError, match='Quit DJI Assistant 2'):
        go(object())


def test_backup_never_calls_an_unreadable_file_absent(tmp_path):
    """Stock 1600 boots enforcing: adb reads 'Permission denied' in /cache/upgrade_test. That is a stop, not absent."""
    g = FakeGoggles()
    real = g.shell

    def denied(cmd, check=False, timeout=60):
        if 'sha256sum' in cmd and '/cache/upgrade_test/' in cmd:
            g.shells.append(cmd)
            return 'sha256sum: /cache/upgrade_test/upgrade_info: Permission denied\n'
        return real(cmd, check, timeout)
    g.shell = denied
    with pytest.raises(am.AnalogMenuError, match='could not be read'):
        am.backup(g, str(tmp_path))
    g = FakeGoggles(triggers={'upgrade_info': b''})
    man = am.backup(g, str(tmp_path / 'b'))
    assert man['absent'] == ['UP_INFO_BLK_UP_TEST_SAVED_CMD'] and len(man['files']) == 1


def test_boot_switches():
    g = FakeGoggles(installed=True)
    g.armed = True
    assert am.boot_off(g)['state'] == 'installed_not_at_power_on'
    assert am.boot_on(g)['state'] == 'on_at_power_on'
    assert am.boot_never(g)['state'] == 'turned_off'
    assert am.boot_on(g)['state'] == 'on_at_power_on'      # lifts the kill switch first, then arms


def test_boot_needs_install():
    with pytest.raises(am.AnalogMenuError, match='not installed'):
        am.boot_on(FakeGoggles())


def test_state_words():
    s = {'installed': True, 'armed': True, 'attempts': 0, 'attempts_max': 2}
    assert am.state_word(None) == 'not_installed'
    assert am.state_word(s) == 'on_at_power_on'
    assert am.state_word(dict(s, attempts=2)) == 'paused_after_failed_starts'
    assert am.state_word(dict(s, disabled=True)) == 'turned_off'
    assert am.state_word(dict(s, armed=False)) == 'installed_not_at_power_on'
    assert am.state_word(dict(s, ram=True, armed=False)) == 'temporary_until_power_off'


# ------------------------------------------------------------------------------------------------ Temporary on 1600 (RAM)
def test_try_ram_loads_into_memory_with_no_boot_start_and_no_backup():
    g = FakeGoggles()
    r = am.try_ram(g, str(ZIP))
    assert r['ok'] and r['state'] == 'temporary_until_power_off' and g.ram and g.running and not g.armed
    c = [x[len(am.ULIMIT):] for x in g.shells]
    commit = next(x for x in c if 'files/bin/tgd commit' in x)
    assert commit.rstrip().endswith('--ram 2>&1')
    start = next(x for x in c if 'start --detach' in x)
    assert start.startswith('runcon u:r:dji_services:s0 /vendor/tinkerglass/current/bin/tgd start --detach')
    assert c.index(commit) < c.index(start)
    assert not any(' settle ' in x or re.search(r'/bin/tgd (arm|disarm)', x) for x in c)    # never a boot start
    assert not any('backup' in x for x in c) and not any(x.endswith('manifest.json') for x, _ in g.pushes)


@pytest.mark.parametrize('props', [PROPS_1400, dict(PROPS_1600, **{'ro.build.version.incremental': '1'})])
def test_try_refused_off_1600_and_sends_no_write(props):
    g = FakeGoggles(props)
    with pytest.raises(am.AnalogMenuError, match='nothing was changed'):
        am.try_ram(g, str(ZIP))
    assert g.pushes == [] and not any('mkdir' in c or 'commit' in c for c in g.shells)


def test_try_refused_over_permanent():
    g = FakeGoggles(installed=True)
    with pytest.raises(am.AnalogMenuError, match='Permanent is installed'):
        am.try_ram(g, str(ZIP))
    assert g.pushes == [] and not any('commit' in c for c in g.shells)


def test_try_that_is_not_healthy_ends_itself():
    g = FakeGoggles(healthy=False)
    with pytest.raises(am.AnalogMenuError, match='was ended; the goggles run stock'):
        am.try_ram(g, str(ZIP))
    assert any(re.search(r"tinkerglass-tgd\.\w+'? uninstall --purge", x) for x in g.shells) and not g.installed


def test_end_of_a_running_try_is_the_same_uninstall():
    g = FakeGoggles()
    am.try_ram(g, str(ZIP))
    r = am.uninstall(g)
    assert r['ok'] and r['state'] == 'not_installed' and not g.ram and am.status(g)['state'] == 'not_installed'


def test_leftovers_of_a_try_ended_by_power_off_are_cleared_with_the_pinned_tgd():
    """After power-off the RAM disk and its tgd are gone; an empty /vendor/tinkerglass and /data/tinkerglass stay."""
    g = FakeGoggles()
    g.left = {am.VENDOR_ROOT, am.DATA_ROOT}
    st = am.status(g)
    assert st['state'] == 'leftovers' and sorted(st['left']) == sorted([am.VENDOR_ROOT, am.DATA_ROOT]) and st['tgd'] is None
    said = []
    assert am.uninstall(g, said.append)['ok']
    sent = [(r, b) for r, b in g.pushes if r.startswith('/data/local/tmp/tinkerglass-tgd.')]
    assert len(sent) == 1 and sent[0][1] == am.verify_bundle(str(ZIP))['files']['bin/tgd']
    assert any('Clearing what is left' in x for x in said)
    assert any(x.endswith('rm -f /data/local/tmp/tinkerglass-tgd.*') for x in g.shells)
    assert am.status(g)['state'] == 'not_installed'


def test_nothing_installed_and_no_leftovers_writes_nothing():
    g = FakeGoggles()
    said = []
    assert am.uninstall(g, said.append)['ok'] and 'Nothing is installed.' in said and g.pushes == []
    assert not any(re.search(r'\brm |\bcp |\bmv ', x) for x in g.shells), g.shells


# ------------------------------------------------------------------------------------------------ safety of every string
def test_every_shell_is_safe(tmp_path):
    g = FakeGoggles()
    am.install(g, str(ZIP), backup_dir=str(tmp_path / 'a'))
    am.boot_never(g)
    am.boot_on(g)
    am.boot_off(g)
    g.removed_triggers_on_uninstall = False
    am.uninstall(g)
    am.try_ram(g, str(ZIP))
    am.uninstall(g)
    g.left = {am.VENDOR_ROOT, am.DATA_ROOT}
    am.uninstall(g)
    assert g.shells
    for c in g.shells:
        assert c.startswith('ulimit -c 0; '), c
        assert 'reboot' not in c and 'setprop' not in c and 'natartos' not in c
        assert not re.search(r'rm -rf /vendor|/system\S* *>|mount|remount', c), c
        assert not re.search(r'(rm|cp|mv|chmod|tee|dd)\b[^;|]*\s/system', c), c


# ------------------------------------------------------------------------------------------------ CLI
@pytest.mark.parametrize('cmd', ['install', 'try', 'uninstall', 'boot-off', 'boot-on', 'boot-never'])
def test_cli_refuses_without_accept_risk(cmd, capsys):
    def boom(*a):
        raise AssertionError('connected')
    with pytest.raises(SystemExit) as e:
        am.main([cmd], connect_fn=boom)
    assert e.value.code == 2


def test_cli_unknown_arg_is_exit_2():
    with pytest.raises(SystemExit) as e:
        am.main(['route', '--bogus'], connect_fn=lambda *a: 1 / 0)
    assert e.value.code == 2


def test_cli_route_and_status():
    g = FakeGoggles()
    lines = []
    assert am.main(['route'], connect_fn=lambda *a: g, out=lines.append) == 0
    assert json.loads(lines[-1])['route'] == 'menu'
    assert am.main(['status'], connect_fn=lambda *a: g, out=lines.append) == 0
    assert json.loads(lines[-1])['state'] == 'not_installed'


ARMED = (b'/system/bin/setprop ctl.loadrc /vendor/tinkerglass/boot.rc; /system/bin/setprop dji.tinkerglass.boot 1; '
         b': upgrade_test')


# ------------------------------------------------------------------------------------------------ safety review (13.12)
def test_uninstall_flags_a_left_start_even_when_the_backup_has_the_same_bytes(tmp_path):
    """The marks are scanned always, not only when a file differs from the backup (review M2)."""
    g = FakeGoggles(installed=True)
    am.backup(g, str(tmp_path))
    g.triggers['UP_INFO_BLK_UP_TEST_SAVED_CMD'] = ARMED
    man = json.loads(g.manifest)
    for e in man['files']:
        e['sha256_goggles'] = hashlib.sha256(g.triggers[e['path'].rsplit('/', 1)[1]]).hexdigest()
    g.manifest = json.dumps(man)
    g.removed_triggers_on_uninstall = False
    with pytest.raises(am.AnalogMenuError, match='still holds the tinkerglass start'):
        am.uninstall(g)


def test_a_left_start_line_is_leftovers_and_remove_clears_it_with_the_pinned_tgd():
    """The window's way out when a start line stayed: the state says leftovers, so Remove (End) is on, and the
    bundle's tgd uninstall runs boot_trigger_remove even with nothing installed."""
    g = FakeGoggles(triggers={'upgrade_info': b'', 'UP_INFO_BLK_UP_TEST_SAVED_CMD': ARMED})
    st = am.status(g)
    assert st['state'] == 'leftovers' and st['left'] == ['/cache/upgrade_test/UP_INFO_BLK_UP_TEST_SAVED_CMD']
    assert am.uninstall(g)['ok']
    assert any(r.startswith('/data/local/tmp/tinkerglass-tgd.') for r, _ in g.pushes)
    assert 'UP_INFO_BLK_UP_TEST_SAVED_CMD' not in g.triggers and am.status(g)['state'] == 'not_installed'


def test_unreadable_start_files_are_not_called_clean_by_the_removal():
    g = FakeGoggles(installed=True)
    g.deny_cache = True
    with pytest.raises(am.AnalogMenuError, match='could not be read'):
        am.uninstall(g)


def test_a_tgd_without_a_usable_status_is_unknown_and_remove_uses_the_bundle_tgd():
    g = FakeGoggles(installed=True)
    g.broken_tgd = True
    st = am.status(g)
    assert st['state'] == 'unknown' and 'no usable status' in st['error']
    assert am.uninstall(g)['ok']
    sent = [b for r, b in g.pushes if r.startswith('/data/local/tmp/tinkerglass-tgd.')]
    assert sent == [am.verify_bundle(str(ZIP))['files']['bin/tgd']] and not g.installed


def test_the_ways_out_work_on_any_goggles_3_firmware_the_ways_in_only_on_1600(tmp_path):
    g = FakeGoggles(props=PROPS_1400, installed=True)
    g.armed = True
    assert am.status(g)['state'] == 'on_at_power_on'
    am.boot_off(g)
    assert not g.armed
    for fn in (lambda: am.install(g, str(ZIP), backup_dir=str(tmp_path)), lambda: am.try_ram(g, str(ZIP)),
               lambda: am.boot_on(g)):
        with pytest.raises(am.AnalogMenuError, match='01.00.1400'):
            fn()
    assert am.uninstall(g)['ok'] and not g.installed


def test_try_refused_while_a_removed_tinkerglass_usb_mode_still_runs(monkeypatch):
    monkeypatch.setattr(am.tinkerglass_guard, 'present', lambda *a, **k: True)
    g = FakeGoggles()
    with pytest.raises(am.AnalogMenuError, match="USB mode still runs"):
        am.try_ram(g, str(ZIP))
    assert g.pushes == []


def test_try_refused_over_a_left_start_line():
    g = FakeGoggles(triggers={'upgrade_info': b'', 'UP_INFO_BLK_UP_TEST_SAVED_CMD': ARMED})
    with pytest.raises(am.AnalogMenuError, match='Remove it first'):
        am.try_ram(g, str(ZIP))
    assert g.pushes == []


def test_a_ram_install_that_is_not_confirmed_is_taken_back(monkeypatch):
    g = FakeGoggles()
    real = g.shell

    def no_ram(cmd, check=False, timeout=60):
        out = real(cmd, check, timeout)
        if '/files/bin/tgd commit' in cmd:
            g.ram = False
            return out.replace('"ram": true', '"ram": false')
        return out
    g.shell = no_ram
    with pytest.raises(am.AnalogMenuError, match='was taken back'):
        am.try_ram(g, str(ZIP))
    assert not g.installed and any('uninstall --purge' in x for x in g.shells)


def test_cli_backup_needs_accept_risk():
    with pytest.raises(SystemExit):
        am.main(['backup'], connect_fn=lambda *a: 1 / 0)
