"""simcaps (--sim-cap, #77): the pilot's own frame limits always come back, and the picture never waits for it.

No NVIDIA driver, no sim and no goggles: a fake driver value, settings files in the test's own folder. The hidden
PowerShell helper is the real one (Windows only), on a file of the test."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import shramko_goggles_link as sl
from test_launcher_131 import FakeGuard, rig  # noqa: F401 - the fixture: the real main() with fakes

import deadman
import nvcap
import simcaps

_REAL_LEFTOVER = sl.sim_cap_leftover if hasattr(sl, 'sim_cap_leftover') else None   # conftest turns it off
_REAL_RUNNING = simcaps.running
windows = pytest.mark.skipif(sys.platform != 'win32', reason='the PowerShell helper is Windows only')


def quiet(*_a):
    pass


@pytest.fixture(autouse=True)
def pc(monkeypatch, tmp_path):
    """A PC with Uncrashed installed and an NVIDIA card; no sim runs."""
    driver = {'v': 0}
    monkeypatch.setattr(nvcap, 'get_limit', lambda: driver['v'])
    monkeypatch.setattr(nvcap, 'set_limit', lambda v: driver.update(v=v))
    monkeypatch.setattr(simcaps, 'running', lambda p: False)
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path / 'Roaming'))
    ini = tmp_path / 'Uncrashed' / 'Saved' / 'Config' / 'Windows' / 'GameUserSettings.ini'
    ini.parent.mkdir(parents=True)
    ini.write_bytes(b'[x]\r\nFrameRateLimit=240.000000\r\nResolutionSizeX=1920\r\n')
    driver['ini'] = ini
    return driver


# ------------------------------------------------------------------ the helper that waits for an open sim
@pytest.fixture
def helper(monkeypatch):
    """The real helper, its process kept so that the test can wait for it or end it."""
    started = []
    popen = subprocess.Popen

    def keep(cmd, **kw):
        started.append(popen(cmd, **kw))
        started[-1].cmd = cmd
        return started[-1]

    monkeypatch.setattr(subprocess, 'Popen', keep)
    yield started
    for p in started:
        if p.poll() is None:
            p.kill()
        p.wait(10)


@windows
def test_a_value_with_a_curly_quote_stays_text(tmp_path, helper, pc):
    marker = tmp_path / 'ran_as_code.txt'
    value = '1’;Set-Content -Path %s -Value 1;$z=‘' % marker
    assert simcaps._restore_later(pc['ini'], 'FrameRateLimit', value, 'NoSuchSim_x7')
    helper[-1].wait(30)
    assert not marker.exists(), 'text of the value ran as PowerShell code'


@windows
def test_a_folder_with_a_curly_quote_gets_its_value_back(tmp_path, helper):
    ini = tmp_path / 'O’Brien' / 'GameUserSettings.ini'
    ini.parent.mkdir()
    ini.write_bytes(b'Name=\xe9\xff\r\nFrameRateLimit=100.000000\r\nX=1\r\n')
    assert simcaps._restore_later(ini, 'FrameRateLimit', '240.000000', 'NoSuchSim_x7')
    helper[-1].wait(30)
    assert ini.read_bytes() == b'Name=\xe9\xff\r\nFrameRateLimit=240.000000\r\nX=1\r\n'   # every other byte as it was


@windows
def test_the_helper_waits_for_a_process_whose_name_only_starts_with_the_sims(helper, pc):
    """running() finds Uncrashed-Win64-Shipping.exe under 'Uncrashed'; so must the helper. Stand-in: this python."""
    process = Path(sys.executable).stem[:-1]
    assert _REAL_RUNNING(process)
    before = pc['ini'].read_bytes()
    assert simcaps._restore_later(pc['ini'], 'FrameRateLimit', '99.000000', process)
    try:
        helper[-1].wait(7)                # the old helper was done (and had written) about 4 s after its start
    except subprocess.TimeoutExpired:
        pass
    assert helper[-1].poll() is None and pc['ini'].read_bytes() == before


@windows
def test_windows_programs_are_started_by_their_full_path(monkeypatch, helper, pc):
    seen = []
    monkeypatch.setattr(subprocess, 'run', lambda cmd, **kw: seen.append(cmd[0]) or subprocess.CompletedProcess(cmd, 0, ''))
    _REAL_RUNNING('NoSuchSim_x7')
    simcaps._restore_later(pc['ini'], 'FrameRateLimit', '240.000000', 'NoSuchSim_x7')
    for program in seen + [helper[-1].cmd[0]]:
        assert os.path.isabs(program) and os.path.isfile(program), program


# ------------------------------------------------------------------ the sims' files and the note
def test_only_the_number_changes_in_the_sims_file(pc):
    own = b'[x]\r\nName=\xe9\xff\r\nFrameRateLimit=0.000000\r\nX=1\r\n'     # CRLF, a byte that is not UTF-8
    pc['ini'].write_bytes(own)
    simcaps.apply(log=quiet)
    assert pc['ini'].read_bytes() == own.replace(b'=0.000000', b'=100.000000')
    simcaps.restore(log=quiet)
    assert pc['ini'].read_bytes() == own


def test_a_value_the_driver_refused_stays_noted_for_the_next_start(monkeypatch, pc):
    simcaps.apply(log=quiet)
    works = nvcap.set_limit

    def refused(v):
        raise nvcap.NvapiError('NvAPI_SaveSettings failed')
    monkeypatch.setattr(nvcap, 'set_limit', refused)
    simcaps.restore(log=quiet)
    assert pc['v'] == 100
    monkeypatch.setattr(nvcap, 'set_limit', works)
    simcaps.restore(log=quiet)
    assert pc['v'] == 0 and not simcaps._state_file().exists()


def test_every_value_is_noted_before_it_is_changed(monkeypatch, pc):
    """A program killed at any moment leaves the pilot's value in the note."""
    def noted():
        return json.loads(simcaps._state_file().read_text(encoding='utf-8')) if simcaps._state_file().exists() else {}
    seen = []
    monkeypatch.setattr(nvcap, 'set_limit', lambda v: seen.append(noted().get('nvidia:global')))
    real_set = simcaps._set
    monkeypatch.setattr(simcaps, '_set', lambda path, *a: seen.append(noted().get(str(path))) or real_set(path, *a))
    simcaps.apply(log=quiet)
    assert [s and s[2] for s in seen] == [0, '240.000000']


