"""Lane 188b-n3-usb-direct: the DJI Goggles N3 analog Try behind ONE start, the way the Goggles 3 runs it.

Goggles 3: one Try in the window = service mode (adb over USB) -> the analog package's `try`. N3, the same chain,
over the SAME USB-direct path the projects people actually fly on an N3 use (OpenN3Display v0.6.3's session ADB,
device.py enable_adb_session; tinkerglass-mod-analog 0.8.1 of the analog package, models/n3/analog_cli_n3.py,
which talks only `adb -s <serial> shell`): adb is reached over the USB transport, never over a network.

  1. firmware preflight (n3_firmware.onebutton_refusal): 01.00.0900 only; 1000 and newer get the text
     that a one-time downgrade in DJI Assistant 2 is the user's own step. Before ANY USB activity
     (bug B-063). Nothing is changed.
  2. the temp-root command channel (n3_adb.run, E420Z's exploit), after DJI Assistant 2 is closed (the
     launcher's assistant_gate in main(), as for every N3 mode, and the window's own check): the firmware gate
     again, one N3 alone on USB, a stop on an absent / disabled / Code 28 RNDIS adapter (INACTIVE). The channel
     runs over the STOCK RNDIS composition and is bound to the goggles' link (B-118, duml.py `-s 192.168.60.2`).
  3. read-only checks over that channel: the goggles really are an N3 (ro.build.product e3t_zv300) on
     01.00.0900 (ro.build.version.incremental 29024), and no Analog FPV Keep is on them.
  4. USB adb for the analog package. Over the root command channel, the adb USB FUNCTION is added to the stock
     composition (service.adb.root 1; sys.usb.config none -> rndis,mass_storage,bulk,acm,adb), the OpenN3Display
     v0.6.3 / tinkerglass-mod-analog 0.8.1 USB-direct trigger. adbd then attaches to the USB transport. There is
     NO `service.adb.tcp.port` and NO network adbd: adbd is reachable only over the USB bulk endpoints, never on
     any network interface the goggles join (this is what closes the B-118-class hole of the old RNDIS-TCP path).
     adb_up waits for that USB device, confirms it answers as our N3 at this build, and returns its USB serial
     (a TCP serial is never accepted). The composition toggle is run DETACHED on the goggles so it survives the
     brief RNDIS re-enumeration; sys.usb.config is not a persist.* property, so a power-cycle forgets all of it.
  5. the analog package's `try` (menu-cli/1, the same arguments the analog panel's runner passes for a
     Goggles 3: analog_runner.Runner.params / cli_args) on that USB adb serial.
  6. on every end, also an error or Ctrl+C: the analog package's `end`, the stock USB composition put back over
     adb (usb_restore), and the root command channel closed (n3_adb.stop_and_revert). A power-cycle restores all
     of it too: nothing here survives a reboot.

Never touched: firmware, bootloader, /system, /vendor. The USB composition is changed only to ADD the adb
function and is put back to stock on every end (and by any power-cycle). Not live-verified: there is no N3 on
the maintainer's PC (owners on 01.00.0900 confirm, analog issue #73).
AGPL-3.0-or-later.
"""
import threading
import time

import n3_firmware

PRODUCT = 'e3t_zv300'
INCREMENTAL = n3_firmware.ANALOG_INCREMENTAL

# The stock N3 USB composition (n3_adb.USB_NO_ADB) and that composition with the adb function added. The N3's
# boot script sets the stock one; we only ever add `adb` to it, and put it back. We never move to a composition
# that drops RNDIS for good (that was part of the Windows RNDIS surprise-removal story, bug B-063): RNDIS stays.
USB_NO_ADB = 'rndis,mass_storage,bulk,acm'
USB_WITH_ADB = USB_NO_ADB + ',adb'
USB_CONFIG = 'sys.usb.config'


def _toggle(target):
    """A detached-on-the-goggles composition toggle (setsid): sys.usb.config -> none -> target. Detached so it
    survives the brief RNDIS re-enumeration that dropping the composition causes, and so the command channel's
    reply reaches the PC first. No service.adb.tcp.port, no persist.* property."""
    return ("(setsid sh -c 'sleep 1; setprop %s none; sleep 1; setprop %s %s' >/dev/null 2>&1 </dev/null &)"
            % (USB_CONFIG, USB_CONFIG, target))


