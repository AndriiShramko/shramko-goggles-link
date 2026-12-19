#!/usr/bin/env python3
"""macOS backend of Goggles Link for Mac: the process the Swift app starts and listens to.

    gl_backend.py run [--source desktop|test] [--picture fit|fill] [--pan-x 0..1] [--pan-y 0..1]
                      [-- SENDER OPTIONS...]
    gl_backend.py uninstall
    gl_backend.py detect

Output: JSON lines (see gl_events.py). Stop: SIGINT = the checked stop (5-11 s, goggles back to the
DJI screen); SIGTERM / SIGHUP = upstream's quick close handler (one stop request, exit within 3 s,
the watchdog on the goggles finishes).

Paths come from the environment, set by the app:
    GL_UPSTREAM      folder of the Shramko Goggles Link sources (default: this repository; in the app
                     its copy, Contents/Resources/upstream)
    GL_LIBUSB        full path of libusb-1.0.dylib (default: Homebrew locations)
    SHRAMKO_ADB / SHRAMKO_FFMPEG   read by upstream itself

Exit codes: 0 ok, 1 problem (an ``error`` event says which), 3 another copy is running.

Part of Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
"""
import argparse
import os
import signal
import sys
import threading
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import gl_events  # noqa: E402
import gl_journal  # noqa: E402
import gl_capture  # noqa: E402
import gl_picture  # noqa: E402
import gl_session  # noqa: E402

EXIT_OK, EXIT_PROBLEM, EXIT_SECOND_COPY = 0, 1, 3
LIBUSB_CANDIDATES = ('/opt/homebrew/lib/libusb-1.0.dylib', '/usr/local/lib/libusb-1.0.dylib')


def upstream_root():
    return Path(os.environ.get('GL_UPSTREAM') or HERE.parent.parent).resolve()


def add_upstream_to_path(root):
    for sub in ('orchestrator', 'eyepiece-pc'):
        folder = root / sub
        if not folder.is_dir():
            raise gl_session.Fatal('internal', 'upstream sources not found: %s' % folder)
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    # lane 181-mac-analog: the Analog FPV panel is the shared gui/analog.py (package `gui` at the upstream root)
    if (root / 'gui').is_dir() and str(root) not in sys.path:
        sys.path.append(str(root))


def libusb_path(env=None, candidates=LIBUSB_CANDIDATES, exists=os.path.isfile):
    """The libusb-1.0 library to load: GL_LIBUSB first, then Homebrew's places. None = let pyusb look."""
    env = os.environ if env is None else env
    for path in (env.get('GL_LIBUSB'), *candidates):
        if path and exists(path):
            return path
    return None


def prime_libusb(path):
    """Make pyusb use exactly this libusb. pyusb caches its first backend, so later default lookups
    (upstream calls usb.core.find without a backend) get the same one. A Python that is not
    Homebrew's does not find Homebrew's libusb by itself."""
    import usb.backend.libusb1      # also the check that pyusb is installed at all
    if path:
        usb.backend.libusb1.get_backend(find_library=lambda _name: path)


def add_pydeps_to_path(env=None):
    """GL_PYDEPS: the folder that holds pyusb when it ships inside the app instead of site-packages."""
    folder = (os.environ if env is None else env).get('GL_PYDEPS')
    if folder and os.path.isdir(folder) and folder not in sys.path:
        sys.path.insert(0, folder)


def watch_parent(stream, on_gone, start=True):
    """The app keeps our stdin open and never writes to it. When stdin ends, the app is gone
    (quit, crashed, killed): `on_gone` then starts the same checked stop as the Stop button, so
    the goggles are not left showing a frozen picture. Returns the thread."""
    def wait():
        try:
            while stream.read(4096):
                pass
        except (OSError, ValueError):
            pass
        on_gone()
    thread = threading.Thread(target=wait, name='parent-watch', daemon=True)
    if start:
        thread.start()
    return thread


def parent_pipe():
    """Our stdin as an unbuffered file of its own, for the parent watch.

    Not ``sys.stdin.buffer``: a thread blocked in a read on that object holds its lock, and the
    interpreter aborts at exit when it cannot take the lock to close it ("could not acquire lock
    for <_io.BufferedReader name='<stdin>'> at interpreter shutdown")."""
    return os.fdopen(os.dup(sys.stdin.fileno()), 'rb', buffering=0)


def interrupt_self():
    os.kill(os.getpid(), signal.SIGINT)


def load_deps():
    add_pydeps_to_path()
    add_upstream_to_path(upstream_root())
    try:
        prime_libusb(libusb_path())
    except ImportError as e:
        raise gl_session.Fatal('libusb_missing', 'the Python package pyusb is missing (%s)' % e) from e
    import deadman
    import deploy_goggles3
    import device_profiles
    import eyepiece_pc
    import goggles_usb
    import service_mode
    import tinkerglass_guard
    return gl_session.Deps(goggles_usb=goggles_usb, deploy=deploy_goggles3, eyepiece_pc=eyepiece_pc,
                           deadman=deadman, device_profiles=device_profiles, service_mode=service_mode,
                           tinkerglass_guard=tinkerglass_guard)


def take_guard(events):
    """One copy per Mac: a second sender would fight over the goggles (upstream contract 1)."""
    import instance_guard
    guard = instance_guard.acquire(log=events.log)
    if guard is None:
        raise gl_session.Fatal('second_copy', 'Goggles Link is already running on this Mac.')
    return guard


def open_adb(deps):
    try:
        return deps.deploy.Adb(deps.deploy.find_adb())
    except SystemExit as e:
        raise gl_session.Fatal('adb_missing', str(e.code)) from e


