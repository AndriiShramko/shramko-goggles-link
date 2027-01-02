"""Test setup: make orchestrator/ and eyepiece-pc/ importable as flat modules.

Tests use plain asserts; pytest is only the runner (gate G4).
Tests never open USB devices and never call adb against a real device.
"""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _sub in ('orchestrator', 'eyepiece-pc', 'tools/goggles-recv'):
    _p = os.path.join(_ROOT, _sub)
    if _p not in sys.path:
        sys.path.insert(0, _p)


# Lead 22 (CI run 47334490316): a background thread of the program must end inside the test that started it and
# never use the owner's own folders. update-check GETs the feed after 0-30 s of jitter; started by a launcher test
# with the real %LOCALAPPDATA% it outlived that test and its GETs reached the next test's recorded transport.
_NET_THREADS = ('update-check', 'feedback-queue', 'feedback-post', 'version-stats')
_STARTED = []                  # (thread, folder it uses or None)
_REAL_START = threading.Thread.start


def _thread_folder(t):
    """The folder the thread reads and writes: update-check's state file, the queue flush's base."""
    if t.name == 'update-check':
        args = getattr(t, '_args', ())
        return os.path.dirname(str(args[1])) if len(args) > 1 else None
    if t.name == 'feedback-queue':
        base = (getattr(t, '_kwargs', None) or {}).get('base')
        return str(base) if base else os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    if t.name == 'version-stats':     # 169-stats: the settings folder it reads and writes (None = the program's own)
        base = (getattr(t, '_kwargs', None) or {}).get('base')
        if base:
            return str(base)
        # review-38 B1: with base None the thread reads `gui.i18n.settings_path(None)` at run time, which the
        # `_window_language_is_english` fixture has already pointed at tmp_path; ask that function, not %APPDATA%.
        # When it is not redirected it still names the owner's real folder, so the guard keeps failing that case.
        i18n = sys.modules.get('gui.i18n')
        if i18n is not None:
            try:
                return os.path.dirname(str(i18n.settings_path(None)))
            except Exception:  # noqa: BLE001 - fall back to the folder the program would use
                pass
        return os.environ.get('APPDATA') or os.path.expanduser('~')
    return None


def _recording_start(self):
    if self.name in _NET_THREADS:
        _STARTED.append((self, _thread_folder(self)))
    return _REAL_START(self)


threading.Thread.start = _recording_start


# 29.12.2026: a test of our analog package with a made-up adb path ended on the real adb of this PC and installed a
# package on the owner's goggles. In every test a real adb is what it is on a PC without one: a missing file. An "adb"
# that a test wrote itself in the temporary folder still runs. A child process has no such patch: there
# deploy_goggles3.find_adb leaves this PC's own adb out while PYTEST_CURRENT_TEST is set.
_REAL_POPEN_INIT = subprocess.Popen.__init__
_TMP = [os.path.normcase(os.path.realpath(tempfile.gettempdir())) + os.sep]      # and pytest's own folder, below


def is_real_adb(args):
    """True when `args` (a list or a command line) starts an adb that exists outside the temporary folder."""
    first = args
    if isinstance(args, str) and args.split():
        first = args.split('"')[1] if args.lstrip().startswith('"') else args.split()[0]
    if isinstance(first, (list, tuple)):
        first = first[0] if first else ''
    first = os.fsdecode(first) if isinstance(first, (bytes, os.PathLike)) else str(first)
    if os.path.basename(first.replace('\\', '/')).lower() not in ('adb', 'adb.exe'):
        return False
    found = shutil.which(first)
    return found is not None and not os.path.normcase(os.path.realpath(found)).startswith(tuple(_TMP))


def _popen_without_real_adb(self, args, *a, **kw):
    if is_real_adb(args):
        raise FileNotFoundError(2, 'a test never runs the real adb of this PC')
    _REAL_POPEN_INIT(self, args, *a, **kw)


subprocess.Popen.__init__ = _popen_without_real_adb