# Enable session-only USB adb: the OpenN3Display v0.6.3 / tinkerglass-mod-analog 0.8.1 USB-direct trigger
# (device.py enable_adb_session: service.adb.root 1; sys.usb.config none -> rndis,mass_storage,bulk,acm,adb).
# adbd attaches to the USB transport; there is NO service.adb.tcp.port and NO network adbd.
USB_ADB_ON = 'setprop service.adb.root 1; ' + _toggle(USB_WITH_ADB)
# Rollback: put the STOCK composition back (run over adb; a power-cycle does the same). The `none` phase drops
# the adb transport mid-command, so the detached shell on the goggles finishes the toggle after the adb link goes.
USB_ADB_OFF = 'setprop service.adb.root 0; ' + _toggle(USB_NO_ADB)

WRONG_GOGGLES_TEXT = ('These goggles answered as %s on build %s, not a DJI Goggles N3 on 01.00.0900 (build %s), '
                      'so the one-button N3 analog did not start. Only the command channel was opened, and it '
                      'is closed again. Nothing was changed on the goggles.')
KEPT_TEXT = ('Analog FPV (Keep) is installed on these goggles, so the one-button N3 analog Try did not start. '
             'Remove Analog FPV in the Analog FPV panel first. Nothing was changed on the goggles. (found: %s)')
NO_ADB_TEXT = ('The goggles did not come up as a USB adb device, so the analog package was not started. The stock '
               'USB mode is put back and the command channel is closed; switching the goggles off and on also '
               'returns stock. No network adb was ever opened.')
POWER_CYCLE_TEXT = ('the stock USB mode could not be put back here (the goggles did not answer adb); switch the '
                    'goggles off and on to return them to stock. No network adb was opened, only USB adb.')


def getprop(shot, name):
    """One property over the root command channel (a single word, stripped), '' when it gives nothing."""
    try:
        out = shot('getprop %s' % name) or ''
    except OSError:
        return ''
    lines = [l.strip() for l in out.splitlines() if l.strip()]
    return lines[0] if lines else ''


def _wait_for_stop():
    """Until Stop: the window's stop and the console's Ctrl+C both arrive as KeyboardInterrupt."""
    while True:
        time.sleep(0.5)


def run(firmware, *, log, activate, shot, kept, adb_up, usb_restore, analog_try, analog_end,
        close_channel, wait=None, state=None):
    """The one-button chain (module docstring). Every step is a callable so the tests run it with fakes:

    activate(firmware) -> exit code    n3_adb.run (firmware gate, Assistant, one N3, INACTIVE stop, channel)
    shot(command) -> output            one command over the root command channel (n3_adb.one_shot)
    kept(shot) -> [paths]              the Analog FPV Keep check (launcher n3_analog_kept)
    adb_up(incremental) -> serial|''   bring up USB adb (after shot(USB_ADB_ON)): wait for the USB adb device,
                                       confirm it answers as our N3 at this build, return its USB serial ('' on
                                       failure). Never a TCP serial: no network adb is ever used.
    usb_restore(serial)                put the stock USB composition back over adb (adb -s serial shell USB_ADB_OFF)
    analog_try(serial, incremental) -> exit code   the analog package's `try` over USB adb
    analog_end(serial, incremental)                the analog package's `end`
    close_channel()                    n3_adb.stop_and_revert: closes the root command channel
    wait()                             until Stop (KeyboardInterrupt); default sleeps

    analog_try returns not 0 when the Try was refused or failed, or wrote outside the channel's `writes` (the
    launcher judges that): then no wait, the Try is ended and everything rolled back at once.
    state: new_state(), shared with the dead man's emergency_stop (review F1): what is on the goggles so far, and
    whether the rollback already ran (it runs at most once).
    Returns the exit code: 0 when the analog Try ran and was stopped, else not 0."""
    state = new_state() if state is None else state
    refusal = n3_firmware.onebutton_refusal(firmware)
    if refusal:                               # before ANY USB activity: nothing opened, nothing changed
        log('[n3] %s' % refusal)
        return 1
    state['started'] = True
    code = activate(firmware)
    if code:
        # Refused, or failed before the channel answered. A listener the activation had started is closed by
        # n3_adb.activate itself (review F2, shared with --experimental-n3-stream), so nothing is left to undo here.
        with state['lock']:
            state['undone'] = True
        return code
    try:
        product, build = getprop(shot, 'ro.build.product'), getprop(shot, 'ro.build.version.incremental')
        if product != PRODUCT or build != INCREMENTAL:
            log('[n3] ' + WRONG_GOGGLES_TEXT % (product or 'unknown', build or 'unknown', INCREMENTAL))
            return 1
        found = kept(shot)
        if found:
            log('[n3] ' + KEPT_TEXT % ', '.join(found))
            return 1
        was = getprop(shot, USB_CONFIG)
        log('[n3] USB mode before the change (stock is put back at the end): %s=%s' % (USB_CONFIG, was or '-'))
        # Add the adb USB function to the stock composition (USB-direct trigger): adbd attaches to USB, NOT to a
        # network. No service.adb.tcp.port is ever set. The toggle runs detached on the goggles over this channel.
        state['adb_on'] = True
        shot(USB_ADB_ON)
        serial = adb_up(INCREMENTAL)
        if not serial:
            log('[n3] ' + NO_ADB_TEXT)
            return 1
        state['serial'] = serial
        state['tried'] = True
        log('[n3] USB adb is up (serial %s); no network adb was opened. Starting the analog package\'s Try.' % serial)
        code = analog_try(serial, INCREMENTAL)
        if code:                              # refused, failed, or wrote outside the channel's list: end + roll back
            return code
        # The Try leaves analog running on the goggles and exits (menu-cli/1). The session stays up until Stop /
        # Ctrl+C / a window close (KeyboardInterrupt into this thread); then `end` and the rollback below.
        log('[n3] analog runs on the goggles. Stop (Ctrl+C) ends it and puts everything back.')
        try:
            (wait or _wait_for_stop)()
        except KeyboardInterrupt:
            log('[n3] stopping: ending analog and putting everything back.')
        return 0
    finally:
        undo_once(state, log, analog_end, usb_restore, close_channel)


