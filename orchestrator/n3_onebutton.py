"""Lane 181-n3-onebutton: the DJI Goggles N3 analog Try behind ONE start, the way the Goggles 3 runs it.

Goggles 3: one Try in the window = service mode (adb) -> the analog package's `try`. N3, the same chain:

  1. firmware preflight (n3_firmware.onebutton_refusal): 01.00.0900 only; 1000 and newer get the text
     that a one-time downgrade in DJI Assistant 2 is the user's own step. Before ANY USB activity
     (bug B-063). Nothing is changed.
  2. the temp-root (n3_adb.run, E420Z's exploit), after DJI Assistant 2 is closed (the launcher's
     assistant_gate in main(), as for every N3 mode since 2d7f0895, and the window's own check): the
     firmware gate again, one N3 alone on USB, a stop on an absent / disabled / Code 28 RNDIS adapter (INACTIVE).
     The root command channel runs over the STOCK RNDIS composition: the USB composition is never
     changed.
  3. read-only checks over that channel: the goggles really are an N3 (ro.build.product e3t_zv300) on
     01.00.0900 (ro.build.version.incremental 29024), and no Analog FPV Keep is on them.
  4. root adb for the analog package over TCP on that same RNDIS link (192.168.60.2:5555): the old adb
     values are read and kept on the PC first, then `service.adb.root 1`, `service.adb.tcp.port 5555`
     and an adbd restart. sys.usb.config is never written: adbd only listens on the network link.
  5. the analog package's `try` (menu-cli/1, the same arguments the analog panel's runner passes for a
     Goggles 3: analog_runner.Runner.params / cli_args) on that adb serial.
  6. on every end, also an error or Ctrl+C: the analog package's `end`, adb disconnect, the old adb
     values put back (adbd stopped again if it was not running), and the root command channel closed
     (n3_adb.stop_and_revert). A power-cycle restores all of it too: nothing here survives a reboot.

Never touched: firmware, bootloader, /system, /vendor, the USB composition. Not live-verified: there is no
N3 on the maintainer's PC (owners on 01.00.0900 confirm, analog issue #73).
AGPL-3.0-or-later.
"""
import re
import threading
import time

import n3_firmware

PRODUCT = 'e3t_zv300'
HOST = '192.168.60.2'                 # n3_adb.SHELL_HOST: the N3's address on its stock RNDIS link
ADB_PORT = 5555
SERIAL = '%s:%d' % (HOST, ADB_PORT)
INCREMENTAL = n3_firmware.ANALOG_INCREMENTAL

ADB_PROPS = ('service.adb.root', 'service.adb.tcp.port', 'init.svc.adbd')
_VALUE = re.compile(r'[A-Za-z0-9._-]{0,32}\Z')

# Root adb over the RNDIS link. No `setprop sys.usb.config` (bug B-063), no persist.* property: a
# power-cycle forgets all of it.
ADB_TCP_ON = ('setprop service.adb.root 1; setprop service.adb.tcp.port %d; stop adbd; sleep 1; start adbd'
              % ADB_PORT)

WRONG_GOGGLES_TEXT = ('These goggles answered as %s on build %s, not a DJI Goggles N3 on 01.00.0900 (build %s), '
                      'so the one-button N3 analog did not start. Only the command channel was opened, and it '
                      'is closed again. Nothing was changed on the goggles.')
KEPT_TEXT = ('Analog FPV (Keep) is installed on these goggles, so the one-button N3 analog Try did not start. '
             'Remove Analog FPV in the Analog FPV panel first. Nothing was changed on the goggles. (found: %s)')
NO_ADB_TEXT = ('The goggles did not answer adb on %s, so the analog package was not started. The adb settings '
               'were put back and the command channel is closed; switching the goggles off and on also '
               'clears them.' % SERIAL)


def getprop(shot, name):
    """One property over the root command channel (a single word, stripped), '' when it gives nothing."""
    try:
        out = shot('getprop %s' % name) or ''
    except OSError:
        return ''
    lines = [l.strip() for l in out.splitlines() if l.strip()]
    return lines[0] if lines else ''


def read_adb_props(shot):
    """The adb properties before any change: the copy on the PC the rollback puts back. A value that is
    not a plain word is kept as '' (the rollback then uses the stock default, never a device string)."""
    saved = {}
    for name in ADB_PROPS:
        value = getprop(shot, name)
        saved[name] = value if _VALUE.match(value) else ''
    return saved


