"""B-081 (1.8.4): another program's adb server that our adb client killed still gets the mirroring-programs sentence.

Seen live: SuperDisplay's own adb (version 40) ran; our client (41) printed "adb server version (40) doesn't match
this client (41); killing..." and started its own server. At the 150 s verdict only our adb ran, so the window said
ADB_NOT_LISTED_TEXT (power-cycle, another port) instead of ADB_NOT_SEEN_TEXT (close mirroring programs). Fakes only.
"""
import subprocess

import deploy_goggles3 as deploy
import shramko_goggles_link as sl
import winpnp

from test_adb_not_seen import Adb, rig  # noqa: F401 - the fixture of the F5 tests

MISMATCH = ("adb server version (40) doesn't match this client (41); killing...\n"
            '* daemon started successfully\n')
MIRROR = 'C:\\Program Files\\SuperDisplay\\adb.exe'


def test_adb_remembers_the_server_version_line(monkeypatch):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, 'List of devices attached\n', MISMATCH if len(calls) == 1 else '')
    monkeypatch.setattr(deploy.subprocess, 'run', run)
    adb = deploy.Adb('C:\\prog\\adb.exe')
    assert adb.foreign_server is None
    adb.devices()
    adb.devices()
    assert adb.foreign_server == "adb server version (40) doesn't match this client (41)"
    assert sl.foreign_adb_met(adb)


def test_plain_adb_output_is_no_foreign_server(monkeypatch):
    monkeypatch.setattr(deploy.subprocess, 'run', lambda cmd, **kw: subprocess.CompletedProcess(
        cmd, 0, 'List of devices attached\n', '* daemon not running; starting now at tcp:5037\n'))
    adb = deploy.Adb('C:\\prog\\adb.exe')
    adb.devices()
    assert adb.foreign_server is None and not sl.foreign_adb_met(adb)


def _only_ours(monkeypatch):
    monkeypatch.setattr(winpnp, '_processes', lambda: [(7, 'adb.exe'), (8, 'explorer.exe')])
    monkeypatch.setattr(winpnp, '_process_path', lambda pid: Adb.adb)


def test_the_killed_server_line_gives_the_mirroring_sentence(rig, monkeypatch):  # noqa: F811
    _only_ours(monkeypatch)
    monkeypatch.setattr(Adb, 'foreign_server', "adb server version (40) doesn't match this client (41)", raising=False)
    _, text, log = rig(rows=[])
    assert text.startswith(sl.ADB_NOT_SEEN_TEXT) and not text.startswith(sl.ADB_NOT_LISTED_TEXT)
    assert "adb server version (40) doesn't match this client (41)" in log


def test_a_foreign_adb_seen_during_the_wait_gives_the_mirroring_sentence(rig, monkeypatch):  # noqa: F811
    """SuperDisplay's adb runs for the first minute, then only ours (our client killed it); every row offline."""
    clock = {}
    real_rig_time = sl.time

    def procs():
        t = sl.time.monotonic() - 1000.0 if sl.time is not real_rig_time else 0.0
        clock['last'] = t
        return [(7, 'adb.exe')] + ([(9, 'adb.exe')] if t < 60 else [])
    monkeypatch.setattr(winpnp, '_processes', procs)
    monkeypatch.setattr(winpnp, '_process_path', lambda pid: {7: Adb.adb, 9: MIRROR}[pid])
    adb, text, log = rig(rows=[('(no serial number)', 'offline', '')])
    assert clock['last'] > 60                                    # at the verdict only ours ran
    assert adb.other_adb_seen and text.startswith(sl.ADB_NOT_SEEN_TEXT)
    assert 'another adb program runs on this PC (seen during the wait)' in log


def test_without_a_foreign_adb_the_sentence_stays(rig, monkeypatch):  # noqa: F811
    _only_ours(monkeypatch)
    _, text, _ = rig(rows=[])
    assert text.startswith(sl.ADB_NOT_LISTED_TEXT)
