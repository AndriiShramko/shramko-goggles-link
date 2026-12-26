"""B-082 (A-20261220-0007): on the bridge path the capture ended ~40 s after READY and the run stopped.

Integra, 1.8.2, ddagrab, --fps=100: READY, about 3284 frames, then 'Capture ended. See ...encoder-1.log'; the
window line had no hint for ddagrab, there was no retry and the report did not carry the encoder log.
(a) A capture that ends after the picture was on is started once more per run (logged), never after a Stop;
(b) a second end (or a failed restart) ends the run with a non-empty hint, ddagrab too; (c) the run log, and so the
report through feedback.sanitise, carries the end of the encoder log.

Live on Integra (21.12, build-0bec30a) the first form of (a), a new engine, never brought the picture back: the
goggles refused the new session ("Goggles rejected 0b/1a: d6"). Lane 185-b082-d6: the restart stays in the USB
session (HeldEncoder), and a session that is lost during it is tried again after a silent wait (SessionHeld).

Every run goes through the real guard, identity probe and transport factory with simulated goggles and a simulated
ffmpeg, twice: with MiniEngine (goggles-bridge's order of events, always here) and with goggles-bridge's own
BridgeEngine where it is fetched. No device, no ffmpeg.
"""
import json
import queue
import sys
import threading
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
sys.path.insert(0, str(ROOT / 'scripts'))

import bridge_goggles2 as bridge  # noqa: E402
import duml  # noqa: E402
import feedback  # noqa: E402
import simulate_goggles2 as sim  # noqa: E402
from gui import stream  # noqa: E402
from test_gui_bridge_steps import Rec  # noqa: E402

FLAG = '--experimental-bridge'
UPSTREAM = (bridge.upstream_root() / 'goggles_bridge' / 'engine.py').is_file()
SILENT_S = 0.7                       # goggles-bridge: 5 s without a picture, then the capture restarts; over its
                                     # heartbeat's 0.5 s here, so a lost link shows before the restart
SERIAL = '0123456789ABCDEF'
AVI_HEADER = sim.avi_header()         # goggles-bridge's own reader takes it: every 'real' run below goes through it
RAW_D6 = 'Goggles rejected 0b/1a: d6'
HELD = 'The goggles do not accept a new picture connection yet.'
AGAIN = 'The screen capture stopped before the picture came back; starting it once more...'
NOT_BACK = 'The screen capture (ddagrab) did not bring the picture back'
WAS_ON = 'while the picture was on'
NO_HELP = 'one automatic restart of the capture did not help'
ENCODER_LOG = ("Input #0, lavfi, from 'ddagrab=output_idx=0:framerate=100'\n"
               "  ffmpeg found at C:\\Users\\Alice Smith\\AppData\\Roaming\\ffmpeg\\bin\\ffmpeg.exe\n"
               "frame=  100 fps=100 q=23.0 size=1024KiB\rframe=  200 fps=100 q=23.0 size=2048KiB\n"
               "frame= 3284 fps= 76 q=23.0 size=90000KiB\n"
               "[Parsed_ddagrab_0 @ 0000] Failed to acquire next frame: DXGI_ERROR_ACCESS_LOST on ALICE-PC\n"
               "[Parsed_ddagrab_0 @ 0000] adapter " + SERIAL + "\n"
               "Error while filtering: Generic error in an external library\n")


@pytest.fixture(params=['mini', 'real'])
def kind(request):
    if request.param == 'real' and not UPSTREAM:
        pytest.skip('goggles-bridge not fetched (scripts/fetch_upstreams.ps1)')
    return request.param


class Goggles(sim.FakeGoggles):
    """An Integra; `replies` are its answers to simulator mode, one per request (then 00). `lose`: the next write
    fails, the USB link is gone, the next open works."""

    def __init__(self, up, replies=()):
        super().__init__(up, identity='E3T ZV901 AC SIM')
        self.replies, self.lose, self.asked = list(replies), False, []

    def open(self):
        self.opens += 1
        return Link(self)


class Link(sim.FakeLink):
    def write(self, data):
        if self.g.lose:
            self.g.lose = False
            raise self.g.up.usb.UsbTransportError('simulated: the link is gone')
        req = (bridge.incoming_packets(data) or [None])[0]
        if req is not None and req.cmd == bridge.SIM_MODE:
            self.g.asked.append(time.monotonic())
            reply = self.g.replies.pop(0) if self.g.replies else 0
            if reply:
                body = bytes([req.receiver, req.sender, req.seq & 0xFF, req.seq >> 8, 0xC0, *req.cmd, reply])
                self.incoming.put(duml.frame(body))
                return
        super().write(data)


