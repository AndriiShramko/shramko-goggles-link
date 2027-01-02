"""Session flows of the macOS backend: find the goggles, service mode, deploy, stream, stop, uninstall.

This mirrors what the Mac launcher of Shramko Goggles Link does (``mac/goggles_link_mac.py``); the way to
service mode is the same function (``orchestrator/service_mode.py``). Every step that touches the goggles is a
call into the core modules of this repository; nothing here writes to the goggles by itself.

The upstream modules arrive through ``Deps`` so the flows can be tested with fakes, without USB,
adb or goggles.

Part of Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
"""
import re
import signal
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import gl_capture

USB_POLL_S = 1.0
STATS_LOG_EVERY = 10          # one stats line in N also goes to the log (as the Windows launcher does)
FLOW_PREFIX = 'picture flow 3 s:'       # = eyepiece_pc.FLOW_PREFIX (lane 182-b006, the 3 s counters line)
LOW_RATE_PREFIX = 'Low picture rate:'   # = eyepiece_pc.LOW_RATE_PREFIX (its cause line)
FLOW_LOG_EVERY_S = 60.0       # the counters line reaches the Mac log once a minute at most (it comes every 3 s)

SOURCES = ('desktop', 'test')

_STATS_RE = re.compile(r'send (?P<send_fps>[\d.]+) fps \| lat p50 (?P<lat_p50_ms>[\d.]+) '
                       r'p95 (?P<lat_p95_ms>[\d.]+) ms \| shown (?P<shown_fps>[\d.]+) fps')


class Fatal(Exception):
    """A problem that ends the session. ``code`` is one of gl_events.ERROR_CODES."""

    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def ignore_interrupts():
    """From here a further SIGINT (second click on Stop, the app quitting, the parent watch) does
    nothing. Called right before the goggles are set back: that sequence restores their protection
    and must not be cut short. SIGTERM / SIGHUP keep upstream's quick close handler."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)


@dataclass(frozen=True)
class Deps:
    """The upstream modules, the clock and the interrupt shield, injected for tests."""
    goggles_usb: Any
    deploy: Any
    eyepiece_pc: Any
    deadman: Any
    device_profiles: Any
    service_mode: Any
    tinkerglass_guard: Any
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    shield: Callable[[], None] = ignore_interrupts


@dataclass(frozen=True)
class StreamOptions:
    source: str = 'desktop'
    sender_args: tuple = field(default_factory=tuple)   # passed on to the sender as they are


def parse_stats(line):
    """The numbers of one sender status line, or None when the line is something else."""
    m = _STATS_RE.search(line or '')
    return {k: float(v) for k, v in m.groupdict().items()} if m else None


def sender_argv(options):
    """Arguments for the upstream sender, in the order the Windows launcher uses."""
    if options.source not in SOURCES:
        raise Fatal('bad_options', 'unknown source: %s' % options.source)
    return ['--source', options.source, '--keyframe-seconds', '1', '--headtrack', '--quiet',
            *options.sender_args]


def checked_sender_args(deps, options):
    """Parse the sender options before any goggles contact, so a wrong value changes nothing there."""
    try:
        return deps.eyepiece_pc.parse_args(sender_argv(options))
    except SystemExit as e:
        raise Fatal('bad_options', 'the stream options were not accepted (%s)' % (e.code,)) from e


def _open_goggles(deps):
    """Goggles.open() with the refusals that end a session named. NotConnected and UsbBusy pass through."""
    usb = deps.goggles_usb
    try:
        return usb.Goggles.open()
    except (usb.NotConnected, usb.UsbBusy):
        raise
    except usb.NotGoggles3 as e:
        if getattr(e, 'code', None) == 'zv300':
            raise Fatal('n3_on_mac', deps.device_profiles.N3_MAC_TEXT) from e
        raise Fatal('not_goggles3', 'The DJI device on USB is not DJI Goggles 3 (%s). '
                    'Nothing was sent to it.' % e) from e
    except deps.device_profiles.TwoGoggles as e:
        raise Fatal('two_goggles', '%s. Connect only one.' % e) from e
    except Exception as e:  # noqa: BLE001 - pyusb raises its own types; classify by name
        if type(e).__name__ == 'NoBackendError':
            raise Fatal('libusb_missing', 'libusb-1.0 was not found on this Mac.') from e
        raise


def wait_for_goggles(deps, events, busy):
    """Open the goggles over libusb-1.0, waiting until they appear. Ctrl+C / SIGINT ends the wait."""
    usb = deps.goggles_usb
    waiting = False
    while True:
        try:
            return _open_goggles(deps)
        except usb.NotConnected:
            if not waiting:
                events.state('waiting_usb')
                waiting = True
            deps.sleep(USB_POLL_S)
        except usb.UsbBusy:
            waiting = False
            busy()


def _no_silent(seconds):
    """service_mode.reach's on_silent for a caller without a goggles-off line (only the receive tab has one)."""


