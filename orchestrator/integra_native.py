"""Experimental, off by default: the Goggles 3 no-resize capture chain on the Integra bridge path (lead 38).

On the Goggles 3 path `--match-display=auto` lowers a monitor larger than 1920x1080 to 1920x1080 for the session
(eyepiece_pc.match_display_switch, DisplayHold), and on a monitor at 1920x1080 NVENC takes ddagrab's D3D11 texture
as it is (eyepiece_pc `native_chain_on`, `encoder_command` stage L0b: no hwdownload, no scale). The bridge path
(bridge_goggles2.py) keeps goggles-bridge's copy chain: hwdownload, CPU scale and pad, nv12. Whether the no-resize
chain lowers latency or CPU on the Integra is NOT measured; tools/integra-measure/measure.py is the live A/B.

Only with FLAG on the launcher's command line (accepted only next to --experimental-bridge), and only for a device
whose USB bus name names the Integra, or names no model and answered "E3T ZV901" to the identity request. A bus
name of another model (Goggles 2, Goggles 3, N3) never gets it. Without FLAG `start()` returns None and nothing
here runs: no monitor list is read and no mode changes.

What it changes on the PC: the captured monitor's mode for the session (the Goggles 3 path's own DisplayHold, put
back at the end of the run, at exit and on console close) and the ffmpeg filter graph of NVENC + ddagrab
(bridge_goggles2.bridge_command `native=True`). Nothing on the goggles: the stream passes the same guard and the
same encoder contract (check_settings).

Part of Shramko Goggles Link, AGPL-3.0-or-later.
"""
import types

import device_profiles

FLAG = '--experimental-integra-native-capture'
NATIVE_FILTER = 'null'          # eyepiece_pc stage L0b: nothing after the grabber, the texture goes to NVENC as it is
# Review 38 (adversary M1): the copy chain always scales and pads to 1920x1080; the no-resize graph has no scale, so
# the grab itself is pinned to 1920x1080. A monitor whose mode changed after the check (by hand, a hotplug, an engine
# restart of ffmpeg later in the run) never sends the goggles another frame size: larger = its top-left 1920x1080,
# smaller = ddagrab refuses to start ("Capture area out of bounds"). At 1920x1080 it is the same copy ddagrab makes.
NATIVE_SIZE = 'video_size=1920x1080'
INTEGRA = 'zv901'
TEXT_ON = ('%s: the monitor %s is at 1920x1080; NVENC takes the captured picture as it is (no copy to the '
           'processor, no resize). Experimental, not measured.')
TEXT_OFF = '%s: not used (%s); the usual capture chain runs.'


def integra_device(dev, identity=None):
    """(True, why) when this device is the Integra by its USB bus name: the bus name names the Integra, or it names
    no model (the Integra's own name on Windows is e3t-<serial>) and the identity reply was "E3T ZV901". A bus name
    of any other model is refused whatever the reply said. (False, why) otherwise."""
    bus = (dev or {}).get('bus_name') or ''
    code = device_profiles._name_code(bus)
    if code == INTEGRA:
        return True, 'the USB bus name names the Integra'
    if code is not None:
        return False, 'the USB bus name %r names another model (%s)' % (bus.split('-')[0], code)
    if not bus:
        return False, 'no USB bus name'
    if getattr(identity, 'code', None) == 'ZV901':
        return True, 'the USB bus name names no model and the goggles answered E3T ZV901'
    return False, 'the USB bus name %r names no model and no E3T ZV901 reply was read' % bus.split('-')[0]


class NativeCapture:
    """The decision of one bridge run. `ok` = the no-resize chain is used; `hold` = the DisplayHold of the switch
    (None when nothing was switched); `end()` puts the monitor's mode back, once."""

    def __init__(self, ok, reason, hold=None):
        self.ok, self.reason, self.hold, self._ended = bool(ok), reason, hold, False

    def text(self):
        return (TEXT_ON % (FLAG, self.reason)) if self.ok else (TEXT_OFF % (FLAG, self.reason))

    def not_used(self, why):
        """Review 38 M2: the session's settings carry no no-resize graph (a spare capture, the other encoder, mode
        160): `ok` goes off and the run log says so; the hold stays for the end."""
        self.ok, self.reason = False, why

    def end(self):
        if self._ended or self.hold is None:
            return
        self._ended = True
        self.hold.restore()


def primary_monitor(log):
    """The monitor ddagrab's output 0 of adapter 0 is, as the Goggles 3 path names it (autotune; eyepiece_pc
    DdaOutput with its GDI name), or None when there is no monitor list (no DXGI)."""
    import autotune
    import eyepiece_pc
    analysis = autotune.analyse()
    if not (analysis or {}).get('monitors'):
        return None
    m = autotune.resolve_monitor(analysis, None)
    t = autotune.ddagrab_target(m)
    return eyepiece_pc.DdaOutput(t['output_idx'], t['device_args'], name=m.get('name') or '')


def match_switch(args, log):
    """The Goggles 3 path's `--match-display=auto` switch itself (eyepiece_pc.match_display_switch), not a copy."""
    import eyepiece_pc
    return eyepiece_pc.match_display_switch(args, log)


def start(argv, dev, identity, settings, log, *, monitor=None, switch=None):
    """None without FLAG in argv (nothing is read or changed). With FLAG: a NativeCapture. The monitor switch runs
    only for the Integra (integra_device) and only for the monitor this run grabs (ddagrab output
    `settings.display_index` of adapter 0); `ok` only when that monitor is at 1920x1080 now. Never raises: a failure
    keeps the usual chain. `monitor` / `switch` default to primary_monitor / match_switch (read at call time)."""
    if FLAG not in argv:
        return None
    ok, why = integra_device(dev, identity)
    if not ok:
        return NativeCapture(False, why)
    monitor, switch = monitor or primary_monitor, switch or match_switch
    display_index = getattr(settings, 'display_index', 0)
    try:
        display = monitor(log)
        if display is None or not getattr(display, 'name', ''):
            return NativeCapture(False, 'the monitor list could not be read')
        if int(display) != int(display_index) or getattr(display, 'device_args', None):
            return NativeCapture(False, 'the captured output %d of adapter 0 is not the primary monitor %s'
                                 % (int(display_index), display.name))
        args = types.SimpleNamespace(match_display='auto', web360=None, play360=None, display=display,
                                     display_kernel32=None)
        try:
            switch(args, log)
        except BaseException:   # review 38 m: Ctrl+C or an error inside the switch: the mode goes back here first
            made = getattr(args, 'web360_display_hold', None)
            if made is not None:
                made.restore()
            raise
        hold = getattr(args, 'web360_display_hold', None)
        if not getattr(args, 'match_display_ok', False):
            return NativeCapture(False, 'the monitor %s is not at 1920x1080' % display.name, hold)
        return NativeCapture(True, display.name, hold)
    except Exception as e:  # noqa: BLE001 - the picture goes on with the usual chain
        return NativeCapture(False, 'the monitor was not read (%s: %s)' % (type(e).__name__, str(e)[:120]))
