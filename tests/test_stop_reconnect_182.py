"""Lane 182-stopreconnect (G8 train T1, 19.12.2026 22:38): Stop pressed while the program reconnects must end in
Stopped (or a clear message) within a bounded time.

The real launcher (`shramko_goggles_link.main` -> `stream_rounds`) runs through the real window core
(`gui.stream.LauncherCore`, `Session`), with every goggles / USB / adb step replaced by a fake: the first stream
ends with GogglesLost ("timed out"), the launcher pauses and installs the receiver again, and Stop comes at one point
of that reconnect. No goggles, no adb, no USB.
"""
import ctypes
import threading
import time
import types

import pytest

import gui.jsapi as js
import shramko_goggles_link as sl
from gui import host, stream

import deadman  # noqa: E402,I001 - on sys.path once the launcher is imported
import deploy_goggles3  # noqa: E402
import eyepiece_pc  # noqa: E402

JOIN_S = 6.0          # the window's join, short for the test (the real one is 25 s)
BOUND_S = JOIN_S + stream.REQUEST_BUDGET_S + 4.0


class FakeAdb:
    def find_goggles(self):
        return True

    def shell(self, cmd, timeout=60, check=False):
        return ''


@pytest.fixture
def rig(monkeypatch):
    rec = []
    marks = {k: threading.Event() for k in ('lost', 'pause', 'deploy2', 'stream2', 'reach2')}
    monkeypatch.setattr(sl, 'FB', dict(sl.FB))
    monkeypatch.setattr(deploy_goggles3, 'SESSION', {})
    session_dict = deploy_goggles3.SESSION
    for name in ('start_log', 'show_start_notice', 'feedback_start', 'sampler_start', 'sampler_stop', 'keys_stop',
                 'console_status', 'quick_edit_off', 'update_check_at_start', 'display_check_at_start',
                 'remember_device', 'monitor_option', 'setup_lost_evidence'):
        monkeypatch.setattr(sl, name, lambda *a, **k: None)
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: rec.append(('say', text)))
    monkeypatch.setattr(sl, 'feedback_end', lambda code, trouble: rec.append(('feedback_end', code)))
    monkeypatch.setattr(sl, 'stop_trouble', lambda: [])
    monkeypatch.setattr(sl, 'sender_args', lambda argv, options: types.SimpleNamespace())
    monkeypatch.setattr(sl, 'play360_option', lambda parsed: None)
    monkeypatch.setattr(sl, 'tune_before_goggles', lambda options: options)
    monkeypatch.setattr(sl, 'environment_report', lambda: 'environment')
    monkeypatch.setattr(sl, 'take_instance_guard', lambda argv: rec.append('console_guard'))
    reached = {'n': 0}

    def reach_service_mode(adb, first=True, **kw):
        reached['n'] += 1
        rec.append('service_mode')
        if reached['n'] > 1 and rounds['lose'] == 'reach2':
            # T1's other candidate: the goggles stay away after the drop; the reach loop waits (no time limit in the
            # first round and after LINK_DROP_MAX), one detect() round after another, with its own checks
            marks['reach2'].set()
            while True:
                try:
                    time.sleep(0.02)             # one detect() round
                except KeyboardInterrupt:
                    if not lost_once('reach2'):
                        raise
                sl.reach_total()

    monkeypatch.setattr(sl, 'reach_service_mode', reach_service_mode)
    monkeypatch.setattr(sl, 'RECONNECT_PAUSES_S', (1, 1, 1, 1))
    monkeypatch.setattr(ctypes, 'windll', types.SimpleNamespace(
        kernel32=types.SimpleNamespace(SetConsoleTitleW=lambda title: None)), raising=False)
    monkeypatch.setattr(deadman, 'install', lambda *a, **k: None)
    monkeypatch.setattr(deploy_goggles3, 'find_adb', lambda: 'adb.exe')
    monkeypatch.setattr(deploy_goggles3, 'Adb', lambda path: FakeAdb())
    monkeypatch.setattr(deploy_goggles3, 'read_health', lambda adb: {})
    rounds = {'deploy': 0, 'run': 0, 'lose': None}

    def lost_once(where):
        """The stop's one Ctrl+C dropped here (CPython drops an asynchronous exception raised inside a finalizer or
        a callback: "Exception ignored in"); T1 went on installing and streaming after Stop."""
        if rounds['lose'] == where:
            rounds['lose'] = None
            rec.append('ctrl_c_lost')
            return True
        return False

    def deploy(adb, log=None, warn=None, buttons=False, ask=None):
        rounds['deploy'] += 1
        rec.append('deploy')
        if rounds['deploy'] > 1:                 # the reconnect's re-install: a few adb steps, then the receiver
            marks['deploy2'].set()
            for _ in range(40):
                try:
                    time.sleep(0.02)             # one adb command each
                except KeyboardInterrupt:
                    if not lost_once('deploy2'):
                        raise
        session_dict['receiver_started'] = True
        session_dict['selinux_wrote'] = True

    def stop_receiver(adb, log=None, warn=None, **kw):
        rec.append('stop_receiver')
        session_dict['receiver_started'] = session_dict['selinux_wrote'] = False

    real_sleep = time.sleep

    def run(args, log=None):
        rounds['run'] += 1
        rec.append('run')
        args.on_picture('ddagrab', 'h264_nvenc', 100, {'shown': 3, 'dropped': 0})
        if rounds['run'] == 1:
            # the goggles' watchdog ended the receiver (T1 22:38:08): SESSION says nothing of ours runs any more
            session_dict['receiver_started'] = session_dict['selinux_wrote'] = False
            marks['lost'].set()
            raise eyepiece_pc.GogglesLost('timed out')
        marks['stream2'].set()
        n = 0
        while True:
            try:
                real_sleep(0.005)
                n += 1
                if n % 10 == 0:
                    args.on_stats('send 100.0 fps avg | shown %d dropped 0' % n)
            except KeyboardInterrupt:
                if not lost_once('stream2'):
                    raise

    def sleep(s):
        if (threading.current_thread().name == 'ggl-session' and marks['lost'].is_set()
                and not marks['deploy2'].is_set()):
            marks['pause'].set()                 # the reconnect pause of stream_rounds (whole or in slices)
        real_sleep(s)

    monkeypatch.setattr(sl.time, 'sleep', sleep)
    monkeypatch.setattr(deploy_goggles3, 'deploy', deploy)
    monkeypatch.setattr(deploy_goggles3, 'stop_receiver', stop_receiver)
    monkeypatch.setattr(deploy_goggles3, 'request_stop', lambda adb, timeout: rec.append('request_stop'))
    monkeypatch.setattr(eyepiece_pc, 'web360_stop', lambda args: rec.append('web360_stop'))
    monkeypatch.setattr(eyepiece_pc, 'run', run)
    return rec, marks, rounds


