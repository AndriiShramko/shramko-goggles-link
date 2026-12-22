"""web360 stage L5: the streamed monitor runs 1920x1080 at 60 Hz or more for a 360 session; the owner's mode always
comes back.

Why: at 3840x2160 30 Hz the browser draws with p95 49 ms (32 at 60 Hz) and a 4K picture costs a 33 MB copy per
frame; a 1920x1080 desktop is the stream's own size (no resize, the smallest copy).

Choice (lead chat 20, decisions 1-2): switch only when the refresh is below 60 Hz or the size is larger than
2560x1440. Target: 1920x1080 at the highest refresh of 60 Hz or more; else the smallest size of at least 1920x1080
with 60 Hz or more; else no switch, one line.

How (after 1.6.5): a monitor at 60 Hz or more keeps its own signal and refresh, also when it lists the new size at another
refresh: only the desktop goes to 1920x1080 (SetDisplayConfig with a new source mode, the target mode left as it is,
the card scales: what Windows' own display settings do). ChangeDisplaySettingsExW changed the signal instead, to a
1920x1080 TV timing (CTA-861, 60.000 Hz), and NVIDIA's driver sends a TV timing as limited-range RGB by default: the
monitor showed black as grey and washed-out colours for the whole session (owner of Goggles 3, 08.12, a 4K monitor on
DisplayPort; set by hand, the same monitor was washed out at 3840x2160 30.000 Hz too, and not at 29.98 Hz, its own
timing). The capture is the desktop either way, so the goggles' picture is the same. A higher refresh than the
monitor's own gave the goggles nothing here: ddagrab holds the desktop's rate exactly only up to 60 Hz (Windows'
15.6 ms timer) and the stream fell back to 50 fps on a 165 Hz laptop (1.6.5 notes). So a 144 Hz monitor that lists
1920x1080 at 60 Hz only stays at 144 Hz now (1.6.5 gave it a 60 Hz TV timing), and the stream asks 100 there as on
any screen of 100 Hz or more (`capture_rate`, lane u164-hz).
A monitor below 60 Hz needs a new signal: `signal_candidates` tries its own size at 60 Hz or more first (then only the
desktop changes), then 1.6.5's pick; after each the signal is read, and a TV timing (`tv_timing`) moves on to the
next. When both are TV timings 1.6.5's pick stays and one line says how to set the full range in the driver of a
computer monitor (a TV is left as it is). A monitor that already runs a TV timing before the switch (a TV, a 4K
monitor at 30 Hz over HDMI) gets 1.6.5's pick alone and no line: its colours cannot get worse than in the owner's own
mode (review #224 s2). An exit restore during the switch ends it: no later step runs and the owner's mode wins
(review #224 m1). Neither way is saved: a restart of Windows comes back in the registry mode.

Restore paths: `DisplayHold.restore()` (exactly once, whoever calls first): the sender's `web360_stop` (normal end,
exception, Ctrl+C via the `finally` of `run`/`main`, the launcher's `finally`), `atexit`, and a console handler for
the console close, log-off and shutdown events (no `atexit` runs there). A hard kill or a power loss: the mode is
set with CDS_FULLSCREEN (not written to the registry: the documentation calls such a mode temporary, so a restart of
Windows comes back in the registry mode); whether Windows also drops it when the process is killed is NOT promised
by the documentation and must be proven by the lead's live `taskkill /F`. As the belt for that, a state file is
written BEFORE the switch; `restore_stale()` at the next start puts the mode back if the monitor still shows the
mode WE set and our old process is gone; a mode somebody else set meanwhile is left alone and the file dropped.

Everything Windows-specific goes through a `user32` object, so tests use a fake one. The real one refuses to change
a mode inside pytest (`PYTEST_CURRENT_TEST`): no test ever switches the owner's monitor.
"""
import functools
import json
import os
import stat
import sys
import threading
import time
from collections import namedtuple

ENUM_CURRENT = -1
DM_BITSPERPEL, DM_PELSWIDTH, DM_PELSHEIGHT, DM_DISPLAYFREQUENCY = 0x40000, 0x80000, 0x100000, 0x400000
DM_INTERLACED = 2
CDS_FULLSCREEN = 0x4          # temporary: not written to the registry
DISP_CHANGE_SUCCESSFUL = 0
CTRL_CLOSE_EVENT, CTRL_LOGOFF_EVENT, CTRL_SHUTDOWN_EVENT = 2, 5, 6

TARGET = (1920, 1080)         # the stream's size
MIN_HZ = 60
# Lane u164-smooth S4 (laptop run 2, 06.12): a monitor larger than 1920x1080 or not 16:9 (`match_wanted`, the same
# test as `--match-display=auto`) is switched too, at its best refresh >= 60 Hz (laptop 2560x1440@165 ->
# 1920x1080@165): ~45 % less cross-adapter copy and no scaling per captured picture. Before: kept up to 2560x1440.
STATE_NAME = 'web360-display.json'
# Console close without a deadman in the process (the sender alone): nothing else is sent, so the restore runs
# inside this handler, bounded (Windows ends a console program about 5 s after a close event). With deadman (the
# launcher, the Mac and deploy entry points) the restore is deadman's before-exit step instead: after the goggles'
# stop request, inside deadman's EXIT_DEADLINE_S (review B r2 N2).
CONSOLE_RESTORE_BUDGET_S = 4.0
_CLOSED = object()            # `DisplayHold._switch`: the exit restore ran during the switch (review #224 m1)


def _deadman():
    """The process's deadman.Deadman when the launcher made one (it installs the console handler), else None."""
    current = getattr(sys.modules.get('deadman'), 'current', None)
    try:
        return current() if current else None
    except Exception:  # noqa: BLE001
        return None

Mode = namedtuple('Mode', 'width height hz bpp')


def text(m):
    return '%dx%d at %d Hz' % (m.width, m.height, m.hz)


def state_path():
    base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    return os.path.join(base, 'ShramkoGogglesLink', STATE_NAME)


def hz60(hz):
    """Lead 20 decision 4c: Windows reports 59.94 Hz as 59 (some panels 61): 59..61 count as 60."""
    return 60 if 59 <= hz <= 61 else hz


def needs_switch(cur):
    return cur is not None and (hz60(cur.hz) < MIN_HZ or match_wanted(cur))


def choose(cur, modes):
    """The mode to switch to, or None (no switch needed, or none offered). Decisions 1-2 of lead chat 20.
    `modes` are the ones the monitor itself reports (EnumDisplaySettingsW without EDS_RAWMODE: Windows filters
    the driver's raw list by the monitor's own list), never raw driver modes (decision 4c)."""
    if not needs_switch(cur):
        return None
    ok = [m for m in modes if hz60(m.hz) >= MIN_HZ and m.width >= TARGET[0] and m.height >= TARGET[1]
          and (not cur.bpp or not m.bpp or m.bpp == cur.bpp)]
    if hz60(cur.hz) >= MIN_HZ:
        # u164-smooth S4: switched for its size or shape only: a smaller picture, never just another refresh
        # (a mode list without the current mode) and never a larger desktop on a small panel
        # and (M2) never a lower refresh than min(current, 100): the stream rate follows the refresh
        floor = min(hz60(cur.hz), 100)
        ok = [m for m in ok if m.width * m.height < cur.width * cur.height and hz60(m.hz) >= floor]
    exact = [m for m in ok if (m.width, m.height) == TARGET]
    if exact:
        pick = max(exact, key=lambda m: m.hz)
    elif ok:
        pick = min(ok, key=lambda m: (m.width * m.height, -m.hz))
    else:
        return None
    return None if pick[:3] == cur[:3] else pick