class Encoder:
    """One ffmpeg by plan word: 'end' (a picture, then it ends by itself), 'slow' (the same 0.3 s later), 'early' (ends
    before any picture), 'early-stop' / 'early-close' (the same, just after a Stop / a window close, see 'close'), 'novideo' (runs, no picture), 'still' (a picture, then nothing), 'exits' (the same, and it ends
    by itself just as the engine stops it), 'play' (pictures until it is stopped), 'ok' (a few pictures, then the run ends as after a Stop), 'lost' (pictures, then the USB link fails), 'stop' (Stop, then it ends), 'close' (the
    window close handler ran, `closed` set and stop held back to test that guard alone, then it ends)."""
    pid = 4242

    def __init__(self, what, box, stderr):
        self.what, self.box, self.n, self.gone, self.stdout = what, box, 0, threading.Event(), self
        box.encoders.append(self)
        self.nth = len(box.encoders)
        stderr.write(box.enc_text if isinstance(box.enc_text, str) else box.enc_text[self.nth - 1])
        stderr.flush()

    def picture(self):
        return sim.avi_chunk(b'00dc', sim.AUD + sim.IDR + b'\0' * 500)

    def read(self, _size=-1):
        self.n += 1
        if self.what == 'novideo' or (self.what in ('still', 'exits') and self.n > 1):
            self.gone.wait(10)
        if self.what == 'early-stop':
            self.box.stop.set()
        if self.what == 'early-close':
            self.window_close()
        if self.what.startswith('early'):
            self.gone.set()
        if self.gone.is_set():
            return b''
        if self.n == 1:
            return AVI_HEADER + self.picture()
        if self.what in ('play', 'ok', 'lost') and self.n < 5:
            self.gone.wait(0.02)
            return self.picture()
        assert self.box.streaming.wait(5)
        if self.what in ('play', 'ok', 'lost'):
            if self.what == 'ok':
                self.box.stop.set()
            if self.what == 'lost' and self.n == 5:
                self.box.goggles.lose = True
            self.gone.wait(0.02)
            return b'' if self.gone.is_set() else self.picture()
        if self.what == 'slow':
            time.sleep(0.3)
        if self.what == 'stop':
            self.box.stop.set()
        if self.what == 'close':
            self.window_close()
        self.gone.set()
        return b''

    def window_close(self):
        """The moment between `closed` and stop, held open: the engine must not see this stop, or it ends the session."""
        told = threading.Event()
        self.box.stop.set = told.set
        threading.Thread(target=self.box.on_close, args=('close',), daemon=True).start()
        assert told.wait(5)
        del self.box.stop.set              # Event.set again

    def close(self):
        pass

    def poll(self):
        if self.what == 'exits' and not self.gone.is_set():
            self.gone.set()
            time.sleep(0.05)               # its output has ended, the engine has not closed it yet
        return 0 if self.gone.is_set() else None

    def terminate(self):
        self.gone.set()

    kill = terminate

    def wait(self, timeout=None):
        time.sleep(self.box.exit_s)        # a real ffmpeg closes its output before its process is gone
        return 0


class MiniEngine:
    """goggles-bridge's BridgeEngine as the wrapper sees it: the same events in the same order, the retried USB error,
    the session error, the silent-capture restart. Handshake and pictures reduced to what the tests need."""
    retry_delay = 0.02

    def __init__(self, up, settings, log_path, *, on_event, stop_event, duration, reconnect, transport_factory,
                 process_factory):
        self.up, self.settings, self.log_path, self.on_event = up, settings, Path(log_path), on_event
        self.stop_event, self.duration, self.reconnect = stop_event, duration, reconnect
        self.transport_factory, self.process_factory = transport_factory, process_factory
        self.waiting = None

    def stopping(self):
        return self.stop_event.is_set() or bool(self.duration and time.monotonic() - self.t0 >= self.duration)

    def emit(self, event, **fields):
        self.on_event(dict(event=event, **fields))

    def run(self):
        self.log_path.open('x').close()    # as goggles-bridge's EventLog
        self.t0, attempt = time.monotonic(), 0
        self.emit('starting')
        try:
            while not self.stopping():
                attempt += 1
                try:
                    self.session(attempt)
                except self.up.usb.UsbTransportError as e:
                    if not self.reconnect:
                        raise
                    if self.waiting != str(e):
                        self.emit('waiting', message=str(e))
                    self.waiting = str(e)
                    self.stop_event.wait(self.retry_delay)
        except Exception as e:
            self.emit('error', message=str(e))
            raise
        finally:
            self.emit('stopped')

    def session(self, attempt):
        enc_log = self.log_path.with_name('%s.encoder-%d.log' % (self.log_path.stem, attempt))
        frames, errors, now = queue.Queue(1), queue.Queue(), time.monotonic
        run = types.SimpleNamespace(proc=None, thread=None, over=None, first=True, last=now(), n=0)

        def reader(proc, over):
            try:
                while not over.is_set():
                    data = proc.stdout.read(16384)
                    if not data:
                        raise RuntimeError('Capture ended. See %s' % enc_log)
                    while not over.is_set():
                        try:
                            frames.put(data, timeout=0.05)
                            break
                        except queue.Full:
                            pass
            except Exception as e:  # noqa: BLE001 - as upstream
                if not over.is_set():
                    errors.put(e)

        def start():
            run.over, run.first, run.last = threading.Event(), True, now()
            with enc_log.open('a', encoding='utf-8') as f:
                run.proc = self.process_factory(['ffmpeg', '-c:v', 'h264_nvenc', '-bf', '0', '-bufsize', '100000'],
                                                stdout=-1, stderr=f)
            run.thread = threading.Thread(target=reader, args=(run.proc, run.over), daemon=True)
            run.thread.start()

        def stop():
            if run.proc is not None:
                run.over.set()
                if run.proc.poll() is None:
                    run.proc.terminate()
                    run.proc.wait(timeout=3)
                run.proc.stdout.close()
                run.thread.join(1)
                assert not run.thread.is_alive(), 'Encoder reader did not stop'
                run.proc = None
        with self.transport_factory('sim.dll') as usb:
            self.emit('connected', attempt=attempt)
            try:
                usb.write(bridge.build_packet('simulator mode', 7))
                while not self.stopping():
                    got = [p for p in bridge.incoming_packets(usb.read(20)) if p.cmd == bridge.SIM_MODE]
                    if got:
                        break
                else:
                    return
                if got[0].payload != b'\0':
                    raise self.up.session.SessionError('Goggles rejected 0b/1a: %s' % got[0].payload.hex())
                self.waiting = None
                self.emit('ready', model='DJI Goggles Integra', identity='E3T ZV901')
                start()
                while not self.stopping():
                    if not errors.empty():
                        raise errors.get_nowait()
                    usb.write(bridge.build_packet('heartbeat', 8))
                    try:
                        frames.get(timeout=0.01)
                    except queue.Empty:
                        if now() - run.last > SILENT_S:
                            if run.first:
                                raise RuntimeError('No video from display. See %s' % enc_log) from None
                            stop()
                            start()
                            self.emit('capture_restart')
                        continue
                    run.last, run.n = now(), run.n + 1
                    if run.first:
                        run.first = False
                        self.emit('streaming', encoder_pid=run.proc.pid)
            finally:
                stop()
                self.emit('session_ended', frames=run.n, bytes=0)


