"""The analog runner: one verb of a checked menu-cli/1 package at a time, in this program's own hidden mode (1.7.1 spec
A0 "Runner", lane 171-analog update 13.12).

Parent side (`Runner`): the program's own exe is started as `--analog-run <package dir> <verb> <CLI options>` with no
window (CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB), stdin closed, stdout and stderr into
`run.log` of the run folder (never a pipe: the run never depends on this window reading it). Every verb gets `--json
--adb <copy of the bundled adb> --out <run folder> --expect-device <serial> --expect-incremental <build> --label <run
id> --no-service-mode` and env ANALOG_LOCK; `--accept-risk` only when the caller says the consent box was ticked, never
for `status`. Before a spawn the runner asks `adb devices` (a callable given by the read path): no expected device,
nothing is started (the CLI must never start a second Goggles Link to raise service mode).

One run at a time, never ended by force: no signal, no timeout that ends a run, no second process to stop one. A
run's end is its own exit. Stop of a Try: `stop.request` is written into its run folder (a package that polls it ends
by itself) and `end` starts only after `try` exited. A run that takes 10 minutes gets one "still working" event.
Write verbs (install, remove, boot-on, boot-off, usb-off, usb-on) hold SetThreadExecutionState(ES_CONTINUOUS |
ES_SYSTEM_REQUIRED) and the window's shutdown block until they end. Window close: during a `try` one Stop, then it
waits; during a write verb no Stop, it waits.

While the goggles must stay on (lane 1103, package v0.8.0 and later): three lines of `run.log`, `HH:MM:SS <text>`, say when the
package writes to the goggles' system memory (`stay_line`). From KEEP THE GOGGLES ON until OVER or NOT SURE THAT IT IS OVER
a Stop waits (its `stop.request` is written after it), the PC does not go to sleep, and the window shows a message
(event `stay`). A run that ends in between counts as NOT SURE. A package without these lines changes nothing.

Journal: `{pid, create_time, verb, run_dir}` while a run's process lives. While it is live the program skips every
`adb kill-server` (`shramko_goggles_link._stop_bundled_adb`, also on the window's exit path) and a restarted program
says "An analog step is still running".

Restored (spec A0): exit 0; the last stdout line is JSON with this contract, protocol and verb; `ok` true; `state` in
the verb's expected set (end, remove: not installed; boot-off: not started at power-on); "NOT FULLY RESTORED" nowhere;
and an immediate `status --json` agrees. Anything else is "not restored". A `result.wrote` path outside the entry's
`writes` gives "not as declared".

Child side (`hidden_main`): `sys.path` = the package folder + the standard library only, no bytecode written, the
working folder is the run folder; the CLI runs as `__main__`; its last stdout line and exit code go to
`runner-done.json` in the run folder, whatever the parent does meanwhile.
"""
from __future__ import annotations

import collections
import ctypes
import hashlib
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
from pathlib import Path

from gui import analog_channel as ch

CONTRACT = 1
PROTOCOL = 'menu-cli/1'
HIDDEN_FLAG = '--analog-run'
ENTRY_NAME = 'analog_cli.py'
VERBS = ('status', 'try', 'end', 'install', 'remove', 'boot-on', 'boot-off', 'usb-off', 'usb-on')
WRITE_VERBS = frozenset(('install', 'remove', 'boot-on', 'boot-off', 'usb-off', 'usb-on'))
RESTORE_VERBS = frozenset(('end', 'remove', 'boot-off'))
STATES = ('not_installed', 'temporary_until_power_off', 'on_at_power_on', 'installed_not_at_power_on', 'turned_off',
          'paused_after_failed_starts', 'firmware_changed', 'leftovers')
INSTALLED_STATES = ('on_at_power_on', 'installed_not_at_power_on', 'turned_off', 'paused_after_failed_starts')
EXPECTED_STATES = {
    'status': STATES,
    'try': ('temporary_until_power_off',),
    'end': ('not_installed',),
    'install': ('on_at_power_on',),
    'remove': ('not_installed',),
    'boot-on': ('on_at_power_on',),
    'boot-off': ('installed_not_at_power_on', 'turned_off'),
    'usb-off': INSTALLED_STATES,
    'usb-on': INSTALLED_STATES,
}
NOT_FULLY = 'NOT FULLY RESTORED'
RUN_LOG = 'run.log'
DONE_MARKER = 'runner-done.json'
STOP_FILE = 'stop.request'
STILL_WORKING_S = 600
SPAWN_GRACE_S = 120                 # a journal without a pid (cut between its write and the spawn) counts this long
MAX_FINAL_LINE = 64 * 1024
LOG_TAIL_LINES = 200
LOCK_NAME = 'shramko-analog-goggles.lock'   # the CLI's own default name (contract), so a run by hand shares it

STAY_ON, STAY_UNSURE, STAY_OVER = 'on', 'unsure', 'over'
_STAY = re.compile(r'\d{2}:\d{2}:\d{2}\s+(KEEP THE GOGGLES ON|NOT SURE THAT IT IS OVER|OVER)\b')
_STAYS = {'KEEP THE GOGGLES ON': STAY_ON, 'NOT SURE THAT IT IS OVER': STAY_UNSURE, 'OVER': STAY_OVER}

