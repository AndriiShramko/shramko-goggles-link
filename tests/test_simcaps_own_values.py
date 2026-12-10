"""simcaps (--sim-cap, #77), second review: what the pilot (or a driver update, or the sim) changed meanwhile stays,
another program's file is never left half written, and without the flag nothing of this PC is looked at.

No NVIDIA driver, no sim and no goggles: the fakes of test_simcaps_put_back.py."""
import ctypes
import os
import sys
import time

import pytest

import shramko_goggles_link as sl
from test_launcher_131 import _plain_start, rig  # noqa: F401 - the fixture: the real main() with fakes
from test_simcaps_put_back import _REAL_LEFTOVER, _REAL_RUNNING, helper, pc, quiet, windows  # noqa: F401

import nvcap
import simcaps


# ------------------------------------------------------------------ a value that is not our cap any more
@pytest.mark.parametrize('now', [138, None, 0])         # set in the NVIDIA panel; a clean driver install; off
def test_a_driver_limit_that_changed_meanwhile_stays(pc, now):  # noqa: F811
    pc['v'] = 240
    simcaps.apply(log=quiet)
    assert pc['v'] == 100
    pc['v'] = now                                       # then the program is killed, or the window closed
    said = []
    simcaps.restore(log=said.append)
    assert pc['v'] == now and not simcaps._state_file().exists()
    assert any('changed meanwhile' in s for s in said)


def test_a_sims_limit_that_changed_meanwhile_stays(pc):  # noqa: F811
    simcaps.apply(log=quiet)
    own = pc['ini'].read_bytes().replace(b'=100.000000', b'=144.000000')    # in the sim's own menu
    pc['ini'].write_bytes(own)
    simcaps.restore(log=quiet)
    assert pc['ini'].read_bytes() == own and not simcaps._state_file().exists()


def test_a_limit_changed_after_a_stop_with_the_sim_open_stays(monkeypatch, pc):  # noqa: F811
    """The note waits for the sim to close; the pilot then sets 144 in it. The next start, with the flag, caps and
    puts back 144, not the older 240."""
    monkeypatch.setattr(simcaps, 'running', lambda p: True)
    monkeypatch.setattr(simcaps, '_restore_later', lambda *a: True)
    simcaps.apply(log=quiet)
    simcaps.restore(log=quiet)
    pc['ini'].write_bytes(pc['ini'].read_bytes().replace(b'=240.000000', b'=144.000000'))
    monkeypatch.setattr(simcaps, 'running', lambda p: False)
    simcaps.apply(log=quiet)
    assert b'=100.000000' in pc['ini'].read_bytes()
    simcaps.restore(log=quiet)
    assert b'=144.000000' in pc['ini'].read_bytes()


def test_our_own_cap_never_becomes_the_pilots_value(monkeypatch, pc):  # noqa: F811
    """The driver refused to take 100 back; the next stream runs at 60. The pilot's value is still 0, not 100."""
    simcaps.apply(log=quiet)
    works, refuse = nvcap.set_limit, [True]

    def refuses(v):
        if v == 0 and refuse[0]:
            raise nvcap.NvapiError('NvAPI_SaveSettings failed')
        works(v)
    monkeypatch.setattr(nvcap, 'set_limit', refuses)
    simcaps.restore(log=quiet)
    simcaps.apply(log=quiet, fps=60)
    assert pc['v'] == 60
    refuse[0] = False
    simcaps.restore(log=quiet)
    assert pc['v'] == 0 and not simcaps._state_file().exists()


@windows
@pytest.mark.parametrize('line, after', [(b'FrameRateLimit=144.000000', b'FrameRateLimit=144.000000'),
                                         (b'FrameRateLimit=100.000000', b'FrameRateLimit=240.000000'),
                                         (b'FrameRateLimit=60.000000', b'FrameRateLimit=240.000000')])
def test_the_helper_takes_back_only_our_cap(pc, helper, line, after):  # noqa: F811
    own = b'[x]\r\nName=\xe9\xff\r\n%s\r\nX=1\r\n'
    pc['ini'].write_bytes(own % line)
    assert simcaps._restore_later(pc['ini'], 'FrameRateLimit', '240.000000', 'NoSuchSim_x7', [60, 100])
    helper[-1].wait(30)
    assert pc['ini'].read_bytes() == own % after
    assert os.listdir(pc['ini'].parent) == [pc['ini'].name]