def new_state():
    """What run() has put on the goggles so far; run() and the dead man's emergency_stop share it (review F1)."""
    return {'started': False, 'adb_on': False, 'tried': False, 'serial': None, 'undone': False,
            'lock': threading.Lock()}


def undo_once(state, log, analog_end, usb_restore, close_channel):
    """The rollback at most once per start: run()'s finally and the dead man's request (window close, Windows
    log-off or shutdown) can both reach it. Nothing before the activation started. True when this call ran it."""
    with state['lock']:
        if state['undone'] or not state['started']:
            return False
        state['undone'] = True
    _undo(log, state['tried'], state['adb_on'], state['serial'], analog_end, usb_restore, close_channel)
    return True


def emergency_stop(state, timeout, *, log, usb_restore, analog_end, close_channel):
    """Review F1: the dead man's request (deadman.install in the launcher's n3_analog_mode, as n3_stream_mode does).
    Closing the console or the window, or Windows logging off or shutting down, ends the process and skips run()'s
    finally, so the same rollback runs here in the same order, inside the dead man's short budget (`timeout` is its
    request time): the analog package's `end` (analog_end(serial, incremental, limit_s), at most half of it), the
    stock USB composition put back over adb (usb_restore), the command channel closed (n3_adb.stop_and_revert).
    What does not finish in the budget stays on the goggles until they are switched off and on (sys.usb.config is
    volatile; the beta note says so). No network adb is ever opened, so nothing left behind is network-reachable.
    Returns True when the rollback ran here."""
    limit = max(0.5, timeout / 2.0)
    return undo_once(state, log, lambda serial, inc: analog_end(serial, inc, limit), usb_restore, close_channel)


def _undo(log, tried, adb_on, serial, analog_end, usb_restore, close_channel):
    """Every undo step runs, in order, even when an earlier one fails (one plain line each, no traceback)."""
    steps = []
    if tried and serial:
        steps.append(('the analog package\'s end', lambda: analog_end(serial, INCREMENTAL)))
    if adb_on:
        if serial:
            steps.append(('the stock USB mode put back', lambda: usb_restore(serial)))
        else:
            log('[n3] ' + POWER_CYCLE_TEXT)
    steps.append(('the command channel closed', close_channel))
    for name, step in steps:
        try:
            step()
        except Exception as exc:  # noqa: BLE001 - one undo that fails never skips the next one
            log('[n3] %s did not finish (%s); switching the goggles off and on restores them.'
                % (name, type(exc).__name__))
