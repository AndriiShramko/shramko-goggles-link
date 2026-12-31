"""Lane 187-capture-rate: ddagrab paced by this program's own clock.

ffmpeg's ddagrab waits with Sleep(), which ends on a 15.6 ms step: 100 asked gave 50 to 71 pictures a second. The first
tests run the product's own session() against a stand-in ffmpeg that behaves like that (fake_ffmpeg_pace.py)."""
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
for folder in ('eyepiece-pc', 'orchestrator'):
    if str(ROOT / folder) not in sys.path:
        sys.path.insert(0, str(ROOT / folder))

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture_pace  # noqa: E402
import eyepiece_pc as ep_pc  # noqa: E402
import u186_replay as u186  # noqa: E402
from test_resume_after_pause import Receiver  # noqa: E402

FAKE = str(Path(__file__).resolve().parent / 'fake_ffmpeg_pace.py')
GRAB = 'ddagrab=output_idx=0:framerate=100:draw_mouse=1,'
TOKENS = ("movie=filename='pipe\\:0':format_name=rawvideo:format_opts='video_size=32x32\\:pixel_format=bgra\\:framerate=%d',")


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(capture_pace, '_OK', {})
    monkeypatch.setattr(capture_pace, '_FAILED', {})
    monkeypatch.setattr(capture_pace, 'WINDOWS', True)
    monkeypatch.delenv(capture_pace.OFF_ENV, raising=False)


def fake_command(graph=GRAB + 'null[v]'):
    return [sys.executable, FAKE, '-filter_complex', graph, '-map', '[v]', '-fps_mode', 'vfr', '-c:v', 'h264_nvenc',
            '-flush_packets', '1', '-f', 'h264', 'pipe:1']


def run_session(monkeypatch, life_s=4.0, graph=GRAB + 'null[v]'):
    monkeypatch.setattr(ep_pc, 'encoder_command', lambda *a, **k: fake_command(graph))
    started, real = [], subprocess.Popen

    def popen(cmd, *a, **k):
        started.append(real(cmd, *a, **k))
        return started[-1]
    monkeypatch.setattr(ep_pc.subprocess, 'Popen', popen)
    rx, lines = Receiver(life_s), []
    args = SimpleNamespace(source='desktop', mbit=40, display=0, keyframe_seconds=1, frames=0, host='127.0.0.1', port=rx.port,
                           headtrack=False, opentrack_port=0, blind_seconds=1e9, on_stats=lines.append,
                           on_goggles_log=lambda s: None, on_picture=lambda *a: None)
    ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)
    end = rx.msgs[-1][0]
    late = [t for t, kind in rx.msgs if kind != 'dark' and end - 2.0 <= t]
    return len(late) / 2.0, lines, started


# ---- the sender ----------------------------------------------------------------------------------------

def test_the_goggles_get_the_asked_100_pictures_a_second(monkeypatch):
    """Before: 64 a second reached the receiver, ddagrab's own pace."""
    rate, lines, started = run_session(monkeypatch)
    assert rate >= 90, (rate, lines[-3:])
    assert rate <= 103, rate
    assert 'Even capture: on' in lines
    assert started[-1].poll() is not None, 'ffmpeg must end with the session'


def test_a_chain_that_refuses_tokens_streams_as_before(monkeypatch):
    rate, lines, _ = run_session(monkeypatch, graph=GRAB + 'PACE_REFUSE[v]')
    assert 50 <= rate <= 70, rate
    assert any(ln.startswith('Even capture: off') and 'Function not implemented' in ln for ln in lines), lines


# ---- the command -----------------------------------------------------------------------------------------

def command(encoder, **kw):
    return ep_pc.encoder_command('ffmpeg', 'desktop', kw.pop('fps', 100), 40, kw.pop('display', 0), 1, encoder=encoder, **kw)


CHAINS = [('h264_nvenc', {}), ('h264_amf', {}), ('h264_qsv', {}), ('libx264', {}), ('h264_qsv', {'gpu_path': True}),
          ('h264_nvenc', {'gpu_path': True, 'native': True}), ('libx264', {'owner_scale': 'intel'})]


