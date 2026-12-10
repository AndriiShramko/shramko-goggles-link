"""The 1920x1080 switch keeps the monitor's own signal, and never gives it a TV timing it can avoid (web360/display.py).

ChangeDisplaySettingsExW changed the signal to a 1920x1080 TV timing (60.000 Hz, CTA-861), which NVIDIA's driver sends
as limited-range RGB: during a session the monitor showed black as grey and washed-out colours (a 4K monitor on
DisplayPort, 08.12; by hand the same monitor was washed out at 3840x2160 30.000 Hz, not at 29.98 Hz, its own timing).
SetDisplayConfig with a new source mode changes only the desktop; the card scales. A monitor below 60 Hz needs a new
signal: the one that is not a TV timing wins, read back after each try.

Every Windows call goes to a fake user32: no test changes the real display mode.
"""
import os

import pytest

from test_web360_display import D1, FakeUser32
from web360 import display as d

# (width, height, refresh as Windows lists it) -> (total width, total height, pixel rate, refresh)
SIGNALS = {
    (1920, 1080, 60): (2200, 1125, 148_500_000, 60.0),          # CTA-861 VIC 16: what 1.6.5 got (measured)
    (1920, 1080, 59): (2200, 1125, 148_351_648, 59.94),
    (1920, 1080, 50): (2640, 1125, 148_500_000, 50.0),
    (1920, 1080, 120): (2200, 1125, 297_000_000, 120.0),
    (3840, 2160, 30): (4400, 2250, 297_000_000, 30.0),          # VIC 95: washed out by hand (owner, 08.12)
    (3840, 2160, 29): (4000, 2191, 262_750_000, 29.981),        # the monitor's own (measured), fine by hand
    (3840, 2160, 60): (4000, 2222, 533_250_000, 59.997),        # the monitor's own (measured)
}


class FakeDisplayConfig(FakeUser32):
    """FakeUser32 plus the DisplayConfig API: one active path per monitor. The source mode (desktop) follows `cur`;
    the target mode (signal) follows ChangeDisplaySettingsExW only, and is described by `signals`."""

    def __init__(self, sdc_result=0, refuse_scaling=None, signals=None, **mons):
        super().__init__(**mons)
        self.sdc_result = sdc_result
        self.refuse_scaling = refuse_scaling
        self.signals = dict(SIGNALS)
        self.signals.update(signals or {})
        self.sdc_calls = []
        self.names = list(self.mon)
        for mon in self.mon.values():
            mon['sig'] = mon['cur']

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        rc = super().ChangeDisplaySettingsExW(name, ref, hwnd, flags, lparam)
        if rc == 0:
            self.mon[name]['sig'] = self.mon[name]['cur']
        return rc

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
            sw, sh, shz = self.mon[name]['sig']
            tw, th, rate, hz = self.signals.get((sw, sh, shz), (sw + 160, sh + 62, 0, float(shz)))
            t = modes[2 * i + 1].mode.target
            t.activeSize.cx, t.activeSize.cy, t.totalSize.cx, t.totalSize.cy = sw, sh, tw, th
            t.pixelRate = rate or int(tw * th * hz)
            t.vSyncFreq.Numerator, t.vSyncFreq.Denominator = int(round(hz * 1000)), 1000
        return 0

    def DisplayConfigGetDeviceInfo(self, ref):
        info = ref._obj
        assert info.header.type == d.DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME
        info.viewGdiDeviceName = self.names[info.header.id]
        return 0

    def SetDisplayConfig(self, n_paths, paths, n_modes, modes, flags):
        assert n_paths == len(self.names)                       # every active path is passed on
        changed = []
        for i, name in enumerate(self.names):
            src = modes[paths[i].sourceInfo.modeInfoIdx].mode.source
            if (src.width, src.height) != self.mon[name]['cur'][:2]:
                changed.append(dict(name=name, size=(src.width, src.height), scaling=paths[i].targetInfo.scaling,
                                    target_mode=paths[i].targetInfo.modeInfoIdx))
        first = changed[0] if changed else dict(name=None, size=None, scaling=None, target_mode=None)
        self.sdc_calls.append(dict(first, flags=flags, n=(n_paths, n_modes), changed=[c['name'] for c in changed]))
        refused = self.refuse_scaling is not None and first['scaling'] == self.refuse_scaling
        rc = 87 if refused else self.sdc_result                                     # ERROR_INVALID_PARAMETER
        if rc == 0:
            for c in changed:
                hz = self.mon[c['name']]['cur'][2]
                self.mon[c['name']]['cur'] = c['size'] + (hz,)      # the desktop changes, the signal stays
        return rc