# 02.01.2027: the sweep of every page call (test_gui_adversary.py) ran the real network step of the Goggles -> PC tab, and
# Windows asked the owner for administrator rights. The program asks in one place, winpnp.run_elevated_exe (verb 'runas',
# ShellExecuteExW); in every test shell32 answers there as after a No, and Windows is not asked. This lies under that
# function, so a fake in its place, or a fake shell32 under it, works as before. A child process has no such patch.
_REAL_DLL_ITEM = ctypes.CDLL.__getitem__


def _shell_execute(*_a, **_k):
    """ShellExecute(Ex)A/W of a test: not started, ERROR_CANCELLED (1223: the person chose No)."""
    ctypes.set_last_error(1223)
    return 0


def _dll_function(self, name):
    if name in ('ShellExecuteExW', 'ShellExecuteExA', 'ShellExecuteW', 'ShellExecuteA'):
        return _shell_execute
    return _REAL_DLL_ITEM(self, name)


ctypes.CDLL.__getitem__ = _dll_function          # dll.Name asks it too (CDLL.__getattr__), and so does ctypes.windll


@pytest.fixture(autouse=True, scope='session')
def _adb_of_a_test_folder_runs(tmp_path_factory):
    _TMP.append(os.path.normcase(os.path.realpath(str(tmp_path_factory.getbasetemp()))) + os.sep)


@pytest.fixture(autouse=True)
def _no_adb_from_the_shell(monkeypatch):
    """SHRAMKO_ADB in the developer's shell names a real adb: it never reaches a test or its child processes."""
    monkeypatch.delenv('SHRAMKO_ADB', raising=False)


@pytest.fixture(autouse=True)
def _no_tg_pipe_tcp_from_the_shell(monkeypatch):
    """TG_PIPE_TCP (a PC Display bridge on 127.0.0.1 for host tests, docs/TINKERGLASS.md) left in the developer's
    shell never reaches a test: the tinkerglass mode's tests set it themselves when they want it."""
    monkeypatch.delenv('TG_PIPE_TCP', raising=False)
    yield


@pytest.fixture(autouse=True)
def _program_threads_end_in_their_test(tmp_path_factory):
    """Every update-check / report thread a test starts is joined at its end (bounded) and used only pytest's own
    temporary folders: a thread left alive or one on the owner's folder fails the test that started it."""
    _STARTED[:] = []
    yield
    started, _STARTED[:] = list(_STARTED), []
    base = os.path.normcase(os.path.abspath(str(tmp_path_factory.getbasetemp())))
    bad = []
    for t, folder in started:
        if folder is not None and not os.path.normcase(os.path.abspath(folder)).startswith(base):
            bad.append('%s used %s (not a test folder)' % (t.name, folder))
        t.join(35)
        if t.is_alive():
            bad.append('%s still running after the test' % t.name)
    assert not bad, bad


@pytest.fixture(autouse=True)
def _program_data_in_tmp(monkeypatch, tmp_path_factory):
    """Lead 39 (17.12.2026): no test reads what the program saved on this PC. The Analog FPV panel's facts
    (panel-state.json: Keep, Try, power cycle; gui/analog_runner.default_base(), deploy_goggles3.analog_seen()), its
    journal, the update and run state live under %LOCALAPPDATA%\\ShramkoGogglesLink (the home folder where it is
    unset), the settings under %APPDATA%. On a PC where the owner pressed Keep, every test of the PC screen got the
    Keep gate ("Analog FPV stays installed on these goggles (Keep)", the P1 pause) while CI passed. Each test gets
    its own empty folders in pytest's temp folder, beside its tmp_path (tests that check tmp_path stays empty keep
    working); a test that sets either variable itself keeps its own."""
    for var in ('LOCALAPPDATA', 'APPDATA'):
        monkeypatch.setenv(var, str(tmp_path_factory.mktemp('env-' + var.lower())))


@pytest.fixture(autouse=True)
def _no_real_deovr_time_watch(monkeypatch):
    """The DeoVR time watcher (gui/goggles.start_deovr_watch) could send a real GET to the site from a test, and our own
    PCs mark their counts with SHRAMKO_GOGGLES_LINK_TEST_PC: neither reaches a test. tests/test_deovr_time.py runs
    deovr_watch itself with a fake session list and a fake send."""
    monkeypatch.delenv('SHRAMKO_GOGGLES_LINK_TEST_PC', raising=False)
    monkeypatch.setattr('gui.goggles.start_deovr_watch', lambda version, before: None)