@pytest.mark.parametrize('fps', [30, 45, 50, 60, 100])
@pytest.mark.parametrize('encoder,kw', CHAINS)
def test_every_ddagrab_chain_gets_tokens_and_keeps_its_filters(encoder, kw, fps):
    plain = command(encoder, fps=fps, **kw)
    graph = plain[plain.index('-filter_complex') + 1]
    chain = graph[graph.index('draw_mouse=1,') + len('draw_mouse=1,'):-len('[v]')]
    paced = capture_pace.paced_command(plain)
    tokens, grab, rest = paced[paced.index('-filter_complex') + 1].split(';')
    # the token source is first and already bgra: any other order grabs the picture one period too early
    assert tokens == TOKENS % fps + ('' if 'hwdownload' in chain else 'setparams=range=tv,') + 'hwupload[tick]'
    assert grab == 'ddagrab=output_idx=0:framerate=1000:draw_mouse=1,settb=1/%d,setpts=N[grab]' % fps
    assert rest.startswith('[grab][tick]streamselect=inputs=2:map=0,' + chain + ',settb=1/%d,setpts=' % fps)
    assert rest.endswith(':strip_fps=1[v]')
    # nothing else changes: the encoder's arguments and the output are the same, and it is told the asked rate
    k = plain.index('-map') + 2
    assert paced[paced.index('-map'):] == plain[k - 2:k] + ['-enc_time_base', '1:%d' % fps] + plain[k:]
    assert paced[paced.index('-filter_hw_device') + 1] == 'sglpace' and paced.count('-filter_hw_device') == 1


def test_the_monitors_own_device_is_kept():
    display = ep_pc.DdaOutput(1, ['-init_hw_device', 'd3d11va=dda:1', '-filter_hw_device', 'dda'])
    paced = capture_pace.paced_command(command('h264_nvenc', display=display))
    assert paced.count('-init_hw_device') == 1 and paced[paced.index('-filter_hw_device') + 1] == 'dda'
    assert 'ddagrab=output_idx=1:framerate=1000:' in paced[paced.index('-filter_complex') + 1]


def test_only_ddagrab_is_paced():
    for cmd in (command('h264_nvenc', capture='gdigrab'), command('libx264', framing='flv'),
                ep_pc.encoder_command('ffmpeg', 'test', 100, 40, 0, 1), ['ffmpeg', '-f', 'lavfi', '-i', 'ddagrab=framerate=100']):
        assert capture_pace.paced_command(cmd) is None
        assert capture_pace.session_command(cmd, run=None) == (cmd, 0)


def test_a_command_without_fps_mode_stays_variable_rate():
    """The bridge's: without the words ffmpeg would take 25 a second for the stripped frame rate in another container."""
    cmd = [c for c in fake_command()]
    del cmd[cmd.index('-fps_mode'):cmd.index('-fps_mode') + 2]
    paced = capture_pace.paced_command(cmd)
    assert paced[paced.index('-fps_mode') + 1] == 'vfr' and paced[paced.index('-enc_time_base') + 1] == '1:100'


# ---- the one test run ------------------------------------------------------------------------------------

def test_the_test_run_happens_once_per_chain_and_its_answer_is_kept():
    runs = []

    def run(cmd, **kw):
        runs.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 0, b'', b'')
    cmd = command('h264_nvenc')
    assert capture_pace.session_command(cmd, run=run, probe=False) == (cmd, 0)      # the bridge: never tried, not paced
    assert not runs
    for fps in (100, 50, 100):                                                      # a step to another rate: no new run
        paced, rate = capture_pace.session_command(command('h264_nvenc', fps=fps), run=run, log=lambda s: None)
        assert rate == fps and 'streamselect' in ' '.join(paced)
    assert len(runs) == 1
    test, kw = runs[0]
    assert test[-5:] == ['-frames:v', '6', '-f', 'null', '-']
    assert len(kw['input']) >= 6 * len(capture_pace.TOKEN) and kw['timeout'] <= 20
    capture_pace.session_command(command('libx264'), run=run, log=lambda s: None)
    assert len(runs) == 2                                                           # another encoder: its own run


def test_a_failed_test_run_is_tried_once_more_and_then_left_alone():
    codes, runs, lines = [1, 0], [], []

    def run(cmd, **kw):
        runs.append(cmd)
        return subprocess.CompletedProcess(cmd, codes[len(runs) - 1] if len(runs) <= len(codes) else 1, b'', b'')
    cmd = command('h264_nvenc')
    assert capture_pace.session_command(cmd, run=run, log=lines.append) == (cmd, 0)
    assert capture_pace.session_command(cmd, run=run, log=lines.append)[1] == 100        # the second start: it works
    assert [ln[:18] for ln in lines] == ['Even capture: off,', 'Even capture: on'] and len(runs) == 2
    other = command('libx264')
    for _ in range(4):
        assert capture_pace.session_command(other, run=run, log=lines.append) == (other, 0)
    assert len(runs) == 2 + capture_pace.PROBE_TRIES                                     # a refusing chain costs two runs