def _devmode_class():
    import ctypes
    from ctypes import wintypes as w

    class DEVMODEW(ctypes.Structure):
        _fields_ = ([('dmDeviceName', w.WCHAR * 32)] + [(n, w.WORD) for n in
                    ('dmSpecVersion', 'dmDriverVersion', 'dmSize', 'dmDriverExtra')] +
                    [('dmFields', w.DWORD), ('dmPositionX', w.LONG), ('dmPositionY', w.LONG),
                     ('dmDisplayOrientation', w.DWORD), ('dmDisplayFixedOutput', w.DWORD)] +
                    [(n, ctypes.c_short) for n in ('dmColor', 'dmDuplex', 'dmYResolution', 'dmTTOption',
                                                   'dmCollate')] +
                    [('dmFormName', w.WCHAR * 32), ('dmLogPixels', w.WORD)] +
                    [(n, w.DWORD) for n in ('dmBitsPerPel', 'dmPelsWidth', 'dmPelsHeight', 'dmDisplayFlags',
                                            'dmDisplayFrequency', 'dmICMMethod', 'dmICMIntent', 'dmMediaType',
                                            'dmDitherType', 'dmReserved1', 'dmReserved2', 'dmPanningWidth',
                                            'dmPanningHeight')])
    return DEVMODEW


QDC_ONLY_ACTIVE_PATHS = 2
SDC_APPLY, SDC_USE_SUPPLIED_DISPLAY_CONFIG, SDC_ALLOW_CHANGES = 0x80, 0x20, 0x400
DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME = 1
DISPLAYCONFIG_SCALING_ASPECTRATIOCENTEREDMAX = 4


@functools.lru_cache(maxsize=None)
def _display_config_classes():
    """(PATH_INFO, MODE_INFO, SOURCE_NAME) of the DisplayConfig API (wingdi.h), for SetDisplayConfig. Made once:
    ctypes refuses a field of a class made by another call (its own LUID). Windows' LONG, DWORD and BOOL are 32 bits
    everywhere; ctypes' wintypes make them 64 on Linux (where only the tests build these), so fixed widths here."""
    import ctypes
    from ctypes import wintypes as w
    I32, U32 = ctypes.c_int32, ctypes.c_uint32

    class LUID(ctypes.Structure):
        _fields_ = [('LowPart', U32), ('HighPart', I32)]

    class RATIONAL(ctypes.Structure):
        _fields_ = [('Numerator', w.UINT), ('Denominator', w.UINT)]

    class PATH_SOURCE(ctypes.Structure):
        _fields_ = [('adapterId', LUID), ('id', w.UINT), ('modeInfoIdx', w.UINT), ('statusFlags', w.UINT)]

    class PATH_TARGET(ctypes.Structure):
        _fields_ = [('adapterId', LUID), ('id', w.UINT), ('modeInfoIdx', w.UINT), ('outputTechnology', w.UINT),
                    ('rotation', w.UINT), ('scaling', w.UINT), ('refreshRate', RATIONAL),
                    ('scanLineOrdering', w.UINT), ('targetAvailable', I32), ('statusFlags', w.UINT)]

    class PATH_INFO(ctypes.Structure):
        _fields_ = [('sourceInfo', PATH_SOURCE), ('targetInfo', PATH_TARGET), ('flags', w.UINT)]

    class SOURCE_MODE(ctypes.Structure):
        _fields_ = [('width', w.UINT), ('height', w.UINT), ('pixelFormat', w.UINT), ('x', I32), ('y', I32)]

    class REGION(ctypes.Structure):
        _fields_ = [('cx', w.UINT), ('cy', w.UINT)]

    class TARGET_MODE(ctypes.Structure):        # DISPLAYCONFIG_VIDEO_SIGNAL_INFO: the signal to the monitor
        _fields_ = [('pixelRate', ctypes.c_uint64), ('hSyncFreq', RATIONAL), ('vSyncFreq', RATIONAL),
                    ('activeSize', REGION), ('totalSize', REGION), ('videoStandard', w.UINT),
                    ('scanLineOrdering', w.UINT)]

    class MODE_UNION(ctypes.Union):
        _fields_ = [('source', SOURCE_MODE), ('target', TARGET_MODE), ('raw', ctypes.c_byte * 48)]

    class MODE_INFO(ctypes.Structure):
        _fields_ = [('infoType', w.UINT), ('id', w.UINT), ('adapterId', LUID), ('mode', MODE_UNION)]

    class HEADER(ctypes.Structure):
        _fields_ = [('type', w.UINT), ('size', w.UINT), ('adapterId', LUID), ('id', w.UINT)]

    class SOURCE_NAME(ctypes.Structure):
        _fields_ = [('header', HEADER), ('viewGdiDeviceName', w.WCHAR * 32)]

    return PATH_INFO, MODE_INFO, SOURCE_NAME


Signal = namedtuple('Signal', 'width height total_w total_h pixel_hz hz')   # the target mode, `Win32Display.signal`

# CTA-861 (TV) formats: active size -> total sizes (with blanking), and their refresh rates (the 1000/1001 ones too).
# A monitor's own timings (CVT, its EDID's detailed ones) have other totals: 3840x2160 at 59.997 Hz is 4000x2222 at
# 533.25 MHz on the owner's monitor; the TV 1920x1080 at 60 Hz is 2200x1125 at 148.5 MHz (DMT's 1080p60 is the same
# timing, and NVIDIA's driver sent it limited-range too). Only the size the switch gives (1920x1080) and common own
# sizes are listed; any other size (ultra-wide, 5K, 8K TV formats) counts as the monitor's own timing.
TV_TOTALS = {
    (1280, 720): ((1650, 750), (1980, 750), (3300, 750), (3960, 750)),
    (1920, 1080): ((2200, 1125), (2640, 1125), (2750, 1125)),
    (3840, 2160): ((4400, 2250), (5280, 2250), (5500, 2250)),
    (4096, 2160): ((4400, 2250), (5280, 2250), (5500, 2250)),
}
TV_RATES = (24, 25, 30, 48, 50, 60, 100, 120)
TV_LINE = ("%s: the monitor gets a TV timing (%dx%d at %.3f Hz); many graphics drivers send it with a limited colour "
           "range, so the monitor may show black as grey until your mode comes back (the goggles' picture is not "
           "affected). On a computer monitor, set the full range once in the driver for full colours: NVIDIA Control "
           "Panel, Change resolution, Output dynamic range: Full; AMD Software, Display, Pixel Format: RGB 4:4:4 Full "
           "RGB; Intel Graphics Command Center, Display, Quantization Range: Full. On a TV, leave it as it is: a TV "
           "expects the limited range.")