UHD = [(1920, 1080, 50), (1920, 1080, 59), (1920, 1080, 60), (3840, 2160, 29), (3840, 2160, 30), (3840, 2160, 60)]
D5 = '\\\\.\\DISPLAY5'


def hold_for(u, tmp_path):
    said = []
    return d.DisplayHold(D1, d.Win32Display(u), say=said.append, path=str(tmp_path / 'note.json')), said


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
    assert backend.signal(D1) == d.Signal(3840, 2160, 4000, 2222, 533_250_000, 59.997)
    assert backend.reset(D1) == 0 and backend.current(D1)[:3] == (3840, 2160, 60)


def test_another_refresh_still_needs_a_new_signal():
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 30), UHD)})
    assert d.Win32Display(u).set(D1, d.Mode(1920, 1080, 60, 32)) == 0
    assert u.sdc_calls == [] and u.calls == [(D1, (1920, 1080, 60), d.CDS_FULLSCREEN)]


def test_a_refused_scaling_is_tried_once_more_with_the_paths_own():
    u = FakeDisplayConfig(refuse_scaling=d.DISPLAYCONFIG_SCALING_ASPECTRATIOCENTEREDMAX, **{D1: ((3840, 2160, 60), UHD)})
    assert d.Win32Display(u).set(D1, d.Mode(1920, 1080, 60, 32)) == 0
    assert [c['scaling'] for c in u.sdc_calls] == [d.DISPLAYCONFIG_SCALING_ASPECTRATIOCENTEREDMAX, 1]
    assert u.calls == [] and u.mon[D1]['sig'] == (3840, 2160, 60)


def test_a_refused_desktop_change_falls_back_to_the_old_way():
    u = FakeDisplayConfig(sdc_result=87, **{D1: ((3840, 2160, 60), UHD)})       # ERROR_INVALID_PARAMETER
    assert d.Win32Display(u).set(D1, d.Mode(1920, 1080, 60, 32)) == 0
    assert len(u.sdc_calls) == 2 and u.calls == [(D1, (1920, 1080, 60), d.CDS_FULLSCREEN)]


def test_an_unknown_monitor_is_not_touched_by_the_desktop_change():
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 60), UHD)})
    assert d.Win32Display(u).desktop_only('\\\\.\\DISPLAY9', 1920, 1080) == 'monitor not found'
    assert d.Win32Display(u).signal('\\\\.\\DISPLAY9') is None
    assert u.sdc_calls == []


@pytest.mark.parametrize('sig, tv', [
    (d.Signal(1920, 1080, 2200, 1125, 148_500_000, 60.0), True),       # 1.6.5's switch (measured)
    (d.Signal(1920, 1080, 2200, 1125, 148_351_648, 59.94), True),
    (d.Signal(1920, 1080, 2640, 1125, 148_500_000, 50.0), True),
    (d.Signal(1920, 1080, 2200, 1125, 297_000_000, 120.0), True),
    (d.Signal(3840, 2160, 4400, 2250, 297_000_000, 30.0), True),        # washed out by hand (owner, 08.12)
    (d.Signal(3840, 2160, 4000, 2222, 533_250_000, 59.997), False),     # the owner's 4K at "60" (measured)
    (d.Signal(3840, 2160, 4000, 2191, 262_750_000, 29.981), False),     # the owner's 4K at 29.98, fine by hand
    (d.Signal(1920, 1080, 2080, 1111, 138_500_000, 59.934), False),     # CVT reduced blanking 1080p60
    (d.Signal(2560, 1440, 2720, 1481, 241_500_000, 59.951), False),
    (d.Signal(1920, 1080, 2200, 1125, 148_500_000, 75.0), False),       # TV totals at a rate TV does not have
    (None, False),
])
def test_tv_timing(sig, tv):
    assert d.tv_timing(sig) is tv


