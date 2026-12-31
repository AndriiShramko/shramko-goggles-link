"""Even pictures from ddagrab at the asked rate (lane 187-capture-rate).

The fault: ffmpeg's ddagrab waits for its next tick with Sleep(). ffmpeg never asks Windows for a finer timer, and since
Windows 10 2004 a finer timer asked by another process (this program, a game) does not count for it, so every wait ends on
a 15.6 ms step and a late tick is skipped. Measured with the shipped ffmpeg 9.1 (docs/wip/187-capture-rate.md): 100 asked
gave 71 pictures a second with gaps up to 34 ms; 60 asked gave 60 with gaps of 4 to 33 ms.

The cure without another ffmpeg: ddagrab never waits, this process says when. ddagrab is asked for GRAB_RATE a second, so
the wait it computes is always over and its AcquireNextFrame timeout is 0 ms, and it is asked for a picture only when a
token came in on ffmpeg's stdin. A token is one tiny raw picture; `Pacer` writes one per picture with this process' own
clock (time.sleep of Python 3.11+ uses a precise waitable timer on Windows).

The graph `paced_command` builds:
    movie=pipe:0 (tokens), hwupload [tick]; ddagrab=framerate=1000, setpts=N [grab]; [grab][tick] streamselect=map=0, <the
    chain as it was>, settb+setpts (the real time in ticks of the asked rate)
Four things in it are load-bearing, each measured:
- the token source stands FIRST and its tokens are already bgra. ffmpeg runs the first ready filter of its list; when the
  grabber stands first, or a pixel conversion makes ffmpeg append a `scale` at the end of the list, the picture is grabbed
  right after the picture before it and leaves one whole period old;
- on a chain without hwdownload the tokens say `range=tv`, what ffmpeg settles on for ddagrab there by itself: with none
  streamselect makes the range of both inputs unknown and h264_nvenc refuses the graph. On a chain with hwdownload they
  say nothing: a range would change the colours of the bridge's stream (its `scale` follows the input's range);
- [grab] is the first input of streamselect: ffmpeg hands the first input's hardware frames on to the next filter;
- the last setpts strips the frame rate (it would say GRAB_RATE) and `-enc_time_base` gives the encoder the asked one."""
import ctypes
import os
import re
import subprocess
import threading
import time

GRAB_RATE = 1000            # over 666 the AcquireNextFrame timeout of ddagrab is 0 ms; never the rate of the stream
TOKEN_SIDE = 32
TOKEN = bytes(TOKEN_SIDE * TOKEN_SIDE * 4)      # one bgra picture of 4096 bytes: the pipe holds one, not a backlog
OFF_ENV = 'SHRAMKO_CAPTURE_PACE'                # '0' = ffmpeg paces itself as before 1.8.7 (for measuring, not a user option)
PROBE_TOKENS = 64
WINDOWS = os.name == 'nt'       # ddagrab exists only there
PROBE_TIMEOUT_S = 8.0       # the encoder tests before it have started this ffmpeg already
PROBE_TRIES = 2             # a test run that failed is tried once more at a later start (the screen was changing its mode)
DEVICE = ['-init_hw_device', 'd3d11va=sglpace', '-filter_hw_device', 'sglpace']
PANEL_HZ = 100.079          # the Goggles' panel takes this many pictures a second, in order (tests/u186_replay.py, receiver source)
PACE_CAP = 97               # blocker 2: at or above the panel's rate a backlog in front of the panel barely drains and the
                            # pictures stand in its queue. 97 is the lowest feed that keeps the pilot's real rate above the
                            # x264 95-fps step-down bar (measured 96.4/s, team.jsonl; 94 gave 93-94/s) while the queue stays
                            # shallow (model read-to-panel p50 ~11 ms, against ~33 ms at a true 100).