def tv_timing(sig):
    """True when `sig` (a Signal) is a CTA-861 TV format: its active size, total size and refresh all are one."""
    if sig is None or not sig.hz or (sig.total_w, sig.total_h) not in TV_TOTALS.get((sig.width, sig.height), ()):
        return False
    return any(abs(sig.hz - r * k) <= r * k * 0.002 for r in TV_RATES for k in (1.0, 1000 / 1001))


def _signal(read, name):
    """`read(name)` (the backend's `signal`), or None when there is none or it fails: the signal is only a check."""
    if read is None:
        return None
    try:
        return read(name)
    except Exception:  # noqa: BLE001
        return None


def signal_candidates(cur, pick, modes):
    """(signal mode, final mode) pairs to try, best first, when the monitor needs a new signal (below 60 Hz): its
    own size at the pick's refresh, then only the desktop to the pick's size (a monitor's own size is usually its own
    timing: 3840x2160 at 59.997 Hz, not TV); then the pick itself (1.6.5's switch), which stays when both are TV
    timings. So at most three mode changes (each blanks the monitor for a moment). Review #224 s2: no try of the
    pick's size at another rate ("59" next to "60"): on the owner's monitor 1920x1080 at 59.94 Hz was a TV timing too,
    and a monitor whose "59" is its own timing has not been seen. Review #224 m5: one mode of the monitor's own size
    is tried; when Windows lists that size at "60" as a TV timing (3840x2160 at 60 Hz over HDMI is VIC 97) and the
    monitor's own timing at "59", the "59" one is not tried and the pick follows."""
    def fits(m):
        return not cur.bpp or not m.bpp or m.bpp == cur.bpp
    want = hz60(pick.hz)
    own = sorted((m for m in modes if (m.width, m.height) == (cur.width, cur.height) != (pick.width, pick.height)
                  and hz60(m.hz) == want and fits(m)), key=lambda m: m.hz != pick.hz)
    return ([(own[0], Mode(pick.width, pick.height, own[0].hz, pick.bpp))] if own else []) + [(pick, pick)]


def match_wanted(cur):
    """1.6.4 default (`--match-display=auto`, lane u164-res): the Quality screen's condition for the 1920x1080
    switch (gui/home.screen_fit): the monitor is larger than 1920x1080 or not 16:9. None (unread) = no."""
    if cur is None:
        return False
    w, h = TARGET
    return cur.width > w or cur.height > h or cur.width * h != cur.height * w


def choose_match(cur, modes):
    """`--match-display` (train 1.6.2): (pick, why). pick = the 1920x1080 mode of the highest refresh >= 60 Hz the
    monitor offers, or None; why = 'same' (already 1920x1080, nothing to do), 'none' (no such mode), '' (switch)."""
    if cur is None:
        return None, 'none'
    if (cur.width, cur.height) == TARGET:
        return None, 'same'
    ok = [m for m in modes if (m.width, m.height) == TARGET and hz60(m.hz) >= MIN_HZ
          and (not cur.bpp or not m.bpp or m.bpp == cur.bpp)]
    if not ok:
        return None, 'none'
    return max(ok, key=lambda m: m.hz), ''


def aim(cur, pick, keeps):
    """(kept, mode) `DisplayHold.apply` sets first for `pick`: on a backend that keeps the signal (`keeps_signal`), a
    monitor at MIN_HZ or more keeps its own refresh and only the desktop goes to `pick`'s size (kept = True); else
    `pick` itself."""
    kept = keeps and hz60(cur.hz) >= MIN_HZ and (pick.width, pick.height) != (cur.width, cur.height)
    return kept, (Mode(pick.width, pick.height, cur.hz, cur.bpp) if kept else pick)


def match_target(cur, modes, keeps=True):
    """Lane 182-b006 (A/B fixes 20.12): the mode `apply('match')` aims at first (`choose_match`, then `aim`), None =
    the mode stays. The Quality rows count the stream's rate from it before any start, so they cannot drift from
    the switch."""
    pick, _why = choose_match(cur, modes)
    return None if pick is None else aim(cur, pick, keeps)[1]


# Lane u166-8k (owner 08.12: "8K plays fine on the laptop but reaches the goggles in jerks; 5K is fine"; never lower
# the picture quality). Laptop L36-7, a 7680x3840 HEVC 60 fps film: at the 165 Hz screen the decoder dropped 36 % of
# the film's frames (NVDEC 90-99 %, the GPU at its 780 MHz thermal floor), at 60 Hz 6 %; 30 fps films drop ~1 %.
# The heavy-film mode lowers only the REFRESH of the 360 screen to the lowest mode that still shows every film frame
# (same size and colour depth, the monitor's own list), once per program, through the same hold, note and belts as
# the 1920x1080 switch; the owner's mode comes back at the end.
# Why this is the exception to M2 of `choose` ("never a lower refresh than min(current, 100): the stream rate
# follows the refresh"): M2 keeps the goggles' rate for head turns on an ordinary page. Here the film itself has at
# most that many new pictures a second, and above it the extra screen and stream pictures cost the decoder a third
# of the film's frames: a refresh >= the film's rate shows every film frame, the stream follows it (capture at the
# desktop's proven rate), and the picture size never changes.
FILM_LINE = ('web360: the %d fps film loses %d %% of its frames on this PC, so the monitor %s goes from %s to %s for '
             'the rest of the 360 session (the same picture size; every film frame is still shown, and the graphics '
             'card has more time for the film). Your mode comes back when the session ends. To keep the refresh: '
             '--web360-display size.')


def film_hz(fps):
    """The refresh that shows every frame of a film of `fps` frames per second (59.94 -> 60, 50.2 -> 50); 0 = unknown."""
    try:
        return hz60(int(round(float(fps)))) if fps and float(fps) > 0 else 0
    except (TypeError, ValueError, OverflowError):
        return 0


def choose_film(cur, modes, fps):
    """u166-8k: the mode of the lowest refresh that still shows every frame of a `fps` film: the same width, height
    and colour depth as `cur`, a refresh at least the film's and lower than the current one (59..61 count as 60, of
    equal ones the higher). None = no such mode (or the current mode or the film's rate is unknown)."""
    need = film_hz(fps)
    if cur is None or not need or not cur.hz:
        return None
    ok = [m for m in modes if (m.width, m.height) == (cur.width, cur.height) and m.hz
          and (not cur.bpp or not m.bpp or m.bpp == cur.bpp) and need <= hz60(m.hz) < hz60(cur.hz)]
    return min(ok, key=lambda m: (hz60(m.hz), -m.hz)) if ok else None