def test_a_file_that_is_no_sims_is_not_written(tmp_path, pc):
    other = tmp_path / 'other.ini'
    other.write_bytes(b'FrameRateLimit=1\r\n')
    note = simcaps._state_file()
    note.parent.mkdir(parents=True)
    note.write_text(json.dumps({str(other): ('Uncrashed', 'FrameRateLimit', '240.000000')}), encoding='utf-8')
    simcaps.restore(log=quiet)
    assert other.read_bytes() == b'FrameRateLimit=1\r\n' and not note.exists()


# ------------------------------------------------------------------ the launcher
@pytest.fixture
def no_deadman(monkeypatch):
    monkeypatch.setattr(deadman, 'current', lambda: None)


def test_the_picture_does_not_wait_for_the_cap(monkeypatch, no_deadman, pc):
    """sim_cap_start() runs in the sender's loop: a process list (over a second) must not stop the pictures."""
    asked, go_on = threading.Event(), threading.Event()

    def slow(process):
        asked.set()
        go_on.wait(10)
        return True
    monkeypatch.setattr(simcaps, 'running', slow)
    monkeypatch.setattr(simcaps, '_restore_later', lambda *a: True)
    t0 = time.perf_counter()
    stop = sl.sim_cap_start(100, quiet, quiet)
    took = time.perf_counter() - t0
    try:
        assert took < 2.0 and asked.wait(10)            # the cap goes on beside the picture
        assert pc['v'] == 100
    finally:
        go_on.set()
    sl.sim_cap_stop(quiet, stop)                        # waits for the cap that was being set, then takes it back
    assert pc['v'] == 0 and b'=240.000000' in pc['ini'].read_bytes()


def test_a_stream_that_ended_first_is_never_capped(monkeypatch, no_deadman, pc):
    held = []
    monkeypatch.setattr(simcaps.threading, 'Thread',
                        lambda target, **kw: held.append(target) or type('T', (), {'start': lambda self: None})())
    stop = sl.sim_cap_start(100, quiet, quiet)
    sl.sim_cap_stop(quiet, stop)
    held[0]()                                           # the thread gets its turn only now
    assert pc['v'] == 0 and not simcaps._state_file().exists()


def test_a_closed_window_puts_the_values_back_and_a_normal_stop_takes_the_step_away(monkeypatch, pc):
    steps = []
    monkeypatch.setattr(deadman, 'current', lambda: type('D', (), {
        'add_before_exit': staticmethod(steps.append), 'remove_before_exit': staticmethod(steps.remove)}))
    monkeypatch.setattr(simcaps.threading, 'Thread',
                        lambda target, **kw: type('T', (), {'start': lambda self: target()})())
    stop = sl.sim_cap_start(100, quiet, quiet)
    assert pc['v'] == 100 and len(steps) == 1
    steps[0]()                                          # the window was closed
    assert pc['v'] == 0
    sl.sim_cap_stop(quiet, stop)
    assert steps == []


@windows
def test_any_start_puts_back_what_a_killed_run_left(rig, monkeypatch, pc):  # noqa: F811
    monkeypatch.setattr(sl, 'sim_cap_leftover', _REAL_LEFTOVER)
    simcaps.apply(log=quiet)                            # --sim-cap, then the program is killed
    assert pc['v'] == 100
    assert rig.main() == 3                              # another copy runs: its cap is not a leftover
    assert pc['v'] == 100
    assert rig.main('--selfcheck') == 0                 # runs without the guard (lead 18.12.2026): no put back
    assert pc['v'] == 100
    rig.answers.append(FakeGuard())
    assert rig.main('--restore-usb') == 0               # a start without --sim-cap that takes the guard
    assert pc['v'] == 0 and b'=240.000000' in pc['ini'].read_bytes()