def upstream(kind, monkeypatch, box):
    """`up` for run_bridge: goggles-bridge's modules or their small stand-ins; engines are recorded in the box."""
    if kind == 'real':
        real = bridge.load_upstream()
        monkeypatch.setattr(real.engine, 'SILENT_SECONDS', SILENT_S)
        up = types.SimpleNamespace(root=real.root, usb=real.usb, session=real.session)
        settings, command = real.engine.BridgeSettings, real.engine.encoder_command

        def make(*a, **kw):
            return real.engine.BridgeEngine(*a, retry_delay=MiniEngine.retry_delay, **kw)
    else:
        error = type('SessionError', (RuntimeError,), {})
        up = types.SimpleNamespace(root=Path('.'), session=types.SimpleNamespace(SessionError=error), usb=types.
                                   SimpleNamespace(UsbTransportError=type('UsbTransportError', (RuntimeError,), {})))

        def settings(dll, ffmpeg, **kw):
            return types.SimpleNamespace(windows=True, fps=100, bitrate_mbps=32, encoder='nvenc',
                                         capture=kw.get('capture') or 'ddagrab')

        def command(s):
            return ['ffmpeg', '-c:v', 'h264_nvenc', '-bf', '0', '-bufsize', '100000']

        def make(*a, **kw):
            return MiniEngine(up, *a, **kw)

    def engine(*a, **kw):
        box.stop = kw['stop_event']
        box.engines.append(make(*a, **kw))
        return box.engines[-1]
    up.engine = types.SimpleNamespace(BridgeEngine=engine, BridgeSettings=settings, encoder_command=command)
    return up


