"""Test switches for the experimental low-latency receiver: SHRAMKO_GOGGLES_DIST and SHRAMKO_BRIDGE_FLAGS.

Unset: the receiver files come from goggles-mods/dist and the start command is byte-identical to the one before.
SHRAMKO_BRIDGE_FLAGS is checked option by option before anything reaches the goggles, and only with another
dist folder. Fake adb and fake device steps only: nothing here reaches USB, adb or goggles.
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
    ('-W 2000 -X 16 -Y -R 20', ' -W 2000 -X 16 -Y -R 20'),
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
    ('-W 2000 -R 21', 'whole number'),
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


@pytest.mark.parametrize('value, want_default', [(None, True), ('', True), ('OTHER', False)])
def test_dist_env_is_read_at_import(tmp_path, value, want_default):
    env = {k: v for k, v in os.environ.items() if k != 'SHRAMKO_GOGGLES_DIST'}
    if value is not None:
        env['SHRAMKO_GOGGLES_DIST'] = str(tmp_path) if value == 'OTHER' else value
    code = ('import sys; sys.path[:0] = [r"%s", r"%s"]; import deploy_goggles3 as dg; '
            'print(dg.DIST.resolve() == dg.DIST_DEFAULT.resolve(), dg.DIST)'
            % (os.path.join(ROOT, 'orchestrator'), os.path.join(ROOT, 'eyepiece-pc')))
    r = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    same, path = r.stdout.strip().split(' ', 1)
    assert same == str(want_default)
    if value == 'OTHER':
        assert os.path.samefile(path, tmp_path)