_LABEL = re.compile(r'[A-Za-z0-9._-]{1,40}\Z')
# the CLI's own patterns (menu-cli/1 at zip 570d9d16, analog_cli.py SERIAL_RE / INCREMENTAL_RE and --label): a value
# outside them is exit 64 there, so nothing outside them is ever passed (analog release 13.12, CLI changes 1 and 7)
_SERIAL = re.compile(r'[A-Za-z0-9._:][A-Za-z0-9._:-]{0,63}\Z')
_INCREMENTAL = re.compile(r'[0-9]{1,12}\Z')
USAGE_RC = 64                       # menu-cli/1: the arguments were refused before anything ran
_ADB_VERSION = re.compile(r'[0-9][0-9A-Za-z.+-]{0,39}\Z')

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_BREAKAWAY_FROM_JOB = 0x01000000
SPAWN_FLAGS = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
_STILL_ACTIVE = 259
_DROP_ENV = frozenset(('PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP', 'PYTHONUSERBASE', 'PYTHONINSPECT',
                       'PYTHONEXECUTABLE', 'PYTHONPLATLIBDIR', 'PYTHONSAFEPATH', 'PYTHONBREAKPOINT', 'PYTHONCASEOK',
                       'PYTHONWARNINGS', '_MEIPASS2'))


class RunError(ValueError):
    """Bad arguments for a run: nothing was started."""


class Busy(RuntimeError):
    """An analog step is still running (here or in another window): nothing was started."""


# -- paths -------------------------------------------------------------------------------------------------------------
def default_base():
    root = os.environ.get('LOCALAPPDATA') or str(Path.home())
    return Path(root) / 'ShramkoGogglesLink' / 'analog'


def default_lock_path():
    """171 coexist rule L: one function with the launcher's lock L, in the analog CLI's order (ANALOG_LOCK, TMP,
    TEMP), so the runner passes its child the path the launcher locks."""
    import tg_coexist           # orchestrator/: on sys.path in the launcher and the window, a top-level module in the build
    return tg_coexist.lock_path()


def sweep_lock(path, alive=None):
    """B-124: the package's command line refuses for good on a marker without a readable line, so one a run left
    behind is cleared before it starts. A live program's marker stays as it is."""
    import tg_coexist
    tg_coexist.AnalogLock(path, alive=alive).sweep()


def program_command():
    """The start of the child's command line: this program's own exe in the hidden mode, or (from a checkout) this
    Python with the launcher. Tests give their own fake program instead."""
    if getattr(sys, 'frozen', False):
        return [sys.executable, HIDDEN_FLAG]
    return [sys.executable, '-X', 'utf8', str(Path(__file__).resolve().parents[1] / 'shramko_goggles_link.py'),
            HIDDEN_FLAG]


def _inside(path, root):
    try:
        Path(os.path.abspath(path)).relative_to(os.path.abspath(root))
        return True
    except ValueError:
        return False


def _norm(p):
    return os.path.normcase(os.path.abspath(p))


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 16), b''):
            h.update(block)
    return h.hexdigest()


def _keep_exec(s, d):
    """POSIX: `d`, a copy of the bundled `s`, runs when `s` runs. shutil.copyfile gives a new file the umask's mode, so
    without this the copy had no execute bit and on macOS every verb ended "adb does not run". A copy that is already
    there with the right bytes but without the bit (left by the old code) gets it now too. Windows: nothing, a file
    there has no execute permission."""
    if os.name != 'nt' and not os.access(d, os.X_OK):
        shutil.copymode(s, d)


def adb_copy(bundled_adb, version, data_dir=None):
    """The adb every verb gets as `--adb`: a copy of the bundled adb (and its Adb*.dll) in `<data>/tools/adb-<version>`,
    because the bundled one lives in this exe's temp folder, which goes when the program exits. Copied again when a
    file differs (sha256); each file lands by temp name and rename, with the execute permission (`_keep_exec`), which
    a copy the old code left without it gets too."""
    if not isinstance(version, str) or not _ADB_VERSION.match(version):
        raise RunError('adb version %r is not a plain version' % (version,))
    src = Path(bundled_adb)
    if not src.is_file():
        raise RunError('the bundled adb is missing: %s' % src)
    data = Path(data_dir) if data_dir is not None else default_base().parent
    dst = data / 'tools' / ('adb-' + version)
    dst.mkdir(parents=True, exist_ok=True)
    names = [src.name] + sorted(p.name for p in src.parent.iterdir()
                                if p.is_file() and p.name.lower().startswith('adb') and p.suffix.lower() == '.dll')
    for name in names:
        s, d = src.parent / name, dst / name
        if d.is_file() and _sha256(d) == _sha256(s):
            _keep_exec(s, d)               # the copy of the old code: the right bytes, no execute bit
            continue
        tmp = d.with_name(name + '.tmp')
        shutil.copyfile(s, tmp)
        _keep_exec(s, tmp)
        os.replace(tmp, d)
    return dst / src.name