@pytest.mark.skipif(sys.platform != 'win32', reason='a Windows call')
def test_the_timer_flag_never_stops_the_pacer(monkeypatch):
    assert capture_pace.keep_timers_precise() in (True, False)                           # Windows 10 refuses it, 11 takes it

    def missing():
        raise AttributeError('SetProcessInformation')
    monkeypatch.setattr(capture_pace, 'keep_timers_precise', missing)

    class Out:
        n = 0

        def write(self, b):
            self.n += 1

        def flush(self):
            pass

        def close(self):
            pass
    out = Out()
    pacer = capture_pace.Pacer(out, 100)
    pacer.start()
    time.sleep(0.3)
    pacer.stop()
    assert out.n >= 5


@pytest.mark.parametrize('fault', [subprocess.TimeoutExpired('ffmpeg', 15), OSError('blocked')])
def test_a_test_run_that_fails_keeps_the_old_command(fault):
    def run(cmd, **kw):
        raise fault
    said, cmd = [], command('h264_nvenc')
    assert capture_pace.session_command(cmd, run=run, log=said.append) == (cmd, 0)
    assert said and said[0].startswith('Even capture: off')


def test_a_program_that_never_reads_is_ended_at_the_limit(monkeypatch):
    """A virus scanner holds ffmpeg after its start: the tokens fill the pipe, and writing them must not wait for ever."""
    assert capture_pace.PROBE_TIMEOUT_S <= 8 and len(capture_pace.TOKEN) * capture_pace.PROBE_TOKENS > 65536
    monkeypatch.setattr(capture_pace, 'PROBE_TIMEOUT_S', 1.0)
    held, said, cmd = [], [], command('h264_nvenc')

    def spawn(paced, **kw):
        held.append(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(15)'], **kw))
        return held[-1]
    began = time.monotonic()
    assert capture_pace.works(cmd, capture_pace.paced_command(cmd), log=said.append, spawn=spawn) is False
    assert time.monotonic() - began < 6 and held[0].poll() is not None
    assert len(said) == 1 and said[0].startswith('Even capture: off'), said


def test_the_switch_for_measuring(monkeypatch):
    monkeypatch.setenv(capture_pace.OFF_ENV, '0')
    cmd = command('h264_nvenc')
    assert capture_pace.session_command(cmd, run=None) == (cmd, 0)


# ---- the clock -------------------------------------------------------------------------------------------

class Pipe:
    """ffmpeg's stdin on a virtual clock: writes number `slow` take `cost` seconds, the pipe breaks after `end` seconds."""

    def __init__(self, slow=(), cost=0.0, end=2.0):
        self.now, self.slow, self.cost, self.end = 0.0, set(slow), cost, end
        self.at, self.closed = [], False

    def clock(self):
        return self.now

    def sleep(self, s):
        assert s >= 0
        self.now += s

    def write(self, data):
        assert len(data) == 4096
        if self.now >= self.end:
            raise BrokenPipeError()
        if len(self.at) in self.slow:
            self.now += self.cost
        self.at.append(self.now)

    def close(self):
        self.closed = True


def test_one_token_per_picture_on_an_even_grid():
    pipe = Pipe()
    pacer = capture_pace.Pacer(pipe, 100, clock=pipe.clock, sleep=pipe.sleep)
    pacer.run()
    gaps = [b - a for a, b in zip(pipe.at, pipe.at[1:])]
    assert len(pipe.at) in (200, 201) and max(gaps) < 0.0101 and min(gaps) > 0.0099
    assert pipe.closed and pacer.skipped == 0


def test_a_stall_leaves_out_ticks_and_sends_no_bunch():
    """ffmpeg held up for 73 ms: the seven missed pictures are gone, the next one is back on the grid."""
    pipe = Pipe(slow=[50], cost=0.073)
    pacer = capture_pace.Pacer(pipe, 100, clock=pipe.clock, sleep=pipe.sleep)
    pacer.run()
    gaps = [b - a for a, b in zip(pipe.at, pipe.at[1:])]
    assert max(gaps) == pytest.approx(0.083) and pacer.skipped == 7
    assert min(gaps) > 0.0069 and sum(g < 0.0099 for g in gaps) == 1       # only the step back to the grid is shorter
    assert all(abs(t * 100 - round(t * 100)) < 1e-6 for t in pipe.at[51:])


def test_stop_ends_the_thread_and_closes_the_pipe():
    pipe = Pipe(end=1e9)
    pacer = capture_pace.Pacer(pipe, 100, sleep=time.sleep)
    pacer.start()
    time.sleep(0.05)
    pacer.stop()
    pacer.join(2)
    assert not pacer.is_alive() and pipe.closed and pacer.sent


# ---- the bridge (Goggles 2, Integra) ---------------------------------------------------------------------

def bridge_parts():
    import bridge_goggles2 as bridge
    raw = ['ffmpeg', '-hide_banner', '-nostdin', '-f', 'lavfi', '-i', 'ddagrab=output_idx=0:framerate=60:draw_mouse=1', '-vf',
           'hwdownload,format=bgra,scale=1920:1080,format=nv12', '-an', '-c:v', 'h264_nvenc', '-bufsize', '384000', '-g', '60',
           '-force_key_frames', 'x', '-f', 'avi', 'pipe:1']
    settings = SimpleNamespace(fps=60, bitrate_mbps=24, encoder='nvenc', capture='ddagrab')
    return bridge, SimpleNamespace(engine=SimpleNamespace(encoder_command=lambda s: list(raw))), settings, raw


def test_the_bridge_tries_even_capture_before_the_goggles_and_only_reads_the_answer_later():
    bridge, up, settings, raw = bridge_parts()
    runs, log = [], []

    def run(cmd, **kw):
        runs.append(kw)
        return subprocess.CompletedProcess(cmd, 0, b'', b'')
    assert bridge.try_even_capture(up, settings, 'new', False, run, log.append) == 60
    assert len(runs) == 1 and log == ['bridge path: Even capture: on']
    cmd = bridge.bridge_command(raw, settings, 'new', False)
    paced, rate = capture_pace.session_command(cmd, probe=False)
    assert rate == 60 and len(runs) == 1 and paced[-3:] == ['-f', 'avi', 'pipe:1']
    assert bridge.try_even_capture(up, settings, '160', False, run, log.append) == 0      # goggles-bridge's own command stays
    assert len(runs) == 1


def test_the_bridges_test_runner_hands_the_tokens_on():
    bridge = bridge_parts()[0]
    r = bridge.PrewarmProcs()([sys.executable, '-c', 'import sys; print(len(sys.stdin.buffer.read()))'], capture_output=True,
                              timeout=20, input=b'x' * 5000)
    assert r.returncode == 0 and r.stdout.split() == [b'5000']


# ---- lane 187: blocker 1, a hard exit must not leave ffmpeg behind ----------------------------------------

def _pid_running(pid):
    out = subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid, '/NH', '/FO', 'CSV'], capture_output=True, text=True).stdout
    return str(pid) in out