def run(tmp_path, monkeypatch, kind, plan, argv=(), enc_text=ENCODER_LOG, replies=(), lose=False, waits=None,
        when_held=None, exit_s=0):
    """run_bridge with one Encoder per word of `plan`. `enc_text`: what each ffmpeg writes to the encoder log (a list:
    one text per ffmpeg); `exit_s`: how long a stopped ffmpeg takes to be gone. `replies`: the goggles' answers to simulator mode; `lose`: the
    USB link fails right after the capture ended; `waits`: SESSION_HELD_WAITS_S; `when_held(box)` runs in the engine's
    thread when the wait for the goggles is announced. Returns the box: out (summary dict or the BridgeError text),
    error, engines, encoders, goggles, said, logged, lines (both in order), seconds."""
    box = types.SimpleNamespace(engines=[], encoders=[], said=[], logged=[], lines=[], enc_text=enc_text, stop=None,
                                on_close=None, streaming=threading.Event(), error=None, exit_s=exit_s)
    if lose:      # the link is lost before any silence counts: with 0.7 s a busy PC restarted the capture first (seen twice)
        monkeypatch.setattr(sys.modules[__name__], 'SILENT_S', 5.0)
    up = upstream(kind, monkeypatch, box)
    goggles = box.goggles = Goggles(up, replies)
    if waits is not None:
        monkeypatch.setattr(bridge, 'SESSION_HELD_WAITS_S', waits, raising=False)

    def say(text=''):
        box.said.append(text)
        box.lines.append(text)
        if text == bridge.CAPTURE_RESTART_TEXT:
            goggles.lose = lose
        if text.startswith(HELD) and when_held is not None:
            when_held(box)

    def log_only(text):
        box.logged.append(text)
        box.lines.append(text)
        if text.startswith("[bridge] {'event': 'streaming'"):
            box.streaming.set()

    def popen(cmd, **kw):
        box.streaming.clear()
        return Encoder(plan[len(box.encoders)], box, kw['stderr'])

    def console_close(on_close):
        box.on_close = on_close
        return lambda: None
    t0 = time.monotonic()
    try:
        box.out = bridge.run_bridge(sim.pnp_device(None, 'not_zv902'), [FLAG, '--capture=ddagrab', *argv], say, log_only,
                                    ffmpeg='ffmpeg.exe', log_dir=tmp_path, up=up, transport=lambda dll: goggles.open(),
                                    process_factory=popen, console_close=console_close)
    except bridge.BridgeError as e:
        box.out, box.error = str(e), e
    box.seconds = time.monotonic() - t0
    assert goggles.only_allowed()
    return box


def restarts(box):
    return sum(ln.startswith('bridge path: B-082 capture ended after the picture was on') for ln in box.logged)


# --- the restart stays in the session

def test_capture_end_after_the_picture_restarts_once_in_the_same_session(tmp_path, monkeypatch, kind):
    # the goggles would refuse a second session, as the Integra did 2 of 2 times
    r = run(tmp_path, monkeypatch, kind, ['end', 'ok'], replies=[0, 0xD6])
    assert isinstance(r.out, dict), r.out              # the run went on: no error
    assert len(r.encoders) == 2 and len(r.engines) == 1
    assert len(r.goggles.asked) == 1 and r.goggles.opens == 1     # one session, simulator mode asked once
    assert r.said.count(bridge.CAPTURE_RESTART_TEXT) == 1 and restarts(r) == 1
    assert r.said[-1] == 'The picture is back.'
    assert not any('screen is still' in t for t in r.said)        # the engine's restart, not its still screen
    assert r.out['sessions'] == 1 and r.out['capture_restarts'] == 0


def test_second_end_stops_with_a_hint_for_ddagrab(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['end', 'end', 'end'])
    assert len(r.encoders) == 2 and restarts(r) == 1   # one restart per run, not more
    first, hint = r.out.split('\n', 1)
    assert first.startswith('Capture ended. See ') and first.endswith('.encoder-1.log')
    assert 'The screen capture (ddagrab) stopped while the picture was on' in hint and NO_HELP in hint
    assert '--capture=ddagrab' not in hint             # never the advice to use the capture that just failed


@pytest.mark.parametrize('second, words', [('early', 'Capture ended. See '), ('novideo', 'No video from display. See ')])
def test_restart_that_brings_no_picture_also_gets_the_hint(tmp_path, monkeypatch, kind, second, words):
    r = run(tmp_path, monkeypatch, kind, ['end', second])
    assert len(r.encoders) == 2
    first, hint = r.out.split('\n', 1)                 # L2: also a restart that runs and sends nothing
    assert first.startswith(words) and 'stopped while the picture was on' in hint and NO_HELP in hint


def test_capture_end_before_any_picture_is_not_restarted(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['early', 'ok'])
    assert len(r.encoders) == 1 and restarts(r) == 0
    assert r.out.startswith('Capture ended. See ') and '\n' not in r.out   # the old text: no known cause, no picture


def test_L2_no_video_without_a_restart_keeps_the_old_text(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['novideo'])
    assert len(r.encoders) == 1 and r.out.startswith('No video from display. See ') and '\n' not in r.out


def test_normal_run_has_no_restart_and_no_tail(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['ok'])
    assert isinstance(r.out, dict) and len(r.encoders) == 1
    assert not any('encoder log' in ln or 'B-082' in ln for ln in r.logged)


@pytest.mark.parametrize('first, exit_s', [
    ('still', 0), ('still', 0.05),       # gone at once; a normal exit
    ('still', 0.4),                      # gone later than CAPTURE_END_GRACE_S: terminate() must have let go
    ('exits', 0)])                       # gone by itself, so no terminate(): the grace covers it
def test_an_ffmpeg_that_the_engine_stops_is_not_a_capture_end(tmp_path, monkeypatch, kind, first, exit_s):
    # a still screen (the engine's own restart) and the end of --bridge-seconds: both stop ffmpeg, its output ends
    monkeypatch.setattr(bridge, 'RESTART_MIN_LEFT_S', 0)
    r = run(tmp_path, monkeypatch, kind, [first, 'play'], argv=['--bridge-seconds=3'], exit_s=exit_s)
    assert isinstance(r.out, dict) and len(r.encoders) == 2 and r.out['capture_restarts'] == 1
    assert restarts(r) == 0 and bridge.CAPTURE_RESTART_TEXT not in r.said and 'The picture is back.' not in r.said
    assert any('screen is still' in t for t in r.said) and r.said[-1].strip().startswith('Stopped after 3 s')