def child_env(lock_path, base=None):
    """The child's environment: no Python settings of the user, no bytecode, unbuffered UTF-8 output, a fresh
    unpack of the onefile exe (PyInstaller), and the analog lock."""
    env = {k: v for k, v in (os.environ if base is None else base).items()
           if k.upper() not in _DROP_ENV and not k.upper().startswith('_PYI_')}
    env.update({'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1', 'PYTHONIOENCODING': 'utf-8',
                'PYTHONNOUSERSITE': '1', 'PYINSTALLER_RESET_ENVIRONMENT': '1', 'ANALOG_LOCK': str(lock_path)})
    return env


# -- the process table (no third-party module) -----------------------------------------------------------------------
def process_start_time(pid):
    """A number that names the process `pid` while it lives (its creation time), or None when no such process runs.
    A reused pid gives another number."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    if pid <= 0:
        return None
    if sys.platform == 'darwin':
        return _ps_start_time(pid)          # macOS has no /proc (lane 181-mac-analog)
    if os.name == 'nt':
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
        k32.GetProcessTimes.argtypes = (ctypes.c_void_p,) + (ctypes.POINTER(ctypes.c_ulonglong),) * 4
        k32.GetExitCodeProcess.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))
        k32.CloseHandle.argtypes = (ctypes.c_void_p,)
        h = k32.OpenProcess(0x1000, 0, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            created, exited, kern, user = (ctypes.c_ulonglong() for _ in range(4))
            code = ctypes.c_uint32()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != _STILL_ACTIVE:
                return None
            if not k32.GetProcessTimes(h, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kern),
                                       ctypes.byref(user)):
                return None
            return int(created.value)
        finally:
            k32.CloseHandle(h)
    try:
        stat = Path('/proc/%d/stat' % pid).read_text(encoding='ascii', errors='replace')
        return int(stat.rsplit(')', 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def process_names(run=None):
    """POSIX: the command name of every process (`ps -axo comm=`, read only), [] when ps cannot be read. The Mac
    panel looks for DJI Assistant 2 in it (mac-app/backend/gl_analog.py mac_assistant)."""
    run = run or subprocess.run
    try:
        r = run(['/bin/ps', '-axo', 'comm='], capture_output=True, text=True, timeout=10,
                env={'LC_ALL': 'C', 'PATH': '/bin:/usr/bin'})
    except (OSError, subprocess.SubprocessError):
        return []
    return [line.strip() for line in (r.stdout or '').splitlines() if line.strip()]


def _ps_start_time(pid, run=None):
    """macOS: the start time `ps` reports for `pid`, in seconds since the epoch (C locale), or None when no such
    process runs. Without it a run of the Mac panel would never count as live (journal, lock L, kill-server rule)."""
    run = run or subprocess.run
    try:
        r = run(['/bin/ps', '-o', 'lstart=', '-p', str(int(pid))], capture_output=True, text=True, timeout=10,
                env={'LC_ALL': 'C', 'PATH': '/bin:/usr/bin'})
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    text = ' '.join((r.stdout or '').split())
    if r.returncode != 0 or not text:
        return None
    try:
        return int(time.mktime(time.strptime(text, '%a %b %d %H:%M:%S %Y')))
    except (ValueError, OverflowError):
        return None


def _write_atomic(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('%s.%s.tmp' % (path.name, uuid.uuid4().hex[:8]))
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    for attempt in range(40):       # Windows: a reader of the old file (the panel, the launcher's exit) blocks a rename
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 39:
                raise
            time.sleep(0.025)


class Journal:
    """`journal.json` while a run's process lives: {pid, create_time, verb, run_dir, label, started}."""

    def __init__(self, path, start_time=None):
        self.path = Path(path)
        self._start_time = start_time or process_start_time

    def write(self, rec):
        _write_atomic(self.path, json.dumps(rec, sort_keys=True))

    def read(self):
        try:
            rec = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None
        return rec if isinstance(rec, dict) else None

    def clear(self):
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass

    def live(self, now=None):
        """The record while its run lives, else None. No pid yet (a cut between the journal and the spawn): live for
        SPAWN_GRACE_S unless the run already left its done marker."""
        rec = self.read()
        if rec is None:
            return None
        pid = rec.get('pid')
        if pid is None:
            run_dir = rec.get('run_dir')
            if isinstance(run_dir, str) and (Path(run_dir) / DONE_MARKER).is_file():
                return None
            started = rec.get('started')
            now = time.time() if now is None else now
            return rec if isinstance(started, (int, float)) and 0 <= now - started < SPAWN_GRACE_S else None
        created = self._start_time(pid)
        if created is None:
            return None
        return rec if rec.get('create_time') in (None, created) else None


def journal_live(base=None):
    """The live run of this PC (any window), or None: the launcher's exit path asks this before `adb kill-server`."""
    return Journal(Path(base or default_base()) / 'journal.json').live()