class Win32Display:
    """Read and set the mode of one GDI monitor (`\\\\.\\DISPLAY1`). `user32` None = the real one (Windows)."""

    def __init__(self, user32=None):
        import ctypes
        self.real = user32 is None
        self.user32 = ctypes.windll.user32 if user32 is None else user32
        self.DEVMODEW = _devmode_class()
        # SetDisplayConfig (Windows 7 and later): a new desktop size with the monitor's own signal kept
        self.keeps_signal = all(hasattr(self.user32, f) for f in (
            'GetDisplayConfigBufferSizes', 'QueryDisplayConfig', 'DisplayConfigGetDeviceInfo', 'SetDisplayConfig'))

    def _dm(self):
        import ctypes
        dm = self.DEVMODEW()
        dm.dmSize = ctypes.sizeof(self.DEVMODEW)
        return dm

    def _read(self, name, i):
        import ctypes
        dm = self._dm()
        if not self.user32.EnumDisplaySettingsW(str(name), i, ctypes.byref(dm)):
            return None
        if dm.dmDisplayFlags & DM_INTERLACED:
            return False
        hz = int(dm.dmDisplayFrequency)
        return Mode(int(dm.dmPelsWidth), int(dm.dmPelsHeight), hz if hz > 1 else 0, int(dm.dmBitsPerPel))

    def current(self, name):
        m = self._read(name, ENUM_CURRENT)
        return m or None

    def modes(self, name):
        out, i = [], 0
        while i < 4096:
            m = self._read(name, i)
            if m is None:
                break
            if m and m not in out:
                out.append(m)
            i += 1
        return out

    def _guard(self):
        if self.real and os.environ.get('PYTEST_CURRENT_TEST'):
            raise RuntimeError('tests never change the real display mode')

    def _active(self):
        """(paths, modes, path count, mode count) of the active display paths, or Windows' error code."""
        import ctypes
        from ctypes import wintypes as w
        PATH_INFO, MODE_INFO, _ = _display_config_classes()
        n_paths, n_modes = w.UINT(0), w.UINT(0)
        rc = self.user32.GetDisplayConfigBufferSizes(QDC_ONLY_ACTIVE_PATHS, ctypes.byref(n_paths),
                                                     ctypes.byref(n_modes))
        if rc:
            return rc
        paths, modes = (PATH_INFO * n_paths.value)(), (MODE_INFO * n_modes.value)()
        rc = self.user32.QueryDisplayConfig(QDC_ONLY_ACTIVE_PATHS, ctypes.byref(n_paths), paths, ctypes.byref(n_modes),
                                            modes, None)
        if rc:
            return rc
        return paths, modes, n_paths.value, n_modes.value

    def _path(self, name, paths, n_paths):
        """The active path whose source is the GDI monitor `name`, or None."""
        import ctypes
        SOURCE_NAME = _display_config_classes()[2]
        for p in paths[:n_paths]:
            src = SOURCE_NAME()
            src.header.type, src.header.size = DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME, ctypes.sizeof(SOURCE_NAME)
            src.header.adapterId, src.header.id = p.sourceInfo.adapterId, p.sourceInfo.id
            if not self.user32.DisplayConfigGetDeviceInfo(ctypes.byref(src)) and src.viewGdiDeviceName == str(name):
                return p
        return None

    def signal(self, name):
        """The signal monitor `name` gets now (its target mode) as a Signal, or None when it cannot be read."""
        active = self._active()
        if not isinstance(active, tuple):
            return None
        paths, modes, n_paths, n_modes = active
        p = self._path(name, paths, n_paths)
        if p is None or p.targetInfo.modeInfoIdx >= n_modes:
            return None
        t = modes[p.targetInfo.modeInfoIdx].mode.target
        v = t.vSyncFreq
        return Signal(int(t.activeSize.cx), int(t.activeSize.cy), int(t.totalSize.cx), int(t.totalSize.cy),
                      int(t.pixelRate), v.Numerator / v.Denominator if v.Denominator else 0.0)

    def desktop_only(self, name, width, height):
        """The desktop of monitor `name` to width x height, its signal (the target mode) left as it is: the card
        scales, keeping the shape (a driver that refuses that scaling gets the path's own once more). Not saved
        (SDC_SAVE_TO_DATABASE is not given). DISP_CHANGE_SUCCESSFUL, or an error code."""
        self._guard()
        active = self._active()
        if not isinstance(active, tuple):
            return active
        paths, modes, n_paths, n_modes = active
        p = self._path(name, paths, n_paths)
        if p is None:
            return 'monitor not found'
        if p.sourceInfo.modeInfoIdx >= n_modes:
            return 'no source mode'
        m = modes[p.sourceInfo.modeInfoIdx].mode.source
        m.width, m.height = int(width), int(height)
        own = p.targetInfo.scaling
        for scaling in (DISPLAYCONFIG_SCALING_ASPECTRATIOCENTEREDMAX, own):
            p.targetInfo.scaling = scaling
            rc = int(self.user32.SetDisplayConfig(n_paths, paths, n_modes, modes,
                                                  SDC_APPLY | SDC_USE_SUPPLIED_DISPLAY_CONFIG | SDC_ALLOW_CHANGES))
            if rc == DISP_CHANGE_SUCCESSFUL or scaling == own:
                return rc
        return rc

    def set(self, name, mode):
        """`mode` with the current refresh and colour depth: only the desktop changes (`desktop_only`), the
        monitor keeps its signal; else, or when that fails, ChangeDisplaySettingsExW sets the mode itself."""
        self._guard()
        cur = self.current(name) if self.keeps_signal else None
        if (cur is not None and mode.hz == cur.hz and (not mode.bpp or mode.bpp == cur.bpp)
                and self.desktop_only(name, mode.width, mode.height) == DISP_CHANGE_SUCCESSFUL):
            return DISP_CHANGE_SUCCESSFUL
        return self.set_signal(name, mode)

    def set_signal(self, name, mode):
        """ChangeDisplaySettingsExW (CDS_FULLSCREEN: not saved): the mode itself, a new signal included, also when
        the desktop already has the size (measured 08.12: after `desktop_only` to 1920x1080 on a 4K signal, this
        call to 1920x1080 at 60 Hz still gave the monitor the 1920x1080 signal)."""
        import ctypes
        self._guard()
        dm = self._dm()
        dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = mode.width, mode.height, mode.hz
        dm.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT | DM_DISPLAYFREQUENCY
        if mode.bpp:
            dm.dmBitsPerPel = mode.bpp
            dm.dmFields |= DM_BITSPERPEL
        return int(self.user32.ChangeDisplaySettingsExW(str(name), ctypes.byref(dm), None, CDS_FULLSCREEN, None))

    def reset(self, name):
        """Back to the registry mode of this monitor (what Windows itself would come back to)."""
        self._guard()
        return int(self.user32.ChangeDisplaySettingsExW(str(name), None, None, 0, None))


def pid_alive(pid, kernel32=None):
    """True when process `pid` still runs (Windows: OpenProcess + GetExitCodeProcess; else os.kill 0)."""
    if not pid:
        return False
    if sys.platform != 'win32' and kernel32 is None:
        try:
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False
    import ctypes
    k = kernel32 or ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = ctypes.c_ulong(0)
        return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
    finally:
        k.CloseHandle(h)