def test_a_still_screen_does_not_use_up_the_restart(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['still', 'end', 'ok'], exit_s=0.05)
    assert isinstance(r.out, dict), r.out              # the capture that really ended is still started once more
    assert len(r.encoders) == 3 and restarts(r) == 1 and r.goggles.opens == 1
    assert r.out['capture_restarts'] == 1 and r.said.count(bridge.CAPTURE_RESTART_TEXT) == 1


# --- a new ffmpeg that ends before its first picture, after the picture was on (review of 4b8d5fc1, finding 2)

@pytest.mark.parametrize('first', ['lost', 'still'])
def test_a_new_ffmpeg_that_ends_before_its_picture_is_started_once_more(tmp_path, monkeypatch, kind, first):
    r = run(tmp_path, monkeypatch, kind, [first, 'early', 'ok'])
    assert isinstance(r.out, dict), r.out              # as on 443cdcf6: the run went on
    lost = first == 'lost'
    assert len(r.encoders) == 3 and len(r.engines) == 1 and r.goggles.opens == len(r.goggles.asked) == 2 + lost
    assert r.said.count(AGAIN) == 1 and r.said[-1] == 'The picture is back.'
    assert not any(WAS_ON in t for t in r.said) and r.out['lost'] == lost     # the restart is not a lost link
    assert sum('B-082 capture ended before the picture came back' in ln for ln in r.logged) == 1 and restarts(r) == 0


def test_that_restart_also_waits_out_a_refusal(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['lost', 'early', 'ok'], replies=[0, 0, 0xD6], waits=(0.3, 5, 5))
    assert isinstance(r.out, dict), r.out
    assert len(r.goggles.asked) == 4 and sum(t.startswith(HELD) for t in r.said) == 1
    r = run(tmp_path, monkeypatch, kind, ['lost', 'early'], replies=[0, 0] + [0xD6] * 9, waits=(0.1, 0.1, 0.1))
    assert r.out.startswith(NOT_BACK) and NO_HELP in r.out and WAS_ON not in r.out and 'd6' not in r.out


@pytest.mark.parametrize('plan', [['lost', 'early', 'early'], ['lost', 'early', 'novideo'], ['end', 'lost', 'early'],
                                  ['lost', 'early']], ids='-'.join)
def test_the_advice_never_says_on_when_it_was_not(tmp_path, monkeypatch, kind, plan):
    short = len(plan) == 2                             # too little of --bridge-seconds left: no restart, true words
    r = run(tmp_path, monkeypatch, kind, plan, argv=['--bridge-seconds=5'] if short else [])
    assert len(r.encoders) == len(plan), r.out
    hint = r.out.split('\n', 1)[1]
    assert NOT_BACK in hint and WAS_ON not in r.out and (NO_HELP in hint) == (not short)
    assert 'borderless window' in hint


@pytest.mark.parametrize('how', ['early-stop', 'early-close'])
@pytest.mark.parametrize('first', ['lost', 'still'])
def test_an_early_end_after_a_stop_or_a_window_close_is_not_started_again(tmp_path, monkeypatch, kind, first, how):
    monkeypatch.setattr(bridge, 'CAPTURE_END_GRACE_S', 0)      # else the engine's own stop hides a missing check
    r = run(tmp_path, monkeypatch, kind, [first, how, 'ok'])
    assert len(r.encoders) == 2 and AGAIN not in r.said
    assert not any('B-082 capture ended before the picture came back' in ln for ln in r.logged)
    assert isinstance(r.out, dict) or (r.out.startswith('Capture ended. See ') and '\n' not in r.out), r.out


def test_once_an_early_end_is_not_started_again(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['still', 'early', 'ok'], argv=['--once'])
    assert len(r.encoders) == 2 and r.goggles.opens == 1 and AGAIN not in r.said
    assert r.out.startswith('Capture ended. See ') and AGAIN not in r.out     # why it ended, never a restart that is not coming
    assert NOT_BACK in r.out and NO_HELP not in r.out


# --- the ffmpegs of one session share the encoder log (finding 3)

def test_the_exact_advice_is_read_from_the_last_ffmpegs_part_of_the_log(tmp_path, monkeypatch, kind):
    long_run = 'frame= 3284 fps= 76 q=23.0 size=90000KiB\n' * 2500      # over the 64 KB that are read
    missing = "[AVFilterGraph @ 0000] No such filter: 'ddagrab'\n"
    want = bridge.NO_CAPTURE_TEXT % ('ddagrab', 'gfxcapture')
    r = run(tmp_path, monkeypatch, kind, ['end', 'early'], enc_text=[long_run, missing])
    assert len(long_run) > 65536 and r.out.split('\n  ', 1)[1] == want
    r = run(tmp_path, monkeypatch, kind, ['end', 'early'], enc_text=[missing, long_run])
    assert want not in r.out and NO_HELP in r.out      # not the words of an ffmpeg that is gone