@pytest.mark.parametrize('cur_hz', [60, 59])
def test_the_hold_keeps_the_monitors_refresh_and_says_so(tmp_path, cur_hz):
    u = FakeDisplayConfig(**{D1: ((3840, 2160, cur_hz), UHD)})
    hold, said = hold_for(u, tmp_path)
    assert hold.apply('match') is True
    # 59 Hz (Windows' 59.94) counts as 60: the pick keeps the monitor's own refresh, so the check after the
    # switch and the note for a restore after a crash name what Windows reads
    assert hold.target[:3] == (1920, 1080, cur_hz) and u.mon[D1]['cur'] == (1920, 1080, cur_hz)
    assert u.calls == [] and u.mon[D1]['sig'] == (3840, 2160, cur_hz)
    assert any('keeps its own signal' in s for s in said), said
    assert not any('TV timing' in s for s in said)
    hold.restore()
    assert u.mon[D1]['cur'] == (3840, 2160, cur_hz)


@pytest.mark.parametrize('cur, modes', [
    # 1.6.5 picked 1080p at 120 Hz here (a new signal, TV timing): the monitor's own 60 Hz stays
    ((3840, 2160, 60), [(1920, 1080, 60), (1920, 1080, 120), (3840, 2160, 60)]),
    # 1.6.5 dropped this monitor to 1080p at 60 Hz (TV timing, and 60 instead of 144): its 144 Hz stays
    ((2560, 1440, 144), [(1920, 1080, 60), (2560, 1440, 60), (2560, 1440, 144)]),
])
def test_a_monitor_at_60_hz_or_more_keeps_its_refresh_whatever_1080p_it_lists(tmp_path, cur, modes):
    u = FakeDisplayConfig(**{D1: (cur, modes)})
    hold, said = hold_for(u, tmp_path)
    assert hold.apply('match') is True
    assert hold.target[:3] == (1920, 1080, cur[2]) and u.mon[D1]['sig'] == cur
    assert u.calls == [] and [c['size'] for c in u.sdc_calls] == [(1920, 1080)]
    assert any('keeps its own signal' in s for s in said), said
    hold.restore()
    assert u.mon[D1]['cur'] == cur


def test_the_web360_switch_keeps_the_refresh_too(tmp_path):
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 60), [(1920, 1080, 60), (1920, 1080, 120), (3840, 2160, 60)])})
    hold, said = hold_for(u, tmp_path)
    assert hold.apply('auto') is True
    assert hold.target[:3] == (1920, 1080, 60) and u.calls == []


def test_below_60_hz_the_monitors_own_size_comes_first(tmp_path):
    # the owner's monitor at 3840x2160 29.98 Hz: its own 60 Hz signal, then only the desktop; no TV timing
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 29), UHD)})
    hold, said = hold_for(u, tmp_path)
    assert hold.apply('match') is True
    assert u.calls == [(D1, (3840, 2160, 60), d.CDS_FULLSCREEN)]
    assert [c['size'] for c in u.sdc_calls] == [(1920, 1080)]
    assert hold.target[:3] == (1920, 1080, 60) and u.mon[D1]['sig'] == (3840, 2160, 60)
    assert not any('TV timing' in s or 'keeps its own signal' in s for s in said), said
    hold.restore()
    assert u.mon[D1]['cur'] == (3840, 2160, 29)