def _start(rig_rec):
    bus = host.Bus()
    core = stream.LauncherCore(guard='held-by-window')
    session = stream.Session(core, emit=bus.emit, join_s=JOIN_S)
    assert session.run_session('picture', ['--preset', 'fps']) == js.ok(kind='picture')
    return bus, core, session


@pytest.mark.parametrize('at,lose', [('pause', None), ('deploy2', None), ('stream2', None),
                                     ('deploy2', 'deploy2'), ('stream2', 'stream2'), ('reach2', 'reach2')])
def test_stop_during_the_reconnect_ends_in_stopped_within_a_bound(rig, at, lose):
    """T1: Stop during the reconnect's re-install. With the Ctrl+C lost there (lose), 3e176f01 installed and streamed
    on until the window closed; the park points after the install and in the stream end it."""
    rec, marks, rounds = rig
    rounds['lose'] = lose
    bus, core, session = _start(rec)
    assert marks[at].wait(10), 'the fake never reached %s: %r' % (at, rec)
    t0 = time.monotonic()
    result = session.clean_stop('button')
    took = time.monotonic() - t0
    th = session._thread
    assert took < BOUND_S, (took, rec)
    assert result == js.ok(clean=True, text=stream.STOPPED_TEXT), (result, rec)
    assert th is None or not th.is_alive(), rec
    assert bus.last['status']['state'] == 'ended', bus.last['status']
    assert bus.last['session_end']['clean'] is True
    stop_at = len(rec)
    # nothing of the session goes on after the stop answered: no new install, no new stream
    time.sleep(0.3)
    assert rec[stop_at:] == [], rec[stop_at:]
    # main()'s own checked stop, once, when a receiver was installed (in the pause, or a Ctrl+C that ended the
    # install before its receiver, nothing of ours runs: stop_once has nothing to stop)
    assert rec.count('stop_receiver') == (1 if at == 'stream2' or lose in ('deploy2', 'stream2') else 0), rec
    if lose is not None:
        assert 'ctrl_c_lost' in rec, rec
    if at in ('pause', 'deploy2', 'reach2'):                         # Stop before the second stream: it never starts
        assert rec.count('run') == 1 and rec.count('deploy') <= 2, rec


