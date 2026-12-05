"""Test switches for the experimental low-latency receiver: SHRAMKO_GOGGLES_DIST and SHRAMKO_BRIDGE_FLAGS.

Unset: the receiver files come from goggles-mods/dist and the start command is byte-identical to the one before.
SHRAMKO_GOGGLES_DIST works only from a source checkout and only for goggles-mods/dist-lowlat. SHRAMKO_BRIDGE_FLAGS is
checked option by option before anything reaches the goggles, and only with that folder. Fake adb and fake device
steps only: nothing here reaches USB, adb or goggles.
"""
import os
import shutil
import subprocess
import sys

import pytest

import deploy_goggles3 as dg
from test_deadman import deploy_armed
from test_deploy_rx_metrics import current

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False, 'buttons': False})
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)
    for name in ('SHRAMKO_RX_METRICS', dg.BRIDGE_FLAGS_ENV, dg.DIST_ENV):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def lowlat_dist(tmp_path, monkeypatch):
    """A copy of goggles-mods/dist standing in for dist-lowlat (same files, own SHA256SUMS.txt)."""
    d = tmp_path / 'dist-lowlat'
    shutil.copytree(dg.DIST_DEFAULT, d)
    monkeypatch.setattr(dg, 'DIST', d)
    monkeypatch.setattr(dg, 'DIST_LOWLAT', d)
    return d


def start_command(monkeypatch, flags=None, buttons=False):
    if flags is not None:
        monkeypatch.setenv(dg.BRIDGE_FLAGS_ENV, flags)
    adb = deploy_armed(monkeypatch)
    lines = []
    dg.deploy(adb, log=lines.append, buttons=buttons)
    starts = [c for c in adb.calls if 'exec ' + dg.BRIDGE_REMOTE in c]
    assert len(starts) == 1
    return starts[0], adb.calls, lines


def test_default_dist_is_goggles_mods_dist():
    assert dg.DIST_DEFAULT.parts[-2:] == ('goggles-mods', 'dist')


@pytest.mark.parametrize('value', [None, '', '   '])
def test_unset_or_empty_changes_nothing(monkeypatch, value):
    cmd, _, lines = start_command(monkeypatch, value)
    assert cmd == current()
    assert not any(dg.DIST_ENV in ln for ln in lines)


@pytest.mark.parametrize('buttons', [False, True])
@pytest.mark.parametrize('flags, want', [
    ('-W 2000', ' -W 2000'),
    ('-W 0', ' -W 0'),
    ('-W 2000 -R 5', ' -W 2000 -R 5'),
    ('  -P 2   -W 1500 ', ' -P 2 -W 1500'),
    ('-W 2000 -X 16', ' -W 2000 -X 16'),
    ('-W 2000 -X 16 -Y -R 10', ' -W 2000 -X 16 -Y -R 10'),
    ('-W 02000', ' -W 2000'),
])
def test_flags_go_after_the_other_options(monkeypatch, lowlat_dist, flags, want, buttons):
    cmd, _, lines = start_command(monkeypatch, flags, buttons)
    assert cmd.replace(want, '', 1) == current(buttons)
    assert f'exec {dg.BRIDGE_REMOTE}{" -b" if buttons else ""}{want} -l ' in cmd
    assert any(str(lowlat_dist) in ln and dg.DIST_ENV in ln for ln in lines)


def test_metrics_and_flags_together(monkeypatch, lowlat_dist):
    monkeypatch.setenv('SHRAMKO_RX_METRICS', '1')
    cmd, _, _ = start_command(monkeypatch, '-W 2000')
    assert f'exec {dg.BRIDGE_REMOTE} -M -W 2000 -l ' in cmd


def test_other_dist_without_flags_only_changes_the_source(monkeypatch, lowlat_dist):
    cmd, calls, lines = start_command(monkeypatch, None)
    assert cmd == current()
    assert any(str(lowlat_dist) in ln for ln in lines)
    monkeypatch.setattr(dg, 'DIST', dg.DIST_DEFAULT)
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False, 'buttons': False})
    _, plain, _ = start_command(monkeypatch, None)
    pushes = [c for c in calls if c.startswith('push ')]
    assert pushes and all(c.startswith('push ' + str(lowlat_dist)) for c in pushes)
    # same files, so the same device commands; only the local folder of the pushes differs
    assert [c.replace(str(lowlat_dist), str(dg.DIST_DEFAULT)) for c in calls] == plain