# the reviewer's PC (review #224 s2): 3840x2160 at 30 Hz is VIC 95, no 3840x2160 at 60 Hz, 1920x1080 at 24 to 60 Hz
PC_4K30 = [(1920, 1080, 24), (1920, 1080, 25), (1920, 1080, 30), (1920, 1080, 50), (1920, 1080, 59),
           (1920, 1080, 60), (3840, 2160, 30)]
VIC_97 = {(3840, 2160, 60): (4400, 2250, 594_000_000, 60.0)}     # 3840x2160 at 60 Hz as a TV timing (HDMI)


@pytest.mark.parametrize('policy, cur, modes', [
    ('match', (3840, 2160, 30), PC_4K30),
    ('auto', (1920, 1080, 30), [(1920, 1080, 30), (1920, 1080, 59), (1920, 1080, 60)]),     # a TV at 1080p 30 Hz
], ids=['4k30-vic95', 'tv-1080p30'])
def test_a_monitor_already_on_a_tv_timing_gets_the_pick_alone_and_no_line(tmp_path, policy, cur, modes):
    u = FakeDisplayConfig(signals={(1920, 1080, 30): (2200, 1125, 74_250_000, 30.0)}, **{D1: (cur, modes)})
    assert d.tv_timing(d.Win32Display(u).signal(D1))
    hold, said = hold_for(u, tmp_path)
    assert hold.apply(policy) is True
    assert [c[1] for c in u.calls] == [(1920, 1080, 60)] and u.sdc_calls == []     # 1.6.5's one mode change
    assert hold.target[:3] == (1920, 1080, 60)
    assert not any('TV timing' in s for s in said), said    # the owner's own mode had the same range
    hold.restore()
    assert u.mon[D1]['cur'] == cur


def test_below_60_hz_when_both_signals_are_tv_timings_the_pick_stays_with_one_line(tmp_path):
    # the monitor's own 29.981 Hz is not a TV timing; its 3840x2160 at "60" is (VIC 97), and so is 1.6.5's pick
    u = FakeDisplayConfig(signals=VIC_97, **{D1: ((3840, 2160, 29), UHD)})
    hold, said = hold_for(u, tmp_path)
    assert hold.apply('match') is True
    assert [c[1] for c in u.calls] == [(3840, 2160, 60), (1920, 1080, 60)]
    assert len(u.sdc_calls) == 1                            # three mode changes in all, never a fourth
    assert hold.target[:3] == (1920, 1080, 60) and u.mon[D1]['cur'] == u.mon[D1]['sig'] == (1920, 1080, 60)
    line, = [s for s in said if 'TV timing' in s]
    assert '1920x1080 at 60.000 Hz' in line and 'Output dynamic range: Full' in line
    assert 'On a TV, leave it as it is' in line             # review #224 s3
    hold.restore()
    assert u.mon[D1]['cur'] == (3840, 2160, 29)


def test_the_note_follows_the_mode_the_monitor_shows(tmp_path):
    import json
    # 3840x2160 at 59.94 Hz keeps its signal; the driver refuses the desktop, so 1.6.5's 60 Hz pick follows
    u = FakeDisplayConfig(sdc_result=87, **{D1: ((3840, 2160, 59), UHD + [(3840, 2160, 59)])})
    hold, _ = hold_for(u, tmp_path)
    assert hold.apply('match') is True
    with open(str(tmp_path / 'note.json'), encoding='utf-8') as f:
        note = json.load(f)
    assert note['set'][:3] == [1920, 1080, 60] and note['before'][:3] == [3840, 2160, 59]
    assert [m[:3] for m in note['ours']] == [[1920, 1080, 59], [1920, 1080, 60]]
    # a killed session: the next start finds the monitor at the noted mode and puts the owner's back
    assert d.restore_stale(d.Win32Display(u), path=str(tmp_path / 'note.json'), say=lambda s: None,
                           alive=lambda pid: False) is True
    assert u.mon[D1]['cur'] == (3840, 2160, 59)