def test_a_reconnect_pause_looks_at_the_park_point_between_short_slices(monkeypatch):
    calls, slept = [], []
    monkeypatch.setattr(sl.time, 'sleep', lambda s: slept.append(s))

    def park():
        calls.append('park')
        if len(calls) == 3:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        sl.parked_sleep(park, 20, hooks=object())        # the window
    assert len(slept) == 2 and max(slept) <= sl.PARK_STEP_S
    calls[:], slept[:] = [], []
    sl.parked_sleep(lambda: calls.append('park'), 3)    # the console: one sleep, as before
    assert slept == [3] and calls == []


class WdAdb:
    """WD_PROC answers in order: 'run' (a watchdog runs), 'gone' (full answer, none), 'doubt' (no full answer)."""

    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def shell(self, cmd, timeout=60, check=False):
        assert cmd == deploy_goggles3.WD_PROC
        self.calls.append(cmd)
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return {'run': 'wd=4242\nwd_check=done\n', 'gone': 'wd_check=done\n', 'doubt': ''}[a]


@pytest.mark.parametrize('answers,expect,reads', [
    (['gone'], False, 1),                       # gone at the first read: acts on it at once, no wait before it
    (['run', 'run', 'gone'], False, 3),         # its first tick ended it: the read that shows it decides
    (['run'], True, 5),                         # still running on reads spanning WD_SURVIVE_S
    (['doubt'], False, 1),                      # doubt is never True: the closed order, at once
    (['run', 'run', 'run', 'run', 'doubt'], False, 5),
])
def test_new_window_watchdog_check_acts_on_its_reads_not_on_one_sleep(monkeypatch, answers, expect, reads):
    slept = []
    monkeypatch.setattr(deploy_goggles3.time, 'sleep', lambda s: slept.append(s))
    adb = WdAdb(answers)
    assert deploy_goggles3._watchdog_survives(adb) is expect
    assert len(adb.calls) == reads, adb.calls
    assert sum(slept) == pytest.approx(deploy_goggles3.WD_SURVIVE_STEP_S * (reads - 1))
    if expect:
        assert sum(slept) >= deploy_goggles3.WD_SURVIVE_S


def test_new_window_watchdog_check_with_silent_goggles_costs_one_read(monkeypatch):
    """Review of b99dae91 item 1: an adb that never answers (each WD_PROC read ends at its 10-s time-out with no full
    answer): one read, then the closed order; b99dae91 made 5 reads, about 52 s, for the same False."""
    spent = []
    monkeypatch.setattr(deploy_goggles3.time, 'sleep', lambda s: spent.append(s))

    class SilentAdb:
        calls = 0

        def shell(self, cmd, timeout=60, check=False):
            assert cmd == deploy_goggles3.WD_PROC
            SilentAdb.calls += 1
            spent.append(timeout)                # adb's own time-out: the whole wait of one read
            return ''

    assert deploy_goggles3._watchdog_survives(SilentAdb()) is False
    assert SilentAdb.calls == 1 and sum(spent) <= 10, spent