def restore_cmd(saved):
    """The one command that puts the adb properties back as they were before (read_adb_props). adbd is
    stopped and started again only if it ran before."""
    root = saved.get('service.adb.root') or '0'
    port = saved.get('service.adb.tcp.port') or '-1'
    cmd = 'stop adbd; setprop service.adb.root %s; setprop service.adb.tcp.port %s' % (root, port)
    if saved.get('init.svc.adbd') == 'running':
        cmd += '; start adbd'
    return cmd


def _wait_for_stop():
    """Until Stop: the window's stop and the console's Ctrl+C both arrive as KeyboardInterrupt."""
    while True:
        time.sleep(0.5)


def run(firmware, *, log, activate, shot, kept, adb_connect, adb_disconnect, analog_try, analog_end,
        close_channel, wait=None, state=None):
    """The one-button chain (module docstring). Every step is a callable so the tests run it with fakes:

    activate(firmware) -> exit code    n3_adb.run (firmware gate, Assistant, one N3, INACTIVE stop, channel)
    shot(command) -> output            one command over the root command channel (n3_adb.one_shot)
    kept(shot) -> [paths]              the Analog FPV Keep check (launcher n3_analog_kept)
    adb_connect(serial) -> bool        `adb connect` to the goggles over the RNDIS link
    adb_disconnect(serial)
    analog_try(serial, incremental) -> exit code   the analog package's `try`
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
        saved = state['saved'] = read_adb_props(shot)
        log('[n3] adb settings before the change (put back at the end): %s'
            % ', '.join('%s=%s' % (k, saved[k] or '-') for k in ADB_PROPS))
        shot(ADB_TCP_ON)
        if not adb_connect(SERIAL):
            log('[n3] ' + NO_ADB_TEXT)
            return 1
        state['tried'] = True
        log('[n3] root adb is up on %s over the stock RNDIS link; starting the analog package\'s Try.' % SERIAL)
        code = analog_try(SERIAL, INCREMENTAL)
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
        undo_once(state, log, shot, analog_end, adb_disconnect, close_channel)


def new_state():
    """What run() has put on the goggles so far; run() and the dead man's emergency_stop share it (review F1)."""
    return {'started': False, 'tried': False, 'saved': None, 'undone': False, 'lock': threading.Lock()}


def undo_once(state, log, shot, analog_end, adb_disconnect, close_channel):
    """The rollback at most once per start: run()'s finally and the dead man's request (window close, Windows
    log-off or shutdown) can both reach it. Nothing before the activation started. True when this call ran it."""
    with state['lock']:
        if state['undone'] or not state['started']:
            return False
        state['undone'] = True
    _undo(log, state['tried'], state['saved'], shot, analog_end, adb_disconnect, close_channel)
    return True


def emergency_stop(state, timeout, *, log, shot, analog_end, close_channel):
    """Review F1: the dead man's request (deadman.install in the launcher's n3_analog_mode, as n3_stream_mode does).
    Closing the console or the window, or Windows logging off or shutting down, ends the process and skips run()'s
    finally, so the same rollback runs here in the same order, inside the dead man's short budget (`timeout` is its
    request time): the analog package's `end` (analog_end(serial, incremental, limit_s), at most half of it), the
    adb settings put back, the command channel closed (n3_adb.stop_and_revert). `adb disconnect` is skipped: the
    adbd restart of the settings step drops that connection anyway. What does not finish in the budget stays on the
    goggles until they are switched off and on (the beta note says so). Returns True when the rollback ran here."""
    limit = max(0.5, timeout / 2.0)
    return undo_once(state, log, shot, lambda serial, inc: analog_end(serial, inc, limit), lambda _serial: None,
                     close_channel)


def _undo(log, tried, saved, shot, analog_end, adb_disconnect, close_channel):
    """Every undo step runs, in order, even when an earlier one fails (one plain line each, no traceback)."""
    steps = []
    if tried:
        steps.append(('the analog package\'s end', lambda: analog_end(SERIAL, INCREMENTAL)))
    if saved is not None:
        steps.append(('adb disconnect', lambda: adb_disconnect(SERIAL)))
        steps.append(('the adb settings put back', lambda: shot(restore_cmd(saved))))
    steps.append(('the command channel closed', close_channel))
    for name, step in steps:
        try:
            step()
        except Exception as exc:  # noqa: BLE001 - one undo that fails never skips the next one
            log('[n3] %s did not finish (%s); switching the goggles off and on restores them.'
                % (name, type(exc).__name__))