def test_a_kept_desktop_the_driver_refuses_falls_back_and_names_the_tv_timing(tmp_path):
    u = FakeDisplayConfig(sdc_result=87, **{D1: ((3840, 2160, 60), UHD)})
    hold, said = hold_for(u, tmp_path)
    assert hold.apply('match') is True
    assert u.calls == [(D1, (1920, 1080, 60), d.CDS_FULLSCREEN)]          # the old way, as 1.6.5
    assert not any('keeps its own signal' in s for s in said)
    assert any('TV timing' in s for s in said), said
    hold.restore()
    assert u.mon[D1]['cur'] == (3840, 2160, 60)


def test_nothing_switched_nothing_changed(tmp_path):
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 30), [(1920, 1080, 60), (3840, 2160, 30)])})
    u.refuse = -2                                               # DISP_CHANGE_BADMODE for every mode
    hold, said = hold_for(u, tmp_path)
    assert hold.apply('match') is False
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and not hold.active
    assert not (tmp_path / 'note.json').exists()
    assert any('did not switch' in s for s in said), said


def test_with_two_monitors_only_the_named_one_changes(tmp_path):
    # the owner's PC: the second monitor's path comes first in Windows' list
    u = FakeDisplayConfig(**{D5: ((1920, 1080, 60), [(1920, 1080, 60)]), D1: ((3840, 2160, 60), UHD)})
    hold, said = hold_for(u, tmp_path)
    assert hold.apply('match') is True
    call, = u.sdc_calls
    assert call['changed'] == [D1] and call['target_mode'] == 3 and call['n'] == (2, 4)
    assert u.mon[D1]['cur'] == (1920, 1080, 60) and u.mon[D5]['cur'] == (1920, 1080, 60) and u.calls == []
    assert d.Win32Display(u).signal(D5) == d.Signal(1920, 1080, 2200, 1125, 148_500_000, 60.0)
    hold.restore()
    assert u.mon[D1]['cur'] == (3840, 2160, 60) and u.mon[D5]['cur'] == (1920, 1080, 60)


def test_the_note_names_every_step_of_the_switch(tmp_path):
    import json
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 29), UHD)})
    notes = []
    u.on_set = lambda want: notes.append(json.load(open(str(tmp_path / 'note.json'), encoding='utf-8')))
    hold, _ = hold_for(u, tmp_path)
    assert hold.apply('match') is True
    first, = notes                                          # written before the first step (3840x2160 at 60 Hz)
    assert first['set'][:3] == [1920, 1080, 60] and [3840, 2160, 60, 32] in first['ours']
    with open(str(tmp_path / 'note.json'), encoding='utf-8') as f:
        assert json.load(f) == first                        # both steps done: the same modes, written once


def test_a_restore_between_the_two_steps_puts_the_owners_mode_back(tmp_path):
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 29), UHD)})
    hold, said = hold_for(u, tmp_path)
    assert hold.apply('match') is True
    u.mon[D1]['cur'] = (3840, 2160, 60)                     # as if closed after the first step
    assert hold.restore() is True
    assert u.mon[D1]['cur'] == (3840, 2160, 29)
    assert not any('changed by something else' in s for s in said), said


def test_the_next_start_puts_the_mode_back_from_the_first_step_too(tmp_path):
    import json
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 60), UHD)})        # a session killed between the two steps
    u.mon[D1]['registry'] = (3840, 2160, 29)
    path = str(tmp_path / 'note.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(dict(monitor=D1, before=[3840, 2160, 29, 32], set=[1920, 1080, 60, 32],
                       ours=[[1920, 1080, 60, 32], [3840, 2160, 60, 32]], time=0, pid=0), f)
    said = []
    assert d.restore_stale(d.Win32Display(u), path=path, say=said.append) is True
    assert u.mon[D1]['cur'] == (3840, 2160, 29) and 'at 3840x2160 at 60 Hz' in said[0]