def test_the_report_carries_the_encoder_log_tail_masked(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['end', 'end'])
    run_log = tmp_path / 'run-20261220-191500.log'
    run_log.write_text('\n'.join(r.logged + ['Problem: ' + r.out.split('\n')[0]]) + '\n', encoding='utf-8')
    ctx = feedback.make_ctx(env={'USERNAME': 'alice', 'USERPROFILE': 'C:\\Users\\Alice Smith'},
                            full_name='Alice Smith', hostname='ALICE-PC')
    lines = feedback.collect(run_log, 'error', release='1.8.5', ctx=ctx).groups[1]['runLog']
    tail = [ln for ln in lines if ln.startswith('bridge path: encoder log | ')]
    assert len(tail) >= 2 * 4                          # both ends: before the restart and at the stop
    assert any('DXGI_ERROR_ACCESS_LOST' in ln for ln in tail)
    assert any('Generic error in an external library' in ln for ln in tail)
    progress = [ln for ln in tail if 'frame=' in ln]
    assert progress and all('frame= 3284' in ln for ln in progress)   # a run of progress lines is its last one
    joined = '\n'.join(lines)
    for private in (SERIAL, 'ALICE-PC', 'Alice', 'Users\\Alice'):
        assert private not in joined, private


# --- adversary review of f117f08b, L1-L5

@pytest.mark.parametrize('xs', [280, 286])
def test_L1_a_long_line_with_a_spaced_user_folder_keeps_no_part_of_the_name(tmp_path, monkeypatch, xs):
    # the review's probe (286 x's) and the count whose old 300-character cut fell inside the surname
    enc = 'x' * xs + ' C:\\Users\\Jan Kowalski\\Videos\\a.mp4\n'
    r = run(tmp_path, monkeypatch, 'mini', ['end', 'early'], enc_text=enc)
    run_log = tmp_path / 'run-20261221-120000.log'
    run_log.write_text('\n'.join(r.logged) + '\n', encoding='utf-8')
    ctx = feedback.make_ctx(env={'USERNAME': 'jan', 'USERPROFILE': 'C:\\Users\\Jan Kowalski'},
                            full_name='Jan Kowalski', hostname='PC1')
    lines = feedback.collect(run_log, 'error', release='1.8.5', ctx=ctx).groups[1]['runLog']
    tail = [ln for ln in lines if ln.startswith('bridge path: encoder log | ')]
    assert len(tail) == 1 + 2 and all(ln.endswith('.mp4') for ln in tail), tail   # whole lines reach the sanitiser
    assert 'Kowa' not in '\n'.join(lines)


def test_L3_stop_racing_a_capture_end_ends_as_a_stop(tmp_path, monkeypatch, kind):
    for plan in (['stop', 'ok'], ['end', 'stop']):     # also when the stop races the restarted capture
        r = run(tmp_path, monkeypatch, kind, plan)
        assert len(r.encoders) == len(plan) - (plan[0] == 'stop'), plan
        assert restarts(r) == (plan[0] == 'end')
        assert isinstance(r.out, dict) or (r.out.startswith('Capture ended. See ') and '\n' not in r.out), r.out


def test_L3_L5_window_close_never_restarts_and_gives_no_capture_hint(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['close', 'ok'])
    assert len(r.encoders) == 1, 'a window close must never start the capture again'
    assert restarts(r) == 0
    assert isinstance(r.out, dict) or (r.out.startswith('Capture ended. See ') and '\n' not in r.out), r.out
    assert any('stopping the engine' in ln for ln in r.logged)           # the close handler really ran


def test_L4_no_restart_with_too_little_of_bridge_seconds_left(tmp_path, monkeypatch, kind):
    # the engine starts the capture again after 5 s of silence: with less than that left the run says why it ended
    r = run(tmp_path, monkeypatch, kind, ['slow', 'ok'], argv=['--bridge-seconds=5'])
    assert len(r.encoders) == 1 and restarts(r) == 0 and r.out.startswith('Capture ended. See ')
    r = run(tmp_path, monkeypatch, kind, ['slow', 'ok'], argv=['--bridge-seconds=60'])
    assert len(r.encoders) == 2 and isinstance(r.out, dict)


# --- the USB session is lost during the restart and the goggles refuse the new one (d6)

def test_refused_then_accepted(tmp_path, monkeypatch, kind):
    waits = (0.5, 0.7, 5)
    r = run(tmp_path, monkeypatch, kind, ['end', 'ok'], replies=[0, 0xD6, 0xD6], lose=True, waits=waits)
    assert isinstance(r.out, dict), r.out
    assert len(r.goggles.asked) == 4 and r.goggles.opens == 4     # nothing is opened during a wait
    gaps = [b - a for a, b in zip(r.goggles.asked[1:], r.goggles.asked[2:])]
    assert gaps[0] >= waits[0] and gaps[1] >= waits[1] and sum(gaps) < 4, gaps
    assert sum(t.startswith(HELD) for t in r.said) == 1           # one plain line, not one per try
    assert r.said[-1] == 'The picture is back.'
    assert not any('d6' in t for t in r.said)