@pytest.mark.parametrize('flags, why', [
    ('-A', 'not allowed'),                       # a real bridge option, but not one of the patches'
    ('-O fb', 'not allowed'),
    ('-W', 'whole number'),
    ('-W x', 'whole number'),
    ('-W -1', 'whole number'),
    ('-W 9001', 'whole number'),
    ('-W 2000 -R 0', 'whole number'),
    ('-W 2000 -R 11', 'whole number'),                 # nice is capped at -10 (the bridge refuses more too)
    ('-W 2000 -R 20', 'whole number'),
    ('-W 2000 -P 9', 'whole number'),
    ('-W 2000 -X 0', 'whole number'),
    ('-W 2000 -X 257', 'whole number'),
    ('-W 123456', 'whole number'),
    ('-W 2000 -W 1000', 'not allowed'),
    ('-X 16', 'needs -W'),
    ('-W 2000 -Y', 'needs -X'),
    ('-W 2000;reboot', 'whole number'),
    ('-W 2000 ;reboot', 'not allowed'),
    ('-W 2000 -l /dev/null', 'not allowed'),
    ('-W 2000 "-R 5"', 'not allowed'),
    ('-W ٢٠٠٠', 'whole number'),   # non-ASCII digits
])
def test_bad_flags_stop_before_the_goggles(monkeypatch, lowlat_dist, flags, why):
    monkeypatch.setenv(dg.BRIDGE_FLAGS_ENV, flags)
    adb = deploy_armed(monkeypatch)
    with pytest.raises(SystemExit) as e:
        dg.deploy(adb, log=lambda s: None)
    assert why in str(e.value) and 'nothing was changed' in str(e.value)
    assert adb.calls == []                      # nothing at all reached the goggles


def test_flags_need_the_other_dist(monkeypatch):
    monkeypatch.setenv(dg.BRIDGE_FLAGS_ENV, '-W 2000')
    adb = deploy_armed(monkeypatch)
    with pytest.raises(SystemExit) as e:
        dg.deploy(adb, log=lambda s: None)
    assert dg.DIST_ENV in str(e.value)
    assert adb.calls == []


def test_other_dist_is_checked_against_its_own_sums(monkeypatch, lowlat_dist):
    (lowlat_dist / 'eyepiece_bridge').write_bytes((lowlat_dist / 'eyepiece_bridge').read_bytes() + b'x')
    monkeypatch.setenv(dg.BRIDGE_FLAGS_ENV, '-W 2000')
    adb = deploy_armed(monkeypatch)
    with pytest.raises(dg.DistTampered):
        dg.deploy(adb, log=lambda s: None)
    assert adb.calls == []


def test_bridge_flags_pure():
    other = os.path.join(ROOT, 'goggles-mods', 'dist-lowlat')
    assert dg.bridge_flags(None, other) == ''
    assert dg.bridge_flags('', other) == ''
    assert dg.bridge_flags('-W 2000 -X 16 -Y', other) == ' -W 2000 -X 16 -Y'
    with pytest.raises(SystemExit):
        dg.bridge_flags('-W 2000', dg.DIST_DEFAULT)


@pytest.mark.parametrize('value, want_default, want_refused', [
    (None, True, False), ('', True, False), ('LOWLAT', False, False), ('OTHER', True, True)])
def test_dist_env_is_read_at_import(tmp_path, value, want_default, want_refused):
    env = {k: v for k, v in os.environ.items() if k != 'SHRAMKO_GOGGLES_DIST'}
    if value is not None:
        env['SHRAMKO_GOGGLES_DIST'] = {'OTHER': str(tmp_path),
                                       'LOWLAT': os.path.join(ROOT, 'goggles-mods', 'dist-lowlat')}.get(value, value)
    code = ('import sys; sys.path[:0] = [r"%s", r"%s"]; import deploy_goggles3 as dg; '
            'print(dg.DIST.resolve() == dg.DIST_DEFAULT.resolve(), bool(dg.DIST_REFUSED), dg.DIST)'
            % (os.path.join(ROOT, 'orchestrator'), os.path.join(ROOT, 'eyepiece-pc')))
    r = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    same, refused, path = r.stdout.strip().split(' ', 2)
    assert (same, refused) == (str(want_default), str(want_refused))
    if value == 'LOWLAT':
        from pathlib import Path
        assert Path(path).resolve() == Path(ROOT, 'goggles-mods', 'dist-lowlat').resolve()