def test_the_owners_mode_comes_back_as_a_mode_not_as_a_scaled_desktop(tmp_path):
    import json
    u = FakeDisplayConfig(**{D1: ((1920, 1080, 60), UHD + [(2560, 1440, 60)])})   # the registry has another mode
    u.mon[D1]['registry'] = (3840, 2160, 60)
    path = str(tmp_path / 'note.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(dict(monitor=D1, before=[2560, 1440, 60, 32], set=[1920, 1080, 60, 32], time=0, pid=0), f)
    assert d.restore_stale(d.Win32Display(u), path=path, say=lambda s: None) is True
    assert u.calls[-1] == (D1, (2560, 1440, 60), d.CDS_FULLSCREEN) and u.sdc_calls == []
    assert u.mon[D1]['cur'] == u.mon[D1]['sig'] == (2560, 1440, 60)


def test_a_heavy_film_refresh_on_top_of_the_kept_desktop_is_put_back_too(tmp_path):
    # u166-8k: the 360 session lowers the refresh for a heavy film after the size switch; the restore owns that mode
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 60), UHD)})
    hold, said = hold_for(u, tmp_path)
    assert hold.apply('auto') is True and u.mon[D1]['sig'] == (3840, 2160, 60)
    assert hold.lower_for_film(30, 0.3) is True
    assert u.mon[D1]['cur'] == (1920, 1080, 50)            # a new signal (ChangeDisplaySettingsExW), as on main
    assert hold.restore() is True
    assert u.mon[D1]['cur'] == u.mon[D1]['sig'] == (3840, 2160, 60)
    assert not any('changed by something else' in s for s in said), said


def test_a_refused_desktop_step_goes_on_without_setting_a_signal_twice(tmp_path):
    u = FakeDisplayConfig(sdc_result=87, **{D1: ((3840, 2160, 29), UHD)})
    hold, said = hold_for(u, tmp_path)
    assert hold.apply('match') is True
    assert [c[1] for c in u.calls] == [(3840, 2160, 60), (1920, 1080, 60)]
    assert hold.target[:3] == (1920, 1080, 60)
    hold.restore()
    assert u.mon[D1]['cur'] == (3840, 2160, 29)


class Killed(BaseException):
    pass


def test_m7_killed_after_a_refused_desktop_step_the_next_start_finds_the_first_step(tmp_path):
    # review #224 m7: the monitor shows the first step (3840x2160 at 60 Hz) while the next try's signal is set
    u = FakeDisplayConfig(sdc_result=87, **{D1: ((3840, 2160, 29), UHD)})

    def die(want):
        if want == (1920, 1080, 60):
            raise Killed()
    u.on_set = die
    hold, _ = hold_for(u, tmp_path)
    with pytest.raises(Killed):
        hold.apply('match')
    assert u.mon[D1]['cur'] == (3840, 2160, 60)
    u.on_set = None
    said = []
    assert d.restore_stale(d.Win32Display(u), path=str(tmp_path / 'note.json'), say=said.append, pid=1,
                           alive=lambda pid: False) is True
    assert u.mon[D1]['cur'] == (3840, 2160, 29) and 'left at 3840x2160 at 60 Hz' in said[0]
    assert not (tmp_path / 'note.json').exists()