def process_started(pid, kernel32=None):
    """Start time of process `pid` as an int (Windows: creation FILETIME; Linux: /proc start ticks), None when it
    cannot be read. With the pid it names one process: a pid Windows gave to a new process has another start."""
    try:
        if sys.platform != 'win32' and kernel32 is None:
            with open('/proc/%d/stat' % int(pid), encoding='utf-8') as f:
                return int(f.read().rsplit(')', 1)[1].split()[19])
        import ctypes
        k = kernel32 or ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            t = [ctypes.c_ulonglong(0) for _ in range(4)]
            if not k.GetProcessTimes(h, *[ctypes.byref(x) for x in t]):
                return None
            return int(t[0].value) or None
        finally:
            k.CloseHandle(h)
    except Exception:  # noqa: BLE001 - unknown start: the caller takes the safe side
        return None


def switcher_alive(st, alive=None, started=None):
    """True while the process that wrote the note (and so switched the mode) still runs: pid alive AND, when the
    note carries its start time, the same start time (else the pid was reused by another process). A start time
    that cannot be read now counts as alive (no restore: the safe side)."""
    pid = int(st.get('pid') or 0)
    if not pid or not (alive or pid_alive)(pid):
        return False
    want = st.get('started')
    if want is None:
        return True
    now = (started or process_started)(pid)
    return now is None or int(now) == int(want)