@windows
def test_the_helper_reads_a_value_in_quotes(tmp_path, helper):  # noqa: F811
    cfg = tmp_path / 'settings.cfg'
    cfg.write_bytes(b'fps_limit="100"\n')
    assert simcaps._restore_later(cfg, 'fps_limit', '"unlimited"', 'NoSuchSim_x7', [100])
    helper[-1].wait(30)
    assert cfg.read_bytes() == b'fps_limit="unlimited"\n'


# ------------------------------------------------------------------ the sims' files
def test_a_sims_file_is_replaced_never_rewritten_in_place(pc):  # noqa: F811
    """Rewritten in place it is empty for a moment, and the close of the window ends the program at a fixed time."""
    before = os.stat(pc['ini']).st_ino
    simcaps.apply(log=quiet)
    assert b'=100.000000' in pc['ini'].read_bytes() and os.stat(pc['ini']).st_ino != before


@windows
def test_a_write_protected_sims_file_stays_as_it_is(pc):  # noqa: F811
    own = pc['ini'].read_bytes()
    os.chmod(pc['ini'], 0o444)                          # pilots do this so that the sim cannot change it
    try:
        simcaps.apply(log=quiet)
        assert pc['ini'].read_bytes() == own and os.listdir(pc['ini'].parent) == [pc['ini'].name]
        simcaps.restore(log=quiet)
        assert pc['ini'].read_bytes() == own
    finally:
        os.chmod(pc['ini'], 0o666)


@windows
def test_an_umlaut_in_a_process_name_does_not_hide_an_open_sim(monkeypatch, tmp_path):
    listing = tmp_path / 'list.txt'
    listing.write_bytes(b'"Gr\x81n \x8d\x8f\x90\x98\x9d.exe","1"\r\n"Uncrashed-Win64-Shipping.exe","2"\r\n')
    fake = tmp_path / 'tasklist.cmd'
    fake.write_text('@type "%s"\n' % listing)
    monkeypatch.setattr(simcaps, '_system', lambda *a: str(fake))
    assert _REAL_RUNNING('Uncrashed') and not _REAL_RUNNING('TrypFPV')


@windows
def test_the_driver_library_comes_from_system32_only(monkeypatch):
    seen = []

    def dll(name, **kw):
        seen.append(kw.get('winmode'))
        raise OSError('not there')
    monkeypatch.setattr(ctypes, 'WinDLL', dll)
    with pytest.raises(nvcap.NvapiError):
        nvcap._Api()
    assert seen == [0x800]                              # LOAD_LIBRARY_SEARCH_SYSTEM32


# ------------------------------------------------------------------ the real main(), up to the picture and back
def _stream(rig, monkeypatch, pc, *argv):  # noqa: F811
    monkeypatch.setattr(sl, 'sim_cap_leftover', _REAL_LEFTOVER)
    seen = []

    def run(args, log=None):
        args.on_picture('ddagrab', 'h264_nvenc', 100, {'shown': 30})
        end = time.monotonic() + (5 if argv else 0.5)
        while time.monotonic() < end and not (pc['v'] == 100 and b'=100.0' in pc['ini'].read_bytes()):
            time.sleep(0.02)
        seen.append((pc['v'], pc['ini'].read_bytes()))
    _plain_start(rig, run, *argv)
    return seen[0]


def test_without_the_flag_nothing_of_this_pc_is_looked_at(rig, monkeypatch, pc, tmp_path):  # noqa: F811
    touched = []
    for module, names in ((nvcap, ('get_limit', 'set_limit', '_Api')),
                          (simcaps, ('sims', 'running', 'start', 'apply', '_set', '_replace', '_note',
                                     '_restore_later'))):
        for name in names:
            monkeypatch.setattr(module, name, lambda *a, _n=name, **k: touched.append(_n), raising=False)
    own = pc['ini'].read_bytes()
    assert _stream(rig, monkeypatch, pc) == (0, own)
    assert touched == [] and pc['v'] == 0 and pc['ini'].read_bytes() == own
    assert not (tmp_path / 'ShramkoGogglesLink' / 'simcaps.json').exists()


@pytest.mark.skipif(sys.platform != 'win32', reason='--sim-cap is Windows only')
def test_with_the_flag_the_values_come_back_also_when_the_window_handler_is_not_there(rig, monkeypatch, pc):  # noqa: F811
    """The rig's deadman has no current(): the cap has been started by then, its values must come back all the same."""
    own = pc['ini'].read_bytes()
    during = _stream(rig, monkeypatch, pc, '--sim-cap')
    assert during == (100, own.replace(b'=240.000000', b'=100.000000'))
    assert pc['v'] == 0 and pc['ini'].read_bytes() == own