# -- sleep and shutdown block of write verbs -------------------------------------------------------------------------
class PowerBlock:
    """SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) set and reset by the thread that waits for a write
    verb (the state belongs to that thread), and ShutdownBlockReasonCreate/Destroy through the window's own hooks
    (Windows takes them only from the thread that made the window)."""

    def __init__(self, kernel32=None, shutdown_create=None, shutdown_destroy=None):
        self._k32 = kernel32
        self.shutdown_create = shutdown_create
        self.shutdown_destroy = shutdown_destroy

    def _kernel32(self):
        if self._k32 is None and os.name == 'nt':
            k = ctypes.WinDLL('kernel32')
            k.SetThreadExecutionState.restype = ctypes.c_uint32
            k.SetThreadExecutionState.argtypes = (ctypes.c_uint32,)
            self._k32 = k
        return self._k32

    def begin(self, reason):
        k = self._kernel32()
        if k is not None:
            k.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        if self.shutdown_create is not None:
            try:
                self.shutdown_create(reason)
            except Exception:  # noqa: BLE001 - the sleep block above still holds
                pass

    def end(self):
        k = self._kernel32()
        if k is not None:
            k.SetThreadExecutionState(ES_CONTINUOUS)
        if self.shutdown_destroy is not None:
            try:
                self.shutdown_destroy()
            except Exception:  # noqa: BLE001
                pass


