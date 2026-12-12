"""Analog FPV module: start/stop/status/logs for the analog sister project (Shramko Analog FPV Link).

One boundary between Goggles Link and the analog release zip. Nothing of the zip or of the analog
project's source is copied here; the pin file names one release and its SHA-256, and the module refuses
to open or use the zip when the hash does not match.

Four verbs:
    start(consent, reset_confirmed=False)
                    - needs the user's consent; returns when the radio is ready, or refuses with a reason
    stop()          - restores the goggles; safe to call twice
    status()        - read-only: idle | starting | live | restoring | restored | not restored
    logs()          - where the run folder is, and the last lines of summary.txt

Off by default: nothing starts at program start or in the background. The user sees the risk text and
agrees before every live start. The firmware gate stays at 01.00.1400. All changes on the goggles are
volatile: a power cycle returns them to stock.
"""
import subprocess
import threading

from . import pin

interface_version = 1
FIRMWARE = '01.00.1400'

IDLE = 'idle'
STARTING = 'starting'
LIVE = 'live'
RESTORING = 'restoring'
RESTORED = 'restored'
NOT_RESTORED = 'not restored'

STATES = (IDLE, STARTING, LIVE, RESTORING, RESTORED, NOT_RESTORED)


def ok(**values):
    return {'ok': True, **values}


def fail(code, text):
    return {'ok': False, 'error': {'code': str(code), 'text': str(text)}}


class Analog:
    """The analog module boundary. `run` (for tests) replaces subprocess.run."""

    def __init__(self, run=None, zip_path=None):
        self._lock = threading.Lock()
        self._state = IDLE
        self._run_folder = None
        self._last_lines = []
        self._run = run or subprocess.run
        self._zip_path = zip_path
        self._started = threading.Event()
        self._started.set()

    def start(self, consent=False, reset_confirmed=False):
        """Start analog FPV. `consent` must be True (the user accepted the risk text). Returns ok() when the
        radio is ready, or fail(code, reason). Never starts without consent; off by default. A start after
        'not restored' is refused until `reset_confirmed` says the user switched the goggles off and on."""
        with self._lock:
            if self._state not in (IDLE, RESTORED, NOT_RESTORED):
                return fail('busy', 'analog is already %s' % self._state)
            if not consent:
                return fail('consent', 'the user did not accept the risk text')
            if self._state == NOT_RESTORED and not reset_confirmed:
                return fail('not_restored', 'the goggles were not restored: switch them off and on, then confirm')
            if not pin.ok():
                return fail('pin', 'the analog release pin is not set (hash or file missing)')
            if self._zip_path is not None and not pin.verify(self._zip_path):
                return fail('pin', 'the analog zip does not match the pinned SHA-256')
            self._state = STARTING
            self._run_folder = None
            self._last_lines = []
            self._started.clear()
        try:
            result = self._start_live()
        except Exception as e:  # noqa: BLE001 - any start failure ends in a refuse with a reason
            with self._lock:
                self._state = NOT_RESTORED
                self._last_lines = [str(e)]
                self._started.set()
            return fail('start_failed', str(e))
        with self._lock:
            if self._state == STARTING:  # stop() may have asked while the start was still running
                self._state = result.get('state', LIVE)
                self._run_folder = result.get('folder')
                self._last_lines = list(result.get('lines', []))
            state, folder = self._state, self._run_folder
            self._started.set()
        return ok(state=state, folder=folder)

    def _start_live(self):
        """Run the analog start script (with --dry only when injected for tests). Returns {'state', 'folder', 'lines'}."""
        raise NotImplementedError('the live start runs the analog zip scripts; inject run() for tests')

    def stop(self):
        """Restore the goggles to their own state. Safe to call twice; returns ok() with the final state.
        If a start is still running, waits for it to finish (or fail), then restores."""
        with self._lock:
            if self._state in (IDLE, RESTORED):
                return ok(state=self._state)
            started = self._started if self._state == STARTING else None
            self._state = RESTORING
        if started is not None:
            started.wait()
        try:
            self._stop_live()
        except Exception as e:  # noqa: BLE001 - a restore failure is reported, not swallowed
            with self._lock:
                self._state = NOT_RESTORED
                self._last_lines = [str(e)]
            return fail('restore_failed', str(e))
        with self._lock:
            self._state = RESTORED
            self._run_folder = None
            self._last_lines = []
        return ok(state=RESTORED)

    def _stop_live(self):
        """Run the analog stop script. Inject run() for tests."""
        raise NotImplementedError('the live stop runs the analog zip scripts; inject run() for tests')

    def status(self):
        """Read-only: idle | starting | live | restoring | restored | not restored."""
        with self._lock:
            return ok(state=self._state)

    def logs(self):
        """Where the run folder is, and the last lines of summary.txt."""
        with self._lock:
            return ok(folder=self._run_folder, lines=list(self._last_lines))