def _write_state(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    os.replace(tmp, path)


def _drop_state(path):
    """True when the note is gone. Review fix21b m1: a read-only note is made writable once and removed, so a
    damaged note is reported once and not at every start; one that still cannot go is not reported again."""
    for attempt in range(2):
        try:
            os.remove(path)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            if attempt:
                return False
            try:
                os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
            except OSError:
                return False
    return False


def _put_back(backend, name, before):
    """Registry mode first; if that is not the mode before the session, the mode before itself."""
    backend.reset(name)
    now = backend.current(name)
    if before is not None and (now is None or now[:3] != before[:3]):
        getattr(backend, 'set_signal', backend.set)(name, before)     # the owner's mode itself, never a scaled one
        now = backend.current(name)
    return now


DAMAGED_LINE = ('The note of an earlier 360 session about the monitor mode was damaged (%s); it is dropped and the '
                'monitor mode is left as it is.')


def _int_in(v, lo, hi):
    return type(v) is int and lo <= v <= hi        # bool is not a number here


def _note_mode(v):
    """A mode from the state note: four ints in range, else ValueError."""
    if not isinstance(v, list) or len(v) != 4 or not (_int_in(v[0], 1, 65535) and _int_in(v[1], 1, 65535)
                                                      and _int_in(v[2], 0, 1000) and _int_in(v[3], 0, 64)):
        raise ValueError('mode')
    return Mode(*v)


def restore_stale(backend, path=None, say=print, alive=None, pid=None, started=None):
    """At any start: a state file left by a killed session. True when the mode was put back. The note names its
    writer by pid and process start time: while that process runs (a second copy, `--scan-report`, `--version`
    started during a 360 session) nothing is restored and nothing is said."""
    path = path or state_path()
    if not os.path.exists(path):
        return False
    try:
        with open(path, encoding='utf-8') as f:
            st = json.load(f)
        name, ours, before = st['monitor'], _note_mode(st['set']), _note_mode(st['before'])
        # review u166-8k m2: a heavy-film note on top of the size switch also names the mode before the refresh change
        prev = _note_mode(st['prev_set']) if st.get('prev_set') is not None else None
        # review #224 m7: every mode the switch gave the monitor (the first step of a two-step try included), also
        # one that is no longer the last when the process is killed
        given = st.get('ours')
        if given is not None and (not isinstance(given, list) or len(given) > 8):
            raise ValueError('ours')
        given = [_note_mode(m) for m in given or ()]
        old_pid = st.get('pid') or 0
        # fix 21 item 4 (review int n1): every value is checked here, before any use
        if not isinstance(name, str) or not name:
            raise ValueError('monitor')
        if not _int_in(old_pid, 0, 0xFFFFFFFF):
            raise ValueError('pid')
        if st.get('started') is not None and not _int_in(st['started'], 0, 2 ** 64 - 1):
            raise ValueError('started')
    except Exception as e:  # noqa: BLE001 - a broken file is dropped, nothing is changed
        if _drop_state(path):
            say(DAMAGED_LINE % (e.__class__.__name__,))
        return False
    if old_pid and old_pid != (pid or os.getpid()) and switcher_alive(st, alive, started):
        return False            # that session still runs and restores by itself
    try:
        cur = backend.current(name)
        if cur is None or tuple(cur[:3]) not in {tuple(m[:3]) for m in [ours, prev] + given if m is not None}:
            return False        # somebody else set a mode meanwhile: left alone
        # the mode it was left at (`set`; `prev_set` when killed before the film refresh landed; one of `ours`
        # between the steps of a size switch)
        ours = cur
        if tuple(before[:3]) not in {tuple(m[:3]) for m in backend.modes(name)}:
            if _drop_state(path):           # m1: said once, also for a read-only note
                say(DAMAGED_LINE % ('a mode the monitor does not offer',))
            return False        # never a mode the monitor does not list; the note goes (finally)
        now = _put_back(backend, name, before)
        say('The monitor %s was left at %s by an earlier session that did not end normally; it is back at %s '
            'now.' % (name, text(ours), text(now) if now else text(before)))
        return True
    except Exception as e:  # noqa: BLE001 - the start must go on
        say('The monitor %s may still be at %s from an earlier session (%s).' % (name, text(ours), e))
        return False
    finally:
        _drop_state(path)


class DisplayHold:
    """One switch per program and exactly one restore, from whichever exit path comes first."""

    def __init__(self, name, backend, say=print, path=None, kernel32=None, clock=time.time):
        self.name, self.backend, self.say = name, backend, say
        self.path = path or state_path()
        self.kernel32 = kernel32
        self.clock = clock
        self.before = self.target = None
        self._note = None            # the state note of this switch (`_aim` keeps its `set` up to date)
        self._ours = []              # every mode this switch gave the monitor (`_aim`): a restore puts each back
        self.active = False
        self.restores = 0
        self._lock = threading.Lock()
        self._handler = None
        self._dm = None              # the deadman that holds self._exit_step (review B r3 N5)
        self._done = threading.Event()   # set when the one restore has finished (review B r3 N4)
        self.console_thread = None
        self.console_budget_s = CONSOLE_RESTORE_BUDGET_S
        self.film_done = False       # u166-8k: the heavy-film refresh was tried (once per program)
        self.closed = False          # review u166-8k m3: an exit restore was called (no film switch after it)
        self._busy = False           # review #224 r2: a mode change is in flight (asked of Windows, not returned)

    def apply(self, policy='auto'):
        """Switch when the choice says so; True = switched and verified. Never raises.
        policy 'match' (`--match-display`): any monitor not at 1920x1080 goes to its best 1920x1080 mode."""
        if policy not in ('auto', 'match'):
            return False
        match = policy == 'match'
        tag = 'display' if match else 'web360'
        try:
            cur = self.backend.current(self.name)
            modes = self.backend.modes(self.name)
            pick, why = choose_match(cur, modes) if match else (choose(cur, modes), '')
        except Exception as e:  # noqa: BLE001 - the picture goes on in the current mode
            self.say('%s: the monitor mode could not be read (%s); the mode stays.' % (tag, e))
            return False
        if pick is None:
            if match and why == 'same':
                self.say('display: the monitor %s already runs %s; the mode stays.' % (self.name, text(cur)))
            elif match:
                self.say('display: the monitor %s offers no 1920x1080 mode at %d Hz or more; the mode stays at %s.'
                         % (self.name, MIN_HZ, text(cur) if cur else 'an unknown mode'))
            elif needs_switch(cur) and hz60(cur.hz) < MIN_HZ:
                self.say('web360: the monitor %s runs %s and offers no 1920x1080 or larger mode at %d Hz or more; '
                         'the mode stays.' % (self.name, text(cur), MIN_HZ))
            elif needs_switch(cur) and (cur.width > TARGET[0] or cur.height > TARGET[1]):
                self.say('web360: the monitor %s runs %s and offers no 1920x1080 mode at %d Hz or more; the mode '
                         'stays.' % (self.name, text(cur), MIN_HZ))
            return False
        keeps = getattr(self.backend, 'keeps_signal', False) is True
        kept, kept_pick = aim(cur, pick, keeps)
        read = getattr(self.backend, 'signal', None) if keeps else None
        sig0 = _signal(read, self.name)
        if kept:            # 60 Hz or more: only the desktop changes, the monitor keeps its signal and refresh (top)
            # (None: the signal stays) the chosen mode, a new signal, is the fallback when the driver refuses the
            # new desktop on the kept signal
            tries = [(None, kept_pick), (pick, pick)]
            pick = kept_pick
        elif read is not None and not tv_timing(sig0):
            tries = signal_candidates(cur, pick, modes)
        else:               # review #224 s2: on a TV timing already, 1.6.5's pick alone (one mode change)
            tries = [(pick, pick)]
        via = tries[0][0] if tries[0][0] is not None and tries[0][0][:2] != tries[0][1][:2] else None
        # review #224 m1, as `lower_for_film` (review u166-8k m3): the check of the exit restore, the note and the
        # arming are one step under the lock, so a restore either comes first (no switch) or finds the hold armed
        err = None
        with self._lock:
            closed = self.closed
            if not closed:
                note = dict(monitor=self.name, before=list(cur), set=list(tries[0][1]), time=self.clock(),
                            pid=os.getpid(), started=process_started(os.getpid()),
                            ours=[list(m) for m in (tries[0][1], via) if m is not None])
                try:
                    _write_state(self.path, note)
                except OSError as e:
                    err = e
                else:
                    self.before, self.target = cur, tries[0][1]
                    self._note, self._ours, self.active = note, [], True
        if closed:
            self.say('%s: the program is ending; the monitor mode stays.' % tag)
            return False
        if err is not None:
            self.say('%s: no switch: the note that brings your mode back could not be written (%s).' % (tag, err))
            return False
        if match:
            self.say('display: the monitor %s goes from %s to %s while streaming (the PC then does not shrink the '
                     'picture); your mode comes back when the stream ends; to get it back at once, close the '
                     'program. To keep your mode: turn off "Switch to 1920x1080 while streaming" on the Quality '
                     'screen, or start with --no-match-display.' % (self.name, text(cur), text(pick)))
        else:
            self.say('web360: the monitor %s goes from %s to %s for the 360 session (a smoother, quicker picture); '
                     'your mode comes back when the session ends; to get it back at once, close the program. To '
                     'keep your mode: --web360-display keep.' % (self.name, text(cur), text(pick)))
        # review B r1 P1: armed BEFORE the switch, so Ctrl+C or an exception at any point of it still restores
        self._belts()
        code, pick, sig = self._switch(tries, read, sig0)
        if code is _CLOSED:     # the exit restore ran during the switch: no later step, the owner's mode wins
            return self._owner_wins(cur, self.target, tag, 'the monitor was switching')
        if code != DISP_CHANGE_SUCCESSFUL:
            if self._moved(cur):            # a first step went through (a new refresh), the rest not: put it back
                self.restore(quiet=True, force=True)
            else:
                with self._lock:
                    self.active = False      # nothing changed: nothing to put back (the belts find it inactive)
                self._release_deadman()
                _drop_state(self.path)
            self.say('%s: Windows did not switch the monitor (%s); the mode stays at %s.' % (tag, code, text(cur)))
            return False
        try:
            now = self.backend.current(self.name)
        except Exception:  # noqa: BLE001 - "never raises": an unreadable mode is put back like a wrong one
            now = None
        if now is None or now[:3] != pick[:3]:
            self.say('%s: the monitor did not take %s (it shows %s); your mode is put back.'
                     % (tag, text(pick), text(now) if now else 'nothing'))
            self.restore(quiet=True, force=True)
            return False
        changed = sig is not None and sig != sig0
        if kept and not changed and pick.hz == cur.hz:
            self.say('%s: the monitor keeps its own signal; the card scales the %dx%d desktop to it (its colours stay '
                     'as they were).' % (tag, pick.width, pick.height))
        if changed and tv_timing(sig) and not tv_timing(sig0):
            self.say(TV_LINE % (tag, sig.width, sig.height, sig.hz))
        # review B r3 N5: every deadman exit (close, log-off, shutdown, Ctrl+Break, SIGBREAK, SIGTERM) puts the mode
        # back as its step after the goggles' stop request; the session's own end takes the step back
        self._hand_to_deadman()
        return True

    def _set(self, mode):
        """A new signal (`set_signal`), even when the desktop already has the size from an earlier try; a backend
        without it: `set`."""
        try:
            return getattr(self.backend, 'set_signal', self.backend.set)(self.name, mode)
        except Exception as e:  # noqa: BLE001
            return str(e)

    def _moved(self, cur):
        """True when the monitor no longer shows `cur` (or cannot be read: then a put-back is the safe side)."""
        try:
            now = self.backend.current(self.name)
        except Exception:  # noqa: BLE001
            return True
        return now is None or now[:3] != cur[:3]

    def is_ours(self, cur):
        """True when the monitor shows a mode this hold gave it (the target, a heavy-film refresh included, or the first
        step of a two-step try): then a restore puts the owner's mode back; any other mode was set by somebody else."""
        modes = list(self._ours) + ([self.target] if self.target is not None else [])
        return tuple(cur[:3]) in {tuple(m[:3]) for m in modes}

    def _aim(self, mode, via=None, step=True):
        """self.target and the note follow the mode the monitor is about to show (`via`: the first step of a two-step
        try); the note names every mode of the switch (`ours`, review #224 m7), so a restore and the next start's
        check (`restore_stale`) find it whichever step it stopped at. False when the exit restore has run (review
        #224 m1): then nothing changes, and the note it dropped is not written again. step: a mode change follows
        (in flight until `_landed`)."""
        with self._lock:
            if self.closed:
                return False
            self._busy = step
            self.target = mode
            self._ours.extend(m for m in (mode, via) if m is not None and m not in self._ours)
            note = getattr(self, '_note', None)
            if note is None:
                return True
            want = dict(note, set=list(mode), ours=[list(m) for m in self._ours])
            if want != note:
                note.update(want)
                try:
                    _write_state(self.path, note)
                except OSError:
                    pass        # the first note stays; the restore inside this process does not need it
        return True

    def _desktop(self, mode):
        """The second step of a two-step try: only the desktop (never a new signal: the next try is that)."""
        only = getattr(self.backend, 'desktop_only', None)
        try:
            return only(self.name, mode.width, mode.height) if only else self.backend.set(self.name, mode)
        except Exception as e:  # noqa: BLE001
            return str(e)

    def _switch(self, tries, read, sig0):
        """Set the first of `tries` ((signal mode, final mode) pairs, best first) whose signal is not a new TV timing
        (`tv_timing`); when each one is, the last that switched stays. A signal mode of None keeps the signal (only
        the desktop changes); a pair of two sizes sets the signal mode first, then only the desktop (the refresh is
        the same then). Returns (code, final mode, signal after); a signal that cannot be read counts as not TV.
        Review #224 m1: the exit restore is looked for before and after every mode change; once it has run, no
        further step runs and the code is _CLOSED (the caller puts the owner's mode back)."""
        code, done, sig = 'nothing to try', None, None
        for sig_mode, final in tries:
            two = sig_mode is not None and sig_mode[:2] != final[:2]
            if not self._aim(final, sig_mode if two else None):
                return _CLOSED, None, None
            code = self._desktop(final) if sig_mode is None else self._set(sig_mode)
            if self._landed():
                return _CLOSED, None, None
            if code == DISP_CHANGE_SUCCESSFUL and two:
                if not self._arm_step():
                    return _CLOSED, None, None
                code = self._desktop(final)
                if self._landed():
                    return _CLOSED, None, None
            if code != DISP_CHANGE_SUCCESSFUL:
                continue
            done, sig = final, _signal(read, self.name)
            if sig is None or sig == sig0 or not tv_timing(sig):
                break
        if done is None:
            return code, self.target, None
        if not self._aim(done, step=False):
            return _CLOSED, None, None
        return DISP_CHANGE_SUCCESSFUL, done, sig

    def lower_for_film(self, fps, dropped=0.0):
        """u166-8k heavy-film mode: the refresh goes down to `choose_film` (the size stays), once per program. On top
        of a held 1920x1080 switch the target moves and the mode before the session stays the one to restore; else
        this is the first switch (note, belts, deadman as `apply`). True = switched and verified. Never raises."""
        with self._lock:
            if self.film_done or self.closed:
                return False
            self.film_done = True
        try:
            cur = self.backend.current(self.name)
            pick = choose_film(cur, self.backend.modes(self.name), fps)
        except Exception as e:  # noqa: BLE001 - the film goes on in the current mode
            self.say('web360: the monitor mode could not be read (%s); the refresh stays.' % e)
            return False
        if pick is None:
            self.say('web360: the %d fps film loses %d %% of its frames, but the monitor %s offers no lower refresh '
                     'at %s that still shows every film frame; the mode stays.'
                     % (film_hz(fps), round((dropped or 0) * 100), self.name,
                        '%dx%d' % cur[:2] if cur else 'this size'))
            return False
        # review u166-8k m3: the check of the exit restore, the note and the arming are one step under the lock, so
        # a restore either comes first (no switch) or finds the hold armed with this target
        err = None
        with self._lock:
            closed, held = self.closed, self.active
            other = held and cur[:3] != self.target[:3]
            old_target = self.target if held else None
            before = self.before if held else cur
            if not (closed or other):
                note = dict(monitor=self.name, before=list(before), set=list(pick), time=self.clock(),
                            pid=os.getpid(), started=process_started(os.getpid()))
                if held:         # review u166-8k m2: killed before the refresh lands, the screen shows this mode
                    note['prev_set'] = list(old_target)
                try:
                    _write_state(self.path, note)
                except OSError as e:
                    err = e
                else:
                    self.before, self.target = before, pick
                    if not held:
                        self.active = True
        if closed:
            self.say('web360: the session is ending; the refresh stays.')
            return False
        if other:            # review u166-8k m7: said, so a tester sees why no switch came
            self.say('web360: the monitor mode was changed by something else during the session (now %s); the '
                     'refresh is left as it is.' % text(cur))
            return False
        if err is not None:
            self.say('web360: no refresh change: the note that brings your mode back could not be written (%s).'
                     % err)
            return False
        self.say(FILM_LINE % (film_hz(fps), round((dropped or 0) * 100), self.name, text(cur), text(pick)))
        if not held:
            self._belts()        # armed BEFORE the switch, as in `apply`
        if not self._arm_step():
            return self._film_lost_race(before, pick)
        try:
            code = self.backend.set(self.name, pick)
        except Exception as e:  # noqa: BLE001
            code = str(e)
        if self._landed():
            return self._film_lost_race(before, pick)    # the exit restore ran during the switch: the owner wins
        if code != DISP_CHANGE_SUCCESSFUL:
            if held:
                with self._lock:
                    self.target = old_target
                try:
                    _write_state(self.path, dict(monitor=self.name, before=list(before), set=list(old_target),
                                                 time=self.clock(), pid=os.getpid(),
                                                 started=process_started(os.getpid())))
                except OSError:
                    pass         # the note still names a mode the monitor does not show: restore_stale leaves it
            else:
                with self._lock:
                    self.active = False
                self._release_deadman()
                _drop_state(self.path)
            self.say('web360: Windows did not change the refresh (%s); the mode stays at %s.' % (code, text(cur)))
            return False
        try:
            now = self.backend.current(self.name)
        except Exception:  # noqa: BLE001
            now = None
        if now is None or now[:3] != pick[:3]:
            if held and self._film_back(before, old_target, now):
                self.say('web360: the monitor did not take %s (it shows %s); the refresh is back at %s.'
                         % (text(pick), text(now) if now else 'nothing', text(old_target)))
                return False
            self.say('web360: the monitor did not take %s (it shows %s); your mode is put back.'
                     % (text(pick), text(now) if now else 'nothing'))
            self.restore(quiet=True, force=True)
            return False
        self._hand_to_deadman()
        return True

    def _arm_step(self):
        """A mode change is about to be asked of Windows: in flight from here (review #224 r2). False when the exit
        restore has run: then no change is asked."""
        with self._lock:
            if self.closed:
                return False
            self._busy = True
            return True

    def _landed(self):
        """Windows returned from the mode change: no longer in flight. True when the exit restore has run meanwhile
        (review #224 m1): the caller ends the switch and the owner's mode wins (`_owner_wins`)."""
        with self._lock:
            self._busy = False
            return self.closed

    def _film_lost_race(self, before, pick):
        """Review u166-8k m3: the exit restore ran while the refresh was being changed."""
        return self._owner_wins(before, pick, 'web360', 'the refresh was changing')

    def _owner_wins(self, before, pick, tag, during):
        """The exit restore ran during a mode change (review u166-8k m3; review #224 m1 for the steps of `apply`). The
        owner's mode wins: it is put back here (the restore may have read the screen before the change landed).
        False (no switch)."""
        try:
            now = self.backend.current(self.name)
            if now is None or now[:3] != before[:3]:
                now = _put_back(self.backend, self.name, before)
        except Exception as e:  # noqa: BLE001 - exit path: say it, the note brings the mode back at the next start
            now, err = None, e
        else:
            err = None if now is not None and now[:3] == before[:3] else 'it shows %s' % (text(now) if now else
                                                                                           'nothing')
        if err is None:
            _drop_state(self.path)
            self.say('%s: the session ended while %s; the monitor %s is back at %s.'
                     % (tag, during, self.name, text(before)))
            return False
        try:
            _write_state(self.path, dict(monitor=self.name, before=list(before), set=list(now or pick),
                                         time=self.clock(), pid=os.getpid(), started=process_started(os.getpid()),
                                         ours=[list(m) for m in self._ours]))
        except OSError:
            pass
        self.say('%s: the monitor mode could not be put back (%s); the next start tries again.' % (tag, err))
        return False

    def _film_back(self, before, old_target, now):
        """Review u166-8k m1: on top of the size switch a refresh the screen did not take goes back alone; the size
        switch stays for the session (the browser was placed for it). True = the screen shows `old_target` again
        and the hold and the note name it; False = the caller puts the owner's whole mode back."""
        try:
            if now is None or now[:3] != old_target[:3]:
                if self.backend.set(self.name, old_target) != DISP_CHANGE_SUCCESSFUL:
                    return False
                now = self.backend.current(self.name)
                if now is None or now[:3] != old_target[:3]:
                    return False
        except Exception:  # noqa: BLE001 - the whole restore follows
            return False
        with self._lock:
            self.target = old_target
        try:
            _write_state(self.path, dict(monitor=self.name, before=list(before), set=list(old_target),
                                         time=self.clock(), pid=os.getpid(), started=process_started(os.getpid())))
        except OSError:
            pass                 # the old note names `pick`: restore_stale leaves the screen, as before this fix
        return True

    def _hand_to_deadman(self):
        """deadman (if the process has one) runs the restore after its stop request. True = a deadman has it."""
        dm = _deadman()
        if dm is None:
            return False
        with self._lock:
            if self._dm is dm:
                return True
            self._dm = dm
        dm.add_before_exit(self._exit_step)
        return True

    def _release_deadman(self):
        with self._lock:
            dm, self._dm = self._dm, None
        if dm is not None:
            dm.remove_before_exit(self._exit_step)

    def _exit_step(self):
        """deadman's step before the exit (after the stop request, bounded by its deadline). Review B r3 N4: when
        the program's own end is restoring the mode already, wait for that restore; deadman's join bounds the wait
        by its deadline (the exit is never later than without the wait's end)."""
        self.restore()
        if self.restores:
            self._done.wait(CONSOLE_RESTORE_BUDGET_S + 1.0)

    def _belts(self):
        import atexit
        atexit.register(self.restore)
        k = self.kernel32
        if k is None and sys.platform == 'win32':
            import ctypes
            k = ctypes.windll.kernel32
        if k is None:
            return
        try:
            import ctypes
            proto = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_ulong)

            def on_console(event):
                # Windows calls the last-registered handler first, so this one runs BEFORE the launcher's deadman.
                # Review B r1 S1: the goggles' stop request is never delayed by the display. Review B r2 N2:
                # deadman ends the process right after the request, which killed a restore thread; so the restore
                # is handed to deadman as its step before the exit (after the request, bounded by its deadline).
                # What does not finish there is put back by the state file at the next start.
                if event in (CTRL_CLOSE_EVENT, CTRL_LOGOFF_EVENT, CTRL_SHUTDOWN_EVENT) and self.active:
                    if not self._hand_to_deadman():
                        self._console_restore()
                return 0        # the next handler (deadman, Python's Ctrl+C, Windows' end) goes on
            self._handler = proto(on_console)
            k.SetConsoleCtrlHandler(self._handler, True)
        except Exception:  # noqa: BLE001 - atexit and the state file stay
            self._handler = None

    def _console_restore(self):
        """No deadman: restore inside the handler, at most console_budget_s (then Windows ends the process)."""
        self.console_thread = threading.Thread(target=self.restore, daemon=True)
        self.console_thread.start()
        self.console_thread.join(self.console_budget_s)

    def restore(self, quiet=False, force=False):
        """Put the owner's mode back, once. A mode somebody else set meanwhile is left alone.
        Review #224 r2: when a mode change is in flight, the change may land after this reads the screen, and with
        deadman the process ends right after this returns. So the note stays: the switch's own path drops it after
        its put-back (`_owner_wins`), and if the process does not live that long, the next start brings the mode
        back from it (`restore_stale`)."""
        with self._lock:
            if not force:            # force = the hold's own rollback of a mode the screen did not take, not an exit
                self.closed = True
            if not self.active:
                return False
            self.active = False
            self.restores += 1
            in_flight = self._busy
        try:
            cur = self.backend.current(self.name)
            if not force and cur is not None and self.before is not None and cur[:3] == self.before[:3]:
                return False     # the owner's mode shows (an exit before a mode change landed): nothing to put back
            if not force and cur is not None and not self.is_ours(cur):
                self.say('web360: the monitor mode was changed by something else during the session (now %s); it is '
                         'left as it is.' % text(cur))
                return False
            now = _put_back(self.backend, self.name, self.before)
            if not quiet:
                self.say('web360: the monitor %s is back at %s. If some windows stayed smaller, move or maximise '
                         'them once.' % (self.name, text(now) if now else text(self.before)))
            return True
        except Exception as e:  # noqa: BLE001 - exit path: say it, the state file stays for the next start
            self.say('web360: the monitor mode could not be put back (%s); the next start tries again.' % e)
            return False
        finally:
            if self.restores == 1 and not in_flight:
                _drop_state_if_done(self)
            self._done.set()
            self._release_deadman()     # a later deadman exit of this process has nothing to put back


def _drop_state_if_done(hold):
    """The note is dropped unless the put-back failed with an error (then the next start tries again)."""
    try:
        cur = hold.backend.current(hold.name)
    except Exception:  # noqa: BLE001
        return
    if cur is None or hold.target is None or not hold.is_ours(cur):
        _drop_state(hold.path)


class ModeWatch:
    """A mode change under a running capture (by anybody): `changed()` is True once; the new session starts a
    new watch with the new mode, so one change restarts the capture exactly once."""

    def __init__(self, read, period=1.0, clock=time.monotonic):
        self.read, self.period, self.clock = read, period, clock
        self.base = read()
        self.next = clock() + period

    def changed(self):
        if self.base is None or self.clock() < self.next:
            return False
        self.next = self.clock() + self.period
        now = self.read()
        if now is None or now == self.base:
            return False
        self.base = now
        return True