# -- what a run said ---------------------------------------------------------------------------------------------------
def _unique(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError('duplicate key %r' % k)
        d[k] = v
    return d


def _no_constant(name):
    raise ValueError('%s is not JSON' % name)


def serial_ok(serial):
    """True when `serial` is an adb serial the CLI takes for --expect-device / --serial."""
    return isinstance(serial, str) and bool(_SERIAL.match(serial))


def parse_final(line):
    """The CLI's last stdout line as a dict, or None (not one strict JSON object)."""
    if not isinstance(line, str) or not line.strip() or len(line) > MAX_FINAL_LINE:
        return None
    try:
        doc = json.loads(line.strip(), object_pairs_hook=_unique, parse_constant=_no_constant)
    except ValueError:
        return None
    return doc if isinstance(doc, dict) else None


def _speaks(final, verb):
    return (isinstance(final, dict) and final.get('contract') == CONTRACT and final.get('protocol') == PROTOCOL
            and final.get('verb') == verb)


def _not_fully(final, log_text=''):
    texts = [log_text or '']
    if isinstance(final, dict):
        texts += [final.get('text'), final.get('code'), json.dumps(final.get('result'))]
    return any(isinstance(t, str) and NOT_FULLY in t for t in texts)


def judge(verb, rc, final, *, writes=None, log_text='', model=None):
    """(outcome, code) of one verb from its exit code, its final JSON and its log. Outcomes: 'done', 'restored' (the
    verb's own answer only: the caller still needs status_agrees), 'not_restored', 'not_as_declared', 'needs_risk',
    'refused', 'failed'. `model`: 1.8.1, the product of N3 / Goggles 2 goggles the run was on (None: Goggles 3, as
    before); review 39 H1/M3: then the write check always runs (writes None = nothing declared, any reported write
    fails) against that model's own rule (analog_channel.model_write_allowed)."""
    speaks = _speaks(final, verb)
    code = final.get('code') if speaks and isinstance(final.get('code'), str) else None
    if rc == USAGE_RC:
        # exit 64 (usage): the CLI took none of it and ran nothing; a refusal, never "failed on the goggles"
        return ('not_restored' if verb in RESTORE_VERBS else 'refused'), 'usage'
    if model is not None and writes is None:
        writes = []
    if speaks and writes is not None:
        result = final.get('result')
        wrote = result.get('wrote') if isinstance(result, dict) else None
        allowed = ch.write_allowed if model is None else (lambda p: ch.model_write_allowed(p, model))
        if not ch.wrote_as_declared(list(writes), wrote, allowed):
            return 'not_as_declared', code
    good = (rc == 0 and speaks and final.get('ok') is True and final.get('state') in EXPECTED_STATES[verb]
            and not _not_fully(final, log_text))
    if verb in RESTORE_VERBS:
        if good and verb != 'boot-off' and final.get('stock_now') is False and final.get('needs_power_cycle') is False:
            good = False        # something of ours stays and a power cycle will not clear it
        return ('restored' if good else 'not_restored'), code
    if good:
        return 'done', code
    if rc == 2:
        return 'needs_risk', code
    if rc == 3:
        return 'refused', code
    return 'failed', code


def status_agrees(verb, rc, final, log_text=''):
    """The immediate `status --json` after a restore verb agrees: a clean status answer whose state is in the
    verb's expected set."""
    return (rc == 0 and _speaks(final, 'status') and final.get('ok') is True
            and final.get('state') in EXPECTED_STATES[verb] and not _not_fully(final, log_text))


def stay_line(line):
    """STAY_ON, STAY_UNSURE or STAY_OVER when this log line is one of the package's three, else None."""
    m = _STAY.match(line)
    return _STAYS[m.group(1)] if m else None


def stay_in(text):
    """What the last of the three lines in a log says, None when it has none."""
    return next((s for s in map(stay_line, reversed(text.splitlines())) if s), None)


def log_text(run_dir):
    """The end of a run's log (also of a run that another window of this program left), '' when it cannot be read."""
    try:
        return _tail_text(Path(run_dir) / RUN_LOG)
    except OSError:
        return ''


# -- one run -------------------------------------------------------------------------------------------------------------
class Run:
    """One verb's run: its folder, process, lines, answer and outcome. `done` is set when the verb and what it chained
    (the status after a restore verb, the `end` after a stopped `try`) finished."""

    def __init__(self, verb, params, run_dir):
        self.verb = verb
        self.params = params
        self.label = params['label']
        self.run_dir = Path(run_dir)
        self.pid = None
        self.rc = None
        self.final = None
        self.outcome = None
        self.code = None
        self.status = None              # the Run of the immediate status after a restore verb
        self.stop_run = None            # the `end` a Stop started after this try
        self.spawned = False
        self.stop_requested = False
        self.still_working = False
        self.reader_broken = False
        self.stay = None                # what the package's last STAY line said
        self._stop_waits = False        # a Stop pressed while the goggles must stay on: written after it
        self._holds_power = False
        self.lines = collections.deque(maxlen=LOG_TAIL_LINES)
        self.done = threading.Event()
        self._started = threading.Event()
        self._closed = False            # a try's Stop decision is made
        self._reader = None
        self._partial = b''

    @property
    def write(self):
        return self.verb in WRITE_VERBS

    def wait(self, timeout=None):
        return self.done.wait(timeout)

    def close_reader(self):
        """Closes this window's reading end of run.log (the run itself writes on)."""
        r = self._reader
        if r is not None:
            r.close()


class Runner:
    """Runs one verb at a time (see the module text). `adb_devices()` returns the serials `adb devices` lists (the
    read path gives it); `program` is the start of the child's command line (default: this program's hidden mode)."""

    def __init__(self, base=None, *, adb_devices=None, program=None, lock_path=None, popen=None, start_time=None,
                 power=None, clock=None, sleep=None, on_event=None, poll_s=0.2, still_working_s=STILL_WORKING_S):
        self.base = Path(base) if base is not None else default_base()
        self.runs_dir = self.base / 'runs'
        self.lock_path = Path(lock_path) if lock_path is not None else default_lock_path()
        self.adb_devices = adb_devices
        self.program = list(program) if program is not None else program_command()
        self.journal = Journal(self.base / 'journal.json', start_time)
        self.power = power if power is not None else PowerBlock()
        self.on_event = on_event
        self.poll_s = poll_s
        self.still_working_s = still_working_s
        self._popen = popen or subprocess.Popen
        self._start_time = start_time or process_start_time
        self._clock = clock or time.monotonic
        self._sleep = sleep or time.sleep
        self._lock = threading.Lock()
        self._current = None
        self._session = None            # params of the last try whose session came up and was not ended
        self._idle = threading.Event()
        self._idle.set()

    # public
    def busy(self):
        return not self._idle.is_set()

    @property
    def current(self):
        return self._current

    @property
    def session(self):
        return dict(self._session) if self._session else None

    def start(self, verb, package, *, adb, expect_device, expect_incremental, writes=None, accept_risk=False,
              label=None, model=None):
        """Starts `verb` of `package` (analog_channel.Package, checked just before by PackageStore.prepare) and returns
        its Run once the process is up (or refused). Raises RunError (bad arguments) or Busy; nothing is started then.
        menu-cli/1 has no `--channel` or `--band` (contract 1): nothing here can pass one. `model`: 1.8.1, the product
        of N3 / Goggles 2 goggles (judge's write check by their rule); never passed for a Goggles 3."""
        params = self.params(verb, package, adb=adb, expect_device=expect_device,
                             expect_incremental=expect_incremental, writes=writes, accept_risk=accept_risk,
                             label=label, model=model)
        return self._launch(verb, params)

    @staticmethod
    def params(verb, package, *, adb, expect_device, expect_incremental, writes=None, accept_risk=False, label=None,
               model=None):
        if verb not in VERBS:
            raise RunError('unknown verb %r' % (verb,))
        entry = Path(getattr(package, 'entry', package))
        if entry.name != ENTRY_NAME or not entry.is_absolute() or not entry.is_file():
            raise RunError('the package entry must be an absolute path to %s' % ENTRY_NAME)
        adb = Path(adb)
        if not adb.is_absolute() or not adb.is_file():
            raise RunError('--adb must be an absolute path to an existing adb')
        if not isinstance(expect_device, str) or not _SERIAL.match(expect_device):
            raise RunError('--expect-device needs the serial the read path saw')
        if not isinstance(expect_incremental, str) or not _INCREMENTAL.match(expect_incremental):
            raise RunError('--expect-incremental needs the firmware build the read path saw')
        label = label or 'gl-%s-%s' % (time.strftime('%Y%m%d-%H%M%S'), uuid.uuid4().hex[:6])
        if not _LABEL.match(label):
            raise RunError('--label must be 1-40 of A-Z a-z 0-9 . _ -')
        if writes is not None and not (isinstance(writes, (list, tuple)) and all(isinstance(w, str) for w in writes)):
            raise RunError('writes must be a list of goggles paths')
        if model is not None and not (isinstance(model, str) and ch._DEVICE.match(model)):
            raise RunError('model must be the product the goggles answered')
        p = {'entry': str(entry), 'adb': str(adb), 'expect_device': expect_device,
             'expect_incremental': expect_incremental, 'writes': list(writes) if writes is not None else None,
             'accept_risk': bool(accept_risk) and verb != 'status', 'label': label}
        if model is not None:       # 1.8.1: only on N3 / Goggles 2 runs; a Goggles 3 run's params stay as before
            p['model'] = model
        return p

    def cli_args(self, verb, params, run_dir):
        args = [verb, '--json', '--adb', params['adb'], '--out', str(run_dir), '--expect-device',
                params['expect_device'], '--expect-incremental', params['expect_incremental'], '--label',
                params['label'], '--no-service-mode']
        if params['accept_risk'] and verb != 'status':
            args.append('--accept-risk')
        return args

    def request_stop(self):
        """Stop analog. During a `try`: `stop.request` in its run folder (once) and `end` after `try` exits. With a
        Try session up and nothing running: `end` now (returned). During any other verb: nothing (None)."""
        with self._lock:
            cur = self._current
            if cur is not None and cur.verb == 'try' and not cur._closed:
                if not cur.stop_requested:
                    cur.stop_requested = True
                    # the log itself too: the line may be younger than the last look at it
                    if STAY_ON in (cur.stay, stay_in(self._log_text(cur))):
                        cur._stop_waits = True
                    else:
                        self._write_stop(cur)
                    self._event('stop_requested', cur)
                return cur
            if cur is not None and cur.verb != 'try':
                return None             # a write verb, a status or the Stop's own `end`: nothing more
        if cur is not None:             # a try that just ended without a Stop: its session (if up) is ended next
            self._idle.wait()
        with self._lock:
            if self._current is not None or self._session is None:
                return None
            params = dict(self._session, accept_risk=True)
        try:
            return self._launch('end', params)
        except Busy:
            return None

    def close(self, timeout=None, stop_session=False):
        """The window closes: during a `try` one Stop, then wait; during a write verb no Stop, wait. With
        `stop_session` an up Try session is ended too. True when nothing runs any more."""
        cur = self._current
        if cur is not None and cur.verb == 'try' and not cur.done.is_set():
            self.request_stop()
        elif stop_session and cur is None and self._session is not None:
            self.request_stop()
        return self._idle.wait(timeout)

    # internals
    @staticmethod
    def _write_stop(run):
        try:
            (run.run_dir / STOP_FILE).write_text('stop\n', encoding='ascii')
        except OSError:
            pass

    def _stay(self, run, state, text=None):
        """The package said one of its three lines (or the run ended without the last one). In the thread that waits for
        the run, so the sleep block of a verb that has none of its own (try, end) belongs to it."""
        with self._lock:
            run.stay = state
            if state != STAY_ON and run._stop_waits:
                run._stop_waits = False
                self._write_stop(run)
        if state == STAY_ON and not run.write and not run._holds_power:
            run._holds_power = True
            self.power.begin('Shramko Goggles Link: analog %s is writing to the goggles' % run.verb)
        elif state != STAY_ON and run._holds_power:
            run._holds_power = False
            self.power.end()
        self._event('stay', run, {'state': state, 'text': text})

    def _event(self, kind, run, data=None):
        if self.on_event is not None:
            try:
                self.on_event(kind, run, data)
            except Exception:  # noqa: BLE001 - a broken listener never stops a run
                pass

    def _new_run(self, verb, params):
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        run_dir = self.runs_dir / ('%s-%s-%s' % (params['label'], verb, uuid.uuid4().hex[:4]))
        run_dir.mkdir()
        return Run(verb, params, run_dir)

    def _launch(self, verb, params):
        with self._lock:
            if self._current is not None or not self._idle.is_set():
                raise Busy('an analog step is still running')
            if self.journal.live() is not None:
                raise Busy('an analog step of another window is still running')
            run = self._new_run(verb, params)
            self._current = run
            self._idle.clear()
        t = threading.Thread(target=self._chain, args=(run,), name='analog-run-' + verb)
        t.start()
        run._started.wait()
        return run

    def _chain(self, run):
        try:
            self._execute(run)
            if run.verb == 'try':
                with self._lock:            # one decision: a Stop after this line goes the request_stop way
                    run._closed = True
                    stop = run.stop_requested and run.spawned
                    if not stop and run.outcome == 'done':
                        self._session = dict(run.params)
                if stop:
                    end = self._new_run('end', dict(run.params, accept_risk=True))
                    with self._lock:
                        run.stop_run = end
                        self._current = end
                    try:
                        self._execute(end)
                    finally:
                        end.done.set()
                    if end.outcome == 'restored':
                        self._session = None
            elif run.verb == 'end' and run.outcome == 'restored':
                self._session = None
        except Exception as e:  # noqa: BLE001 - the run's outcome says it; the waiting window must not hang
            run.outcome, run.code = run.outcome or 'failed', run.code or 'runner: %s' % e
        finally:
            run._started.set()
            with self._lock:
                self._current = None
                self._idle.set()
            run.done.set()
            self._event('finished', run)

    def _devices(self):
        if self.adb_devices is None:
            return []
        try:
            return [str(s) for s in self.adb_devices()]
        except Exception:  # noqa: BLE001 - a failed adb read is "no device"
            return []

    def _execute(self, run):
        """One verb, and for a restore verb the status after it."""
        if run.params['expect_device'] not in self._devices():
            run.outcome = 'not_restored' if run.verb in RESTORE_VERBS else 'refused'
            run.code = 'no_device'
            run._started.set()
            self._event('refused', run, 'no_device')
            return
        if run.write:
            self.power.begin('Shramko Goggles Link: analog %s is writing to the goggles' % run.verb)
        try:
            self._spawn_wait(run)
        finally:
            if run.write or run._holds_power:
                self.power.end()
        if not run.spawned:
            run.outcome = 'not_restored' if run.verb in RESTORE_VERBS else 'failed'
            run.code = run.code or 'spawn'
            return
        log_text = self._log_text(run)
        run.outcome, run.code = judge(run.verb, run.rc, run.final, writes=run.params['writes'], log_text=log_text,
                                      model=run.params.get('model'))
        if run.verb in RESTORE_VERBS and run.outcome == 'restored':
            st = self._new_run('status', dict(run.params, accept_risk=False))
            run.status = st
            self._execute(st)
            st.done.set()
            if not (st.spawned and status_agrees(run.verb, st.rc, st.final, self._log_text(st))):
                run.outcome, run.code = 'not_restored', 'status_disagrees'

    def _spawn(self, argv, run_dir):
        sweep_lock(self.lock_path)
        env = child_env(self.lock_path)
        with open(run_dir / RUN_LOG, 'ab') as log:
            kw = dict(stdin=subprocess.DEVNULL, stdout=log, stderr=log, cwd=str(run_dir), env=env, close_fds=True)
            if os.name != 'nt':
                return self._popen(argv, start_new_session=True, **kw)
            try:
                return self._popen(argv, creationflags=SPAWN_FLAGS, **kw)
            except OSError as e:
                if getattr(e, 'winerror', None) != 5:
                    raise
                # this window's job does not allow breakaway: the run still has no window and its own group
                return self._popen(argv, creationflags=SPAWN_FLAGS & ~CREATE_BREAKAWAY_FROM_JOB, **kw)

    def _spawn_wait(self, run):
        p = run.params
        argv = self.program + [str(Path(p['entry']).parent)] + self.cli_args(run.verb, p, run.run_dir)
        rec = {'pid': None, 'create_time': None, 'verb': run.verb, 'run_dir': str(run.run_dir), 'label': run.label,
               'started': time.time()}
        self.journal.write(rec)
        try:
            proc = self._spawn(argv, run.run_dir)
        except (OSError, ValueError) as e:
            self.journal.clear()
            run.code = 'spawn: %s' % e
            run._started.set()
            return
        run.pid, run.spawned = proc.pid, True
        try:
            self.journal.write(dict(rec, pid=proc.pid, create_time=self._start_time(proc.pid)))
        finally:
            run._started.set()
        self._event('started', run)
        t0 = self._clock()
        try:
            run._reader = open(run.run_dir / RUN_LOG, 'rb')
        except OSError:
            run.reader_broken = True
        while True:
            rc = proc.poll()
            self._tail(run)
            if rc is not None:
                break
            if not run.still_working and self._clock() - t0 >= self.still_working_s:
                run.still_working = True
                self._event('still_working', run)
            self._sleep(self.poll_s)
        self._tail(run)
        if run._reader is not None:
            try:
                run._reader.close()
            except (OSError, ValueError):
                pass
        said = stay_in(self._log_text(run)) or run.stay     # the whole end of the log, also when the reader broke
        said = STAY_UNSURE if said == STAY_ON else said     # it ended while the goggles had to stay on
        if said != run.stay:
            self._stay(run, said)
        self.journal.clear()
        run.rc = rc
        run.final = parse_final(self._final_line(run))

    def _tail(self, run):
        if run.reader_broken or run._reader is None:
            return
        try:
            data = run._reader.read(1 << 16)
        except (OSError, ValueError):
            run.reader_broken = True
            return
        if not data:
            return
        parts = (run._partial + data).split(b'\n')
        run._partial = parts.pop()[-MAX_FINAL_LINE:]
        for raw in parts:
            line = raw.decode('utf-8', 'replace').rstrip('\r')
            run.lines.append(line)
            self._event('line', run, line)
            said = stay_line(line)
            if said is not None:
                self._stay(run, said, line[9:].strip())

    @staticmethod
    def _final_line(run):
        try:
            marker = json.loads((run.run_dir / DONE_MARKER).read_text(encoding='utf-8'))
            if isinstance(marker, dict) and isinstance(marker.get('last_stdout'), str):
                return marker['last_stdout']
        except (OSError, ValueError):
            pass
        try:          # no marker (the hidden mode itself broke): the log's last line, stderr mixed in
            lines = [ln for ln in _tail_text(run.run_dir / RUN_LOG).splitlines() if ln.strip()]
            return lines[-1] if lines else None
        except OSError:
            return None

    @staticmethod
    def _log_text(run):
        return log_text(run.run_dir)


def _tail_text(path, cap=1 << 20):
    with open(path, 'rb') as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - cap))
        return f.read().decode('utf-8', 'replace')