def test_no_stop_is_raised_from_a_line_of_the_streams_cleanup(monkeypatch):
    """Review of b99dae91 item 2: the window's stop begins while the stream ends; ffmpeg has not exited within
    FFMPEG_EXIT_S, so the cleanup writes a stats line. No KeyboardInterrupt comes from that line: the rest of the
    cleanup (stop.set(), pan.stop.set(), sock.close()) runs and the session returns."""
    import subprocess
    from types import SimpleNamespace

    import test_sender_stall as ss
    core = stream.LauncherCore(guard='held')
    core._ep, core._owner, core.phase = eyepiece_pc, threading.current_thread(), 'stream'
    seen = []

    def on_stats_of(base):
        def on_stats(line):
            base(line)
            if line.startswith('the stopped ffmpeg (pid '):
                cleaning = getattr(eyepiece_pc, 'in_cleanup', lambda: False)()
                seen.append(('cleanup line', cleaning))
                core.begin_stop()
                core.requested.set()
            core._park_in_stream()               # the window's chained on_stats
        return on_stats

    monkeypatch.setattr(ss, 'SimpleNamespace', lambda **kw: SimpleNamespace(**dict(kw, on_stats=on_stats_of(kw['on_stats']))))
    real_wait = subprocess.Popen.wait
    waited = eyepiece_pc.FFMPEG_EXIT_S

    def slow_wait(self, timeout=None):
        if timeout == waited:
            real_wait(self)
            raise subprocess.TimeoutExpired(self.args, timeout)
        return real_wait(self, timeout)

    monkeypatch.setattr(subprocess.Popen, 'wait', slow_wait)
    monkeypatch.setattr(eyepiece_pc, 'STALL_S', 1.0)
    r, lines, took, rx = ss.run_session(monkeypatch, 'stall', 8.0)    # raises KeyboardInterrupt on b99dae91
    assert seen and seen[0] == ('cleanup line', True), seen
    assert r['err'] == 'encoder stalled' and not eyepiece_pc._CLEANUP
    core._ep = None                              # the next stats line (in a stream, not in its cleanup) stops it
    with pytest.raises(KeyboardInterrupt):
        core._park_in_stream()
    core._park_in_stream()                       # once per stop: the cleanup after that raise is never cut


def _closing_session(core):
    """A Session whose session thread never ends by itself (hold.set() ends it), as at a window close."""
    told = []
    session = stream.Session(core, emit=lambda name, payload: told.append((name, payload)))
    hold = threading.Event()
    th = threading.Thread(target=hold.wait, daemon=True)
    th.start()
    session._thread, session._kind = th, 'web360'
    return session, told, hold, th


def _launcher_core(phase, session_flags, fb_phase, stop_open=False):
    core = stream.LauncherCore(guard='held', launcher=types.SimpleNamespace(
        FB={'phase': fb_phase, 'stop_open': stop_open}, log_only=lambda *a, **k: None))
    core.phase = phase
    core.deploy = types.SimpleNamespace(SESSION=dict(session_flags))
    return core


def test_the_window_close_wait_goes_on_after_the_bound_only_when_nothing_is_mid_step():
    """Re-review of a0a40bb8 item 1: past EXIT_WAIT_MAX_S the exit goes on only when the core says nothing on the
    goggles can be left half-done (here: the picture runs, the watchdog watches); then STOP_LATE_TEXT is true."""
    core = _launcher_core('stream', {'receiver_started': True, 'selinux_wrote': True}, 'stream')
    session, told, hold, th = _closing_session(core)
    try:
        t0 = time.monotonic()
        assert session.wait_ended(slice_s=0.01, max_s=0.3) is True
        assert time.monotonic() - t0 < 2.0
        assert told[0][1]['state'] == 'stopping' and told[-1][1]['state'] == 'error'
        assert told[-1][1]['text'] == stream.shown(stream.STOP_LATE_TEXT)
    finally:
        hold.set()