_GRAPH = re.compile(r'^ddagrab=((?:[^,\[]*:)?)framerate=(\d+)([^,\[]*),(.*)\[(\w+)\]$', re.S)
_OK = {}                    # `_key` of a command -> True when its paced form gave pictures on this PC
_FAILED = {}                # `_key` -> how many of its test runs failed


def enabled():
    return os.environ.get(OFF_ENV, '').strip() != '0'


def rate_of(cmd):
    """The pictures a second the ddagrab graph of `cmd` asks for, 0 when it has none."""
    cmd = [str(c) for c in cmd]
    m = _GRAPH.match(cmd[cmd.index('-filter_complex') + 1]) if '-filter_complex' in cmd[:-1] else None
    return int(m.group(2)) if m else 0


def panel_safe(rate):
    """Blocker 2: the rate a `Pacer` should feed. A request at or above the panel's own consume rate (PANEL_HZ) is pulled
    down to PACE_CAP so the display queue can drain; lower requests (60, 50) are below the cap and pass through unchanged.
    The ddagrab graph still carries the asked rate (its timebase and -enc_time_base): only the token feed is slowed, as the
    adversary's @97 run was, so the picture times stay the real ones and the encoder is unchanged."""
    return min(rate, PACE_CAP)


def paced_command(cmd):
    """`cmd` (an ffmpeg argv with ddagrab as the source of its -filter_complex graph) with the grabber paced by tokens on
    stdin at the rate that graph asks for; None when it has no such graph, reads stdin already or writes capture times
    (-copyts)."""
    cmd = [str(c) for c in cmd]
    if '-filter_complex' not in cmd or '-copyts' in cmd or '-r' in cmd or 'pipe:0' in cmd or '-' in cmd[:-1]:
        return None
    at = cmd.index('-filter_complex') + 1
    m = _GRAPH.match(cmd[at])
    if not m or int(m.group(2)) < 1 or '-map' not in cmd:
        return None
    before, rate, after, chain, label = m.groups()
    fps = int(rate)
    colour = '' if 'hwdownload' in chain else 'setparams=range=tv,'
    graph = (
        "movie=filename='pipe\\:0':format_name=rawvideo:"
        "format_opts='video_size=%dx%d\\:pixel_format=bgra\\:framerate=%d',%shwupload[tick];" % (TOKEN_SIDE, TOKEN_SIDE, fps, colour) +
        'ddagrab=%sframerate=%d%s,settb=1/%d,setpts=N[grab];' % (before, GRAB_RATE, after, fps) +
        '[grab][tick]streamselect=inputs=2:map=0,%s,' % chain +
        # the real time in whole ticks, each later than the one before: no picture is dropped by -fps_mode vfr, and the
        # keyframe rule (by picture time) holds when the PC makes fewer pictures than asked
        "settb=1/%d,setpts='if(isnan(PREV_OUTPTS),0*st(0,RTCTIME),"
        "max(PREV_OUTPTS+1,round((RTCTIME-ld(0))*%d/1000000)))':strip_fps=1[%s]" % (fps, fps, label))
    out = cmd[:at] + [graph] + cmd[at + 1:]
    if '-filter_hw_device' not in out:
        out[at - 1:at - 1] = DEVICE
    after_map = out.index('-map') + 2
    out[after_map:after_map] = ['-enc_time_base', '1:%d' % fps]
    if '-fps_mode' not in out:          # the bridge's command: its AVI output means vfr; said here, whatever the container
        out[after_map:after_map] = ['-fps_mode', 'vfr']
    return out


def _key(cmd):
    """What decides whether the paced form works: the ffmpeg, the grabber's device, the chain and the encoder, not the rate."""
    graph = _GRAPH.match(cmd[cmd.index('-filter_complex') + 1])
    encoder = cmd[cmd.index('-c:v') + 1] if '-c:v' in cmd else ''
    device = cmd[cmd.index('-init_hw_device') + 1] if '-init_hw_device' in cmd else ''
    return cmd[0], device, graph.group(1), graph.group(4), encoder