# -- the child: `--analog-run <package dir> <verb> <CLI options>` ----------------------------------------------------
class _LastLine:
    """sys.stdout of the hidden mode: writes through to run.log and keeps the last line the CLI printed."""

    def __init__(self, inner):
        self._inner = inner
        self._buf = ''
        self.last = None

    def write(self, s):
        n = self._inner.write(s)
        self._buf += s
        if '\n' in self._buf:
            lines = self._buf.split('\n')
            self._buf = lines.pop()[-MAX_FINAL_LINE:]
            for ln in lines:
                if ln.strip():
                    self.last = ln.strip()
        return n

    def flush(self):
        self._inner.flush()

    def final(self):
        return self._buf.strip() or self.last

    def __getattr__(self, name):
        return getattr(self._inner, name)


def isolated_path(pkg_dir, path=None, *, frozen=None, base_prefix=None, meipass=None):
    """sys.path for the CLI: the package folder first, then only the standard library of this program (the frozen
    exe's own unpack folder; else the base Python's Lib, DLLs and zip), never site-packages, the user's site, the
    working folder or this program's source folder."""
    path = list(sys.path if path is None else path)
    frozen = getattr(sys, 'frozen', False) if frozen is None else frozen
    out = [str(pkg_dir)]
    if frozen:
        root = meipass if meipass is not None else getattr(sys, '_MEIPASS', None)
        keep = [p for p in path if p and root and _inside(p, root)]
    else:
        prefix = base_prefix if base_prefix is not None else sys.base_prefix
        keep = []
        for p in path:
            if not p or not _inside(p, prefix):
                continue
            n = _norm(p)
            name, parent = os.path.basename(n), os.path.basename(os.path.dirname(n))
            if 'site-packages' in n or 'dist-packages' in n or n == _norm(prefix):
                continue
            if n.endswith('.zip') or name in ('lib', 'dlls', 'lib-dynload') or (
                    parent == 'lib' and name.startswith('python')):
                keep.append(p)
    for p in keep:
        if p not in out:
            out.append(p)
    return out


