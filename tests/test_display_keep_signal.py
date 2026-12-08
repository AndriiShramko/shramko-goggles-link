"""The 1920x1080 switch keeps the monitor's own signal when the refresh does not change (web360/display.py).

ChangeDisplaySettingsExW changed the signal to a 1920x1080 TV timing (60.000 Hz, CEA-861), which NVIDIA's driver sends
as limited-range RGB: during a session the monitor showed black as grey and washed-out colours (a 4K monitor on
DisplayPort, 08.12). SetDisplayConfig with a new source mode changes only the desktop; the card scales.

Every Windows call goes to a fake user32: no test changes the real display mode.
"""
import pytest

from test_web360_display import D1, FakeUser32
from web360 import display as d


class FakeDisplayConfig(FakeUser32):
    """FakeUser32 plus the DisplayConfig API: one active path per monitor, its source mode follows `cur`."""

    def __init__(self, sdc_result=0, **mons):
        super().__init__(**mons)
        self.sdc_result = sdc_result
        self.sdc_calls = []
        self.names = list(self.mon)

    def GetDisplayConfigBufferSizes(self, flags, n_paths, n_modes):
        n_paths._obj.value, n_modes._obj.value = len(self.names), 2 * len(self.names)
        return 0

    def QueryDisplayConfig(self, flags, n_paths, paths, n_modes, modes, topology):
        assert flags == d.QDC_ONLY_ACTIVE_PATHS
        for i, name in enumerate(self.names):
            p = paths[i]
            p.sourceInfo.id, p.sourceInfo.modeInfoIdx = i, 2 * i
            p.targetInfo.id, p.targetInfo.modeInfoIdx, p.targetInfo.scaling = 100 + i, 2 * i + 1, 1
            w, h, _ = self.mon[name]['cur']
            modes[2 * i].infoType, modes[2 * i].mode.source.width, modes[2 * i].mode.source.height = 1, w, h
            modes[2 * i + 1].infoType = 2
        return 0

    def DisplayConfigGetDeviceInfo(self, ref):
        info = ref._obj
        assert info.header.type == d.DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME
        info.viewGdiDeviceName = self.names[info.header.id]
        return 0

    def SetDisplayConfig(self, n_paths, paths, n_modes, modes, flags):
        i = 0
        src = modes[paths[i].sourceInfo.modeInfoIdx].mode.source
        self.sdc_calls.append(dict(flags=flags, size=(src.width, src.height), scaling=paths[i].targetInfo.scaling,
                                   target_mode=paths[i].targetInfo.modeInfoIdx, n=(n_paths, n_modes)))
        if self.sdc_result == 0:
            name = self.names[i]
            hz = self.mon[name]['cur'][2]
            self.mon[name]['cur'] = (src.width, src.height, hz)        # the desktop changes, the signal's rate stays
        return self.sdc_result


UHD = [(1920, 1080, 50), (1920, 1080, 59), (1920, 1080, 60), (3840, 2160, 30), (3840, 2160, 60)]


def test_a_backend_without_the_api_keeps_the_old_way():
    assert d.Win32Display(FakeUser32(**{D1: ((3840, 2160, 60), UHD)})).keeps_signal is False
    assert d.Win32Display(FakeDisplayConfig(**{D1: ((3840, 2160, 60), UHD)})).keeps_signal is True


def test_the_same_refresh_changes_only_the_desktop():
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 60), UHD)})
    backend = d.Win32Display(u)
    assert backend.set(D1, d.Mode(1920, 1080, 60, 32)) == d.DISP_CHANGE_SUCCESSFUL
    assert u.calls == []                                    # no ChangeDisplaySettingsExW: the signal is not touched
    call, = u.sdc_calls
    assert call['size'] == (1920, 1080)
    assert call['scaling'] == d.DISPLAYCONFIG_SCALING_ASPECTRATIOCENTEREDMAX
    assert call['target_mode'] == 1                         # the target mode (the signal) is passed on as it was
    # applied, not saved: a restart of Windows comes back in the registry mode, as with CDS_FULLSCREEN before
    assert call['flags'] == d.SDC_APPLY | d.SDC_USE_SUPPLIED_DISPLAY_CONFIG | d.SDC_ALLOW_CHANGES
    assert not call['flags'] & 0x200                        # SDC_SAVE_TO_DATABASE
    assert backend.current(D1)[:3] == (1920, 1080, 60)
    assert backend.reset(D1) == 0 and backend.current(D1)[:3] == (3840, 2160, 60)


def test_another_refresh_still_needs_a_new_signal():
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 30), UHD)})
    assert d.Win32Display(u).set(D1, d.Mode(1920, 1080, 60, 32)) == 0
    assert u.sdc_calls == [] and u.calls == [(D1, (1920, 1080, 60), d.CDS_FULLSCREEN)]


def test_a_refused_desktop_change_falls_back_to_the_old_way():
    u = FakeDisplayConfig(sdc_result=87, **{D1: ((3840, 2160, 60), UHD)})       # ERROR_INVALID_PARAMETER
    assert d.Win32Display(u).set(D1, d.Mode(1920, 1080, 60, 32)) == 0
    assert len(u.sdc_calls) == 1 and u.calls == [(D1, (1920, 1080, 60), d.CDS_FULLSCREEN)]


def test_an_unknown_monitor_is_not_touched_by_the_desktop_change():
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 60), UHD)})
    assert d.Win32Display(u).desktop_only('\\\\.\\DISPLAY9', 1920, 1080) == 'monitor not found'
    assert u.sdc_calls == []


@pytest.mark.parametrize('cur_hz', [60, 59])
def test_the_hold_keeps_the_monitors_refresh_and_says_so(tmp_path, cur_hz):
    u = FakeDisplayConfig(**{D1: ((3840, 2160, cur_hz), UHD)})
    said = []
    hold = d.DisplayHold(D1, d.Win32Display(u), say=said.append, path=str(tmp_path / 'note.json'))
    assert hold.apply('match') is True
    # 59 Hz (Windows' 59.94) counts as 60: the pick keeps the monitor's own refresh, so the check after the
    # switch and the note for a restore after a crash name what Windows reads
    assert hold.target[:3] == (1920, 1080, cur_hz) and u.mon[D1]['cur'] == (1920, 1080, cur_hz)
    assert any('keeps its own signal' in s for s in said), said
    hold.restore()
    assert u.mon[D1]['cur'] == (3840, 2160, cur_hz)


def test_a_backend_that_cannot_keep_the_signal_picks_as_before(tmp_path):
    u = FakeUser32(**{D1: ((3840, 2160, 59), UHD)})
    said = []
    hold = d.DisplayHold(D1, d.Win32Display(u), say=said.append, path=str(tmp_path / 'note.json'))
    assert hold.apply('match') is True
    assert hold.target[:3] == (1920, 1080, 60)              # the best 1920x1080 refresh, through the old call
    assert not any('keeps its own signal' in s for s in said)