def probe_command(paced):
    """The paced session command cut to six pictures into nowhere."""
    end = paced.index('-flush_packets') if '-flush_packets' in paced else paced.index('-f', paced.index('-map'))
    return paced[:end] + ['-frames:v', '6', '-f', 'null', '-']


def works(cmd, paced, run=None, log=print, spawn=subprocess.Popen, **popen):
    """True when the paced form of `cmd` gives pictures here; tried once per chain, then remembered (a failure is tried
    PROBE_TRIES times). A chain that does not work (another ffmpeg, a driver that refuses the frames) keeps ffmpeg's own
    pace, as before.

    Lane 187 blocker 1: the probe ffmpeg, like the session's, is blocked grabbing and does not act on stdin-close until it
    has read its third token, so a hard exit of this process (Task Manager, crash) partway through the probe would leave it
    running for ever (the adversary left three behind at 80/150/250 ms). The probe is therefore spawned with Popen and put
    in a kill-on-exit job (kill_on_exit) before communicate() returns, so that hard exit takes the probe ffmpeg with it. An
    injected `run` (the bridge's PrewarmProcs, a test's fake) keeps the old route; PrewarmProcs now carries the same job."""
    key = _key([str(c) for c in cmd])
    if not _OK.get(key) and _FAILED.get(key, 0) < PROBE_TRIES:
        why = ''
        try:
            if run is not None:                         # the bridge: PrewarmProcs tracks and (lane 187) guards the test ffmpeg
                r = run(probe_command(paced), input=TOKEN * PROBE_TOKENS, capture_output=True, timeout=PROBE_TIMEOUT_S, **popen)
                ok, stderr, code = r.returncode == 0, r.stderr, r.returncode
            else:
                proc = spawn(probe_command(paced), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, **popen)
                kill_on_exit(proc)                      # before communicate: a hard exit now takes the probe ffmpeg with it
                limit = threading.Timer(PROBE_TIMEOUT_S, proc.kill)      # communicate() writes the tokens without a limit
                limit.start()
                try:
                    _out, stderr = proc.communicate(input=TOKEN * PROBE_TOKENS, timeout=PROBE_TIMEOUT_S)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                    raise
                finally:
                    limit.cancel()
                ok, code = proc.returncode == 0, proc.returncode
            if not ok:
                lines = (stderr or b'').decode('utf-8', 'replace').strip().splitlines()
                why = lines[-1][:160] if lines else 'exit code %s' % code
        except subprocess.TimeoutExpired:
            ok, why = False, 'no pictures within %g s' % PROBE_TIMEOUT_S
        except OSError as e:
            ok, why = False, str(e)[:160]
        _OK[key] = ok
        if not ok:
            _FAILED[key] = _FAILED.get(key, 0) + 1
        log('Even capture: on' if ok else 'Even capture: off, ffmpeg keeps its own pace (%s)' % why)
    return _OK[key]


def session_command(cmd, run=None, log=print, probe=True, **popen):
    """(command to start, the rate a Pacer must feed its stdin at; 0 = ffmpeg paces itself). `probe` False: no test run
    here, only a chain that `works` has already tried is paced (the bridge: nothing may delay ffmpeg once the goggles
    are ready, its encoder test tries the paced form before that)."""
    paced = paced_command(cmd) if WINDOWS and enabled() else None
    if paced is None:
        return cmd, 0
    if probe:
        works(cmd, paced, run=run, log=log, **popen)
    return (paced, rate_of(cmd)) if _OK.get(_key([str(c) for c in cmd])) else (cmd, 0)


class _PowerThrottling(ctypes.Structure):
    _fields_ = [('Version', ctypes.c_ulong), ('ControlMask', ctypes.c_ulong), ('StateMask', ctypes.c_ulong)]