@pytest.mark.parametrize('ours', ['x', [[1920, 1080]], [[1920, 1080, 60, 32]] * 9])
def test_m7_a_damaged_list_of_modes_drops_the_note(tmp_path, ours):
    import json
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 60), UHD)})
    path = str(tmp_path / 'note.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(dict(monitor=D1, before=[3840, 2160, 29, 32], set=[1920, 1080, 60, 32], ours=ours, pid=0), f)
    said = []
    assert d.restore_stale(d.Win32Display(u), path=path, say=said.append) is False
    assert u.calls == [] and not (tmp_path / 'note.json').exists() and 'damaged' in said[0]


class ExitDuringTheSwitch(FakeDisplayConfig):
    """The exit restore (console close, deadman, `web360_stop`: another thread) runs at one step of the switch,
    before or after Windows changed the mode (review #224 m1)."""
    hold = None
    at = None           # (step: 'signal' or 'desktop', landed before the exit)

    def _exit(self, step, landed):
        if self.at == (step, landed):
            self.at = None
            self.hold.restore()

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        if ref is None:                                         # the restore's own call
            return super().ChangeDisplaySettingsExW(name, ref, hwnd, flags, lparam)
        self._exit('signal', False)
        rc = super().ChangeDisplaySettingsExW(name, ref, hwnd, flags, lparam)
        self._exit('signal', True)
        return rc

    def SetDisplayConfig(self, n_paths, paths, n_modes, modes, flags):
        self._exit('desktop', False)
        rc = super().SetDisplayConfig(n_paths, paths, n_modes, modes, flags)
        self._exit('desktop', True)
        return rc


@pytest.mark.parametrize('start, step, landed', [
    ((3840, 2160, 29), 'signal', True),         # the reviewer's case: closed right after the 3840x2160 at 60 Hz step
    ((3840, 2160, 29), 'signal', False),
    ((3840, 2160, 29), 'desktop', True),
    ((3840, 2160, 29), 'desktop', False),
    ((3840, 2160, 60), 'desktop', True),        # the kept signal: one step only
    ((3840, 2160, 60), 'desktop', False),
], ids=['4k29-signal-after', '4k29-signal-before', '4k29-desktop-after', '4k29-desktop-before', '4k60-after',
        '4k60-before'])
def test_m1_an_exit_restore_during_the_switch_ends_it_and_the_owners_mode_wins(tmp_path, start, step, landed):
    u = ExitDuringTheSwitch(**{D1: (start, UHD)})
    hold, said = hold_for(u, tmp_path)
    u.hold, u.at = hold, (step, landed)
    assert hold.apply('match') is False
    assert u.at is None                                     # the exit came
    assert u.mon[D1]['cur'] == u.mon[D1]['sig'] == start
    assert not hold.active and not (tmp_path / 'note.json').exists()
    # no step after the exit: 1 or 2 mode changes, then only the restore's own call to the registry mode
    steps = [c for c in u.calls if c[1] != 'registry']
    assert len(steps) + len(u.sdc_calls) == (2 if (start[2], step) == (29, 'desktop') else 1)
    assert 'the session ended while the monitor was switching; the monitor %s is back at' % D1 in said[-1]
    assert not any('changed by something else' in s or 'TV timing' in s for s in said), said
    assert hold.restore() is False and u.mon[D1]['cur'] == start
    assert d.restore_stale(d.Win32Display(u), path=str(tmp_path / 'note.json'), say=said.append) is False


class ExitThenKilled(ExitDuringTheSwitch):
    """Review #224 r2: the exit restore runs while a mode change is in flight and reads the owner's mode; the change
    lands after it, and the process ends right there (deadman ends it once the restore step returns)."""
    killed = False

    def _exit(self, step, landed):
        if landed and self.killed:
            raise Killed()
        if self.at == (step, landed):
            self.at = None
            self.hold.restore()
            self.killed = True


def _next_start(u, tmp_path):
    said = []
    back = d.restore_stale(d.Win32Display(u), path=str(tmp_path / 'note.json'), say=said.append, pid=1,
                           alive=lambda pid: False)
    return back, said


@pytest.mark.parametrize('start, step, left', [
    ((3840, 2160, 29), 'signal', (3840, 2160, 60)),   # the reviewer's case: the first step of a two-step try
    ((3840, 2160, 60), 'desktop', (1920, 1080, 60)),  # the kept signal: the desktop step
], ids=['4k29-signal', '4k60-desktop'])
def test_r2_a_change_that_lands_after_the_exit_restore_keeps_the_note(tmp_path, start, step, left):
    u = ExitThenKilled(**{D1: (start, UHD)})
    hold, _ = hold_for(u, tmp_path)
    u.hold, u.at = hold, (step, False)
    with pytest.raises(Killed):
        hold.apply('match')
    assert u.mon[D1]['cur'] == left                         # the change landed after the restore read the screen
    assert (tmp_path / 'note.json').exists()                # so the note stayed
    back, said = _next_start(u, tmp_path)
    assert back is True and u.mon[D1]['cur'] == u.mon[D1]['sig'] == start
    assert 'left at %s' % d.text(d.Mode(*left, 32)) in said[0] and not (tmp_path / 'note.json').exists()


def test_r2_the_same_for_the_heavy_film_refresh(tmp_path):
    u = ExitThenKilled(**{D1: ((1920, 1080, 60), UHD)})
    hold, _ = hold_for(u, tmp_path)
    u.hold, u.at = hold, ('signal', False)
    with pytest.raises(Killed):
        hold.lower_for_film(30, 0.3)
    assert u.mon[D1]['cur'] == (1920, 1080, 50) and (tmp_path / 'note.json').exists()
    back, _ = _next_start(u, tmp_path)
    assert back is True and u.mon[D1]['cur'] == (1920, 1080, 60)


class ExitAndLook(ExitDuringTheSwitch):
    """The exit restore at one step; whether the note is still there right after it returned."""
    note_after_restore = None

    def _exit(self, step, landed):
        if self.at == (step, landed):
            self.at = None
            self.hold.restore()
            self.note_after_restore = os.path.exists(self.hold.path)


@pytest.mark.parametrize('start, step, landed, kept', [
    ((3840, 2160, 29), 'signal', False, True),      # in flight: kept until the switch has put the mode back
    ((3840, 2160, 60), 'desktop', False, True),
    ((3840, 2160, 29), 'signal', True, True),       # landed, but Windows has not returned: still in flight
], ids=['4k29-in-flight', '4k60-in-flight', '4k29-landed-not-returned'])
def test_r2_the_process_lives_on_and_the_note_goes_once_the_owners_mode_is_back(tmp_path, start, step, landed, kept):
    u = ExitAndLook(**{D1: (start, UHD)})
    hold, said = hold_for(u, tmp_path)
    u.hold, u.at = hold, (step, landed)
    assert hold.apply('match') is False
    assert u.note_after_restore is kept
    assert not (tmp_path / 'note.json').exists() and u.mon[D1]['cur'] == u.mon[D1]['sig'] == start
    assert 'the session ended while the monitor was switching' in said[-1]


def test_r2_a_restore_with_nothing_in_flight_still_drops_the_note(tmp_path):
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 29), UHD)})
    hold, _ = hold_for(u, tmp_path)
    assert hold.apply('match') is True and (tmp_path / 'note.json').exists()
    assert hold.restore() is True and not (tmp_path / 'note.json').exists()


def test_m1_no_switch_after_the_exit_restore(tmp_path):
    u = FakeDisplayConfig(**{D1: ((3840, 2160, 29), UHD)})
    hold, said = hold_for(u, tmp_path)
    hold.restore()                                          # the program ends before the switch
    assert hold.apply('match') is False
    assert u.calls == [] and u.sdc_calls == [] and not (tmp_path / 'note.json').exists()
    assert said == ['display: the program is ending; the monitor mode stays.']


def test_a_backend_that_cannot_keep_the_signal_picks_as_before(tmp_path):
    u = FakeUser32(**{D1: ((3840, 2160, 59), UHD)})
    hold, said = hold_for(u, tmp_path)
    assert hold.apply('match') is True
    assert hold.target[:3] == (1920, 1080, 60)              # the best 1920x1080 refresh, through the old call
    assert not any('keeps its own signal' in s or 'TV timing' in s for s in said)


def test_the_structures_have_windows_sizes():
    import ctypes
    PATH_INFO, MODE_INFO, _ = d._display_config_classes()
    assert ctypes.sizeof(PATH_INFO) == 72 and ctypes.sizeof(MODE_INFO) == 64
