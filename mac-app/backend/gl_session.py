"""Session flows of the macOS backend: find the goggles, service mode, deploy, stream, stop, uninstall.

This mirrors what the Windows launcher of Shramko Goggles Link does (``main`` / ``stream_rounds`` in
``shramko_goggles_link.py``), minus all Windows driver work. Every step that touches the goggles is a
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

USB_POLL_S = 1.0
USB_BUSY_POLL_S = 2.0
ADB_WAIT_S = 60
RECONNECT_PAUSE_S = 3.0
SETUP_RETRY_PAUSE_S = 2.0
MAX_SETUP_ROUNDS = 5
STATS_LOG_EVERY = 10          # one stats line in N also goes to the log (as the Windows launcher does)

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
    sleep: Callable[[float], None] = time.sleep
    shield: Callable[[], None] = ignore_interrupts


@dataclass(frozen=True)
class StreamOptions:
    source: str = 'desktop'
    sender_args: tuple = field(default_factory=tuple)   # passed on to the sender as they are
    once: bool = False                                  # end instead of waiting for the goggles to come back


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


def wait_for_goggles(deps, events):
    """Open the goggles over libusb-1.0, waiting until they appear. Ctrl+C / SIGINT ends the wait."""
    usb = deps.goggles_usb
    last_state = None
    while True:
        try:
            return usb.Goggles.open()
        except usb.NotConnected:
            state, pause = 'waiting_usb', USB_POLL_S
        except usb.UsbBusy:
            state, pause = 'usb_busy', USB_BUSY_POLL_S
        except usb.NotGoggles3 as e:
            raise Fatal('not_goggles3', 'The DJI device on USB is not DJI Goggles 3 (%s). '
                        'Nothing was sent to it.' % e) from e
        except deps.device_profiles.TwoGoggles as e:
            raise Fatal('two_goggles', '%s. Connect only one.' % e) from e
        except Exception as e:  # noqa: BLE001 - pyusb raises its own types; classify by name
            if type(e).__name__ == 'NoBackendError':
                raise Fatal('libusb_missing', 'libusb-1.0 was not found on this Mac.') from e
            raise
        if state != last_state:
            events.state(state)
            last_state = state
        deps.sleep(pause)


def reach_service_mode(deps, adb, events):
    """Goggles on USB -> temporary service mode (ADB). Returns the detect() result or None."""
    goggles = wait_for_goggles(deps, events)
    if goggles.adb_mode or adb.online():
        events.log('The goggles are already in service mode.')
        return None
    info = goggles.detect()
    events.emit('device', model=info.get('model'), firmware=info.get('firmware'),
                device_id=info.get('device_id'))
    events.state('enabling_service')
    events.log('Enabling temporary service mode (ends when the goggles are switched off)...')
    if not goggles.enable(log=events.log):
        raise Fatal('service_mode_failed', 'The goggles did not switch to service mode.')
    events.state('waiting_adb')
    for _ in range(ADB_WAIT_S):
        deps.sleep(1)
        if adb.online():
            return info
    raise Fatal('adb_never_online', 'The goggles switched to service mode, but adb never saw them.')


def _wire_callbacks(deps, adb, args, events, stop_once):
    counter = {'n': 0}

    def on_stats(line):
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
            deps.deploy.stop_receiver(adb, log=events.log, warn=events.warn)
    return stop_once


def _deploy(deps, adb, events):
    deploy = deps.deploy
    events.state('deploying')
    try:
        deploy.deploy(adb, log=deps.deadman.marking(events.log), warn=events.warn)
    except deploy.SelinuxWriteMismatch as e:     # never retried: no second /dev/mem write
        raise Fatal('deploy_safety_stop', 'Setting up the receiver stopped for safety: %s' % e) from e


def stream_rounds(deps, adb, args, options, events):
    """Deploy and stream until the user stops; redeploys after the goggles come back."""
    rounds = 0
    while True:
        rounds += 1
        reach_service_mode(deps, adb, events)
        try:
            _deploy(deps, adb, events)
        except (RuntimeError, SystemExit) as e:
            if not adb.find_goggles() and rounds < MAX_SETUP_ROUNDS:
                events.log('The goggles went away during setup. Starting over...')
                deps.sleep(SETUP_RETRY_PAUSE_S)
                continue
            raise Fatal('deploy_failed', 'Setting up the receiver in the goggles failed: %s' % (e,)) from e
        events.state('starting_stream')
        try:
            return deps.eyepiece_pc.run(args, log=events.log)
        except deps.eyepiece_pc.GogglesLost as e:
            events.log('The connection to the goggles ended (%s).' % e)
            if options.once:
                return None
            events.state('reconnecting')
            deps.sleep(RECONNECT_PAUSE_S)
        except deps.eyepiece_pc.StreamError as e:
            raise Fatal('encode_failed', str(e)) from e


def run_stream(deps, adb, options, events):
    """The whole streaming session. The checked stop runs on every way out."""
    args = checked_sender_args(deps, options)
    stop_once = make_stop_once(deps, adb, events)
    _wire_callbacks(deps, adb, args, events, stop_once)
    try:
        return stream_rounds(deps, adb, args, options, events)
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
        deps.deploy.uninstall(adb, log=events.log)
    except deps.deploy.SelinuxWriteMismatch as e:
        raise Fatal('deploy_safety_stop', 'Uninstall stopped for safety: %s' % e) from e
    except deps.deploy.UninstallFailed as e:
        raise Fatal('uninstall_failed', str(e.code if e.code is not None else e)) from e
    events.state('done')


def run_detect(deps, events):
    """Read-only: is it DJI Goggles 3, which firmware. Changes nothing on the goggles."""
    try:
        goggles = deps.goggles_usb.Goggles.open()
    except deps.goggles_usb.NotConnected:
        events.emit('device', connected=False)
        return
    info = dict(model=None, firmware=None, device_id=None) if goggles.adb_mode else goggles.detect()
    events.emit('device', connected=True, service_mode=bool(goggles.adb_mode), model=info.get('model'),
                firmware=info.get('firmware'), device_id=info.get('device_id'))