@pytest.fixture(autouse=True)
def _no_real_sim_cap_note(monkeypatch):
    """Every start of the launcher puts back what a killed --sim-cap run left (the NVIDIA driver, the sims' files):
    a launcher test must not do it for real on the developer's PC. tests/test_simcaps_put_back.py runs it on fakes."""
    launcher = sys.modules.get('shramko_goggles_link')
    if launcher is not None and hasattr(launcher, 'sim_cap_leftover'):
        monkeypatch.setattr(launcher, 'sim_cap_leftover', lambda: None)


@pytest.fixture(autouse=True)
def _no_window_update_check(monkeypatch):
    """Lane gui-andrey: gui/host.main() starts the update check of the window (the console's check_once on the
    owner's %LOCALAPPDATA% state file and the real feed URLs). Window tests that run main() must not: it is off
    here; tests/test_gui_update.py tests it with a temporary state file and a fake opener."""
    host = sys.modules.get('gui.host')
    if host is not None and hasattr(host, 'start_update_check'):
        monkeypatch.setattr(host, 'start_update_check', lambda program, argv: None)
    yield


@pytest.fixture(autouse=True)
def _no_wayland_session(monkeypatch):
    """L5: on Linux the sender stops a Wayland session that would grab the desktop with x11grab (a black picture).
    Tests run as on the CI's Ubuntu without a desktop: no XDG_SESSION_TYPE; tests of that stop set it themselves."""
    monkeypatch.delenv('XDG_SESSION_TYPE', raising=False)


@pytest.fixture(autouse=True)
def _no_deadman_left_from_another_test():
    """deadman.current() is the last Deadman made in the process; a test sees only the one it makes itself."""
    dm = sys.modules.get('deadman')
    if dm is not None and hasattr(dm, '_CURRENT'):
        dm._CURRENT[:] = []
    if dm is not None and hasattr(dm, 'STOPPING'):
        dm.STOPPING.clear()          # fix D6: a test that fired a Deadman (fake exit) must not park the next one
    yield
    dm = sys.modules.get('deadman')
    if dm is not None and hasattr(dm, 'STOPPING'):
        dm.STOPPING.clear()


@pytest.fixture(autouse=True)
def _display_note_in_tmp(tmp_path):
    """web360 L5 (chat 21): the launcher calls eyepiece_pc.display_startup at its start; in tests it reads a note
    under tmp_path (never the owner's %LOCALAPPDATA% note) and runs again in every test."""
    try:
        import eyepiece_pc as ep
    except Exception:  # noqa: BLE001 - a test without the sender's imports
        ep = None
    if ep is None or not hasattr(ep, 'DISPLAY_STATE_PATH'):
        yield
        return
    old = ep.DISPLAY_STATE_PATH, list(ep._DISPLAY_STARTUP), getattr(ep, 'WEB360_OS', None)
    ep.DISPLAY_STATE_PATH = str(tmp_path / 'web360-display-none.json')
    ep._DISPLAY_STARTUP[:] = []
    if old[2] is not None:
        ep.WEB360_OS = True     # t3-ci: the logic of --web360 is tested on every OS; its refusal elsewhere has its own test
    yield
    ep.DISPLAY_STATE_PATH = old[0]
    ep._DISPLAY_STARTUP[:] = old[1]
    if old[2] is not None:
        ep.WEB360_OS = old[2]


@pytest.fixture(autouse=True)
def _no_dji_assistant_by_default(monkeypatch):
    """The launcher and the window look for a running DJI Assistant 2 before anything reaches the goggles, and can
    close it after a yes. No test sees or touches the programs of this PC: by default none runs; the tests of that
    check set it (tests/test_assistant_safety.py)."""
    try:
        import winpnp
    except Exception:  # noqa: BLE001 - a test without orchestrator/ imports
        yield
        return
    real_listing = winpnp.dji_assistant_processes
    real_named = getattr(winpnp, 'dji_named_processes', None)

    def named():
        """Every DJI-named program, any folder (close_dji_assistant, adversary round 4). It follows the test's own
        listing: the real one only where the test put the real check back over its own fake process list."""
        if real_named is not None and winpnp.dji_assistant_processes is real_listing:
            return real_named()
        return [(pid, name) for pid, name, _path in winpnp.dji_assistant_processes()]
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: [])
    monkeypatch.setattr(winpnp, 'dji_named_processes', named, raising=False)
    yield