def _read_pid(path):
    try:
        return int(Path(path).read_text().strip())
    except (OSError, ValueError):
        return 0


# A child process that runs a leak-sensitive spawn through our real code and is then hard-killed (Task Manager / crash).
# 'session' = the shipped path (kill_on_exit attached); 'control' = the bug, no job. The leaker never reads its stdin,
# like a paced ffmpeg blocked on its third token, so stdin-close alone will not end it: only the job does.
_PROBE_CHILD = r'''
import os, subprocess, sys
kind, pidfile, eyepiece = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, eyepiece)
import capture_pace as cp
if kind == 'control':
    cp.kill_on_exit = lambda proc: None
leaker = [sys.executable, '-c',
          "import os,sys,time;open(sys.argv[1],'w').write(str(os.getpid()));time.sleep(120)", pidfile]
def spawn(cmd, **kw):
    kw.pop('creationflags', None)
    return subprocess.Popen(leaker, stdin=kw.get('stdin', subprocess.PIPE),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
grab = 'ddagrab=output_idx=0:framerate=100:draw_mouse=1,'
cmd = ['ffmpeg', '-filter_complex', grab + 'null[v]', '-map', '[v]', '-fps_mode', 'vfr',
       '-c:v', 'h264_nvenc', '-flush_packets', '1', '-f', 'h264', 'pipe:1']
print('go', flush=True)
cp.works(cmd, cp.paced_command(cmd), run=None, spawn=spawn, log=lambda s: None)
'''


