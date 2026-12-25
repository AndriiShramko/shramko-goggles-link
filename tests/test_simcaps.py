"""simcaps: the goggles' 100 fps cap is set only while the app runs, and the pilot's value comes back."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'eyepiece-pc'))
import simcaps  # noqa: E402
import pytest  # noqa: E402

_REAL_RESTORE_LATER = simcaps._restore_later


@pytest.fixture(autouse=True)
def fake_nvidia(monkeypatch):
    """Never touch the real driver in tests: a fake global Max Frame Rate."""
    import nvcap
    state = {'v': nvcap.NOT_SET}
    monkeypatch.setattr(nvcap, 'get_limit', lambda: state['v'])
    monkeypatch.setattr(nvcap, 'set_limit', lambda v: state.update(v=v))
    return state


@pytest.fixture(autouse=True)
def no_real_processes(monkeypatch):
    """Never look at the real sims (one may be open on this PC) nor start helpers by accident."""
    later = []
    monkeypatch.setattr(simcaps, 'running', lambda p: False)
    monkeypatch.setattr(simcaps, '_restore_later', lambda *a: later.append(a) or True)
    return later


def _fake(tmp_path, monkeypatch, value):
    ini = tmp_path / 'Uncrashed' / 'Saved' / 'Config' / 'WindowsNoEditor' / 'GameUserSettings.ini'
    ini.parent.mkdir(parents=True)
    ini.write_text('[/Script/Engine.GameUserSettings]\nbUseVSync=False\nFrameRateLimit=%s\nResolutionSizeX=1920\n'
                   % value, encoding='utf-8')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path / 'Roaming'))
    monkeypatch.setattr(simcaps, 'running', lambda p: False)
    return ini


def test_cap_then_restore(tmp_path, monkeypatch):
    ini = _fake(tmp_path, monkeypatch, '0.000000')
    assert simcaps.apply(log=lambda *_: None) == ['NVIDIA (all games)', 'Uncrashed']
    assert 'FrameRateLimit=100.000000' in ini.read_text()
    simcaps.restore(log=lambda *_: None)
    text = ini.read_text()
    assert 'FrameRateLimit=0.000000' in text and 'ResolutionSizeX=1920' in text
    assert not simcaps._state_file().exists()


def test_already_100_untouched(tmp_path, monkeypatch, fake_nvidia):
    fake_nvidia['v'] = 100
    _fake(tmp_path, monkeypatch, '100.000000')
    assert simcaps.apply(log=lambda *_: None) == []
    assert not simcaps._state_file().exists()


def test_crash_leftover_is_restored_first(tmp_path, monkeypatch):
    ini = _fake(tmp_path, monkeypatch, '240.000000')
    simcaps.apply(log=lambda *_: None)            # app "crashes" here: no restore
    simcaps.apply(log=lambda *_: None)            # next start
    simcaps.restore(log=lambda *_: None)
    assert 'FrameRateLimit=240.000000' in ini.read_text()


def test_all_sims_capped_and_restored(tmp_path, monkeypatch):
    local, roaming = tmp_path / 'Local', tmp_path / 'Roaming'
    tryp = local / 'TrypFPV' / 'Saved' / 'Config' / 'Windows' / 'GameUserSettings.ini'
    zone = roaming / 'Godot' / 'app_userdata' / 'The Zone' / 'settings.cfg'
    lift = tmp_path / 'LocalLow' / 'LuGus Studios' / 'Liftoff' / 'Config' / 'System.xml'
    for p in (tryp, zone, lift):
        p.parent.mkdir(parents=True)
    tryp.write_text('_frameRateLimitInMenu=144.000000\nFrameRateLimit=0.000000\n', encoding='utf-8')
    zone.write_text('[general]\nfps_limit="unlimited"\nPHYSICS_FPS=500\n', encoding='utf-8')
    lift.write_text('<Config>\n\t<LimitFramerate>False</LimitFramerate>\n</Config>\n', encoding='utf-8')
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    monkeypatch.setenv('APPDATA', str(roaming))
    monkeypatch.setattr(simcaps, 'running', lambda p: False)
    assert sorted(simcaps.apply(log=lambda *_: None)) == ['NVIDIA (all games)', 'TRYP FPV', 'The Zone']
    assert 'FrameRateLimit=100.000000' in tryp.read_text() and '_frameRateLimitInMenu=144' in tryp.read_text()
    assert 'fps_limit="100"' in zone.read_text()
    assert '<LimitFramerate>False</LimitFramerate>' in lift.read_text()      # Liftoff: driver only
    simcaps.restore(log=lambda *_: None)
    assert 'FrameRateLimit=0.000000' in tryp.read_text()
    assert 'fps_limit="unlimited"' in zone.read_text()
    assert '<LimitFramerate>False</LimitFramerate>' in lift.read_text()


def test_nvidia_limit_restored(tmp_path, monkeypatch, fake_nvidia):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path / 'Roaming'))
    fake_nvidia['v'] = 0                          # pilot's own: limiter off
    simcaps.apply(log=lambda *_: None)
    assert fake_nvidia['v'] == 100
    simcaps.apply(log=lambda *_: None)            # crash + restart: own value first, then 100 again
    simcaps.restore(log=lambda *_: None)
    assert fake_nvidia['v'] == 0


def test_sim_still_open_gets_its_value_after_closing(tmp_path, monkeypatch, no_real_processes):
    """The sim was open when the app closed: it saves 100 again from memory. Its value goes back
    when it closes (helper), and the next app start still knows the pilot's value."""
    ini = _fake(tmp_path, monkeypatch, '0.000000')
    simcaps.apply(log=lambda *_: None)
    monkeypatch.setattr(simcaps, 'running', lambda p: p == 'Uncrashed')
    simcaps.restore(log=lambda *_: None)
    assert no_real_processes and no_real_processes[0][1:] == ('FrameRateLimit', '0.000000', 'Uncrashed', [100])
    ini.write_text(ini.read_text().replace('FrameRateLimit=0.000000', 'FrameRateLimit=100.000000'))  # game saves
    monkeypatch.setattr(simcaps, 'running', lambda p: False)
    assert 'Uncrashed' in simcaps.apply(log=lambda *_: None)     # next start: still capped, value kept
    simcaps.restore(log=lambda *_: None)
    assert 'FrameRateLimit=0.000000' in ini.read_text()
    assert not simcaps._state_file().exists()