def keep_timers_precise():
    """Windows 11 may ignore the precise timers of a program whose window is covered (a full-screen game on top is our normal
    case) unless the program says no to PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION (Microsoft, SetProcessInformation;
    the effect was not measured here). Windows 10 does not know the flag and refuses it. True when it was accepted."""
    if os.name != 'nt':
        return False
    k = ctypes.WinDLL('kernel32')
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
    state = _PowerThrottling(1, 0x4, 0)                                   # ControlMask = the flag, StateMask 0 = off
    return bool(k.SetProcessInformation(k.GetCurrentProcess(), 4, ctypes.byref(state), ctypes.sizeof(state)))


_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JobObjectExtendedLimitInformation = 9


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ('ReadOperationCount', 'WriteOperationCount', 'OtherOperationCount',
                                                  'ReadTransferCount', 'WriteTransferCount', 'OtherTransferCount')]


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [('PerProcessUserTimeLimit', ctypes.c_longlong), ('PerJobUserTimeLimit', ctypes.c_longlong),
                ('LimitFlags', ctypes.c_ulong), ('MinimumWorkingSetSize', ctypes.c_size_t),
                ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', ctypes.c_ulong),
                ('Affinity', ctypes.c_size_t), ('PriorityClass', ctypes.c_ulong), ('SchedulingClass', ctypes.c_ulong)]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [('BasicLimitInformation', _JOBOBJECT_BASIC_LIMIT_INFORMATION), ('IoInfo', _IO_COUNTERS),
                ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]


def kill_on_exit(proc):
    """Blocker 1: a paced ffmpeg is blocked grabbing and does not act on stdin-close until it has read its third token, so
    a hard exit of this process (Task Manager, crash) 50-250 ms into a session leaves ffmpeg running for ever; four left
    behind make even the old path fail with 'Too many open duplication sessions'. Put ffmpeg in a Windows job with
    KILL_ON_JOB_CLOSE and keep the job handle on `proc`: when this process ends, however it ends, that handle closes and
    the job takes ffmpeg down with it. The clean-stop path (Pacer.stop + proc.kill) is unchanged. No-op off Windows or when
    the OS refuses the job (then it is exactly as before). Returns the job handle, or None."""
    if os.name != 'nt':
        return None
    try:
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.CreateJobObjectW.restype = ctypes.c_void_p
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
        k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
        k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        job = k.CreateJobObjectW(None, None)
        if not job:
            return None
        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if (not k.SetInformationJobObject(job, _JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info))
                or not k.AssignProcessToJobObject(job, ctypes.c_void_p(int(proc._handle)))):
            k.CloseHandle(ctypes.c_void_p(job))
            return None
        proc._sgl_kill_job = job            # held for the life of proc; its close (with this process) kills ffmpeg
        return job
    except (OSError, AttributeError, ValueError):
        return None


class Pacer(threading.Thread):
    """Writes one token per picture into ffmpeg's stdin, `fps` a second. When ffmpeg is slower than that the pipe is full
    and the write waits; the missed ticks are left out, never sent later in a bunch. Ends when ffmpeg does."""

    def __init__(self, stdin, fps, clock=time.perf_counter, sleep=time.sleep):
        super().__init__(name='capture-pace', daemon=True)
        self.stdin, self.step = stdin, 1.0 / fps
        self.clock, self.sleep = clock, sleep
        self.sent = self.skipped = 0
        self.stopped = False

    def run(self):
        try:
            keep_timers_precise()
        except (OSError, AttributeError):
            pass                    # a Windows without the call
        due = self.clock()
        try:
            while not self.stopped:
                self.stdin.write(TOKEN)
                self.sent += 1
                due += self.step
                now = self.clock()
                if now >= due:
                    missed = int((now - due) / self.step) + 1
                    self.skipped += missed
                    due += missed * self.step
                self.sleep(due - now)
        except (OSError, ValueError):
            pass                    # ffmpeg ended or its pipe was closed: the session's reader sees the same end
        finally:
            try:
                self.stdin.close()
            except (OSError, ValueError):
                pass

    def stop(self):
        self.stopped = True