def _hard_kill_leaves_no_child(code, kind, tmp_path, *path_args):
    """Run `code` (prints 'go', then spawns a never-reading leaker through the real probe/test path and blocks),
    hard-kill it, and report whether the leaker survived. Always cleans the leaker up."""
    pidfile = str(tmp_path / ('%s.pid' % kind))
    child = subprocess.Popen([sys.executable, '-X', 'utf8', '-c', code, kind, pidfile, *path_args],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    pid = 0
    try:
        line = child.stdout.readline().strip()
        if line != 'go':
            child.wait(5)
            raise AssertionError('child did not start: %r / %s' % (line, child.stderr.read()))
        end = time.perf_counter() + 6
        while time.perf_counter() < end and not _read_pid(pidfile):
            time.sleep(0.05)
        pid = _read_pid(pidfile)
        assert pid and _pid_running(pid), 'the leaker never started'
        child.kill()                                      # a hard parent death: TerminateProcess drops the job handle
        child.wait()
        gone_by = time.perf_counter() + 6
        while _pid_running(pid) and time.perf_counter() < gone_by:
            time.sleep(0.1)
        return _pid_running(pid)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
        if pid and _pid_running(pid):
            subprocess.run(['taskkill', '/F', '/PID', str(pid)], capture_output=True)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows job objects')
@pytest.mark.parametrize('kind,survives', [('session', False), ('control', True)])
def test_the_probe_ffmpeg_dies_when_the_parent_dies(kind, survives, tmp_path):
    """Blocker 1, the probe path (capture_pace.works): a hard exit partway through the 'even capture' probe must take
    its ffmpeg with it. The negative control ('control', kill_on_exit stripped) proves the test catches a regression:
    its leaker is left behind."""
    eyepiece = str(Path(__file__).resolve().parents[1] / 'eyepiece-pc')
    left = _hard_kill_leaves_no_child(_PROBE_CHILD, kind, tmp_path, eyepiece)
    assert left == survives, (kind, 'left behind' if left else 'gone')


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows job objects')
def test_dropping_the_job_handle_kills_the_orphan_ffmpeg():
    """A child that never reads its stdin, like the paced ffmpeg blocked on its third token: stdin-close alone leaves it
    running (the blocker), but dropping the kill-on-close job handle (as a hard exit of this process does) ends it."""
    import ctypes
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], stdin=subprocess.PIPE, creationflags=flags)
    try:
        job = capture_pace.kill_on_exit(child)
        assert job, 'the OS did not accept the kill-on-close job'
        child.stdin.close()
        time.sleep(0.3)
        assert child.poll() is None, 'stdin-close alone must not end it (that is the orphan the blocker leaves)'
        ctypes.WinDLL('kernel32').CloseHandle(ctypes.c_void_p(job))   # our process ending drops this last handle to the job
        end = time.perf_counter() + 6.0
        while child.poll() is None and time.perf_counter() < end:
            time.sleep(0.05)
        assert child.poll() is not None, 'the orphan survived the job handle being dropped'
        assert not _pid_running(child.pid)
    finally:
        if child.poll() is None:
            child.kill()
        child.wait()


# ---- lane 187: blocker 2, the queue in front of the panel must stay bounded at the cap --------------------

def test_the_feed_cap_stays_below_the_panel_rate_and_above_the_step_down_bar():
    assert capture_pace.panel_safe(100) == capture_pace.PACE_CAP
    assert capture_pace.PACE_CAP < capture_pace.PANEL_HZ        # never asks for the panel's own rate or above
    assert capture_pace.panel_safe(100) > 95                    # above the x264 95-fps step-down bar
    assert capture_pace.panel_safe(60) == 60 and capture_pace.panel_safe(50) == 50   # lower requests unchanged


def _queue_p50(rate):
    rows = u186.holes_a_minute(rate, 60, 30, 0.030, seed=2)     # small ffmpeg stalls, like the adversary's hiccups
    shown, _q = u186.replay(ep_pc, rows, rate, calm=u186.CALM)
    return u186.summary(shown, rows[-1][0])[0]                  # read-to-panel p50, ms


def test_capping_the_feed_bounds_the_display_queue_that_a_true_100_floods():
    cap = capture_pace.panel_safe(100)
    p50_cap = _queue_p50(cap)
    p50_100 = _queue_p50(100)
    assert p50_cap < 20, p50_cap                                # the cap drains the backlog (model ~11 ms)
    assert p50_100 > 2 * p50_cap, (p50_100, p50_cap)            # a true 100 stands the pictures in the queue (model ~33 ms)