REAL_BUS_TEXT = 'REAL-USB-BUS-READ: this test read the PC\'s real USB bus (winpnp.usb_nodes); fake it in the test'


@pytest.fixture(autouse=True)
def _no_real_adb_for_the_receive_tab(monkeypatch):
    """The Goggles -> PC tab asks adb at each Start whether goggles in service mode are there (gui/recv/source.py
    find_service_goggles). No test reaches the real adb: by default none are found; a test passes its own fake."""
    try:
        from gui.recv import source
    except Exception:  # noqa: BLE001 - a test without gui/ imports
        return
    monkeypatch.setattr(source, 'find_service_goggles', lambda: None)
    try:
        from gui.recv import api
    except Exception:  # noqa: BLE001
        return

    def _no_real_reach(bus, total_s, cancel=None, silent=None):
        raise AssertionError('a test reached the real service-mode step (gui/recv/api.reach_service)')
    # Start's service-mode step reads the PnP list (normal_goggles) and reaches the goggles: by default none are found
    monkeypatch.setattr(api, 'normal_goggles', lambda: None)
    monkeypatch.setattr(api, 'reach_service', _no_real_reach)


@pytest.fixture(autouse=True)
def _receive_run_log_stays_in_its_test():
    """G8 59c28050 F2a: a Start of the Goggles -> PC tab opens the tab's own run log (gui/recv/runlog.py) in this test's
    %LOCALAPPDATA% and points the launcher's LOG['path'] at it; neither outlives the test."""
    try:
        from gui.recv import runlog
    except Exception:  # noqa: BLE001 - a test without gui/ imports
        yield
        return
    launcher = sys.modules.get('shramko_goggles_link')
    before = launcher.LOG.get('path') if launcher is not None and isinstance(getattr(launcher, 'LOG', None), dict) else None
    runlog._CUR['path'] = None
    yield
    made, runlog._CUR['path'] = runlog._CUR['path'], None
    launcher = sys.modules.get('shramko_goggles_link')
    if made is not None and launcher is not None and isinstance(getattr(launcher, 'LOG', None), dict) \
            and launcher.LOG.get('path') == made:
        launcher.LOG['path'] = before


@pytest.fixture(autouse=True)
def _no_real_usb_bus_read():
    """Review 26 round 2 (R2-1): no test reads this PC's real USB bus. With a real DJI Goggles Integra plugged in,
    Home's Start check (gui/home.py _start_path -> goggles_on_usb -> winpnp.list_goggles -> usb_nodes) refused every
    start of the adversary sweep, so the sweep checked nothing. winpnp.usb_nodes (the one SetupAPI enumeration the
    device listing, the Goggles table and the window's device watch go through) fails the test unless the test fakes
    it (monkeypatch.setattr(winpnp, 'usb_nodes', ...) or a fake listing above it). A call from a thread or one the
    program swallows still fails the test at teardown."""
    try:
        import winpnp
    except Exception:  # noqa: BLE001 - a test without orchestrator/ imports
        yield
        return
    real, calls = winpnp.usb_nodes, []

    def guard(*a, **k):
        import traceback
        calls.append(''.join(traceback.format_stack(limit=6)[:-1]))
        pytest.fail(REAL_BUS_TEXT, pytrace=False)

    winpnp.usb_nodes = guard
    try:
        yield calls
    finally:
        winpnp.usb_nodes = real
    if calls:
        pytest.fail('%s (%d call(s)); first from:\n%s' % (REAL_BUS_TEXT, len(calls), calls[0]), pytrace=False)