def test_dist_switch_only_for_dist_lowlat_of_a_source_checkout(tmp_path):
    lowlat = str(dg.DIST_LOWLAT)
    assert dg.dist_from_env(lowlat, is_frozen=False) == (dg.DIST_LOWLAT, '')
    assert dg.dist_from_env(None, is_frozen=True) == (dg.DIST_DEFAULT, '')         # unset: nothing changes
    assert dg.dist_from_env('  ', is_frozen=True) == (dg.DIST_DEFAULT, '')
    for value, frozen, why in ((lowlat, True, 'source checkout'),          # the installed program: never
                               (str(tmp_path), False, 'may name only'),     # any other folder: never
                               (str(dg.DIST_DEFAULT), False, 'may name only'),
                               (lowlat + '/../dist', False, 'may name only')):
        dist, refused = dg.dist_from_env(value, is_frozen=frozen)
        assert dist == dg.DIST_DEFAULT and why in refused and 'nothing was changed' in refused, (value, refused)


def test_refused_dist_switch_stops_before_the_goggles(monkeypatch):
    monkeypatch.setattr(dg, 'DIST_REFUSED', 'SHRAMKO_GOGGLES_DIST works only from a source checkout, not in the '
                                            'installed program; nothing was changed')
    adb = deploy_armed(monkeypatch)
    with pytest.raises(SystemExit) as e:
        dg.deploy(adb, log=lambda s: None)
    assert 'source checkout' in str(e.value)
    assert adb.calls == []                      # nothing at all reached the goggles


def test_switches_refused(monkeypatch):
    assert dg.switches_refused() == ''
    monkeypatch.setattr(dg, 'DIST_REFUSED', 'refused; nothing was changed')
    assert dg.switches_refused() == 'refused; nothing was changed'
    monkeypatch.setattr(dg, 'DIST_REFUSED', '')
    monkeypatch.setenv(dg.BRIDGE_FLAGS_ENV, '-W 2000')                  # flags without dist-lowlat
    assert dg.BRIDGE_FLAGS_ENV in dg.switches_refused()


def test_bridge_flags_refused_in_the_installed_program(monkeypatch):
    monkeypatch.setattr(dg, 'frozen', lambda: True)
    with pytest.raises(SystemExit) as e:
        dg.bridge_flags('-W 2000', os.path.join(ROOT, 'goggles-mods', 'dist-lowlat'))
    assert 'source checkout' in str(e.value)
    assert dg.bridge_flags('', None) == ''                               # unset: nothing to refuse


@pytest.mark.parametrize('switch', ['dist', 'flags'])
def test_the_program_refuses_a_switch_before_service_mode(monkeypatch, switch):
    """Console and program window both go through stream_rounds: a refused switch stops it before
    reach_service_mode, so the goggles are not touched at all."""
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    import shramko_goggles_link as sl
    calls = []
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False: calls.append('reach_service_mode'))
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)
    monkeypatch.setattr(dg, 'deploy', lambda *a, **k: calls.append('deploy'))
    if switch == 'dist':
        monkeypatch.setattr(dg, 'DIST_REFUSED', f'{dg.DIST_ENV} works only from a source checkout; nothing was changed')
    else:
        monkeypatch.setenv(dg.BRIDGE_FLAGS_ENV, '-R 11')
    with pytest.raises(sl.Fatal) as e:
        sl.stream_rounds([], object(), object(), dg, object())
    assert 'nothing was changed' in str(e.value)
    assert calls == []


@pytest.mark.skipif(sys.platform == 'win32' or not shutil.which('bash'), reason='POSIX bash and paths')
@pytest.mark.parametrize('out', ['dist', 'dist-spelled', 'dist-link', 'goggles-mods', 'repo', 'patches', 'ok'])
def test_build_lowlat_never_writes_over_dist_or_the_repo(tmp_path, out):
    """build-lowlat.sh deletes OUT and rebuilds it. Refused before anything else: dist/, the patches, goggles-mods/
    and every folder above it, however spelled. SRC is missing here, so a folder that passes stops at the SRC check
    and nothing is deleted either way."""
    here = os.path.join(ROOT, 'goggles-mods')
    target = {'dist': os.path.join(here, 'dist'), 'dist-spelled': os.path.join(here, '..', 'goggles-mods', '.', 'dist'),
              'goggles-mods': here, 'repo': ROOT, 'patches': os.path.join(here, 'patches'),
              'ok': str(tmp_path / 'out'), 'dist-link': str(tmp_path / 'link')}[out]
    if out == 'dist-link':
        os.symlink(os.path.join(here, 'dist'), target)
    if out == 'ok':
        os.mkdir(target)
    env = dict(os.environ, OUT=target, SRC=str(tmp_path / 'no-natartos'))
    r = subprocess.run(['bash', os.path.join(here, 'build-lowlat.sh')], env=env, capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 2
    if out == 'ok':
        assert 'has no commit' in r.stderr and 'OUT must not be' not in r.stderr
    else:
        assert 'OUT must not be' in r.stderr