def _read_while_replaced(path):
    """The file's bytes, or None while the helper's [IO.File]::Replace has it in the middle of the swap: Windows
    then refuses the open (PermissionError, seen in CI run 50797218368 on 21.12.2026)."""
    try:
        return path.read_bytes()
    except PermissionError:
        return None


@pytest.mark.skipif(sys.platform != 'win32', reason='PowerShell helper is Windows-only')
def test_restore_helper_really_writes(tmp_path):
    import time
    ini = tmp_path / 'GameUserSettings.ini'
    ini.write_bytes(b'[x]\r\nFrameRateLimit=100.000000\r\nResolutionSizeX=1920\r\n')
    assert _REAL_RESTORE_LATER(ini, 'FrameRateLimit', '240.000000', 'NoSuchSim_x7')
    for _ in range(80):
        if b'240' in (_read_while_replaced(ini) or b''):
            break
        time.sleep(0.25)
    time.sleep(0.25)                     # the swap has ended once the new bytes were read; one more read to be sure
    assert ini.read_bytes() == b'[x]\r\nFrameRateLimit=240.000000\r\nResolutionSizeX=1920\r\n'


def test_cap_follows_the_stream_rate(tmp_path, monkeypatch, fake_nvidia):
    """A 60 fps stream caps at 60, not at a fixed 100; the pilot's values still come back."""
    ini = _fake(tmp_path, monkeypatch, '144.000000')
    simcaps.apply(log=lambda *_: None, fps=60)
    assert 'FrameRateLimit=60.000000' in ini.read_text() and fake_nvidia['v'] == 60
    simcaps.restore(log=lambda *_: None)
    assert 'FrameRateLimit=144.000000' in ini.read_text() and fake_nvidia['v'] is None


def test_launcher_knows_the_flag():
    import importlib
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    sgl = importlib.import_module('shramko_goggles_link')
    assert sgl.SIM_CAP_FLAG in sgl.FLAGS
    assert callable(sgl.sim_cap_start) and callable(sgl.sim_cap_stop)