@pytest.fixture(autouse=True)
def _window_language_is_english(monkeypatch, tmp_path):
    """u161-i18n (review 28 R1-8, lead): the window's language in tests is English, whatever this PC's Windows UI
    language is and whatever the owner picked in his installed window. The loader's two sources are pinned: the
    Windows UI language reads as unknown and the saved choice comes from a temp folder (a test that sets
    %APPDATA% itself keeps its own folder). A test that wants another language sets it itself (monkeypatch of
    `i18n.current`, `i18n._system`, `stream._language`, or a `lang=` argument)."""
    try:
        from gui import i18n
    except Exception:  # noqa: BLE001 - a test run without the window's package
        yield
        return
    monkeypatch.setattr(i18n, '_system', '')                       # = no Windows language known: English
    real_path, real_env = i18n.settings_path, os.environ.get('APPDATA')

    def settings_path(base=None):
        if base is None and os.environ.get('APPDATA') == real_env:
            base = tmp_path / 'ggl-settings'                        # never the owner's settings.json
        return real_path(base)
    monkeypatch.setattr(i18n, 'settings_path', settings_path)
    stream = sys.modules.get('gui.stream')
    if stream is not None and hasattr(stream, '_LANG'):
        monkeypatch.setattr(stream, '_LANG', [0.0, 'en'])           # no language cached from another test
    yield


@pytest.fixture(autouse=True)
def _report_contact_in_tmp(monkeypatch, tmp_path, _program_data_in_tmp):
    """180-report-email: the e-mail kept for the next report (feedback.contact_path, beside settings.json) is, in a
    test, beside the same temp settings file as the window's (above), never the owner's; a test that sets %APPDATA%
    itself keeps its own folder.

    Train 180 (lead 39): kept beside `_program_data_in_tmp`, not folded into it. That fixture's empty %APPDATA%
    already keeps the console's file off the owner's folder on Windows, but (1) on macOS and Linux
    settings.settings_dir() does not read %APPDATA% (~/Library/Application Support, $XDG_CONFIG_HOME or ~/.config),
    and (2) the console (feedback.contact_path -> settings.settings_path) and the window (i18n.settings_path, sent to
    tmp_path/ggl-settings above) must see one file, as they do in the program. It asks for `_program_data_in_tmp`,
    so the %APPDATA% it remembers is always that per-test folder, whatever order pytest sets autouse fixtures up in."""
    try:
        import feedback
    except Exception:  # noqa: BLE001 - a run without orchestrator/ on the path
        yield
        return
    real, real_env = getattr(feedback, 'contact_path', None), os.environ.get('APPDATA')
    if real is None:                     # a feedback.py without the kept e-mail (negative controls on older code)
        yield
        return

    def contact_path(settings_file=None):
        if settings_file is None and os.environ.get('APPDATA') == real_env:
            settings_file = tmp_path / 'ggl-settings' / 'settings.json'
        return real(settings_file)
    monkeypatch.setattr(feedback, 'contact_path', contact_path)
    yield


@pytest.fixture
def program_settings_file(tmp_path, monkeypatch):
    """The program's settings file (eyepiece-pc/settings.py) inside tmp_path on every OS; returns where it must be:
    Windows %APPDATA%\\ShramkoGogglesLink, macOS ~/Library/Application Support/ShramkoGogglesLink, Linux
    $XDG_CONFIG_HOME/shramko-goggles-link. A test that set only %APPDATA% wrote and read the hosted Ubuntu runner's
    own ~/.config and looked for the file in tmp_path (CI 05.12, run 47547834254). %APPDATA% is set on every OS:
    the window-language fixture above keeps a test's own %APPDATA% folder."""
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    if sys.platform == 'win32':
        folder = tmp_path / 'ShramkoGogglesLink'
    elif sys.platform == 'darwin':
        monkeypatch.setenv('HOME', str(tmp_path))
        folder = tmp_path / 'Library' / 'Application Support' / 'ShramkoGogglesLink'
    else:
        folder = tmp_path / 'shramko-goggles-link'
    return folder / 'settings.json'


@pytest.fixture(autouse=True)
def _no_tinkerglass_goggles_by_default(monkeypatch):
    """The tinkerglass guard (orchestrator/tinkerglass_guard.py) runs at the top of every reach_service_mode round and
    would read this PC's real USB state (SetupAPI / PyUSB). As for the bus above, no test reads it: by default it says
    "no goggles in tinkerglass' USB mode", so every test of the install path runs as before; the guard's own tests
    set it."""
    try:
        import tinkerglass_guard
    except Exception:  # noqa: BLE001 - a test without orchestrator/ imports
        yield
        return
    monkeypatch.setattr(tinkerglass_guard, 'present', lambda *a, **k: False)
    # its driver-independent Windows check reads winpnp.usb_nodes (the real bus): none by default either
    monkeypatch.setattr(tinkerglass_guard, '_hardware_ids', lambda: [], raising=False)
    yield