def reach_service_mode(deps, adb, events):
    """Goggles on USB -> temporary service mode (ADB), the Mac launcher's own way: the tinkerglass guard
    first, silent goggles are asked again, a program that holds them is waited for, another model is
    refused. Returns the detect() result or None (service mode was on already)."""
    service_mode = deps.service_mode
    busy = service_mode.BusyWait(events.log, events.state, deps.sleep)

    def found(info):
        events.emit('device', model=info.get('model'), firmware=info.get('firmware'),
                    device_id=info.get('device_id'))

    try:
        return service_mode.reach(adb, lambda: wait_for_goggles(deps, events, busy), events.log,
                                  on_state=events.state, on_device=found, sleep=deps.sleep, clock=deps.clock,
                                  usb=deps.goggles_usb, guard=deps.tinkerglass_guard,
                                  on_silent=getattr(events, 'silent', None) or _no_silent)
    except service_mode.Refused as e:
        raise Fatal(e.code, str(e)) from None
    except deps.device_profiles.TwoGoggles as e:       # adb sees two Goggles 3
        raise Fatal('two_goggles', '%s. Connect only one.' % e) from e


def _flow_line(deps, events, line, counter):
    """Lane 182-b006: True for the sender's 3 s counters line and its cause line, handled here. Never progress (no
    `shown` counter; deadman.FLOW_LINES says the same), never a stats event, not in the stats lines' one-in-N count.
    The counters line reaches the log once in FLOW_LOG_EVERY_S, the cause line always (at most one a minute)."""
    if not line.startswith((FLOW_PREFIX, LOW_RATE_PREFIX)):
        return False
    if line.startswith(LOW_RATE_PREFIX):
        events.log(line)
        return True
    now = deps.clock()
    if counter.get('flow_t') is None or now - counter['flow_t'] >= FLOW_LOG_EVERY_S:
        counter['flow_t'] = now
        events.log(line)
    return True


def _wire_callbacks(deps, adb, args, events, stop_once):
    import foreign_mods          # lane 190: other programs' mods on the goggles, looked for beside the picture
    counter, mods = {'n': 0}, foreign_mods.new_memo()

    def on_stats(line):
        if _flow_line(deps, events, line, counter):
            return
        if deps.deadman.stats_progress(line):       # a picture that stands still is not progress (#76)
            deps.deadman.progress()
        counter['n'] += 1
        numbers = parse_stats(line)
        if numbers:
            events.emit('stats', text=line, **numbers)
        if not numbers or counter['n'] % STATS_LOG_EVERY == 1:
            events.log(line)

    def on_picture(capture, encoder, fps, stats):
        events.emit('picture', capture=capture, encoder=encoder, fps=fps, shown=stats.get('shown', 0))
        events.state('streaming')
        foreign_mods.beside(adb, events.warn, events.log, mods)     # its own thread; read-only; never stops anything

    args.on_stats = on_stats
    args.on_picture = on_picture
    args.on_goggles_log = lambda line: events.log('[goggles] ' + line)
    args.on_progress = deps.deadman.progress
    args.on_stop = stop_once
    args.health_probe = lambda: deps.deploy.read_health(adb)


def make_stop_once(deps, adb, events):
    """The checked stop of upstream (contract 3). Does nothing when nothing of ours runs."""
    def stop_once():
        session = deps.deploy.SESSION
        if session.get('receiver_started') or session.get('selinux_wrote') or session.get('unrestorable'):
            deps.shield()       # also when the sender calls this hook itself (args.on_stop)
            events.state('stopping')
            deps.service_mode.tie_before_stop(adb)
            deps.deploy.stop_receiver(adb, log=events.log, warn=events.warn)
    return stop_once


WINDOW_CLOSED_TEXT = 'The window you chose was closed. Choose another one and start again.'

LOST_TEXT = ('The connection to the goggles ended (%s). For the picture again: connect the goggles, switch '
             'them on and start again.')


def _tg_refused(deploy):
    """171 coexist (rule L): this backend never takes the analog lock L, so on goggles with tinkerglass' Analog FPV
    deploy's (and uninstall's) coexist_gate refuses B6n before any write (TgRefused, a RuntimeError). () when the
    deploy module has none."""
    return getattr(deploy, 'TgRefused', ())