def test_window_close_during_permissive_first_never_exits_mid_step():
    """Re-review of a0a40bb8 item 1 (public-surface security item 9: never leave people's devices changed): the window
    closes while permissive_first runs on a slow link: SELinux already permissive (selinux_wrote), no watchdog yet
    (wd_pending), each adb call up to 60 s. The bound only says it again; the process waits for the step. a0a40bb8
    exited after 90 s and promised a restore nobody owed. It exits once the watchdog watches and the picture runs."""
    core = _launcher_core('stream', {'selinux_wrote': True, 'wd_pending': True}, 'setup')
    session, told, hold, th = _closing_session(core)
    done = threading.Event()
    waiter = threading.Thread(target=lambda: (session.wait_ended(slice_s=0.01, max_s=0.2), done.set()), daemon=True)
    try:
        waiter.start()
        assert not done.wait(1.0), told          # 5 bounds long: still waiting for the step
        states = [p['state'] for n, p in told]
        assert 'error' not in states and states.count('stopping') == 2, told   # said again after the bound
        assert all(p['text'] == stream.shown(stream.EXIT_WAIT_TEXT) for n, p in told)
        core.deploy.SESSION.update(wd_pending=False, receiver_started=True)     # the watchdog started ...
        assert not done.wait(0.3), told          # ... deploy still runs (launcher phase 'setup')
        core._sl.FB['phase'] = 'stream'          # the picture runs, the watchdog watches
        assert done.wait(2.0), told
        assert told[-1][1]['state'] == 'error' and told[-1][1]['text'] == stream.shown(stream.STOP_LATE_TEXT)
    finally:
        hold.set()


def test_window_close_waits_for_the_steps_own_end_when_it_is_never_safe():
    core = _launcher_core('stop', {'receiver_started': True}, 'stream', stop_open=True)   # main()'s checked stop
    session, told, hold, th = _closing_session(core)
    done = threading.Event()
    threading.Thread(target=lambda: (session.wait_ended(slice_s=0.01, max_s=0.1), done.set()), daemon=True).start()
    try:
        assert not done.wait(0.6)
        hold.set()                               # the stop ends by its own time-outs
        assert done.wait(2.0)
        assert 'error' not in [p['state'] for n, p in told]
    finally:
        hold.set()


@pytest.mark.parametrize('phase,flags,fb_phase,stop_open,safe', [
    ('idle', {}, 'ended', False, True),
    ('setup', {}, None, False, False),
    ('stop', {'receiver_started': True}, 'stream', False, False),
    ('stream', {'selinux_wrote': True, 'wd_pending': True}, 'setup', False, False),
    ('stream', {'selinux_wrote': True, 'wd_pending': True}, 'stream', False, False),
    ('stream', {'receiver_started': True}, 'setup', False, False),
    ('stream', {'receiver_started': True}, 'stream', True, False),
    ('stream', {'receiver_started': True}, 'stream', False, True),
])
def test_exit_safe_only_when_nothing_on_the_goggles_is_half_done(phase, flags, fb_phase, stop_open, safe):
    ok, why = _launcher_core(phase, flags, fb_phase, stop_open).exit_safe()
    assert ok is safe and why, why


def test_a_core_that_cannot_say_keeps_the_wait():
    session, told, hold, th = _closing_session(types.SimpleNamespace())
    done = threading.Event()
    threading.Thread(target=lambda: (session.wait_ended(slice_s=0.01, max_s=0.05), done.set()), daemon=True).start()
    try:
        assert not done.wait(0.4)
    finally:
        hold.set()
    assert done.wait(2.0)


STAMP = r'stop trace \d\d:\d\d:\d\d\.\d{3}: '