@pytest.fixture(autouse=True)
def _one_copy_guard_of_this_test_run(monkeypatch):
    """Train 1.8.1: the launcher's one-copy guard is PC-wide (Windows: the mutex Global\\ShramkoGogglesLink-1, POSIX:
    the lock file in the temp folder). While the owner's own copy of the program runs on this PC (the window holds
    the guard), every test that starts the launcher's main()/run() with the real take_instance_guard got "already
    running" (SystemExit 3: test_deploy_guard's launcher restore tests, test_linux_adb_pin's main tests) while CI
    passed. In tests the guard of the default name is this pytest process's own (ShramkoGogglesLink-pytest-<pid>),
    so the program's own guard logic still runs, never against a live copy. Calls with an explicit name or a fake
    kernel32 (tests/test_instance_guard.py) are unchanged."""
    try:
        import instance_guard  # noqa: F401 - the flat module the launcher imports
    except Exception:  # noqa: BLE001 - a test run without orchestrator/ imports
        yield
        return
    for name, mod in list(sys.modules.items()):
        if name.split('.')[-1] != 'instance_guard' or not hasattr(mod, 'acquire'):
            continue
        default, own = mod.DEFAULT_NAME, '%s-pytest-%d' % (mod.DEFAULT_NAME, os.getpid())

        def acquire(name=default, log=None, kernel32=None, _real=mod.acquire, _default=default, _own=own):
            return _real(_own if name == _default and kernel32 is None else name, log, kernel32)
        monkeypatch.setattr(mod, 'acquire', acquire)
    yield


@pytest.fixture(autouse=True)
def _one_copy_guard_freed_after_each_test():
    """The launcher keeps its one-copy guard (orchestrator/instance_guard.py) for the life of the process; the
    kernel frees it when the process ends. Tests start the launcher many times inside one pytest process. On
    Windows that works by itself: a named mutex can be taken again by the thread that owns it. On Linux and macOS
    a second flock() on the lock file is refused even inside the same process, so the next launcher test would
    get "already running" (exit code 3). Free what a test left behind; the program itself is not changed."""
    yield
    for name, mod in list(sys.modules.items()):
        if name.split('.')[-1] == 'instance_guard':
            for guard in list(getattr(mod, '_HELD', ())):
                guard.release()


@pytest.fixture(autouse=True)
def _no_host_ip_powershell(monkeypatch):
    """ensure_host_ip (n3_adb) shells out to a real PowerShell adapter check that can set 192.168.60.1/24 on the
    PC; unit tests must not touch the network stack or change a real address. The fw-06 host-address step is proven
    on real N3 goggles in #113, not here, so it is stubbed out of every test."""
    try:
        import n3_adb
    except Exception:  # noqa: BLE001 - a test run without orchestrator/ imports
        yield
        return
    monkeypatch.setattr(n3_adb, 'ensure_host_ip', lambda log=None: None)
    yield


@pytest.fixture(autouse=True, scope='session')
def _analog_lock_in_test_temp(tmp_path_factory):
    """171 coexist rule L: main() takes the analog lock (tg_coexist.lock_path(): ANALOG_LOCK, else TMP/TEMP). In tests
    it lives in pytest's own temp folder, never in the owner's %TMP%, where a real analog panel may hold it (a live
    owner there would turn every main() test into a B6 refusal). A test that needs TMP/TEMP deletes ANALOG_LOCK with
    monkeypatch, which puts it back afterwards."""
    old = os.environ.get('ANALOG_LOCK')
    os.environ['ANALOG_LOCK'] = str(tmp_path_factory.mktemp('analog-lock') / 'shramko-analog-goggles.lock')
    yield
    if old is None:
        os.environ.pop('ANALOG_LOCK', None)
    else:
        os.environ['ANALOG_LOCK'] = old