def _deploy(deps, adb, events):
    """Install and start the receiver. Every failure ends the session; none of them is tried again."""
    deploy = deps.deploy
    events.state('deploying')
    try:
        deploy.deploy(adb, log=deps.deadman.marking(events.log), warn=events.warn)
    except deploy.SelinuxWriteMismatch as e:     # no second /dev/mem write
        raise Fatal('deploy_safety_stop', 'Setting up the receiver stopped for safety: %s' % e) from e
    except deploy.TmpRefused as e:
        raise Fatal('deploy_refused', 'Setting up the receiver stopped: %s' % e) from e
    except _tg_refused(deploy) as e:    # before RuntimeError: its own text, never "Setting up ... failed"
        raise Fatal('tinkerglass', str(e)) from e
    except (RuntimeError, SystemExit) as e:
        if not adb.find_goggles():
            raise Fatal('goggles_lost', LOST_TEXT % 'they went away while the receiver was being set up') from e
        raise Fatal('deploy_failed', 'Setting up the receiver in the goggles failed: %s' % (e,)) from e


def stream_session(deps, adb, args, events):
    """One session: service mode, a new install of the receiver, the picture.

    Stop, a lost connection (cable, power, the receiver gone) and the chosen window being closed all end it, with the checked stop in
    run_stream; the next start installs the receiver anew. So does mac/goggles_link_mac.py. Waiting for
    the goggles inside the same run is gone on purpose: the sender has called the stop hook by then, so
    interrupts are shielded and the Stop button would do nothing."""
    reach_service_mode(deps, adb, events)
    _deploy(deps, adb, events)
    events.state('starting_stream')
    deps.deadman.reset_stats_progress()

    def log(text=''):
        if gl_capture.says_window_closed(text):
            # The sender would start the capture three times more and then try the next encoder.
            raise Fatal('window_closed', WINDOW_CLOSED_TEXT)
        if not deps.deadman.in_picture_retry():     # as the Windows launcher's say(): quiet steps log a line
            deps.deadman.progress()
        events.log(text)

    sender = deps.eyepiece_pc
    try:
        return sender.run(args, log=log)
    except sender.GogglesLost as e:
        raise Fatal('goggles_lost', LOST_TEXT % (getattr(e, 'cause', None) or e or 'connection closed')) from e
    except sender.PictureStopped as e:              # measured: the goggles stopped showing frames
        raise Fatal('picture_stopped', str(e)) from e
    except sender.StreamError as e:
        raise Fatal('encode_failed', str(e)) from e


def run_stream(deps, adb, options, events):
    """The whole streaming session. The checked stop runs on every way out."""
    args = checked_sender_args(deps, options)
    stop_once = make_stop_once(deps, adb, events)
    _wire_callbacks(deps, adb, args, events, stop_once)
    try:
        return stream_session(deps, adb, args, events)
    finally:
        deps.shield()       # nothing interrupts the stop below
        stop_once()
        events.state('stopped')


def run_uninstall(deps, adb, events):
    """Remove the receiver files from the goggles (upstream --uninstall)."""
    reach_service_mode(deps, adb, events)
    events.state('uninstalling')
    # Uninstall writes to the goggles and ends with the same stop as a stream; it takes under a
    # minute and is not interruptible from the app (a half-done removal helps nobody).
    deps.shield()
    try:
        deps.deploy.uninstall(adb, log=deps.deadman.marking(events.log))
    except deps.deploy.SelinuxWriteMismatch as e:
        raise Fatal('deploy_safety_stop', 'Uninstall stopped for safety: %s' % e) from e
    except deps.deploy.TmpRefused as e:
        raise Fatal('uninstall_failed', deps.deploy.UNINSTALL_TMP_REFUSED_TEXT.format(summary=e.summary)) from e
    except _tg_refused(deps.deploy) as e:      # rule L: B6n, nothing removed and nothing written
        raise Fatal('tinkerglass', str(e)) from e
    except (RuntimeError, SystemExit) as e:     # UninstallFailed, VendorRefused, a failed upload: not "Setup failed"
        raise Fatal('uninstall_failed', str(getattr(e, 'code', None) or e)) from e
    events.state('done')


def run_detect(deps, events):
    """Read-only: is it DJI Goggles 3, which firmware. Changes nothing on the goggles."""
    try:
        goggles = _open_goggles(deps)
        if deps.tinkerglass_guard.present(goggles, log=events.log):
            raise Fatal('tinkerglass', deps.tinkerglass_guard.GUARD_TEXT)
        info = dict(model=None, firmware=None, device_id=None) if goggles.adb_mode else goggles.detect()
    except deps.goggles_usb.NotConnected:
        events.emit('device', connected=False)
        return
    except deps.goggles_usb.UsbBusy as e:
        raise Fatal('usb_busy', deps.service_mode.BUSY_END_TEXT) from e
    if info.get('refused') and info.get('device_id') == 'zv300':
        raise Fatal('n3_on_mac', deps.device_profiles.N3_MAC_TEXT)
    if info.get('refused'):
        raise Fatal('not_goggles3', 'This is not a DJI Goggles 3 (%s): %s' % (info.get('model'), info.get('why')))
    events.emit('device', connected=True, service_mode=bool(goggles.adb_mode), model=info.get('model'),
                firmware=info.get('firmware'), device_id=info.get('device_id'))