def _opt(args, name):
    for i, a in enumerate(args):
        if a == name and i + 1 < len(args):
            return args[i + 1]
        if a.startswith(name + '='):
            return a[len(name) + 1:]
    return None


def _exit_code(code):
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    print(code, file=sys.stderr)
    return 1


def hidden_main(argv):
    """The program's hidden mode: run one verb of the package's analog_cli.py and leave `runner-done.json` in the run
    folder. 64 (usage) before anything runs when the arguments are not a package folder, a known verb and an absolute
    `--out` outside the package."""
    if len(argv) < 2:
        return 64
    pkg, verb, rest = Path(argv[0]), argv[1], list(argv[2:])
    entry = pkg / ENTRY_NAME
    out = _opt(rest, '--out')
    if (verb not in VERBS or not pkg.is_absolute() or not entry.is_file() or out is None
            or not Path(out).is_absolute() or _inside(out, pkg)):
        return 64
    run_dir = Path(out)
    run_dir.mkdir(parents=True, exist_ok=True)
    for name in ('stdout', 'stderr'):     # a windowed exe can start with no standard streams
        stream = getattr(sys, name)
        if stream is None:
            setattr(sys, name, open(run_dir / RUN_LOG, 'a', encoding='utf-8', errors='replace', buffering=1))
        else:
            try:
                stream.reconfigure(line_buffering=True, errors='replace')
            except (AttributeError, ValueError, OSError):
                pass
    sys.dont_write_bytecode = True
    sys.path[:] = isolated_path(str(pkg))
    sys.argv = [str(entry), verb] + rest
    os.chdir(run_dir)
    inner = sys.stdout
    tee = _LastLine(inner)
    sys.stdout = tee
    rc = 1
    try:
        runpy.run_path(str(entry), run_name='__main__')
        rc = 0
    except SystemExit as e:
        rc = _exit_code(e.code)
    except BaseException:  # noqa: BLE001 - the log gets the trace, the marker the failure
        traceback.print_exc()
        rc = 1
    finally:
        sys.stdout = inner
        for s in (sys.stdout, sys.stderr):
            try:
                s.flush()
            except (AttributeError, ValueError, OSError):
                pass
    _write_atomic(run_dir / DONE_MARKER, json.dumps({'rc': rc, 'last_stdout': tee.final(), 'pid': os.getpid(),
                                                      'ended': time.time()}))
    return rc