def test_the_stop_writes_a_stamped_trace_of_each_step(rig, monkeypatch):
    """Re-review of a0a40bb8 item 2: the lines the next live run needs to tell where a Stop waited (T1)."""
    import re

    from gui import home
    rec, marks, rounds = rig
    lines = []
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: lines.append(str(text)))
    bus, core, session = _start(rec)
    assert marks['deploy2'].wait(10), rec
    home.HomeApi.stop(types.SimpleNamespace(_session=session))
    trace = [ln for ln in lines if ln.startswith('stop trace ')]
    assert all(re.match(STAMP, ln) for ln in trace), trace
    said = [re.sub(STAMP, '', ln) for ln in trace]
    want = ['home API: Stop arrived', 'clean_stop(button) arrived', 'clean_stop(button): runs the stop',
            'step 0 begin_stop: start', 'step 0 begin_stop: end', 'step 1 request_stop: start',
            'step 1 request_stop: end: request skipped: session inactive', 'step 2 interrupt: start',
            'step 2 interrupt: end: lock taken, phase stream: interrupt sent']
    assert said[:len(want)] == want, said
    rest = said[len(want):]
    assert rest[0].startswith('step 3 join: the session thread ended after '), rest
    assert rest[1:] == ['step 4 stop_once, web360_stop: start', 'step 4 stop_once, web360_stop: end',
                        'end message queued: clean=True, state ended'], rest
    lines.clear()
    session.clean_stop('window')                 # nothing runs any more
    assert [re.sub(STAMP, '', ln) for ln in lines] == ['clean_stop(window) arrived', 'clean_stop(window): nothing runs']


def test_the_event_queue_says_its_depth_and_a_slow_page_update(monkeypatch):
    import re
    lines = []
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: lines.append(str(text)))
    monkeypatch.setattr(host.WindowSink, 'SLOW_S', 0.2)
    gate = threading.Event()

    class SlowWindow:
        def evaluate_js(self, script):
            if '"status"' in script:
                gate.wait(2.0)
                time.sleep(0.3)                  # the page took longer than SLOW_S

    sink = host.WindowSink(SlowWindow())
    sink('status', {'state': 'stopping'})
    sink('session_end', {'clean': True})
    gate.set()
    sink.close(3.0)
    said = [re.sub(STAMP, '', ln) for ln in lines if re.match(STAMP, ln)]
    assert 'window events: session_end queued, queue depth 1' in said or \
        'window events: session_end queued, queue depth 2' in said, said
    assert any(s.startswith('window events: the page update status took ') for s in said), said
    lines.clear()
    sink('session_end', {'clean': True})
    assert [re.sub(STAMP, '', ln) for ln in lines] == ['window events: session_end dropped, the window sink is closed']


def test_the_page_gets_the_end_of_a_stop_that_gave_up(monkeypatch):
    """Review of b99dae91 item 3: the stop's end (session_end, status 'error' with STOP_LATE_TEXT) goes through the
    host's event queue (Bus -> WindowSink -> evaluate_js) while the window is open, also when the session thread
    does not end in time. So in T1 a stop that had run would have left "Stopping" within JOIN_S."""
    hold = threading.Event()

    class HungCore:
        def run(self, options, events):
            events.checks_passed()
            hold.wait()                          # blocked in C: the stop's Ctrl+C never lands
            return 0, ''

        def request_stop(self):
            return None

        def interrupt(self, th):
            stream._interrupt_thread(th)

        def stop_once(self):
            pass

        def web360_stop(self):
            pass

    class Window:
        def __init__(self):
            self.calls = []

        def evaluate_js(self, script):
            self.calls.append(script)

    window = Window()
    bus = host.Bus()
    sink = host.WindowSink(window)
    bus.sinks.append(sink)
    session = stream.Session(HungCore(), emit=bus.emit, join_s=0.3)
    try:
        assert session.run_session('picture', [])['ok'] is True
        r = session.clean_stop('button')
        assert r['clean'] is False and r['text'] == stream.shown(stream.STOP_LATE_TEXT)
        sink.close(2.0)
        pushed = '\n'.join(window.calls)
        assert '"session_end"' in pushed and '"clean": false' in pushed, pushed[-600:]
        assert '"state": "error"' in pushed.split('"session_end"')[-1], pushed[-600:]
    finally:
        hold.set()