def test_refused_until_the_limit_gets_the_advice(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['end'], replies=[0] + [0xD6] * 9, lose=True, waits=(0.1, 0.1, 0.1))
    assert r.out.startswith('The screen capture (ddagrab) stopped while the picture was on') and NO_HELP in r.out
    assert 'borderless window' in r.out
    assert len(r.goggles.asked) == 1 + 1 + 3           # the stream, the first refusal, one try per wait
    assert sum(t.startswith(HELD) for t in r.said) == 1
    assert 'd6' not in r.out and not any('d6' in t for t in r.said)
    assert any(RAW_D6 in ln for ln in r.logged)        # the raw reply stays in the log


def test_only_d6_is_tried_again(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['end'], replies=[0] + [0xE0] * 9, lose=True, waits=(0.1, 0.1, 0.1))
    assert r.out.startswith('The screen capture (ddagrab) stopped while the picture was on') and NO_HELP in r.out
    assert len(r.goggles.asked) == 2 and not any(t.startswith(HELD) for t in r.said)


def test_after_the_picture_came_back_a_refusal_is_not_the_restarts_failure(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['end', 'lost'], replies=[0, 0xE0])
    assert 'The picture is back.' in r.said
    assert r.out == 'Goggles rejected 0b/1a: e0\n  Nothing else was sent to them.'   # never "did not help": it did


def stop_later(box):
    threading.Timer(0.1, box.stop.set).start()


def close_later(box):
    threading.Timer(0.1, box.on_close, args=('close',)).start()


def ctrl_c(box):
    raise KeyboardInterrupt


@pytest.mark.parametrize('how', [stop_later, close_later, ctrl_c, '--bridge-seconds=2'])
def test_the_wait_ends_at_once(tmp_path, monkeypatch, kind, how):
    monkeypatch.setattr(bridge, 'RESTART_MIN_LEFT_S', 0)
    seconds = isinstance(how, str)
    r = run(tmp_path, monkeypatch, kind, ['end', 'ok'], argv=[how] if seconds else [], replies=[0] + [0xD6] * 9, lose=True,
            waits=(30, 30, 30), when_held=None if seconds else how)
    assert sum(t.startswith(HELD) for t in r.said) == 1
    assert isinstance(r.out, dict), r.out              # ends as every stop: no problem text, no advice
    assert r.seconds < 4 and len(r.goggles.asked) == 2 and len(r.encoders) == 1
    if how is ctrl_c:
        assert r.said[-1] == bridge.STOP_TEXT
    if seconds:
        assert r.said[-1] == bridge.SECONDS_STOP_TEXT % 2


def test_another_device_during_the_wait_is_still_refused(tmp_path, monkeypatch, kind):
    def swap(box):
        box.goggles.identity = 'E3T ZV903 AC SIM'
    r = run(tmp_path, monkeypatch, kind, ['end', 'ok'], replies=[0, 0xD6], lose=True, waits=(0.1, 0.1, 0.1),
            when_held=swap)
    assert isinstance(r.error, bridge.IdentityRefused) and len(r.goggles.asked) == 2


# --- what stays as it was

def test_d6_on_the_first_session_is_unchanged(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, [], replies=[0xD6] * 9)
    assert r.out == RAW_D6 + '\n  Nothing else was sent to them.'
    assert len(r.goggles.asked) == 1 and not any(t.startswith(HELD) for t in r.said)


# --- train 1.8.6: the same refusal after a link that was lost without a capture end

def refused_rows(r, tmp_path, kind):
    """The refusals that were tried again, from the run log; the jsonl of the real engine has the same."""
    rows = [ln for ln in r.logged if ln.startswith('[bridge] ') and "'session_refused'" in ln]
    if kind == 'real':
        text = Path(r.engines[0].log_path).read_text(encoding='utf-8')
        jsonl = [row for row in map(json.loads, text.splitlines()) if row['event'] == 'session_refused']
        assert [(row['reply'], row['attempt']) for row in jsonl] == [('d6', n + 1) for n in range(len(rows))]
    return len(rows)


def test_d6_after_a_lost_link_is_tried_again(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['lost', 'ok'], replies=[0, 0xD6, 0xD6], waits=(0.3, 0.4, 5))
    assert isinstance(r.out, dict), r.out
    assert len(r.goggles.asked) == r.goggles.opens == 4           # nothing is opened during a wait
    gaps = [b - a for a, b in zip(r.goggles.asked[1:], r.goggles.asked[2:])]
    assert gaps[0] >= 0.3 and gaps[1] >= 0.4, gaps
    assert sum(t.startswith(HELD) for t in r.said) == 1 and r.said[-1] == 'The picture is back.'
    assert not any('d6' in t or 'screen capture' in t for t in r.said)
    assert refused_rows(r, tmp_path, kind) == 2 and r.out['lost'] == 1