def check_ffmpeg(deps):
    try:
        return deps.eyepiece_pc.find_ffmpeg()
    except SystemExit as e:
        raise gl_session.Fatal('ffmpeg_missing', str(e.code)) from e


def parse_cli(argv):
    p = argparse.ArgumentParser(prog='gl_backend', description=__doc__.split('\n')[0])
    p.add_argument('--watch-parent', action='store_true',
                   help='stop cleanly when stdin ends (the app that started this is gone)')
    sub = p.add_subparsers(dest='command', required=True)
    run = sub.add_parser('run', help='deploy the receiver and stream')
    run.add_argument('--source', choices=gl_session.SOURCES, default='desktop')
    run.add_argument('--picture', choices=gl_picture.MODES, default=gl_picture.FIT,
                     help='fit = whole screen with bars, fill = a 16:9 part fills the goggles')
    run.add_argument('--pan-x', type=gl_picture.unit_interval, default=gl_picture.CENTRE,
                     help='which part is shown when something is cut off: 0 left ... 1 right')
    run.add_argument('--pan-y', type=gl_picture.unit_interval, default=gl_picture.CENTRE,
                     help='0 top ... 1 bottom')
    run.add_argument('--capture-helper', default='', metavar='PATH',
                     help="the app's own screen capture (gl-capture); without it ffmpeg grabs the screen")
    run.add_argument('--window', type=gl_capture.window_id, default=None, metavar='ID',
                     help='capture this window instead of a screen (needs --capture-helper)')
    run.add_argument('--show-fps', action='store_true',
                     help='write the rate of sent pictures into the picture (needs --capture-helper)')
    run.add_argument('sender_args', nargs=argparse.REMAINDER, help='after --: options for the sender')
    sub.add_parser('uninstall', help='remove the receiver files from the goggles')
    sub.add_parser('detect', help='read-only: identify the goggles')
    sub.add_parser('analog', help='the Analog FPV panel: one JSON request per line on stdin (gl_analog.py)')
    args = p.parse_args(argv)
    if args.command == 'run' and args.sender_args[:1] == ['--']:
        args.sender_args = args.sender_args[1:]
    return args


def install_capture(args, sender, log, is_usable=gl_capture.is_usable):
    """Choose who grabs the screen: the app's helper when it is there, else ffmpeg."""
    picture = gl_picture.Picture(mode=args.picture, pan_x=args.pan_x, pan_y=args.pan_y)
    if is_usable(args.capture_helper):
        gl_capture.install(sender, gl_capture.Capture(helper=args.capture_helper, window=args.window,
                                                     picture=picture, show_fps=args.show_fps), log)
        return
    if args.show_fps:
        log('Frame rate in the picture needs the built-in capture: not shown.')
    if args.window is not None:
        raise gl_session.Fatal('bad_options',
                               'A window can only be captured by the built-in capture, and its helper '
                               'was not found: %r' % (args.capture_helper,))
    if args.capture_helper:
        log('Capture helper not found (%s): ffmpeg grabs the screen.' % args.capture_helper)
    gl_picture.install(sender, picture, log)


def dispatch(args, events):
    deps = load_deps()
    if args.command == 'detect':
        gl_session.run_detect(deps, events)
        return
    guard = take_guard(events)      # held until the process ends
    if args.command == 'analog':
        # one copy per Mac also between the panel and the PC screen: the PC screen never starts beside analog
        import gl_analog
        gl_analog.run(deps, events)
        del guard
        return
    adb = open_adb(deps)
    deps.deadman.install(adb, active=lambda: deps.deadman.session_active(deps.deploy.SESSION),
                         log=events.log)
    if args.command == 'uninstall':
        gl_session.run_uninstall(deps, adb, events)
    else:
        check_ffmpeg(deps)
        install_capture(args, deps.eyepiece_pc, events.log)
        options = gl_session.StreamOptions(source=args.source, sender_args=tuple(args.sender_args))
        gl_session.run_stream(deps, adb, options, events)
    del guard


def main(argv=None, events=None):
    events = events or gl_events.Emitter(journal=gl_journal.open_journal(gl_journal.journal_path()))
    args = parse_cli(sys.argv[1:] if argv is None else argv)
    events.log('Backend started: %s (pid %d).' % (args.command, os.getpid()))
    events.state('starting')
    # A process started by a parent that ignores SIGINT inherits "ignore", and Python then installs no
    # handler: the Stop button would do nothing. Set it explicitly.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    if args.watch_parent and args.command != 'analog':     # the panel reads stdin itself: its end is the app gone
        watch_parent(parent_pipe(), interrupt_self)
    code = EXIT_OK
    try:
        dispatch(args, events)
    except KeyboardInterrupt:
        events.log('Stopped.')
    except gl_session.Fatal as e:
        events.error(e.code, str(e))
        code = EXIT_SECOND_COPY if e.code == 'second_copy' else EXIT_PROBLEM
    except SystemExit as e:             # upstream refusals (VendorRefused, DistTampered...) carry a text
        if e.code not in (None, 0):
            events.error('deploy_failed' if isinstance(e.code, str) else 'internal', str(e.code))
            code = EXIT_PROBLEM
    except Exception as e:  # noqa: BLE001 - the app must always get an error event, never a silent death
        events.log(traceback.format_exc(), level='warn')
        events.error('internal', '%s: %s' % (type(e).__name__, e))
        code = EXIT_PROBLEM
    events.emit('exit', code=code)
    return code


if __name__ == '__main__':
    sys.exit(main())