def test_d6_after_a_lost_link_to_the_last_try_ends_with_what_to_do(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['lost'], replies=[0] + [0xD6] * 9, waits=(0.1, 0.1, 0.1))
    assert r.out == bridge.SESSION_HELD_END_TEXT and 'press Start again' in r.out
    assert len(r.goggles.asked) == 1 + 1 + 3 and refused_rows(r, tmp_path, kind) == 3
    assert not any('d6' in t for t in r.said) and any(RAW_D6 in ln for ln in r.logged)
    assert restarts(r) == 0 and 'screen capture' not in r.out       # nothing ended the capture


def test_every_lost_link_has_all_its_tries(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['lost', 'lost', 'ok'], replies=[0, 0xD6, 0, 0xD6], waits=(0.1,))
    assert isinstance(r.out, dict), r.out
    assert len(r.encoders) == 3 and r.said.count('The picture is back.') == 2


def test_another_refusal_after_a_d6_keeps_its_own_words(tmp_path, monkeypatch, kind):
    r = run(tmp_path, monkeypatch, kind, ['lost'], replies=[0, 0xD6, 0xE0], waits=(0.1, 0.1, 0.1))
    assert r.out == 'Goggles rejected 0b/1a: e0\n  Nothing else was sent to them.'


def test_the_wait_is_said_once_even_when_the_link_goes_away_in_between():
    said = []
    r = bridge.Reporter(said.append, lambda t: None, clock=lambda: 0.0)
    for text in (bridge.SESSION_HELD_TEXT, 'simulated: the link is gone', bridge.SESSION_HELD_TEXT):
        r(dict(event='waiting', message=text))
        r(dict(event='connected', attempt=1))
    assert said.count(bridge.SESSION_HELD_TEXT) == 1
    assert said.count(bridge.BACK_TEXT) == 1           # after the lost link only: a refusal is not a lost link
    assert r.summary['lost'] == 1


def test_the_waits_cover_the_measured_37_s():
    waits = bridge.SESSION_HELD_WAITS_S
    assert max(waits) >= 37 * 1.2 and waits[-1] == max(waits)     # the last silence alone is longer than the measured one
    assert min(waits) >= 5 and sum(waits) <= 60                   # the first is over the ~3 s seen accepted; about a minute


def test_nothing_new_may_go_to_the_goggles():
    assert set(bridge.TEMPLATES) == {'heartbeat', 'identity', 'simulator mode', 'video'}


# --- the window during the wait (finding 5)

@pytest.mark.parametrize('lang', ['en', 'de', 'zh-Hans'])
def test_the_window_shows_the_wait_not_virtual_flight(tmp_path, monkeypatch, kind, lang):
    monkeypatch.setattr(stream, '_language', lambda: lang)
    words = json.loads((ROOT / 'gui' / 'ui' / 'i18n' / (lang + '.json')).read_text(encoding='utf-8'))
    r = run(tmp_path, monkeypatch, kind, ['end', 'ok'], replies=[0, 0xD6, 0xD6], lose=True, waits=(0.3, 0.3, 5))
    rec = Rec()
    ev = stream.Events(rec, 'bridge')
    ev.timer = lambda s, fn: types.SimpleNamespace(start=lambda: None)
    ev.status('starting')
    ev.checks_passed()
    seen = []                                          # the window's step after each line of the run
    for line in r.lines:
        ev.line(line)
        seen.append(rec.of('status')[-1])
    wait = next(i for i, ln in enumerate(r.lines) if ln.startswith("[bridge] {'event': 'waiting', 'message': '" + HELD))
    ready = next(i for i, ln in enumerate(r.lines) if i > wait and ln.startswith("[bridge] {'event': 'ready'"))
    assert {x['step_id'] for x in seen[wait:ready]} == {'held'}
    held = seen[wait]
    assert (held['state'], held['usual_s']) == ('waiting', 1)
    assert held['step'] == words['py.stream.step.br.held'] and held['hint'] == words['py.stream.bridge_held']
    assert (held['hint'] == bridge.SESSION_HELD_TEXT) == (lang == 'en')
    assert seen[ready]['step_id'] == 'answered' and seen[-1]['step_id'] == 'sending'


def test_the_window_comes_back_to_the_wait_after_another_lost_link():
    # the sentence is said once per run, so the step follows the engine's row
    rec = Rec()
    ev = stream.Events(rec, 'bridge')
    ev.status('starting')
    ev.checks_passed()
    steps = []
    r = bridge.Reporter(ev.line, ev.line, clock=lambda: 0.0)
    for text in (bridge.SESSION_HELD_TEXT, 'simulated: the link is gone', bridge.SESSION_HELD_TEXT):
        r(dict(event='waiting', message=text))
        steps.append(rec.of('status')[-1]['step_id'])
    assert steps == ['held', 'looking', 'held']
